"""Test di integrazione dello Step 6a: controller, simulazione, relè, registro, storico."""

from datetime import timedelta

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.ghisa_climate.const import DOMAIN

from tests.test_integration import T_UNIT, _setup_full

GIORNO = "climate.riscaldamento_giorno"
SIM = "switch.riscaldamento_simulazione"
RICHIESTA = "binary_sensor.riscaldamento_giorno_richiesta_calore"
DECISIONE = "sensor.riscaldamento_giorno_decisione"
PRERISCALDO = "switch.riscaldamento_giorno_preriscaldo"
RELAY = "switch.zona_giorno"

START = "2026-11-04 09:00:00+00:00"  # mercoledì 10:00 a Roma


@pytest.fixture
async def setup(hass: HomeAssistant, freezer):
    freezer.move_to(START)
    await hass.config.async_set_time_zone("Europe/Rome")
    entry = await _setup_full(hass)
    return entry.runtime_data


def temp(hass, value, entity="sensor.soggiorno_t"):
    hass.states.async_set(entity, str(value), T_UNIT, force_update=True)


def touch_sensors(hass):
    """Rinfresca tutti i sensori (il tempo congelato avanza: non devono risultare scaduti)."""
    for entity in ("sensor.soggiorno_t", "sensor.camera1_t", "sensor.camera2_t", "sensor.esterno"):
        state = hass.states.get(entity)
        hass.states.async_set(entity, state.state, dict(state.attributes), force_update=True)


async def tick(hass, coordinator, freezer=None, minutes=0):
    if freezer is not None and minutes:
        freezer.tick(timedelta(minutes=minutes))
    touch_sensors(hass)
    await coordinator.async_refresh()
    await hass.async_block_till_done()


async def set_sim(hass, value):
    await hass.services.async_call("switch", "turn_on" if value else "turn_off", {"entity_id": SIM}, blocking=True)
    await hass.async_block_till_done()


# --------------------------------------------------------------- simulazione
async def test_simulation_is_default_and_never_commands_relay(hass, setup):
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    assert hass.states.get(SIM).state == "on"
    temp(hass, 17.0)
    await tick(hass, setup)
    assert hass.states.get(RICHIESTA).state == "on"
    assert hass.states.get(DECISIONE).state == "heating"
    assert hass.states.get(RICHIESTA).attributes["simulation"] is True
    assert turn_on == [] and turn_off == []


async def test_idle_when_warm_enough(hass, setup):
    await tick(hass, setup)  # 20 °C con target 19
    assert hass.states.get(RICHIESTA).state == "off"
    assert hass.states.get(DECISIONE).state == "idle"


# ------------------------------------------------------------- modo reale
async def test_real_mode_commands_relay_and_respects_min_on_time(hass, setup, freezer):
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    await tick(hass, setup)
    # al primo ciclo in modalità reale il sistema prende il controllo: relè spenti esplicitamente
    assert {c.data["entity_id"] for c in turn_off} == {"switch.zona_giorno", "switch.zona_notte"}
    turn_on.clear(); turn_off.clear()

    temp(hass, 17.0)
    await tick(hass, setup)
    assert [c.data["entity_id"] for c in turn_on] == [RELAY]
    hass.states.async_set(RELAY, "on")

    temp(hass, 19.5)  # target 19: sopra target+0.1 ma sotto il bypass (+1 K), acceso da poco
    await tick(hass, setup, freezer, 2)
    assert hass.states.get(DECISIONE).state == "min_time"
    assert turn_off == []

    await tick(hass, setup, freezer, 10)
    assert [c.data["entity_id"] for c in turn_off] == [RELAY]


async def test_frost_forces_heat_even_if_zone_off(hass, setup):
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    await hass.services.async_call("climate", "set_hvac_mode", {"entity_id": GIORNO, "hvac_mode": "off"}, blocking=True)
    temp(hass, 6.0)
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "frost"
    assert RELAY in [c.data["entity_id"] for c in turn_on]


