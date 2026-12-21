from gamelog_fixtures import *  # noqa: F403
from scfm.gamelog.events import (Accepted, Ended, Leg, Marker, MissionTag, ObjectiveState,
                                 Reward, parse_line)


def test_accepted_strips_markup_and_colon():
    e = parse_line(accepted(1, M1, "Senior Rank - Medium Cargo Haul <EM4>[BP]*</EM4>"))
    assert e == Accepted("2026-01-01T10:00:01.000Z", M1, "Senior Rank - Medium Cargo Haul")


def test_marker_fields():
    e = parse_line(marker(2, M1, O1))
    assert isinstance(e, Marker)
    assert (e.mission_id, e.generator, e.contract, e.objective_id, e.definition_id) == (
        M1, "Acme_Hauling", "HaulCargo_SingleToMulti_Test", O1, DEF1)


def test_comms_tag():
    assert parse_line(comms(3, M1, "Delivery")) == MissionTag("2026-01-01T10:00:03.000Z", M1, "Delivery")


def test_leg_from_notification():
    e = parse_line(leg_note(4, M1, O1, 3, 13, "Pressurized Ice", "Test Station"))
    assert isinstance(e, Leg) and e.action == "dropoff" and e.objective_id == O1
    assert (e.done, e.total, e.commodity, e.place) == (3, 13, "Pressurized Ice", "Test Station")


def test_leg_from_update_active_objective():
    e = parse_line(update_objective(5, O1, "Deliver 5/13 SCU of Waste to Test Port"))
    assert isinstance(e, Leg) and e.mission_id is None and e.objective_id == O1
    assert (e.done, e.total, e.place) == (5, 13, "Test Port")
    assert parse_line(update_objective(5, O1, "Go to the place")) is None


def test_objective_state():
    assert parse_line(upserted(6, M1, O1)) == ObjectiveState("2026-01-01T10:00:06.000Z", M1, O1, True)
    assert parse_line(upserted(6, M1, O1, "ACTIVE")).completed is False
    assert parse_line(upserted(6, M1, O1, tag="ObjectiveComplete")).completed is True


def test_end_mission_completion_types():
    for word, status in [("Complete", "complete"), ("Abandon", "abandoned"), ("Fail", "failed"),
                         ("Withdraw", "abandoned"), ("Expired", "failed")]:
        assert parse_line(end_mission(7, M1, word)) == Ended("2026-01-01T10:00:07.000Z", M1, status)


def test_mission_ended_state_and_unknown_state_ignored():
    assert parse_line(mission_ended(8, M1, "ABANDONED")).status == "abandoned"
    assert parse_line(mission_ended(8, M1, "FAILED")).status == "failed"
    assert parse_line(mission_ended(8, M1, "ACTIVE")) is None


def test_reward():
    assert parse_line(award(9, 28375)) == Reward("2026-01-01T10:00:09.000Z", 28375)
    assert parse_line(t(9) + NOTE.format(text="Fined 20000 UEC: ", mid=M1, oid="")) is None


def test_junk_lines():
    for line in ["", "garbage", "<2026-01-01T10:00:00.000Z> [Notice] <Other> hello",
                 t(1) + "[Notice] <EndMission> no fields", "<bad> <EndMission> MissionId[x]"]:
        assert parse_line(line) is None


def test_player_data_never_in_events():
    lines = [accepted(1, M1, "x"), marker(2, M1, O1), comms(3, M1), end_mission(4, M1),
             leg_note(5, M1, O1, 0, 5, "A", "B")]
    for line in lines:
        e = parse_line(line)
        assert e is not None
        assert "SecretHandle" not in repr(e) and "987654321" not in repr(e)
