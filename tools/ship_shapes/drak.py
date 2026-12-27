"""Drake."""
from ship_kit import Ship


def buccaneer(s: Ship) -> None:
    """Long glazed nose in front of two big engine nacelles held out on short wings."""
    s.hull((0, 0, -1.35, .3, .15, .2, .2, .2), (3.0, 0, -.8, 1.15, .9, .85, .5, .6),           # cockpit
           (5.2, 0, -.5, 1.3, 1.1, 1.0, .8, .8), (10.0, 0, -.2, 1.35, 1.0, .9, .8, .8),        # spine
           (13.0, 0, 0, .8, .6, .5, .5, .5))
    s.tube(3.75, 0, (6.1, .95), (7.0, 1.12), (8.8, .85), (11.6, .85), (13.2, .65), mirror=True)  # nacelles
    s.wing((1.2, 0, 5.8, 13.6, .5), (2.9, 0, 6.8, 14.5, .25))                                   # inner wing
    s.wing((4.6, 0, 6.4, 11.5, .35), (7.95, -.15, 8.1, 9.8, .15))                               # outer wing
    s.box(0, 1.35, 6.4, 10.2, 1.1, .8, .8)                                                      # dorsal gun
    s.fin(1.4, .7, 9.8, 12.6, .9, .25, 11.4, 12.8)


def caterpillar(s: Ship) -> None:
    """A very long square cargo spine, the command module to port, one swept wing to starboard."""
    s.box(0, 0, 4.5, 8.0, 8.5, 5.5)                                                             # front ramp
    s.hull((8.0, 0, 0, 5.3, 4.0, 4.0, 3.8, 3.8), (58, 0, 0, 5.3, 4.0, 4.0, 3.8, 3.8))          # cargo spine
    s.hull((58, 0, 0, 7.5, 4.6, 4.8, 5.0, 5.5), (80, 0, 0, 7.5, 4.6, 4.8, 5.0, 5.5),           # waist
           (86, 0, .5, 5.0, 3.5, 3.5, 3.0, 3.0), (101, 0, .5, 4.5, 2.5, 2.5, 3.0, 3.0))        # tail
    module(s, 12.6, 2.5, 55)
    s.box(7.7, 1.8, 66, 72, 5.2, 2.4)                                                           # module neck
    s.wing((-7.0, 2.0, 58, 74, 1.4), (-14, 2.0, 66, 74.5, 1.0), (-23, 2.0, 73, 75, .5), mirror=False)
    for x in (4.3, -4.3):                                                                       # inner engines
        s.tube(x, .5, (97, 2.0), (100, 2.7), (112, 2.5))
    for x in (12.2, -12.8):                                                                     # outer engines
        s.tube(x, .5, (83.5, 2.2), (86, 3.0), (101, 2.6))
        s.box(x / 2 + (1.5 if x > 0 else -1.5), .5, 90, 95, abs(x) - 6, 1.2)                    # their pylons


def corsair(s: Ship) -> None:
    """One long flat wing to starboard, two split in a V to port: nothing else looks like it."""
    s.hull((0, 0, -.6, 1.6, 1.4, 1.2, 1.0, 1.0), (4.0, 0, -.3, 3.0, 2.3, 2.0, 1.8, 2.0),       # nose
           (23, 0, .2, 6.5, 3.6, 3.0, 4.2, 4.5), (41, 0, .7, 6.8, 3.6, 2.6, 4.8, 4.8),         # hold
           (52.5, 0, 1.6, 5.6, 2.6, 1.8, 4.2, 4.2))
    s.tube(-9.6, 0, (27.5, 1.8), (29.5, 2.6), (39, 2.6), (43, 1.7))                             # engines
    s.tube(10.0, 0, (27.5, 1.8), (29.5, 2.6), (39, 2.6), (43, 1.7))
    s.wing((-12, 0, 29.5, 43, 1.6), (-22, 0, 33, 43.5, 1.1), (-38.7, 0, 40.5, 44.5, .5), mirror=False)
    s.wing((11.5, 1.8, 29.5, 39, 1.3), (23.8, 14.5, 39.5, 42, .4), mirror=False)                # port, up
    s.wing((11.5, -1.6, 31, 41, 1.3), (23.8, -12.8, 39.5, 42, .4), mirror=False)                # port, down
    s.tube(-33, -.3, (31, .25), (43, .25), sides=5)                                             # wing gun
    s.tube(-22, -.5, (25, .35), (36, .35), sides=5)


