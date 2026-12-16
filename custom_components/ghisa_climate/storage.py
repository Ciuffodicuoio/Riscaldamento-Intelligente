"""Persistenza dello stato modificabile dall'utente.

Usa lo Store di HA, separato dalle options: cambiare un preset, uno schedule o un
override dalla card non deve ricaricare l'integrazione. Lo step 6 aggiunge qui i
parametri appresi.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DECISION_LOG_SIZE,
    DEFAULT_PRESETS,
    DOMAIN,
    HISTORY_FLUSH_MIN,
    OVERRIDE_BOOST,
    OVERRIDE_MANUAL,
    PRESENCE_AUTO,
    PRESENCE_MODES,
    PRESET_COMFORT,
    PRESET_LIMITS,
    PRESETS,
    STORAGE_VERSION,
)
from .logic import MODE_AUTO, MODE_HEAT, MODE_OFF, Override
from .history import prune_rows
from .schedule import empty_week, normalize_holidays, normalize_week

_LOGGER = logging.getLogger(__name__)

SAVE_DELAY = 2  # secondi


class GhisaStore:
    """Wrapper dello Store con accessi tipizzati e valori predefiniti."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}"
        )
        self.data: dict[str, Any] = {
            "presence_mode": PRESENCE_AUTO,
            "zones": {},
            "holidays": [],
            "simulation": True,  # sicuro per default: non pilota nulla
            "log": [],
        }

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        if not isinstance(stored, dict):
            return
        mode = stored.get("presence_mode")
        self.data["presence_mode"] = mode if mode in PRESENCE_MODES else PRESENCE_AUTO
        zones = stored.get("zones")
        self.data["zones"] = zones if isinstance(zones, dict) else {}
        # Dati scritti a mano o da versioni future: si scarta ciò che non è valido
        # invece di impedire l'avvio.
        for zone_id, zone in list(self.data["zones"].items()):
            if not isinstance(zone, dict):
                del self.data["zones"][zone_id]
                continue
            if "schedule" in zone:
                try:
                    zone["schedule"] = normalize_week(zone["schedule"])
                except ValueError as err:
                    _LOGGER.warning("Schedule della zona %s scartato: %s", zone_id, err)
                    del zone["schedule"]
        sim = stored.get("simulation")
        self.data["simulation"] = sim if isinstance(sim, bool) else True
        log = stored.get("log")
        self.data["log"] = (
            [e for e in log if isinstance(e, dict)][-DECISION_LOG_SIZE:]
            if isinstance(log, list)
            else []
        )
        try:
            self.data["holidays"] = normalize_holidays(stored.get("holidays", []))
        except ValueError as err:
            _LOGGER.warning("Calendario ferie scartato: %s", err)
            self.data["holidays"] = []

    def _save(self) -> None:
        self._store.async_delay_save(lambda: self.data, SAVE_DELAY)

    async def async_flush(self) -> None:
        """Scrive subito i dati in sospeso (chiamato allo scaricamento)."""
        await self._store.async_save(self.data)

    # --- presenza globale ---------------------------------------------------
    @property
    def presence_mode(self) -> str:
        return self.data["presence_mode"]

    def set_presence_mode(self, mode: str) -> None:
        if mode not in PRESENCE_MODES:
            raise ValueError(f"Modalità presenza non valida: {mode}")
        self.data["presence_mode"] = mode
        self._save()

    # --- simulazione ---------------------------------------------------------
    @property
    def simulation(self) -> bool:
        return bool(self.data["simulation"])

    def set_simulation(self, value: bool) -> None:
        self.data["simulation"] = bool(value)
        self._save()

    # --- registro delle decisioni --------------------------------------------
    def log_event(self, event: dict[str, Any]) -> None:
        log = self.data["log"]
        log.append(event)
        del log[:-DECISION_LOG_SIZE]
        self._save()

    def log(self) -> list[dict[str, Any]]:
        return list(self.data["log"])

    # --- zone -----------------------------------------------------------------
    def _zone(self, zone_id: str) -> dict[str, Any]:
        return self.data["zones"].setdefault(zone_id, {})

    def hvac_mode(self, zone_id: str) -> str:
        mode = self._zone(zone_id).get("hvac_mode", MODE_AUTO)
        return mode if mode in (MODE_AUTO, MODE_HEAT, MODE_OFF) else MODE_AUTO

    def set_hvac_mode(self, zone_id: str, mode: str) -> None:
        if mode not in (MODE_AUTO, MODE_HEAT, MODE_OFF):
            raise ValueError(f"Modalità HVAC non valida: {mode}")
        self._zone(zone_id)["hvac_mode"] = mode
        self._save()

    def manual_preset(self, zone_id: str) -> str:
        preset = self._zone(zone_id).get("manual_preset", PRESET_COMFORT)
        return preset if preset in PRESETS else PRESET_COMFORT

    def set_manual_preset(self, zone_id: str, preset: str) -> None:
        if preset not in PRESETS:
            raise ValueError(f"Preset non valido: {preset}")
        self._zone(zone_id)["manual_preset"] = preset
        self._save()

    def preheat_enabled(self, zone_id: str) -> bool:
        value = self._zone(zone_id).get("preheat", True)
        return value if isinstance(value, bool) else True

    def set_preheat_enabled(self, zone_id: str, value: bool) -> None:
        self._zone(zone_id)["preheat"] = bool(value)
        self._save()

    def presets(self, zone_id: str) -> dict[str, float]:
        stored = self._zone(zone_id).get("presets", {})
        result: dict[str, float] = {}
        for name in PRESETS:
            lo, hi = PRESET_LIMITS[name]
            try:
                value = float(stored.get(name, DEFAULT_PRESETS[name]))
            except (TypeError, ValueError):
                value = DEFAULT_PRESETS[name]
            result[name] = min(max(value, lo), hi)
        return result

    def set_preset_value(self, zone_id: str, preset: str, value: float) -> None:
        if preset not in PRESETS:
            raise ValueError(f"Preset non valido: {preset}")
        lo, hi = PRESET_LIMITS[preset]
        if not lo <= value <= hi:
            raise ValueError(f"{preset}: valore fuori dai limiti {lo}-{hi} °C")
        self._zone(zone_id).setdefault("presets", {})[preset] = round(value, 1)
        self._save()

    # --- schedule ---------------------------------------------------------------
    def schedule(self, zone_id: str) -> dict[str, list[dict[str, str]]]:
        """Settimana di fasce della zona (vuota se non impostata)."""
        return self._zone(zone_id).get("schedule") or empty_week()

    def set_schedule(self, zone_id: str, week: Any) -> dict[str, list[dict[str, str]]]:
        """Valida e salva lo schedule. Solleva ValueError se non valido."""
        normalized = normalize_week(week)
        self._zone(zone_id)["schedule"] = normalized
        self._save()
        return normalized

    # --- ferie ----------------------------------------------------------------------
    def holidays(self) -> list[dict[str, Any]]:
        return self.data["holidays"]

    def set_holidays(
        self, holidays: Any, valid_zone_ids: set[str] | None = None
    ) -> list[dict[str, Any]]:
        normalized = normalize_holidays(holidays, valid_zone_ids)
        self.data["holidays"] = normalized
        self._save()
        return normalized

    # --- override a tempo --------------------------------------------------------
    def override(self, zone_id: str) -> Override | None:
        raw = self._zone(zone_id).get("override")
        if not isinstance(raw, dict):
            return None
        until = dt_util.parse_datetime(str(raw.get("until", "")))
        if until is None or until.tzinfo is None:
            return None
        target = raw.get("target")
        preset = raw.get("preset")
        if (target is None) == (preset is None):  # ne serve esattamente uno
            return None
        try:
            return Override(
                until=dt_util.as_utc(until),
                preset=preset if preset in PRESETS else None,
                target=float(target) if target is not None else None,
                source=OVERRIDE_BOOST if raw.get("source") == OVERRIDE_BOOST else OVERRIDE_MANUAL,
            )
        except (TypeError, ValueError):
            return None

    def set_override(self, zone_id: str, override: Override) -> None:
        self._zone(zone_id)["override"] = {
            "until": override.until.isoformat(),
            "preset": override.preset,
            "target": override.target,
            "source": override.source,
        }
        self._save()

    def clear_override(self, zone_id: str) -> None:
        if self._zone(zone_id).pop("override", None) is not None:
            self._save()

    # --- manutenzione ---------------------------------------------------------------
    def prune(self, valid_zone_ids: set[str]) -> None:
        """Elimina i dati delle zone rimosse dalla configurazione."""
        changed = False
        for zone_id in set(self.data["zones"]) - valid_zone_ids:
            del self.data["zones"][zone_id]
            changed = True
        kept: list[dict[str, Any]] = []
        for holiday in self.data["holidays"]:
            zones = [z for z in holiday["zones"] if z in valid_zone_ids]
            if holiday["zones"] and not zones:
                changed = True  # periodo riferito solo a zone ormai rimosse
                continue
            if zones != holiday["zones"]:
                holiday = {**holiday, "zones": zones}
                changed = True
            kept.append(holiday)
        self.data["holidays"] = kept
        if changed:
            self._save()


