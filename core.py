"""
Sound Finder - motore di riconoscimento.

Dato un sample e un database di suoni (i tuoi), calcola quanto il sample
somiglia a ciascun suono e restituisce una classifica con percentuali.

Pensato per suoni singoli (one-shot, preset renderizzati): NON è invariante
a pitch o tempo. È invariante a: volume, EQ leggero/costante, piccoli
spostamenti temporali, silenzio iniziale.
"""
from __future__ import annotations

import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from math import gcd

AUDIO_EXT = {".wav", ".flac", ".ogg", ".mp3", ".aiff", ".aif"}

SR = 22050            # frequenza di lavoro
N_FFT = 1024
HOP = 256             # ~11.6 ms
N_MELS = 48
MAX_SEC = 2.0         # analizzo al massimo i primi 2 s del suono
N_FRAMES = int(MAX_SEC * SR / HOP)   # 172
SHIFTS = (-3, -2, -1, 0, 1, 2, 3)    # tolleranza temporale in frame
FLOOR_DB = -45.0       # sotto -45 dB dal picco il suono conta come silenzio


# ---------------------------------------------------------------- audio I/O
def load_audio(path: str | os.PathLike) -> np.ndarray:
    """Legge un file audio, lo porta in mono a SR Hz (float32)."""
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    y = data.mean(axis=1)
    if sr != SR:
        g = gcd(sr, SR)
        y = resample_poly(y, SR // g, sr // g).astype(np.float32)
    return y


def trim_leading_silence(y: np.ndarray, thr_db: float = -50.0) -> np.ndarray:
    """Toglie il silenzio iniziale (soglia relativa al picco)."""
    peak = np.max(np.abs(y)) if y.size else 0.0
    if peak <= 1e-9:
        return y
    thr = peak * 10 ** (thr_db / 20)
    idx = np.flatnonzero(np.abs(y) > thr)
    return y[idx[0]:] if idx.size else y


# ----------------------------------------------------------------- features
def _mel_filterbank() -> np.ndarray:
    def hz2mel(f):
        return 2595.0 * np.log10(1.0 + f / 700.0)

    def mel2hz(m):
        return 700.0 * (10 ** (m / 2595.0) - 1.0)

    f_min, f_max = 30.0, SR / 2
    mels = np.linspace(hz2mel(f_min), hz2mel(f_max), N_MELS + 2)
    hz = mel2hz(mels)
    bins = np.fft.rfftfreq(N_FFT, 1.0 / SR)
    fb = np.zeros((N_MELS, bins.size), dtype=np.float32)
    for i in range(N_MELS):
        lo, ce, hi = hz[i], hz[i + 1], hz[i + 2]
        up = (bins - lo) / max(ce - lo, 1e-9)
        down = (hi - bins) / max(hi - ce, 1e-9)
        fb[i] = np.maximum(0.0, np.minimum(up, down))
    # normalizzazione per area, così le bande larghe non dominano
    fb /= np.maximum(fb.sum(axis=1, keepdims=True), 1e-9)
    return fb


_FB = _mel_filterbank()
_WIN = np.hanning(N_FFT).astype(np.float32)


def log_mel(y: np.ndarray) -> np.ndarray:
    """Spettrogramma log-mel in dB, forma (N_MELS, N_FRAMES), padding col pavimento."""
    y = y[: int(MAX_SEC * SR) + N_FFT]
    if y.size < N_FFT:
        y = np.pad(y, (0, N_FFT - y.size))
    n = 1 + (y.size - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = y[idx] * _WIN
    power = np.abs(np.fft.rfft(frames, axis=1)) ** 2          # (n, bins)
    mel = power @ _FB.T                                       # (n, mels)
    db = 10 * np.log10(mel + 1e-12).T                         # (mels, n)
    db -= db.max()                                            # invarianza al volume
    db = np.maximum(db, FLOOR_DB)
    out = np.full((N_MELS, N_FRAMES), FLOOR_DB, dtype=np.float32)
    k = min(n, N_FRAMES)
    out[:, :k] = db[:, :k]
    return out


_TIME_W = np.exp(-np.arange(N_FRAMES) * HOP / SR / 0.6).astype(np.float32) * 0.8 + 0.2


def fingerprint(y: np.ndarray) -> np.ndarray:
    """
    Impronta di un suono: log-mel (clippato a FLOOR_DB dal picco) con la media di
    ogni banda tolta, così un EQ costante (offset fisso in dB per banda) non conta.
    La media è calcolata solo sui frame "accesi"; i frame vuoti valgono 0, quindi
    rumore di fondo e code di riverbero molto basse non spostano il confronto.
    """
    y = trim_leading_silence(y)
    m = log_mel(y)
    active = m.max(axis=0) > (FLOOR_DB + 3)        # frame con energia reale
    if active.sum() < 3:
        active[:3] = True
    band_mean = m[:, active].mean(axis=1, keepdims=True)
    f = m - band_mean
    f[:, ~active] = 0.0
    f *= _TIME_W[None, :]                           # l'attacco conta più della coda
    return f.astype(np.float32)


def _unit(f: np.ndarray) -> np.ndarray:
    v = f.reshape(-1)
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else v


# -------------------------------------------------------------------- index
@dataclass
class Index:
    paths: list[str]        # percorsi relativi al database
    feats: np.ndarray       # (N, N_MELS, N_FRAMES)
    root: str

    def __len__(self) -> int:
        return len(self.paths)


def list_audio_files(root: str | os.PathLike) -> list[Path]:
    root = Path(root)
    return sorted(p for p in root.rglob("*") if p.suffix.lower() in AUDIO_EXT and p.is_file())


def extract_zip(zip_path: str | os.PathLike, dest: str | os.PathLike) -> Path:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        base = dest.resolve()
        for member in z.namelist():                 # protezione da path traversal
            target = (dest / member).resolve()
            if not str(target).startswith(str(base)):
                raise ValueError(f"Percorso non sicuro nello zip: {member}")
        z.extractall(dest)
    return dest


def build_index(root: str | os.PathLike, progress=None) -> tuple[Index, list[str]]:
    """Calcola le impronte di tutti gli audio sotto `root`. Ritorna (indice, file_non_letti)."""
    root = Path(root)
    files = list_audio_files(root)
    paths, feats, failed = [], [], []
    for i, p in enumerate(files):
        try:
            y = load_audio(p)
            if y.size < 64:
                raise ValueError("file troppo corto")
            feats.append(fingerprint(y))
            paths.append(str(p.relative_to(root)))
        except Exception as e:  # file corrotto/formato non supportato: lo salto e lo segnalo
            failed.append(f"{p.name}: {e}")
        if progress:
            progress(i + 1, len(files))
    arr = np.stack(feats) if feats else np.zeros((0, N_MELS, N_FRAMES), np.float32)
    return Index(paths, arr, str(root)), failed


def save_index(idx: Index, path: str | os.PathLike) -> None:
    np.savez_compressed(path, paths=np.array(idx.paths), feats=idx.feats, root=idx.root)


def load_index(path: str | os.PathLike) -> Index:
    z = np.load(path, allow_pickle=False)
    return Index([str(p) for p in z["paths"]], z["feats"], str(z["root"]))


# ------------------------------------------------------------------- search
def similarities(query_fp: np.ndarray, idx: Index) -> np.ndarray:
    """Similarità coseno (migliore su piccoli shift temporali) con ogni suono dell'indice."""
    if len(idx) == 0:
        return np.zeros(0, np.float32)
    db = idx.feats.reshape(len(idx), -1)
    db = db / np.maximum(np.linalg.norm(db, axis=1, keepdims=True), 1e-9)
    best = np.full(len(idx), -1.0, dtype=np.float32)
    for s in SHIFTS:
        q = np.roll(query_fp, s, axis=1)
        if s > 0:
            q[:, :s] = 0
        elif s < 0:
            q[:, s:] = 0
        sims = db @ _unit(q)
        best = np.maximum(best, sims)
    return best


def to_percent(sims: np.ndarray, temperature: float = 0.04) -> np.ndarray:
    """Softmax sulle similarità -> percentuali che sommano a 100 sul database."""
    if sims.size == 0:
        return sims
    z = (sims - sims.max()) / temperature
    e = np.exp(z)
    return 100.0 * e / e.sum()


@dataclass
class Match:
    path: str
    similarity: float   # coseno, 1.0 = identico
    percent: float      # softmax sul database


def search(sample_path: str | os.PathLike, idx: Index, top_n: int = 5,
           temperature: float = 0.04, reject_below: float | None = None):
    """
    Ritorna (lista di Match, nota). Se la miglior similarità è sotto `reject_below`
    la nota dice che il sample probabilmente NON è nel database.
    """
    y = load_audio(sample_path)
    sims = similarities(fingerprint(y), idx)
    pct = to_percent(sims, temperature)
    order = np.argsort(-sims)[: max(1, top_n)]
    res = [Match(idx.paths[i], float(sims[i]), float(pct[i])) for i in order]
    note = ""
    if reject_below is not None and res and res[0].similarity < reject_below:
        note = "Nessuna corrispondenza convincente: il sample probabilmente non è nel database."
    return res, note
