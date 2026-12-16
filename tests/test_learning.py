"""Test dell'apprendimento in osservazione (logica pura)."""

import random

from custom_components.ghisa_climate.history import BUCKET_S, FLAG_SIMULATION, FLAG_WINDOW
from custom_components.ghisa_climate.learning import estimate_gain

T0 = 1_000_000 * BUCKET_S
NOW = T0 + 10 * 86400


def synth(gain=0.6, loss=-0.1, n=12 * 24 * 6, flags=0, seed=1, constant_relay=None):
    """Righe da 5 minuti: la temperatura sale di gain·relè + loss °C/h (rumore minimo)."""
    rnd = random.Random(seed)
    rows, temp = [], 20.0
    relay = 0.0
    for i in range(n):
        if constant_relay is None and i % 36 == 0:  # il relè cambia ogni 3 ore
            relay = rnd.choice([0.0, 0.5, 1.0])
        r = relay if constant_relay is None else constant_relay
        rows.append([T0 + i * BUCKET_S, round(temp, 3), 8.0, r, r, 21.0, flags])
        temp += (gain * r + loss) / 12
    return rows


def test_recovers_known_gain():
    est = estimate_gain(synth(0.6, -0.1), NOW)
    assert est is not None
    assert abs(est.gain - 0.6) < 0.02 and abs(est.offset + 0.1) < 0.02
    assert est.r2 > 0.95
    assert 95 <= est.preheat_min_per_c <= 105  # 60 / 0,6 = 100 min/°C


def test_not_enough_data_gives_none():
    assert estimate_gain(synth(n=40), NOW) is None


def test_constant_relay_is_not_identifiable():
    assert estimate_gain(synth(constant_relay=0.0), NOW) is None


def test_window_and_simulation_rows_are_excluded():
    assert estimate_gain(synth(flags=FLAG_WINDOW), NOW) is None
    assert estimate_gain(synth(flags=FLAG_SIMULATION), NOW) is None


def test_gaps_break_windows():
    rows = synth()
    for i in range(0, len(rows), 20):  # un buco ogni 20 righe: nessuna finestra completa da 2 h
        rows[i][0] += 1
    assert estimate_gain(rows, NOW) is None


def test_unreliable_fit_proposes_no_preheat():
    rnd = random.Random(3)
    rows = synth()
    for r in rows:
        r[1] = round(20 + rnd.uniform(-1, 1), 2)  # temperatura slegata dal relè
    est = estimate_gain(rows, NOW)
    assert est is None or est.preheat_min_per_c is None
