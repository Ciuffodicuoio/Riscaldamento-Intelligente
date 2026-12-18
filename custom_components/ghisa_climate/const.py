"""Costanti di Riscaldamento Intelligente (nessuna dipendenza da Home Assistant)."""

from __future__ import annotations

DOMAIN = "ghisa_climate"
NAME = "Riscaldamento Intelligente"
STORAGE_VERSION = 1

# Card servita dall'integrazione (nessuna risorsa da aggiungere a mano)
FRONTEND_URL_PATH = "/ghisa_climate_static"
FRONTEND_CARD_FILE = "ghisa-climate-card.js"
CARD_VERSION = "0.4.1"

# --- Struttura delle options della config entry -------------------------------
CONF_GENERAL = "general"
CONF_ZONES = "zones"

# Impostazioni generali
CONF_PRESENCE_ENTITIES = "presence_entities"
CONF_ABSENCE_DELAY = "absence_delay"  # minuti
CONF_OUTDOOR_ENTITY = "outdoor_entity"
CONF_OUTDOOR_FALLBACK_ENTITY = "outdoor_fallback_entity"
CONF_WEATHER_ENTITY = "weather_entity"
CONF_OUTDOOR_HUMIDITY_ENTITY = "outdoor_humidity_entity"
CONF_SOLAR_ENTITY = "solar_entity"
CONF_WIND_ENTITY = "wind_entity"
CONF_SENSOR_VALIDITY = "sensor_validity"  # minuti
CONF_MAX_OVERRIDE = "max_override"  # ore
CONF_BOOST_DURATION = "boost_duration"  # ore
# Parametri di controllo (pagina "avanzate")
CONF_ON_BELOW = "on_below"  # K
CONF_OFF_ABOVE = "off_above"  # K
CONF_MIN_ON = "min_on"  # minuti
CONF_MIN_OFF = "min_off"  # minuti
CONF_PREHEAT_PER_K = "preheat_min_per_k"  # minuti per K (provvisorio, poi appreso)
CONF_PREHEAT_MAX = "preheat_max"  # minuti
CONF_HEARTBEAT = "heartbeat"  # minuti, 0 = disattivato
CONF_HISTORY_DAYS = "history_days"
CONF_COMP_K = "comp_k"  # °C di target in più per ogni °C sotto il riferimento (0 = spento)
CONF_COMP_REF = "comp_ref"  # °C esterni sotto i quali parte la compensazione
CONF_COMP_MAX = "comp_max"  # °C massimi di correzione
CONF_SENSOR_HOLD = "sensor_hold"  # minuti di tolleranza prima del ripiego (0 = subito)

# Zona
CONF_ZONE_ID = "id"
CONF_ZONE_NAME = "name"
CONF_SWITCH = "switch"
CONF_TEMP_SENSORS = "temp_sensors"  # [{"entity_id": str, "weight": float}]
CONF_HUMIDITY_SENSORS = "humidity_sensors"
CONF_WINDOWS = "windows"
CONF_WINDOW_OPEN_DELAY = "window_open_delay"  # minuti
CONF_WINDOW_CLOSE_DELAY = "window_close_delay"  # minuti
CONF_IGNORE_PRESENCE = "ignore_presence"

# --- Valori predefiniti -------------------------------------------------------
DEFAULT_ABSENCE_DELAY = 30
# Spec v0.1: 30 min. Portato a 90: molti sensori Zigbee a batteria riportano solo
# al variare del valore o con heartbeat lenti, e a 30 min risulterebbero "non validi".
DEFAULT_SENSOR_VALIDITY = 90
DEFAULT_MAX_OVERRIDE = 8
DEFAULT_SENSOR_HOLD = 15
DEFAULT_COMP_K = 0.0  # spenta di default
DEFAULT_COMP_REF = 12.0
DEFAULT_COMP_MAX = 2.0
MODEL_REFRESH_MIN = 60  # ogni quanto si ricalcola il modello appreso
DEFAULT_ON_BELOW = 0.3
DEFAULT_OFF_ABOVE = 0.1
DEFAULT_MIN_ON = 10
DEFAULT_MIN_OFF = 10
DEFAULT_PREHEAT_PER_K = 40
DEFAULT_PREHEAT_MAX = 240
DEFAULT_HEARTBEAT = 15
DEFAULT_HISTORY_DAYS = 30
HISTORY_BUCKET_MIN = 5
HISTORY_FLUSH_MIN = 60
EXTERNAL_RELAY_GRACE_S = 45  # dopo un nostro comando, ignora per questo tempo i cambi di stato (Shelly lento)
DECISION_LOG_SIZE = 200
DEFAULT_BOOST_DURATION = 2
DEFAULT_WINDOW_OPEN_DELAY = 2
DEFAULT_WINDOW_CLOSE_DELAY = 1
DEFAULT_SENSOR_WEIGHT = 1.0
OUTDOOR_LAST_VALID_MAX_AGE_H = 3
UPDATE_INTERVAL_SECONDS = 60

# Limiti dei target numerici impostabili (°C)
TARGET_MIN = 5.0
TARGET_MAX = 30.0
OVERRIDE_MANUAL = "manual"
OVERRIDE_BOOST = "boost"

# Intervalli fisici accettati per i sensori interni (°C, %)
INDOOR_TEMP_RANGE = (-20.0, 60.0)
OUTDOOR_TEMP_RANGE = (-40.0, 60.0)
HUMIDITY_RANGE = (0.0, 100.0)

# --- Preset -------------------------------------------------------------------
PRESET_COMFORT = "comfort"
PRESET_ABSENCE = "assenza"
PRESET_NIGHT = "notte"
PRESET_HOLIDAY = "ferie"
PRESET_FROST = "antigelo"
PRESETS = [PRESET_COMFORT, PRESET_ABSENCE, PRESET_NIGHT, PRESET_HOLIDAY, PRESET_FROST]

