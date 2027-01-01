"""Tests with replies recorded from a real QDT30WD battery (from the aiobmsble project)."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from bleak.exc import BleakError
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_component,
)

from custom_components.genixgreen_ble.const import DOMAIN, SERVICE_UUID, WRITE_UUID
from custom_components.genixgreen_ble.protocol import (
    STATUS_REQUEST,
    ProtocolError,
    extract_frame,
    parse_status,
)
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER, ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

FRAME = (
    b"~E101460020A442100CF60CF40CF50CF50CF50CF50CF60CF60CF50CF40CF50CF50CF60CF40CF50CF506003E003"
    b"E003E003E0040003FFEEB14BB23CD1C27F2002B5A64000000000000000011F90003C5250000117B0003A22ED9C2\r"
)
# From a 314 Ah QDT31WD battery.
FRAME_314 = (
    b"~E103460020A442100CF10CF20CF10CF10CF20CF10CF20CF20CF00CF10CF10CF10CF10CF10CF20CF2060049004"
    b"900490049004D004AFAA414B567B71C8013002B516400000000000000003891000BD9B90000373F000B58C4DA39\r"
)
ADDR = "F8:5B:1B:F0:3B:76"
NAME = "QDT31WD00048264"
CO = "custom_components.genixgreen_ble.coordinator"


@pytest.fixture(autouse=True)
def _custom(hass, enable_custom_integrations):
    """Load the integration without real Bluetooth."""
    mock_component(hass, "bluetooth")
    mock_component(hass, "bluetooth_adapters")


def make_client(reply=FRAME):
    client = MagicMock(disconnect=AsyncMock())

    async def start(_uuid, callback):
        client.callback = callback

    async def write(_uuid, _data, response):
        for i in range(0, len(reply), 20):
            client.callback(None, bytearray(reply[i : i + 20]))

    client.start_notify = AsyncMock(side_effect=start)
    client.write_gatt_char = AsyncMock(side_effect=write)
    return client


async def add(hass, client, address=ADDR):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=address, title=NAME)
    entry.add_to_hass(hass)
    connect = AsyncMock(return_value=client)
    patches = (
        patch(f"{CO}.establish_connection", connect),
        patch(f"{CO}.bluetooth.async_last_service_info", return_value=MagicMock(rssi=-70)),
        patch(f"{CO}.bluetooth.async_ble_device_from_address", return_value=MagicMock()),
    )
    for p in patches:
        p.start()
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, connect


@pytest.fixture(autouse=True)
def _stop_patches():
    yield
    patch.stopall()


def test_protocol():
    assert STATUS_REQUEST == b"~E10046420000FD9A\r"
    data = parse_status(FRAME)
    assert (data.voltage, data.current, data.soc, data.soh, data.cycles) == (53.07, -2.77, 90, 100, 43)
    assert data.remaining_ah == 91.65 and len(data.cells) == 16 and data.cell_difference == 2
    assert data.temperatures == (22, 22, 22, 22, 24, 23)
    assert extract_frame(b"junk" + FRAME[:-1]) is None
    assert extract_frame(b"junk" + FRAME + b"~") == FRAME


def test_protocol_314ah():
    data = parse_status(FRAME_314)
    assert (data.pack, data.soc, data.cycles) == (3, 81, 43)
    assert (data.remaining_ah, data.full_ah) == (265.51, 327.87)
    assert (data.charged_kwh, data.discharged_kwh) == (776.633, 743.62)
    assert data.runtime == 19.35
    assert (data.status_code, data.stored_kwh) == ("000000000000", 13.59)
    assert (data.lowest_cell, data.highest_cell) == (9, 2)
    assert replace(data, current=0.0).runtime is None
    assert replace(data, current=5.0).runtime is None


@pytest.mark.parametrize("bad", [b"~\r", FRAME[:40] + b"0" + FRAME[41:], FRAME[:60] + b"\r", b"~" + b"zz" * 30 + b"\r"])
def test_bad_frames(bad):
    with pytest.raises(ProtocolError):
        parse_status(bad)


async def test_sensors_and_unload(hass):
    client = make_client()
    entry, _ = await add(hass, client)
    assert entry.state is ConfigEntryState.LOADED
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert len(entities) == 43
    base = "sensor.qdt31wd00048264_"
    expected = {"battery": "90", "voltage": "53.07", "current": "-2.77", "power": "-147.0", "cell_1": "3.318",
                "cell_difference": "2", "cycles": "43", "ambient_temperature": "24", "board_temperature": "23",
                "cell_temperature_1": "22", "remaining_capacity": "91.65", "health": "100", "full_capacity": "102.26",
                "energy_charged": "247.077", "energy_discharged": "238.126", "pack_number": "1", "runtime": "33.09",
                "stored_energy": "4.69", "lowest_cell": "2", "highest_cell": "1", "status_code": "000000000000",
                "signal_strength": "-70"}
    for key, value in expected.items():
        assert hass.states.get(base + key).state == value, key
    client.write_gatt_char.assert_awaited_once_with(WRITE_UUID, STATUS_REQUEST, response=True)
    client.disconnect.assert_awaited_once()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_missed_polls_then_recovery(hass):
    _, connect = await add(hass, make_client())
    connect.side_effect = BleakError("weak")
    now = dt_util.utcnow()

    async def tick(n):
        async_fire_time_changed(hass, now + timedelta(seconds=62 * n))
        await hass.async_block_till_done(wait_background_tasks=True)
        return hass.states.get("sensor.qdt31wd00048264_battery").state

    last = hass.states.get("sensor.qdt31wd00048264_last_reading").state
    assert [await tick(1), await tick(2), await tick(3)] == ["90", "90", "unavailable"]
    assert hass.states.get("sensor.qdt31wd00048264_last_reading").state == last
    assert hass.states.get("sensor.qdt31wd00048264_signal_strength").state == "-70"
    connect.side_effect = None
    assert await tick(5) == "90"


async def test_retry_when_unreadable_and_disconnects(hass):
    client = make_client(FRAME[:40] + b"0" + FRAME[41:])
    entry, _ = await add(hass, client)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    client.disconnect.assert_awaited()


def info(name=NAME, address=ADDR, uuids=(SERVICE_UUID,)):
    i = MagicMock(address=address, service_uuids=list(uuids))
    i.name = name
    return i


async def test_discovery_flow(hass):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=info())
    assert r["step_id"] == "confirm"
    with patch("custom_components.genixgreen_ble.async_setup_entry", return_value=True):
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["title"] == NAME and r["result"].unique_id == ADDR
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=info())
    assert r["reason"] == "already_configured"


async def test_user_flow(hass):
    target = "custom_components.genixgreen_ble.config_flow.async_discovered_service_info"
    with patch(target, return_value=[info("Govee", "AA", ())]):
        r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert r["reason"] == "no_devices_found"
    with patch(target, return_value=[info()]), patch("custom_components.genixgreen_ble.async_setup_entry", return_value=True):
        r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"address": ADDR})
    assert r["title"] == NAME
