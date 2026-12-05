"""
Smoke test della GUI: crea un mini-database sintetico, apre l'app, lancia una
ricerca e verifica che i risultati arrivino. Non serve display esterno:
usa il Tk della macchina.

Uso:  python smoke_test_gui.py
"""
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app  # noqa: E402
import core  # noqa: E402

SR = 44100


def make_sounds(folder: Path) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(3)
    out = {}
    n = int(SR * 0.4)
    t = np.arange(n) / SR
    patches = {
        "kick": np.sin(2 * np.pi * (55 + 120 * np.exp(-t / 0.03)) * t) * np.exp(-t / 0.18),
        "snare": (rng.standard_normal(n) * 0.6 + 0.4 * np.sin(2 * np.pi * 190 * t))
        * np.exp(-t / 0.08),
        "hat": np.diff(rng.standard_normal(n), prepend=0.0) * np.exp(-t / 0.04),
        "bass": 2 * ((60 * t) % 1) - 1,
    }
    for name, y in patches.items():
        y = y / (np.abs(y).max() + 1e-9) * 0.8
        p = folder / f"{name}.wav"
        sf.write(p, y.astype(np.float32), SR)
        out[name] = p
    return out


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    # isolo i dati dell'app in una cartella temporanea
    app.APP_DIR = tmp / "data"
    app.APP_DIR.mkdir(parents=True, exist_ok=True)
    app.DB_DIR = app.APP_DIR / "database"
    app.INDEX_FILE = app.APP_DIR / "index.npz"
    app.SETTINGS_FILE = app.APP_DIR / "settings.json"

    db = tmp / "db"
    sounds = make_sounds(db)
    idx, failed = core.build_index(db)
    core.save_index(idx, app.INDEX_FILE)
    print(f"database sintetico: {len(idx)} suoni, non letti: {len(failed)}")

    state: dict = {}
    a = app.App()

    def step_search():
        a.show("cerca")
        a.load_sample(sounds["kick"])

    def step_settings():
        a.show("impostazioni")
        a.save_options()

    def step_db():
        a.show("database")
        a._refresh_db_view()

    def step_finish():
        state["matches"] = list(a.matches)
        state["note"] = a.note
        state["rows"] = len(a.results.winfo_children())
        state["status"] = a.status_lbl.cget("text")
        a.destroy()

    a.after(400, step_search)
    a.after(1100, step_settings)
    a.after(1400, step_db)
    a.after(1800, step_finish)
    a.mainloop()

    matches = state.get("matches") or []
    print(f"risultati: {len(matches)}")
    for m in matches[:3]:
        print(f"  {m.path:12s} sim={m.similarity:.3f} pct={m.percent:.1f}%")
    assert matches, "nessun risultato dalla GUI"
    assert Path(matches[0].path).name == "kick.wav", f"top-1 inatteso: {matches[0].path}"
    print("righe nella lista:", state.get("rows"))
    print("status bar:", state.get("status"))
    print("SMOKE TEST OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
