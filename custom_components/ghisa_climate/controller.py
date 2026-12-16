"""Controller di zona (logica pura, senza Home Assistant): modo classico.

Decide se la zona deve chiedere calore. Il modo predittivo (modello termico
appreso) arriva con lo Step 6b: questo è il modo di osservazione/ripiego della
spec §5.2, con preriscaldo a anticipo proporzionale al salto richiesto.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .const import (
    DECISION_FALLBACK,
    DECISION_FROST,
    DECISION_HEATING,
    DECISION_IDLE,
    DECISION_MIN_TIME,
    DECISION_OFF,
    DECISION_PREHEAT,
    DECISION_WINDOW,
)

MODE_OFF = "off"


@dataclass(frozen=True)
class ControlParams:
    on_below: float = 0.3  # K sotto il target per accendere
    off_above: float = 0.1  # K sopra il target per spegnere (la ghisa ha overshoot)
    min_on_min: float = 10
    min_off_min: float = 10
    bypass_overshoot: float = 1.0  # K sopra il target: spegne ignorando il tempo minimo
    preheat_min_per_k: float = 40  # minuti di anticipo per ogni K da recuperare (provvisorio)
    preheat_max_min: float = 240
    fallback_period_min: float = 60
    fallback_max_duty: float = 0.4
    fallback_default_duty: float = 0.25
    fallback_span_k: float = 40.0  # duty = (target - esterna) / span, limitato al massimo


@dataclass(frozen=True)
class ControlInput:
    now: datetime  # aware
    control_temp: float | None
    target: float
    frost_temp: float
    hvac_mode: str
    window_suspended: bool
    previous: bool  # ultima richiesta di calore decisa
    last_change: datetime | None  # quando la richiesta è cambiata l'ultima volta
    next_change: datetime | None = None
    next_target: float | None = None  # target che inizia al prossimo cambio, se > target
    preheat_enabled: bool = True
    outdoor_temp: float | None = None
    previous_reason: str | None = None  # motivo dell'ultima decisione


@dataclass(frozen=True)
class Decision:
    heat: bool
    reason: str
    setpoint: float | None = None  # target effettivamente inseguito (preriscaldo incluso)


def preheat_lead(params: ControlParams, deficit_k: float) -> timedelta:
    """Anticipo di preriscaldo per recuperare `deficit_k` kelvin."""
    minutes = min(params.preheat_max_min, params.preheat_min_per_k * max(0.0, deficit_k))
    return timedelta(minutes=minutes)


def _fallback(inp: ControlInput, params: ControlParams) -> Decision:
    """Nessun sensore valido: cicli a durata fissa, con tetto (spec §8)."""
    if inp.outdoor_temp is None:
        duty = params.fallback_default_duty
    else:
        duty = (inp.target - inp.outdoor_temp) / params.fallback_span_k
    duty = min(params.fallback_max_duty, max(0.0, duty))
    period = params.fallback_period_min
    minute_in_period = (inp.now.hour * 60 + inp.now.minute) % period
    return Decision(minute_in_period < duty * period, DECISION_FALLBACK)


def decide(inp: ControlInput, params: ControlParams) -> Decision:
    """Decisione per un tick (spec §5, modo classico)."""
    if inp.hvac_mode == MODE_OFF and inp.control_temp is None:
        return Decision(False, DECISION_OFF)

    temp = inp.control_temp

    # 1) Antigelo: vince su tutto, anche su OFF, finestre e tempi minimi
    if temp is not None and temp <= inp.frost_temp:
        return Decision(True, DECISION_FROST)

    if inp.hvac_mode == MODE_OFF:
        return Decision(False, DECISION_OFF)

    # 2) Finestra aperta: nessuna richiesta di calore
    if inp.window_suspended:
        return Decision(False, DECISION_WINDOW)

    # 3) Sensori non validi: ripiego a cicli fissi
    if temp is None:
        return _fallback(inp, params)

    # 4) Preriscaldo: il target della prossima fascia vale da (inizio - anticipo)
    setpoint = inp.target
    preheating = False
    if (
        inp.preheat_enabled
        and inp.next_change is not None
        and inp.next_target is not None
        and inp.next_target > inp.target
        and temp < inp.next_target
    ):
        lead = preheat_lead(params, inp.next_target - temp)
        # Il deficit cala man mano che la zona si scalda: senza memoria l'anticipo
        # si accorcerebbe e il preriscaldo si interromperebbe a metà. Una volta
        # iniziato prosegue fino al target della fascia o al cambio di fascia.
        continuing = inp.previous and inp.previous_reason == DECISION_PREHEAT and inp.now < inp.next_change
        if continuing or inp.now >= inp.next_change - lead:
            setpoint = inp.next_target
            preheating = True

    # 5) Isteresi attorno al setpoint
    if inp.previous:
        want = temp < setpoint + params.off_above
    else:
        want = temp <= setpoint - params.on_below

    # 6) Tempi minimi di accensione/spegnimento (anti ciclo breve)
    if want != inp.previous and inp.last_change is not None:
        elapsed = inp.now - inp.last_change
        required = params.min_on_min if inp.previous else params.min_off_min
        overshoot = (not want) and temp >= setpoint + params.bypass_overshoot
        if elapsed < timedelta(minutes=required) and not overshoot:
            return Decision(inp.previous, DECISION_MIN_TIME, setpoint)

    if want:
        return Decision(True, DECISION_PREHEAT if preheating else DECISION_HEATING, setpoint)
    return Decision(False, DECISION_IDLE, setpoint)


def compensation(k: float, ref: float, max_c: float, outdoor: float | None) -> float:
    """Correzione climatica del target in °C: k × (riferimento − esterna), tra 0 e max.

    Con k = 0 (predefinito) è spenta. Senza temperatura esterna non corregge.
    """
    if k <= 0 or outdoor is None:
        return 0.0
    return round(min(max(0.0, max_c), max(0.0, k * (ref - outdoor))), 2)