async def test_heartbeat_resends_command(hass, setup, freezer):
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)
    hass.states.async_set(RELAY, "on")
    n = len([c for c in turn_on if c.data["entity_id"] == RELAY])
    await tick(hass, setup, freezer, 5)
    assert len([c for c in turn_on if c.data["entity_id"] == RELAY]) == n  # non ancora
    await tick(hass, setup, freezer, 11)  # >= 15 minuti dall'ultimo comando
    assert len([c for c in turn_on if c.data["entity_id"] == RELAY]) == n + 1


async def test_failed_command_is_retried(hass, setup, freezer):
    calls = []

    async def failing(call):
        calls.append(call)
        raise HomeAssistantError("shelly offline")

    hass.services.async_register("homeassistant", "turn_on", failing)
    async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)
    first = len(calls)
    assert first >= 1
    await tick(hass, setup, freezer, 1)
    assert len(calls) > first  # ritenta al ciclo successivo, senza eccezioni


async def test_entering_simulation_turns_off_relays_we_turned_on(hass, setup):
    async_mock_service(hass, "homeassistant", "turn_on")
    turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)
    turn_off.clear()
    await set_sim(hass, True)
    assert [c.data["entity_id"] for c in turn_off] == [RELAY]


# ---------------------------------------------------------- relè a mano
async def test_external_relay_change_hands_off_until_expiry(hass, setup, freezer):
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)
    hass.states.async_set(RELAY, "on")  # eco del nostro comando
    await hass.async_block_till_done()
    turn_on.clear(); turn_off.clear()

    freezer.tick(timedelta(minutes=1))
    hass.states.async_set(RELAY, "off")  # qualcuno preme il pulsante
    await hass.async_block_till_done()
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "manual_relay"
    assert turn_on == []  # mano libera: non lo riaccendiamo

    await tick(hass, setup, freezer, 30)
    assert hass.states.get(DECISIONE).state == "manual_relay"
    assert turn_on == []

    await tick(hass, setup, freezer, 70)  # oltre max_override (8 h)? no: serve oltre la scadenza
    # la scadenza è la durata massima (8 h) perché non c'è fascia: avanziamo oltre
    freezer.tick(timedelta(hours=8))
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state != "manual_relay"


async def test_choosing_auto_ends_manual_relay_hold(hass, setup, freezer):
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)
    hass.states.async_set(RELAY, "on")
    freezer.tick(timedelta(minutes=1))
    hass.states.async_set(RELAY, "off")  # pulsante fisico
    await hass.async_block_till_done()
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "manual_relay"
    turn_on.clear()
    freezer.tick(timedelta(minutes=11))  # il relè è spento da oltre il tempo minimo
    touch_sensors(hass)
    await hass.services.async_call("climate", "set_hvac_mode", {"entity_id": GIORNO, "hvac_mode": "auto"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(DECISIONE).state == "heating"  # 17 °C con target 19: riprende il controllo
    assert RELAY in [c.data["entity_id"] for c in turn_on]


async def test_cancel_override_service_also_resumes_control(hass, setup, freezer):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)
    hass.states.async_set(RELAY, "on")
    freezer.tick(timedelta(minutes=1))
    hass.states.async_set(RELAY, "off")
    await hass.async_block_till_done()
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "manual_relay"
    freezer.tick(timedelta(minutes=11))
    touch_sensors(hass)
    await hass.services.async_call(DOMAIN, "cancel_override", {"entity_id": GIORNO}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(DECISIONE).state == "heating"


async def test_external_change_ignored_inside_grace_after_our_command(hass, setup, freezer):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)  # comandiamo "on"
    hass.states.async_set(RELAY, "on")  # eco del comando
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(RELAY, "off")  # cambio inatteso ma entro 20 s: non è un pulsante
    await hass.async_block_till_done()
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "heating"


async def test_frost_overrides_manual_relay_hold(hass, setup, freezer):
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)
    hass.states.async_set(RELAY, "on")
    freezer.tick(timedelta(minutes=1))
    hass.states.async_set(RELAY, "off")
    await hass.async_block_till_done()
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "manual_relay"
    turn_on.clear()
    temp(hass, 6.0)
    await tick(hass, setup, freezer, 1)
    assert hass.states.get(DECISIONE).state == "frost"
    assert RELAY in [c.data["entity_id"] for c in turn_on]


