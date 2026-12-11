# PyInstaller spec of «Звірка» — one folder containing two executables sharing the same libraries:
#   Zvirka      (windowed GUI for daily use)
#   zvirka-cli  (console: `zvirka-cli --self-test`, `zvirka-cli check ...`)
# Build:  uv run pyinstaller packages/passport/packaging/passcheck.spec --noconfirm
# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

PACKAGING = Path(SPECPATH)  # packages/passport/packaging
PACKAGES = PACKAGING.parents[1]
CORE = PACKAGES / "core" / "src" / "zvirka_core"
PKG = PACKAGES / "passport" / "src" / "passcheck"

# Data files go under their package's name: zvirka_core.resources.bundled() finds them there.
datas = [
    (str(CORE / "ocr" / "models"), "zvirka_core/ocr/models"),
    (str(CORE / "data"), "zvirka_core/data"),  # Ukrainian places gazetteer
    (str(PKG / "selftest"), "passcheck/selftest"),
    (str(PKG / "ui" / "assets"), "passcheck/ui/assets"),  # window icon
]
ICON = str(PACKAGING / ("zvirka.ico" if sys.platform == "win32" else "zvirka.icns"))
datas += collect_data_files("pycountry")

# Qt modules we never use (keeps the install small).
excludes = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtQuick", "PySide6.QtQml",
    "PySide6.QtQuick3D", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtBluetooth",
    "PySide6.QtNetworkAuth", "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors",
    "PySide6.QtSerialPort", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtWebSockets",
    "PySide6.QtWebChannel", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtOpenGL",
    "tkinter", "matplotlib", "IPython", "pytest", "rukopys", "docx",
]

a = Analysis(
    [str(PACKAGING / "launch.py")],
    pathex=[str(PACKAGES / "passport" / "src"), str(PACKAGES / "core" / "src")],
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
