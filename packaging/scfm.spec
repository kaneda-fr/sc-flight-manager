# PyInstaller: `uv run pyinstaller --noconfirm packaging/scfm.spec` -> dist/scfm/ (one folder).
# Builds for the system it runs on only; the Windows build is .github/workflows/windows.yml.
# Two programs share the folder: scfm (no console window) and scfm-console (prints what the app
# says: --headless, --dev and its token, --help, troubleshooting).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from scfm.ui.icon import draw, save_ico      # the tray's own icon is the program's

ICON = ROOT / "build" / "scfm.ico"
ICON.parent.mkdir(exist_ok=True)
save_ico(ICON)
for size in (58, 97, 124, 159):             # the installer's small picture, for 100 to 250 % scaling
    draw("ok", size).save(ICON.with_name(f"setup-small-{size}.png"))

a = Analysis(
    [str(ROOT / "scfm" / "__main__.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "scfm" / "ui" / "static"), "scfm/ui/static"),
           (str(ROOT / "scfm" / "data"), "scfm/data"),
           # the version shown by the dev port, and the licence texts of what is shipped
           *copy_metadata("sc-flight-manager", recursive=True)],
    # only the price reader's child process imports these (scfm/ocr/worker.py)
    hiddenimports=["scfm.ocr.engine", "scfm.ocr.terminal"],
    # onnxruntime only runs a model here: not its model-building tools
    excludes=["tkinter", "pytest", "hypothesis", "onnxruntime.tools", "onnxruntime.transformers",
              "onnxruntime.quantization", "sympy"],
)
# where this checkout sits on the build machine: nobody else's business
a.datas = [entry for entry in a.datas if Path(entry[0]).name != "direct_url.json"]
pyz = PYZ(a.pure)


def program(name: str, console: bool):
    return EXE(pyz, a.scripts, exclude_binaries=True, name=name, console=console, upx=False,
               icon=str(ICON) if sys.platform == "win32" else None)


COLLECT(program("scfm", False), program("scfm-console", True), a.binaries, a.datas,
        name="scfm", upx=False)
