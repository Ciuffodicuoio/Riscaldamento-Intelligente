"""Config flow (installazione) e options flow (zone, sensori, parametri)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.util import slugify

from .const import (
    CONF_ABSENCE_DELAY,
    CONF_BOOST_DURATION,
    CONF_GENERAL,
    CONF_HEARTBEAT,
    CONF_COMP_K,
    CONF_COMP_MAX,
    CONF_COMP_REF,
    CONF_SENSOR_HOLD,
    CONF_HISTORY_DAYS,
    CONF_HUMIDITY_SENSORS,
    CONF_IGNORE_PRESENCE,
    CONF_MAX_OVERRIDE,
    CONF_MIN_OFF,
    CONF_MIN_ON,
    CONF_OFF_ABOVE,
    CONF_ON_BELOW,
    CONF_OUTDOOR_ENTITY,
    CONF_OUTDOOR_FALLBACK_ENTITY,
    CONF_PREHEAT_MAX,
    CONF_PREHEAT_PER_K,
    CONF_PRESENCE_ENTITIES,
    CONF_SENSOR_VALIDITY,
    CONF_SWITCH,
    CONF_TEMP_SENSORS,
    CONF_OUTDOOR_HUMIDITY_ENTITY,
    CONF_SOLAR_ENTITY,
    CONF_WEATHER_ENTITY,
    CONF_WIND_ENTITY,
    CONF_WINDOW_CLOSE_DELAY,
    CONF_WINDOW_OPEN_DELAY,
    CONF_WINDOWS,
    CONF_ZONE_ID,
    CONF_ZONE_NAME,
    CONF_ZONES,
    DEFAULT_ABSENCE_DELAY,
    DEFAULT_BOOST_DURATION,
    DEFAULT_HEARTBEAT,
    DEFAULT_COMP_K,
    DEFAULT_COMP_MAX,
    DEFAULT_COMP_REF,
    DEFAULT_SENSOR_HOLD,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_MAX_OVERRIDE,
    DEFAULT_MIN_OFF,
    DEFAULT_MIN_ON,
    DEFAULT_OFF_ABOVE,
    DEFAULT_ON_BELOW,
    DEFAULT_PREHEAT_MAX,
    DEFAULT_PREHEAT_PER_K,
    DEFAULT_SENSOR_VALIDITY,
    DEFAULT_SENSOR_WEIGHT,
    DEFAULT_WINDOW_CLOSE_DELAY,
    DEFAULT_WINDOW_OPEN_DELAY,
    DOMAIN,
    NAME,
)

CONF_PICK_ZONE = "zone"


# --------------------------------------------------------------------- selettori
def _entity(
    domain: str | list[str],
    *,
    multiple: bool = False,
    device_class: str | None = None,
) -> selector.EntitySelector:
    config: dict[str, Any] = {"domain": domain, "multiple": multiple}
    if device_class:
        config["device_class"] = device_class
    return selector.EntitySelector(selector.EntitySelectorConfig(**config))


def _number(
    minimum: float, maximum: float, step: float, unit: str | None = None
) -> selector.NumberSelector:
    config: dict[str, Any] = {
        "min": minimum,
        "max": maximum,
        "step": step,
        "mode": selector.NumberSelectorMode.BOX,
    }
    if unit:
        config["unit_of_measurement"] = unit
    return selector.NumberSelector(selector.NumberSelectorConfig(**config))


# ------------------------------------------------------------------------ schemi
def general_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_PRESENCE_ENTITIES): _entity(
                ["person", "binary_sensor"], multiple=True
            ),
            vol.Optional(CONF_ABSENCE_DELAY, default=DEFAULT_ABSENCE_DELAY): _number(
                0, 240, 5, "min"
            ),
            vol.Optional(CONF_OUTDOOR_ENTITY): _entity(
                "sensor", device_class="temperature"
            ),
            vol.Optional(CONF_OUTDOOR_FALLBACK_ENTITY): _entity(
                "sensor", device_class="temperature"
            ),
            vol.Optional(CONF_WEATHER_ENTITY): _entity("weather"),
            vol.Optional(CONF_OUTDOOR_HUMIDITY_ENTITY): _entity("sensor", device_class="humidity"),
            vol.Optional(CONF_SOLAR_ENTITY): _entity("sensor", device_class="irradiance"),
            vol.Optional(CONF_WIND_ENTITY): _entity("sensor", device_class="wind_speed"),
            vol.Optional(
                CONF_SENSOR_VALIDITY, default=DEFAULT_SENSOR_VALIDITY
            ): _number(10, 720, 5, "min"),
            vol.Optional(CONF_MAX_OVERRIDE, default=DEFAULT_MAX_OVERRIDE): _number(
                1, 24, 0.5, "h"
            ),
            vol.Optional(CONF_BOOST_DURATION, default=DEFAULT_BOOST_DURATION): _number(
                0.5, 12, 0.5, "h"
            ),
        }
    )


ADVANCED_DEFAULTS: dict[str, float] = {
    CONF_ON_BELOW: DEFAULT_ON_BELOW,
    CONF_OFF_ABOVE: DEFAULT_OFF_ABOVE,
    CONF_MIN_ON: DEFAULT_MIN_ON,
    CONF_MIN_OFF: DEFAULT_MIN_OFF,
    CONF_PREHEAT_PER_K: DEFAULT_PREHEAT_PER_K,
    CONF_PREHEAT_MAX: DEFAULT_PREHEAT_MAX,
    CONF_HEARTBEAT: DEFAULT_HEARTBEAT,
    CONF_HISTORY_DAYS: DEFAULT_HISTORY_DAYS,
    CONF_SENSOR_HOLD: DEFAULT_SENSOR_HOLD,
    CONF_COMP_K: DEFAULT_COMP_K,
    CONF_COMP_REF: DEFAULT_COMP_REF,
    CONF_COMP_MAX: DEFAULT_COMP_MAX,
}


def advanced_schema() -> vol.Schema:
    d = ADVANCED_DEFAULTS
    return vol.Schema(
        {
            vol.Optional(CONF_ON_BELOW, default=d[CONF_ON_BELOW]): _number(0, 2, 0.1, "°C"),
            vol.Optional(CONF_OFF_ABOVE, default=d[CONF_OFF_ABOVE]): _number(0, 2, 0.1, "°C"),
            vol.Optional(CONF_MIN_ON, default=d[CONF_MIN_ON]): _number(0, 60, 1, "min"),
            vol.Optional(CONF_MIN_OFF, default=d[CONF_MIN_OFF]): _number(0, 60, 1, "min"),
            vol.Optional(CONF_PREHEAT_PER_K, default=d[CONF_PREHEAT_PER_K]): _number(5, 120, 5, "min/°C"),
            vol.Optional(CONF_PREHEAT_MAX, default=d[CONF_PREHEAT_MAX]): _number(30, 480, 10, "min"),
            vol.Optional(CONF_HEARTBEAT, default=d[CONF_HEARTBEAT]): _number(0, 120, 1, "min"),
            vol.Optional(CONF_HISTORY_DAYS, default=d[CONF_HISTORY_DAYS]): _number(7, 90, 1, "giorni"),
            vol.Optional(CONF_SENSOR_HOLD, default=d[CONF_SENSOR_HOLD]): _number(0, 60, 1, "min"),
            vol.Optional(CONF_COMP_K, default=d[CONF_COMP_K]): _number(0, 0.5, 0.05, "°C/°C"),
            vol.Optional(CONF_COMP_REF, default=d[CONF_COMP_REF]): _number(0, 25, 0.5, "°C"),
            vol.Optional(CONF_COMP_MAX, default=d[CONF_COMP_MAX]): _number(0, 5, 0.5, "°C"),
        }
    )


def clean_advanced(user_input: dict[str, Any]) -> dict[str, Any]:
    return {k: float(user_input.get(k, default)) for k, default in ADVANCED_DEFAULTS.items()}


def zone_basic_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_ZONE_NAME): selector.TextSelector(),
            vol.Required(CONF_SWITCH): _entity(["switch", "input_boolean"]),
            vol.Required(CONF_TEMP_SENSORS): _entity(
                "sensor", multiple=True, device_class="temperature"
            ),
            vol.Optional(CONF_IGNORE_PRESENCE, default=False): selector.BooleanSelector(),
        }
    )


def zone_extra_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_HUMIDITY_SENSORS): _entity(
                "sensor", multiple=True, device_class="humidity"
            ),
            vol.Optional(CONF_WINDOWS): _entity("binary_sensor", multiple=True),
            vol.Optional(
                CONF_WINDOW_OPEN_DELAY, default=DEFAULT_WINDOW_OPEN_DELAY
            ): _number(0, 60, 1, "min"),
            vol.Optional(
                CONF_WINDOW_CLOSE_DELAY, default=DEFAULT_WINDOW_CLOSE_DELAY
            ): _number(0, 60, 1, "min"),
        }
    )


def clean_general(user_input: dict[str, Any]) -> dict[str, Any]:
    """Normalizza l'input della pagina generale (tipi e campi vuoti)."""
    cleaned: dict[str, Any] = {
        CONF_PRESENCE_ENTITIES: list(user_input.get(CONF_PRESENCE_ENTITIES) or []),
        CONF_ABSENCE_DELAY: int(user_input.get(CONF_ABSENCE_DELAY, DEFAULT_ABSENCE_DELAY)),
        CONF_SENSOR_VALIDITY: int(
            user_input.get(CONF_SENSOR_VALIDITY, DEFAULT_SENSOR_VALIDITY)
        ),
        CONF_MAX_OVERRIDE: float(user_input.get(CONF_MAX_OVERRIDE, DEFAULT_MAX_OVERRIDE)),
        CONF_BOOST_DURATION: float(
            user_input.get(CONF_BOOST_DURATION, DEFAULT_BOOST_DURATION)
        ),
    }
    for key in (
        CONF_OUTDOOR_ENTITY,
        CONF_OUTDOOR_FALLBACK_ENTITY,
        CONF_WEATHER_ENTITY,
        CONF_OUTDOOR_HUMIDITY_ENTITY,
        CONF_SOLAR_ENTITY,
        CONF_WIND_ENTITY,
    ):
        if user_input.get(key):
            cleaned[key] = user_input[key]
    return cleaned


