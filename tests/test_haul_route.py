import asyncio

import pytest

from scfm.haul_route import OverCapacity, RouteUnavailable, location_services, plan_haul_route


class Distances:
    def __init__(self, names, matrix, *, catalogs=None, locations=None):
        self.names = {name.casefold(): index for index, name in enumerate(names, 1)}
        self.matrix = matrix
        self.catalogs = catalogs or {}
        self.locations_by_name = locations or {}
        self.requests = []
        self.catalog_requests = []

    async def terminals(self):
        return [
            {"id": identity, "type": "commodity", "is_available_live": 1,
             **self.locations_by_name.get(name, {
                 "space_station_name": name.title(), "id_space_station": identity,
                 "star_system_name": "Stanton",
             })}
            for name, identity in self.names.items()
        ]

    async def distance(self, origin, destination):
        self.requests.append((origin, destination))
        return self.matrix[origin, destination]

    async def locations(self, endpoint):
        self.catalog_requests.append(endpoint)
        return self.catalogs.get(endpoint, [])


def snapshot(origin, *contracts):
    return {
        "link": "live",
        "cockpit": {"status": "live", "values": {"location_hierarchy": ["Stanton", origin]}},
        "missions": {"status": "ok", "active": [
            {"id": str(index), "kind": "cargo", "legs": legs}
            for index, legs in enumerate(contracts)
        ]},
    }


def pickup(key, place, done=False):
    return {"id": key, "action": "pickup", "place": place, "done": done}


def delivery(key, place, source=None):
    return {"id": key, "action": "dropoff", "place": place, "from_pickup": source, "done": False}


def test_distance_optimum_respects_pickup_order_and_can_revisit_a_stop():
    places = ["Alpha", "Bravo", "Charlie"]
    distances = Distances(places, {
        (1, 2): 10, (1, 3): 1, (2, 1): 1, (2, 3): 1, (3, 1): 1, (3, 2): 1,
    })
    state = snapshot("Alpha",
                     [pickup("p", "Bravo"), delivery("d", "Charlie", "p")],
                     [pickup("p", "Charlie"), delivery("d", "Alpha", "p")])
    plan = asyncio.run(plan_haul_route(state, distances))
    assert plan["distance_gm"] == 4
    visits = [(stop["place"], stop["pickups"], stop["deliveries"]) for stop in plan["stops"]]
    assert visits == [("Charlie", 1, 0), ("Bravo", 1, 0), ("Charlie", 0, 1), ("Alpha", 0, 1)]
    assert [stop["leg_distance_gm"] for stop in plan["stops"]] == [1, 1, 1, 1]
    # the page sums the legs still to fly, so they must add up to the total
    assert sum(stop["leg_distance_gm"] for stop in plan["stops"]) == plan["distance_gm"]


def test_merges_eligible_work_at_current_stop_and_excludes_completed_pickup():
    distances = Distances(["Alpha", "Bravo"], {(1, 2): 4, (2, 1): 6})
    state = snapshot("Alpha",
                     [pickup("past", "Unlisted", done=True), delivery("d", "Alpha", "past")],
                     [pickup("p", "ALPHA"), delivery("d", "Bravo", "p")])
    plan = asyncio.run(plan_haul_route(state, distances))
    assert plan["distance_gm"] == 4
    first, second = plan["stops"]
    assert (first["place"], first["pickups"], first["deliveries"]) == ("Alpha", 1, 1)
    assert (second["place"], second["pickups"], second["deliveries"]) == ("Bravo", 0, 1)
    assert (first["flight_time_seconds"], first["flight_time_source"]) == (0, "here")
    assert (second["flight_time_seconds"], second["flight_time_source"]) == (67, "reference")


def test_flight_time_uses_quantum_eta_for_matching_first_flight_only():
    distances = Distances(["Alpha", "Bravo", "Charlie"], {
        (1, 2): 8, (1, 3): 3, (2, 3): 4, (3, 2): 5,
    })
    state = snapshot("Alpha", [pickup("p", "Bravo"), delivery("d", "Charlie", "p")])
    state["quantum"] = {"status": "live", "state": "TRAVELING", "destination": "BRAVO", "eta_seconds": 44.1}
    first, second = asyncio.run(plan_haul_route(state, distances))["stops"]
    assert (first["flight_time_seconds"], first["flight_time_source"]) == (45, "live")
    assert (second["flight_time_seconds"], second["flight_time_source"]) == (67, "reference")
    state["quantum"]["destination"] = "Charlie"
    first, second = asyncio.run(plan_haul_route(state, distances))["stops"]
    assert (first["flight_time_seconds"], second["flight_time_seconds"]) == (134, 67)


