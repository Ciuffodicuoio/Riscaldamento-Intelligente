"""Interruttori: simulazione (sistema) e preriscaldo (per zona)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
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
    entities: list[SwitchEntity] = [GhisaSimulationSwitch(coordinator)]
    entities.extend(GhisaPreheatSwitch(coordinator, z) for z in coordinator.zones)
    async_add_entities(entities)


class GhisaSimulationSwitch(GhisaEntity, SwitchEntity):
    """On = solo simulazione: il sistema decide e registra ma non pilota i relè."""

    _ghisa_domain = "switch"
    _attr_translation_key = "simulation"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: GhisaCoordinator) -> None:
        super().__init__(coordinator, "simulation")

    @property
    def is_on(self) -> bool:
        return self.coordinator.store.simulation

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_simulation(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_simulation(False)


class GhisaPreheatSwitch(GhisaEntity, SwitchEntity):
    """Abilita il preriscaldo anticipato prima di una fascia più calda."""

    _ghisa_domain = "switch"
    _attr_translation_key = "preheat"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: GhisaCoordinator, zone: ZoneConfig) -> None:
        super().__init__(coordinator, "preheat", zone)

    @property
    def is_on(self) -> bool:
        return self.coordinator.store.preheat_enabled(self._zone.id)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_preheat(self._zone.id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_preheat(self._zone.id, False)
