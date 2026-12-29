"""WP48: deaths, blueprints and money spent since SCFM started."""
from scfm.mock.schema import frame, make_pool
from scfm.schema.requirements import EVENTS
from scfm.schema.verify import unsupported, verify
from scfm.session import Session

POOL = make_pool()


def events(*names):
    return frame(POOL, {"events": {"events": [{"type": "GAME_EVENT_TYPE_" + n} for n in names]}})


def note(text):
    return f'<2026-12-27T09:21:37.662Z> [Notice] <SHUDEvent_OnNotification> Added notification "{text}: " [77] to queue.'


def test_deaths_are_the_actor_dead_events():
    s = Session()
    s.frame(frame(POOL), set())
    s.frame(events("ACTOR_LEAVE_SEAT", "ACTOR_DEAD", "ACTOR_DOWNED"), set())
    s.frame(events("ACTOR_DEAD"), set())
    assert s.status()["deaths"] == 2


def test_a_schema_without_the_events_counts_nothing():
    checks = verify(POOL, EVENTS)
    assert all(c.ok for c in checks)
    s = Session()
    s.frame(events("ACTOR_DEAD"), unsupported(checks) | {("sc.game.telemetry.v1.GameEvent", "type")})
    assert s.status()["deaths"] == 0


def test_blueprints_oldest_first_once_per_notification():
    s = Session()
    s.line(note("Received Blueprint: LH86 Pistol Magazine (25 cap)"))
    s.line('<x> [Notice] <UpdateNotificationItem> Notification "Received Blueprint: LH86: " [77], Action: Next')
    s.line('    "Received Blueprint: LH86: " [77]')
    s.line(note("Received Blueprint: Mk II: Scope"))
    assert s.status()["blueprints"] == ["LH86 Pistol Magazine (25 cap)", "Mk II: Scope"]


def test_spent_is_every_fall_between_two_known_balances():
    s = Session()
    for value in (1000, 990, 1200, 1100, None, 500, 495):
        s.balance(value)
    assert s.status()["spent_auec"] == 10 + 100 + 5
    s.reset()
    s.balance(10)
    assert s.status() == {"deaths": 0, "blueprints": [], "spent_auec": 0}