# --------------------------------------------------------------------- config flow
class GhisaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Installazione: impostazioni generali. Le zone si aggiungono da 'Configura'."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> GhisaOptionsFlow:
        return GhisaOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title=NAME,
                data={},
                options={CONF_GENERAL: clean_general(user_input), CONF_ZONES: []},
            )
        return self.async_show_form(step_id="user", data_schema=general_schema())


# -------------------------------------------------------------------- options flow
class GhisaOptionsFlow(OptionsFlow):
    """Menu: impostazioni generali, aggiungi/modifica/rimuovi zona, salva."""

    def __init__(self) -> None:
        self._options: dict[str, Any] | None = None
        self._draft: dict[str, Any] = {}
        self._editing: str | None = None
        self._sensor_ids: list[str] = []

    # ---- utilità
    @property
    def _zones(self) -> list[dict[str, Any]]:
        assert self._options is not None
        return self._options[CONF_ZONES]

    def _zone_selector(self) -> selector.SelectSelector:
        return selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(
                        value=z[CONF_ZONE_ID], label=z[CONF_ZONE_NAME]
                    )
                    for z in self._zones
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )

    def _basic_suggested(self) -> dict[str, Any]:
        d = self._draft
        values: dict[str, Any] = {
            CONF_ZONE_NAME: d.get(CONF_ZONE_NAME),
            CONF_SWITCH: d.get(CONF_SWITCH),
            CONF_TEMP_SENSORS: [s["entity_id"] for s in d.get(CONF_TEMP_SENSORS, [])]
            or None,
            CONF_IGNORE_PRESENCE: d.get(CONF_IGNORE_PRESENCE),
        }
        return {k: v for k, v in values.items() if v is not None}

    # ---- menu
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._options is None:
            self._options = deepcopy(dict(self.config_entry.options))
            self._options.setdefault(CONF_GENERAL, {})
            self._options.setdefault(CONF_ZONES, [])

        menu = ["general", "advanced", "zone_add"]
        if self._zones:
            menu += ["zone_edit", "zone_remove"]
        menu.append("save")
        names = ", ".join(z[CONF_ZONE_NAME] for z in self._zones) or "nessuna"
        return self.async_show_menu(
            step_id="init",
            menu_options=menu,
            description_placeholders={"zones": names},
        )

    async def async_step_save(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_create_entry(data=self._options)

    # ---- impostazioni generali
    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._options is not None
        if user_input is not None:
            old = self._options[CONF_GENERAL]
            new = clean_general(user_input)
            # i parametri avanzati hanno una pagina propria: qui non si perdono
            new.update({k: old[k] for k in ADVANCED_DEFAULTS if k in old})
            self._options[CONF_GENERAL] = new
            return await self.async_step_init()
        schema = self.add_suggested_values_to_schema(
            general_schema(), self._options[CONF_GENERAL]
        )
        return self.async_show_form(step_id="general", data_schema=schema)

    # ---- parametri avanzati del controllo
    async def async_step_advanced(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._options is not None
        if user_input is not None:
            self._options[CONF_GENERAL].update(clean_advanced(user_input))
            return await self.async_step_init()
        schema = self.add_suggested_values_to_schema(
            advanced_schema(), self._options[CONF_GENERAL]
        )
        return self.async_show_form(step_id="advanced", data_schema=schema)

    # ---- aggiunta / modifica zona
    async def async_step_zone_add(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        self._draft = {}
        self._editing = None
        return await self.async_step_zone_basic()

    async def async_step_zone_edit(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            zone = next(z for z in self._zones if z[CONF_ZONE_ID] == user_input[CONF_PICK_ZONE])
            self._draft = deepcopy(zone)
            self._editing = zone[CONF_ZONE_ID]
            return await self.async_step_zone_basic()
        return self.async_show_form(
            step_id="zone_edit",
            data_schema=vol.Schema({vol.Required(CONF_PICK_ZONE): self._zone_selector()}),
        )

    async def async_step_zone_basic(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input[CONF_ZONE_NAME]).strip()
            sensors = list(user_input.get(CONF_TEMP_SENSORS) or [])
            if not name or not slugify(name):
                errors[CONF_ZONE_NAME] = "name_invalid"
            elif self._editing is None and slugify(name) in {
                z[CONF_ZONE_ID] for z in self._zones
            }:
                errors[CONF_ZONE_NAME] = "name_exists"
            if not sensors:
                errors[CONF_TEMP_SENSORS] = "no_sensors"
            if not errors:
                self._draft[CONF_ZONE_NAME] = name
                self._draft[CONF_SWITCH] = user_input[CONF_SWITCH]
                self._draft[CONF_IGNORE_PRESENCE] = bool(
                    user_input.get(CONF_IGNORE_PRESENCE, False)
                )
                old = {
                    s["entity_id"]: s.get("weight", DEFAULT_SENSOR_WEIGHT)
                    for s in self._draft.get(CONF_TEMP_SENSORS, [])
                }
                self._sensor_ids = sensors
                self._draft[CONF_TEMP_SENSORS] = [
                    {"entity_id": e, "weight": old.get(e, DEFAULT_SENSOR_WEIGHT)}
                    for e in sensors
                ]
                if len(sensors) > 1:
                    return await self.async_step_zone_weights()
                return await self.async_step_zone_extra()

        suggested = user_input if user_input is not None else self._basic_suggested()
        schema = self.add_suggested_values_to_schema(zone_basic_schema(), suggested)
        return self.async_show_form(
            step_id="zone_basic", data_schema=schema, errors=errors
        )

    async def async_step_zone_weights(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {s["entity_id"]: s["weight"] for s in self._draft[CONF_TEMP_SENSORS]}
        if user_input is not None:
            weights = {
                e: float(user_input.get(e, DEFAULT_SENSOR_WEIGHT)) for e in self._sensor_ids
            }
            if all(w <= 0 for w in weights.values()):
                errors["base"] = "no_weight"
            else:
                self._draft[CONF_TEMP_SENSORS] = [
                    {"entity_id": e, "weight": weights[e]} for e in self._sensor_ids
                ]
                return await self.async_step_zone_extra()
        schema = vol.Schema(
            {
                vol.Required(e, default=current.get(e, DEFAULT_SENSOR_WEIGHT)): _number(
                    0, 10, 0.1
                )
                for e in self._sensor_ids
            }
        )
        return self.async_show_form(
            step_id="zone_weights", data_schema=schema, errors=errors
        )

    async def async_step_zone_extra(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            d = self._draft
            d[CONF_HUMIDITY_SENSORS] = list(user_input.get(CONF_HUMIDITY_SENSORS) or [])
            d[CONF_WINDOWS] = list(user_input.get(CONF_WINDOWS) or [])
            d[CONF_WINDOW_OPEN_DELAY] = int(
                user_input.get(CONF_WINDOW_OPEN_DELAY, DEFAULT_WINDOW_OPEN_DELAY)
            )
            d[CONF_WINDOW_CLOSE_DELAY] = int(
                user_input.get(CONF_WINDOW_CLOSE_DELAY, DEFAULT_WINDOW_CLOSE_DELAY)
            )
            return await self._commit_zone()
        suggested = {
            k: v
            for k, v in self._draft.items()
            if k
            in (
                CONF_HUMIDITY_SENSORS,
                CONF_WINDOWS,
                CONF_WINDOW_OPEN_DELAY,
                CONF_WINDOW_CLOSE_DELAY,
            )
        }
        schema = self.add_suggested_values_to_schema(zone_extra_schema(), suggested)
        return self.async_show_form(step_id="zone_extra", data_schema=schema)

    async def _commit_zone(self) -> ConfigFlowResult:
        draft = self._draft
        if self._editing is None:
            draft[CONF_ZONE_ID] = slugify(draft[CONF_ZONE_NAME])
            self._zones.append(draft)
        else:
            draft[CONF_ZONE_ID] = self._editing  # l'id non cambia mai
            self._zones[:] = [
                draft if z[CONF_ZONE_ID] == self._editing else z for z in self._zones
            ]
        self._draft = {}
        self._editing = None
        self._sensor_ids = []
        return await self.async_step_init()

    # ---- rimozione zona
    async def async_step_zone_remove(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._editing = user_input[CONF_PICK_ZONE]
            return await self.async_step_zone_remove_confirm()
        return self.async_show_form(
            step_id="zone_remove",
            data_schema=vol.Schema({vol.Required(CONF_PICK_ZONE): self._zone_selector()}),
        )

    async def async_step_zone_remove_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._zones[:] = [z for z in self._zones if z[CONF_ZONE_ID] != self._editing]
            self._editing = None
            return await self.async_step_init()
        zone = next(z for z in self._zones if z[CONF_ZONE_ID] == self._editing)
        return self.async_show_form(
            step_id="zone_remove_confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"zone": zone[CONF_ZONE_NAME]},
        )
