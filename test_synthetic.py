"""
Test sintetico: genera un database finto di suoni (kick, snare, hat, clap, bassi,
tasti, pluck, pad, lead) con famiglie di suoni MOLTO simili tra loro (come un vero
drum kit), poi prova a ritrovarli dopo averli modificati (volume, EQ, rumore,
riverbero, saturazione, silenzio iniziale).

Uso:  python test_synthetic.py            (stampa le accuratezze)
"""
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt, fftconvolve

import core

SR = 44100
RNG = np.random.default_rng(7)
ALL_SIMS = {}


def env(n, attack, decay):
    t = np.arange(n) / SR
    a = np.minimum(t / max(attack, 1e-4), 1.0)
    return a * np.exp(-t / decay)


def lp(x, fc, order=4):
    return sosfilt(butter(order, fc, "low", fs=SR, output="sos"), x)


def hp(x, fc, order=4):
    return sosfilt(butter(order, fc, "high", fs=SR, output="sos"), x)


def bp(x, lo, hi):
    return sosfilt(butter(3, [lo, hi], "band", fs=SR, output="sos"), x)


def kick(r):
    n = int(SR * r.uniform(0.3, 0.7))
    t = np.arange(n) / SR
    f0, f1, sw = r.uniform(120, 220), r.uniform(38, 58), r.uniform(0.02, 0.06)
    f = f1 + (f0 - f1) * np.exp(-t / sw)
    ph = 2 * np.pi * np.cumsum(f) / SR
    y = np.sin(ph) * env(n, 0.001, r.uniform(0.10, 0.25))
    y += r.uniform(0.0, 0.3) * lp(r.standard_normal(n), 3000) * env(n, 0.0005, 0.01)
    return np.tanh(y * r.uniform(1, 2.5))


def snare(r):
    n = int(SR * r.uniform(0.2, 0.5))
    tone = np.sin(2 * np.pi * r.uniform(160, 260) * np.arange(n) / SR) * env(n, 0.001, 0.06)
    noise = hp(r.standard_normal(n), r.uniform(1500, 4000)) * env(n, 0.001, r.uniform(0.08, 0.2))
    return tone * r.uniform(0.3, 0.8) + noise


def hat(r):
    n = int(SR * r.uniform(0.05, 0.4))
    return hp(r.standard_normal(n), r.uniform(6000, 9000)) * env(n, 0.0005, r.uniform(0.02, 0.12))


def clap(r):
    n = int(SR * 0.35)
    x = bp(r.standard_normal(n), r.uniform(900, 1400), r.uniform(2500, 4500))
    e = sum(env(n, 0.0005, 0.012) * (np.arange(n) / SR > k * 0.011) for k in range(3))
    e += env(n, 0.0005, r.uniform(0.05, 0.12)) * (np.arange(n) / SR > 0.033)
    return x * e


def bass(r):
    n = int(SR * r.uniform(0.5, 1.2))
    t = np.arange(n) / SR
    f = r.uniform(35, 70)
    saw = 2 * ((f * t) % 1) - 1
    y = lp(saw, r.uniform(150, 700)) * 0.7 + np.sin(2 * np.pi * f * t) * 0.6
    return np.tanh(y * r.uniform(1, 3)) * env(n, 0.005, r.uniform(0.3, 0.8))


def keys(r):
    n = int(SR * r.uniform(0.8, 1.6))
    t = np.arange(n) / SR
    f = r.uniform(130, 520)
    y = sum(np.sin(2 * np.pi * f * k * t) * (r.uniform(0.3, 1) / k) * np.exp(-t * k * r.uniform(1.5, 4))
            for k in range(1, 9))
    return y * env(n, 0.003, r.uniform(0.4, 1.0))


def pluck(r):
    n = int(SR * r.uniform(0.4, 0.9))
    t = np.arange(n) / SR
    f = r.uniform(200, 900)
    saw = 2 * ((f * t) % 1) - 1
    return lp(saw, r.uniform(1500, 6000)) * env(n, 0.001, r.uniform(0.1, 0.3))


def pad(r):
    n = int(SR * r.uniform(1.5, 2.5))
    t = np.arange(n) / SR
    f = r.uniform(110, 330)
    y = sum(np.sin(2 * np.pi * f * (1 + d) * t) for d in (-0.006, 0, 0.007, 0.012))
    return y * env(n, r.uniform(0.2, 0.6), 2.0) * 0.3


def lead(r):
    n = int(SR * r.uniform(0.6, 1.2))
    t = np.arange(n) / SR
    f = r.uniform(300, 1000)
    sq = np.sign(np.sin(2 * np.pi * f * t + 3 * np.sin(2 * np.pi * r.uniform(4, 7) * t) * 0.1))
    return lp(sq, r.uniform(2000, 7000)) * env(n, 0.01, r.uniform(0.4, 1.0))


FAMILIES = [kick, snare, hat, clap, bass, keys, pluck, pad, lead]


def make_database(folder: Path, per_family=14):
    for fam in FAMILIES:
        sub = folder / fam.__name__
        sub.mkdir(parents=True, exist_ok=True)
        for i in range(per_family):
            y = fam(RNG)
            y = y / (np.abs(y).max() + 1e-9) * RNG.uniform(0.5, 0.95)
            sf.write(sub / f"{fam.__name__}_{i:02d}.wav", y.astype(np.float32), SR)


