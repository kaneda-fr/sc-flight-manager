"""Find StarCitizen.exe. The running process wins (design doc §10.3): with LIVE
and PTU both installed, only it says which build is serving port 2942."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

EXE_NAME = "starcitizen.exe"


def running_exe(processes: Iterable[dict] | None = None) -> Path | None:
    """Path of the running StarCitizen.exe, or None.

    ``processes`` is for tests: dicts with "name" and "exe". By default every
    process is listed with psutil; ones we may not inspect yield exe=None.
    """
    if processes is None:
        import psutil
        processes = (p.info for p in psutil.process_iter(["name", "exe"]))
    for proc in processes:
        if (proc.get("name") or "").lower() == EXE_NAME and proc.get("exe"):
            return Path(proc["exe"])
    return None


def channel_of(exe: Path) -> str:
    """LIVE, PTU, EPTU, ... — the folder holding Bin64/StarCitizen.exe."""
    return exe.parent.parent.name
