#!/usr/bin/env bash
# ------------------------------------------------------------------
#  Sound Finder - build per macOS (.app) e Linux (binario)
#  Uso: ./build_unix.sh
# ------------------------------------------------------------------
set -euo pipefail
cd "$(dirname "$0")"

echo "[1/3] Installo le dipendenze..."
python3 -m pip install --upgrade pip >/dev/null 2>&1 || true
python3 -m pip install -r requirements.txt pyinstaller

echo "[2/3] Genero l'icona..."
python3 tools/make_icon.py

echo "[3/3] Costruisco l'app (può richiedere qualche minuto)..."
python3 -m PyInstaller --noconfirm --clean SoundFinder.spec

if [ -d "dist/SoundFinder.app" ]; then
  echo "Fatto! App: dist/SoundFinder.app"
else
  echo "Fatto! Binario: dist/SoundFinder"
fi
