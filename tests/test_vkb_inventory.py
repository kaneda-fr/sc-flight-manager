from scfm.vkb import inventory as inv


def test_sem_has_eight_bicolour_leds_at_ten_to_seventeen():
    assert sorted(inv.SEM_LEDS.values()) == list(range(10, 18))


def test_sem_gear_triangle_is_fifteen_to_seventeen():
    assert (inv.SEM_LEDS["GEAR_L"], inv.SEM_LEDS["GEAR_C"], inv.SEM_LEDS["GEAR_R"]) == (15, 16, 17)


def test_sem_buttons_are_one_to_twenty_four_without_gaps():
    assert sorted(inv.SEM_BUTTONS.values()) == list(range(1, 25))


def test_multi_position_controls():
    assert [inv.SEM_BUTTONS[f"MODE_{i}"] for i in range(1, 5)] == [13, 14, 15, 16]
    assert [inv.SEM_BUTTONS[f"SW1_{p}"] for p in ("UP", "CENTER", "DOWN")] == [6, 7, 8]
    assert [inv.SEM_BUTTONS[f"SW2_{p}"] for p in ("UP", "CENTER", "DOWN")] == [9, 10, 11]
    assert [inv.SEM_BUTTONS[f"FLAPS_{n}"] for n in (3, 2, 1, 0)] == [18, 19, 20, 21]
    assert [inv.SEM_BUTTONS[f"GEAR_{p}"] for p in ("DOWN", "NEUTRAL", "UP")] == [22, 23, 24]


def test_identify_known_and_unknown_pids():
    assert inv.identify(0x231D, 0x0200) == "Gladiator EVO R"
    assert inv.identify(0x231D, 0x0201) == "Gladiator EVO L"
    assert inv.identify(0x231D, 0x9999) is None     # e.g. EVO + SEM: not shipped by MobiFlight
    assert inv.identify(0x1234, 0x0200) is None


def test_evo_sem_pids_are_known_and_not_bare_evos():
    from scfm.core import BARE_EVO_PIDS
    from scfm.vkb.inventory import KNOWN_PIDS
    assert "SEM" in KNOWN_PIDS[0x0204] and "SEM" in KNOWN_PIDS[0x0205]
    assert not {0x0204, 0x0205} & BARE_EVO_PIDS
