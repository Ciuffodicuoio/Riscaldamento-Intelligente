"""Storico a intervalli fissi per l'apprendimento (logica pura).

Ogni zona produce una riga ogni 5 minuti con i valori medi pesati sul tempo:
    [inizio_epoch_s, T, T_esterna, frazione_relè_acceso, frazione_richiesta,
     target, flags, umidità_zona, umidità_esterna, radiazione_solare, vento]
Le ultime quattro sono state aggiunte nella v0.4.1: le righe più vecchie hanno
solo i primi sette valori.
`T`, `T_esterna`, `frazione_*` e `target` sono None se nell'intervallo non c'è
stato alcun dato valido. flags: bit0 finestra sospesa, bit1 presenza,
bit2 simulazione (relè non pilotato da noi).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

BUCKET_S = 300
MAX_GAP_S = 900  # oltre: nessun dato (HA fermo), non si estrapola
MIN_COVERAGE = 0.5  # frazione minima dell'intervallo coperta da campioni

FLAG_WINDOW = 1
FLAG_PRESENT = 2
FLAG_SIMULATION = 4
EXTRA_COUNT = 4  # umidità zona, umidità esterna, radiazione solare, vento


@dataclass
class _Sample:
    ts: float
    temp: float | None
    outdoor: float | None
    relay: bool | None
    requested: bool
    target: float | None
    flags: int
    extra: tuple[float | None, ...] = (None,) * EXTRA_COUNT


@dataclass
class _Acc:
    start: float
    covered: float = 0.0
    temp: list[float] = field(default_factory=lambda: [0.0, 0.0])  # somma pesata, peso
    outdoor: list[float] = field(default_factory=lambda: [0.0, 0.0])
    relay: list[float] = field(default_factory=lambda: [0.0, 0.0])  # tempo acceso, peso
    requested: float = 0.0
    target: list[float] = field(default_factory=lambda: [0.0, 0.0])
    flags: int = 0
    extra: list[list[float]] = field(
        default_factory=lambda: [[0.0, 0.0] for _ in range(EXTRA_COUNT)]
    )


def _avg(pair: list[float], digits: int) -> float | None:
    return round(pair[0] / pair[1], digits) if pair[1] > 0 else None


class Bucketizer:
    """Campionamento "sample and hold": ogni campione vale fino al successivo."""

    def __init__(self, bucket_s: int = BUCKET_S, max_gap_s: int = MAX_GAP_S) -> None:
        self._bucket = bucket_s
        self._max_gap = max_gap_s
        self._last: _Sample | None = None
        self._acc: _Acc | None = None

    def add(
        self,
        ts: float,
        temp: float | None,
        outdoor: float | None,
        relay: bool | None,
        requested: bool,
        target: float | None,
        flags: int,
        extra: tuple[float | None, ...] = (None,) * EXTRA_COUNT,
    ) -> list[list[Any]]:
        """Registra un campione; restituisce le righe completate."""
        rows: list[list[Any]] = []
        last = self._last
        if last is not None and ts > last.ts and ts - last.ts <= self._max_gap:
            t0 = last.ts
            while t0 < ts:
                start = (t0 // self._bucket) * self._bucket
                seg_end = min(ts, start + self._bucket)
                if self._acc is not None and self._acc.start != start:
                    self._close(rows)
                if self._acc is None:
                    self._acc = _Acc(start)
                self._accumulate(self._acc, last, seg_end - t0)
                t0 = seg_end
        elif last is not None and ts - last.ts > self._max_gap:
            self._close(rows)  # buco: chiude l'intervallo parziale e riparte
        self._last = _Sample(ts, temp, outdoor, relay, requested, target, flags, tuple(extra))
        return rows

    def _close(self, rows: list[list[Any]]) -> None:
        acc, self._acc = self._acc, None
        if acc is None or acc.covered < MIN_COVERAGE * self._bucket:
            return
        rows.append(
            [
                int(acc.start),
                _avg(acc.temp, 2),
                _avg(acc.outdoor, 2),
                _avg(acc.relay, 2),
                round(acc.requested / acc.covered, 2),
                _avg(acc.target, 1),
                acc.flags,
                *[_avg(pair, 1) for pair in acc.extra],
            ]
        )

    @staticmethod
    def _accumulate(acc: _Acc, s: _Sample, dt: float) -> None:
        acc.covered += dt
        if s.temp is not None:
            acc.temp[0] += s.temp * dt
            acc.temp[1] += dt
        if s.outdoor is not None:
            acc.outdoor[0] += s.outdoor * dt
            acc.outdoor[1] += dt
        if s.relay is not None:
            acc.relay[0] += dt if s.relay else 0.0
            acc.relay[1] += dt
        if s.requested:
            acc.requested += dt
        if s.target is not None:
            acc.target[0] += s.target * dt
            acc.target[1] += dt
        acc.flags = s.flags
        for pair, value in zip(acc.extra, s.extra):
            if value is not None:
                pair[0] += value * dt
                pair[1] += dt


def prune_rows(rows: list[list[Any]], now_ts: float, days: float) -> list[list[Any]]:
    """Scarta le righe più vecchie della finestra di conservazione."""
    limit = now_ts - days * 86400
    return [r for r in rows if r[0] >= limit]
