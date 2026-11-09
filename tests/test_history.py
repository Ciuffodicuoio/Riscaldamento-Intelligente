"""Test dello storico a intervalli (logica pura)."""

from custom_components.ghisa_climate.history import Bucketizer, prune_rows

B = 300
T0 = 1_000_000 * B  # inizio di un intervallo (multiplo di 300)


def add(bz, ts, temp=20.0, outdoor=5.0, relay=False, req=False, target=21.0, flags=0):
    return bz.add(ts, temp, outdoor, relay, req, target, flags)


def test_no_row_until_bucket_is_complete():
    bz = Bucketizer()
    assert add(bz, T0) == []
    assert add(bz, T0 + 100) == []
    assert add(bz, T0 + 299) == []


def test_time_weighted_average_and_fractions():
    bz = Bucketizer()
    add(bz, T0, temp=20.0, relay=True, req=True)          # vale 100 s
    add(bz, T0 + 100, temp=21.0, relay=False, req=False)  # vale 200 s
    add(bz, T0 + 300, temp=21.0)                          # chiude l'intervallo
    rows = add(bz, T0 + 400)                              # apre il successivo: emette il primo
    assert len(rows) == 1
    ts, temp, out, relay, req, target, flags = rows[0]
    assert ts == T0
    assert temp == round((20 * 100 + 21 * 200) / 300, 2)
    assert relay == round(100 / 300, 2)
    assert req == round(100 / 300, 2)
    assert (out, target, flags) == (5.0, 21.0, 0)


def test_sample_spanning_several_buckets_is_split():
    bz = Bucketizer(max_gap_s=2000)
    add(bz, T0 + 150, temp=19.0, relay=True)
    rows = add(bz, T0 + 3 * B + 10)  # 3 intervalli dopo
    # primo intervallo coperto 150 s su 300 (50 %): accettato; poi due interi
    # (il campione cade nel terzo intervallo, che si chiude con il tempo che segue)
    assert [r[0] for r in rows] == [T0, T0 + B, T0 + 2 * B]
    assert rows[0][3] == 1.0 and rows[2][1] == 19.0


def test_gap_does_not_extrapolate():
    bz = Bucketizer()
    add(bz, T0, temp=20.0)
    add(bz, T0 + 100, temp=20.0)
    rows = add(bz, T0 + 100 + 3600)  # un'ora di buco
    assert rows == []  # copertura 100 s < 50 %: scartato, niente dati inventati
    # dopo il buco si riparte pulito
    add(bz, T0 + 3700 + 100)
    assert add(bz, T0 + 3700 + 700) is not None


def test_low_coverage_bucket_dropped():
    bz = Bucketizer()
    add(bz, T0 + 280)           # solo gli ultimi 20 s del primo intervallo
    rows = add(bz, T0 + 320)
    assert rows == []
    rows = add(bz, T0 + 620)    # chiude il secondo (copertura piena, 300 s)
    rows += add(bz, T0 + 640)
    assert [r[0] for r in rows] == [T0 + B]


def test_unknown_values_are_none_not_zero():
    bz = Bucketizer()
    bz.add(T0, None, None, None, False, None, 0)
    bz.add(T0 + 300, None, None, None, False, None, 0)
    rows = bz.add(T0 + 301, None, None, None, False, None, 0)
    assert rows[0][1:4] == [None, None, None] and rows[0][5] is None


def test_prune_rows_by_age():
    rows = [[100, 1], [86400 * 10, 2], [86400 * 40, 3]]
    kept = prune_rows(rows, now_ts=86400 * 41, days=30)  # limite = giorno 11
    assert [r[0] for r in kept] == [86400 * 40]
    assert [r[0] for r in prune_rows(rows, now_ts=86400 * 41, days=35)] == [86400 * 10, 86400 * 40]


def test_row_before_gap_is_emitted_at_the_gap():
    bz = Bucketizer()
    add(bz, T0, temp=20.0)
    add(bz, T0 + 200, temp=20.0)  # 200 s su 300: copertura sufficiente
    rows = add(bz, T0 + 200 + 3600)  # buco: la riga parziale esce subito, non si perde
    assert [r[0] for r in rows] == [T0]