# ------------------------------------------------------------- preriscaldo
async def _comfort_evening(hass):
    await hass.services.async_call(
        DOMAIN, "set_schedule", {"entity_id": GIORNO, "schedule": {"wed": [{"start": "17:30", "end": "23:00", "preset": "comfort"}]}},
        blocking=True,
    )


async def test_preheat_starts_before_the_slot_and_can_be_disabled(hass, setup, freezer):
    await _comfort_evening(hass)
    temp(hass, 19.0)
    freezer.move_to("2026-11-04 15:00:00+00:00")  # 16:00 locali: 90 min prima, serve un anticipo di 80
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "idle"

    freezer.move_to("2026-11-04 15:20:00+00:00")  # 70 min prima
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "preheat"
    state = hass.states.get(GIORNO)
    assert state.attributes["reason"] == "preheat"
    assert state.attributes["target_effective"] == 21.0

    await hass.services.async_call("switch", "turn_off", {"entity_id": PRERISCALDO}, blocking=True)
    await tick(hass, setup)
    # già acceso: l'isteresi lo mantiene finché non supera 19,1 °C
    assert hass.states.get(DECISIONE).state == "heating"
    assert hass.states.get(PRERISCALDO).state == "off"
    temp(hass, 19.5)
    await tick(hass, setup, freezer, 11)  # superato anche il tempo minimo di accensione
    assert hass.states.get(DECISIONE).state == "idle"


async def test_no_preheat_to_comfort_when_absent(hass, setup, freezer):
    await _comfort_evening(hass)
    setup.store.set_presence_mode("force_absent")
    temp(hass, 19.0)
    freezer.move_to("2026-11-04 16:00:00+00:00")
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "idle"


# ------------------------------------------------------- registro e storico
async def test_decision_log_records_changes_not_min_time(hass, setup, freezer, hass_ws_client):
    temp(hass, 17.0)
    await tick(hass, setup)
    temp(hass, 22.0)
    await tick(hass, setup, freezer, 1)  # +3 K: bypass overshoot -> idle
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/log", "zone_id": "giorno"})
    events = (await client.receive_json())["result"]["events"]
    assert [(e["heat"], e["reason"]) for e in events[:2]] == [(False, "idle"), (True, "heating")]
    assert all(e["sim"] is True for e in events)
    assert events[1]["temp"] == 17.0


async def test_min_time_is_not_logged(hass, setup, freezer, hass_ws_client):
    temp(hass, 17.0)
    await tick(hass, setup)
    temp(hass, 19.5)  # sopra target+0.1, sotto il bypass: il tempo minimo trattiene
    await tick(hass, setup, freezer, 1)
    assert hass.states.get(DECISIONE).state == "min_time"
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": f"{DOMAIN}/log", "zone_id": "giorno"})
    events = (await client.receive_json())["result"]["events"]
    assert [e["reason"] for e in events] == ["heating", "idle"]  # nessun "min_time"


async def test_log_is_bounded(hass, setup):
    for i in range(300):
        setup.store.log_event({"i": i})
    assert len(setup.store.log()) == 200
    assert setup.store.log()[-1]["i"] == 299


async def test_history_collects_rows_and_survives_flush(hass, setup, freezer):
    for _ in range(14):
        await tick(hass, setup, freezer, 1)
    rows = setup.history.zones["giorno"]
    assert len(rows) >= 2
    ts, t, out, relay, req, target, flags = rows[-1][:7]
    assert t == 20.0 and out == 8.0 and target == 19.0
    assert flags & 4  # simulazione
    await setup.history.async_flush()


async def test_simulation_flag_persists_and_corrupt_log_tolerated(hass, setup):
    await set_sim(hass, False)
    assert setup.store.simulation is False
    setup.store.data["log"] = "rotto"
    await setup.store._store.async_save(setup.store.data)
    from custom_components.ghisa_climate.storage import GhisaStore
    fresh = GhisaStore(hass, setup.config_entry.entry_id)
    await fresh.async_load()
    assert fresh.simulation is False
    assert fresh.log() == []


