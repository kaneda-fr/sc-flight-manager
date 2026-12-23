"""The dev port's token: a file in the cache folder. Deleting it revokes it."""
from __future__ import annotations

import os
import secrets
from pathlib import Path


def read_token(path: Path) -> str | None:
    try:
        return Path(path).read_text(encoding="ascii").strip() or None
    except (OSError, UnicodeDecodeError):
        return None


def load_or_create_token(path: Path) -> str:
    path = Path(path)
    token = read_token(path)
    if token is None:
        token = secrets.token_urlsafe(24)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(token)
    try:
        os.chmod(path, 0o600)       # owner only, where the OS supports it
    except OSError:
        pass
    return token
