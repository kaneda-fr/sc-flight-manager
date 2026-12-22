"""Stands in for `ActionClient` in mock mode: every action is listed and a press does
nothing. Mock mode must never send to a game that may be listening on 127.0.0.1:2942."""
from __future__ import annotations

from scfm.telemetry.actions import ALLOWLIST


class MockActions:
    def set_passphrase(self, passphrase: str) -> None:
        pass

    async def list_actions(self) -> tuple[str, set[str]]:
        return "ok", set(ALLOWLIST)

    async def trigger(self, name: str) -> str:
        return "ok" if name in ALLOWLIST else "not_allowed"
