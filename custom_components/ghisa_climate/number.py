"""Temperature dei preset, regolabili per zona."""

from __future__ import annotations

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PRESET_LIMITS, PRESETS
from .coordinator import GhisaConfigEntry, GhisaCoordinator
from .entity import GhisaEntity
from .models import ZoneConfig


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GhisaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        GhisaPresetNumber(coordinator, zone, preset)
        for zone in coordinator.zones
        for preset in PRESETS
    )


class GhisaPresetNumber(GhisaEntity, NumberEntity):

    _ghisa_domain = "number"
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_step = 0.5

    def __init__(
        self, coordinator: GhisaCoordinator, zone: ZoneConfig, preset: str
    ) -> None:
        super().__init__(coordinator, f"preset_{preset}", zone)
        self._preset = preset
        self._attr_translation_key = f"preset_{preset}"
        self._attr_native_min_value, self._attr_native_max_value = PRESET_LIMITS[preset]

    @property
    def native_value(self) -> float:
        return self.coordinator.store.presets(self._zone.id)[self._preset]

    async def async_set_native_value(self, value: float) -> None:
        try:
            self.coordinator.store.set_preset_value(self._zone.id, self._preset, value)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        await self.coordinator.async_refresh()
