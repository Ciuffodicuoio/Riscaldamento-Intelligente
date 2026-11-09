"""Test della logica pura di schedule, ferie e override."""

from datetime import date, datetime, timedelta, timezone

import pytest

from custom_components.ghisa_climate.const import DEFAULT_PRESETS
from custom_components.ghisa_climate.logic import (
    MODE_AUTO,
    MODE_HEAT,
    MODE_OFF,
    Override,
    resolve_target,
)
from custom_components.ghisa_climate.schedule import (
    active_holiday,
    active_preset,
    empty_week,
    next_change,
    normalize_holidays,
    normalize_week,
    parse_hhmm,
)

PRESETS = dict(DEFAULT_PRESETS)
# 2026-11-04 è un mercoledì
WED_10 = datetime(2026, 11, 4, 10, 0)


def week(**days):
    w = empty_week()
    w.update(days)
    return w


def slot(start, end, preset="comfort"):
    return {"start": start, "end": end, "preset": preset}


# ------------------------------------------------------------------ parsing
@pytest.mark.parametrize(
    "value,expected", [("00:00", 0), ("06:30", 390), ("23:59", 1439), ("24:00", 1440)]
)
def test_parse_hhmm(value, expected):
    assert parse_hhmm(value) == expected


@pytest.mark.parametrize("bad", ["6:30", "24:01", "12:60", "abc", "", None, 630])
def test_parse_hhmm_rejects(bad):
    with pytest.raises(ValueError):
        parse_hhmm(bad)


# ---------------------------------------------------------------- validazione
def test_normalize_sorts_and_fills_days():
    w = normalize_week({"mon": [slot("18:00", "23:00"), slot("06:30", "08:30")]})
    assert [s["start"] for s in w["mon"]] == ["06:30", "18:00"]
    assert w["tue"] == [] and set(w) == {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}


@pytest.mark.parametrize(
    "bad",
    [
        {"mon": [slot("08:00", "08:00")]},  # durata nulla
        {"mon": [slot("22:00", "06:00")]},  # attraversa la mezzanotte
        {"mon": [slot("06:00", "09:00"), slot("08:00", "10:00")]},  # sovrapposte
        {"mon": [slot("06:00", "09:00", "antigelo")]},  # preset non ammesso
        {"mon": [{"start": "06:00", "end": "09:00"}]},  # manca il preset
        {"lun": []},  # giorno sconosciuto
        {"mon": [slot("06:00", "07:00")] * 13},  # troppe fasce
        "non un dict",
    ],
)
def test_normalize_week_rejects(bad):
    with pytest.raises(ValueError):
        normalize_week(bad)


def test_adjacent_slots_allowed_and_midnight_end():
    w = normalize_week({"sun": [slot("00:00", "12:00"), slot("12:00", "24:00", "notte")]})
    assert w["sun"][1]["end"] == "24:00"


# --------------------------------------------------------------- fascia attiva
def test_active_preset_boundaries():
    w = week(wed=[slot("06:30", "08:30")])
    assert active_preset(w, datetime(2026, 11, 4, 6, 29)) is None
    assert active_preset(w, datetime(2026, 11, 4, 6, 30)) == "comfort"
    assert active_preset(w, datetime(2026, 11, 4, 8, 29)) == "comfort"
    assert active_preset(w, datetime(2026, 11, 4, 8, 30)) is None


def test_active_preset_uses_weekday():
    w = week(thu=[slot("00:00", "24:00")])
    assert active_preset(w, WED_10) is None
    assert active_preset(w, WED_10 + timedelta(days=1)) == "comfort"


# ---------------------------------------------------------------- prossimo cambio
def test_next_change_basic():
    w = week(wed=[slot("17:30", "23:00")])
    assert next_change(w, WED_10) == (datetime(2026, 11, 4, 17, 30), "comfort")
    # dentro la fascia: il prossimo cambio è la fine (torna al default = assenza)
    assert next_change(w, datetime(2026, 11, 4, 20, 0)) == (datetime(2026, 11, 4, 23, 0), "assenza")


def test_next_change_wraps_to_next_day_and_week():
    w = week(thu=[slot("06:30", "08:30")])
    assert next_change(w, datetime(2026, 11, 4, 22, 0)) == (datetime(2026, 11, 5, 6, 30), "comfort")
    # solo il giovedì: da giovedì sera il prossimo è giovedì dopo
    assert next_change(w, datetime(2026, 11, 5, 9, 0)) == (datetime(2026, 11, 12, 6, 30), "comfort")