def clipper(s: Ship) -> None:
    """A tall narrow slab of a hull between straight wings, the starboard one the longer."""
    s.hull((0, 0, 1.3, 1.1, 2.0, 2.0, .8, .8), (2.0, 0, 2.0, 1.8, 3.3, 3.2, 1.2, 1.2),         # nose, cab
           (12, 0, 2.6, 2.8, 5.0, 4.4, 1.8, 2.0), (21.5, 0, 2.8, 2.6, 4.8, 4.2, 1.8, 2.0),     # hold
           (25, 0, 2.6, 2.0, 3.0, 3.2, 1.4, 1.4))
    s.tube(0, 4.3, (24.5, 1.5), (27, 1.3))                                                      # engines
    s.tube(0, .3, (24.5, 1.5), (27, 1.3))
    s.tube(-6.0, .4, (8.5, 1.0), (11, 1.9), (19.5, 1.9), (22.5, 1.2))                           # starboard pod
    s.tube(5.8, .4, (10.5, .9), (12, 1.35), (18, 1.35), (19.5, 1.0))                            # port pod
    s.wing((-2.5, 0, 11.5, 19.5, 1.2), (-9, 0, 10.8, 19.5, 1.0), (-28, 0, 11.3, 13.8, .4), mirror=False)
    s.wing((2.5, 0, 11, 19.5, 1.2), (8.7, 0, 10.2, 19.5, .9), (22, 0, 10.6, 13.3, .4), mirror=False)


def cutter(s: Ship, variant: str = "") -> None:
    """A fat pointed hull like a boat, one square thruster pod on each flank."""
    s.hull((1.0, 0, -1.1, 1.1, .6, .6, .7, .7), (3.2, 0, 0, 2.5, 1.9, 1.9, 1.3, 1.4),         # nose, cab
           (9.7, 0, 0, 3.6, 2.4, 2.5, 2.0, 2.2), (17, 0, .2, 2.8, 2.3, 2.3, 1.8, 1.8),        # belly
           (20.6, 0, 2.1, 2.0, .4, .5, 1.5, 1.2))                                              # raked stern
    s.hull((7.0, 5.3, 0, .85, .9, .9, .6, .6), (8.0, 5.3, 0, 1.1, 1.3, 1.3, .8, .8),           # pods
           (12.4, 5.3, 0, 1.1, 1.2, 1.2, .8, .8), mirror=True)
    s.box(3.8, 0, 9.0, 11.0, 1.4, 1.2, mirror=True)                                             # pod arms
    if variant == "scout":
        s.hull((11.0, 0, 2.6, .9, .4, .2, .6, .6), (12.0, 0, 2.6, 1.6, .5, .2, 1.1, 1.1),      # dish
               (13.6, 0, 2.6, 1.6, .5, .2, 1.1, 1.1), (14.6, 0, 2.6, .9, .4, .2, .6, .6))
        s.box(0, 3.0, 18.8, 20.0, 6.8, .35)                                                     # rear bar
        s.fin(3.0, 1.0, 17.8, 20.2, 2.0, .3, 18.8, 20.0)
    elif variant == "rambler":
        s.box(0, 2.95, 8.8, 15.8, 2.9, 1.1)                                                     # roof rack
        s.fin(2.6, 1.5, 17.6, 20.4, 2.3, .4, 19.0, 20.6)
    else:
        s.wing((2.3, 1.7, 17.2, 19.4, .3), (3.9, 2.2, 19.2, 20.4, .15))                         # tail tips


def cutter_scout(s: Ship) -> None:
    """The Cutter with a sensor dish on the roof and a bar across the stern."""
    cutter(s, "scout")


def cutter_rambler(s: Ship) -> None:
    """The Cutter with a roof rack and upright stern fins."""
    cutter(s, "rambler")


