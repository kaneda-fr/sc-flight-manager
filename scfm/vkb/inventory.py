"""VKB hardware inventory, transcribed from MobiFlight's shipped definitions
(src/MobiFlightConnector/Joysticks/vkbsim/*.joystick.json). Design doc §2.7.

The SEM's LED ids are module-relative; whether they hold at 10..17 on an EVO
base (rather than the NXT base MobiFlight's files describe) is confirmed by
tools/discover_vkb.py.
"""
VID = 0x231D

# The PID changes with the module combination. EVO + SEM ships no definition,
# so its PID is unknown: enumerate VID and match by path, never hardcode.
KNOWN_PIDS = {
    0x0200: "Gladiator EVO R",
    0x0201: "Gladiator EVO L",
    0x0210: "Gladiator EVO R + THQ",
    0x0204: "Gladiator EVO R + SEM",
    0x0205: "Gladiator EVO L + SEM",
    0x2204: "Gladiator NXT + SEM",
    0x2214: "Gladiator NXT + SEM + THQ",
}

SYS_LED = 0  # base LED on every device: blue/red bicolour

# SEM: every LED is green/red bicolour. C1 and START have no LED.
SEM_LEDS = {
    "A1": 10, "A2": 11, "B1": 12, "B2": 13, "B3": 14,
    "GEAR_L": 15, "GEAR_C": 16, "GEAR_R": 17,
}

# EVO stick: the SCG oval LED is true RGB. Sys (id 0) is ONE LED id with two
# channels that are two physical LEDs on the base: channel 1 blue (right),
# channel 2 red (left) (MobiFlight Sys.Blue bit 0 / Sys.Red bit 1; VKB docs).
EVO_LEDS = {"SYS": 0, "SCG_OVAL": 10, "SCG_ROUND": 11}

SEM_BUTTONS = {
    "A1": 1, "A2": 2, "B1": 3, "B2": 4, "B3": 5,
    "SW1_UP": 6, "SW1_CENTER": 7, "SW1_DOWN": 8,
    "SW2_UP": 9, "SW2_CENTER": 10, "SW2_DOWN": 11,
    "START": 12,
    "MODE_1": 13, "MODE_2": 14, "MODE_3": 15, "MODE_4": 16,
    "C1": 17,
    "FLAPS_3": 18, "FLAPS_2": 19, "FLAPS_1": 20, "FLAPS_0": 21,
    "GEAR_DOWN": 22, "GEAR_NEUTRAL": 23, "GEAR_UP": 24,
}


def identify(vid: int, pid: int) -> str | None:
    return KNOWN_PIDS.get(pid) if vid == VID else None
