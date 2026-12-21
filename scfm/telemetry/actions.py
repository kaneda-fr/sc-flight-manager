"""Game actions: the two unary RPCs next to the telemetry stream (design: cockpit plan WP2).

An action is only ever sent because the user pressed a button (CIG terms): nothing here
runs from telemetry, timers or chained macros. Only names in ALLOWLIST can be sent, and
only when the game listed them. No generated code: message classes come from the pool.
"""
from __future__ import annotations

import logging

import grpc

from scfm.schema.pool import message_class
from scfm.schema.requirements import ACTIONS
from scfm.schema.verify import verify

PKG = "sc.game.telemetry.v1"
SERVICE = f"/{PKG}.GameTelemetryService"
TRIGGER = f"{SERVICE}/TriggerGameAction"
LIST = f"{SERVICE}/ListTriggerableActions"
TIMEOUT = 2.0
LOCAL_MIN_INTERVAL = 0.25     # the game itself refuses the same action within 200 ms
log = logging.getLogger(__name__)

# Never add self destruct, eject or emergency exit: nothing the cockpit may do blindly.
ALLOWLIST = frozenset({
    "v_master_mode_set_nav", "v_master_mode_set_scm",
    "v_set_flight_mode", "v_set_guns_mode", "v_set_quantum_mode", "v_set_scan_mode",
    "v_set_mining_mode", "v_set_salvage_mode", "v_set_refuel_mode",
    "v_toggle_qdrive_engagement",
    "v_power_toggle", "v_power_toggle_shields", "v_power_toggle_thrusters",
    "v_power_toggle_weapons",
    "v_toggle_landing_system", "v_vtol_toggle", "v_lights", "toggle_flashlight",
    "v_ifcs_vector_decoupling_toggle", "v_ifcs_throttle_swap_mode",
    "v_ifcs_speed_limiter_toggle", "v_flightready",
    "v_atc_request", "v_toggle_docking_request", "v_target_hail",
})

_STATUS_PREFIX = "TRIGGER_GAME_ACTION_STATUS_"
_RESULTS = {"OK": "ok", "UNKNOWN_ACTION": "unknown_action", "MAP_INACTIVE": "map_inactive",
            "RATE_LIMITED": "rate_limited", "FAILED": "failed",
            "HOLD_NOT_ALLOWED": "hold_not_allowed", "FILTERED": "filtered"}


class ActionUnavailable(RuntimeError):
    """The action exists but the game has not listed it right now."""


def _rpc_error_result(e: grpc.aio.AioRpcError) -> str:
    code = e.code()
    if code == grpc.StatusCode.UNAUTHENTICATED:
        return "auth_required"
    if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
        return "unavailable"
    if code == grpc.StatusCode.RESOURCE_EXHAUSTED:
        return "rate_limited"
    return "failed"


class ActionClient:
    def __init__(self, pool, target: str = "127.0.0.1:2942", *, passphrase: str = "",
                 timeout: float = TIMEOUT) -> None:
        self._trigger_req = message_class(pool, f"{PKG}.TriggerGameActionRequest")
        self._trigger_resp = message_class(pool, f"{PKG}.TriggerGameActionResponse")
        self._list_req = message_class(pool, f"{PKG}.ListTriggerableActionsRequest")
        self._list_resp = message_class(pool, f"{PKG}.ListTriggerableActionsResponse")
        self._target, self._passphrase, self._timeout = target, passphrase, timeout

    @classmethod
    def for_pool(cls, pool, **kw) -> ActionClient | None:
        """None when the exe's schema lacks either RPC: actions are Unsupported."""
        if pool is None or not all(c.ok for c in verify(pool, ACTIONS)):
            return None
        return cls(pool, **kw)

    def set_passphrase(self, passphrase: str) -> None:
        self._passphrase = passphrase

    def _metadata(self):
        return (("authorization", f"Bearer {self._passphrase}"),) if self._passphrase else ()

    async def list_actions(self) -> tuple[str, set[str]]:
        """(status, names the game lists). status: ok | auth_required | unavailable | failed."""
        try:
            async with grpc.aio.insecure_channel(self._target) as ch:
                resp = await ch.unary_unary(
                    LIST, request_serializer=self._list_req.SerializeToString,
                    response_deserializer=self._list_resp.FromString)(
                        self._list_req(), metadata=self._metadata(), timeout=self._timeout)
        except grpc.aio.AioRpcError as e:
            return _rpc_error_result(e), set()
        except Exception:  # noqa: BLE001 - availability is best effort, never fatal
            log.exception("listing actions failed")
            return "failed", set()
        return "ok", {a.action_name for a in resp.actions}

    async def trigger(self, name: str) -> str:
        """One tap of an allowlisted action. No hold: hold_ms is never set."""
        if name not in ALLOWLIST:
            return "not_allowed"
        try:
            async with grpc.aio.insecure_channel(self._target) as ch:
                resp = await ch.unary_unary(
                    TRIGGER, request_serializer=self._trigger_req.SerializeToString,
                    response_deserializer=self._trigger_resp.FromString)(
                        self._trigger_req(action_name=name), metadata=self._metadata(),
                        timeout=self._timeout)
        except grpc.aio.AioRpcError as e:
            return _rpc_error_result(e)
        except Exception:  # noqa: BLE001
            log.exception("triggering %s failed", name)
            return "failed"
        enum = resp.DESCRIPTOR.fields_by_name["status"].enum_type
        value = enum.values_by_number.get(resp.status)
        key = value.name.removeprefix(_STATUS_PREFIX) if value else ""
        return _RESULTS.get(key, "failed")
