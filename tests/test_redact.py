"""Dev mode D1: redaction of everything stored or served. Handles and ids are invented."""
from types import SimpleNamespace

import pytest

from scfm.telemetry.redact import Redactor

H = "Zed_Quillfeather"


@pytest.mark.parametrize("line, secret", [
    (f"x User Login Success - Handle[{H}] - Time[1]", H),
    (f"x Expect Incoming Connection for nickname=\"{H}\" now", H),
    (f"x nickname={H} playerGEID=200146290001 uid=3", H),
    (f"x nickname={H} playerGEID=200146290001 uid=3", "200146290001"),
    (f"x Character: geid 200146290001 - accountId 5550001 - name {H} - state STATE_CURRENT", H),
    (f"x Character: geid 200146290001 - accountId 5550001 - name {H} - state STATE_CURRENT", "200146290001"),
    ("x Character: geid 200146290001 - accountId 5550001 - name Bo_Li - state S", "5550001"),
    (f'x {{"login": "{H}"}}', H),
    ("x AccountId[5550001] joined", "5550001"),
    ("x accountId: 5550001", "5550001"),
    ("x server 34.150.22.7:64090 ready", "34.150.22.7"),
    ("x peer 2a02:1205:34::1f ready", "2a02:1205:34::1f"),
])
def test_forms_are_removed(line, secret):
    assert secret not in Redactor().text(line)


def test_learned_values_are_removed_wherever_they_appear_later():
    r = Redactor()
    r.text(f"User Login Success - Handle[{H}]")
    r.text("nickname=x playerGEID=200146290001")
    out = r.text(f"<Actor Death> '{H}' [200146290001] in zone; owner={H.lower()}_ship")
    assert H not in out and H.lower() not in out and "200146290001" not in out


def test_ordinary_text_survives():
    r = Redactor()
    for line in ("<2026-01-01T10:00:00.000Z> [Notice] <CActor::Kill> Players[no] version 4.1.152.33500",
                 "Login response received, state: Success", "handle=- Player[-]"):
        assert r.text(line) == line


def test_short_and_common_values_are_not_learned():
    r = Redactor()
    r.text("Player[A] PlayerId[42] nickname=unknown")
    assert r.text("A unknown 42") == "A unknown 42"


def test_learned_values_are_not_exposed():
    r = Redactor()
    r.learn(H)
    assert H not in repr(r) and H not in str(vars(type(r)))


# ---- shapes listed in a public Game.log catalogue; every name and id below is invented ----

@pytest.mark.parametrize("line, secrets", [
    (f"<Legacy login response> [CIG-net] User Login Success - Handle[{H}] - Time[123]", [H]),
    (f"<CLoginSession> [CompleteAuthentication] {{success}} Fully authenticated : handle[{H}] hub[2] in 40ns", [H]),
    (f"<X::AddAccessibleDestinations> 3 destinations received for player [{H}]", [H]),
    (f"<AccountLoginCharacterStatus_Character> Character: createdAt 1 - updatedAt 2 - geid 200146290001 "
     f"- accountId 5550001 - name {H} - state STATE_CURRENT", [H, "200146290001", "5550001"]),
    ("<Shop> buy shopId[1] playerId[200146290001]", ["200146290001"]),
    ("<Vehicle> owner player [200146290001]", ["200146290001"]),
    (f"<Kiosk> Player: {H}[200146290001] opened", [H, "200146290001"]),
    (f"<Group> leader[{H}] joined", [H]),
    ("<Join PU> address[34.150.22.7] port[64300] shard[pub_euw1b_1]", ["34.150.22.7"]),
])
def test_catalogue_forms_are_removed_and_learned(line, secrets):
    r = Redactor()
    out = r.text(line)
    later = r.text(" / ".join(secrets))
    for secret in secrets:
        assert secret not in out and secret not in later


@pytest.mark.parametrize("line", [
    f"<QT> Quantum Travel Calibration Started By {H}: ",
    f'<SHUD> Added notification "{H} has started to QT to your current location: " [3]',
    f"<ATC> LandingArea: {H}'s Cutlass pad",
    f"<2026-01-01T10:00:00.000Z> Executable: C:\\Users\\{H}\\StarCitizen\\Bin64\\StarCitizen.exe",
])
def test_name_slots_are_masked(line):
    assert H not in Redactor().text(line)


def test_debugging_ids_are_kept():
    line = ("shopId[123456789] kioskId[223456789] resourceGUID[0f0e0d0c-1111-2222-3333-444455556666] "
            "missionId [11111111-aaaa-4bbb-8ccc-000000000001] objectiveId [dropoff_1_0] "
            "location[3334445556] port[64300] shard[pub_euw1b_1]")
    assert Redactor().text(line) == line