# ------------------------------------------------------------- opzioni
async def test_advanced_options_saved_and_kept_when_general_edited(hass, setup):
    entry = setup.config_entry
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "advanced"})
    assert result["step_id"] == "advanced"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"on_below": 0.5, "off_above": 0.2, "min_on": 15, "min_off": 12, "preheat_min_per_k": 30,
         "preheat_max": 200, "heartbeat": 10, "history_days": 20},
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "general"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"absence_delay": 45})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "save"})
    await hass.async_block_till_done()
    general = entry.options["general"]
    assert general["on_below"] == 0.5 and general["heartbeat"] == 10 and general["absence_delay"] == 45
    assert entry.runtime_data.control_params.min_on_min == 15


async def test_reload_does_not_duplicate_log_event(hass, setup):
    before = len(setup.store.log())
    await hass.config_entries.async_reload(setup.config_entry.entry_id)
    await hass.async_block_till_done()
    assert len(hass.config_entries.async_entries(DOMAIN)[0].runtime_data.store.log()) == before


async def test_zone_devices_are_linked_to_system_device_without_deprecated_param(hass, setup, caplog):
    from homeassistant.helpers import device_registry as dr

    registry = dr.async_get(hass)
    entry = setup.config_entry
    devices = dr.async_entries_for_config_entry(registry, entry.entry_id)
    system = next(d for d in devices if (DOMAIN, entry.entry_id) in d.identifiers)
    zones = [d for d in devices if d.id != system.id]
    assert len(zones) == 2
    assert all(z.via_device_id == system.id for z in zones)
    assert "via_device" not in caplog.text  # nessun avviso di deprecazione

    # dopo una ricarica il collegamento resta
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    zones = [d for d in dr.async_entries_for_config_entry(registry, entry.entry_id) if d.id != system.id]
    assert all(z.via_device_id == system.id for z in zones)


async def test_command_that_errors_but_takes_effect_is_not_a_manual_change(hass, setup, freezer):
    """Shelly lento (eco mode): il comando riesce ma HA riceve un errore/timeout."""
    slow = {"on": False}

    async def turn_on(call):
        hass.states.async_set(call.data["entity_id"], "on")
        if slow["on"]:
            raise HomeAssistantError("timeout")

    async def turn_off(call):
        hass.states.async_set(call.data["entity_id"], "off")
        if slow["on"]:
            raise HomeAssistantError("timeout")

    hass.services.async_register("homeassistant", "turn_on", turn_on)
    hass.services.async_register("homeassistant", "turn_off", turn_off)
    await set_sim(hass, False)
    await tick(hass, setup)  # primo comando (spento) riuscito: baseline "last_command = off"
    slow["on"] = True
    freezer.tick(timedelta(hours=2))
    temp(hass, 17.0)
    await tick(hass, setup)  # accensione: ha effetto ma il servizio dà errore
    await hass.async_block_till_done()
    assert hass.states.get(RELAY).state == "on"
    assert hass.states.get(DECISIONE).state == "heating"

    freezer.tick(timedelta(hours=2))
    temp(hass, 22.5)
    await tick(hass, setup)  # spegnimento: idem
    await hass.async_block_till_done()
    assert hass.states.get(DECISIONE).state == "idle"
    reasons = [e["reason"] for e in setup.store.log() if e["zone"] == "giorno"]
    assert "manual_relay" not in reasons, reasons


async def test_no_duplicate_log_entries_for_a_real_manual_change(hass, setup, freezer):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await set_sim(hass, False)
    temp(hass, 17.0)
    await tick(hass, setup)
    hass.states.async_set(RELAY, "on")
    freezer.tick(timedelta(minutes=1))
    hass.states.async_set(RELAY, "off")  # pulsante
    await hass.async_block_till_done()
    await tick(hass, setup)
    await tick(hass, setup, freezer, 1)
    reasons = [e["reason"] for e in setup.store.log() if e["zone"] == "giorno"]
    assert reasons.count("manual_relay") == 1, reasons


# ------------------------------------------- tolleranza sensore assente (v0.3.5)
async def _drop_sensor(hass):
    hass.states.async_set("sensor.soggiorno_t", "unavailable")


