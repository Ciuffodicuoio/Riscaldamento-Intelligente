"""Riscaldamento Intelligente: controllo predittivo per termosifoni in ghisa."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import GhisaConfigEntry, GhisaCoordinator
from .storage import GhisaStore, HistoryStore
from .websocket_api import async_register_websocket_api

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registra l'API WebSocket (una sola volta per avvio di HA)."""
    async_register_websocket_api(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GhisaConfigEntry) -> bool:
    """Prepara storage, coordinatore e piattaforme."""
    store = GhisaStore(hass, entry.entry_id)
    await store.async_load()

    history = HistoryStore(hass, entry.entry_id)
    await history.async_load()

    coordinator = GhisaCoordinator(hass, entry, store, history)
    valid_zone_ids = {zone.id for zone in coordinator.zones}
    store.prune(valid_zone_ids)
    history.prune(valid_zone_ids)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    _async_remove_stale_devices(hass, entry, coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(coordinator.async_start_listeners())
    entry.async_on_unload(store.async_flush)
    entry.async_on_unload(history.async_flush)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GhisaConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_options_updated(hass: HomeAssistant, entry: GhisaConfigEntry) -> None:
    """Ricarica l'integrazione quando cambiano le opzioni (zone, sensori...)."""
    hass.config_entries.async_schedule_reload(entry.entry_id)


def _async_remove_stale_devices(
    hass: HomeAssistant, entry: GhisaConfigEntry, coordinator: GhisaCoordinator
) -> None:
    """Rimuove i dispositivi (e le entità) delle zone eliminate dalla configurazione."""
    valid = {entry.entry_id} | {
        f"{entry.entry_id}_{zone.id}" for zone in coordinator.zones
    }
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        identifiers = {ident for domain, ident in device.identifiers if domain == DOMAIN}
        if identifiers and not identifiers & valid:
            registry.async_remove_device(device.id)
