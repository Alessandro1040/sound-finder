"""
Sound Finder - interfaccia grafica moderna (CustomTkinter).

1) Database: carichi lo zip con i tuoi suoni -> l'app calcola le impronte (una volta sola).
2) Cerca: scegli un sample -> classifica dei suoni piu' simili, con percentuali e waveform.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import numpy as np

import core

APP_NAME = "Sound Finder"
VERSION = "2.0"
AUDIO_TYPES = [("Audio", "*.wav *.mp3 *.flac *.ogg *.aiff *.aif"), ("Tutti i file", "*.*")]


# ------------------------------------------------------------------- percorsi
def app_data_dir() -> Path:
    """Cartella dati per-utente, corretta su Windows / macOS / Linux."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home()))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "SoundFinder"


APP_DIR = app_data_dir()
DB_DIR = APP_DIR / "database"
INDEX_FILE = APP_DIR / "index.npz"
SETTINGS_FILE = APP_DIR / "settings.json"

DEFAULTS = {"top_n": 5, "temperature": 0.04, "reject_below": 0.93}


def load_settings() -> dict:
    try:
        return {**DEFAULTS, **json.loads(SETTINGS_FILE.read_text())}
    except Exception:
        return dict(DEFAULTS)


def save_settings(s: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(s, indent=2))


# -------------------------------------------------------------------- palette
C = {
    "bg": "#0A0D14",
    "sidebar": "#0D1119",
    "card": "#131926",
    "card_hi": "#1A2231",
    "line": "#222C3C",
    "text": "#E9EFFA",
    "muted": "#8794AB",
    "accent": "#7C5CFF",
    "accent_hi": "#8F73FF",
    "cyan": "#22D3EE",
    "good": "#34D399",
    "warn": "#FBBF24",
    "bad": "#F87171",
}

UI_FAMILY = ("Segoe UI" if sys.platform.startswith("win")
             else "SF Pro Text" if sys.platform == "darwin" else "DejaVu Sans")


def f(size: int, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family=UI_FAMILY, size=size, weight=weight)


def hex_mix(a: str, b: str, t: float) -> str:
    """Interpola due colori esadecimali (t=0 -> a, t=1 -> b)."""
    t = max(0.0, min(1.0, t))
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def accent_for(pct: float) -> str:
    """Colore della barra in base alla probabilita'."""
    if pct >= 60:
        return C["good"]
    if pct >= 25:
        return C["cyan"]
    if pct >= 8:
        return C["accent"]
    return C["muted"]


def open_path(path: Path) -> None:
    """Apre una cartella/file con il programma predefinito di sistema."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass


def card(parent, **kw) -> ctk.CTkFrame:
    """Card standard dell'interfaccia."""
    return ctk.CTkFrame(parent, fg_color=C["card"], corner_radius=14, **kw)


def human_size(n: float) -> str:
    """Dimensione leggibile (B, KB, MB, GB)."""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"


