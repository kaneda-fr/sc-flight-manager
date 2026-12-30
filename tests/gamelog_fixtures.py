"""Synthetic Game.log lines (invented ids and places) in the shapes the game writes."""
M1 = "11111111-aaaa-4bbb-8ccc-000000000001"
M2 = "22222222-aaaa-4bbb-8ccc-000000000002"
DEF1 = "00000000-1111-2222-3333-444444444444"
O1 = "dropoff_f0f0f0f0-0000-4000-8000-000000000001_0"
O2 = "dropoff_f0f0f0f0-0000-4000-8000-000000000001_1"
P1 = "pickup_f0f0f0f0-0000-4000-8000-000000000001_0"
NOTE = ("[Notice] <SHUDEvent_OnNotification> Added notification \"{text}\" [9] to queue. "
        "New queue size: 1, MissionId: [{mid}], ObjectiveId: [{oid}] [Team_CoreGameplayFeatures][Missions][Comms]")


def t(sec: float, base="2026-01-01T10:00:") -> str:
    return f"<{base}{sec:06.3f}Z> "


def accepted(sec, mid, title):
    return t(sec) + NOTE.format(text=f"Contract Accepted:  {title}: ", mid=mid, oid="")


def leg_note(sec, mid, oid, done, total, commodity, place):
    return t(sec) + NOTE.format(
        text=f"New Objective: Deliver {done}/{total} SCU of {commodity} to {place}: ", mid=mid, oid=oid)


def marker(sec, mid, oid, gen="Acme_Hauling", contract="HaulCargo_SingleToMulti_Test", definition=DEF1):
    return (t(sec) + f"[Notice] <CLocalMissionPhaseMarker::CreateMarker> Creating objective marker: "
            f"missionId [{mid}], generator name [{gen}], contract [{contract}], "
            f"contractDefinitionId[{definition}], objectiveId [{oid}], markerEntityId [1]")


def upserted(sec, mid, oid, state="COMPLETED", tag="ObjectiveUpserted"):
    return (t(sec) + f"[Notice] <{tag}> Received {tag} push message for: mission_id {mid} - "
            f"objective_id {oid} - state MISSION_OBJECTIVE_STATE_{state} - created 0 "
            f"[Team_GameServices][Missions]")


def end_mission(sec, mid, completion="Complete"):
    return (t(sec) + f"[Notice] <EndMission> Ending mission for player. MissionId[{mid}] "
            f"Player[SecretHandle] PlayerId[987654321] CompletionType[{completion}] "
            f"Reason[Mission Ended] [Team_MissionFeatures][Missions]")


def mission_ended(sec, mid, state="COMPLETED"):
    return (t(sec) + f"[Notice] <MissionEnded> Received MissionEnded push message for: "
            f"mission_id {mid} - mission_state MISSION_STATE_{state} [Team_GameServices][Missions]")


def award(sec, amount=1000):
    return t(sec) + NOTE.format(text=f"Awarded {amount} aUEC: ", mid="0" * 8 + "-0000-0000-0000-" + "0" * 12, oid="")


def comms(sec, mid, mtype="Delivery"):
    return (t(sec) + f"[Notice] <SendCommsNotification> tags Missions.MissionType.{mtype} "
            f"Player[SecretHandle] - Mission: [{mid}] [Team_X]")


def update_objective(sec, oid, text):
    return (t(sec) + f"[Notice] <CMissionLogEntry::UpdateActiveObjective> Updating objective "
            f"id={oid}, state=Active, [Text={text}] [Team_Missions]")


def join(sec):
    return t(sec) + "[+] [CIG] {Join PU} [0] id[0] status[1] port[1]"


def loaded(sec, rules="SC_Default"):
    return (t(sec) + '[Notice] <Context Establisher Done> establisher="CReplicationModel" runningTime=48.0 '
            f'map="megamap" gamerules="{rules}" sessionId="0" [Team_Network][Loading]')
