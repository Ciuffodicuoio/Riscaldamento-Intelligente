"""Sensori binari: sospensione per finestra (zona) e presenza (sistema)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GhisaConfigEntry, GhisaCoordinator
from .entity import GhisaEntity
from .models import ZoneConfig


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GhisaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = [GhisaPresence(coordinator)]
    entities.extend(GhisaWindowSuspension(coordinator, z) for z in coordinator.zones)
    entities.extend(GhisaHeatRequest(coordinator, z) for z in coordinator.zones)
    async_add_entities(entities)


class GhisaWindowSuspension(GhisaEntity, BinarySensorEntity):
    """On quando la richiesta di calore è sospesa per finestra aperta."""

    _ghisa_domain = "binary_sensor"

    _attr_translation_key = "window_suspended"
    _attr_device_class = BinarySensorDeviceClass.WINDOW

    def __init__(self, coordinator: GhisaCoordinator, zone: ZoneConfig) -> None:
        super().__init__(coordinator, "window_suspended", zone)

    @property
    def is_on(self) -> bool | None:
        snap = self.snapshot
        return snap.window_suspended if snap else None


class GhisaHeatRequest(GhisaEntity, BinarySensorEntity):
    """Richiesta di calore decisa dal controller (anche in simulazione)."""

    _ghisa_domain = "binary_sensor"

    _attr_translation_key = "heat_request"
    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, coordinator: GhisaCoordinator, zone: ZoneConfig) -> None:
        super().__init__(coordinator, "heat_request", zone)

    @property
    def is_on(self) -> bool | None:
        snap = self.snapshot
        return snap.heat_request if snap else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        snap = self.snapshot
        if snap is None:
            return None
        return {"simulation": self.ghisa_data.simulation, "relay_on": snap.relay_on}


class GhisaPresence(GhisaEntity, BinarySensorEntity):
    """Presenza in casa come la vede l'algoritmo (include ritardo e forzature)."""

    _ghisa_domain = "binary_sensor"

    _attr_translation_key = "presence"
    _attr_device_class = BinarySensorDeviceClass.PRESENCE

    def __init__(self, coordinator: GhisaCoordinator) -> None:
        super().__init__(coordinator, "presence")

    @property
    def is_on(self) -> bool | None:
        return self.ghisa_data.present

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"origin": self.ghisa_data.presence_origin}
