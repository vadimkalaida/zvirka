# PyInstaller spec of «Рукопис» — one folder containing two executables sharing the same libraries:
#   Rukopys      (windowed GUI for daily use)
#   rukopys-cli  (console: `rukopys-cli --self-test`, `rukopys-cli PAGE.jpg --ai`)
# Build:  uv run pyinstaller packages/handwriting/packaging/rukopys.spec --noconfirm
# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

PACKAGING = Path(SPECPATH)  # packages/handwriting/packaging
PACKAGES = PACKAGING.parents[1]
CORE = PACKAGES / "core" / "src" / "zvirka_core"
PKG = PACKAGES / "handwriting" / "src" / "rukopys"

# Data files go under their package's name: zvirka_core.resources.bundled() finds them there.
datas = [
    (str(CORE / "ocr" / "models"), "zvirka_core/ocr/models"),
    (str(CORE / "data"), "zvirka_core/data"),  # region names for the oblast-name fix
    (str(PKG / "data"), "rukopys/data"),  # Ukrainian word list (і/и fixes)
    (str(PKG / "selftest"), "rukopys/selftest"),
    (str(PKG / "ui" / "assets"), "rukopys/ui/assets"),  # window icon
]
# Offline AI handwriting model + llama.cpp runtime (fetched & checksum-verified by
# packages/handwriting/scripts/fetch_vlm_assets.py before the build; optional so dev builds work
# without it).
VLM = PACKAGING / "vlm"
# The model itself is NOT bundled: the installer puts it in {app}\models (next to the exe) so a
# program-only update can leave it alone. The runtime is small and stays in the bundle.
if (VLM / "bin").is_dir():
    datas.append((str(VLM / "bin"), "rukopys/vlm/bin"))
ICON = str(PACKAGING / ("rukopys.ico" if sys.platform == "win32" else "rukopys.icns"))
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
    "tkinter", "matplotlib", "IPython", "pytest", "passcheck",
]

a = Analysis(
    [str(PACKAGING / "launch.py")],
    pathex=[str(PACKAGES / "handwriting" / "src"), str(PACKAGES / "core" / "src")],
    datas=datas,
    hiddenimports=["rukopys.ui.main_window", "rukopys.cli"],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

gui = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="Rukopys",
    console=False, upx=False, icon=ICON,
)
cli = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="rukopys-cli",
    console=True, upx=False, icon=ICON,
)
coll = COLLECT(gui, cli, a.binaries, a.datas, upx=False, name="rukopys")
