"""Test di integrazione dello Step 5: schedule, ferie, override, boost, WebSocket."""

from datetime import timedelta

import pytest
import voluptuous as vol

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.ghisa_climate.const import DOMAIN

from tests.test_integration import _setup_full

GIORNO = "climate.riscaldamento_giorno"
NOTTE = "climate.riscaldamento_notte"

# Mercoledì 4 novembre 2026, 10:00 a Roma (CET = UTC+1) -> 09:00 UTC
START = "2026-11-04 09:00:00+00:00"

WEEK_WED = {"wed": [{"start": "17:30", "end": "23:00", "preset": "comfort"}]}


@pytest.fixture
async def setup(hass: HomeAssistant, freezer):
    freezer.move_to(START)
    await hass.config.async_set_time_zone("Europe/Rome")
    entry = await _setup_full(hass)
    return entry.runtime_data


async def _refresh(hass, coordinator):
    await coordinator.async_refresh()
    await hass.async_block_till_done()


async def _call(hass, service, entity_id, **data):
    await hass.services.async_call(
        DOMAIN if service in ("boost", "cancel_override", "set_schedule") else "climate",
        service,
        {"entity_id": entity_id, **data},
        blocking=True,
    )


# ------------------------------------------------------------------ schedule
async def test_schedule_drives_target_and_next_change(hass, setup, freezer):
    coordinator = setup
    await _call(hass, "set_schedule", GIORNO, schedule=WEEK_WED)
    state = hass.states.get(GIORNO)
    assert state.attributes["reason"] == "no_schedule"
    assert state.attributes["target_effective"] == 19.0
    # 17:30 locali = 16:30 UTC
    assert state.attributes["next_change"] == "2026-11-04T16:30:00+00:00"
    assert state.attributes["next_preset"] == "comfort"

    freezer.move_to("2026-11-04 17:00:00+00:00")  # 18:00 locali
    await _refresh(hass, coordinator)
    state = hass.states.get(GIORNO)
    assert state.attributes["reason"] == "schedule"
    assert state.attributes["target_effective"] == 21.0
    assert state.attributes["preset_mode"] == "comfort"
    assert state.attributes["temperature"] == 21.0
    assert state.attributes["next_preset"] == "assenza"  # a fine fascia torna al default


async def test_absence_reduces_comfort_except_in_zone_that_ignores_presence(hass, setup, freezer):
    coordinator = setup
    for zone in (GIORNO, NOTTE):
        await _call(hass, "set_schedule", zone, schedule=WEEK_WED)
    freezer.move_to("2026-11-04 17:00:00+00:00")
    coordinator.store.set_presence_mode("force_absent")
    await _refresh(hass, coordinator)
    assert hass.states.get(GIORNO).attributes["reason"] == "absence"
    assert hass.states.get(GIORNO).attributes["target_effective"] == 19.0
    assert hass.states.get(NOTTE).attributes["reason"] == "schedule"  # ignora la presenza
    assert hass.states.get(NOTTE).attributes["target_effective"] == 21.0


async def test_invalid_schedule_service_is_rejected(hass, setup):
    with pytest.raises(ServiceValidationError):
        await _call(hass, "set_schedule", GIORNO, schedule={"wed": [{"start": "22:00", "end": "06:00", "preset": "comfort"}]})


async def test_next_change_sensor_is_timestamp(hass, setup):
    await _call(hass, "set_schedule", GIORNO, schedule=WEEK_WED)
    state = hass.states.get("sensor.riscaldamento_giorno_prossimo_cambio")
    assert state.state == "2026-11-04T16:30:00+00:00"
    assert state.attributes["device_class"] == "timestamp"


# ---------------------------------------------------------------------- boost
async def test_boost_default_is_comfort_for_two_hours(hass, setup):
    await _call(hass, "boost", GIORNO)
    state = hass.states.get(GIORNO)
    assert state.attributes["reason"] == "manual"
    assert state.attributes["target_effective"] == 21.0
    assert state.attributes["override_source"] == "boost"
    assert state.attributes["override_until"] == "2026-11-04T11:00:00+00:00"  # +2 h


async def test_boost_duration_is_capped_at_max_override(hass, setup):
    await _call(hass, "boost", GIORNO, duration=20)
    assert hass.states.get(GIORNO).attributes["override_until"] == "2026-11-04T17:00:00+00:00"  # +8 h


async def test_boost_with_temperature_and_until_next_change(hass, setup):
    await _call(hass, "set_schedule", GIORNO, schedule=WEEK_WED)
    await _call(hass, "boost", GIORNO, temperature=23.5, until_next_change=True)
    state = hass.states.get(GIORNO)
    assert state.attributes["target_effective"] == 23.5
    assert state.attributes["override_until"] == "2026-11-04T16:30:00+00:00"


