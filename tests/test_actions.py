"""Game actions: ActionClient against an in-process gRPC server, and Core's rules."""
import asyncio

import grpc
import pytest

from scfm.core import Core
from scfm.preflight import Report
from scfm.schema.pool import load_pool, message_class
from scfm.schema.requirements import ACTIONS, PHASE_A
from scfm.schema.verify import verify
from scfm.telemetry.actions import ALLOWLIST, ActionClient, ActionUnavailable
from scfm.ui.server import StatusHub
from tests.schema_fixtures import make_files

POOL = load_pool(make_files(actions=True))
PKG = "sc.game.telemetry.v1"
SVC = f"{PKG}.GameTelemetryService"
TReq = message_class(POOL, f"{PKG}.TriggerGameActionRequest")
TResp = message_class(POOL, f"{PKG}.TriggerGameActionResponse")
LReq = message_class(POOL, f"{PKG}.ListTriggerableActionsRequest")
LResp = message_class(POOL, f"{PKG}.ListTriggerableActionsResponse")
STATUS = TResp.DESCRIPTOR.fields_by_name["status"].enum_type.values_by_name


class Game:
    """Fake game: records calls and metadata, answers from a script."""

    def __init__(self, names=("v_lights", "v_self_destruct"), status="OK", abort=None):
        self.names, self.status, self.abort = list(names), status, abort
        self.triggered, self.metadata = [], []

    async def trigger(self, request, context):
        self.metadata.append(dict(context.invocation_metadata()))
        if self.abort:
            await context.abort(self.abort, "no")
        self.triggered.append(request.action_name)
        return TResp(status=STATUS["TRIGGER_GAME_ACTION_STATUS_" + self.status].number)

    async def list(self, request, context):
        self.metadata.append(dict(context.invocation_metadata()))
        if self.abort:
            await context.abort(self.abort, "no")
        return LResp(actions=[{"action_name": n} for n in self.names])


async def serve(game):
    handler = grpc.method_handlers_generic_handler(SVC, {
        "TriggerGameAction": grpc.unary_unary_rpc_method_handler(
            game.trigger, request_deserializer=TReq.FromString,
            response_serializer=TResp.SerializeToString),
        "ListTriggerableActions": grpc.unary_unary_rpc_method_handler(
            game.list, request_deserializer=LReq.FromString,
            response_serializer=LResp.SerializeToString)})
    server = grpc.aio.server()
    server.add_generic_rpc_handlers((handler,))
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    return server, port


def with_game(game, body, passphrase="pw"):
    async def main():
        server, port = await serve(game)
        try:
            return await body(ActionClient(POOL, f"127.0.0.1:{port}", passphrase=passphrase,
                                           timeout=1.0))
        finally:
            await server.stop(None)
    return asyncio.run(main())


# ---- allowlist ----

def test_allowlist_has_no_dangerous_actions():
    for name in ALLOWLIST:
        assert not any(w in name for w in ("self_destruct", "eject", "exit")), name
    assert len(ALLOWLIST) == 25 and "v_lights" in ALLOWLIST


def test_client_refuses_self_destruct_without_calling_the_game():
    game = Game()
    result = with_game(game, lambda c: c.trigger("v_self_destruct"))
    assert result == "not_allowed" and game.triggered == []


# ---- status mapping ----

@pytest.mark.parametrize("status,result", [
    ("OK", "ok"), ("UNKNOWN_ACTION", "unknown_action"), ("MAP_INACTIVE", "map_inactive"),
    ("RATE_LIMITED", "rate_limited"), ("FAILED", "failed"),
    ("HOLD_NOT_ALLOWED", "hold_not_allowed"), ("FILTERED", "filtered"),
    ("UNSPECIFIED", "failed")])
def test_status_mapping(status, result):
    game = Game(status=status)
    assert with_game(game, lambda c: c.trigger("v_lights")) == result
    assert game.triggered == ["v_lights"]


@pytest.mark.parametrize("code,result", [
    (grpc.StatusCode.UNAUTHENTICATED, "auth_required"),
    (grpc.StatusCode.UNAVAILABLE, "unavailable"),
    (grpc.StatusCode.RESOURCE_EXHAUSTED, "rate_limited"),
    (grpc.StatusCode.INTERNAL, "failed")])
def test_grpc_error_mapping(code, result):
    assert with_game(Game(abort=code), lambda c: c.trigger("v_lights")) == result


def test_game_not_running_is_unavailable():
    async def main():
        s, port = await serve(Game())
        await s.stop(None)
        return await ActionClient(POOL, f"127.0.0.1:{port}", timeout=0.5).trigger("v_lights")
    assert asyncio.run(main()) == "unavailable"


def test_bearer_passphrase_sent_on_both_calls():
    game = Game()

    async def body(c):
        await c.list_actions()
        await c.trigger("v_lights")
    with_game(game, body, passphrase="s3cret")
    assert [m["authorization"] for m in game.metadata] == ["Bearer s3cret"] * 2


