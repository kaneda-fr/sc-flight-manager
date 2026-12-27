"""WP22: the route recalculates itself and is published as `haul_route`."""
import asyncio
import copy

from scfm.auto_route import AutoRoute, route_key
from scfm.haul_route import RouteUnavailable, plan_haul_route
from scfm.ui.server import StatusHub
from tests.test_haul_route import line, load, pickup, snapshot, with_capacity

DEBOUNCE, RETRY = 0.01, 0.1


def state(origin="Alpha", scu=40, capacity=100, destination=None):
    out = with_capacity(snapshot(origin, [pickup("p", "Bravo"), load("d", "Charlie", scu, "p")]), capacity)
    out["quantum"] = {"status": "live", "state": "ALIGNING" if destination else "IDLE",
                      "destination": destination}
    return out


class Planner:
    def __init__(self):
        self.calls, self.fail = [], None
        self.distances = line(["Alpha", "Bravo", "Charlie"])

    async def __call__(self, snap, trail):
        self.calls.append(copy.deepcopy(snap))
        if self.fail:
            raise RouteUnavailable(self.fail)
        return await plan_haul_route(snap, self.distances, trail=trail)


def drive(scenario, debounce=DEBOUNCE):
    async def go():
        hub, planner = StatusHub(), Planner()
        task = asyncio.create_task(AutoRoute(hub, planner, debounce=debounce, retry=RETRY).run())

        def answered(until):
            """The route is the answer to what the hub shows now, not the previous one."""
            block, key = hub.snapshot().get("haul_route") or {}, route_key(hub.snapshot())
            if until is not None:
                return block.get("status") == until
            return (block.get("status") == "none" if key is None
                    else block.get("key") == key and block["status"] != "calculating")

        async def publish(snap=None, wait=0.05, until=None):
            """Publish, give it `wait` s, then as long as a slow machine needs to answer."""
            if snap is not None:
                hub.publish(**snap)
            await asyncio.sleep(wait)
            async with asyncio.timeout(10):
                while wait and not answered(until):
                    await asyncio.sleep(0.005)
            return hub.snapshot()["haul_route"]

        try:
            await scenario(publish, planner)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(go())


def test_nothing_to_carry_is_none():
    async def scenario(publish, planner):
        assert (await publish())["status"] == "none"
        done = state()
        for leg in done["missions"]["active"][0]["legs"]:
            leg["done"] = True
        assert (await publish(done))["status"] == "none"
        assert planner.calls == []
    drive(scenario)


def test_recalculates_on_a_contract_or_destination_change_not_on_a_move():
    async def scenario(publish, planner):
        first = await publish(state())
        assert first["status"] == "ok" and len(planner.calls) == 1
        assert [s["load_after_scu"] for s in first["route"]["stops"]] == [40, 0]
        assert (await publish(state(origin="Bravo")))["key"] == first["key"]
        assert len(planner.calls) == 1
        changed = await publish(state(origin="Bravo", scu=41))
        assert changed["key"] != first["key"] and len(planner.calls) == 2
        await publish(state(origin="Bravo", scu=41, destination="Charlie"))
        assert len(planner.calls) == 3
        await publish(state(origin="Bravo", scu=41, capacity=90, destination="Charlie"))
        assert len(planner.calls) == 4
    drive(scenario)


def test_quick_changes_are_one_calculation():
    async def scenario(publish, planner):
        for scu in (10, 20, 30):
            await publish(state(scu=scu), wait=0)
        assert (await publish())["status"] == "ok"
        assert [c["missions"]["active"][0]["legs"][1]["scu_total"] for c in planner.calls] == [30]
    drive(scenario, debounce=0.2)                    # longer than a slow machine's pauses


def test_over_capacity_and_unavailable_are_published():
    async def scenario(publish, planner):
        over = await publish(state(scu=130))
        assert (over["status"], over["capacity_scu"], over["needed_scu"]) == ("over_capacity", 100, 130)
        planner.fail = "UEX is down."
        down = await publish(state(scu=50))
        assert (down["status"], down["message"]) == ("unavailable", "UEX is down.")
        assert "needed_scu" not in down and "route" not in down
        planner.fail = None
        assert (await publish(until="ok"))["status"] == "ok"              # retried on its own
        calls = len(planner.calls)
        await publish(wait=RETRY * 2)
        assert len(planner.calls) == calls                                 # no retry once it worked
    drive(scenario)


def test_the_last_station_seen_is_the_origin_in_deep_space():
    async def scenario(publish, planner):
        await publish(state())
        assert (await publish(state(origin="Deep Space", scu=41)))["status"] == "ok"
    drive(scenario)


def test_an_unexpected_failure_is_unavailable_not_a_dead_service():
    async def scenario(publish, planner):
        planner.distances = None
        assert (await publish(state()))["status"] == "unavailable"
        planner.distances = line(["Alpha", "Bravo", "Charlie"])
        assert (await publish(state(scu=42)))["status"] == "ok"
    drive(scenario)
