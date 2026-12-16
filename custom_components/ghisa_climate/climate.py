"""Entità climate: una per zona."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.climate import (
    ATTR_TEMPERATURE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import PRECISION_TENTHS, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    OVERRIDE_BOOST,
    OVERRIDE_MANUAL,
    PRESET_COMFORT,
    PRESETS,
    TARGET_MAX,
    TARGET_MIN,
)
from .coordinator import GhisaConfigEntry, GhisaCoordinator
from .entity import GhisaEntity
from .logic import MODE_AUTO, MODE_HEAT, MODE_OFF
from .models import ZoneConfig

# Da HA 2026.11 le temperature del climate usano le proprietà `native_*`
# (le vecchie funzionano fino al 2027.11 ma generano warning). Il codice si
# adatta alla versione installata: nessuna modifica richiesta all'aggiornamento.
_HAS_NATIVE_TEMPERATURE = hasattr(ClimateEntity, "native_current_temperature")

SERVICE_BOOST = "boost"
SERVICE_CANCEL_OVERRIDE = "cancel_override"
SERVICE_SET_SCHEDULE = "set_schedule"

BOOST_SCHEMA: dict[Any, Any] = {
    vol.Optional("duration"): vol.All(vol.Coerce(float), vol.Range(min=0.25, max=24)),
    vol.Optional("until_next_change", default=False): cv.boolean,
    vol.Optional("temperature"): vol.All(
        vol.Coerce(float), vol.Range(min=TARGET_MIN, max=TARGET_MAX)
    ),
    vol.Optional("preset"): vol.In(PRESETS),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GhisaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(GhisaClimate(coordinator, zone) for zone in coordinator.zones)

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(SERVICE_BOOST, BOOST_SCHEMA, "async_boost")
    platform.async_register_entity_service(
        SERVICE_CANCEL_OVERRIDE, None, "async_cancel_override"
    )
    platform.async_register_entity_service(
        SERVICE_SET_SCHEDULE, {vol.Required("schedule"): dict}, "async_set_schedule"
    )


class GhisaClimate(GhisaEntity, ClimateEntity):
    """Termostato di zona.

    Modalità: AUTO = segue override, ferie e schedule; HEAT = mantiene il preset
    scelto a tempo indeterminato; OFF = solo antigelo. In questa versione il
    termostato calcola e mostra il target ma NON comanda ancora il relè (il
    controller arriva con lo Step 6).
    """

    _ghisa_domain = "climate"
    _attr_name = None  # l'entità principale prende il nome del dispositivo
    _attr_translation_key = "zone"
    _attr_precision = PRECISION_TENTHS
    _attr_target_temperature_step = 0.5
    _attr_min_temp = TARGET_MIN
    _attr_max_temp = TARGET_MAX
    _attr_hvac_modes = [HVACMode.AUTO, HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = PRESETS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator: GhisaCoordinator, zone: ZoneConfig) -> None:
        super().__init__(coordinator, "climate", zone)

    if _HAS_NATIVE_TEMPERATURE:
        _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

        @property
        def native_current_temperature(self) -> float | None:
            snap = self.snapshot
            return snap.control_temp if snap else None

        @property
        def native_target_temperature(self) -> float | None:
            snap = self.snapshot
            return snap.target if snap else None

    else:
        _attr_temperature_unit = UnitOfTemperature.CELSIUS

        @property
        def current_temperature(self) -> float | None:
            snap = self.snapshot
            return snap.control_temp if snap else None

        @property
        def target_temperature(self) -> float | None:
            snap = self.snapshot
            return snap.target if snap else None

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode(self.coordinator.store.hvac_mode(self._zone.id))

    @property
    def hvac_action(self) -> HVACAction | None:
        snap = self.snapshot
        if snap is None or snap.relay_on is None:
            return None
        if snap.relay_on:
            return HVACAction.HEATING
        return HVACAction.OFF if self.hvac_mode == HVACMode.OFF else HVACAction.IDLE

    @property
    def preset_mode(self) -> str | None:
        snap = self.snapshot
        return snap.preset if snap and snap.preset else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snap = self.snapshot
        data = self.coordinator.data
        if snap is None or data is None:
            return {}
        return {
            "zone_id": self._zone.id,
            "target_effective": snap.target,
            "reason": snap.reason,
            "valid_sensors": snap.valid_sensors,
            "total_sensors": snap.total_sensors,
            "window_suspended": snap.window_suspended,
            "relay_on": snap.relay_on,
            "present": data.present,
            "humidity": snap.humidity,
            "next_change": snap.next_change.isoformat() if snap.next_change else None,
            "next_preset": snap.next_preset,
            "holiday_preset": snap.holiday_preset,
            "override_active": snap.override_until is not None,
            "override_until": snap.override_until.isoformat() if snap.override_until else None,
            "override_target": snap.override_target,
            "override_preset": snap.override_preset,
            "override_source": snap.override_source,
        }

    # ---------------------------------------------------------- servizi standard
    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode not in self._attr_hvac_modes:
            raise ServiceValidationError(f"Modalità non supportata: {hvac_mode}")
        self.coordinator.store.set_hvac_mode(self._zone.id, hvac_mode.value)
        self.coordinator.resume_control(self._zone.id)  # una scelta esplicita chiude la "mano libera"
        await self.coordinator.async_refresh()

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Scegliere un preset equivale a un mantenimento manuale (HEAT)."""
        if preset_mode not in PRESETS:
            raise ServiceValidationError(f"Preset non valido: {preset_mode}")
        store = self.coordinator.store
        store.set_manual_preset(self._zone.id, preset_mode)
        store.set_hvac_mode(self._zone.id, MODE_HEAT)
        store.clear_override(self._zone.id)
        self.coordinator.resume_control(self._zone.id)
        await self.coordinator.async_refresh()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Regolazione manuale: vale fino al prossimo cambio di fascia (max configurato).

        Se la zona era in mantenimento (HEAT) torna in AUTO; se è spenta dà errore.
        """
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        await self.coordinator.async_set_override(
            self._zone.id,
            target=float(temperature),
            until_next_change=True,
            source=OVERRIDE_MANUAL,
        )

    async def async_turn_on(self) -> None:
        self.coordinator.store.set_hvac_mode(self._zone.id, MODE_AUTO)
        self.coordinator.resume_control(self._zone.id)
        await self.coordinator.async_refresh()

    async def async_turn_off(self) -> None:
        self.coordinator.store.set_hvac_mode(self._zone.id, MODE_OFF)
        self.coordinator.resume_control(self._zone.id)
        await self.coordinator.async_refresh()

    # ---------------------------------------------------------- servizi dell'integrazione
    async def async_boost(
        self,
        duration: float | None = None,
        until_next_change: bool = False,
        temperature: float | None = None,
        preset: str | None = None,
    ) -> None:
        """Forza comfort (o il preset/temperatura indicati) per un tempo limitato."""
        if temperature is not None and preset is not None:
            raise ServiceValidationError("Indica la temperatura oppure il preset, non entrambi")
        if temperature is None and preset is None:
            preset = PRESET_COMFORT
        await self.coordinator.async_set_override(
            self._zone.id,
            preset=preset,
            target=temperature,
            duration_hours=duration,
            until_next_change=until_next_change,
            source=OVERRIDE_BOOST,
        )

    async def async_cancel_override(self) -> None:
        await self.coordinator.async_clear_override(self._zone.id)

    async def async_set_schedule(self, schedule: dict[str, Any]) -> None:
        await self.coordinator.async_set_schedule(self._zone.id, schedule)
