"""The place of each stop as the game gives it (words, position), and where two missions meet. Shaped like the
user's couriers of 2026-12-30, with made-up names, ids and positions."""
from gamelog_fixtures import *  # noqa: F403
from test_mission_book import FOOD, M3, item, log, see, talk, tracked_as

from scfm.gamelog.tracker import SPOT_M
from scfm.mission_book import MissionBook

PLANET, SITE = "700", "701"


def spot(sec, mid, oid, x, y=0.0, zone=PLANET, definition=DEF1):
    return marker(sec, mid, oid, gen="ACME_CareerBoard", contract="Courier", definition=definition) + \
        f", zoneHostId [{zone}], position [x: {x:.6f}, y: {y:.6f}, z: -84.500000] [Team_MissionFeatures][Missions]"


def finished(sec, mid, oid, text):
    """The game breaks this one in two lines."""
    return [t(sec) + f'[Notice] <SHUDEvent_OnNotification> Added notification "Objective Complete: {text}',
            t(sec) + f' : " [88] to queue. New queue size: 1, MissionId: [{mid}], ObjectiveId: [{oid}] [Team_X]']


def job(mid, title, n, up, down, sec=1, **more):
    """One parcel, its two ends given by their position only."""
    return [spot(sec, mid, f"pickup_{n}_0", up, **more), spot(sec, mid, f"dropoff_{n}_0", down, **more), accepted(sec, mid, title),
            item(sec, mid, FOOD[:-1] + str(n), f"pickup_{n}_0", f"dropoff_{n}_0")]


def read(*lines):
    return log(*[line for x in lines for line in (x if isinstance(x, list) else [x])])


def rows(tr, tracked=None, book=None):
    book = book or MissionBook()
    see(book, tr, tracked)
    return {r["title"]: r for r in book.status()}


def ends(row):
    return [(p["from"], p["to"]) for p in row["parcels"]]