def test_services_use_the_actual_location_and_keep_ambiguous_flags_unknown():
    distances = Distances(
        ["Alpha", "Bravo", "Charlie"], {(1, 2): 8, (1, 3): 3, (2, 3): 4, (3, 2): 5},
        locations={
            "bravo": {"outpost_name": "Bravo", "id_outpost": 4, "id_city": 7, "star_system_name": "Stanton"},
            "charlie": {"space_station_name": "Charlie", "id_space_station": 9, "star_system_name": "Pyro"},
        },
        catalogs={
            "outposts": [{"id": 4, "is_available_live": 1, "has_refuel": 0, "has_repair": 0,
                          "has_freight_elevator": 1, "has_loading_dock": 0, "has_docking_port": 1}],
            "space_stations": [{"id": 9, "is_available_live": 1, "has_refuel": 1,
                                "has_freight_elevator": 1, "has_loading_dock": 1}],
        },
    )
    state = snapshot("Alpha", [pickup("p", "Bravo"), delivery("d", "Charlie", "p")])
    outpost, station = asyncio.run(plan_haul_route(state, distances))["stops"]
    assert set(distances.catalog_requests) == {"outposts", "space_stations"}
    assert outpost["services"] == {"flight": False, "hangar_cargo": None, "external_cargo": False}
    assert station["services"] == {"flight": True, "hangar_cargo": True, "external_cargo": True}
    assert (station["flight_time_seconds"], station["flight_time_source"]) == (None, "unavailable")


def test_missing_services_do_not_block_a_route():
    distances = Distances(["Alpha", "Bravo"], {(1, 2): 4})
    route = asyncio.run(plan_haul_route(snapshot("Alpha", [pickup("p", "Bravo")]), distances))
    assert route["stops"][0]["services"] == {"flight": None, "hangar_cargo": None, "external_cargo": None}


def test_positive_cargo_terminal_data_fills_gaps_in_the_station_catalog():
    distances = Distances(
        ["Alpha", "Bravo"], {(1, 2): 4},
        locations={"bravo": {"space_station_name": "Bravo", "id_space_station": 2,
                             "star_system_name": "Stanton", "has_freight_elevator": 1,
                             "has_loading_dock": 1}},
        catalogs={"space_stations": [{"id": 2, "is_available_live": 1,
                                     "has_freight_elevator": 0, "has_loading_dock": 0}]},
    )
    route = asyncio.run(plan_haul_route(snapshot("Alpha", [pickup("p", "Bravo")]), distances))
    assert route["stops"][0]["services"] == {"flight": None, "hangar_cargo": True, "external_cargo": True}


@pytest.mark.parametrize("legs, message", [
    ([pickup("p", None), delivery("d", "Bravo", "p")], "unknown station"),
    ([pickup("p", "Alpha"), pickup("q", "Bravo"), delivery("d", "Bravo")], "pickup for a delivery"),
    ([pickup("p", "Far Away"), delivery("d", "Bravo", "p")], "No terminal match"),
])
def test_incomplete_cargo_is_not_turned_into_an_itinerary(legs, message):
    distances = Distances(["Alpha", "Bravo"], {})
    with pytest.raises(RouteUnavailable, match=message):
        asyncio.run(plan_haul_route(snapshot("Alpha", legs), distances))
    assert distances.requests == []


# ---- services of the current location (top rail) ----

def here(*hierarchy, link="live"):
    return {"link": link, "cockpit": {"status": "live",
                                      "values": {"location_hierarchy": list(hierarchy)}}}


def bravo_station(**flags):
    return Distances(["Bravo"], {}, catalogs={"space_stations": [
        {"id": 1, "is_available_live": 1, "has_refuel": 1, "has_repair": 0, **flags}]})


def test_current_location_services_come_from_the_deepest_known_place():
    distances = bravo_station(has_freight_elevator=1, has_loading_dock=0)
    assert asyncio.run(location_services(here("Stanton", "Bravo", "Admin Office"), distances)) == {
        "place": "Bravo", "flight": True, "hangar_cargo": True, "external_cargo": False}


@pytest.mark.parametrize("state", [
    here("Stanton", "Nowhere"), here(), here("Bravo", link="waiting"), {},
])
def test_no_services_away_from_a_known_station(state):
    assert asyncio.run(location_services(state, bravo_station())) is None


def test_an_unreadable_service_catalog_gives_nothing_rather_than_unknowns():
    with pytest.raises(RouteUnavailable):
        asyncio.run(location_services(here("Bravo"), Distances(["Bravo"], {})))