DEFAULT_PRESETS: dict[str, float] = {
    PRESET_COMFORT: 21.0,
    PRESET_ABSENCE: 19.0,
    PRESET_NIGHT: 19.0,
    PRESET_HOLIDAY: 17.0,
    PRESET_FROST: 7.0,
}
PRESET_LIMITS: dict[str, tuple[float, float]] = {
    PRESET_COMFORT: (10.0, 28.0),
    PRESET_ABSENCE: (10.0, 28.0),
    PRESET_NIGHT: (10.0, 28.0),
    PRESET_HOLIDAY: (8.0, 28.0),
    PRESET_FROST: (3.0, 12.0),
}
DEFAULT_ZONE_PRESET = PRESET_ABSENCE  # preset senza fascia attiva (spec §3.5)

# --- Modalità presenza globale ------------------------------------------------
PRESENCE_AUTO = "auto"
PRESENCE_FORCE_PRESENT = "force_present"
PRESENCE_FORCE_ABSENT = "force_absent"
PRESENCE_MODES = [PRESENCE_AUTO, PRESENCE_FORCE_PRESENT, PRESENCE_FORCE_ABSENT]

# --- Motivo del target (sensor ENUM) ------------------------------------------
REASON_SCHEDULE = "schedule"
REASON_NO_SCHEDULE = "no_schedule"
REASON_ABSENCE = "absence"
REASON_MANUAL = "manual"
REASON_HOLIDAY = "holiday"
REASON_WINDOW = "window"
REASON_PREHEAT = "preheat"
REASON_CONDENSATION = "condensation"
REASON_FALLBACK = "fallback"
REASON_OFF = "off"
REASON_FROST = "frost"
REASONS = [
    REASON_SCHEDULE,
    REASON_NO_SCHEDULE,
    REASON_ABSENCE,
    REASON_MANUAL,
    REASON_HOLIDAY,
    REASON_WINDOW,
    REASON_PREHEAT,
    REASON_CONDENSATION,
    REASON_FALLBACK,
    REASON_OFF,
    REASON_FROST,
]

# --- Sorgente della temperatura esterna ---------------------------------------
OUTDOOR_PRIMARY = "primary"
OUTDOOR_FALLBACK = "fallback"
OUTDOOR_WEATHER = "weather"
OUTDOOR_LAST_VALID = "last_valid"
OUTDOOR_NONE = "none"
OUTDOOR_SOURCES = [
    OUTDOOR_PRIMARY,
    OUTDOOR_FALLBACK,
    OUTDOOR_WEATHER,
    OUTDOOR_LAST_VALID,
    OUTDOOR_NONE,
]

# --- Slug degli entity_id --------------------------------------------------------
# HA deriva l'entity_id dal nome tradotto nella lingua dell'installazione: gli id
# cambierebbero con la lingua. Li fissiamo noi, così la card e le automazioni
# possono contare su identificativi stabili. Si applicano alla prima registrazione:
# se l'utente rinomina un'entità dall'interfaccia, il suo id resta quello scelto.
ENTITY_SLUGS: dict[str, str | None] = {
    "climate": None,  # entità principale: climate.riscaldamento_<zona>
    "control_temperature": "temperatura_controllo",
    "humidity": "umidita",
    "target_temperature": "target_effettivo",
    "reason": "motivo",
    "window_suspended": "sospensione_finestra",
    "outdoor_temperature": "temperatura_esterna",
    "outdoor_source": "sorgente_esterna",
    "presence": "presenza",
    "presence_mode": "presenza",
    "preset_comfort": "temp_comfort",
    "preset_assenza": "temp_assenza",
    "preset_notte": "temp_notte",
    "preset_ferie": "temp_ferie",
    "preset_antigelo": "temp_antigelo",
    "next_change": "prossimo_cambio",
    "heat_request": "richiesta_calore",
    "decision": "decisione",
    "preheat": "preriscaldo",
    "simulation": "simulazione",
    "model_gain": "modello_guadagno",
}

# Chiavi delle entità (per la risposta `ghisa_climate/info` usata dalla card)
ZONE_ENTITY_KEYS: dict[str, str] = {
    "climate": "climate",
    "control_temperature": "sensor",
    "humidity": "sensor",
    "target_temperature": "sensor",
    "reason": "sensor",
    "next_change": "sensor",
    "decision": "sensor",
    "heat_request": "binary_sensor",
    "preheat": "switch",
    "window_suspended": "binary_sensor",
    **{f"preset_{preset}": "number" for preset in PRESETS},
}
GLOBAL_ENTITY_KEYS: dict[str, str] = {
    "outdoor_temperature": "sensor",
    "outdoor_source": "sensor",
    "presence": "binary_sensor",
    "presence_mode": "select",
    "simulation": "switch",
}

# --- Decisione del controller (sensor ENUM) --------------------------------------
DECISION_HEATING = "heating"
DECISION_PREHEAT = "preheat"
DECISION_IDLE = "idle"
DECISION_WINDOW = "window"
DECISION_FROST = "frost"
DECISION_OFF = "off"
DECISION_FALLBACK = "fallback"
DECISION_MIN_TIME = "min_time"
DECISION_MANUAL_RELAY = "manual_relay"
DECISIONS = [
    DECISION_HEATING,
    DECISION_PREHEAT,
    DECISION_IDLE,
    DECISION_WINDOW,
    DECISION_FROST,
    DECISION_OFF,
    DECISION_FALLBACK,
    DECISION_MIN_TIME,
    DECISION_MANUAL_RELAY,
]
