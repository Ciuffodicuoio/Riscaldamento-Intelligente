"""Riscaldamento Intelligente: controllo predittivo per termosifoni in ghisa."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import CARD_VERSION, DOMAIN, FRONTEND_CARD_FILE, FRONTEND_URL_PATH, NAME
from .coordinator import GhisaConfigEntry, GhisaCoordinator
from .storage import GhisaStore, HistoryStore
from .websocket_api import async_register_websocket_api

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_LOGGER = logging.getLogger(__name__)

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
    await _async_register_card(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve il JS della card e lo carica in automatico nel frontend.

    Senza questa registrazione bisognerebbe aggiungere a mano una risorsa
    Lovelace. Se il frontend non è presente (installazioni senza interfaccia)
    il file resta comunque disponibile e non si segnala nulla.
    """
    if hass.http is None:
        return
    folder = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL_PATH, str(folder), cache_headers=False)]
    )
    try:
        from homeassistant.components.frontend import add_extra_js_url

        add_extra_js_url(
            hass, f"{FRONTEND_URL_PATH}/{FRONTEND_CARD_FILE}?v={CARD_VERSION}"
        )
    except (ImportError, KeyError):
        _LOGGER.debug("Frontend non disponibile: la card non viene caricata in automatico")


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
    _async_register_devices(hass, entry, coordinator)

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


def _async_register_devices(
    hass: HomeAssistant, entry: GhisaConfigEntry, coordinator: GhisaCoordinator
) -> None:
    """Crea il dispositivo di sistema e collega le zone con `via_device_id`.

    Il parametro `via_device` è deprecato (non funzionerà più da HA 2027.8):
    si registra prima il dispositivo padre e si assegna il suo id ai figli.
    """
    registry = dr.async_get(hass)
    parent = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=NAME,
        manufacturer=NAME,
        model="Sistema",
    )
    for zone in coordinator.zones:
        child = registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, f"{entry.entry_id}_{zone.id}")},
            name=f"Riscaldamento {zone.name}",
            manufacturer=NAME,
            model="Zona",
        )
        if child.via_device_id != parent.id:
            registry.async_update_device(child.id, via_device_id=parent.id)
