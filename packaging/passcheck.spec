# PyInstaller spec — one folder containing two executables sharing the same libraries:
#   Zvirka      (windowed GUI for daily use)
#   zvirka-cli  (console: `zvirka-cli --self-test`, `zvirka-cli check ...`)
# Build:  uv run pyinstaller packaging/passcheck.spec --noconfirm
# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
PKG = ROOT / "src" / "passcheck"

datas = [
    (str(PKG / "ocr" / "models"), "passcheck/ocr/models"),
    (str(PKG / "selftest"), "passcheck/selftest"),
    (str(PKG / "data"), "passcheck/data"),  # Ukrainian places gazetteer
    (str(PKG / "ui" / "assets"), "passcheck/ui/assets"),  # window icon
]
# Offline AI handwriting model + llama.cpp runtime (fetched & checksum-verified by
# scripts/fetch_vlm_assets.py before the build; optional so dev builds work without it).
VLM = ROOT / "packaging" / "vlm"
if (VLM / "models").is_dir():
    datas.append((str(VLM / "models"), "passcheck/vlm/models"))
if (VLM / "bin").is_dir():
    datas.append((str(VLM / "bin"), "passcheck/vlm/bin"))
ICON = str(ROOT / "packaging" / ("zvirka.ico" if sys.platform == "win32" else "zvirka.icns"))
datas += collect_data_files("pycountry")
datas += collect_data_files("docx")  # python-docx default template (Word export)

# Qt modules we never use (keeps the install small).
excludes = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtQuick", "PySide6.QtQml",
    "PySide6.QtQuick3D", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtBluetooth",
    "PySide6.QtNetworkAuth", "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors",
    "PySide6.QtSerialPort", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtWebSockets",
    "PySide6.QtWebChannel", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtOpenGL",
    "tkinter", "matplotlib", "IPython", "pytest",
]

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=["passcheck.ui.main_window", "passcheck.cli"],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

gui = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="Zvirka",
    console=False, upx=False, icon=ICON,
)
cli = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="zvirka-cli",
    console=True, upx=False, icon=ICON,
)
coll = COLLECT(gui, cli, a.binaries, a.datas, upx=False, name="zvirka")
