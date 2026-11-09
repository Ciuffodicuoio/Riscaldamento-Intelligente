"""Selettore globale della presenza: automatica o forzata."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PRESENCE_MODES
from .coordinator import GhisaConfigEntry, GhisaCoordinator
from .entity import GhisaEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GhisaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([GhisaPresenceSelect(entry.runtime_data)])


class GhisaPresenceSelect(GhisaEntity, SelectEntity):

    _ghisa_domain = "select"
    _attr_translation_key = "presence_mode"
    _attr_options = PRESENCE_MODES

    def __init__(self, coordinator: GhisaCoordinator) -> None:
        super().__init__(coordinator, "presence_mode")

    @property
    def current_option(self) -> str:
        return self.coordinator.store.presence_mode

    async def async_select_option(self, option: str) -> None:
        try:
            self.coordinator.store.set_presence_mode(option)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        await self.coordinator.async_refresh()
