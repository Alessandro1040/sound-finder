"""
Genera l'icona dell'app (assets/icon.png, icon.ico e, su macOS, icon.icns)
senza dipendenze esterne: solo numpy, zlib e struct.

Uso:  python tools/make_icon.py
"""
from __future__ import annotations

import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

SIZE = 256
SS = 4                       # supersampling
ACCENT = "#7C5CFF"
ACCENT2 = "#22D3EE"


def _rgb(hex_color: str) -> np.ndarray:
    h = hex_color.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


def _rrect(x, y, cx, cy, w, h, r):
    """Distanza con segno da un rettangolo con angoli arrotondati."""
    qx = np.abs(x - cx) - w / 2 + r
    qy = np.abs(y - cy) - h / 2 + r
    outside = np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2)
    inside = np.minimum(np.maximum(qx, qy), 0)
    return outside + inside - r


def render_rgba(size: int = SIZE, ss: int = SS) -> np.ndarray:
    n = size * ss
    ys, xs = np.mgrid[0:n, 0:n].astype(np.float32)
    xs = (xs + 0.5) / ss
    ys = (ys + 0.5) / ss

    c = size / 2.0
    bg = _rrect(xs, ys, c, c, size - 8, size - 8, size * 0.22) <= 0

    t = np.clip((xs + ys) / (2.0 * size), 0.0, 1.0)[..., None]
    rgb = _rgb(ACCENT) * (1 - t) + _rgb(ACCENT2) * t

    # luce morbida in alto a sinistra
    d = np.sqrt((xs - size * 0.3) ** 2 + (ys - size * 0.25) ** 2) / size
    light = np.clip(1.0 - d * 1.9, 0.0, 1.0)[..., None] * 0.22
    rgb = rgb * (1 - light) + light

    # onda sonora (barre verticali bianche)
    counts = 9
    bar_w = size * 0.048
    gap = size * 0.042
    total = counts * bar_w + (counts - 1) * gap
    amps = [0.34, 0.62, 0.94, 0.50, 0.80, 1.00, 0.72, 0.44, 0.60]
    x0 = (size - total) / 2 + bar_w / 2
    bars = np.zeros_like(bg)
    for i, a in enumerate(amps):
        h = max(bar_w, a * size * 0.62)
        bars |= _rrect(xs, ys, x0 + i * (bar_w + gap), c, bar_w, h, bar_w / 2) <= 0

    white = np.array([1.0, 1.0, 1.0], dtype=np.float32)
    rgb = np.where(bars[..., None], rgb * 0.15 + white * 0.85, rgb)

    rgba = np.zeros((n, n, 4), dtype=np.float32)
    rgba[..., :3] = np.clip(rgb, 0.0, 1.0)
    rgba[..., 3] = bg.astype(np.float32)

    # downsample (box filter) -> antialiasing
    rgba = rgba.reshape(size, ss, size, ss, 4).mean(axis=(1, 3))
    return (rgba * 255.0 + 0.5).astype(np.uint8)


def png_bytes(rgba: np.ndarray) -> bytes:
    h, w, _ = rgba.shape
    raw = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def resize(rgba: np.ndarray, size: int) -> np.ndarray:
    h, w, _ = rgba.shape
    idx = np.minimum((np.arange(size) * (w / size)).astype(int), w - 1)
    return rgba[idx][:, idx]


def write_ico(path: Path, rgba: np.ndarray, sizes=(256, 128, 64, 48, 32, 24, 16)) -> None:
    images = [(s, png_bytes(resize(rgba, s))) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, data = b"", b""
    for s, png in images:
        dim = 0 if s >= 256 else s
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png),
                               offset + len(data))
        data += png
    path.write_bytes(header + entries + data)


def write_icns(png_path: Path) -> bool:
    """Crea un .icns dai PNG generati (solo macOS, richiede iconutil)."""
    iconutil = shutil.which("iconutil")
    if not iconutil:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "SoundFinder.iconset"
        iconset.mkdir()
        base = render_rgba()
        for s in (16, 32, 64, 128, 256, 512):
            png = png_bytes(resize(base, s))
            (iconset / f"icon_{s}x{s}.png").write_bytes(png)
            if s <= 256:
                (iconset / f"icon_{s}x{s}@2x.png").write_bytes(png_bytes(resize(base, s * 2)))
        out = ASSETS / "icon.icns"
        res = subprocess.run([iconutil, "-c", "icns", str(iconset), "-o", str(out)],
                             capture_output=True)
        return res.returncode == 0 and out.exists()


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    rgba = render_rgba()
    png = png_bytes(rgba)
    (ASSETS / "icon.png").write_bytes(png)
    write_ico(ASSETS / "icon.ico", rgba)
    print(f"assets/icon.png  ({len(png)} byte)")
    print("assets/icon.ico  (16..256 px)")
    if sys.platform == "darwin":
        print("assets/icon.icns", "ok" if write_icns(ASSETS / "icon.png") else "saltato")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
