"""TelemetryClient against a real in-process grpc.aio server."""
import asyncio

import grpc

from scfm.schema.pool import load_pool, message_class
from scfm.telemetry.client import TelemetryClient
from tests.schema_fixtures import make_files

POOL = load_pool(make_files())
Resp = message_class(POOL, "sc.game.telemetry.v1.TelemetryStreamResponse")
Req = message_class(POOL, "sc.game.telemetry.v1.TelemetryStreamRequest")
METHOD = "sc.game.telemetry.v1.GameTelemetryService"


def frame(landed=True):
    r = Resp()
    r.flight.is_landed = landed
    return r


async def start_server(script, port=0, response_type=Resp):
    """script(request, context) is an async generator of responses."""
    handler = grpc.method_handlers_generic_handler(METHOD, {
        "TelemetryStream": grpc.unary_stream_rpc_method_handler(
            script, request_deserializer=Req.FromString,
            response_serializer=response_type.SerializeToString)})
    server = grpc.aio.server()
    server.add_generic_rpc_handlers((handler,))
    port = server.add_insecure_port(f"127.0.0.1:{port}")
    await server.start()
    return server, port


async def until(pred, timeout=3.0):
    async def poll():
        while not pred():
            await asyncio.sleep(0.01)
    await asyncio.wait_for(poll(), timeout)


def test_frames_delivered():
    async def main():
        async def script(request, context):
            for i in range(3):
                yield frame(i % 2 == 0)
            await asyncio.sleep(10)
        server, port = await start_server(script)
        frames = []
        client = TelemetryClient(POOL, frames.append, lambda s: None, f"127.0.0.1:{port}")
        task = asyncio.create_task(client.run())
        await until(lambda: len(frames) >= 3)
        await client.stop()
        await server.stop(None)
        return frames
    frames = asyncio.run(main())
    assert [f.flight.is_landed for f in frames[:3]] == [True, False, True]


def test_link_down_waiting_live_waiting_live():
    async def main():
        async def script(request, context):
            await asyncio.sleep(0.15)          # menu: open but silent
            yield frame()
            await asyncio.sleep(0.5)           # goes quiet -> stale
            yield frame()
            await asyncio.sleep(10)
        states = []
        # reserve a port, leave it closed so the first connect fails (down)
        server, port = await start_server(script)
        await server.stop(None)
        client = TelemetryClient(POOL, lambda m: None, states.append,
                                 f"127.0.0.1:{port}", stale_after=0.3)
        task = asyncio.create_task(client.run())
        await asyncio.sleep(0.2)
        server, _ = await start_server(script, port)
        await until(lambda: states[-3:] == ["live", "waiting", "live"], 5)
        await client.stop()
        await server.stop(None)
        return states
    states = asyncio.run(main())
    assert states[0] == "down"
    assert all(a != b for a, b in zip(states, states[1:]))    # on change only
    tail = states[states.index("waiting"):]
    assert tail[:4] == ["waiting", "live", "waiting", "live"]


def test_reconnects_after_server_restart():
    async def main():
        async def script(request, context):
            yield frame()
            await asyncio.sleep(10)
        server, port = await start_server(script)
        frames, states = [], []
        client = TelemetryClient(POOL, frames.append, states.append,
                                 f"127.0.0.1:{port}", stale_after=5)
        task = asyncio.create_task(client.run())
        await until(lambda: len(frames) == 1)
        await server.stop(None)
        await until(lambda: states[-1] == "down")
        server, _ = await start_server(script, port)
        await until(lambda: len(frames) == 2, 5)
        await client.stop()
        await server.stop(None)
        return states
    states = asyncio.run(main())
    assert "down" in states and states[-1] == "live"


def test_backoff_grows_caps_and_resets_after_frame():
    async def main():
        async def script(request, context):
            yield frame()
        server, port = await start_server(script)
        await server.stop(None)
        delays = []
        live = {}

        async def sleep(d):
            delays.append(d)
            if len(delays) == 8:                      # 8 failures: 0.5 .. 10 cap
                live["server"], _ = await start_server(script, port)
            if len(delays) == 10:
                raise asyncio.CancelledError
            await asyncio.sleep(0)

        client = TelemetryClient(POOL, lambda m: None, lambda s: None,
                                 f"127.0.0.1:{port}", sleep=sleep)
        try:
            await client.run()
        except asyncio.CancelledError:
            pass
        await live["server"].stop(None)
        return delays
    delays = asyncio.run(main())
    assert delays[:8] == [0.5, 1, 2, 4, 8, 10, 10, 10]
    # the server came up: each stream yields a frame, so the delay resets
    assert delays[8:] == [0.5, 0.5]