# ---- WP22: cargo amounts and capacity ----

def load(key, place, scu, source=None, done=False, total_done=0):
    return {"id": key, "action": "dropoff", "place": place, "from_pickup": source, "done": done,
            "scu_total": scu, "scu_done": total_done if scu is not None else None}


def with_capacity(state, capacity):
    state["missions"]["capacity"] = {"capacity_scu": capacity}
    return state


def line(places):
    """Terminals one unit apart on a line."""
    ids = range(1, len(places) + 1)
    return Distances(places, {(a, b): abs(a - b) for a in ids for b in ids if a != b})


def visits(plan):
    return [(s["place"], s["pickups"], s["deliveries"], s["load_after_scu"]) for s in plan["stops"]]


def test_unloads_before_loading_at_the_same_stop():
    # 60 aboard fills most of the hold: the 80 picked up at Bravo only fits once the 60 is off
    state = with_capacity(snapshot("Alpha", [load("a", "Bravo", 60)],
                                   [pickup("p", "Bravo"), load("d", "Charlie", 80, "p")]), 100)
    plan = asyncio.run(plan_haul_route(state, line(["Alpha", "Bravo", "Charlie"])))
    assert visits(plan) == [("Bravo", 1, 1, 80), ("Charlie", 0, 1, 0)]
    assert (plan["start_load_scu"], plan["peak_scu"], plan["capacity_scu"]) == (60, 80, 100)
    assert plan["approx"] is False


def test_a_pickup_waits_until_room_is_freed():
    state = with_capacity(snapshot("Alpha", [load("a", "Charlie", 60)],
                                   [pickup("p", "Bravo"), load("d", "Charlie", 80, "p")]), 100)
    plan = asyncio.run(plan_haul_route(state, line(["Alpha", "Bravo", "Charlie"])))
    assert visits(plan) == [("Charlie", 0, 1, 0), ("Bravo", 1, 0, 80), ("Charlie", 0, 1, 0)]
    assert plan["distance_gm"] == 4


def test_no_capacity_means_no_constraint():
    state = snapshot("Alpha", [load("a", "Charlie", 60)],
                     [pickup("p", "Bravo"), load("d", "Charlie", 80, "p")])
    plan = asyncio.run(plan_haul_route(state, line(["Alpha", "Bravo", "Charlie"])))
    assert visits(plan) == [("Bravo", 1, 0, 140), ("Charlie", 0, 2, 0)]
    assert (plan["capacity_scu"], plan["peak_scu"]) == (None, 140)


@pytest.mark.parametrize("contracts, needed, start", [
    ([[pickup("p", "Bravo"), load("d", "Charlie", 120, "p")]], 120, 0),     # one pickup too big
    ([[load("a", "Bravo", 130)]], 130, 130),                                 # already aboard
])
def test_over_capacity_reports_the_peak_of_the_unconstrained_order(contracts, needed, start):
    state = with_capacity(snapshot("Alpha", *contracts), 100)
    with pytest.raises(OverCapacity) as caught:
        asyncio.run(plan_haul_route(state, line(["Alpha", "Bravo", "Charlie"])))
    assert (caught.value.capacity_scu, caught.value.needed_scu) == (100, needed)
    assert isinstance(caught.value, RouteUnavailable)


def test_each_stop_says_what_is_aboard_for_which_contract():
    first = [pickup("p", "Alpha"), {**load("d", "Charlie", 30, "p", total_done=10), "color": 0}]
    second = [pickup("past", "Alpha", done=True), {**load("a", "Bravo", 5, "past"), "color": 1}, pickup("q", "Bravo"), {**load("e", "Charlie", 7, "q"), "color": 1}]
    plan = asyncio.run(plan_haul_route(with_capacity(snapshot("Alpha", first, second), 100),
                                       line(["Alpha", "Bravo", "Charlie"])))
    assert plan["start_load_scu"] == 5
    assert [(s["place"], s["load_after_scu"], s["load_by_contract"]) for s in plan["stops"]] == [
        ("Alpha", 25, [{"mission_id": "0", "color": 0, "scu": 20}, {"mission_id": "1", "color": 1, "scu": 5}]),
        ("Bravo", 27, [{"mission_id": "0", "color": 0, "scu": 20}, {"mission_id": "1", "color": 1, "scu": 7}]),
        ("Charlie", 0, []),
    ]


