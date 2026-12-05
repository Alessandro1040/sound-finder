@echo off
REM ------------------------------------------------------------------
REM  Sound Finder - build dell'eseguibile Windows (dist\SoundFinder.exe)
REM  Doppio clic o: build_exe.bat
REM ------------------------------------------------------------------
setlocal
cd /d "%~dp0"

set "PY=python"
where py >nul 2>nul && set "PY=py -3"

echo [1/4] Controllo Python...
%PY% --version || goto :err

echo [2/4] Installo le dipendenze...
%PY% -m pip install --upgrade pip >nul 2>nul
%PY% -m pip install -r requirements.txt pyinstaller || goto :err

echo [3/4] Genero l'icona...
%PY% tools\make_icon.py || goto :err

echo [4/4] Costruisco l'eseguibile (puo' richiedere qualche minuto)...
%PY% -m PyInstaller --noconfirm --clean SoundFinder.spec || goto :err

echo.
echo Fatto! Trovi l'eseguibile in: dist\SoundFinder.exe
echo.
pause
exit /b 0

:err
echo.
echo ERRORE durante la build. Controlla i messaggi sopra.
echo.
pause
exit /b 1