# ---------------------------------------------------------- trasformazioni
def t_gain(y, r):
    return y * 10 ** (r.uniform(-12, 6) / 20)


def t_eq(y, r):
    fc = r.uniform(200, 6000)
    g = r.uniform(0.4, 1.0)
    return y * (1 - g * 0.5) + g * 0.5 * (lp(y, fc) if r.random() < 0.5 else hp(y, fc))


def t_noise(y, r):
    sig = np.sqrt(np.mean(y ** 2))
    return y + r.standard_normal(y.size) * sig * 10 ** (-r.uniform(30, 45) / 20)


def t_reverb(y, r):
    """Riverbero con parte 'bagnata' 10-20 dB sotto il suono secco (energia normalizzata)."""
    n = int(SR * r.uniform(0.15, 0.4))
    ir = r.standard_normal(n) * np.exp(-np.arange(n) / SR / r.uniform(0.05, 0.12))
    ir = lp(ir, r.uniform(2500, 8000), order=2)      # le stanze vere smorzano le alte
    ir /= np.sqrt(np.sum(ir ** 2))
    wet = np.pad(fftconvolve(y, ir), (0, 1))[: y.size + n]
    return np.pad(y, (0, n)) + wet * 10 ** (-r.uniform(10, 20) / 20) * np.sqrt(np.sum(y ** 2) / max(np.sum(y ** 2), 1e-12))


def t_sat(y, r):
    d = r.uniform(1.5, 3)
    return np.tanh(y * d) / np.tanh(d)


def t_pad_silence(y, r):
    return np.pad(y, (int(SR * r.uniform(0.0, 0.08)), 0))


TRANSFORMS = {
    "volume": [t_gain],
    "EQ": [t_gain, t_eq],
    "rumore": [t_gain, t_noise],
    "riverbero": [t_gain, t_reverb],
    "saturazione": [t_gain, t_sat],
    "silenzio iniziale": [t_gain, t_pad_silence],
    "tutto insieme": [t_gain, t_eq, t_sat, t_reverb, t_noise, t_pad_silence],
}


def evaluate(db_dir: Path, idx: core.Index, n_queries=250):
    files = sorted(db_dir.rglob("*.wav"))
    rel = {str(p.relative_to(db_dir)): p for p in files}
    results = {}
    tmp = Path(tempfile.mkdtemp())
    for name, chain in TRANSFORMS.items():
        top1 = top5 = 0
        sims_hit = []
        r = np.random.default_rng(123)
        sel = r.choice(len(files), size=min(n_queries, len(files)), replace=False)
        for k in sel:
            p = files[k]
            y, sr = sf.read(p, dtype="float64")
            for fn in chain:
                y = fn(y, r)
            y = y / (np.abs(y).max() + 1e-9) * 0.8
            q = tmp / "q.wav"
            sf.write(q, y.astype(np.float32), SR)
            res, _ = core.search(q, idx, top_n=5)
            target = str(p.relative_to(db_dir))
            names = [m.path for m in res]
            top1 += names[0] == target
            top5 += target in names
            sims_hit.append(res[0].similarity)
        n = len(sel)
        results[name] = (top1 / n, top5 / n, float(np.median(sims_hit)))
        ALL_SIMS[name] = np.array(sims_hit)
    return results, tmp


def out_of_db_similarities(idx, n=120):
    """Suoni nuovi (stesse famiglie, mai visti): quanto è alta la miglior similarità?"""
    r = np.random.default_rng(999)
    tmp = Path(tempfile.mkdtemp())
    best = []
    for i in range(n):
        y = FAMILIES[i % len(FAMILIES)](r)
        y = y / (np.abs(y).max() + 1e-9) * 0.8
        q = tmp / "o.wav"
        sf.write(q, y.astype(np.float32), SR)
        res, _ = core.search(q, idx, top_n=1)
        best.append(res[0].similarity)
    return np.array(best)


if __name__ == "__main__":
    work = Path(tempfile.mkdtemp())
    db = work / "db"
    make_database(db)
    idx, failed = core.build_index(db)
    print(f"Database: {len(idx)} suoni, non letti: {len(failed)}")
    res, _ = evaluate(db, idx)
    print(f"\n{'trasformazione':22s} top-1   top-5   sim.mediana")
    for k, (a, b, s) in res.items():
        print(f"{k:22s} {a:5.1%}  {b:6.1%}   {s:.3f}")
    oob = out_of_db_similarities(idx)
    print(f"\nSuoni NON nel database: similarità massima mediana {np.median(oob):.3f}, "
          f"95° percentile {np.percentile(oob, 95):.3f}")
    inside = np.concatenate([v for k, v in ALL_SIMS.items() if k != "tutto insieme"])
    print("\nSoglia di rifiuto (sim. minima per dire 'è nel database'):")
    print("soglia   in-db accettati   fuori-db rifiutati")
    for thr in (0.90, 0.93, 0.95, 0.97, 0.98):
        print(f"{thr:.2f}     {np.mean(inside >= thr):7.1%}          {np.mean(oob < thr):7.1%}")
