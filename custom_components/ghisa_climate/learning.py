"""Apprendimento in osservazione dallo storico (logica pura).

Stima, per ogni zona, quanto sale la temperatura per ogni ora di relè acceso.
Modello a un parametro su finestre di 2 ore:

    dT/dt [°C/h] = g · frazione_relè + c

`g` è il guadagno a relè sempre acceso (°C/h); `c` raccoglie le perdite medie e
l'inerzia che il modello semplice non separa. Il risultato serve solo a
osservare e a proporre un valore per il preriscaldo: il controller non lo usa.
Un modello a due masse (aria + radiatori/pareti) arriva più avanti.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .history import BUCKET_S, FLAG_SIMULATION, FLAG_WINDOW

WINDOW_BUCKETS = 24  # 2 ore
STRIDE = 6  # una finestra ogni 30 minuti (le finestre si sovrappongono)
MIN_WINDOWS = 60
MIN_R2 = 0.3
MIN_GAIN = 0.1  # °C/h: sotto, il dato non è credibile
MAX_AGE_DAYS = 21.0
EXCLUDE = FLAG_WINDOW | FLAG_SIMULATION


@dataclass(frozen=True)
class ModelEstimate:
    gain: float  # °C/h a relè sempre acceso
    offset: float  # °C/h a relè spento
    r2: float
    windows: int
    days: float  # giorni di dati coperti dalle finestre usate
    preheat_min_per_c: float | None  # minuti per °C proposti, None se il dato non basta

    def as_dict(self) -> dict[str, Any]:
        return {
            "gain_c_per_h": round(self.gain, 2),
            "offset_c_per_h": round(self.offset, 2),
            "r2": round(self.r2, 2),
            "windows": self.windows,
            "days": round(self.days, 1),
            "suggested_preheat_min_per_c": (
                round(self.preheat_min_per_c) if self.preheat_min_per_c is not None else None
            ),
        }


def estimate_gain(rows: list[list[Any]], now_ts: float) -> ModelEstimate | None:
    """Regressione lineare gain/offset su finestre di 2 ore; None se i dati non bastano."""
    by_ts = {r[0]: r for r in rows if now_ts - r[0] <= MAX_AGE_DAYS * 86400}
    stamps = sorted(by_ts)
    xs: list[float] = []
    ys: list[float] = []
    used: list[float] = []
    for i in range(0, len(stamps) - WINDOW_BUCKETS, STRIDE):
        t0 = stamps[i]
        if t0 + WINDOW_BUCKETS * BUCKET_S not in by_ts:
            continue
        seg = [by_ts.get(t0 + k * BUCKET_S) for k in range(WINDOW_BUCKETS + 1)]
        if any(r is None for r in seg):
            continue
        if any(r[6] & EXCLUDE or r[1] is None or r[3] is None for r in seg):
            continue
        hours = WINDOW_BUCKETS * BUCKET_S / 3600
        ys.append((seg[-1][1] - seg[0][1]) / hours)
        xs.append(sum(r[3] for r in seg[:-1]) / WINDOW_BUCKETS)
        used.append(t0)
    n = len(xs)
    if n < MIN_WINDOWS:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx < 1e-6:  # relè sempre nello stesso stato: il guadagno non è identificabile
        return None
    gain = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    offset = my - gain * mx
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (gain * x + offset)) ** 2 for x, y in zip(xs, ys))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    days = (max(used) - min(used)) / 86400 if used else 0.0
    reliable = gain >= MIN_GAIN and r2 >= MIN_R2
    return ModelEstimate(gain, offset, r2, n, days, 60.0 / gain if reliable else None)
