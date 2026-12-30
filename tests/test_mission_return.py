"""Back in the universe: a mission the game no longer lists is over."""
import asyncio
from datetime import UTC, datetime

from gamelog_fixtures import *  # noqa: F403
from test_core_missions import HAUL, make, poll, report

from scfm.gamelog import Tracker, parse_line
from scfm.mission_book import load_missions

T0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC).timestamp()


def fed(*lines):
    tracker = Tracker()
    for line in lines:
        tracker.apply(parse_line(line))
    return tracker


def names(tracker):
    return [m["title"] for m in tracker.open_missions()]


def test_a_mission_not_listed_again_is_over_a_minute_after_the_arrival():
    tracker = fed(*HAUL, accepted(4, M2, "Bounty"), join(10), accepted(20, M2, "Bounty"), loaded(23))
    assert tracker.settle(T0 + 82) is None and names(tracker) == ["Haul A", "Bounty"]
    assert tracker.settle(T0 + 83) == {M2} and names(tracker) == ["Bounty"]
    assert tracker.outcomes() == {"complete": 0, "failed": 0, "abandoned": 0}
    assert tracker.settle(T0 + 500) is None                 # once per arrival


def test_any_line_of_a_mission_says_it_is_still_there():
    tracker = fed(*HAUL, join(10), marker(20, M1, O1), loaded(23))
    assert tracker.settle(T0 + 90) == {M1} and names(tracker) == ["Haul A"]


def test_the_menu_is_not_the_universe_and_without_a_join_nothing_is_said():
    assert fed(*HAUL, join(10), loaded(12, "SC_Frontend")).settle(T0 + 900) is None
    assert fed(*HAUL, loaded(12)).settle(T0 + 900) is None
    assert fed(*HAUL, join(10)).settle(T0 + 900) is None    # still loading


def test_what_ended_stays_counted():
    tracker = fed(*HAUL, end_mission(5, M1), join(10), loaded(12))
    assert tracker.settle(T0 + 90) == set() and tracker.outcomes()["complete"] == 1


def start(tmp_path, lines, seconds, saved=True):
    """SCFM started with two missions of an earlier day saved, `seconds` after the log's first minute began."""
    hub, core, exe, root, _ = make(tmp_path)
    core._utcnow = lambda: datetime.fromtimestamp(T0 + seconds, UTC)
    core._book_path = tmp_path / "open_missions.json"
    if saved:
        core.book.observe(fed(accepted(1, M1, "Old haul"), accepted(2, M2, "Bounty")).open_missions(), [], None)
    asyncio.run(core.on_report(report(exe)))
    (root / "Game.log").write_text("\n".join(lines) + "\n")
    poll(core)
    return hub, core, root


def shown(hub):
    return [m["title"] for m in hub.snapshot()["open_missions"]]


def test_missions_of_an_earlier_day_leave_the_list_and_do_not_come_back(tmp_path):
    hub, core, _ = start(tmp_path, [join(10), accepted(20, M2, "Bounty"), loaded(23)], 30)
    assert shown(hub) == ["Old haul", "Bounty"]
    core._utcnow = lambda: datetime.fromtimestamp(T0 + 90, UTC)

    async def later():
        await core.poll_missions()                          # nothing new in the log: the time alone does it
        await core.aclose()
    asyncio.run(later())
    assert shown(hub) == ["Bounty"]
    fresh = type(core.book)()
    asyncio.run(load_missions(fresh, core._book_path))
    assert [m["title"] for m in fresh.status()] == ["Bounty"]


def test_the_same_log_left_and_joined_again_clears_the_haul_screen_too(tmp_path):
    hub, _, _ = start(tmp_path, [*HAUL, join(10), loaded(23)], 90, saved=False)
    assert hub.snapshot()["missions"]["active"] == [] and shown(hub) == []


def test_in_the_menu_they_stay(tmp_path):
    hub, _, _ = start(tmp_path, [loaded(5, "SC_Frontend")], 900)
    assert shown(hub) == ["Old haul", "Bounty"]


def test_one_dropped_too_soon_is_back_with_its_next_line(tmp_path):
    hub, core, root = start(tmp_path, [join(10), loaded(23)], 90)
    assert shown(hub) == []
    with (root / "Game.log").open("a") as log:
        log.write("\n".join(HAUL) + "\n")
    poll(core)
    assert shown(hub) == ["Haul A"]