async def test_short_sensor_dropout_keeps_last_decision(hass, setup, freezer):
    temp(hass, 17.0)
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "heating"
    await _drop_sensor(hass)
    await tick(hass, setup, freezer, 5)  # 5 min senza sensore: si tiene l'ultima temperatura
    assert hass.states.get(DECISIONE).state == "heating"
    await tick(hass, setup, freezer, 5)  # 10 min: ancora entro i 15
    assert hass.states.get(DECISIONE).state == "heating"


async def test_long_sensor_dropout_goes_to_fallback(hass, setup, freezer):
    temp(hass, 17.0)
    await tick(hass, setup)
    await _drop_sensor(hass)
    await tick(hass, setup, freezer, 16)  # oltre la tolleranza di 15 min
    assert hass.states.get(DECISIONE).state == "fallback"


async def test_sensor_hold_zero_means_immediate_fallback(hass, setup, freezer):
    from dataclasses import replace

    setup.general = replace(setup.general, sensor_hold=0)
    temp(hass, 17.0)
    await tick(hass, setup)
    await _drop_sensor(hass)
    await tick(hass, setup, freezer, 1)
    assert hass.states.get(DECISIONE).state == "fallback"


async def test_sensor_recovery_resets_the_hold(hass, setup, freezer):
    temp(hass, 17.0)
    await tick(hass, setup)
    await _drop_sensor(hass)
    await tick(hass, setup, freezer, 10)
    temp(hass, 17.0)  # il sensore torna
    await tick(hass, setup, freezer, 1)
    await _drop_sensor(hass)
    await tick(hass, setup, freezer, 10)  # nuovo buco di 10 min: di nuovo tollerato
    assert hass.states.get(DECISIONE).state == "heating"


# ------------------------------------- salvataggio periodico dello storico (v0.3.6)
async def test_history_is_saved_periodically_while_running(hass, hass_storage, freezer):
    """Con una riga ogni 5 min il salvataggio non deve restare rimandato in eterno."""
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.ghisa_climate.storage import HistoryStore

    freezer.move_to(START)
    store = HistoryStore(hass, "t")
    await store.async_load()
    key = f"{DOMAIN}.t.history"
    base = dt_util.utcnow().timestamp()
    for i in range(0, 150):  # 12 ore e mezza di righe ogni 5 min, senza mai scaricare
        ts = base + i * 300
        store.append("z", [[int(ts), 20.0, 5.0, 0.0, 0.0, 21.0, 2]], ts, 30)
        freezer.tick(timedelta(minutes=5))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        if i == 20:  # dopo circa 100 minuti il file deve già esistere
            assert key in hass_storage, "nessun salvataggio dopo 100 minuti di funzionamento"
            first = len(hass_storage[key]["data"]["zones"]["z"])
            assert first >= 10
    assert len(hass_storage[key]["data"]["zones"]["z"]) > first  # e continua ad aggiornarsi


# ------------------------------------- v0.4: compensazione, modello, esportazione
async def test_climate_compensation_raises_the_chased_target(hass, setup, freezer):
    from dataclasses import replace

    base = float(hass.states.get("sensor.riscaldamento_giorno_target_effettivo").state)
    hass.states.async_set("sensor.esterno", "2.0", T_UNIT, force_update=True)
    temp(hass, base)  # esattamente sul target
    await tick(hass, setup)
    assert hass.states.get(DECISIONE).state == "idle"  # compensazione spenta di default
    setup.general = replace(setup.general, comp_k=0.1, comp_ref=12.0, comp_max=2.0)
    await tick(hass, setup, freezer, 11)
    assert hass.states.get(DECISIONE).state == "heating"  # target inseguito: base + 1,0 °C
    attrs = hass.states.get("sensor.riscaldamento_giorno_target_effettivo").attributes
    assert attrs["compensation"] == 1.0
    assert float(hass.states.get("sensor.riscaldamento_giorno_target_effettivo").state) == base  # il target mostrato non cambia


async def test_compensation_does_not_touch_frost_target(hass, setup, freezer):
    from dataclasses import replace

    setup.general = replace(setup.general, comp_k=0.1)
    hass.states.async_set("sensor.esterno", "0.0", T_UNIT, force_update=True)
    await hass.services.async_call("climate", "set_preset_mode", {"entity_id": GIORNO, "preset_mode": "antigelo"}, blocking=True)
    await tick(hass, setup, freezer, 1)
    assert hass.states.get("sensor.riscaldamento_giorno_target_effettivo").attributes["compensation"] == 0.0