class HistoryStore:
    """Storico a intervalli per l'apprendimento, in un file separato.

    Il file cresce (qualche centinaio di KB per zona): non va mescolato con le
    impostazioni, che vengono riscritte spesso. Salvataggio periodico ogni ora e
    forzato allo scaricamento.
    """

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.history"
        )
        self.zones: dict[str, list[list[Any]]] = {}
        self._next_flush_ts = 0.0  # prossimo salvataggio periodico (epoch s)

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        zones = stored.get("zones") if isinstance(stored, dict) else None
        if not isinstance(zones, dict):
            return
        for zone_id, rows in zones.items():
            if isinstance(rows, list):
                self.zones[zone_id] = [
                    r for r in rows if isinstance(r, list) and len(r) == 7
                ]

    def append(self, zone_id: str, rows: list[list[Any]], now_ts: float, days: float) -> None:
        if not rows:
            return
        kept = prune_rows(self.zones.get(zone_id, []) + rows, now_ts, days)
        self.zones[zone_id] = kept
        # async_delay_save di HA funziona da "debounce": ogni chiamata sposta in
        # avanti la scrittura. Con una riga ogni 5 minuti il file non si
        # scriverebbe mai finché HA gira (solo allo spegnimento pulito: un
        # blocco o un'interruzione di corrente farebbero perdere tutto). Si
        # chiede quindi il salvataggio una volta ogni HISTORY_FLUSH_MIN minuti,
        # senza risollecitarlo nel frattempo.
        if now_ts >= self._next_flush_ts:
            self._next_flush_ts = now_ts + HISTORY_FLUSH_MIN * 60
            self._store.async_delay_save(lambda: {"zones": self.zones}, 30)

    def prune(self, valid_zone_ids: set[str]) -> None:
        for zone_id in set(self.zones) - valid_zone_ids:
            del self.zones[zone_id]

    async def async_flush(self) -> None:
        await self._store.async_save({"zones": self.zones})
