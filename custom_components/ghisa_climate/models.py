"""Modelli dati: configurazione tipizzata e istantanee calcolate."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .const import (
    CONF_ABSENCE_DELAY,
    CONF_BOOST_DURATION,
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
    OUTDOOR_NONE,
)


@dataclass(frozen=True)
class GeneralConfig:
    presence_entities: tuple[str, ...] = ()
    absence_delay: float = DEFAULT_ABSENCE_DELAY
    outdoor_entity: str | None = None
    outdoor_fallback_entity: str | None = None
    outdoor_humidity_entity: str | None = None
    solar_entity: str | None = None
    wind_entity: str | None = None
    weather_entity: str | None = None
    sensor_validity: float = DEFAULT_SENSOR_VALIDITY
    max_override: float = DEFAULT_MAX_OVERRIDE  # ore
    boost_duration: float = DEFAULT_BOOST_DURATION  # ore
    on_below: float = DEFAULT_ON_BELOW
    off_above: float = DEFAULT_OFF_ABOVE
    min_on: float = DEFAULT_MIN_ON
    min_off: float = DEFAULT_MIN_OFF
    preheat_min_per_k: float = DEFAULT_PREHEAT_PER_K
    preheat_max: float = DEFAULT_PREHEAT_MAX
    heartbeat: float = DEFAULT_HEARTBEAT  # minuti, 0 = nessun rinvio periodico
    history_days: float = DEFAULT_HISTORY_DAYS
    sensor_hold: float = DEFAULT_SENSOR_HOLD  # minuti
    comp_k: float = DEFAULT_COMP_K
    comp_ref: float = DEFAULT_COMP_REF
    comp_max: float = DEFAULT_COMP_MAX

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> GeneralConfig:
        data = data or {}
        return cls(
            presence_entities=tuple(data.get(CONF_PRESENCE_ENTITIES) or ()),
            absence_delay=float(data.get(CONF_ABSENCE_DELAY, DEFAULT_ABSENCE_DELAY)),
            outdoor_entity=data.get(CONF_OUTDOOR_ENTITY) or None,
            outdoor_fallback_entity=data.get(CONF_OUTDOOR_FALLBACK_ENTITY) or None,
            weather_entity=data.get(CONF_WEATHER_ENTITY) or None,
            outdoor_humidity_entity=data.get(CONF_OUTDOOR_HUMIDITY_ENTITY) or None,
            solar_entity=data.get(CONF_SOLAR_ENTITY) or None,
            wind_entity=data.get(CONF_WIND_ENTITY) or None,
            sensor_validity=float(
                data.get(CONF_SENSOR_VALIDITY, DEFAULT_SENSOR_VALIDITY)
            ),
            max_override=float(data.get(CONF_MAX_OVERRIDE, DEFAULT_MAX_OVERRIDE)),
            boost_duration=float(
                data.get(CONF_BOOST_DURATION, DEFAULT_BOOST_DURATION)
            ),
            on_below=float(data.get(CONF_ON_BELOW, DEFAULT_ON_BELOW)),
            off_above=float(data.get(CONF_OFF_ABOVE, DEFAULT_OFF_ABOVE)),
            min_on=float(data.get(CONF_MIN_ON, DEFAULT_MIN_ON)),
            min_off=float(data.get(CONF_MIN_OFF, DEFAULT_MIN_OFF)),
            preheat_min_per_k=float(data.get(CONF_PREHEAT_PER_K, DEFAULT_PREHEAT_PER_K)),
            preheat_max=float(data.get(CONF_PREHEAT_MAX, DEFAULT_PREHEAT_MAX)),
            heartbeat=float(data.get(CONF_HEARTBEAT, DEFAULT_HEARTBEAT)),
            history_days=float(data.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)),
            sensor_hold=float(data.get(CONF_SENSOR_HOLD, DEFAULT_SENSOR_HOLD)),
            comp_k=float(data.get(CONF_COMP_K, DEFAULT_COMP_K)),
            comp_ref=float(data.get(CONF_COMP_REF, DEFAULT_COMP_REF)),
            comp_max=float(data.get(CONF_COMP_MAX, DEFAULT_COMP_MAX)),
        )


@dataclass(frozen=True)
class ZoneConfig:
    id: str
    name: str
    switch: str
    temp_sensors: tuple[tuple[str, float], ...]
    humidity_sensors: tuple[str, ...] = ()
    windows: tuple[str, ...] = ()
    window_open_delay: float = DEFAULT_WINDOW_OPEN_DELAY
    window_close_delay: float = DEFAULT_WINDOW_CLOSE_DELAY
    ignore_presence: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ZoneConfig:
        sensors = tuple(
            (
                item["entity_id"],
                float(item.get("weight", DEFAULT_SENSOR_WEIGHT)),
            )
            for item in data.get(CONF_TEMP_SENSORS) or []
        )
        return cls(
            id=data[CONF_ZONE_ID],
            name=data[CONF_ZONE_NAME],
            switch=data[CONF_SWITCH],
            temp_sensors=sensors,
            humidity_sensors=tuple(data.get(CONF_HUMIDITY_SENSORS) or ()),
            windows=tuple(data.get(CONF_WINDOWS) or ()),
            window_open_delay=float(
                data.get(CONF_WINDOW_OPEN_DELAY, DEFAULT_WINDOW_OPEN_DELAY)
            ),
            window_close_delay=float(
                data.get(CONF_WINDOW_CLOSE_DELAY, DEFAULT_WINDOW_CLOSE_DELAY)
            ),
            ignore_presence=bool(data.get(CONF_IGNORE_PRESENCE, False)),
        )


@dataclass
class ZoneSnapshot:
    """Stato calcolato di una zona a un dato istante."""

    control_temp: float | None = None
    humidity: float | None = None
    valid_sensors: int = 0
    total_sensors: int = 0
    window_suspended: bool = False
    relay_on: bool | None = None  # osservato dallo switch, None se sconosciuto
    preset: str = ""
    target: float | None = None
    reason: str = ""
    next_change: datetime | None = None  # aware, UTC
    next_preset: str | None = None
    override_until: datetime | None = None
    override_target: float | None = None
    override_preset: str | None = None
    override_source: str | None = None
    holiday_preset: str | None = None
    heat_request: bool = False  # richiesta di calore decisa dal controller
    decision: str = ""
    preheat_enabled: bool = True
    compensation: float = 0.0  # °C aggiunti al target dalla compensazione climatica
    model: dict[str, Any] | None = None  # modello termico appreso (solo osservazione)


@dataclass
class GhisaData:
    """Istantanea globale prodotta dal coordinatore."""

    zones: dict[str, ZoneSnapshot] = field(default_factory=dict)
    present: bool | None = None  # None = sconosciuto
    presence_origin: str = "unknown"
    outdoor_temp: float | None = None
    outdoor_source: str = OUTDOOR_NONE
    simulation: bool = True  # True = il relè non viene mai pilotato
