# Sound Finder

Trova in un attimo quale dei **tuoi** suoni (drum kit, bassi, piano, effetti... in uno zip)
assomiglia di più a un sample che hai selezionato, e mostra la classifica con le percentuali.

![icona](assets/icon.png)

**Download:** [SoundFinder.exe (Windows 64 bit)](https://github.com/Alessandro1040/sound-finder/releases/latest)
· [tutti i file del progetto](../../archive/refs/heads/main.zip)

## Come funziona

Ogni audio viene convertito in uno "spettrogramma mel" (log-mel), normalizzato e confrontato
con il sample scelto tramite similarità coseno. Il confronto è veloce perché l'indice del
database viene calcolato una volta sola e salvato su disco.

L'app funziona **offline**: nessun upload, nessun servizio esterno.

## Interfaccia

- **Cerca sample** — scegli un file (o trascinalo), vedi la forma d'onda e ottieni la
  classifica dei suoni più simili con barra di similarità e percentuale. Il pulsante
  "Apri" rivela il file nel Finder / Esplora risorse.
- **Database** — carica lo zip dei tuoi suoni, guarda quante tracce sono indicizzate,
  quanti file non sono stati letti (con il motivo) ed elimina il database quando vuoi.
- **Impostazioni** — numero di risultati, soglia "non è nel database", temperatura delle
  percentuali; vengono salvate e ripristinate al riavvio.

Scorciatoie: `Ctrl+O` scegli un sample, `Ctrl+F` cerca, `Esc` per interrompere.

## Uso dell'eseguibile (Windows)

1. Doppio clic su `SoundFinder.exe` (non serve installare Python).
2. **Database** → *Carica database (zip)*: scegli lo zip con i tuoi suoni. L'analisi si fa
   una volta sola e può richiedere qualche minuto la prima volta.
3. **Cerca sample** → scegli un file → classifica dei più simili.
4. Se un suono non è nel database, la percentuale resta bassa: alza la soglia nelle
   Impostazioni per farlo notare.

I dati dell'app stanno in:

| Sistema | Cartella |
| --- | --- |
| Windows | `%APPDATA%\SoundFinder` |
| macOS | `~/Library/Application Support/SoundFinder` |
| Linux | `$XDG_DATA_HOME/SoundFinder` (o `~/.local/share/SoundFinder`) |

Formati audio supportati: wav, mp3, flac, ogg, aiff (e tutti quelli letti da libsndfile).
I preset di synth (`.fxp`, `.syx`, ...) non sono audio: vanno prima renderizzati in wav.


## Avvio da sorgente

Serve Python 3.10+ con Tkinter (incluso nell'installer ufficiale per Windows).

    pip install -r requirements.txt
    python app.py

## Creare l'eseguibile

### Windows (`.exe`)

Su una macchina Windows, nella cartella del progetto:

    build_exe.bat

Lo script installa le dipendenze, genera l'icona e produce `dist\SoundFinder.exe`
(file singolo, nessuna installazione richiesta all'utente finale).

In alternativa, senza installare nulla: carica il progetto su GitHub →
tab **Actions** → *Build exe* → **Run workflow**, poi scarica l'artefatto
`SoundFinder-windows` (contiene `SoundFinder.exe`). Se pushi un tag `v1.0`
l'exe viene allegato automaticamente alla release.

### macOS / Linux

    ./build_unix.sh

Produce `dist/SoundFinder.app` (macOS) o `dist/SoundFinder` (Linux).

### A mano

    pip install pyinstaller
    python tools/make_icon.py
    pyinstaller --noconfirm --clean SoundFinder.spec

La spec `SoundFinder.spec` è multipiattaforma: icona `.ico` su Windows,
`.icns` su macOS, bundle `.app` su macOS.

> Nota: PyInstaller non può creare un `.exe` Windows partendo da macOS o Linux.
> Per l'exe serve Windows (o la CI GitHub).

## Test

    python test_synthetic.py     # motore di ricerca
    python smoke_test_gui.py     # interfaccia (apre una finestra per pochi secondi)

## Struttura

    app.py              interfaccia (CustomTkinter)
    core.py             motore: log-mel, indice, ricerca
    tools/make_icon.py  genera assets/icon.png / .ico / .icns
    SoundFinder.spec    config PyInstaller
    build_exe.bat       build Windows
    build_unix.sh       build macOS / Linux
    smoke_test_gui.py   test end-to-end della GUI
    legacy/             vecchia GUI Tkinter (riferimento)