async def test_model_sensor_reports_learned_gain(hass, setup, freezer):
    from tests.test_learning import synth

    base = dt_util.utcnow().timestamp()
    rows = synth(0.6, -0.1)
    shift = int(base // 300 * 300) - rows[-1][0] - 3600
    for r in rows:
        r[0] += shift
    setup.history.zones["giorno"] = rows
    setup._next_model_ts = 0.0
    await tick(hass, setup)
    st = hass.states.get("sensor.riscaldamento_giorno_modello_guadagno")
    assert abs(float(st.state) - 0.6) < 0.03
    assert st.attributes["suggested_preheat_min_per_c"] is not None


async def test_history_export_needs_admin_and_returns_rows(hass, setup, hass_ws_client, hass_read_only_access_token):
    setup.history.zones["giorno"] = [[1, 20.0, 5.0, 0.5, 0.5, 21.0, 2]]
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": f"{DOMAIN}/history", "zone_id": "giorno"})
    res = (await admin.receive_json())["result"]
    # le righe vecchie (7 valori) vengono completate con None: stesse colonne per tutte
    assert res["zones"]["giorno"] == [[1, 20.0, 5.0, 0.5, 0.5, 21.0, 2, None, None, None, None]]
    assert res["columns"][1] == "temperatura_c" and len(res["columns"]) == 11
    reader = await hass_ws_client(hass, hass_read_only_access_token)
    await reader.send_json({"id": 1, "type": f"{DOMAIN}/history", "zone_id": "giorno"})
    assert (await reader.receive_json())["success"] is False


# ------------------------------------- v0.4.1: umidità, sole e vento nello storico
async def test_history_records_humidity_solar_and_wind(hass, setup, freezer):
    from dataclasses import replace

    setup.general = replace(
        setup.general,
        outdoor_humidity_entity="sensor.umid_est",
        solar_entity="sensor.sole",
        wind_entity="sensor.vento",
    )
    from dataclasses import replace as _r

    setup.zones = [_r(z, humidity_sensors=("sensor.umid_zona",)) if z.id == "giorno" else z for z in setup.zones]
    for _ in range(14):
        hass.states.async_set("sensor.umid_zona", "45", {"device_class": "humidity"}, force_update=True)
        hass.states.async_set("sensor.umid_est", "70", force_update=True)
        hass.states.async_set("sensor.sole", "250", force_update=True)
        hass.states.async_set("sensor.vento", "12", force_update=True)
        await tick(hass, setup, freezer, 1)
    row = setup.history.zones["giorno"][-1]
    assert row[8:] == [70.0, 250.0, 12.0]
    assert row[7] == 45.0  # umidità della zona


async def test_history_extras_fall_back_to_weather_entity(hass, setup, freezer):
    from dataclasses import replace

    hass.states.async_set("weather.casa", "sunny", {"temperature": 8, "humidity": 64, "wind_speed": 9.5})
    setup.general = replace(setup.general, weather_entity="weather.casa")
    for _ in range(14):
        await tick(hass, setup, freezer, 1)
    row = setup.history.zones["giorno"][-1]
    assert row[8] == 64.0 and row[10] == 9.5 and row[9] is None  # niente sole dall'entità meteo


async def test_history_extras_missing_are_none_not_zero(hass, setup, freezer):
    for _ in range(14):
        await tick(hass, setup, freezer, 1)
    assert setup.history.zones["giorno"][-1][8:] == [None, None, None]


def test_general_options_keep_the_new_optional_entities():
    from custom_components.ghisa_climate.config_flow import clean_general, general_schema

    schema = general_schema()
    data = schema({"outdoor_humidity_entity": "sensor.a", "solar_entity": "sensor.b", "wind_entity": "sensor.c"})
    cleaned = clean_general(data)
    assert cleaned["outdoor_humidity_entity"] == "sensor.a"
    assert cleaned["solar_entity"] == "sensor.b" and cleaned["wind_entity"] == "sensor.c"
    assert "solar_entity" not in clean_general({"solar_entity": ""})  # campo svuotato: non si salva