def dragonfly(s: Ship) -> None:
    """An open hover bike: two thrusters forward, a thin spine, a saddle, two pods aft."""
    s.box(.62, -.4, 0, 2.5, .6, .36, mirror=True)                                               # front thrusters
    s.box(.35, -.3, 1.8, 2.4, .35, .12, mirror=True)
    s.hull((1.0, 0, -.1, .15, .12, .12, .1, .1), (2.6, 0, -.05, .3, .22, .22, .2, .2),          # spine
           (4.3, 0, -.05, .22, .15, .2, .15, .15), (6.0, 0, 0, .35, .25, .3, .2, .2))
    s.hull((3.9, 0, .2, .2, .12, .1, .12, .12), (4.6, 0, .25, .28, .2, .1, .18, .18),           # saddle
           (5.5, 0, .4, .25, .3, .15, .18, .18))
    s.fin(0, 0, 3.1, 3.7, .7, 0, 3.4, 3.8, .12, mirror=False)                                   # handlebar post
    s.box(0, .62, 3.4, 3.6, .8, .08)
    s.box(.75, -.35, 5.0, 6.6, .55, .42, mirror=True)                                           # rear pods
    s.box(.38, -.25, 5.4, 6.0, .3, .15, mirror=True)


def golem(s: Ship, ox: bool = False) -> None:
    """A stubby miner: low cab, high spine, two pods aft; tanks slung under it (Golem) or wide legs (Ox)."""
    s.hull((0, 0, -1.1, .8, .5, .6, .6, .6), (2.2, 0, -.6, 1.25, 1.2, 1.3, .9, 1.0),           # cab
           (4.6, 0, -.3, 1.1, .9, 1.0, .8, .8))
    s.box(0, 1.35, 2.6, 11.0, 2.4, .9)                                                          # spine
    s.hull((10.3, 0, .6, 2.2, 1.1, 1.2, 1.7, 1.7), (15.4, 0, .6, 2.2, 1.1, 1.0, 1.7, 1.7))    # stern
    x = 4.35 if ox else 3.1
    s.box(x, -.3, 9.0, 12.8, 1.3, 2.1, mirror=True)                                             # pods
    s.box(x - 1.0, .3, 10.5, 11.5, 1.0, .6, mirror=True)
    if ox:
        s.box(3.0, -.9, 11.8, 13.4, .7, 2.6, mirror=True)                                       # legs
        s.box(2.1, 1.3, 5.6, 7.0, 2.2, .5, mirror=True)
    else:
        s.tube(1.6, -1.05, (4.4, .65), (5.0, .95), (9.2, .95), (9.8, .65), mirror=True)         # tanks
        s.box(1.8, -.9, 13.8, 15.2, .8, 2.4, mirror=True)


def golem_ox(s: Ship) -> None:
    """The Golem hauler: pods held wider on legs, nothing under the spine."""
    golem(s, ox=True)


def herald(s: Ship) -> None:
    """A needle cockpit growing into a deep hull that is mostly engine."""
    s.hull((0, 0, -1.6, .4, .3, .3, .25, .25), (4.5, 0, -.9, 1.05, 1.3, .9, .4, .5),           # cockpit
           (7.5, 0, -.3, 1.5, 2.2, 1.6, .7, .9), (11.5, 0, .4, 2.6, 3.9, 2.6, 1.4, 1.5),
           (14.0, 0, .6, 3.5, 3.8, 3.0, 2.0, 2.0), (19.5, 0, .8, 3.5, 3.4, 3.0, 2.0, 2.0))
    s.tube(0, 2.4, (19.3, 2.0), (21.0, 2.2), (23.5, 1.9))                                       # main drive
    s.tube(1.9, -1.2, (19.3, 1.2), (23.0, 1.2), mirror=True)
    s.wing((3.3, 0, 13.4, 17.4, .5), (6.05, 0, 15.8, 17.6, .2))


def pitbull(s: Ship) -> None:
    """A tiny snub: a big square canopy, drooping stub wings full of guns."""
    s.hull((0, 0, .1, .42, .42, .42, .3, .3), (1.7, 0, .1, .7, 1.0, .9, .45, .5),              # canopy
           (3.0, 0, .1, .9, 1.1, 1.05, .6, .65), (5.6, 0, .15, .85, .95, .9, .6, .6),
           (6.18, 0, .2, .6, .6, .55, .4, .4))
    s.tube(.95, .55, (2.0, .2), (2.5, .36), (5.4, .36), (6.0, .25), sides=6, mirror=True)       # side drums
    s.wing((.8, -.25, 2.1, 4.0, .3), (3.05, -.8, 2.7, 3.5, .15))
    s.wing((.7, .65, 4.3, 5.7, .15), (1.65, .85, 4.9, 5.8, .1))                                 # tail planes
    s.tube(2.1, -.75, (.7, .1), (3.0, .13), sides=5, mirror=True)                               # guns


