"""GenixGreen Battery over Bluetooth."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import GenixGreenConfigEntry, GenixGreenCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: GenixGreenConfigEntry) -> bool:
    """Set up one battery."""
    coordinator = GenixGreenCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GenixGreenConfigEntry) -> bool:
    """Unload one battery."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