def test_multi_line_notification_keeps_both_physical_lines():
    r = Redactor()
    first = '<2026-01-01T10:00:00.000Z> [Notice] <SHUDEvent_OnNotification> Added notification "Fined'
    second = '<2026-01-01T10:00:00.000Z> 2000 aUEC: " [4] to queue.'
    assert r.text(first) == first and r.text(second) == second


def test_scope_names_are_not_taken_for_addresses():
    line = "<CFoo>::Add called by CActor::Kill at 10:00:00"
    assert Redactor().text(line) == line


def test_a_short_handle_is_not_cut_out_of_other_words():
    r = Redactor()
    r.learn("Ion")
    line = "MissionId: [abc] Champion Ion's crate, [Ion] ion_box"
    assert r.text(line) == "MissionId: [abc] Champion -'s crate, [-] -_box"


def test_a_learned_id_is_not_cut_out_of_a_longer_number():
    r = Redactor()
    r.learn("12345")
    assert r.text("shopId[9123456] x 12345") == "shopId[9123456] x -"


def test_another_players_name_and_a_windows_user_are_masked_but_not_learned():
    """They are only known to be a name in that slot: "Cargo" elsewhere is a word."""
    r = Redactor()
    assert "Cargo" not in r.text("Quantum Travel Calibration Started By Cargo: ")
    assert "Cargo" not in r.text("Cargo has started to QT to your current location")
    assert "Star" not in r.text(r"Executable: C:\Users\Star\Bin64\x.exe")
    assert r.text("Star Citizen Cargo Box Data:") == "Star Citizen Cargo Box Data:"


@pytest.mark.parametrize("word", ["unavailable", "<unavailable>", "Disconnected", "stale", "auth_required"])
def test_a_placeholder_sent_as_the_player_name_does_not_blank_the_apps_own_states(word):
    # seen with 5.0.205: the quantum status "unavailable" was served as "-"
    r = Redactor()
    status = word.strip("<>").lower()
    out = r.snapshot({"cockpit": {"values": {"player_name": word}}, "quantum": {"status": status}})
    assert out["quantum"]["status"] == status and out["cockpit"]["values"]["player_name"] == "-"
    data = r.frame({"actor": {"state": {"player_name": word}}}, SimpleNamespace(fields_by_name={}))
    assert data["actor"]["state"]["player_name"] == "-"


T = "<2026-12-27T14:46:15.832Z> [Notice] "


@pytest.mark.parametrize("line", [
    "<Player entered carriage> [TRANSPORT] Player Vex_Ro-7[204938475610] entered this carriage, which is NOT authoritative",
    "<Player exited carriage> [TRANSPORT] Player Vex_Ro-7[204938475610] left this carriage, which is NOT authoritative",
    "<OnInstancedJourneyBegin> [Instancing][CEntityComponentInstanceBroker::OnInstancedJourneyBegin] Player "
    "Vex_Ro-7[204938475610] clearing both instances [Team_CGP5]",
    "<Trying to QT when not in Idle> Error: Location: CSCItemQuantumDrive::PrepForQT, User: Vex_Ro-7, Client: -, "
    "Current State: 10",
    "<Vehicle Destroyed> Vehicle 'ARGO_MPUV_1' [1] class 'ARGO_MPUV' (owner player [-], driver [0]) destroyed: reason "
    "[Collision] level [0] -> [2] flags [4066] killer 'Vex_Ro-7' [-] authority [0]",
    "<CEntity::OnOwnerRemoved - unblock removal> Moving zone hosted child id = 12 name = Vex_Ro-7 to unblock removal "
    "of parent id = 13 name = Vex_Ro-7 into zone host id = 14 name = levski_v2_middeck [Team_EntitySystemTech]",
    "<FatalCollision> Fatal Collision occured for vehicle CRUS_Intrepid_1 [Part: body] after hitting entity: Vex_Ro-7 "
    "[Zone: levski - State: ]. Collider [Id: 12, Name: Vex_Ro-7, PhysType: 4]",
    "CPhysicalProxy::OnPhysicsPostStep is trying to set position in the grid (null) that's different from the grid of the "
    "current Zone (ObjectContainer-shop) the Entity is in: Vex_Ro-7\t(manual grid transitions disabled)",
])
def test_the_names_of_other_players_are_masked_where_they_stand(line):
    redactor = Redactor()
    out = redactor.text(T + line)
    assert "Vex_Ro-7" not in out and "204938475610" not in out
    assert out.startswith(T + line[:12])                # the rest of the line stays readable
    # not remembered: a stranger may be called like an ordinary word
    assert redactor.text("Vex_Ro-7 stays") == "Vex_Ro-7 stays"


def test_a_masked_line_stays_as_it_is():
    line = T + "<Player entered carriage> [TRANSPORT] Player -[-] entered this carriage"
    assert Redactor().text(line) == line
    line = T + "<Player Selected Quantum Target - Local> Player has selected point 9 as their destination"
    assert Redactor().text(line) == line
