"""Test del controller classico (logica pura)."""

from datetime import datetime, timedelta, timezone

import pytest

from custom_components.ghisa_climate.controller import (
    ControlInput,
    ControlParams,
    decide,
    preheat_lead,
)

NOW = datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc)
P = ControlParams()


def inp(**over):
    base = dict(
        now=NOW, control_temp=20.0, target=21.0, frost_temp=7.0, hvac_mode="auto",
        window_suspended=False, previous=False, last_change=None,
    )
    base.update(over)
    return ControlInput(**base)


def ago(minutes):
    return NOW - timedelta(minutes=minutes)


# ------------------------------------------------------------------ isteresi
def test_turns_on_below_threshold():
    d = decide(inp(control_temp=20.7), P)  # 21 - 0.3 = 20.7 -> accende (<=)
    assert (d.heat, d.reason) == (True, "heating")


def test_stays_off_inside_dead_band():
    d = decide(inp(control_temp=20.8), P)
    assert (d.heat, d.reason) == (False, "idle")


def test_stays_on_until_above_target_plus_off_margin():
    assert decide(inp(control_temp=21.05, previous=True), P).heat is True
    assert decide(inp(control_temp=21.1, previous=True), P).heat is False


# ------------------------------------------------------------- tempi minimi
def test_min_on_time_blocks_early_shutdown():
    d = decide(inp(control_temp=21.3, previous=True, last_change=ago(4)), P)
    assert (d.heat, d.reason) == (True, "min_time")
    d = decide(inp(control_temp=21.3, previous=True, last_change=ago(11)), P)
    assert (d.heat, d.reason) == (False, "idle")


def test_min_off_time_blocks_early_start():
    d = decide(inp(control_temp=19.0, previous=False, last_change=ago(3)), P)
    assert (d.heat, d.reason) == (False, "min_time")
    assert decide(inp(control_temp=19.0, previous=False, last_change=ago(12)), P).heat is True


def test_overshoot_bypasses_min_on_time():
    d = decide(inp(control_temp=22.0, previous=True, last_change=ago(1)), P)  # +1.0 K
    assert (d.heat, d.reason) == (False, "idle")


def test_no_last_change_means_free_to_switch():
    assert decide(inp(control_temp=19.0, previous=False, last_change=None), P).heat is True


# ------------------------------------------------------------------- sicurezza
def test_frost_overrides_everything():
    for kw in (dict(hvac_mode="off"), dict(window_suspended=True), dict(previous=False, last_change=ago(0.1))):
        d = decide(inp(control_temp=6.5, **kw), P)
        assert (d.heat, d.reason) == (True, "frost"), kw


def test_zone_off_never_heats_above_frost():
    d = decide(inp(control_temp=15.0, hvac_mode="off"), P)
    assert (d.heat, d.reason) == (False, "off")


def test_window_suspends_heating():
    d = decide(inp(control_temp=15.0, window_suspended=True), P)
    assert (d.heat, d.reason) == (False, "window")


# --------------------------------------------------------------- preriscaldo
def test_preheat_lead_is_proportional_and_capped():
    assert preheat_lead(P, 2.0) == timedelta(minutes=80)
    assert preheat_lead(P, 10.0) == timedelta(minutes=240)  # tetto 4 h
    assert preheat_lead(P, -1.0) == timedelta(0)


def pre(temp, minutes_to_change, **over):
    return inp(
        control_temp=temp, target=19.0, next_change=NOW + timedelta(minutes=minutes_to_change),
        next_target=21.0, **over,
    )


def test_preheat_starts_at_lead_time():
    # 19.0 -> 21: deficit 2.0 K -> anticipo 80 min
    assert decide(pre(19.0, 90), P).heat is False  # troppo presto
    d = decide(pre(19.0, 75), P)
    assert (d.heat, d.reason) == (True, "preheat")


def test_preheat_disabled_by_switch():
    d = decide(pre(19.0, 30, preheat_enabled=False), P)
    assert d.heat is False


def test_preheat_not_used_when_already_at_next_target():
    assert decide(pre(21.2, 5), P).heat is False


def test_preheat_keeps_heating_until_next_target_reached():
    d = decide(pre(20.5, 10, previous=True), P)  # deficit 0.5 K -> anticipo 20 min
    assert (d.heat, d.reason) == (True, "preheat")


def test_preheat_continues_when_lead_shrinks_below_remaining_time():
    # 20.5 a 30 min dal cambio: l'anticipo calcolato (20 min) non basterebbe,
    # ma il preriscaldo era già in corso e non deve interrompersi
    cont = decide(pre(20.5, 30, previous=True, previous_reason="preheat"), P)
    assert (cont.heat, cont.reason) == (True, "preheat")
    stop = decide(pre(20.5, 30, previous=True, previous_reason="heating"), P)
    assert stop.heat is False


def test_no_preheat_when_next_target_is_lower():
    d = decide(inp(control_temp=20.0, target=21.0, next_change=NOW + timedelta(minutes=10), next_target=19.0), P)
    assert d.heat is True and d.reason == "heating"  # mantiene il target attuale (20 <= 20.7)


# ---------------------------------------------------------------- ripiego
def test_fallback_duty_cycle_follows_outdoor_temperature():
    # target 19, esterna 5: duty = 14/40 = 0.35 -> 21 min ogni ora
    on = [decide(inp(control_temp=None, target=19.0, outdoor_temp=5.0, now=NOW.replace(minute=m)), P) for m in range(60)]
    assert sum(d.heat for d in on) == 21
    assert all(d.reason == "fallback" for d in on)


def test_fallback_is_capped_and_zero_when_warm_outside():
    cold = [decide(inp(control_temp=None, target=21.0, outdoor_temp=-15.0, now=NOW.replace(minute=m)), P).heat for m in range(60)]
    assert sum(cold) == 24  # tetto 40 %
    warm = [decide(inp(control_temp=None, target=19.0, outdoor_temp=22.0, now=NOW.replace(minute=m)), P).heat for m in range(60)]
    assert sum(warm) == 0


def test_fallback_without_outdoor_uses_default_duty():
    on = [decide(inp(control_temp=None, now=NOW.replace(minute=m)), P).heat for m in range(60)]
    assert sum(on) == 15  # 25 %


def test_fallback_respects_window_and_off():
    assert decide(inp(control_temp=None, window_suspended=True), P).reason == "window"
    assert decide(inp(control_temp=None, hvac_mode="off"), P).reason == "off"


@pytest.mark.parametrize("temp", [None])
def test_off_mode_without_sensor_stays_off(temp):
    assert decide(inp(control_temp=temp, hvac_mode="off"), P).heat is False


# ------------------------------------------------ compensazione climatica (v0.4)
from custom_components.ghisa_climate.controller import compensation  # noqa: E402


def test_compensation_is_off_by_default():
    assert compensation(0.0, 12.0, 2.0, 0.0) == 0.0


def test_compensation_scales_with_cold_and_is_capped():
    assert compensation(0.1, 12.0, 2.0, 2.0) == 1.0  # 0,1 × (12 − 2)
    assert compensation(0.1, 12.0, 2.0, 0.0) == 1.2
    assert compensation(0.1, 12.0, 2.0, -20.0) == 2.0  # tetto
    assert compensation(0.1, 12.0, 2.0, 15.0) == 0.0  # sopra il riferimento: niente
    assert compensation(0.1, 12.0, 2.0, None) == 0.0  # esterna ignota: niente