# ----------------------------------------------------------------------- app
class App(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=C["bg"])
        self.title(f"{APP_NAME} {VERSION}")
        self.geometry("1080x720")
        self.minsize(920, 640)

        self.settings = load_settings()
        self.index: core.Index | None = None
        self.current_sample: Path | None = None
        self.matches: list[core.Match] = []
        self.note: str = ""
        self.wave_env: np.ndarray | None = None
        self.wave_key: str = ""
        self._toast_job = None
        self._busy = False
        self.views: dict[str, ctk.CTkFrame] = {}
        self.nav: dict[str, ctk.CTkButton] = {}

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self.content = ctk.CTkFrame(self, fg_color=C["bg"], corner_radius=0)
        self.content.grid(row=0, column=1, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self._build_search_view()
        self._build_db_view()
        self._build_settings_view()
        self._build_statusbar()

        for seq in ("<Control-o>", "<Control-O>", "<Command-o>"):
            self.bind(seq, lambda e: self.pick_sample())
        for seq in ("<Control-d>", "<Control-D>", "<Command-d>"):
            self.bind(seq, lambda e: self.load_zip_flow())
        for seq in ("<F5>", "<Command-r>", "<Control-r>"):
            self.bind(seq, lambda e: self.run_search())

        self.show("cerca")
        self.after(80, self._set_window_icon)
        self.after(150, self._load_existing_index)

    # ---------------------------------------------------------------- sidebar
    def _build_sidebar(self):
        bar = ctk.CTkFrame(self, width=232, corner_radius=0, fg_color=C["sidebar"])
        bar.grid(row=0, column=0, sticky="nsew")
        bar.grid_columnconfigure(0, weight=1)
        bar.grid_rowconfigure(2, weight=1)
        bar.grid_propagate(False)

        logo = ctk.CTkFrame(bar, fg_color="transparent")
        logo.grid(row=0, column=0, sticky="ew", padx=20, pady=(26, 20))
        ctk.CTkLabel(logo, text="◈", width=40, height=40, corner_radius=12,
                     fg_color=C["accent"], text_color="#ffffff",
                     font=f(20, "bold")).grid(row=0, column=0, rowspan=2, padx=(0, 12))
        ctk.CTkLabel(logo, text="SOUND FINDER", font=f(14, "bold"), text_color=C["text"],
                     anchor="w").grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(logo, text="trova il suono giusto", font=f(11), text_color=C["muted"],
                     anchor="w").grid(row=1, column=1, sticky="w")

        nav_box = ctk.CTkFrame(bar, fg_color="transparent")
        nav_box.grid(row=1, column=0, sticky="ew", padx=12)
        for key, icon, label in (("cerca", "⌕", "Cerca sample"), ("database", "▦", "Database"),
                                 ("impostazioni", "⚙", "Impostazioni")):
            btn = ctk.CTkButton(nav_box, text=f"  {icon}   {label}", anchor="w", height=44,
                                corner_radius=10, fg_color="transparent",
                                hover_color=C["card_hi"], text_color=C["muted"],
                                font=f(13, "bold"), command=lambda k=key: self.show(k))
            btn.pack(fill="x", pady=3)
            self.nav[key] = btn

        side = card(bar)
        side.grid(row=3, column=0, sticky="ew", padx=16, pady=16)
        ctk.CTkLabel(side, text="DATABASE", font=f(10, "bold"), text_color=C["muted"]).pack(
            anchor="w", padx=14, pady=(12, 0))
        self.side_count = ctk.CTkLabel(side, text="0", font=f(28, "bold"), text_color=C["text"])
        self.side_count.pack(anchor="w", padx=14)
        ctk.CTkLabel(side, text="suoni indicizzati", font=f(11), text_color=C["muted"]).pack(
            anchor="w", padx=14, pady=(0, 12))
        ctk.CTkLabel(bar, text=f"v{VERSION}", font=f(10), text_color="#46536A").grid(
            row=4, column=0, pady=(0, 14))

    def show(self, view: str):
        for name, frame in self.views.items():
            if name == view:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_remove()
        for key, btn in self.nav.items():
            active = key == view
            btn.configure(fg_color=C["card"] if active else "transparent",
                          text_color=C["text"] if active else C["muted"])
        self.view = view
        if view == "database":
            self._refresh_db_view()
        if view == "impostazioni":
            self._refresh_settings_view()

    # -------------------------------------------------------------- statusbar
    def _build_statusbar(self):
        bar = ctk.CTkFrame(self.content, fg_color=C["sidebar"], corner_radius=0, height=34)
        bar.grid(row=1, column=0, sticky="ew")
        self.status_lbl = ctk.CTkLabel(bar, text="Pronto", font=f(11), text_color=C["muted"])
        self.status_lbl.pack(side="left", padx=18, pady=6)
        self.db_hint = ctk.CTkLabel(bar, text="nessun database", font=f(11),
                                    text_color=C["muted"])
        self.db_hint.pack(side="right", padx=18, pady=6)

    def toast(self, msg: str, kind: str = "ok"):
        color = {"err": C["bad"], "warn": C["warn"]}.get(kind, C["good"])
        self.status_lbl.configure(text=msg, text_color=color)
        if self._toast_job:
            self.after_cancel(self._toast_job)
        self._toast_job = self.after(4500, lambda: self.status_lbl.configure(
            text="Pronto", text_color=C["muted"]))

    def _set_window_icon(self):
        """Icona finestra (se assets/icon.png esiste)."""
        try:
            base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
            img = tk.PhotoImage(file=str(base / "assets" / "icon.png"))
            self.iconphoto(True, img)
            self._icon_ref = img  # evita il garbage collector
        except Exception:
            pass

    def _view(self, key: str) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content, fg_color=C["bg"], corner_radius=0)
        frame.grid_columnconfigure(0, weight=1)
        self.views[key] = frame
        return frame

    def _header(self, parent, title: str, subtitle: str):
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(box, text=title, font=f(22, "bold"), text_color=C["text"],
                     anchor="w").grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(box, text=subtitle, font=f(12), text_color=C["muted"],
                     anchor="w").grid(row=1, column=0, sticky="w", pady=(2, 0))
        return box

    # ------------------------------------------------------------- vista cerca
    def _build_search_view(self):
        v = self._view("cerca")
        v.grid_rowconfigure(2, weight=1)
        self._header(v, "Cerca sample",
                     "Scegli un suono: ti dico a quale dei tuoi assomiglia di più").grid(
            padx=26, pady=(24, 14), sticky="ew")

        sc = card(v)
        sc.grid(row=1, column=0, sticky="ew", padx=26, pady=(0, 14))
        sc.grid_columnconfigure(1, weight=1)

        left = ctk.CTkFrame(sc, fg_color="transparent", width=260)
        left.grid(row=0, column=0, sticky="nsew", padx=(18, 10), pady=16)
        ctk.CTkLabel(left, text="SAMPLE", font=f(10, "bold"), text_color=C["muted"],
                     anchor="w").pack(anchor="w")
        self.sample_name = ctk.CTkLabel(left, text="Nessun sample scelto", font=f(14, "bold"),
                                        text_color=C["text"], anchor="w", wraplength=240,
                                        justify="left")
        self.sample_name.pack(anchor="w", pady=(4, 2))
        self.sample_meta = ctk.CTkLabel(left, text="Ctrl+O per aprirlo", font=f(11),
                                        text_color=C["muted"], anchor="w")
        self.sample_meta.pack(anchor="w")
        ctk.CTkButton(left, text="Scegli sample…", height=36, corner_radius=10,
                      fg_color=C["accent"], hover_color=C["accent_hi"], font=f(13, "bold"),
                      command=self.pick_sample).pack(anchor="w", pady=(12, 0))

        self.wave = ctk.CTkCanvas(sc, height=104, bg=C["card"], highlightthickness=0)
        self.wave.grid(row=0, column=1, sticky="nsew", padx=(0, 18), pady=16)
        self.wave.bind("<Configure>", lambda e: self._render_wave())

        rc = card(v)
        rc.grid(row=2, column=0, sticky="nsew", padx=26, pady=(0, 18))
        rc.grid_columnconfigure(0, weight=1)
        rc.grid_rowconfigure(2, weight=1)

        head = ctk.CTkFrame(rc, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 6))
        head.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(head, text="Risultati", font=f(14, "bold"), text_color=C["text"],
                     anchor="w").grid(row=0, column=0, sticky="w")
        ctk.CTkButton(head, text="Esporta CSV", width=110, height=28, corner_radius=8,
                      fg_color="transparent", border_width=1, border_color=C["line"],
                      hover_color=C["card_hi"], text_color=C["muted"], font=f(11),
                      command=self.export_csv).grid(row=0, column=1, sticky="e")

        self.note_lbl = ctk.CTkLabel(rc, text="", font=f(11), text_color=C["warn"],
                                     anchor="w", justify="left", wraplength=820)
        self.note_lbl.grid(row=1, column=0, sticky="ew", padx=18)

        self.results = ctk.CTkScrollableFrame(rc, fg_color="transparent",
                                              scrollbar_button_color=C["line"],
                                              scrollbar_button_hover_color=C["card_hi"])
        self.results.grid(row=2, column=0, sticky="nsew", padx=10, pady=(8, 14))
        self.results.grid_columnconfigure(0, weight=1)
        self._show_empty_results("Nessun risultato: scegli un sample per iniziare.")

    def _show_empty_results(self, text: str):
        for w in self.results.winfo_children():
            w.destroy()
        ctk.CTkLabel(self.results, text=text, font=f(12), text_color=C["muted"]).grid(
            row=0, column=0, pady=(36, 8))
        if self.index is None or len(self.index) == 0:
            ctk.CTkButton(self.results, text="Carica il database", height=34, corner_radius=10,
                          fg_color=C["card_hi"], hover_color=C["line"], font=f(12, "bold"),
                          command=lambda: self.show("database")).grid(row=1, column=0,
                                                                      pady=(0, 34))

    # ---------------------------------------------------------------- waveform
    def _render_wave(self):
        w = self.wave
        w.delete("all")
        W, H = w.winfo_width(), w.winfo_height()
        if W < 10 or H < 10:
            return
        mid = H / 2
        w.create_line(0, mid, W, mid, fill=C["line"])
        if self.wave_env is None or self.wave_env.size == 0:
            w.create_text(W / 2, mid, text=("waveform del sample" if self.current_sample is None
                                            else "analisi waveform…"),
                          fill="#3B475E", font=(UI_FAMILY, 11))
            return
        env = self.wave_env
        idx = np.linspace(0, env.size - 1, W).astype(int)
        vals = env[idx]
        for x, a in enumerate(vals):
            half = max(1.0, float(a) * (H / 2 - 7))
            color = hex_mix(C["accent"], C["cyan"], x / max(W - 1, 1))
            w.create_rectangle(x, mid - half, x + 1.2, mid + half, fill=color, outline="")

    def _wave_worker(self, path: Path):
        try:
            y = core.load_audio(path)
            if y.size == 0:
                raise ValueError("file vuoto")
            n = 600
            if y.size < n:
                env = np.abs(y)
            else:
                env = np.abs(y[: y.size - y.size % n].reshape(n, -1)).max(axis=1)
            peak = float(env.max()) or 1.0
            self.after(0, self._wave_ready, path, (env / peak).astype(np.float32),
                       y.size / core.SR)
        except Exception as e:
            self.after(0, self._wave_failed, path, str(e))

    def _wave_ready(self, path: Path, env: np.ndarray, dur: float):
        if self.current_sample != path:
            return
        self.wave_env = env
        self.sample_meta.configure(
            text=f"{human_size(path.stat().st_size)} · {dur:.2f} s · {core.SR} Hz")
        self._render_wave()

    def _wave_failed(self, path: Path, msg: str):
        if self.current_sample == path:
            self.sample_meta.configure(text="waveform non disponibile")
            self.wave_env = None
            self._render_wave()

    # ----------------------------------------------------------------- ricerca
    def _has_index(self) -> bool:
        return self.index is not None and len(self.index) > 0

    def pick_sample(self):
        if not self._has_index():
            self.show("database")
            self.toast("Prima carica il database (zip) dalla sezione Database.", "warn")
            return
        path = filedialog.askopenfilename(title="Scegli un sample", filetypes=AUDIO_TYPES)
        if path:
            self.load_sample(Path(path))

    def load_sample(self, path: Path):
        self.current_sample = path
        self.wave_env = None
        self.sample_name.configure(text=path.name)
        self.sample_meta.configure(text=f"{human_size(path.stat().st_size)} · analisi…")
        self._render_wave()
        threading.Thread(target=self._wave_worker, args=(path,), daemon=True).start()
        self.run_search()

    def run_search(self):
        if self.current_sample is None:
            self.toast("Nessun sample scelto (Ctrl+O).", "warn")
            return
        if not self._has_index():
            self.show("database")
            self.toast("Prima carica il database (zip).", "warn")
            return
        self.toast("Confronto in corso…")
        threading.Thread(target=self._search_worker, args=(self.current_sample,),
                         daemon=True).start()

    def _search_worker(self, path: Path):
        try:
            matches, note = core.search(
                path, self.index, top_n=int(self.settings["top_n"]),
                temperature=float(self.settings["temperature"]),
                reject_below=float(self.settings["reject_below"]))
            self.after(0, self._search_done, path, matches, note, None)
        except Exception as e:
            self.after(0, self._search_done, path, [], "", str(e))

    def _search_done(self, path: Path, matches, note: str, err: str | None):
        if self.current_sample != path:
            return
        if err:
            self.toast(f"Non riesco a leggere il sample: {err}", "err")
            messagebox.showerror("Errore", f"Non riesco a leggere il sample:\n{err}")
            return
        self.matches = list(matches)
        self.note = note
        self.render_results()
        if self.matches:
            self.toast(f"Trovati {len(self.matches)} candidati · migliore "
                       f"{self.matches[0].percent:.1f}%")

    def render_results(self):
        for w in self.results.winfo_children():
            w.destroy()
        self.note_lbl.configure(text=f"⚠  {self.note}" if self.note else "")
        if not self.matches:
            self._show_empty_results("Nessun risultato per questo sample.")
            return
        for i, m in enumerate(self.matches, 1):
            self._result_row(i, m, i == len(self.matches))

    def _result_row(self, pos: int, m: core.Match, is_last: bool):
        p = Path(m.path)
        folder = "" if str(p.parent) == "." else str(p.parent)
        highlight = pos == 1
        row = ctk.CTkFrame(self.results, fg_color=C["card_hi"] if highlight else C["card"],
                           corner_radius=12)
        row.grid(row=pos - 1, column=0, sticky="ew", padx=6, pady=(3, 8 if is_last else 3))
        row.grid_columnconfigure(1, weight=1)

        rank = ctk.CTkLabel(row, text=str(pos), width=30, height=30, corner_radius=9,
                            fg_color=C["accent"] if highlight else C["card_hi"],
                            text_color="#ffffff" if highlight else C["muted"], font=f(12, "bold"))
        rank.grid(row=0, column=0, rowspan=2, padx=(12, 10), pady=12)

        name = ctk.CTkLabel(row, text=p.name, font=f(13, "bold"), text_color=C["text"],
                            anchor="w")
        name.grid(row=0, column=1, sticky="w", pady=(11, 0))
        folder_lbl = ctk.CTkLabel(row, text=folder, font=f(11), text_color=C["muted"],
                                  anchor="w")
        folder_lbl.grid(row=1, column=1, sticky="w", pady=(0, 11))

        color = accent_for(m.percent)
        sim = ctk.CTkLabel(row, text=f"sim {m.similarity:.3f}", font=f(10),
                           text_color=C["muted"], width=72, anchor="e")
        sim.grid(row=0, column=2, rowspan=2, padx=(6, 10))

        bar = ctk.CTkProgressBar(row, width=120, height=6, corner_radius=3, fg_color=C["line"],
                                 progress_color=color)
        bar.set(min(1.0, max(0.0, m.percent / 100.0)))
        bar.grid(row=0, column=3, rowspan=2, padx=(0, 8))

        pct = ctk.CTkLabel(row, text=f"{m.percent:.1f}%", font=f(12, "bold"), text_color=color,
                           width=62, anchor="e")
        pct.grid(row=0, column=4, rowspan=2, padx=(0, 8))

        btn = ctk.CTkButton(row, text="Apri", width=58, height=28, corner_radius=8,
                            fg_color="transparent", hover_color=C["line"], border_width=1,
                            border_color=C["line"], text_color=C["muted"], font=f(11),
                            command=lambda rel=m.path: self.open_match(rel))
        btn.grid(row=0, column=5, rowspan=2, padx=(0, 12))

        base = C["card_hi"] if highlight else C["card"]
        widgets = [row, rank, name, folder_lbl, sim, bar, pct, btn]

        def enter(_e=None):
            row.configure(fg_color=C["line"])

        def leave(_e=None):
            row.configure(fg_color=base)

        for w in widgets:
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
            w.bind("<Double-1>", lambda e, rel=m.path: self.open_match(rel))

    def open_match(self, rel: str):
        if self.index is None:
            return
        full = Path(self.index.root) / rel
        target = full.parent if full.exists() else APP_DIR
        open_path(target)
        self.toast(f"Cartella: {target}")

    def export_csv(self):
        if not self.matches:
            self.toast("Nessun risultato da esportare.", "warn")
            return
        path = filedialog.asksaveasfilename(title="Esporta risultati", defaultextension=".csv",
                                            initialfile="sound_finder_risultati.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(["posizione", "file", "cartella", "somiglianza", "probabilita_%"])
                for i, m in enumerate(self.matches, 1):
                    p = Path(m.path)
                    w.writerow([i, p.name, str(p.parent), f"{m.similarity:.4f}",
                                f"{m.percent:.2f}"])
            self.toast(f"Esportato: {Path(path).name}")
        except Exception as e:
            self.toast(f"Errore export: {e}", "err")

    # ------------------------------------------------------------ vista database
    def _stat(self, parent, col: int, title: str, value: str = "0"):
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.grid(row=0, column=col, sticky="nsew", padx=18, pady=(16, 6))
        ctk.CTkLabel(box, text=title, font=f(10, "bold"), text_color=C["muted"],
                     anchor="w").pack(anchor="w")
        lbl = ctk.CTkLabel(box, text=value, font=f(24, "bold"), text_color=C["text"],
                           anchor="w")
        lbl.pack(anchor="w")
        return lbl

    def _build_db_view(self):
        v = self._view("database")
        v.grid_rowconfigure(2, weight=1)
        self._header(v, "Database",
                     "Carica una volta lo zip con i tuoi suoni: l'app calcola l'impronta "
                     "di ogni file").grid(padx=26, pady=(24, 14), sticky="ew")

        top = card(v)
        top.grid(row=1, column=0, sticky="ew", padx=26, pady=(0, 14))
        for c in range(3):
            top.grid_columnconfigure(c, weight=1)
        self.stat_sounds = self._stat(top, 0, "SUONI")
        self.stat_folders = self._stat(top, 1, "CARTELLE")
        self.stat_size = self._stat(top, 2, "DIMENSIONE", "—")

        actions = ctk.CTkFrame(top, fg_color="transparent")
        actions.grid(row=1, column=0, columnspan=3, sticky="ew", padx=16, pady=(4, 16))
        ctk.CTkButton(actions, text="Carica database (zip)…", height=38, corner_radius=10,
                      fg_color=C["accent"], hover_color=C["accent_hi"], font=f(13, "bold"),
                      command=self.load_zip_flow).pack(side="left")
        ctk.CTkButton(actions, text="Apri cartella dati", height=38, corner_radius=10,
                      fg_color="transparent", border_width=1, border_color=C["line"],
                      hover_color=C["card_hi"], text_color=C["muted"], font=f(12),
                      command=lambda: (APP_DIR.mkdir(parents=True, exist_ok=True),
                                       open_path(APP_DIR))).pack(side="left", padx=8)
        ctk.CTkButton(actions, text="Elimina database", height=38, corner_radius=10,
                      fg_color="transparent", border_width=1, border_color=C["line"],
                      hover_color=C["card_hi"], text_color=C["bad"], font=f(12),
                      command=self.delete_database).pack(side="left")

        pc = card(v)
        pc.grid(row=2, column=0, sticky="nsew", padx=26, pady=(0, 18))
        pc.grid_columnconfigure(0, weight=1)
        pc.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(pc, text="Stato", font=f(14, "bold"), text_color=C["text"],
                     anchor="w").grid(row=0, column=0, sticky="w", padx=18, pady=(14, 2))
        self.db_status = ctk.CTkLabel(pc, text="Nessun indice: carica lo zip dei tuoi suoni.",
                                      font=f(12), text_color=C["muted"], anchor="w",
                                      justify="left", wraplength=820)
        self.db_status.grid(row=1, column=0, sticky="w", padx=18)
        self.progress = ctk.CTkProgressBar(pc, height=8, corner_radius=4, fg_color=C["line"],
                                           progress_color=C["accent"])
        self.progress.set(0)
        self.progress.grid(row=2, column=0, sticky="ew", padx=18, pady=12)
        ctk.CTkLabel(pc, text="File non letti (nell'ultimo caricamento)", font=f(11, "bold"),
                     text_color=C["muted"], anchor="w").grid(row=3, column=0, sticky="w",
                                                             padx=18)
        self.fail_box = ctk.CTkTextbox(pc, height=90, corner_radius=10, fg_color=C["card_hi"],
                                       border_width=0, text_color=C["muted"], font=f(11),
                                       scrollbar_button_color=C["line"])
        self.fail_box.grid(row=4, column=0, sticky="nsew", padx=18, pady=(6, 16))
        self.fail_box.insert("1.0", "Nessun file da segnalare.")
        self.fail_box.configure(state="disabled")

    def _refresh_db_view(self):
        n = len(self.index) if self.index is not None else 0
        folders = len({str(Path(p).parent) for p in self.index.paths}) if n else 0
        size = 0
        if DB_DIR.exists():
            size = sum(p.stat().st_size for p in DB_DIR.rglob("*") if p.is_file())
        self.stat_sounds.configure(text=str(n))
        self.stat_folders.configure(text=str(folders))
        self.stat_size.configure(text=human_size(size) if size else "—")
        if INDEX_FILE.exists():
            when = time.strftime("%d/%m/%Y %H:%M", time.localtime(INDEX_FILE.stat().st_mtime))
            self.db_status.configure(text=f"Indice pronto · salvato il {when} · {n} suoni")
        else:
            self.db_status.configure(text="Nessun indice: carica lo zip dei tuoi suoni.")
        self.db_hint.configure(text=f"database: {n} suoni" if n else "nessun database")
        self.side_count.configure(text=str(n))

    def load_zip_flow(self):
        if self._busy:
            self.toast("Analisi già in corso, attendi…", "warn")
            return
        path = filedialog.askopenfilename(title="Zip del database",
                                          filetypes=[("Zip", "*.zip"), ("Tutti i file", "*.*")])
        if not path:
            return
        if not messagebox.askyesno("Carica database",
                                   "L'analisi sostituisce il database attuale.\n\n"
                                   f"File: {Path(path).name}\n\nProcedo?"):
            return
        self.show("database")
        self._busy = True
        self.progress.set(0)
        self.db_status.configure(text="Estrazione dello zip…")
        self.fail_box.configure(state="normal")
        self.fail_box.delete("1.0", "end")
        self.fail_box.insert("1.0", "Analisi in corso…")
        self.fail_box.configure(state="disabled")
        threading.Thread(target=self._index_worker, args=(path,), daemon=True).start()

    def _index_worker(self, zip_path: str):
        try:
            if DB_DIR.exists():
                shutil.rmtree(DB_DIR)
            core.extract_zip(zip_path, DB_DIR)
            self.after(0, lambda: self.db_status.configure(text="Analisi dei file audio…"))
            idx, failed = core.build_index(
                DB_DIR, progress=lambda i, n: self.after(0, self._set_progress, i, n))
            core.save_index(idx, INDEX_FILE)
            self.after(0, self._index_done, idx, failed, None)
        except Exception as e:
            self.after(0, self._index_done, None, [], e)

    def _set_progress(self, i: int, n: int):
        self.progress.set(i / max(n, 1))
        self.db_status.configure(text=f"Analisi: {i}/{n} file…")

    def _index_done(self, idx, failed: list[str], err):
        self._busy = False
        self.progress.set(1 if err is None else 0)
        if err is not None:
            self.db_status.configure(text=f"Errore: {err}")
            self.toast(f"Impossibile caricare il database: {err}", "err")
            messagebox.showerror("Errore", f"Impossibile caricare il database:\n{err}")
            self._refresh_db_view()
            return
        self.index = idx
        self.index.root = str(DB_DIR)
        self.fail_box.configure(state="normal")
        self.fail_box.delete("1.0", "end")
        self.fail_box.insert("1.0", "\n".join(failed) if failed else "Tutti i file sono stati letti.")
        self.fail_box.configure(state="disabled")
        self._refresh_db_view()
        skipped = f" · {len(failed)} file non letti" if failed else ""
        self.toast(f"Database pronto: {len(idx)} suoni{skipped}")
        if self.current_sample is not None:
            self.run_search()

    def delete_database(self):
        if not messagebox.askyesno("Elimina database",
                                   "Rimuovere indice e file estratti?\n"
                                   "I tuoi suoni originali non vengono toccati."):
            return
        self.index = None
        self.matches = []
        self.note = ""
        try:
            if DB_DIR.exists():
                shutil.rmtree(DB_DIR)
            if INDEX_FILE.exists():
                INDEX_FILE.unlink()
        except Exception as e:
            self.toast(f"Errore: {e}", "err")
        self.progress.set(0)
        self.fail_box.configure(state="normal")
        self.fail_box.delete("1.0", "end")
        self.fail_box.insert("1.0", "Nessun file da segnalare.")
        self.fail_box.configure(state="disabled")
        self._refresh_db_view()
        self._show_empty_results("Nessun risultato: carica il database e scegli un sample.")
        self.toast("Database eliminato", "warn")

    def _load_existing_index(self):
        if not INDEX_FILE.exists():
            self._refresh_db_view()
            return
        self.db_status.configure(text="Carico l'indice salvato…")
        threading.Thread(target=self._index_load_worker, daemon=True).start()

    def _index_load_worker(self):
        try:
            self.after(0, self._index_loaded, core.load_index(INDEX_FILE), None)
        except Exception as e:
            self.after(0, self._index_loaded, None, str(e))

    def _index_loaded(self, idx, err):
        if err is not None:
            self.toast(f"Indice non leggibile: {err}", "err")
            self._refresh_db_view()
            return
        self.index = idx
        self._refresh_db_view()
        self.toast(f"Database pronto: {len(idx)} suoni")

    # -------------------------------------------------------- vista impostazioni
    def _option(self, parent, label: str, hint: str, from_: float, to: float, steps: int,
                var, fmt):
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.grid(row=self.opt_row, column=0, sticky="ew", padx=18, pady=(12, 0))
        self.opt_row += 1
        box.grid_columnconfigure(0, weight=1)
        top = ctk.CTkFrame(box, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(top, text=label, font=f(12, "bold"), text_color=C["text"],
                     anchor="w").grid(row=0, column=0, sticky="w")
        val = ctk.CTkLabel(top, text=fmt(var.get()), font=f(13, "bold"),
                           text_color=C["accent_hi"])
        val.grid(row=0, column=1, sticky="e")
        slider = ctk.CTkSlider(box, from_=from_, to=to, number_of_steps=steps, variable=var,
                               fg_color=C["line"], progress_color=C["accent"],
                               button_color=C["accent_hi"], button_hover_color=C["accent"],
                               command=lambda v, l=val, fn=fmt: l.configure(text=fn(v)))
        slider.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        ctk.CTkLabel(box, text=hint, font=f(10), text_color=C["muted"], anchor="w",
                     justify="left", wraplength=780).grid(row=2, column=0, sticky="w",
                                                          pady=(3, 0))
        self.opt_labels.append((var, val, fmt))
        return val

    def _build_settings_view(self):
        v = self._view("impostazioni")
        v.grid_rowconfigure(2, weight=1)
        self.opt_labels: list = []
        self._header(v, "Impostazioni",
                     "Quanto severa e quanto dettagliata deve essere la ricerca").grid(
            padx=26, pady=(24, 14), sticky="ew")

        sc = card(v)
        sc.grid(row=1, column=0, sticky="ew", padx=26, pady=(0, 14))
        sc.grid_columnconfigure(0, weight=1)
        self.opt_row = 0
        self.var_top = tk.IntVar(value=int(self.settings["top_n"]))
        self.var_temp = tk.DoubleVar(value=float(self.settings["temperature"]))
        self.var_rej = tk.DoubleVar(value=float(self.settings["reject_below"]))

        self._option(sc, "Quanti suoni mostrare (top N)",
                     "Quanti candidati compaiono in classifica.", 1, 50, 49, self.var_top,
                     lambda v: f"{int(round(v))}")
        self._option(sc, "Temperatura delle percentuali",
                     "Più bassa = percentuali più nette, concentrate sul primo classificato.",
                     0.005, 0.30, 59, self.var_temp, lambda v: f"{v:.3f}")
        self._option(sc, "Soglia «non è nel database»",
                     "Sotto questa somiglianza l'app ti avvisa che il sample è probabilmente "
                     "un suono nuovo.", 0.80, 0.99, 19, self.var_rej, lambda v: f"{v:.2f}")

        btns = ctk.CTkFrame(sc, fg_color="transparent")
        btns.grid(row=self.opt_row, column=0, sticky="ew", padx=18, pady=(16, 18))
        ctk.CTkButton(btns, text="Salva impostazioni", height=38, corner_radius=10,
                      fg_color=C["accent"], hover_color=C["accent_hi"], font=f(13, "bold"),
                      command=self.save_options).pack(side="left")
        ctk.CTkButton(btns, text="Ripristina default", height=38, corner_radius=10,
                      fg_color="transparent", border_width=1, border_color=C["line"],
                      hover_color=C["card_hi"], text_color=C["muted"], font=f(12),
                      command=self.reset_options).pack(side="left", padx=8)

        info = card(v)
        info.grid(row=2, column=0, sticky="nsew", padx=26, pady=(0, 18))
        info.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(info, text="Motore e scorciatoie", font=f(14, "bold"),
                     text_color=C["text"], anchor="w").grid(row=0, column=0, sticky="w",
                                                            padx=18, pady=(14, 6))
        engine = (f"Analisi log-mel a {core.SR} Hz · primi {core.MAX_SEC:.0f} s di ogni suono · "
                  f"{core.N_MELS} bande · confronto invariante a volume, EQ costante e piccoli "
                  "spostamenti temporali.")
        ctk.CTkLabel(info, text=engine, font=f(11), text_color=C["muted"], anchor="w",
                     justify="left", wraplength=800).grid(row=1, column=0, sticky="w", padx=18)
        keys = ("Ctrl+O  scegli sample      Ctrl+D  carica database      F5  ripeti la ricerca\n"
                "Doppio clic su un risultato: apre la cartella del suono")
        ctk.CTkLabel(info, text=keys, font=f(11), text_color=C["muted"], anchor="w",
                     justify="left", wraplength=800).grid(row=2, column=0, sticky="w",
                                                          padx=18, pady=(10, 0))
        ctk.CTkLabel(info, text=f"Dati salvati in: {APP_DIR}", font=f(11),
                     text_color=C["muted"], anchor="w", justify="left", wraplength=800).grid(
            row=3, column=0, sticky="w", padx=18, pady=(10, 16))

    def _refresh_settings_view(self):
        if not getattr(self, "opt_labels", None):
            return
        self.var_top.set(int(self.settings["top_n"]))
        self.var_temp.set(float(self.settings["temperature"]))
        self.var_rej.set(float(self.settings["reject_below"]))
        for var, lbl, fmt in self.opt_labels:
            lbl.configure(text=fmt(var.get()))

    def save_options(self):
        try:
            top_n = max(1, int(round(float(self.var_top.get()))))
            temp = max(0.001, float(self.var_temp.get()))
            rej = min(1.0, max(0.0, float(self.var_rej.get())))
        except (tk.TclError, ValueError):
            self.toast("Valori non validi.", "err")
            messagebox.showerror("Valori non validi", "Controlla i numeri inseriti.")
            return
        self.settings.update(top_n=top_n, temperature=temp, reject_below=rej)
        save_settings(self.settings)
        self._refresh_settings_view()
        self.toast("Impostazioni salvate")
        if self.current_sample is not None and self._has_index():
            self.run_search()

    def reset_options(self):
        self.settings = dict(DEFAULTS)
        save_settings(self.settings)
        self._refresh_settings_view()
        self.toast("Impostazioni riportate ai valori di default")


def main():
    ctk.set_appearance_mode("dark")
    APP_DIR.mkdir(parents=True, exist_ok=True)
    App().mainloop()


if __name__ == "__main__":
    main()