def test_passphrase_sent_and_auth_failure_waits_for_new_passphrase():
    async def main():
        attempts, frames, states = [], [], []
        async def script(request, context):
            auth = dict(context.invocation_metadata()).get("authorization")
            attempts.append(auth)
            if auth != "Bearer correct-test-passphrase":
                await context.abort(grpc.StatusCode.UNAUTHENTICATED, "wrong passphrase")
            yield frame()
            await asyncio.sleep(10)
        server, port = await start_server(script)
        client = TelemetryClient(POOL, frames.append, states.append, f"127.0.0.1:{port}",
                                 passphrase="incorrect-test-passphrase")
        task = asyncio.create_task(client.run())
        try:
            await until(lambda: states and states[-1] == "auth_required")
            await asyncio.sleep(0.7)
            assert attempts == ["Bearer incorrect-test-passphrase"]
            client.set_passphrase("correct-test-passphrase")
            await until(lambda: len(frames) == 1)
            assert attempts[-1] == "Bearer correct-test-passphrase"
            assert states[-1] == "live"
        finally:
            await client.stop()
            await server.stop(None)
    asyncio.run(main())


def test_repeated_sequence_becomes_stale_then_recovers_on_a_new_frame():
    from phase_a_schema import make_pool, frame as make_frame

    async def main():
        pool = make_pool()
        response = message_class(pool, "sc.game.telemetry.v1.TelemetryStreamResponse")
        resume = asyncio.Event()
        async def script(request, context):
            while not resume.is_set():
                yield make_frame(pool, {"header": {"sequence": 7}})
                await asyncio.sleep(0.01)
            yield make_frame(pool, {"header": {"sequence": 8}})
            await asyncio.sleep(10)
        server, port = await start_server(script, response_type=response)
        frames, states = [], []
        client = TelemetryClient(pool, frames.append, states.append, f"127.0.0.1:{port}", stale_after=0.1)
        task = asyncio.create_task(client.run())
        try:
            await until(lambda: states[-2:] == ["live", "waiting"])
            assert len(frames) == 1
            resume.set()
            await until(lambda: len(frames) == 2)
            assert states[-1] == "live"
        finally:
            await client.stop()
            await server.stop(None)
    asyncio.run(main())


def test_updating_passphrase_reconnects_an_active_stream():
    async def main():
        attempts, frames = [], []
        async def script(request, context):
            attempts.append(dict(context.invocation_metadata()).get("authorization"))
            yield frame()
            await asyncio.sleep(10)
        server, port = await start_server(script)
        client = TelemetryClient(POOL, frames.append, lambda _: None, f"127.0.0.1:{port}", passphrase="first")
        task = asyncio.create_task(client.run())
        try:
            await until(lambda: len(frames) == 1)
            client.set_passphrase("second")
            await until(lambda: len(frames) == 2)
            assert attempts == ["Bearer first", "Bearer second"]
        finally:
            await client.stop()
            await server.stop(None)
    asyncio.run(main())


def test_retry_now_cuts_the_backoff_short_and_wakes_auth_wait():
    async def main():
        stops = []

        async def sleep(d):
            stops.append(d)
            await asyncio.sleep(30)                   # a long backoff

        client = TelemetryClient(POOL, lambda m: None, lambda s: None, "127.0.0.1:1", sleep=sleep)
        task = asyncio.create_task(client.run())

        async def backoffs(count):                    # Windows takes about 2 s to refuse a connection
            async with asyncio.timeout(10):
                while len(stops) < count:
                    await asyncio.sleep(0.01)

        await backoffs(1)                             # sleeping in its backoff
        client.retry_now()
        await backoffs(2)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return stops
    stops = asyncio.run(main())
    assert len(stops) >= 2                            # it retried at once, did not wait 30 s