async def test_boost_rejects_temperature_and_preset_together(hass, setup):
    with pytest.raises(ServiceValidationError):
        await _call(hass, "boost", GIORNO, temperature=22, preset="comfort")


async def test_boost_rejects_out_of_range_temperature(hass, setup):
    with pytest.raises((ServiceValidationError, vol.Invalid)):
        await _call(hass, "boost", GIORNO, temperature=40)


async def test_boost_fails_when_zone_is_off(hass, setup):
    await _call(hass, "set_hvac_mode", NOTTE, hvac_mode="off")
    with pytest.raises(ServiceValidationError):
        await _call(hass, "boost", NOTTE)


async def test_override_expires(hass, setup, freezer):
    coordinator = setup
    await _call(hass, "boost", GIORNO)
    assert hass.states.get(GIORNO).attributes["override_active"] is True
    freezer.move_to("2026-11-04 11:01:00+00:00")
    await _refresh(hass, coordinator)
    state = hass.states.get(GIORNO)
    assert state.attributes["override_active"] is False
    assert state.attributes["reason"] == "no_schedule"


async def test_cancel_override(hass, setup):
    await _call(hass, "boost", GIORNO)
    await _call(hass, "cancel_override", GIORNO)
    assert hass.states.get(GIORNO).attributes["override_active"] is False


# ------------------------------------------------------------- set_temperature
async def test_set_temperature_creates_override_until_next_change(hass, setup):
    await _call(hass, "set_schedule", GIORNO, schedule=WEEK_WED)
    await _call(hass, "set_temperature", GIORNO, temperature=22.5)
    state = hass.states.get(GIORNO)
    assert state.attributes["temperature"] == 22.5
    assert state.attributes["override_source"] == "manual"
    assert state.attributes["override_until"] == "2026-11-04T16:30:00+00:00"
    assert state.attributes["preset_mode"] is None  # target numerico, nessun preset


async def test_set_temperature_with_empty_schedule_uses_max_duration(hass, setup):
    await _call(hass, "set_temperature", GIORNO, temperature=22.0)
    assert hass.states.get(GIORNO).attributes["override_until"] == "2026-11-04T17:00:00+00:00"


async def test_set_temperature_leaves_hold_mode(hass, setup):
    await _call(hass, "set_preset_mode", GIORNO, preset_mode="comfort")
    assert hass.states.get(GIORNO).state == "heat"
    await _call(hass, "set_temperature", GIORNO, temperature=20.0)
    state = hass.states.get(GIORNO)
    assert state.state == "auto"
    assert state.attributes["target_effective"] == 20.0


async def test_set_temperature_below_frost_floor_is_clamped(hass, setup):
    await _call(hass, "set_temperature", GIORNO, temperature=5.0)
    assert hass.states.get(GIORNO).attributes["target_effective"] == 7.0  # antigelo


async def test_preset_choice_clears_override(hass, setup):
    await _call(hass, "boost", GIORNO)
    await _call(hass, "set_preset_mode", GIORNO, preset_mode="notte")
    state = hass.states.get(GIORNO)
    assert state.attributes["override_active"] is False
    assert state.attributes["target_effective"] == 19.0