def test_an_unknown_amount_makes_the_route_approximate():
    state = with_capacity(snapshot("Alpha", [pickup("p", "Bravo"), load("d", "Charlie", None, "p")]), 100)
    plan = asyncio.run(plan_haul_route(state, line(["Alpha", "Bravo", "Charlie"])))
    assert plan["approx"] is True and plan["peak_scu"] == 0


def test_away_from_any_station_the_route_starts_at_the_last_one_seen():
    state = snapshot("Deep Space", [pickup("p", "Alpha"), load("d", "Bravo", 1, "p")])
    distances = line(["Alpha", "Bravo"])
    with pytest.raises(RouteUnavailable, match="current location"):
        asyncio.run(plan_haul_route(state, distances))
    first, _ = asyncio.run(plan_haul_route(state, distances, trail=["Alpha"]))["stops"]
    # not "here": the pilot has left that station
    assert (first["flight_time_seconds"], first["flight_time_source"]) == (None, "unavailable")


@pytest.mark.parametrize("capacity", [100, 150, None])
def test_no_stop_loads_more_than_the_room_left_after_unloading(capacity):
    # a game bug: containers called up to the freight elevator cannot be sent back
    state = with_capacity(snapshot("Alpha", [load("a", "Bravo", 60)],
                                   [pickup("p", "Alpha"), load("d", "Charlie", 30, "p")],
                                   [pickup("q", "Bravo"), load("e", "Charlie", 80, "q")],
                                   [pickup("r", "Charlie"), load("f", "Alpha", 90, "r")]), capacity)
    plan = asyncio.run(plan_haul_route(state, line(["Alpha", "Bravo", "Charlie"])))
    assert sum(s["load_scu"] for s in plan["stops"]) == 200
    for stop in plan["stops"]:
        if capacity is None:
            assert stop["free_before_load_scu"] is None
        else:
            assert stop["load_scu"] <= stop["free_before_load_scu"] <= capacity
    if capacity == 100:          # 60 aboard: 40 free at the start, all of it free again after Bravo
        first = plan["stops"][0]
        assert (first["place"], first["free_before_load_scu"], first["load_scu"]) == ("Alpha", 40, 30)


def test_bar_segments_are_in_the_order_the_contracts_are_unloaded():
    # contract 0 goes to the far end, contract 1 comes off first: it is listed first
    state = snapshot("Alpha", [load("a", "Charlie", 10)], [load("b", "Bravo", 20)])
    plan = asyncio.run(plan_haul_route(state, line(["Alpha", "Bravo", "Charlie"])))
    assert [s["place"] for s in plan["stops"]] == ["Bravo", "Charlie"]
    state = snapshot("Alpha", [load("a", "Charlie", 10)], [load("b", "Bravo", 20)],
                     [pickup("p", "Alpha"), load("c", "Bravo", 5, "p")])
    first = asyncio.run(plan_haul_route(state, line(["Alpha", "Bravo", "Charlie"])))["stops"][0]
    assert [e["mission_id"] for e in first["load_by_contract"]] == ["1", "2", "0"]


def _orbit(name, identity, orbit):
    return {"space_station_name": name, "id_space_station": identity,
            "star_system_name": "Stanton", "orbit_name": orbit}


def test_missing_distance_in_the_same_orbit_uses_a_minimum_with_margin():
    # UEX has no distance between a station and the city under it (e.g. Lorville / Everus Harbor)
    from scfm.haul_route import SAME_ORBIT_GM, SAME_ORBIT_SECONDS
    names = ["Alpha", "Bravo"]
    distances = Distances(names, {(1, 2): None, (2, 1): None}, locations={
        "alpha": _orbit("Alpha", 1, "Hurston"), "bravo": _orbit("Bravo", 2, "Hurston")})
    plan = asyncio.run(plan_haul_route(snapshot("Alpha", [pickup("p", "Alpha"), delivery("d", "Bravo", "p")]),
                                       distances))
    leg = plan["stops"][-1]
    assert leg["place"] == "Bravo" and leg["leg_distance_gm"] == SAME_ORBIT_GM
    assert (leg["flight_time_seconds"], leg["flight_time_source"]) == (SAME_ORBIT_SECONDS, "estimate")


def test_missing_distance_between_orbits_still_has_no_route():
    names = ["Alpha", "Bravo"]
    distances = Distances(names, {(1, 2): None, (2, 1): None}, locations={
        "alpha": _orbit("Alpha", 1, "Hurston"), "bravo": _orbit("Bravo", 2, "ArcCorp")})
    with pytest.raises(RouteUnavailable, match="Distance estimates are missing"):
        asyncio.run(plan_haul_route(snapshot("Alpha", [pickup("p", "Alpha"), delivery("d", "Bravo", "p")]),
                                    distances))