def test_next_change_empty_schedule_is_none():
    assert next_change(empty_week(), WED_10) is None


def test_adjacent_same_preset_is_not_a_change():
    w = week(wed=[slot("08:00", "12:00"), slot("12:00", "18:00")])
    assert next_change(w, datetime(2026, 11, 4, 9, 0)) == (datetime(2026, 11, 4, 18, 0), "assenza")


def test_slot_equal_to_default_preset_is_not_a_change():
    w = week(wed=[slot("08:00", "12:00", "assenza")])  # assenza è il default della zona
    assert next_change(w, datetime(2026, 11, 4, 6, 0)) is None


def test_midnight_continuity():
    w = week(
        wed=[slot("21:30", "24:00", "notte")],
        thu=[slot("00:00", "07:00", "notte")],
    )
    assert next_change(w, datetime(2026, 11, 4, 23, 0)) == (datetime(2026, 11, 5, 7, 0), "assenza")


# ------------------------------------------------------------------- ferie
H = {"id": "a", "start_date": "2026-12-20", "end_date": "2027-01-06", "preset": "ferie", "zones": []}


def test_holidays_normalize_assigns_ids_and_validates():
    out = normalize_holidays([{"start_date": "2026-08-01", "end_date": "2026-08-15"}])
    assert out[0]["preset"] == "ferie" and out[0]["id"] and out[0]["zones"] == []
    for bad in (
        [{"start_date": "2026-08-15", "end_date": "2026-08-01"}],
        [{"start_date": "2026-13-01", "end_date": "2026-13-02"}],
        [{"start_date": "2026-08-01", "end_date": "2026-08-02", "preset": "comfort"}],
        [{"start_date": "2026-08-01", "end_date": "2026-08-02", "zones": ["x"]}],
        "no",
    ):
        with pytest.raises(ValueError):
            normalize_holidays(bad, {"giorno", "notte"})


def test_active_holiday_inclusive_dates_and_zones():
    assert active_holiday([H], "giorno", date(2026, 12, 20)) == "ferie"
    assert active_holiday([H], "giorno", date(2027, 1, 6)) == "ferie"
    assert active_holiday([H], "giorno", date(2027, 1, 7)) is None
    only_notte = dict(H, zones=["notte"])
    assert active_holiday([only_notte], "giorno", date(2026, 12, 25)) is None
    assert active_holiday([only_notte], "notte", date(2026, 12, 25)) == "ferie"


def test_frost_holiday_wins_over_holiday():
    frost = dict(H, id="b", preset="antigelo")
    assert active_holiday([H, frost], "giorno", date(2026, 12, 25)) == "antigelo"


# ------------------------------------------------------- priorità del target
NOW = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)


def kw(**over):
    base = dict(
        hvac_mode=MODE_AUTO, manual_preset="comfort", present=True,
        ignore_presence=False, presets=PRESETS,
    )
    base.update(over)
    return base


def test_override_beats_holiday_and_schedule():
    ov = Override(until=NOW + timedelta(hours=2), target=23.5)
    r = resolve_target(**kw(schedule_preset="notte", holiday_preset="ferie", override=ov))
    assert (r.preset, r.target, r.reason) == ("", 23.5, "manual")


def test_override_with_preset():
    ov = Override(until=NOW + timedelta(hours=2), preset="comfort", source="boost")
    r = resolve_target(**kw(override=ov, present=False))
    assert (r.preset, r.target, r.reason) == ("comfort", 21.0, "manual")


def test_holiday_beats_schedule():
    r = resolve_target(**kw(schedule_preset="comfort", holiday_preset="ferie"))
    assert (r.preset, r.target, r.reason) == ("ferie", 17.0, "holiday")


def test_frost_holiday():
    r = resolve_target(**kw(holiday_preset="antigelo"))
    assert (r.target, r.reason) == (7.0, "holiday")


def test_off_and_heat_ignore_override_and_holiday():
    ov = Override(until=NOW + timedelta(hours=2), target=25.0)
    r_off = resolve_target(**kw(hvac_mode=MODE_OFF, override=ov, holiday_preset="ferie"))
    assert (r_off.target, r_off.reason) == (7.0, "off")
    r_heat = resolve_target(**kw(hvac_mode=MODE_HEAT, override=ov, holiday_preset="ferie"))
    assert (r_heat.target, r_heat.reason) == (21.0, "manual")


def test_override_target_never_below_frost():
    ov = Override(until=NOW + timedelta(hours=1), target=3.0)
    assert resolve_target(**kw(override=ov)).target == 7.0
