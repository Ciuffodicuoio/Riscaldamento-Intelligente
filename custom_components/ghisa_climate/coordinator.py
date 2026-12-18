"""Coordinatore: legge i sensori, li valida e calcola le istantanee di zona."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    MODEL_REFRESH_MIN,
    CONF_GENERAL,
    CONF_ZONES,
    DECISION_FROST,
    DECISION_MANUAL_RELAY,
    DECISION_PREHEAT,
    DOMAIN,
    EXTERNAL_RELAY_GRACE_S,
    HUMIDITY_RANGE,
    INDOOR_TEMP_RANGE,
    OUTDOOR_FALLBACK,
    OUTDOOR_LAST_VALID,
    OUTDOOR_LAST_VALID_MAX_AGE_H,
    OUTDOOR_NONE,
    OUTDOOR_PRIMARY,
    OUTDOOR_TEMP_RANGE,
    OUTDOOR_WEATHER,
    OVERRIDE_BOOST,
    OVERRIDE_MANUAL,
    PRESET_ABSENCE,
    PRESET_COMFORT,
    PRESET_FROST,
    REASON_PREHEAT,
    TARGET_MAX,
    TARGET_MIN,
    UPDATE_INTERVAL_SECONDS,
)
from .controller import ControlInput, ControlParams, compensation, decide
from .history import FLAG_PRESENT, FLAG_SIMULATION, FLAG_WINDOW, Bucketizer
from .learning import estimate_gain
from .logic import (
    MODE_AUTO,
    MODE_OFF,
    Override,
    PresenceSource,
    resolve_presence,
    resolve_target,
    update_window_suspension,
)
from .models import GeneralConfig, GhisaData, ZoneConfig, ZoneSnapshot
from .schedule import active_holiday, active_preset, next_change
from .storage import GhisaStore, HistoryStore

_LOGGER = logging.getLogger(__name__)

_INVALID_STATES = (STATE_UNAVAILABLE, STATE_UNKNOWN)
RELAY_RETRY_S = 30  # nuovo tentativo se il relè non raggiunge lo stato comandato


@dataclass
class ZoneRuntime:
    """Stato di controllo di una zona (in memoria, si azzera al riavvio)."""

    requested: bool | None = None  # ultima richiesta di calore decisa
    last_change: datetime | None = None  # ultimo cambio della richiesta
    reason: str | None = None  # ultimo motivo della decisione
    logged: tuple[bool, str, bool] | None = None  # (richiesta, motivo, simulazione) già nel log
    last_command: bool | None = None  # ultimo stato comandato al relè
    last_command_at: datetime | None = None
    external_until: datetime | None = None  # mano libera: relè cambiato a mano
    command_failed: bool = False
    last_valid_temp: float | None = None  # ultima temperatura di controllo valida
    last_valid_at: datetime | None = None


def _entity_present(state: State | None) -> bool | None:
    """Presenza di una sorgente: person == home, binary_sensor == on."""
    if state is None or state.state in _INVALID_STATES:
        return None
    if state.domain == "person":
        return state.state == "home"
    return state.state == STATE_ON


class GhisaCoordinator(DataUpdateCoordinator[GhisaData]):
    """Calcola periodicamente (e a ogni cambio di sensore) lo stato del sistema."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        store: GhisaStore,
        history: HistoryStore,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=UPDATE_INTERVAL_SECONDS),
        )
        self.store = store
        self.history = history
        self.general = GeneralConfig.from_dict(entry.options.get(CONF_GENERAL))
        self.zones: list[ZoneConfig] = []
        for raw in entry.options.get(CONF_ZONES, []):
            try:
                self.zones.append(ZoneConfig.from_dict(raw))
            except (KeyError, TypeError, ValueError):
                _LOGGER.warning("Zona con configurazione non valida ignorata: %s", raw)
        self._window_suspended: dict[str, bool] = {}
        self._last_outdoor: tuple[float, datetime] | None = None
        self._runtime: dict[str, ZoneRuntime] = {}
        self._buckets: dict[str, Bucketizer] = {}
        self._model: dict[str, dict[str, Any]] = {}  # modello appreso per zona (osservazione)
        self._next_model_ts = 0.0
        self._extras: tuple[float | None, float | None, float | None] = (None, None, None)
        self._zone_by_switch = {z.switch: z for z in self.zones}

    # ------------------------------------------------------------------ listeners
    def tracked_entities(self) -> list[str]:
        ids: set[str] = set(self.general.presence_entities)
        for eid in (
            self.general.outdoor_entity,
            self.general.outdoor_fallback_entity,
            self.general.weather_entity,
        ):
            if eid:
                ids.add(eid)
        for zone in self.zones:
            ids.add(zone.switch)
            ids.update(eid for eid, _ in zone.temp_sensors)
            ids.update(zone.humidity_sensors)
            ids.update(zone.windows)
        return sorted(ids)

    @callback
    def async_start_listeners(self) -> CALLBACK_TYPE:
        """Ricalcola a ogni cambio di stato di un'entità osservata."""
        entity_ids = self.tracked_entities()
        if not entity_ids:
            return lambda: None
        return async_track_state_change_event(
            self.hass, entity_ids, self._handle_state_event
        )

    @callback
    def _handle_state_event(self, event: Event[EventStateChangedData]) -> None:
        self._detect_external_relay_change(event)
        # Il debouncer del coordinatore raggruppa le raffiche di eventi.
        self.hass.async_create_task(self.async_request_refresh())

    def _detect_external_relay_change(self, event: Event[EventStateChangedData]) -> None:
        """Relè cambiato da fuori (pulsante fisico, app Shelly): mano libera.

        Un cambio di stato diverso da quello comandato, oltre la finestra di
        tolleranza dopo il nostro comando, è un intervento esterno. Un timer
        auto-off dello Shelly scaduto è indistinguibile da un pulsante.
        """
        zone = self._zone_by_switch.get(event.data["entity_id"])
        new = event.data["new_state"]
        if zone is None or new is None or self.store.simulation:
            return
        if new.state not in (STATE_ON, STATE_OFF):
            return
        rt = self._runtime.get(zone.id)
        if rt is None or rt.last_command is None or rt.last_command_at is None:
            return
        observed = new.state == STATE_ON
        now = dt_util.utcnow()
        if observed == rt.last_command:
            return
        if (now - rt.last_command_at).total_seconds() <= EXTERNAL_RELAY_GRACE_S:
            return
        snap = self.data.zones.get(zone.id) if self.data else None
        cap = now + timedelta(hours=self.general.max_override)
        until = min(snap.next_change, cap) if snap and snap.next_change else cap
        rt.external_until = until
        rt.requested = observed
        rt.reason = DECISION_MANUAL_RELAY
        rt.logged = (observed, DECISION_MANUAL_RELAY, False)  # il ciclo successivo non lo registra di nuovo
        self._log(zone.id, observed, DECISION_MANUAL_RELAY, snap, now)

    # --------------------------------------------------------------------- lettura
    def _numeric(
        self,
        entity_id: str | None,
        *,
        value_range: tuple[float, float],
        now: datetime,
        temperature: bool = False,
        check_fresh: bool = True,
    ) -> float | None:
        """Valore numerico valido di un'entità, oppure None."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in _INVALID_STATES:
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        if temperature:
            unit = state.attributes.get("unit_of_measurement")
            if unit in (UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.KELVIN):
                value = TemperatureConverter.convert(
                    value, unit, UnitOfTemperature.CELSIUS
                )
        if not value_range[0] <= value <= value_range[1]:
            return None
        if check_fresh:
            last = getattr(state, "last_reported", None) or state.last_updated
            if now - last > timedelta(minutes=self.general.sensor_validity):
                return None
        return value

    def _outdoor(self, now: datetime) -> tuple[float | None, str]:
        """Temperatura esterna con catena di ripiego (spec §8)."""
        g = self.general
        for source, entity_id in (
            (OUTDOOR_PRIMARY, g.outdoor_entity),
            (OUTDOOR_FALLBACK, g.outdoor_fallback_entity),
        ):
            value = self._numeric(
                entity_id, value_range=OUTDOOR_TEMP_RANGE, now=now, temperature=True
            )
            if value is not None:
                self._last_outdoor = (value, now)
                return value, source

        if g.weather_entity:
            state = self.hass.states.get(g.weather_entity)
            if state is not None and state.state not in _INVALID_STATES:
                raw = state.attributes.get("temperature")
                unit = state.attributes.get("temperature_unit")
                try:
                    value = float(raw)
                except (TypeError, ValueError):
                    value = None
                if value is not None and math.isfinite(value):
                    if unit in (UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.KELVIN):
                        value = TemperatureConverter.convert(
                            value, unit, UnitOfTemperature.CELSIUS
                        )
                    if OUTDOOR_TEMP_RANGE[0] <= value <= OUTDOOR_TEMP_RANGE[1]:
                        self._last_outdoor = (value, now)
                        return value, OUTDOOR_WEATHER

        if self._last_outdoor is not None:
            value, stamp = self._last_outdoor
            if now - stamp <= timedelta(hours=OUTDOOR_LAST_VALID_MAX_AGE_H):
                return value, OUTDOOR_LAST_VALID
        return None, OUTDOOR_NONE

    def _weather_extras(self, now: datetime) -> tuple[float | None, float | None, float | None]:
        """Umidità esterna, radiazione solare, vento: solo per lo storico (nessun effetto sul controllo).

        Senza entità dedicate, umidità e vento si leggono dall'entità meteo se li espone
        (il vento nell'unità in cui la espone, che può essere km/h o m/s).
        """
        g = self.general
        hum = self._numeric(g.outdoor_humidity_entity, value_range=(0.0, 100.0), now=now)
        solar = self._numeric(g.solar_entity, value_range=(0.0, 1800.0), now=now)
        wind = self._numeric(g.wind_entity, value_range=(0.0, 200.0), now=now)
        if g.weather_entity and (hum is None or wind is None):
            state = self.hass.states.get(g.weather_entity)
            if state is not None and state.state not in _INVALID_STATES:
                def attr(name: str, lo: float, hi: float) -> float | None:
                    try:
                        v = float(state.attributes.get(name))
                    except (TypeError, ValueError):
                        return None
                    return v if math.isfinite(v) and lo <= v <= hi else None
                if hum is None:
                    hum = attr("humidity", 0.0, 100.0)
                if wind is None:
                    wind = attr("wind_speed", 0.0, 200.0)
        return hum, solar, wind

    def _zone_snapshot(
        self, zone: ZoneConfig, now: datetime, present: bool | None
    ) -> ZoneSnapshot:
        # Temperatura di controllo: media pesata dei sensori validi
        acc = wsum = 0.0
        valid = 0
        for entity_id, weight in zone.temp_sensors:
            value = self._numeric(
                entity_id, value_range=INDOOR_TEMP_RANGE, now=now, temperature=True
            )
            if value is not None and weight > 0:
                acc += weight * value
                wsum += weight
                valid += 1
        control_temp = round(acc / wsum, 2) if wsum > 0 else None

        humidities = [
            h
            for h in (
                self._numeric(e, value_range=HUMIDITY_RANGE, now=now)
                for e in zone.humidity_sensors
            )
            if h is not None
        ]
        humidity = round(sum(humidities) / len(humidities), 1) if humidities else None

        # Finestre: gli stati sconosciuti/non disponibili sono trattati come chiusi
        windows: list[tuple[bool, datetime]] = []
        for entity_id in zone.windows:
            state = self.hass.states.get(entity_id)
            if state is not None and state.state in (STATE_ON, STATE_OFF):
                windows.append((state.state == STATE_ON, state.last_changed))
        suspended = update_window_suspension(
            previously_suspended=self._window_suspended.get(zone.id, False),
            windows=windows,
            now=now,
            open_delay_min=zone.window_open_delay,
            close_delay_min=zone.window_close_delay,
        )
        self._window_suspended[zone.id] = suspended

        relay = self.hass.states.get(zone.switch)
        relay_on = (
            None
            if relay is None or relay.state in _INVALID_STATES
            else relay.state == STATE_ON
        )

        local_now = dt_util.as_local(now).replace(tzinfo=None)  # ora "a muro"
        week = self.store.schedule(zone.id)
        schedule_preset = active_preset(week, local_now)
        upcoming = next_change(week, local_now)
        holiday_preset = active_holiday(
            self.store.holidays(), zone.id, local_now.date()
        )
        override = self.store.override(zone.id)
        if override is not None and now >= override.until:
            self.store.clear_override(zone.id)  # scaduto
            override = None

        resolution = resolve_target(
            hvac_mode=self.store.hvac_mode(zone.id),
            manual_preset=self.store.manual_preset(zone.id),
            present=present,
            ignore_presence=zone.ignore_presence,
            presets=self.store.presets(zone.id),
            schedule_preset=schedule_preset,
            override=override,
            holiday_preset=holiday_preset,
        )
        return ZoneSnapshot(
            control_temp=control_temp,
            humidity=humidity,
            valid_sensors=valid,
            total_sensors=len(zone.temp_sensors),
            window_suspended=suspended,
            relay_on=relay_on,
            preset=resolution.preset,
            target=resolution.target,
            reason=resolution.reason,
            next_change=self._local_to_utc(upcoming[0]) if upcoming else None,
            next_preset=upcoming[1] if upcoming else None,
            override_until=override.until if override else None,
            override_target=override.target if override else None,
            override_preset=override.preset if override else None,
            override_source=override.source if override else None,
            holiday_preset=holiday_preset,
        )

    # ----------------------------------------------------------- scritture utente
    @staticmethod
    def _local_to_utc(naive_local: datetime) -> datetime:
        return dt_util.as_utc(naive_local.replace(tzinfo=dt_util.get_default_time_zone()))

    def _check_zone(self, zone_id: str) -> None:
        if zone_id not in {z.id for z in self.zones}:
            raise ServiceValidationError(f"Zona sconosciuta: {zone_id}")

    def _override_until(
        self,
        zone_id: str,
        now: datetime,
        duration_hours: float | None,
        until_next_change: bool,
    ) -> datetime:
        """Fine dell'override, mai oltre la durata massima configurata."""
        cap = now + timedelta(hours=self.general.max_override)
        if until_next_change:
            local_now = dt_util.as_local(now).replace(tzinfo=None)
            upcoming = next_change(self.store.schedule(zone_id), local_now)
            until = self._local_to_utc(upcoming[0]) if upcoming else cap
        else:
            hours = (
                duration_hours
                if duration_hours is not None
                else self.general.boost_duration
            )
            until = now + timedelta(hours=hours)
        return min(until, cap)

    async def async_set_override(
        self,
        zone_id: str,
        *,
        preset: str | None = None,
        target: float | None = None,
        duration_hours: float | None = None,
        until_next_change: bool = False,
        source: str = OVERRIDE_MANUAL,
    ) -> Override:
        """Forza preset o target per un tempo limitato (boost / regolazione manuale)."""
        self._check_zone(zone_id)
        if (preset is None) == (target is None):
            raise ServiceValidationError("Indica un preset oppure una temperatura")
        if target is not None and not TARGET_MIN <= target <= TARGET_MAX:
            raise ServiceValidationError(
                f"La temperatura deve essere tra {TARGET_MIN} e {TARGET_MAX} °C"
            )
        mode = self.store.hvac_mode(zone_id)
        if mode == MODE_OFF:
            raise ServiceValidationError("La zona è spenta: accendila prima")
        if mode != MODE_AUTO:
            # il mantenimento manuale ignora gli override: si torna in automatico
            self.store.set_hvac_mode(zone_id, MODE_AUTO)
        override = Override(
            until=self._override_until(
                zone_id, dt_util.utcnow(), duration_hours, until_next_change
            ),
            preset=preset,
            target=target,
            source=OVERRIDE_BOOST if source == OVERRIDE_BOOST else OVERRIDE_MANUAL,
        )
        self.store.set_override(zone_id, override)
        self.resume_control(zone_id)
        await self.async_refresh()
        return override

    async def async_clear_override(self, zone_id: str) -> None:
        self._check_zone(zone_id)
        self.store.clear_override(zone_id)
        self.resume_control(zone_id)
        await self.async_refresh()

    async def async_set_schedule(self, zone_id: str, week: Any) -> dict:
        self._check_zone(zone_id)
        try:
            normalized = self.store.set_schedule(zone_id, week)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        await self.async_refresh()
        return normalized

    async def async_set_holidays(self, holidays: Any) -> list[dict[str, Any]]:
        try:
            normalized = self.store.set_holidays(holidays, {z.id for z in self.zones})
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        await self.async_refresh()
        return normalized

    # ------------------------------------------------------------------ controllo
    def resume_control(self, zone_id: str) -> None:
        """Una scelta esplicita dell'utente riprende il controllo dopo un intervento a mano."""
        rt = self._runtime.get(zone_id)
        if rt is not None:
            rt.external_until = None

    @property
    def control_params(self) -> ControlParams:
        g = self.general
        return ControlParams(
            on_below=g.on_below,
            off_above=g.off_above,
            min_on_min=g.min_on,
            min_off_min=g.min_off,
            preheat_min_per_k=g.preheat_min_per_k,
            preheat_max_min=g.preheat_max,
        )

    def _log(
        self,
        zone_id: str,
        heat: bool,
        reason: str,
        snap: ZoneSnapshot | None,
        now: datetime,
        outdoor: float | None = None,
    ) -> None:
        self.store.log_event(
            {
                "ts": now.isoformat(),
                "zone": zone_id,
                "heat": heat,
                "reason": reason,
                "temp": snap.control_temp if snap else None,
                "target": snap.target if snap else None,
                "outdoor": outdoor,
                "sim": self.store.simulation,
            }
        )

    async def _send_relay(self, zone: ZoneConfig, rt: ZoneRuntime, on: bool, now: datetime) -> None:
        # Lo stato atteso si registra PRIMA del comando: un Shelly lento (eco mode)
        # può eseguirlo e cambiare stato prima che il servizio risponda, oppure
        # eseguirlo e dare comunque errore/timeout. In entrambi i casi il cambio di
        # stato è nostro e non va scambiato per un intervento a mano.
        rt.last_command = on
        rt.last_command_at = now
        try:
            await self.hass.services.async_call(
                "homeassistant",
                "turn_on" if on else "turn_off",
                {"entity_id": zone.switch},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001 - qualunque errore del relè va gestito
            if not rt.command_failed:
                _LOGGER.warning("Comando al relè %s fallito: %s", zone.switch, err)
            rt.command_failed = True
            return  # si riprova al ciclo successivo se il relè non è nello stato voluto
        rt.command_failed = False

    async def _actuate(
        self, zone: ZoneConfig, rt: ZoneRuntime, snap: ZoneSnapshot, desired: bool, now: datetime
    ) -> None:
        """Porta il relè allo stato richiesto (solo in modalità reale)."""
        hb = self.general.heartbeat
        since = (now - rt.last_command_at) if rt.last_command_at else None
        due = (
            rt.last_command is None
            or rt.last_command != desired
            or (
                snap.relay_on is not None
                and snap.relay_on != desired
                and since is not None
                and since >= timedelta(seconds=RELAY_RETRY_S)
            )
            or (hb > 0 and since is not None and since >= timedelta(minutes=hb))
        )
        if due:
            await self._send_relay(zone, rt, desired, now)

    async def _control_zone(
        self,
        zone: ZoneConfig,
        snap: ZoneSnapshot,
        now: datetime,
        present: bool | None,
        outdoor: float | None,
    ) -> None:
        sim = self.store.simulation
        rt = self._runtime.setdefault(zone.id, ZoneRuntime())
        presets = self.store.presets(zone.id)
        mode = self.store.hvac_mode(zone.id)

        # Compensazione climatica: solo sui target "normali". Non tocca l'antigelo,
        # le ferie né i target impostati a mano (override).
        comp = 0.0
        if (
            snap.target is not None
            and snap.override_until is None
            and snap.holiday_preset is None
            and snap.preset != PRESET_FROST
            and mode != MODE_OFF
        ):
            g = self.general
            comp = compensation(g.comp_k, g.comp_ref, g.comp_max, outdoor)
        snap.compensation = comp

        # Target della prossima fascia (per il preriscaldo): solo in automatico,
        # senza override né ferie in corso, e con la regola della presenza.
        next_target = None
        if (
            mode == MODE_AUTO
            and snap.override_until is None
            and snap.holiday_preset is None
            and snap.next_preset
            and snap.next_change
        ):
            preset = snap.next_preset
            if preset == PRESET_COMFORT and present is False and not zone.ignore_presence:
                preset = PRESET_ABSENCE
            next_target = presets[preset] + (comp if preset != PRESET_FROST else 0.0)

        previous = rt.requested
        if previous is None:
            previous = bool(snap.relay_on) if not sim else False

        # Buco breve dei sensori (es. Zigbee che sparisce per qualche minuto): si
        # tiene l'ultima temperatura valida per la tolleranza, poi scatta il ripiego.
        control_temp = snap.control_temp
        if control_temp is not None:
            rt.last_valid_temp, rt.last_valid_at = control_temp, now
        elif (
            rt.last_valid_temp is not None
            and rt.last_valid_at is not None
            and now - rt.last_valid_at <= timedelta(minutes=self.general.sensor_hold)
        ):
            control_temp = rt.last_valid_temp

        decision = decide(
            ControlInput(
                now=now,
                control_temp=control_temp,
                target=(snap.target + comp) if snap.target is not None else presets[PRESET_ABSENCE],
                frost_temp=presets[PRESET_FROST],
                hvac_mode=mode,
                window_suspended=snap.window_suspended,
                previous=previous,
                last_change=rt.last_change,
                next_change=snap.next_change,
                next_target=next_target,
                preheat_enabled=self.store.preheat_enabled(zone.id),
                outdoor_temp=outdoor,
                previous_reason=rt.reason,
            ),
            self.control_params,
        )
        heat, reason = decision.heat, decision.reason

        if rt.external_until is not None:
            if now >= rt.external_until or sim:
                rt.external_until = None
            elif reason == DECISION_FROST:
                rt.external_until = None  # l'antigelo ha sempre la precedenza
            else:
                heat = snap.relay_on if snap.relay_on is not None else bool(rt.requested)
                reason = DECISION_MANUAL_RELAY

        # Il primo ciclo dopo l'avvio inizializza soltanto: non è un cambio e non
        # deve far scattare i tempi minimi.
        if rt.requested is not None and heat != rt.requested:
            rt.last_change = now
        rt.requested = heat
        rt.reason = reason
        snap.heat_request = heat
        snap.decision = reason
        if reason == DECISION_PREHEAT and decision.setpoint is not None:
            snap.target = decision.setpoint
            snap.reason = REASON_PREHEAT

        # registro: solo i cambi significativi (il tempo minimo non è un cambio)
        if rt.logged is None:
            # dopo un riavvio o una ricarica si riparte dall'ultimo evento salvato,
            # così lo stesso stato non viene registrato di nuovo
            for event in reversed(self.store.log()):
                if event.get("zone") == zone.id:
                    rt.logged = (event.get("heat"), event.get("reason"), event.get("sim"))
                    break
        if reason != "min_time" and rt.logged != (heat, reason, sim):
            rt.logged = (heat, reason, sim)
            self._log(zone.id, heat, reason, snap, now, outdoor)

        if not sim and reason != DECISION_MANUAL_RELAY:
            await self._actuate(zone, rt, snap, heat, now)

        # storico per l'apprendimento
        flags = (
            (FLAG_WINDOW if snap.window_suspended else 0)
            | (FLAG_PRESENT if present is not False else 0)
            | (FLAG_SIMULATION if sim else 0)
        )
        bucketizer = self._buckets.setdefault(zone.id, Bucketizer())
        rows = bucketizer.add(
            now.timestamp(), snap.control_temp, outdoor, snap.relay_on, heat,
            (snap.target + snap.compensation) if snap.target is not None else None, flags,
            (snap.humidity, *self._extras),
        )
        self.history.append(zone.id, rows, now.timestamp(), self.general.history_days)

    async def async_set_simulation(self, value: bool) -> None:
        """Attiva/disattiva la simulazione. Entrando, spegne i relè accesi da noi."""
        if value == self.store.simulation:
            return
        self.store.set_simulation(value)
        now = dt_util.utcnow()
        for zone in self.zones:
            rt = self._runtime.setdefault(zone.id, ZoneRuntime())
            if value and rt.last_command is True:
                await self._send_relay(zone, rt, False, now)
            rt.last_command = None
            rt.last_command_at = None
            rt.external_until = None
            rt.requested = None
            rt.logged = None
        await self.async_refresh()

    async def async_set_preheat(self, zone_id: str, value: bool) -> None:
        self._check_zone(zone_id)
        self.store.set_preheat_enabled(zone_id, value)
        await self.async_refresh()

    def _refresh_model(self, now: datetime) -> None:
        """Ricalcola il modello appreso (solo osservazione) una volta all'ora."""
        ts = now.timestamp()
        if ts < self._next_model_ts:
            return
        self._next_model_ts = ts + MODEL_REFRESH_MIN * 60
        for zone in self.zones:
            est = estimate_gain(self.history.zones.get(zone.id, []), ts)
            if est is None:
                self._model.pop(zone.id, None)
            else:
                self._model[zone.id] = {**est.as_dict(), "computed_at": now.isoformat()}

    async def _async_update_data(self) -> GhisaData:
        now = dt_util.utcnow()

        sources: list[PresenceSource] = []
        for entity_id in self.general.presence_entities:
            state = self.hass.states.get(entity_id)
            sources.append(
                PresenceSource(
                    _entity_present(state),
                    state.last_changed if state is not None else now,
                )
            )
        present, origin = resolve_presence(
            self.store.presence_mode, sources, now, self.general.absence_delay
        )
        outdoor, outdoor_source = self._outdoor(now)
        self._extras = self._weather_extras(now)

        self._refresh_model(now)
        zones = {z.id: self._zone_snapshot(z, now, present) for z in self.zones}
        for zone in self.zones:
            snap = zones[zone.id]
            snap.preheat_enabled = self.store.preheat_enabled(zone.id)
            snap.model = self._model.get(zone.id)
            await self._control_zone(zone, snap, now, present, outdoor)

        return GhisaData(
            zones=zones,
            present=present,
            presence_origin=origin,
            outdoor_temp=outdoor,
            outdoor_source=outdoor_source,
            simulation=self.store.simulation,
        )


type GhisaConfigEntry = ConfigEntry[GhisaCoordinator]
