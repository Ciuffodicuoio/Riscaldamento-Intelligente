"""Test di integrazione: config flow, options flow, setup e comportamento entità."""

import json
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.ghisa_climate.const import DOMAIN

COMPONENT = Path(__file__).parent.parent / "custom_components" / "ghisa_climate"

T_UNIT = {"unit_of_measurement": "°C", "device_class": "temperature"}
H_UNIT = {"unit_of_measurement": "%", "device_class": "humidity"}


# ----------------------------------------------------------------- traduzioni
def _keys(node, prefix=""):
    out = set()
    if isinstance(node, dict):
        for k, v in node.items():
            out |= _keys(v, f"{prefix}.{k}" if prefix else k)
    else:
        out.add(prefix)
    return out


def test_translations_have_same_keys():
    it = json.loads((COMPONENT / "translations" / "it.json").read_text())
    en = json.loads((COMPONENT / "translations" / "en.json").read_text())
    assert _keys(it) == _keys(en)


def test_manifest_is_valid():
    manifest = json.loads((COMPONENT / "manifest.json").read_text())
    assert manifest["domain"] == DOMAIN
    assert manifest["config_flow"] is True
    assert manifest["requirements"] == []


# --------------------------------------------------------------------- helper
async def _create_entry(hass: HomeAssistant):
    hass.states.async_set("person.persona_1", "home")
    hass.states.async_set("person.persona_2", "home")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "presence_entities": ["person.persona_1", "person.persona_2"],
            "absence_delay": 30,
            "outdoor_entity": "sensor.esterno",
            "weather_entity": "weather.casa",
            "sensor_validity": 90,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return hass.config_entries.async_entries(DOMAIN)[0]


async def _add_zone(hass, entry, *, name, switch, sensors, windows=(), humidity=(), ignore=False):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_add"}
    )
    assert result["step_id"] == "zone_basic"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": name,
            "switch": switch,
            "temp_sensors": list(sensors),
            "ignore_presence": ignore,
        },
    )
    if len(sensors) > 1:
        assert result["step_id"] == "zone_weights"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {s: 1.0 for s in sensors}
        )
    assert result["step_id"] == "zone_extra"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "humidity_sensors": list(humidity),
            "windows": list(windows),
            "window_open_delay": 2,
            "window_close_delay": 1,
        },
    )
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


def _set_sensors(hass):
    hass.states.async_set("sensor.esterno", "8.0", T_UNIT)
    hass.states.async_set("weather.casa", "sunny", {"temperature": 9.0, "temperature_unit": "°C"})
    hass.states.async_set("sensor.soggiorno_t", "20.0", T_UNIT)
    hass.states.async_set("sensor.soggiorno_h", "50", H_UNIT)
    hass.states.async_set("sensor.camera1_t", "18.0", T_UNIT)
    hass.states.async_set("sensor.camera2_t", "20.0", T_UNIT)
    hass.states.async_set("switch.zona_giorno", "off")
    hass.states.async_set("switch.zona_notte", "off")
    hass.states.async_set("binary_sensor.finestra_soggiorno", "off")


async def _setup_full(hass):
    _set_sensors(hass)
    entry = await _create_entry(hass)
    await _add_zone(
        hass, entry, name="Giorno", switch="switch.zona_giorno",
        sensors=["sensor.soggiorno_t"], humidity=["sensor.soggiorno_h"],
        windows=["binary_sensor.finestra_soggiorno"],
    )
    await _add_zone(
        hass, entry, name="Notte", switch="switch.zona_notte",
        sensors=["sensor.camera1_t", "sensor.camera2_t"], ignore=True,
    )
    await hass.async_block_till_done()
    return entry


# --------------------------------------------------------------------- test
async def test_config_flow_creates_entry_without_zones(hass: HomeAssistant):
    entry = await _create_entry(hass)
    assert entry.options["zones"] == []
    assert entry.options["general"]["absence_delay"] == 30
    assert entry.state.value == "loaded"


