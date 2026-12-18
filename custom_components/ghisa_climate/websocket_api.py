"""API WebSocket usata dalla card: informazioni, schedule e calendario ferie.

Le letture sono aperte a ogni utente autenticato; le scritture richiedono un
amministratore.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .const import (
    DOMAIN,
    GLOBAL_ENTITY_KEYS,
    PRESET_LIMITS,
    PRESETS,
    TARGET_MAX,
    TARGET_MIN,
    ZONE_ENTITY_KEYS,
)
from .coordinator import GhisaCoordinator
from .schedule import DAYS, HOLIDAY_PRESETS, MAX_SLOTS_PER_DAY, SLOT_PRESETS

TYPE_INFO = f"{DOMAIN}/info"
TYPE_SCHEDULE_GET = f"{DOMAIN}/schedule/get"
TYPE_SCHEDULE_SET = f"{DOMAIN}/schedule/set"
TYPE_HOLIDAYS_GET = f"{DOMAIN}/holidays/get"
TYPE_HOLIDAYS_SET = f"{DOMAIN}/holidays/set"
TYPE_LOG = f"{DOMAIN}/log"
TYPE_HISTORY = f"{DOMAIN}/history"


@callback
def async_register_websocket_api(hass: HomeAssistant) -> None:
    for handler in (
        ws_info,
        ws_schedule_get,
        ws_schedule_set,
        ws_holidays_get,
        ws_holidays_set,
        ws_log,
        ws_history,
    ):
        websocket_api.async_register_command(hass, handler)


def _coordinator(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> GhisaCoordinator | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    connection.send_error(msg["id"], "not_loaded", "Riscaldamento Intelligente non è attivo")
    return None


@websocket_api.websocket_command({vol.Required("type"): TYPE_INFO})
@websocket_api.async_response
async def ws_info(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Zone, identificativi delle entità e limiti: tutto ciò che serve alla card."""
    coordinator = _coordinator(hass, connection, msg)
    if coordinator is None:
        return
    entry_id = coordinator.config_entry.entry_id
    registry = er.async_get(hass)

    def lookup(scope: str, keys: dict[str, str]) -> dict[str, str | None]:
        return {
            key: registry.async_get_entity_id(domain, DOMAIN, f"{entry_id}_{scope}_{key}")
            for key, domain in keys.items()
        }

    connection.send_result(
        msg["id"],
        {
            "zones": [
                {
                    "id": zone.id,
                    "name": zone.name,
                    "ignore_presence": zone.ignore_presence,
                    "entities": lookup(zone.id, ZONE_ENTITY_KEYS),
                }
                for zone in coordinator.zones
            ],
            "global_entities": lookup("global", GLOBAL_ENTITY_KEYS),
            "presets": PRESETS,
            "preset_limits": {k: list(v) for k, v in PRESET_LIMITS.items()},
            "slot_presets": list(SLOT_PRESETS),
            "holiday_presets": list(HOLIDAY_PRESETS),
            "days": list(DAYS),
            "max_slots_per_day": MAX_SLOTS_PER_DAY,
            "target_range": [TARGET_MIN, TARGET_MAX],
            "max_override_hours": coordinator.general.max_override,
            "boost_duration_hours": coordinator.general.boost_duration,
            "simulation": coordinator.store.simulation,
        },
    )


@websocket_api.websocket_command(
    {vol.Required("type"): TYPE_SCHEDULE_GET, vol.Required("zone_id"): str}
)
@websocket_api.async_response
async def ws_schedule_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    coordinator = _coordinator(hass, connection, msg)
    if coordinator is None:
        return
    if msg["zone_id"] not in {z.id for z in coordinator.zones}:
        connection.send_error(msg["id"], "unknown_zone", f"Zona sconosciuta: {msg['zone_id']}")
        return
    connection.send_result(msg["id"], {"week": coordinator.store.schedule(msg["zone_id"])})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): TYPE_SCHEDULE_SET,
        vol.Required("zone_id"): str,
        vol.Required("week"): dict,
    }
)
@websocket_api.async_response
async def ws_schedule_set(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    coordinator = _coordinator(hass, connection, msg)
    if coordinator is None:
        return
    try:
        week = await coordinator.async_set_schedule(msg["zone_id"], msg["week"])
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "invalid_schedule", str(err))
        return
    connection.send_result(msg["id"], {"week": week})


@websocket_api.websocket_command({vol.Required("type"): TYPE_HOLIDAYS_GET})
@websocket_api.async_response
async def ws_holidays_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    coordinator = _coordinator(hass, connection, msg)
    if coordinator is None:
        return
    connection.send_result(msg["id"], {"holidays": coordinator.store.holidays()})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): TYPE_HOLIDAYS_SET, vol.Required("holidays"): list}
)
@websocket_api.async_response
async def ws_holidays_set(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    coordinator = _coordinator(hass, connection, msg)
    if coordinator is None:
        return
    try:
        holidays = await coordinator.async_set_holidays(msg["holidays"])
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "invalid_holidays", str(err))
        return
    connection.send_result(msg["id"], {"holidays": holidays})


@websocket_api.websocket_command(
    {vol.Required("type"): TYPE_LOG, vol.Optional("zone_id"): str, vol.Optional("limit", default=50): vol.All(int, vol.Range(min=1, max=200))}
)
@websocket_api.async_response
async def ws_log(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Ultime decisioni del controller (le più recenti per prime)."""
    coordinator = _coordinator(hass, connection, msg)
    if coordinator is None:
        return
    events = coordinator.store.log()
    zone_id = msg.get("zone_id")
    if zone_id:
        events = [e for e in events if e.get("zone") == zone_id]
    connection.send_result(msg["id"], {"events": events[::-1][: msg["limit"]]})


HISTORY_COLUMNS = [
    "inizio_epoch_s",
    "temperatura_c",
    "esterna_c",
    "frazione_rele_acceso",
    "frazione_richiesta",
    "target_c",
    "flags",
    "umidita_zona_pct",
    "umidita_esterna_pct",
    "radiazione_solare",
    "vento",
]


@websocket_api.websocket_command(
    {vol.Required("type"): TYPE_HISTORY, vol.Optional("zone_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Storico a intervalli di 5 minuti (esportazione per l'analisi). Solo amministratori."""
    coordinator = _coordinator(hass, connection, msg)
    if coordinator is None:
        return
    zones = coordinator.history.zones
    zone_id = msg.get("zone_id")
    if zone_id:
        zones = {zone_id: zones.get(zone_id, [])}
    n = len(HISTORY_COLUMNS)
    zones = {z: [r + [None] * (n - len(r)) for r in rows] for z, rows in zones.items()}  # righe vecchie più corte
    connection.send_result(msg["id"], {"columns": HISTORY_COLUMNS, "zones": zones})
