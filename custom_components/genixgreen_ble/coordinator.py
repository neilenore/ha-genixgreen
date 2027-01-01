"""Reads one battery over Bluetooth."""

from __future__ import annotations

import asyncio
from datetime import datetime
import logging

from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import (
    DOMAIN,
    MAX_MISSED_POLLS,
    NOTIFY_UUID,
    REPLY_TIMEOUT,
    SCAN_INTERVAL,
    WRITE_UUID,
)
from .protocol import STATUS_REQUEST, BatteryData, ProtocolError, extract_frame, parse_status

_LOGGER = logging.getLogger(__name__)

type GenixGreenConfigEntry = ConfigEntry[GenixGreenCoordinator]

# Shared by all batteries, so that they are read one at a time.
LOCK: HassKey[asyncio.Lock] = HassKey(f"{DOMAIN}_lock")


class GenixGreenCoordinator(DataUpdateCoordinator[BatteryData]):
    """Connect, ask for the status, disconnect."""

    config_entry: GenixGreenConfigEntry

    def __init__(self, hass: HomeAssistant, entry: GenixGreenConfigEntry) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=SCAN_INTERVAL,
        )
        self.address: str = entry.unique_id or ""
        self.last_read: datetime | None = None
        self.signal: int | None = None
        self._missed = 0

    async def _async_update_data(self) -> BatteryData:
        info = bluetooth.async_last_service_info(self.hass, self.address, connectable=True)
        self.signal = info.rssi if info else None
        lock = self.hass.data.setdefault(LOCK, asyncio.Lock())
        try:
            async with lock:
                data = await self._read()
        except (BleakError, TimeoutError, ProtocolError, OSError) as err:
            self._missed += 1
            if self.data is not None and self._missed <= MAX_MISSED_POLLS:
                _LOGGER.debug("%s: missed poll %s: %r", self.name, self._missed, err)
                return self.data
            raise UpdateFailed(f"Could not read {self.name}: {err!r}") from err
        self._missed = 0
        self.last_read = dt_util.utcnow()
        return data

    async def _read(self) -> BatteryData:
        device = bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)
        if device is None:
            raise BleakError("battery is not in range of a Bluetooth receiver")

        client = await establish_connection(
            BleakClientWithServiceCache, device, self.name, max_attempts=3
        )
        try:
            reply: asyncio.Future[bytes] = self.hass.loop.create_future()
            buffer = bytearray()

            def on_data(_char: object, data: bytearray) -> None:
                buffer.extend(data)
                if not reply.done() and (frame := extract_frame(bytes(buffer))):
                    reply.set_result(frame)

            await client.start_notify(NOTIFY_UUID, on_data)
            await client.write_gatt_char(WRITE_UUID, STATUS_REQUEST, response=True)
            async with asyncio.timeout(REPLY_TIMEOUT):
                return parse_status(await reply)
        finally:
            await client.disconnect()
