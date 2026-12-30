"""WP46: the stops of the tracked mission and of those sharing a place with it, in one order."""
import asyncio
import contextlib

from scfm.haul_route import RouteUnavailable
from scfm.mission_route import MissionRoute, plan
from scfm.ui.server import StatusHub

NONE = {"pickup": [], "dropoff": []}


def parcel(src, dst, picked=False, dropped=False, name="Food"):
    return {"name": name, "count": 1, "from": src, "to": dst, "picked": picked, "dropped": dropped}


def row(mid, *parcels, tracked=False, linked=True, legs=()):
    return {"id": mid, "title": mid, "tracked": tracked, "parcels": list(parcels), "legs": list(legs),
            "shared": {**NONE, "dropoff": ["X"]} if linked and not tracked else NONE}


def leg(action, place, goods=None, done=False):
    return {"action": action, "place": place, "goods": goods, "done": done}


class Uex:
    """Stations on a line; the distance is the difference of their positions."""
    def __init__(self, fail=False, **at):
        self.at, self.fail, self.asked = list(at.items()), fail, 0

    @contextlib.asynccontextmanager
    async def session(self, timeout=6):
        yield self

    async def terminals(self):
        if self.fail:
            raise RouteUnavailable("down")
        return [{"id": i, "is_available_live": 1, "type": "item", "space_station_name": name, "star_system_name": "Nyx",
                 "orbit_name": name} for i, (name, _) in enumerate(self.at, 1)]

    async def distance(self, a, b):
        self.asked += 1
        return abs(self.at[a - 1][1] - self.at[b - 1][1])


def solve(rows, here=(), uex=None, trail=()):
    return asyncio.run(plan(rows, list(here), list(trail), uex))


def numbers(route):
    return {mid: m["n"] for mid, m in route["missions"].items()}


def test_the_other_mission_comes_first_when_its_pickup_is_on_the_way():
    rows = [row("now", parcel("A", "C", picked=True), tracked=True), row("other", parcel("B", "C"))]
    route = solve(rows, ["Nyx", "A"], Uex(A=0, B=5, C=10))
    assert route["stops"] == ["B", "C"] and not route["approx"]
    assert numbers(route) == {"now": 2, "other": 1}
    assert route["missions"]["other"] == {"n": 1, "next": "Collect Food from B", "parcels": [{"from": 1, "to": 2}]}
    assert route["missions"]["now"]["parcels"] == [{"from": None, "to": 2}]


def test_a_pickup_always_comes_before_its_drop_off():
    rows = [row("now", parcel("A", "C", picked=True), tracked=True), row("other", parcel("C", "B"), parcel("D", "C"))]
    route = solve(rows, ["B"], Uex(B=0, C=1, D=2))
    stops = route["stops"]
    for p, got in zip(rows[1]["parcels"], route["missions"]["other"]["parcels"], strict=True):
        assert got["from"] < got["to"] and stops[got["from"] - 1] == p["from"] and stops[got["to"] - 1] == p["to"]


def test_a_stop_where_the_player_is_comes_first():
    rows = [row("now", parcel("A", "C"), tracked=True), row("other", parcel("A", "B"))]
    route = solve(rows, ["Nyx", "A"], Uex(A=0, B=5, C=9))
    assert route["stops"] == ["A", "B", "C"] and numbers(route) == {"now": 1, "other": 1}


def test_away_from_a_station_the_route_starts_from_the_last_one():
    rows = [row("now", parcel("X", "A", picked=True), tracked=True), row("other", parcel("X", "C", picked=True))]
    uex = Uex(A=0, B=8, C=9)
    assert solve(rows, ["Nyx"], uex, trail=["B", "Nyx"])["stops"] == ["C", "A"]


def test_without_distances_the_order_has_the_fewest_stops_and_says_so():
    rows = [row("now", parcel("A", "C", picked=True), tracked=True), row("other", parcel("B", "C"))]
    for uex in (None, Uex(fail=True), Uex(A=0, C=3)):         # off, down, a place it does not know
        route = solve(rows, ["A"], uex)
        assert route["approx"] and route["stops"] == ["B", "C"]


def test_a_place_the_game_did_not_write_gets_no_number_nor_what_depends_on_it():
    rows = [row("now", parcel("A", "C"), tracked=True), row("other", parcel(None, "C"), parcel("A", None))]
    route = solve(rows, ["A"], Uex(A=0, C=3))
    assert route["approx"] and route["missions"]["other"]["parcels"] == [{"from": None, "to": None}, {"from": 1, "to": None}]


def test_without_items_the_objectives_are_used():
    legs = [leg("pickup", "B", "Tin"), leg("pickup", "A", "Gold", done=True), leg("dropoff", "C", "Gold"),
            leg("dropoff", "D", "Tin"), leg(None, None)]
    rows = [row("now", parcel("A", "C", picked=True), tracked=True), row("other", legs=legs)]
    route = solve(rows, ["C"], Uex(C=0, D=1, B=2))
    assert route["stops"] == ["C", "B", "D"] and route["missions"]["other"]["n"] == 1


def test_nothing_is_ordered_without_a_mission_in_common():
    now, alone = row("now", parcel("A", "C"), tracked=True), row("alone", parcel("A", "C"), linked=False)
    assert solve([now, alone]) is None and solve([alone]) is None and solve([]) is None
    many = [row(f"m{i}", parcel(f"P{i}", f"Q{i}")) for i in range(6)]
    assert solve([now, *many]) is None                      # too many places


def test_it_follows_the_missions_and_the_place_on_the_hub():
    async def go():
        hub, uex = StatusHub(), Uex(A=0, B=5, C=10)
        uex.enabled = True
        task = asyncio.create_task(MissionRoute(hub, uex, debounce=0).run())

        async def publish(**parts):
            hub.publish(**parts)
            await asyncio.sleep(.05)
            return hub.snapshot()["mission_route"]

        place = {"status": "live", "values": {"location_hierarchy": ["Nyx", "A"]}}
        rows = [row("now", parcel("A", "C", picked=True), tracked=True), row("other", parcel("B", "C"))]
        assert (await publish(link="live", cockpit=place, open_missions=rows))["stops"] == ["B", "C"]
        asked = uex.asked
        await publish(quantum={"state": "IDLE"})
        assert uex.asked == asked                           # nothing changed: nothing asked
        rows = [rows[0], row("other", parcel("B", "C", picked=True))]
        assert (await publish(open_missions=rows))["stops"] == ["C"]
        assert await publish(open_missions=rows[:1]) is None
        assert (await publish(open_missions=rows, uex={"enabled": False}))["approx"]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(go())


def test_two_parts_of_one_hub_are_one_stop():
    rows = [row("a", parcel("P", "Site Core", picked=True), tracked=True), row("b", parcel("P", "Site Store", picked=True))]
    assert len(solve(rows)["stops"]) == 2
    assert asyncio.run(plan(rows, [], [], None, {"Site Store": "Site Core"}))["stops"] == ["Site Core"]