async def test_single_instance(hass: HomeAssistant):
    await _create_entry(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_zone_validation_errors(hass: HomeAssistant):
    entry = await _create_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_add"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "  ", "switch": "switch.a", "temp_sensors": []},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"name": "name_invalid", "temp_sensors": "no_sensors"}


async def test_entities_created_with_expected_ids(hass: HomeAssistant):
    await _setup_full(hass)
    reg = er.async_get(hass)
    for entity_id in (
        "climate.riscaldamento_giorno",
        "climate.riscaldamento_notte",
        "binary_sensor.riscaldamento_presenza",
    ):
        assert reg.async_get(entity_id) is not None, entity_id
    # 5 preset x 2 zone
    numbers = [e for e in reg.entities.values() if e.platform == DOMAIN and e.domain == "number"]
    assert len(numbers) == 10


async def test_control_temperature_and_target(hass: HomeAssistant):
    await _setup_full(hass)
    giorno = hass.states.get("climate.riscaldamento_giorno")
    notte = hass.states.get("climate.riscaldamento_notte")
    assert giorno.attributes["current_temperature"] == 20.0
    assert notte.attributes["current_temperature"] == 19.0  # media 18 e 20
    assert giorno.state == "auto"
    assert giorno.attributes["target_effective"] == 19.0  # nessuna fascia -> assenza
    assert giorno.attributes["reason"] == "no_schedule"
    assert giorno.attributes["preset_mode"] == "assenza"


async def test_relay_state_drives_hvac_action(hass: HomeAssistant):
    await _setup_full(hass)
    assert hass.states.get("climate.riscaldamento_giorno").attributes["hvac_action"] == "idle"
    hass.states.async_set("switch.zona_giorno", "on")
    await hass.async_block_till_done()
    coordinator = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("climate.riscaldamento_giorno").attributes["hvac_action"] == "heating"


async def test_set_preset_switches_to_manual(hass: HomeAssistant):
    await _setup_full(hass)
    await hass.services.async_call(
        "climate", "set_preset_mode",
        {"entity_id": "climate.riscaldamento_giorno", "preset_mode": "comfort"},
        blocking=True,
    )
    state = hass.states.get("climate.riscaldamento_giorno")
    assert state.state == "heat"
    assert state.attributes["target_effective"] == 21.0
    assert state.attributes["reason"] == "manual"


async def test_turn_off_gives_frost_target(hass: HomeAssistant):
    await _setup_full(hass)
    await hass.services.async_call(
        "climate", "set_hvac_mode",
        {"entity_id": "climate.riscaldamento_notte", "hvac_mode": "off"},
        blocking=True,
    )
    state = hass.states.get("climate.riscaldamento_notte")
    assert state.state == "off"
    assert state.attributes["target_effective"] == 7.0
    assert state.attributes["reason"] == "off"


async def test_changing_preset_number_updates_target(hass: HomeAssistant):
    await _setup_full(hass)
    reg = er.async_get(hass)
    number_id = next(
        e.entity_id for e in reg.entities.values()
        if e.platform == DOMAIN and e.unique_id.endswith("giorno_preset_assenza")
    )
    await hass.services.async_call(
        "number", "set_value", {"entity_id": number_id, "value": 18.5}, blocking=True
    )
    assert hass.states.get("climate.riscaldamento_giorno").attributes["target_effective"] == 18.5


async def test_out_of_range_preset_is_rejected(hass: HomeAssistant):
    import pytest
    import voluptuous as vol
    from homeassistant.exceptions import ServiceValidationError

    await _setup_full(hass)
    reg = er.async_get(hass)
    number_id = next(
        e.entity_id for e in reg.entities.values()
        if e.platform == DOMAIN and e.unique_id.endswith("giorno_preset_antigelo")
    )
    with pytest.raises((ServiceValidationError, vol.Invalid)):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": number_id, "value": 20}, blocking=True
        )


async def test_forced_absence_and_presence_sensor(hass: HomeAssistant):
    await _setup_full(hass)
    reg = er.async_get(hass)
    select_id = next(
        e.entity_id for e in reg.entities.values()
        if e.platform == DOMAIN and e.domain == "select"
    )
    await hass.services.async_call(
        "select", "select_option", {"entity_id": select_id, "option": "force_absent"}, blocking=True
    )
    assert hass.states.get("binary_sensor.riscaldamento_presenza").state == "off"


async def test_outdoor_fallback_chain(hass: HomeAssistant):
    await _setup_full(hass)
    reg = er.async_get(hass)
    temp_id = next(e.entity_id for e in reg.entities.values()
                   if e.platform == DOMAIN and e.unique_id.endswith("outdoor_temperature"))
    src_id = next(e.entity_id for e in reg.entities.values()
                  if e.platform == DOMAIN and e.unique_id.endswith("outdoor_source"))
    assert float(hass.states.get(temp_id).state) == 8.0
    assert hass.states.get(src_id).state == "primary"

    hass.states.async_set("sensor.esterno", "unavailable")
    coordinator = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert float(hass.states.get(temp_id).state) == 9.0
    assert hass.states.get(src_id).state == "weather"