# ----------------------------------------------------------------- WebSocket
async def test_ws_info(hass, setup, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ghisa_climate/info"})
    msg = await client.receive_json()
    assert msg["success"]
    result = msg["result"]
    zones = {z["id"]: z for z in result["zones"]}
    assert set(zones) == {"giorno", "notte"}
    assert zones["giorno"]["entities"]["climate"] == GIORNO
    assert zones["giorno"]["entities"]["next_change"] == "sensor.riscaldamento_giorno_prossimo_cambio"
    assert zones["notte"]["entities"]["preset_antigelo"] == "number.riscaldamento_notte_temp_antigelo"
    assert all(v for v in zones["giorno"]["entities"].values())  # nessuna entità mancante
    assert result["global_entities"]["presence"] == "binary_sensor.riscaldamento_presenza"
    assert result["max_override_hours"] == 8 and result["boost_duration_hours"] == 2


async def test_ws_schedule_roundtrip_and_validation(hass, setup, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ghisa_climate/schedule/set", "zone_id": "giorno", "week": WEEK_WED})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["week"]["wed"][0]["preset"] == "comfort"

    await client.send_json({"id": 2, "type": "ghisa_climate/schedule/get", "zone_id": "giorno"})
    msg = await client.receive_json()
    assert msg["result"]["week"]["wed"] == WEEK_WED["wed"] and msg["result"]["week"]["mon"] == []

    await client.send_json({"id": 3, "type": "ghisa_climate/schedule/set", "zone_id": "giorno",
                            "week": {"wed": [{"start": "10:00", "end": "09:00", "preset": "comfort"}]}})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "invalid_schedule"

    await client.send_json({"id": 4, "type": "ghisa_climate/schedule/get", "zone_id": "cantina"})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "unknown_zone"


async def test_ws_writes_require_admin(hass, setup, hass_ws_client, hass_read_only_access_token):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json({"id": 1, "type": "ghisa_climate/schedule/set", "zone_id": "giorno", "week": WEEK_WED})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "unauthorized"
    # la lettura resta consentita
    await client.send_json({"id": 2, "type": "ghisa_climate/schedule/get", "zone_id": "giorno"})
    assert (await client.receive_json())["success"]


async def test_ws_holidays_drive_target(hass, setup, hass_ws_client, freezer):
    coordinator = setup
    client = await hass_ws_client(hass)
    holidays = [{"start_date": "2026-11-01", "end_date": "2026-11-10", "preset": "ferie", "zones": ["giorno"]}]
    await client.send_json({"id": 1, "type": "ghisa_climate/holidays/set", "holidays": holidays})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["holidays"][0]["id"]

    giorno = hass.states.get(GIORNO)
    assert (giorno.attributes["reason"], giorno.attributes["target_effective"]) == ("holiday", 17.0)
    assert hass.states.get(NOTTE).attributes["reason"] == "no_schedule"  # zona non coinvolta

    # le ferie battono la fascia, il boost batte le ferie
    await _call(hass, "boost", GIORNO)
    assert hass.states.get(GIORNO).attributes["reason"] == "manual"
    await _call(hass, "cancel_override", GIORNO)

    freezer.move_to("2026-11-11 09:00:00+00:00")  # ferie finite
    await _refresh(hass, coordinator)
    assert hass.states.get(GIORNO).attributes["reason"] == "no_schedule"


async def test_ws_holidays_validation(hass, setup, hass_ws_client):
    client = await hass_ws_client(hass)
    bad = [{"start_date": "2026-11-10", "end_date": "2026-11-01"}]
    await client.send_json({"id": 1, "type": "ghisa_climate/holidays/set", "holidays": bad})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "invalid_holidays"
    unknown_zone = [{"start_date": "2026-11-01", "end_date": "2026-11-02", "zones": ["cantina"]}]
    await client.send_json({"id": 2, "type": "ghisa_climate/holidays/set", "holidays": unknown_zone})
    assert (await client.receive_json())["error"]["code"] == "invalid_holidays"


# ---------------------------------------------------------------- persistenza
async def test_schedule_holidays_and_override_survive_reload(hass, setup, hass_ws_client):
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    client = await hass_ws_client(hass)
    await _call(hass, "set_schedule", GIORNO, schedule=WEEK_WED)
    await client.send_json({"id": 1, "type": "ghisa_climate/holidays/set",
                            "holidays": [{"start_date": "2027-01-01", "end_date": "2027-01-05"}]})
    assert (await client.receive_json())["success"]
    await _call(hass, "boost", NOTTE)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = entry.runtime_data
    assert coordinator.store.schedule("giorno")["wed"] == WEEK_WED["wed"]
    assert coordinator.store.holidays()[0]["end_date"] == "2027-01-05"
    assert coordinator.store.override("notte") is not None
    assert hass.states.get(NOTTE).attributes["override_active"] is True


async def test_corrupt_storage_does_not_prevent_startup(hass, hass_storage, freezer):
    freezer.move_to(START)
    hass_storage["ghisa_climate.test"] = {
        "version": 1,
        "key": "ghisa_climate.test",
        "data": {
            "presence_mode": "boh",
            "holidays": "non una lista",
            "zones": {"giorno": {"schedule": {"mon": [{"start": "x"}]}, "override": {"until": "ieri"}}},
        },
    }
    from custom_components.ghisa_climate.storage import GhisaStore

    store = GhisaStore(hass, "test")
    await store.async_load()
    assert store.presence_mode == "auto"
    assert store.holidays() == []
    assert store.schedule("giorno")["mon"] == []
    assert store.override("giorno") is None


async def test_removed_zone_data_is_pruned(hass, setup):
    coordinator = setup
    await coordinator.async_set_holidays(
        [{"start_date": "2026-11-01", "end_date": "2026-11-02", "zones": ["notte"]}]
    )
    coordinator.store.prune({"giorno"})
    assert coordinator.store.holidays() == []
    assert "notte" not in coordinator.store.data["zones"]
