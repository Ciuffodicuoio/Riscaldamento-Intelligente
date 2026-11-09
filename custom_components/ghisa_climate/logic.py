"""Logica pura (senza Home Assistant): presenza e risoluzione del target.

Tutto ciò che sta qui è testabile con pytest senza avviare HA.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .const import (
    DEFAULT_ZONE_PRESET,
    PRESENCE_AUTO,
    PRESENCE_FORCE_ABSENT,
    PRESENCE_FORCE_PRESENT,
    PRESET_ABSENCE,
    PRESET_COMFORT,
    PRESET_FROST,
    REASON_ABSENCE,
    REASON_HOLIDAY,
    REASON_MANUAL,
    REASON_NO_SCHEDULE,
    REASON_OFF,
    REASON_SCHEDULE,
)

# Modalità HVAC come stringhe (uguali ai valori di HVACMode)
MODE_AUTO = "auto"
MODE_HEAT = "heat"
MODE_OFF = "off"


@dataclass(frozen=True)
class PresenceSource:
    """Stato di una sorgente di presenza. present=None se sconosciuto."""

    present: bool | None
    last_changed: datetime


def resolve_presence(
    mode: str,
    sources: list[PresenceSource],
    now: datetime,
    absence_delay_min: float,
) -> tuple[bool | None, str]:
    """Restituisce (presente, origine).

    presente=None significa "sconosciuto": il chiamante lo tratta come presente
    (si privilegia il comfort quando non si sa).
    Origine: "forced" | "auto" | "unknown".
    """
    if mode == PRESENCE_FORCE_PRESENT:
        return True, "forced"
    if mode == PRESENCE_FORCE_ABSENT:
        return False, "forced"

    valid = [s for s in sources if s.present is not None]
    if not valid:
        return None, "unknown"
    if any(s.present for s in valid):
        return True, PRESENCE_AUTO

    # Tutti assenti: l'assenza diventa effettiva dopo il ritardo configurato,
    # contato dall'ultima sorgente che ha cambiato stato.
    latest = max(s.last_changed for s in valid)
    if now - latest >= timedelta(minutes=absence_delay_min):
        return False, PRESENCE_AUTO
    return True, PRESENCE_AUTO


@dataclass(frozen=True)
class Resolution:
    preset: str  # "" quando il target è un valore numerico senza preset
    target: float
    reason: str


@dataclass(frozen=True)
class Override:
    """Forzatura a tempo (boost o regolazione manuale): preset oppure target."""

    until: datetime
    preset: str | None = None
    target: float | None = None
    source: str = "manual"  # "manual" | "boost"


def resolve_target(
    *,
    hvac_mode: str,
    manual_preset: str,
    present: bool | None,
    ignore_presence: bool,
    presets: dict[str, float],
    schedule_preset: str | None = None,
    override: Override | None = None,
    holiday_preset: str | None = None,
) -> Resolution:
    """Risolve preset e target (spec §3).

    Ordine: spento -> mantenimento manuale (HEAT) -> override a tempo -> ferie
    -> fascia di schedule (ridotta se assenti) -> default di zona.
    L'antigelo è sempre il pavimento minimo. `override` va passato solo se
    ancora attivo (la scadenza la gestisce il coordinatore).
    """
    frost = presets[PRESET_FROST]

    if hvac_mode == MODE_OFF:
        return Resolution(PRESET_FROST, frost, REASON_OFF)

    if hvac_mode == MODE_HEAT:
        preset = manual_preset if manual_preset in presets else PRESET_COMFORT
        return Resolution(preset, max(presets[preset], frost), REASON_MANUAL)

    # AUTO
    if override is not None:
        if override.target is not None:
            return Resolution("", max(override.target, frost), REASON_MANUAL)
        if override.preset in presets:
            return Resolution(
                override.preset, max(presets[override.preset], frost), REASON_MANUAL
            )

    if holiday_preset in presets:
        return Resolution(
            holiday_preset, max(presets[holiday_preset], frost), REASON_HOLIDAY
        )

    if schedule_preset is None:
        preset = DEFAULT_ZONE_PRESET
        return Resolution(preset, max(presets[preset], frost), REASON_NO_SCHEDULE)

    if (
        schedule_preset == PRESET_COMFORT
        and present is False
        and not ignore_presence
    ):
        return Resolution(
            PRESET_ABSENCE, max(presets[PRESET_ABSENCE], frost), REASON_ABSENCE
        )

    return Resolution(
        schedule_preset, max(presets[schedule_preset], frost), REASON_SCHEDULE
    )


def update_window_suspension(
    *,
    previously_suspended: bool,
    windows: list[tuple[bool, datetime]],
    now: datetime,
    open_delay_min: float,
    close_delay_min: float,
) -> bool:
    """Calcola se la zona è sospesa per finestra aperta.

    windows: lista di (aperta, ultimo_cambio) per ogni sensore. Un sensore
    sconosciuto va escluso dal chiamante (trattato come chiuso).
    Sospende dopo `open_delay` con almeno una finestra aperta; riprende dopo
    `close_delay` con tutte chiuse; nel frattempo mantiene lo stato precedente.
    """
    if not windows:
        return False

    open_ones = [changed for is_open, changed in windows if is_open]
    if open_ones:
        # Basta una finestra aperta da abbastanza tempo
        if any(now - c >= timedelta(minutes=open_delay_min) for c in open_ones):
            return True
        return previously_suspended

    closed_since = max(changed for _, changed in windows)
    if now - closed_since >= timedelta(minutes=close_delay_min):
        return False
    return previously_suspended
