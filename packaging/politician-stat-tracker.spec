# PyInstaller build. Run from the project folder:
#   python -m PyInstaller --noconfirm packaging/politician-stat-tracker.spec
# Windows gets one .exe. Linux gets a folder, which build_appimage.sh turns into one file.
import sys
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(SPECPATH).parent
PACKAGE = ROOT / "src" / "politician_stat_tracker"
NAME = "PoliticianStatTracker"

datas = [
    (str(PACKAGE / "data" / "map.json.gz"), "politician_stat_tracker/data"),
    (str(PACKAGE / "ui" / "arrow.svg"), "politician_stat_tracker/ui"),
    (str(PACKAGE / "ui" / "icon.ico"), "politician_stat_tracker/ui"),
    (str(ROOT / "LICENSE"), "licenses"),
    (str(ROOT / "packaging" / "licenses"), "licenses"),
]
for name in ("httpx", "httpcore", "h11", "anyio", "certifi", "idna", "keyring", "pypdf",
             "PyYAML"):
    for file in distribution(name).files or ():
        if "licen" in file.name.lower():
            datas.append((str(file.locate()), f"licenses/{name}"))

analysis = Analysis(
    [str(PACKAGE / "__main__.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(analysis.pure)
windows = sys.platform == "win32"
contents = (analysis.binaries, analysis.datas)
exe = EXE(
    pyz, analysis.scripts, *(contents if windows else ()),
    exclude_binaries=not windows,
    name=NAME, console=False, upx=False, icon=str(PACKAGE / "ui" / "icon.ico"),
)
if not windows:
    COLLECT(exe, *contents, name=NAME, upx=False)
