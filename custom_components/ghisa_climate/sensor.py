"""Sensori: temperatura di controllo, umidità, target, motivo, esterno."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DECISIONS, OUTDOOR_SOURCES, REASONS
from .coordinator import GhisaConfigEntry, GhisaCoordinator
from .entity import GhisaEntity
from .models import GhisaData, ZoneConfig, ZoneSnapshot


@dataclass(frozen=True, kw_only=True)
class ZoneSensorDescription(SensorEntityDescription):
    value_fn: Callable[[ZoneSnapshot], Any]
    attrs_fn: Callable[[ZoneSnapshot], dict[str, Any]] | None = None


@dataclass(frozen=True, kw_only=True)
class GlobalSensorDescription(SensorEntityDescription):
    value_fn: Callable[[GhisaData], Any]


ZONE_SENSORS: tuple[ZoneSensorDescription, ...] = (
    ZoneSensorDescription(
        key="control_temperature",
        translation_key="control_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda s: s.control_temp,
        attrs_fn=lambda s: {
            "valid_sensors": s.valid_sensors,
            "total_sensors": s.total_sensors,
        },
    ),
    ZoneSensorDescription(
        key="humidity",
        translation_key="humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda s: s.humidity,
    ),
    ZoneSensorDescription(
        key="target_temperature",
        translation_key="target_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda s: s.target,
        attrs_fn=lambda s: {"preset": s.preset, "compensation": s.compensation},
    ),
    ZoneSensorDescription(
        key="next_change",
        translation_key="next_change",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda s: s.next_change,
        attrs_fn=lambda s: {"next_preset": s.next_preset},
    ),
    ZoneSensorDescription(
        key="reason",
        translation_key="reason",
        device_class=SensorDeviceClass.ENUM,
        options=REASONS,
        value_fn=lambda s: s.reason or None,
    ),
    ZoneSensorDescription(
        key="model_gain",
        translation_key="model_gain",
        native_unit_of_measurement="°C/h",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_registry_enabled_default=True,
        value_fn=lambda s: s.model["gain_c_per_h"] if s.model else None,
        attrs_fn=lambda s: dict(s.model) if s.model else {},
    ),
    ZoneSensorDescription(
        key="decision",
        translation_key="decision",
        device_class=SensorDeviceClass.ENUM,
        options=DECISIONS,
        value_fn=lambda s: s.decision or None,
    ),
)

GLOBAL_SENSORS: tuple[GlobalSensorDescription, ...] = (
    GlobalSensorDescription(
        key="outdoor_temperature",
        translation_key="outdoor_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.outdoor_temp,
    ),
    GlobalSensorDescription(
        key="outdoor_source",
        translation_key="outdoor_source",
        device_class=SensorDeviceClass.ENUM,
        options=OUTDOOR_SOURCES,
        value_fn=lambda d: d.outdoor_source,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GhisaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        GhisaGlobalSensor(coordinator, desc) for desc in GLOBAL_SENSORS
    ]
    for zone in coordinator.zones:
        entities.extend(GhisaZoneSensor(coordinator, zone, d) for d in ZONE_SENSORS)
    async_add_entities(entities)


class GhisaZoneSensor(GhisaEntity, SensorEntity):

    _ghisa_domain = "sensor"
    entity_description: ZoneSensorDescription

    def __init__(
        self,
        coordinator: GhisaCoordinator,
        zone: ZoneConfig,
        description: ZoneSensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key, zone)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        snap = self.snapshot
        return self.entity_description.value_fn(snap) if snap else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        snap = self.snapshot
        fn = self.entity_description.attrs_fn
        return fn(snap) if snap and fn else None


class GhisaGlobalSensor(GhisaEntity, SensorEntity):

    _ghisa_domain = "sensor"
    entity_description: GlobalSensorDescription

    def __init__(
        self, coordinator: GhisaCoordinator, description: GlobalSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.ghisa_data)
