import asyncio

import pytest

from scfm.haul_route import RouteUnavailable, plan_haul_route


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
    ([pickup("p", "Alpha"), delivery("d", "Bravo")], "pickup for a delivery"),
    ([pickup("p", "Far Away"), delivery("d", "Bravo", "p")], "No terminal match"),
])
def test_incomplete_cargo_is_not_turned_into_an_itinerary(legs, message):
    distances = Distances(["Alpha", "Bravo"], {})
    with pytest.raises(RouteUnavailable, match=message):
        asyncio.run(plan_haul_route(snapshot("Alpha", legs), distances))
    assert distances.requests == []
