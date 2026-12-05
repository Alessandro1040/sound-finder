# -*- mode: python ; coding: utf-8 -*-
"""
Spec PyInstaller per Sound Finder (Windows .exe, macOS .app, Linux binary).

Uso:  pyinstaller --noconfirm SoundFinder.spec
"""
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# dati e moduli che PyInstaller non vede da solo (temi, font e widget di customtkinter)
datas = collect_data_files("customtkinter")
datas += [("assets/icon.png", "assets")]
hiddenimports = collect_submodules("customtkinter")

ICON = "assets/icon.icns" if sys.platform == "darwin" else "assets/icon.ico"

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # nulla di tutto questo serve all'app: escluderlo evita di trascinare
        # dentro torch & co. se sono installati nell'ambiente di build
        "torch", "torchaudio", "torchvision", "torchcodec",
        "librosa", "numba", "llvmlite", "onnx", "onnxruntime",
        "lxml", "pygments", "psutil", "pytest", "py",
        "matplotlib", "pandas", "notebook", "IPython",
        "PyQt5", "PyQt6", "PySide2", "PySide6", "wx",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="SoundFinder",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
)

if sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name="SoundFinder.app",
        icon="assets/icon.icns",
        bundle_identifier="com.soundfinder.app",
        info_plist={
            "CFBundleShortVersionString": "2.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "10.15",
            "NSHumanReadableCopyright": "Sound Finder",
        },
    )