def test_deliveries_without_a_source_come_from_the_only_pickup():
    """A bulk contract between two systems says nothing of its pickup (2026-12-30)."""
    distances = Distances(["Alpha", "Bravo", "Charlie"], {(1, 2): 4, (1, 3): 1, (2, 3): 5, (3, 2): 5})
    drops = [{**delivery(f"d{n}", "Charlie"), "scu_total": scu, "scu_done": 0} for n, scu in enumerate((32, 8))]
    plan = asyncio.run(plan_haul_route(snapshot("Alpha", [pickup("p", "Bravo"), *drops]), distances))
    assert [(s["place"], s["pickups"], s["deliveries"], s["load_scu"]) for s in plan["stops"]] == [("Bravo", 1, 0, 40), ("Charlie", 0, 2, 0)]
    assert plan["approx"] is False
    two = snapshot("Alpha", [pickup("p", "Bravo"), pickup("q", "Alpha"), *drops])
    with pytest.raises(RouteUnavailable, match="pickup for a delivery"):
        asyncio.run(plan_haul_route(two, distances))


def test_a_gateway_has_its_system_in_uex():
    """The game says "Pyro Gateway"; UEX has one in each system: "Pyro Gateway (Nyx)"."""
    distances = Distances(["Pyro Gateway (Stanton)", "Pyro Gateway (Nyx)", "Ruin Station"], {(2, 3): 86})
    state = snapshot("Pyro Gateway", [pickup("p", "Ruin Station")])
    state["cockpit"]["values"]["location_hierarchy"] = ["Nyx System", "Nyx", "Pyro Gateway"]
    plan = asyncio.run(plan_haul_route(state, distances))
    assert [(s["place"], s["leg_distance_gm"]) for s in plan["stops"]] == [("Ruin Station", 86)]


# ---- jump gates between two star systems (user, 2026-12-30) ----

def in_systems(**systems):
    """Stations of several systems: name=system, "_" for a space; every distance is 1."""
    names = [name.replace("_", " ") for name in systems]
    places = {name: {"space_station_name": name if "Gateway" not in name else f"{name.rsplit(' ', 1)[0]} ({system})",
                     "id_space_station": i, "star_system_name": system}
              for i, (name, system) in enumerate(zip(names, systems.values(), strict=True), 1)}
    ids = range(1, len(names) + 1)
    return Distances(names, {(a, b): 1 for a in ids for b in ids if a != b}, locations=places)


def jumps(origin, *legs, **systems):
    source = in_systems(**systems)
    source.names = {name: i for i, name in enumerate((n.replace("_", " ") for n in systems), 1)}
    state = snapshot(origin, list(legs))
    state["cockpit"]["values"]["location_hierarchy"][0] = systems[origin.replace(" ", "_")] + " System"
    return {stop["place"]: stop["jumps"] for stop in asyncio.run(plan_haul_route(state, source))["stops"]}


def test_a_stop_in_another_system_says_the_gates_of_the_way():
    got = jumps("Alpha", pickup("p", "Bravo"), delivery("d", "Charlie", "p"),
                Alpha="Nyx", Bravo="Pyro", Charlie="Stanton",
                Pyro_Gateway_1="Nyx", Nyx_Gateway_2="Pyro", Stanton_Gateway_3="Pyro", Pyro_Gateway_4="Stanton")
    assert got == {"Bravo": [{"gate": "Pyro Gateway", "exit": "Nyx Gateway", "system": "Pyro"}],
                   "Charlie": [{"gate": "Stanton Gateway", "exit": "Pyro Gateway", "system": "Stanton"}]}


def test_the_way_crosses_a_system_when_no_gate_goes_straight_there():
    got = jumps("Alpha", pickup("p", "Alpha"), delivery("d", "Charlie", "p"),
                Alpha="Nyx", Charlie="Stanton",
                Pyro_Gateway_1="Nyx", Nyx_Gateway_2="Pyro", Stanton_Gateway_3="Pyro", Pyro_Gateway_4="Stanton")
    assert got["Alpha"] == [] and [j["system"] for j in got["Charlie"]] == ["Pyro", "Stanton"]


def test_no_gate_in_the_same_system_nor_without_a_known_way():
    assert jumps("Alpha", pickup("p", "Bravo"), Alpha="Pyro", Bravo="Pyro") == {"Bravo": []}
    # a gate with nothing on the other side (Terra) is no way
    assert jumps("Alpha", pickup("p", "Bravo"), Alpha="Stanton", Bravo="Terra", Terra_Gateway_1="Stanton") == {"Bravo": []}