def test_a_finished_objective_says_its_place():
    tr = read(job(M1, "A", 1, 0, 9000), upserted(5, M1, "pickup_1_0"), finished(5, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11"))
    assert ends(rows(tr)["A"]) == [("Demo Site AA11", None)]


def test_the_words_say_more_than_where_the_player_is():
    tr = read(job(M1, "A", 1, 0, 9000))
    from scfm.gamelog import parse_line
    tr.apply(parse_line(upserted(5, M1, "pickup_1_0")), where="Demo Planet")
    assert ends(rows(tr)["A"]) == [("Demo Planet", None)]
    for line in finished(5, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11"):
        tr.apply(parse_line(line))
    assert ends(rows(tr)["A"]) == [("Demo Site AA11", None)]


def test_two_stops_at_one_spot_share_the_name_one_of_them_has():
    named = [*job(M1, "Named", 1, 0, 9000), talk(1, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11")]
    found = rows(read(named, job(M2, "Same", 2, 40, 100), job(M3, "Away", 3, SPOT_M + 150, 30000)))
    assert ends(found["Same"]) == [("Demo Site AA11", "Demo Site AA11")]
    assert ends(found["Away"]) == [(None, None)]


def test_positions_of_two_zones_are_not_compared():
    named = [*job(M1, "Named", 1, 0, 9000), talk(1, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11")]
    assert ends(rows(read(named, job(M2, "Else", 2, 0, 5000, zone=SITE)))["Else"]) == [(None, None)]
    # a stop marked in both zones links them
    both = spot(2, M1, "pickup_1_0", 10, zone=SITE)
    assert ends(rows(read(named, both, job(M2, "Else", 2, 0, 5000, zone=SITE)))["Else"]) == [("Demo Site AA11", None)]


def test_the_name_is_known_from_a_mission_that_ended():
    old = [*job(M1, "Old", 1, 0, 9000), talk(1, M1, "dropoff_1_0", "Deliver Food Supplies To Demo Town BB22"), end_mission(5, M1)]
    assert ends(rows(read(old, job(M2, "New", 2, 9010, 20000)))["New"]) == [("Demo Town BB22", None)]


def test_a_common_word_is_not_a_place():
    """Every camp is a "Campsite"."""
    camps = [*job(M1, "A", 1, 0, 9000), talk(1, M1, "pickup_1_0", "Collect Fruit From Campsite"),
             *job(M2, "B", 2, 5000, 20000), talk(1, M2, "pickup_2_0", "Collect Fruit From Campsite")]
    found = rows(read(camps), tracked_as("A"))
    assert ends(found["A"])[0][0] == "Campsite 1" and ends(found["B"])[0][0] == "Campsite 2"
    assert found["B"]["shared"] == {"pickup": [], "dropoff": []}


def test_an_unnamed_spot_of_two_missions_still_brings_them_together():
    found = rows(read(job(M1, "A", 1, 0, 9000), job(M2, "B", 2, 9020, 20000)), tracked_as("A"))
    assert ends(found["A"]) == [(None, "Unnamed place 1")] and found["B"]["shared"]["pickup"] == ["Unnamed place 1"]


def test_a_drop_off_where_the_other_picks_up_is_a_common_place():
    """As that day: the courier of three boxes ended where the two others began."""
    a = [*job(M1, "A", 1, 0, 9000), talk(1, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11")]
    lines = [*a, *job(M2, "B", 2, 30000, 60)]
    assert rows(read(lines), tracked_as("A"))["B"]["shared"] == {"pickup": [], "dropoff": ["Demo Site AA11"]}
    done = rows(read(lines, upserted(6, M2, "dropoff_2_0")), tracked_as("A"))["B"]
    assert done["shared"] == {"pickup": [], "dropoff": []}


def test_the_telemetry_s_objective_names_the_stop():
    tr = read(job(M1, "A", 1, 0, 9000, definition=DEF1), job(M1, "A", 4, 50, 15000, definition=DEF1),
              talk(1, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11"), talk(1, M1, "pickup_4_0", "Collect Processors From Demo Site AA11"))
    tr.hear({"contract_id": DEF1, "title": "A", "objective": "Deliver Processors To Demo Colony CC33"})
    assert ends(rows(tr)["A"]) == [("Demo Site AA11", None), ("Demo Site AA11", "Demo Colony CC33")]
    tr.hear({"contract_id": DEF1, "title": "A", "objective": "Deliver Something To Demo Colony DD44"})     # the only one left without a place
    assert ends(rows(tr)["A"])[0][1] == "Demo Colony DD44"


def test_the_telemetry_s_objective_is_not_given_to_one_of_two_alike():
    tr = read(job(M1, "A", 1, 0, 9000), job(M2, "A", 2, 50, 15000))
    tr.hear({"contract_id": DEF1, "title": "A", "objective": "Deliver Food To Demo Colony CC33"})
    assert all(to is None for r in tr.open_missions() for _, to in [(p["from"], p["to"]) for p in r["parcels"]])
    two = read(job(M1, "A", 1, 0, 9000), job(M1, "A", 4, 50, 15000))
    two.hear({"contract_id": DEF1, "title": "A", "objective": "Deliver Food To Demo Colony CC33"})
    assert [p["to"] for r in two.open_missions() for p in r["parcels"]] == [None, None]


def test_a_meeting_is_known_as_soon_as_the_mission_is_accepted():
    """Its boxes and words come later, once near: the marker is there from the start."""
    a = [*job(M1, "A", 1, 0, 9000), talk(1, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11")]
    b = [spot(3, M2, "pickup_2_0", 30000), spot(3, M2, "dropoff_2_0", 60), accepted(3, M2, "B")]
    found = rows(read(a, b), tracked_as("A"))["B"]
    assert found["shared"] == {"pickup": [], "dropoff": ["Demo Site AA11"]}
    assert [(s["action"], s["place"]) for s in found["legs"]] == [("dropoff", "Demo Site AA11")]


def test_a_place_the_tracked_mission_is_done_with_is_no_longer_common():
    """The other mission still loads there: it says so in its own next step, not as a common place."""
    lines = [*job(M1, "A", 1, 0, 9000), talk(1, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11"), *job(M2, "B", 2, 60, 30000)]
    assert rows(read(lines), tracked_as("A"))["B"]["shared"] == {"pickup": ["Demo Site AA11"], "dropoff": []}
    done = rows(read(lines, upserted(6, M1, "pickup_1_0")), tracked_as("A"))["B"]
    assert done["shared"] == {"pickup": [], "dropoff": []} and "Demo Site AA11" in done["next"]


def test_a_place_with_something_left_to_do_there_stays_common():
    lines = [*job(M1, "A", 1, 0, 9000), talk(1, M1, "pickup_1_0", "Collect Food Supplies From Demo Site AA11"),
             *job(M1, "A", 4, 50, 15000), *job(M2, "B", 2, 60, 30000), upserted(6, M1, "pickup_1_0")]
    assert rows(read(lines), tracked_as("A"))["B"]["shared"]["pickup"] == ["Demo Site AA11"]
