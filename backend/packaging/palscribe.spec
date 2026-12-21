# PyInstaller spec for the portable PalScribe.exe. Build with packaging/build.ps1.
# -*- mode: python -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

HERE = Path(SPECPATH)
BACKEND = HERE.parent
UI = BACKEND.parent / "frontend" / "dist"
assert (UI / "index.html").is_file(), "Build the UI first: cd frontend; npm run build"

datas = [
    (str(BACKEND / "src" / "palscribe" / "gamedata" / "data"), "palscribe/gamedata/data"),
    (str(BACKEND / "src" / "palscribe" / "relay"), "palscribe/relay"),  # Worker code for one-click relay setup
    (str(UI), "ui"),
    (str(BACKEND.parent / "LICENSE"), "."),  # GPL-3.0, plus the licences of everything bundled
    (str(BACKEND.parent / "THIRD-PARTY-NOTICES.txt"), "."),
]
datas += collect_data_files("palworld_save_tools")

hiddenimports = collect_submodules("uvicorn") + collect_submodules("palscribe") + collect_submodules("palworld_save_tools")

a = Analysis(
    [str(HERE / "launch.py")],
    pathex=[str(BACKEND / "src")],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "_pytest", "tkinter", "IPython", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PalScribe",
    console=False,  # windowed app: no terminal window
    upx=False,  # UPX-packed exes trip antivirus more often
    icon=str(HERE / "palscribe.ico") if (HERE / "palscribe.ico").is_file() else None,
)
