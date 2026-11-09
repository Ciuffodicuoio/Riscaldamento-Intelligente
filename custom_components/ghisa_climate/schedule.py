"""Schedule settimanale e calendario ferie (logica pura, senza Home Assistant).

Gli orari sono "wall clock" locali: il chiamante passa datetime naive già
convertiti nel fuso orario di casa. Le fasce che attraversano la mezzanotte
vanno divise dal chiamante (la card): ogni fascia sta dentro lo stesso giorno,
con fine fino a "24:00".
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from .const import (
    DEFAULT_ZONE_PRESET,
    PRESET_ABSENCE,
    PRESET_COMFORT,
    PRESET_FROST,
    PRESET_HOLIDAY,
    PRESET_NIGHT,
)

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SLOT_PRESETS = (PRESET_COMFORT, PRESET_ABSENCE, PRESET_NIGHT)
HOLIDAY_PRESETS = (PRESET_HOLIDAY, PRESET_FROST)
MAX_SLOTS_PER_DAY = 12
MAX_HOLIDAYS = 50
NEXT_CHANGE_HORIZON_DAYS = 8

_TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def empty_week() -> dict[str, list[dict[str, str]]]:
    return {day: [] for day in DAYS}


def parse_hhmm(value: Any) -> int:
    """'HH:MM' -> minuti da mezzanotte; '24:00' -> 1440."""
    if value == "24:00":
        return 1440
    if not isinstance(value, str) or not _TIME_RE.match(value):
        raise ValueError(f"Orario non valido: {value!r} (usa HH:MM)")
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def normalize_week(raw: Any) -> dict[str, list[dict[str, str]]]:
    """Valida e porta in forma canonica una settimana di fasce.

    Solleva ValueError (con messaggio in italiano) se qualcosa non va.
    """
    if not isinstance(raw, dict):
        raise ValueError("Lo schedule deve essere un oggetto con i giorni della settimana")
    unknown = set(raw) - set(DAYS)
    if unknown:
        raise ValueError(f"Giorni sconosciuti: {', '.join(sorted(map(str, unknown)))}")

    week = empty_week()
    for day in DAYS:
        slots = raw.get(day) or []
        if not isinstance(slots, list):
            raise ValueError(f"{day}: le fasce devono essere una lista")
        if len(slots) > MAX_SLOTS_PER_DAY:
            raise ValueError(f"{day}: massimo {MAX_SLOTS_PER_DAY} fasce al giorno")
        parsed: list[tuple[int, int, str]] = []
        for slot in slots:
            if not isinstance(slot, dict) or set(slot) != {"start", "end", "preset"}:
                raise ValueError(f"{day}: ogni fascia ha solo start, end e preset")
            start, end = parse_hhmm(slot["start"]), parse_hhmm(slot["end"])
            if start >= end:
                raise ValueError(
                    f"{day}: la fascia {slot['start']}-{slot['end']} deve finire dopo l'inizio "
                    "(per attraversare la mezzanotte dividila in due)"
                )
            if slot["preset"] not in SLOT_PRESETS:
                raise ValueError(
                    f"{day}: preset {slot['preset']!r} non ammesso nelle fasce "
                    f"({', '.join(SLOT_PRESETS)})"
                )
            parsed.append((start, end, slot["preset"]))
        parsed.sort()
        for (_, prev_end, _), (next_start, _, _) in zip(parsed, parsed[1:]):
            if next_start < prev_end:
                raise ValueError(f"{day}: le fasce non possono sovrapporsi")
        week[day] = [
            {
                "start": f"{s // 60:02d}:{s % 60:02d}",
                "end": "24:00" if e == 1440 else f"{e // 60:02d}:{e % 60:02d}",
                "preset": p,
            }
            for s, e, p in parsed
        ]
    return week


def active_preset(week: dict[str, list[dict[str, str]]], now: datetime) -> str | None:
    """Preset della fascia attiva a `now` (wall clock), None se fuori fascia."""
    minutes = now.hour * 60 + now.minute
    for slot in week.get(DAYS[now.weekday()], []):
        if parse_hhmm(slot["start"]) <= minutes < parse_hhmm(slot["end"]):
            return slot["preset"]
    return None


def _effective(preset: str | None) -> str:
    return preset or DEFAULT_ZONE_PRESET


def next_change(
    week: dict[str, list[dict[str, str]]], now: datetime
) -> tuple[datetime, str] | None:
    """Prossimo istante in cui il preset effettivo cambia, e il preset che inizia.

    Fuori fascia il preset effettivo è quello di default della zona: due fasce
    consecutive con lo stesso preset non generano un cambio. None se lo
    schedule è vuoto o il preset non cambia mai nell'orizzonte.
    """
    current = _effective(active_preset(week, now))
    boundaries: set[datetime] = set()
    for offset in range(NEXT_CHANGE_HORIZON_DAYS + 1):
        day = datetime.combine(now.date() + timedelta(days=offset), datetime.min.time())
        for slot in week.get(DAYS[day.weekday()], []):
            for label in ("start", "end"):
                moment = day + timedelta(minutes=parse_hhmm(slot[label]))
                if moment > now:
                    boundaries.add(moment)
    for moment in sorted(boundaries):
        preset = _effective(active_preset(week, moment))
        if preset != current:
            return moment, preset
    return None


# ------------------------------------------------------------------------ ferie
def _parse_date(value: Any, label: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{label}: data non valida (usa AAAA-MM-GG)")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{label}: data non valida {value!r} (usa AAAA-MM-GG)") from None


def normalize_holidays(
    raw: Any, valid_zone_ids: set[str] | None = None
) -> list[dict[str, Any]]:
    """Valida il calendario ferie. `zones` vuoto = tutte le zone."""
    if not isinstance(raw, list):
        raise ValueError("Il calendario ferie deve essere una lista")
    if len(raw) > MAX_HOLIDAYS:
        raise ValueError(f"Massimo {MAX_HOLIDAYS} periodi di ferie")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("Ogni periodo di ferie deve essere un oggetto")
        unknown = set(item) - {"id", "start_date", "end_date", "preset", "zones"}
        if unknown:
            raise ValueError(f"Campi sconosciuti nelle ferie: {', '.join(sorted(unknown))}")
        start = _parse_date(item.get("start_date"), "start_date")
        end = _parse_date(item.get("end_date"), "end_date")
        if end < start:
            raise ValueError("La data di fine ferie precede quella di inizio")
        preset = item.get("preset", PRESET_HOLIDAY)
        if preset not in HOLIDAY_PRESETS:
            raise ValueError(
                f"Preset ferie non valido: {preset!r} ({', '.join(HOLIDAY_PRESETS)})"
            )
        zones = item.get("zones") or []
        if not isinstance(zones, list) or not all(isinstance(z, str) for z in zones):
            raise ValueError("zones deve essere una lista di id di zona")
        if valid_zone_ids is not None and not set(zones) <= valid_zone_ids:
            unknown_zones = ", ".join(sorted(set(zones) - valid_zone_ids))
            raise ValueError(f"Zone sconosciute nelle ferie: {unknown_zones}")
        holiday_id = str(item.get("id") or uuid.uuid4().hex[:8])
        if holiday_id in seen:
            raise ValueError(f"Id ferie duplicato: {holiday_id}")
        seen.add(holiday_id)
        result.append(
            {
                "id": holiday_id,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "preset": preset,
                "zones": zones,
            }
        )
    return result


def active_holiday(
    holidays: list[dict[str, Any]], zone_id: str, today: date
) -> str | None:
    """Preset ferie attivo oggi per la zona (l'antigelo prevale sulle ferie)."""
    active = [
        h["preset"]
        for h in holidays
        if (not h["zones"] or zone_id in h["zones"])
        and date.fromisoformat(h["start_date"]) <= today <= date.fromisoformat(h["end_date"])
    ]
    if not active:
        return None
    return PRESET_FROST if PRESET_FROST in active else PRESET_HOLIDAY