def module(s: Ship, x: float, y: float, z: float) -> None:
    """The Caterpillar's detachable command module, its front at z."""
    s.hull((z, x, y - .3, 2.2, 1.6, 1.8, 1.4, 1.4), (z + 7, x, y, 4.6, 3.4, 4.0, 2.8, 3.0),
           (z + 19, x, y, 4.6, 3.4, 4.0, 2.8, 3.0), (z + 28, x, y - .5, 2.6, 2.0, 2.4, 1.6, 1.6))


def command_module(s: Ship) -> None:
    """The Caterpillar's cockpit pod flying alone: a faceted capsule with a thruster on each flank."""
    module(s, 0, 0, 0)
    s.hull((2.0, 0, 1.4, 1.4, .8, .5, .8, 1.2), (8.0, 0, 3.1, 2.4, 1.1, .5, 1.4, 2.0))        # canopy
    s.tube(5.4, -.5, (17, 1.0), (19, 1.5), (27, 1.3), mirror=True)
    s.box(0, 3.9, 13, 19, 2.6, 1.0)                                                             # turret


def ironclad(s: Ship) -> None:
    """A broad flat armoured hauler: wide deck, six engines in a row, command module high to port."""
    s.box(13, -1.5, 0, 9, 6.0, 8.0, mirror=True)                                                # bow jaws
    s.hull((8, 0, -1.5, 17.5, 4.5, 5.0, 15, 14), (62, 0, -1.5, 18, 5.0, 5.5, 16, 14))         # hold
    s.hull((62, 0, 0, 16, 6.0, 6.5, 12, 12), (96, 0, 0, 15, 6.0, 6.0, 11, 11))                # engine bay
    s.hull((60, 0, 7.0, 5.0, 1.0, 1.0, 3.0, 5.0), (70, 0, 8.0, 7.5, 3.5, 2.0, 5.0, 7.0),      # bridge
           (90, 0, 8.0, 7.0, 3.0, 2.0, 5.0, 7.0))
    module(s, 21.6, 3.5, 66)
    s.box(16.5, 2.8, 74, 80, 3.0, 2.5)                                                          # its neck
    for x in (0, 13.5, -13.5):
        s.tube(x, .5, (96, 3.0), (99, 3.8), (119, 3.5))                                         # engines
    s.tube(7.0, -3.5, (96, 2.0), (110, 2.0), mirror=True)


def kraken(s: Ship) -> None:
    """A carrier: a flight deck spread to port, four landing pads in a row to starboard, a tower aft."""
    s.hull((0, 0, -13, 1.5, 1, 1, 1, 1), (30, 0, -11, 9, 7, 7, 5, 5),                          # prow
           (68, 0, -12, 11, 9, 9, 6, 7))
    s.hull((68, 0, -13, 17, 11, 12, 13, 11), (150, 0, -13, 24, 11, 16, 18, 14),                # hull
           (180, 0, -13, 27, 13, 18, 20, 16), (254, 0, -12, 24, 12, 15, 17, 14))
    s.hull((50, 0, 0, 7, 1, 1.5, 7, 7), (72, 16, 0, 23, 1, 1.5, 23, 23),                       # flight deck
           (166, 16, 0, 23, 1, 1.5, 23, 23), (196, 3, 0, 10, 1, 1.5, 10, 10))
    for z in (52, 79.5, 107, 134.5):                                                            # pads
        s.hull((z, -34, 0, 10, 1.2, 1.5, 10, 10), (z + 7, -34, 0, 19, 1.2, 1.5, 19, 19),
               (z + 25, -34, 0, 19, 1.2, 1.5, 19, 19))
        s.box(-13, -1, z + 9, z + 17, 6, 2)                                                     # their arms
    s.hull((160, 0, 3, 13, 5, 3, 9, 12), (178, 0, 5, 15, 13, 5, 9, 13),                        # tower
           (215, 0, 4, 14, 11, 5, 9, 13), (238, 0, 2, 12, 4, 3, 8, 10))
    s.box(0, 22, 184, 196, 12, 8, .9)                                                           # bridge
    s.box(32, -7, 63, 73, 42, 3)                                                                # bow strut
    s.fin(52.5, -17, 62, 76, 26, 0, 65, 72, 2.0, mirror=False)
    s.tube(0, -6, (254, 9), (262, 11), (278.65, 9))                                             # engines
    s.tube(17, -17, (252, 6), (272, 6), mirror=True)