def test_list_actions():
    game = Game(names=["v_lights", "mobiglas"])
    assert with_game(game, lambda c: c.list_actions()) == ("ok", {"v_lights", "mobiglas"})
    assert with_game(Game(abort=grpc.StatusCode.UNAUTHENTICATED),
                     lambda c: c.list_actions()) == ("auth_required", set())


# ---- RPC missing -> unsupported ----

def test_missing_rpc_means_no_action_client_and_telemetry_stays_ok():
    pool = load_pool(make_files())                     # no action messages
    assert ActionClient.for_pool(pool) is None
    assert ActionClient.for_pool(POOL) is not None
    checks = verify(pool, PHASE_A[:1] + ACTIONS)
    rep = Report(None, None, "fp", "probed", checks, set(), pool=pool)
    assert not all(c.ok for c in checks) and rep.telemetry_ok


# ---- Core ----

class FakeActions:
    def __init__(self, names=("v_lights",), status="ok"):
        self.names, self.status, self.sent, self.passphrases, self.lists = set(names), status, [], [], 0

    def set_passphrase(self, p):
        self.passphrases.append(p)

    async def list_actions(self):
        self.lists += 1
        return self.status, set(self.names)

    async def trigger(self, name):
        self.sent.append(name)
        return "ok"


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


class FakeClient:
    def __init__(self, pool, on_frame, on_link):
        self.on_link = on_link

    async def run(self):
        await asyncio.Event().wait()

    async def stop(self):
        pass

    def set_passphrase(self, p):
        pass


def make_core(fake, clock=None):
    from types import SimpleNamespace
    hub = StatusHub()
    core = Core(hub, clock=clock or Clock(), client_factory=FakeClient, tick=0.01,
                actions_factory=lambda pool: fake)
    rep = SimpleNamespace(telemetry_ok=True, fingerprint="f", pool=None, unsupported=set())
    return hub, core, rep


def settle():
    return asyncio.sleep(0.02)


def test_availability_published_on_live_filtered_by_allowlist():
    async def main():
        fake = FakeActions(names=["v_lights", "mobiglas", "v_self_destruct"])
        hub, core, rep = make_core(fake)
        await core.on_report(rep)
        assert hub.snapshot()["actions"] == {"status": "unavailable", "available": []}
        core.on_link("live")
        await settle()
        assert hub.snapshot()["actions"] == {"status": "ok", "available": ["v_lights"]}
        core.on_link("waiting")
        assert hub.snapshot()["actions"]["available"] == []
        core.on_link("live")
        await settle()
        assert fake.lists == 2
        await core.shutdown()
    asyncio.run(main())


def test_list_failure_publishes_empty_with_status():
    async def main():
        fake = FakeActions(status="auth_required")
        hub, core, rep = make_core(fake)
        await core.on_report(rep)
        core.on_link("live")
        await settle()
        assert hub.snapshot()["actions"] == {"status": "auth_required", "available": []}
        await core.shutdown()
    asyncio.run(main())


def test_passphrase_change_relists_and_updates_client():
    async def main():
        fake = FakeActions()
        hub, core, rep = make_core(fake)
        await core.on_report(rep)
        core.on_link("live")
        await settle()
        core.set_passphrase("newpass")
        await settle()
        assert fake.passphrases[-1] == "newpass" and fake.lists == 2
        await core.shutdown()
    asyncio.run(main())


def test_trigger_rules():
    async def main():
        fake = FakeActions(names=["v_lights", "v_power_toggle"])
        clock = Clock()
        hub, core, rep = make_core(fake, clock)
        await core.on_report(rep)
        with pytest.raises(ValueError):
            await core.trigger_action("v_self_destruct")
        with pytest.raises(ActionUnavailable):                   # not listed yet
            await core.trigger_action("v_lights")
        core.on_link("live")
        await settle()
        with pytest.raises(ActionUnavailable):                   # allowlisted, not listed
            await core.trigger_action("v_vtol_toggle")
        assert await core.trigger_action("v_lights") == "ok"
        assert await core.trigger_action("v_lights") == "rate_limited"   # local, no call
        assert await core.trigger_action("v_power_toggle") == "ok"       # other action is fine
        clock.t += 0.3
        assert await core.trigger_action("v_lights") == "ok"
        assert fake.sent == ["v_lights", "v_power_toggle", "v_lights"]
        await core.shutdown()
    asyncio.run(main())


def test_core_without_action_rpcs_is_unsupported_not_broken():
    async def main():
        hub, core, rep = make_core(None)
        await core.on_report(rep)
        core.on_link("live")
        await settle()
        assert hub.snapshot()["actions"]["status"] == "unsupported"
        assert hub.snapshot()["link"] == "live"
        assert await core.trigger_action("v_lights") == "unsupported"
        await core.shutdown()
    asyncio.run(main())