async def test_invalid_and_fahrenheit_sensors(hass: HomeAssistant):
    await _setup_full(hass)
    coordinator = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    hass.states.async_set("sensor.camera1_t", "unavailable")
    hass.states.async_set("sensor.camera2_t", "68", {"unit_of_measurement": "°F", "device_class": "temperature"})
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    notte = hass.states.get("climate.riscaldamento_notte")
    assert notte.attributes["current_temperature"] == 20.0  # 68 °F = 20 °C, un solo sensore valido
    assert notte.attributes["valid_sensors"] == 1
    assert notte.attributes["total_sensors"] == 2


async def test_removing_a_zone_removes_its_device(hass: HomeAssistant):
    entry = await _setup_full(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "zone_remove"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"zone": "notte"})
    assert result["step_id"] == "zone_remove_confirm"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "save"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("climate.riscaldamento_notte") is None
    assert hass.states.get("climate.riscaldamento_giorno") is not None
    names = {d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert "Riscaldamento Notte" not in names


async def test_unload_and_reload(hass: HomeAssistant):
    entry = await _setup_full(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state.value == "not_loaded"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("climate.riscaldamento_giorno") is not None


async def test_entity_ids_do_not_depend_on_ui_language(hass: HomeAssistant):
    """Gli entity_id devono restare identici con HA in italiano (la card li usa)."""
    hass.config.language = "it"
    await _setup_full(hass)
    reg = er.async_get(hass)
    ids = {e.entity_id for e in reg.entities.values() if e.platform == DOMAIN}
    assert "climate.riscaldamento_giorno" in ids
    assert "binary_sensor.riscaldamento_presenza" in ids
    assert "sensor.riscaldamento_giorno_temperatura_controllo" in ids
    # ma il nome mostrato è tradotto
    state = hass.states.get("sensor.riscaldamento_giorno_temperatura_controllo")
    assert state.attributes["friendly_name"] == "Riscaldamento Giorno Temperatura di controllo"


async def test_edit_zone_keeps_id_and_updates_sensors(hass: HomeAssistant):
    entry = await _setup_full(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "zone_edit"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"zone": "giorno"})
    assert result["step_id"] == "zone_basic"
    hass.states.async_set("sensor.soggiorno2_t", "22.0", T_UNIT)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "Soggiorno", "switch": "switch.zona_giorno",
         "temp_sensors": ["sensor.soggiorno_t", "sensor.soggiorno2_t"], "ignore_presence": False},
    )
    assert result["step_id"] == "zone_weights"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"sensor.soggiorno_t": 1.0, "sensor.soggiorno2_t": 3.0}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"humidity_sensors": [], "windows": [], "window_open_delay": 2, "window_close_delay": 1},
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "save"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    zones = {z["id"]: z for z in entry.options["zones"]}
    assert set(zones) == {"giorno", "notte"}
    assert zones["giorno"]["name"] == "Soggiorno"
    state = hass.states.get("climate.riscaldamento_giorno")  # id invariato
    assert state is not None
    # media pesata: (20*1 + 22*3) / 4 = 21.5
    assert state.attributes["current_temperature"] == 21.5


async def test_duplicate_zone_name_rejected(hass: HomeAssistant):
    entry = await _setup_full(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "zone_add"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "giorno", "switch": "switch.x", "temp_sensors": ["sensor.a"]},
    )
    assert result["errors"] == {"name": "name_exists"}


async def test_window_suspension_after_delay(hass: HomeAssistant):
    await _setup_full(hass)
    coordinator = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    from datetime import timedelta
    from unittest.mock import patch
    from homeassistant.util import dt as dt_util

    hass.states.async_set("binary_sensor.finestra_soggiorno", "on")
    await hass.async_block_till_done()
    await coordinator.async_refresh()
    assert hass.states.get("binary_sensor.riscaldamento_giorno_sospensione_finestra").state == "off"  # < 2 min

    with patch("custom_components.ghisa_climate.coordinator.dt_util.utcnow",
               return_value=dt_util.utcnow() + timedelta(minutes=3)):
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.riscaldamento_giorno_sospensione_finestra").state == "on"