def marauder(s: Ship) -> None:
    """The Buccaneer's big sister: glazed nose, two nacelles, drooping wings with pods on the tips."""
    s.hull((0, 0, -1.2, .4, .2, .3, .2, .3), (4.5, 0, -.4, 1.4, 1.3, 1.1, .6, .7),            # cockpit
           (8.0, 0, -.1, 1.8, 1.4, 1.3, 1.1, 1.1), (14, 0, 0, 1.7, 1.2, 1.1, 1.0, 1.0),
           (17, 0, .1, 1.0, .7, .7, .6, .6))
    s.tube(3.9, 0, (8.6, 1.1), (9.6, 1.35), (13, 1.05), (18.4, 1.15), (20, .85), mirror=True)   # nacelles
    s.wing((1.5, .1, 8.0, 15.5, .6), (3.0, .1, 9.5, 15.8, .5))                                  # wing roots
    s.wing((5.0, -.2, 10.0, 17.2, .45), (8.6, -1.5, 14.6, 17.6, .2))                            # wings
    s.box(9.0, -1.6, 13.6, 18.6, 1.0, .9, mirror=True)                                          # tip pods
    s.fin(4.3, .8, 14.0, 18.0, 1.8, 1.4, 17.0, 18.8)


def vulture(s: Ship) -> None:
    """A salvager: two long arms reaching forward, a cab perched above, engine pods aft."""
    s.hull((0, 4.8, -.2, 1.0, 1.0, 1.0, .7, .7), (3.0, 4.8, 0, 1.6, 1.4, 1.5, 1.2, 1.2),      # arms
           (19, 4.8, -.1, 1.7, 1.5, 1.8, 1.2, 1.2), mirror=True)
    s.hull((15.5, 0, -.2, 3.2, 1.6, 1.6, 2.8, 2.8), (18, 0, -.1, 5.6, 2.2, 1.9, 4.2, 4.2),    # body
           (27, 0, 0, 5.4, 2.0, 1.9, 4.0, 4.0), (32, 0, 1.0, 4.2, 1.2, .8, 3.2, 3.0))
    s.hull((14, 0, 2.8, 1.0, .7, .7, .8, .8), (16, 0, 3.2, 1.6, 1.4, 1.1, 1.1, 1.2),          # cab
           (19.5, 0, 3.2, 1.6, 1.4, 1.1, 1.1, 1.2))
    s.box(0, 3.3, 19.5, 30, 7.6, 2.2, .9)                                                       # upper deck
    s.box(6.7, .6, 25, 32.5, 2.3, 1.6, .9, mirror=True)                                         # engine pods


