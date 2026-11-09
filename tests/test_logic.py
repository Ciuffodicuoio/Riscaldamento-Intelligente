"""Test della logica pura: presenza, target, finestre."""

from datetime import datetime, timedelta, timezone

import pytest

from custom_components.ghisa_climate.const import DEFAULT_PRESETS
from custom_components.ghisa_climate.logic import (
    MODE_AUTO,
    MODE_HEAT,
    MODE_OFF,
    PresenceSource,
    resolve_presence,
    resolve_target,
    update_window_suspension,
)

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
PRESETS = dict(DEFAULT_PRESETS)


def src(present, minutes_ago):
    return PresenceSource(present, NOW - timedelta(minutes=minutes_ago))


# ------------------------------------------------------------------ presenza
def test_presence_forced():
    assert resolve_presence("force_present", [src(False, 999)], NOW, 30) == (True, "forced")
    assert resolve_presence("force_absent", [src(True, 0)], NOW, 30) == (False, "forced")


def test_presence_unknown_when_no_valid_source():
    assert resolve_presence("auto", [], NOW, 30) == (None, "unknown")
    assert resolve_presence("auto", [src(None, 5)], NOW, 30) == (None, "unknown")


def test_presence_any_home_wins():
    assert resolve_presence("auto", [src(True, 0), src(False, 500)], NOW, 30)[0] is True


def test_absence_only_after_delay():
    # Tutti fuori da 10 min, ritardo 30: ancora "presente"
    assert resolve_presence("auto", [src(False, 10), src(False, 50)], NOW, 30)[0] is True
    # Tutti fuori da 40 min (l'ultimo cambio conta): assente
    assert resolve_presence("auto", [src(False, 40), src(False, 90)], NOW, 30)[0] is False


def test_absence_delay_counts_from_last_change():
    # Uno è uscito da 90 min, l'altro da 5: il ritardo riparte da 5 min fa
    assert resolve_presence("auto", [src(False, 90), src(False, 5)], NOW, 30)[0] is True


def test_unknown_source_is_ignored():
    assert resolve_presence("auto", [src(None, 0), src(False, 60)], NOW, 30)[0] is False


# -------------------------------------------------------------------- target
def kw(**over):
    base = dict(
        hvac_mode=MODE_AUTO,
        manual_preset="comfort",
        present=True,
        ignore_presence=False,
        presets=PRESETS,
    )
    base.update(over)
    return base


def test_off_is_frost():
    r = resolve_target(**kw(hvac_mode=MODE_OFF))
    assert (r.preset, r.target, r.reason) == ("antigelo", 7.0, "off")


def test_manual_uses_selected_preset_even_if_absent():
    r = resolve_target(**kw(hvac_mode=MODE_HEAT, manual_preset="comfort", present=False))
    assert (r.preset, r.target, r.reason) == ("comfort", 21.0, "manual")


def test_auto_without_schedule_uses_default_preset():
    r = resolve_target(**kw())
    assert (r.preset, r.target, r.reason) == ("assenza", 19.0, "no_schedule")


def test_schedule_comfort_when_present():
    r = resolve_target(**kw(schedule_preset="comfort"))
    assert (r.preset, r.target, r.reason) == ("comfort", 21.0, "schedule")


def test_schedule_comfort_reduced_when_absent():
    r = resolve_target(**kw(schedule_preset="comfort", present=False))
    assert (r.preset, r.target, r.reason) == ("assenza", 19.0, "absence")


def test_schedule_comfort_ignores_absence_if_zone_ignores_presence():
    r = resolve_target(**kw(schedule_preset="comfort", present=False, ignore_presence=True))
    assert (r.preset, r.reason) == ("comfort", "schedule")


def test_unknown_presence_keeps_comfort():
    r = resolve_target(**kw(schedule_preset="comfort", present=None))
    assert (r.preset, r.reason) == ("comfort", "schedule")


def test_night_preset_not_reduced_by_absence():
    r = resolve_target(**kw(schedule_preset="notte", present=False))
    assert (r.preset, r.target, r.reason) == ("notte", 19.0, "schedule")


def test_frost_floor_is_enforced():
    low = dict(PRESETS, assenza=5.0, antigelo=7.0)
    r = resolve_target(**kw(presets=low))
    assert r.target == 7.0


# ------------------------------------------------------------------- finestre
def win(is_open, minutes_ago):
    return (is_open, NOW - timedelta(minutes=minutes_ago))


def call(prev, windows, open_delay=2, close_delay=1):
    return update_window_suspension(
        previously_suspended=prev,
        windows=windows,
        now=NOW,
        open_delay_min=open_delay,
        close_delay_min=close_delay,
    )


def test_no_windows_never_suspends():
    assert call(True, []) is False


def test_suspends_only_after_open_delay():
    assert call(False, [win(True, 1)]) is False
    assert call(False, [win(True, 3)]) is True


def test_resumes_only_after_close_delay():
    assert call(True, [win(False, 0.5)]) is True
    assert call(True, [win(False, 2)]) is False


def test_one_open_among_several_keeps_suspension():
    assert call(False, [win(False, 10), win(True, 5)]) is True


@pytest.mark.parametrize("prev", [True, False])
def test_window_just_opened_keeps_previous_state(prev):
    assert call(prev, [win(True, 0.2)]) is prev
