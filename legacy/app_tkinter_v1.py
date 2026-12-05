"""
Sound Finder - interfaccia grafica (Tkinter).

1) Impostazioni: carica lo zip con tutti i tuoi suoni -> l'app calcola le impronte (una volta sola).
2) Cerca: scegli un sample -> classifica dei suoni del database con percentuale.
"""
import json
import os
import shutil
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import core

APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "SoundFinder"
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


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sound Finder")
        self.geometry("820x540")
        self.settings = load_settings()
        self.index = None
        if INDEX_FILE.exists():
            try:
                self.index = core.load_index(INDEX_FILE)
            except Exception:
                self.index = None

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True)
        self.tab_search = ttk.Frame(nb, padding=12)
        self.tab_settings = ttk.Frame(nb, padding=12)
        nb.add(self.tab_search, text="Cerca sample")
        nb.add(self.tab_settings, text="Impostazioni")
        self._build_search()
        self._build_settings()
        self._refresh_status()

    # ------------------------------------------------------------ ricerca
    def _build_search(self):
        f = self.tab_search
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Button(top, text="Scegli sample…", command=self.pick_sample).pack(side="left")
        self.sample_lbl = ttk.Label(top, text="Nessun sample scelto")
        self.sample_lbl.pack(side="left", padx=10)

        cols = ("pos", "name", "folder", "sim", "pct")
        self.tree = ttk.Treeview(f, columns=cols, show="headings", height=14)
        for c, t, w in (("pos", "#", 40), ("name", "Suono", 280), ("folder", "Cartella", 240),
                        ("sim", "Somiglianza", 90), ("pct", "Probabilità", 90)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c in ("name", "folder") else "e")
        self.tree.pack(fill="both", expand=True, pady=10)
        self.tree.bind("<Double-1>", self.open_selected)

        self.note_lbl = ttk.Label(f, text="", foreground="#b45309", wraplength=760)
        self.note_lbl.pack(fill="x")
        self.status_lbl = ttk.Label(f, text="")
        self.status_lbl.pack(fill="x", pady=(6, 0))

    def pick_sample(self):
        if self.index is None or len(self.index) == 0:
            messagebox.showinfo("Database mancante", "Prima carica il database nelle Impostazioni.")
            return
        path = filedialog.askopenfilename(
            title="Scegli un sample",
            filetypes=[("Audio", "*.wav *.mp3 *.flac *.ogg *.aiff *.aif"), ("Tutti i file", "*.*")])
        if not path:
            return
        self.sample_lbl.config(text=Path(path).name)
        try:
            matches, note = core.search(
                path, self.index, top_n=int(self.settings["top_n"]),
                temperature=float(self.settings["temperature"]),
                reject_below=float(self.settings["reject_below"]))
        except Exception as e:
            messagebox.showerror("Errore", f"Non riesco a leggere il sample:\n{e}")
            return
        self.tree.delete(*self.tree.get_children())
        for i, m in enumerate(matches, 1):
            p = Path(m.path)
            self.tree.insert("", "end", values=(
                i, p.name, str(p.parent) if str(p.parent) != "." else "",
                f"{m.similarity:.3f}", f"{m.percent:.1f}%"), tags=(m.path,))
        self.note_lbl.config(text=note)

    def open_selected(self, _event=None):
        sel = self.tree.selection()
        if not sel or self.index is None:
            return
        rel = self.tree.item(sel[0], "tags")[0]
        full = Path(self.index.root) / rel
        if full.exists() and sys.platform.startswith("win"):
            os.startfile(str(full.parent))  # apre la cartella del suono

    # -------------------------------------------------------- impostazioni
    def _build_settings(self):
        f = self.tab_settings
        box = ttk.LabelFrame(f, text="Database", padding=10)
        box.pack(fill="x")
        ttk.Button(box, text="Carica database (zip)…", command=self.load_zip).pack(side="left")
        self.db_lbl = ttk.Label(box, text="")
        self.db_lbl.pack(side="left", padx=10)
        self.progress = ttk.Progressbar(f, mode="determinate")
        self.progress.pack(fill="x", pady=8)

        opt = ttk.LabelFrame(f, text="Opzioni di ricerca", padding=10)
        opt.pack(fill="x", pady=6)
        self.var_top = tk.IntVar(value=int(self.settings["top_n"]))
        self.var_temp = tk.DoubleVar(value=float(self.settings["temperature"]))
        self.var_rej = tk.DoubleVar(value=float(self.settings["reject_below"]))
        rows = (
            ("Quanti suoni mostrare (top N)", ttk.Spinbox(opt, from_=1, to=100, width=8, textvariable=self.var_top)),
            ("Soglia 'non è nel database' (somiglianza minima, 0-1)",
             ttk.Spinbox(opt, from_=0.0, to=1.0, increment=0.01, width=8, textvariable=self.var_rej)),
            ("Temperatura percentuali (più bassa = più netta)",
             ttk.Spinbox(opt, from_=0.005, to=0.5, increment=0.005, width=8, textvariable=self.var_temp)),
        )
        for r, (label, w) in enumerate(rows):
            ttk.Label(opt, text=label).grid(row=r, column=0, sticky="w", pady=3)
            w.grid(row=r, column=1, padx=10)
        ttk.Button(opt, text="Salva", command=self.save_options).grid(row=len(rows), column=0, sticky="w", pady=8)

        self.fail_txt = tk.Text(f, height=6, wrap="word")
        self.fail_txt.pack(fill="both", expand=True, pady=(6, 0))
        self.fail_txt.insert("1.0", "File non letti dall'ultimo caricamento appariranno qui.")
        self.fail_txt.config(state="disabled")

    def save_options(self):
        try:
            self.settings.update(top_n=max(1, int(self.var_top.get())),
                                 temperature=float(self.var_temp.get()),
                                 reject_below=float(self.var_rej.get()))
        except (tk.TclError, ValueError):
            messagebox.showerror("Valori non validi", "Controlla i numeri inseriti.")
            return
        save_settings(self.settings)
        messagebox.showinfo("Salvato", "Opzioni salvate.")

    def load_zip(self):
        path = filedialog.askopenfilename(title="Zip del database", filetypes=[("Zip", "*.zip")])
        if not path:
            return
        self.db_lbl.config(text="Estrazione e analisi in corso…")
        self.progress["value"] = 0
        threading.Thread(target=self._index_worker, args=(path,), daemon=True).start()

    def _index_worker(self, zip_path):
        try:
            if DB_DIR.exists():
                shutil.rmtree(DB_DIR)
            core.extract_zip(zip_path, DB_DIR)
            idx, failed = core.build_index(
                DB_DIR, progress=lambda i, n: self.after(0, self._set_progress, i, n))
            core.save_index(idx, INDEX_FILE)
            self.after(0, self._index_done, idx, failed, None)
        except Exception as e:
            self.after(0, self._index_done, None, [], e)

    def _set_progress(self, i, n):
        self.progress["maximum"] = max(n, 1)
        self.progress["value"] = i

    def _index_done(self, idx, failed, err):
        if err is not None:
            messagebox.showerror("Errore", f"Impossibile caricare il database:\n{err}")
            self._refresh_status()
            return
        self.index = idx
        self.fail_txt.config(state="normal")
        self.fail_txt.delete("1.0", "end")
        self.fail_txt.insert("1.0", "\n".join(failed) if failed else "Tutti i file sono stati letti.")
        self.fail_txt.config(state="disabled")
        self._refresh_status()

    def _refresh_status(self):
        n = len(self.index) if self.index is not None else 0
        txt = f"Database caricato: {n} suoni" if n else "Nessun database caricato"
        self.db_lbl.config(text=txt)
        self.status_lbl.config(text=txt)


if __name__ == "__main__":
    APP_DIR.mkdir(parents=True, exist_ok=True)
    App().mainloop()