def cutlass(s: Ship, variant: str = "black") -> None:
    """Long glazed nose between two stub wings with tall end plates; two fat engine pods far out aft."""
    s.hull((0, 0, -2.2, .7, .6, .7, .5, .5), (3.2, 0, -1.2, 1.5, 1.6, 2.0, .9, 1.0),          # nose
           (8.0, 0, -.6, 1.8, 2.0, 3.0, 1.2, 1.3), (11.0, 0, -.8, 3.6, 2.9, 3.6, 2.0, 2.6),   # neck
           (16.0, 0, -.8, 4.6, 3.3, 3.7, 2.6, 3.4), (27.0, 0, -.6, 4.8, 3.3, 3.9, 2.8, 3.4),  # hold
           (31.0, 0, .5, 3.5, 2.4, 2.6, 2.2, 2.2), (35.7, 0, 1.8, 1.0, .5, .5, .7, .7))       # tail
    if variant == "blue":
        s.hull((.2, 0, -1.7, .7, .6, .4, .4, .5), (1.8, 0, -.5, 1.8, 1.7, .6, .8, 1.2),       # bubble canopy
               (4.2, 0, .3, 2.1, 2.3, .6, 1.0, 1.5), (6.6, 0, .6, 1.9, 2.0, .6, .9, 1.4),
               (8.6, 0, .8, 1.0, .8, .5, .6, .8))
    else:
        s.hull((1.2, 0, -1.0, .6, .3, .2, .3, .5), (4.0, 0, .2, 1.1, 1.3, .4, .6, 1.0),       # canopy
               (8.6, 0, 1.0, 1.0, .7, .4, .6, .9))
    s.wing((1.3, -3.2, 4.0, 10.6, .7), (9.4, -3.2, 5.0, 9.0, .45))                             # stub wings
    s.fin(9.6, -6.1, 1.0, 6.2, 4.4, 0, 3.6, 11.0, .5)                                          # end plates
    s.tube(9.6, -5.6, (-.2, .25), (3.0, .3), sides=4, mirror=True)                              # guns
    s.tube(11.0, 1.2, (21.0, 1.1), (23.0, 2.1), (27.0, 2.1), (31.5, 1.6), (33.8, 1.1),         # pods
           flat=1.15, mirror=True)
    s.box(6.6, 1.2, 23.8, 29.5, 4.8, 1.5, mirror=True)                                          # pylons
    s.box(3.4, 2.9, 22.0, 33.5, 2.2, 1.1, .7, mirror=True)                                      # deck fairings
    if variant in ("red", "blue"):
        s.hull((15.0, 4.6, -2.0, .4, .7, .7, .3, .3), (16.3, 4.6, -2.0, .7, 1.5, 1.5, .5, .5), # flank hatches
               (17.6, 4.6, -2.0, .4, .7, .7, .3, .3), mirror=True)
    if variant == "red":
        s.hull((12.6, 0, 2.9, .9, .9, .3, .6, .6), (13.6, 0, 2.9, 1.9, 1.0, .3, 1.3, 1.4),    # beacon disc
               (15.4, 0, 2.9, 1.9, 1.0, .3, 1.3, 1.4), (16.4, 0, 2.9, .9, .9, .3, .6, .6))
    else:
        s.hull((12.4, 0, 2.9, .6, .4, .4, .3, .5), (14.0, 0, 3.0, 1.1, 1.25, .5, .6, .9),     # turret
               (16.6, 0, 2.9, .9, .8, .4, .5, .7))
        s.tube(0, 3.4, (9.8, .18), (12.8, .2), sides=4)
    if variant == "steel":
        s.tube(0, 1.8, (35.2, .3), (36.4, .22), sides=4)                                        # tail gun
        s.box(5.5, -1.2, 14.5, 17.0, 1.6, 1.0, mirror=True)                                     # door gun mounts
        s.tube(6.4, -1.2, (11.8, .22), (14.8, .25), sides=4, mirror=True)


def cutlass_red(s: Ship) -> None:
    """The ambulance Cutlass: a round beacon on the back instead of the turret."""
    cutlass(s, "red")


def cutlass_blue(s: Ship) -> None:
    """The police Cutlass: a round bubble canopy."""
    cutlass(s, "blue")


def cutlass_steel(s: Ship) -> None:
    """The military Cutlass: door guns on both flanks and a tail gun."""
    cutlass(s, "steel")


SHIPS = {"drak-buccaneer": buccaneer, "drak-caterpillar": caterpillar, "drak-corsair": corsair,
         "drak-clipper": clipper,
         "drak-cutter": cutter, "drak-cutter-scout": cutter_scout, "drak-cutter-rambler": cutter_rambler,
         "drak-dragonfly-black": dragonfly, "drak-dragonfly-starkitten-edition": dragonfly,
         "drak-dragonfly-yellowjacket": dragonfly, "drak-golem": golem, "drak-golem-ox": golem_ox,
         "drak-herald": herald, "drak-pitbull": pitbull,
         "drak-command-module": command_module, "drak-ironclad": ironclad, "drak-ironclad-assault": ironclad,
         "drak-kraken": kraken, "drak-kraken-privateer": kraken, "drak-marauder": marauder,
         "drak-vulture": vulture,
         "drak-cutlass-black": cutlass, "drak-cutlass-red": cutlass_red, "drak-cutlass-blue": cutlass_blue,
         "drak-cutlass-steel": cutlass_steel}
