"""Entità di base: dispositivo per zona e dispositivo globale."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, ENTITY_SLUGS, NAME
from .coordinator import GhisaCoordinator
from .models import GhisaData, ZoneConfig, ZoneSnapshot


class GhisaEntity(CoordinatorEntity[GhisaCoordinator]):
    """Entità legata a una zona (zone != None) o al sistema (zone = None)."""

    _attr_has_entity_name = True
    _ghisa_domain: str  # piattaforma dell'entità, impostata dalle sottoclassi

    def __init__(
        self,
        coordinator: GhisaCoordinator,
        key: str,
        zone: ZoneConfig | None = None,
    ) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._zone = zone
        scope = zone.id if zone else "global"
        self._attr_unique_id = f"{entry_id}_{scope}_{key}"
        # entity_id deterministico (vedi ENTITY_SLUGS in const.py)
        slug = ENTITY_SLUGS.get(key, key)
        parts = ["riscaldamento"]
        if zone:
            parts.append(zone.id)
        if slug:
            parts.append(slug)
        self.entity_id = f"{self._ghisa_domain}.{'_'.join(parts)}"
        if zone is None:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, entry_id)},
                name=NAME,
                manufacturer=NAME,
                model="Sistema",
            )
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry_id}_{zone.id}")},
                name=f"Riscaldamento {zone.name}",
                manufacturer=NAME,
                model="Zona",
                via_device=(DOMAIN, entry_id),
            )

    @property
    def ghisa_data(self) -> GhisaData:
        return self.coordinator.data

    @property
    def snapshot(self) -> ZoneSnapshot | None:
        """Istantanea della zona (None se la zona non è ancora nei dati)."""
        if self._zone is None or self.coordinator.data is None:
            return None
        return self.coordinator.data.zones.get(self._zone.id)
