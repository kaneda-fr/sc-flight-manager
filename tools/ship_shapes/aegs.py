"""Aegis Dynamics."""
from functools import partial

from ship_kit import Ship


def avenger(s: Ship) -> None:
    """A fat blended delta: drooping wings, upturned tips, two canted tail fins."""
    s.hull((1.8, 0, -.6, .35, .25, .25, .2, .2), (4.0, 0, 0, 1.7, 1.2, 1.1, .7, 1.0),           # fuselage
           (6.0, 0, .2, 2.3, 1.9, 1.9, .8, 1.4), (10, 0, .4, 2.6, 2.6, 2.2, 1.2, 1.8),
           (17, 0, .4, 2.8, 1.9, 1.9, 1.4, 2.0), (23.6, 0, .6, 2.4, 1.0, 1.0, 1.4, 1.8))
    s.hull((3.8, 0, 1.0, .5, .2, .2, .3, .4), (6.0, 0, 1.9, .9, .7, .3, .5, .7),                # canopy
           (9.0, 0, 2.4, .7, .5, .4, .4, .6))
    s.wing((2.0, .4, 5.0, 23.8, 1.5), (4.4, -.3, 10.0, 22.8, .9), (7.2, -1.2, 15.2, 21.8, .5),
           (8.4, -1.55, 18.0, 21.5, .3))
    s.fin(8.25, -1.55, 18.0, 21.5, 1.5, .15, 20.3, 21.8)                                        # tip
    s.fin(1.9, 1.8, 17.0, 22.6, 2.3, 1.0, 21.0, 23.0)                                           # tail
    s.tube(0, -1.2, (0, .2), (3.6, .28), sides=6)                                               # nose gun


def gladius(s: Ship) -> None:
    """A slim light fighter: canards, swept wings with tip guns, twin engines, V tail."""
    s.hull((1.7, 0, -.3, .4, .3, .3, .25, .25), (4.5, 0, 0, 1.2, .9, 1.0, .6, .7),              # fuselage
           (7.0, 0, .1, 2.0, 1.0, 1.2, 1.0, 1.4), (12, 0, .2, 2.0, 1.1, 1.2, 1.1, 1.5),
           (16, 0, .3, 1.3, .8, .7, .7, .9), (21.3, 0, .4, .45, .35, .35, .3, .3))
    s.hull((3.2, 0, .5, .45, .2, .2, .3, .3), (5.0, 0, 1.0, .75, .45, .3, .4, .5),              # canopy
           (7.8, 0, 1.0, .5, .2, .3, .3, .4))
    s.wing((1.1, -.2, 4.4, 6.8, .25), (3.6, -.4, 5.9, 6.7, .1))                                 # canards
    s.wing((1.8, .1, 9.0, 20.2, .7), (4.7, -.2, 11.2, 17.0, .45), (8.4, -.7, 12.8, 15.3, .2))
    s.tube(2.6, 0, (13.0, .6), (14.5, .95), (19.0, .95), (21.0, .65), mirror=True)              # engines
    s.tube(8.5, -.7, (11.8, .18), (15.8, .18), sides=6, mirror=True)                            # tip guns
    s.fin(8.5, -1.6, 13.8, 15.4, 1.7, 0, 14.8, 15.6, .12)
    s.fin(1.5, 1.0, 15.3, 21.0, 2.4, 1.4, 18.6, 20.6)                                           # tail
    s.tube(0, -.95, (0, .16), (4.5, .25), sides=6)                                              # nose gun


def sabre(s: Ship) -> None:
    """A flat stealth fighter: two big round intakes and long drooping swept wings."""
    s.hull((0, 0, -.3, .35, .2, .2, .2, .2), (2.5, 0, 0, 1.0, .9, .7, .5, .6),                  # fuselage
           (6.0, 0, .1, 1.2, .9, .8, .6, .8), (10, 0, .1, 1.5, .9, .9, .9, 1.1),
           (19, 0, .2, 2.0, .8, .8, 1.2, 1.5), (23, 0, .3, 1.4, .45, .4, .9, 1.0))
    s.tube(3.6, -.1, (7.8, 1.25), (11, 1.3), (17, .95), (20.5, .55), mirror=True)               # intakes
    s.wing((1.2, 0, 10.5, 19.0, .7), (2.8, 0, 12.0, 18.5, .7))                                  # roots
    s.wing((4.4, -.1, 12.8, 18.6, .55), (12.3, -1.7, 19.6, 21.4, .2))
    s.wing((1.8, .3, 19.0, 22.4, .3), (3.9, .3, 22.0, 23.9, .15))                               # tailplane
    s.fin(1.5, .8, 16.5, 21.5, 1.7, 1.2, 20.8, 23.2)
    s.tube(2.6, -.4, (2.8, .14), (9.0, .22), sides=6, mirror=True)                              # guns


def eclipse(s: Ship) -> None:
    """A very wide flat flying wing with a triangular hole in each side."""
    s.hull((0, 0, -.5, .15, .1, .1, .1, .1), (3.0, 0, 0, 1.9, 1.1, 1.1, .8, 1.2),               # body
           (7.0, 0, .1, 3.4, 1.6, 1.5, 1.5, 2.3), (16, 0, .2, 3.6, 1.7, 1.3, 1.8, 2.5),
           (20.5, 0, .2, 2.6, .8, .6, 1.4, 1.8))
    s.wing((3.0, 0, 2.2, 17.2, 1.2), (6.0, -.2, 4.8, 17.2, .8))                                 # inner wing
    s.wing((6.0, -.2, 4.8, 12.5, .8), (10.8, -.55, 8.8, 12.8, .55))                             # front spar
    s.wing((10.8, -.55, 8.8, 18.8, .55), (12.2, -.65, 10.0, 20.0, .45), (15.4, -.85, 12.6, 19.3, .35),
           (18.45, -1.0, 15.3, 17.6, .2))                                                       # tips
    s.wing((10.9, -.55, 12.6, 15.8, .45), (5.9, -.2, 16.6, 20.0, .45))                          # rear strut


def vanguard(s: Ship) -> None:
    """A heavy fighter: long centre body, two engine booms with canted fins, thin swept wings."""
    s.hull((4.6, 0, -1.0, .35, .3, .3, .2, .2), (7.0, 0, -.3, 1.4, 1.3, 1.1, .7, .9),           # fuselage
           (11, 0, 0, 2.3, 2.7, 2.0, 1.0, 1.6), (18, 0, .2, 3.0, 2.8, 3.5, 1.4, 2.2),
           (25, 0, .4, 1.9, 1.7, 1.5, 1.0, 1.3), (31, 0, .6, 1.0, .7, .6, .6, .7))
    s.tube(0, -1.6, (0, .15), (3.5, .25), (7.5, .5), sides=6)                                   # nose guns
    s.wing((2.4, 0, 11.0, 22.0, 1.3), (5.0, 0, 13.0, 23.0, 1.0))                                # roots
    s.hull((10.2, 6.0, 0, 1.3, 1.2, 1.2, .8, .8), (14, 6.0, 0, 1.8, 1.6, 1.6, 1.0, 1.0),        # booms
           (28, 6.0, .4, 1.4, 1.2, 1.2, .8, .8), (37.8, 6.0, 1.4, .6, .6, .4, .4, .4), mirror=True)
    s.wing((7.4, -.2, 14.2, 22.8, .8), (19.0, -1.7, 21.5, 23.8, .25))
    s.fin(6.4, 1.2, 29.0, 38.0, 4.0, 4.8, 37.0, 41.7, .35)
    s.box(0, 3.9, 13.0, 16.0, 1.5, 1.7, .8)                                                    # turret


def hammerhead(s: Ship) -> None:
    """A wide flat gunship: split hammer bow, turrets on stubs at each side, engine blocks aft."""
    s.hull((0, 12, -.3, 8.6, 2.2, 2.6, 7.6, 7.6), (5, 12, 0, 9.3, 3.0, 3.4, 8, 8),              # bow prongs
           (20, 9.5, 0, 6.5, 3.2, 3.6, 5.2, 5.2), (40, 10, 0, 7.0, 3.5, 3.8, 5.5, 5.5), mirror=True)
    s.hull((40, 0, 0, 17, 3.5, 3.8, 14, 13), (68, 0, 0, 13.5, 3.8, 3.8, 10, 10),                # body
           (96, 0, 0, 6, 2.6, 2.4, 4, 4), (116.4, 0, -.5, 1.0, .5, .5, .6, .6))
    s.box(0, -2.0, 14, 40, 7.4, 2.0)                                                            # slot floor
    s.wing((14, 0, 8, 22, 2.6), (27, 0, 11, 18, 1.8))                                           # turret stubs
    s.wing((15, 0, 44, 70, 2.6), (30, 0, 52, 60, 1.8))
    for x, z in ((28.5, 9), (31.3, 50)):
        s.box(x, 0, z, z + 9, 4.6, 4.2, .85, mirror=True)                                       # turrets
        s.box(x, 0, z - 6, z, .9, .9, mirror=True)
    s.box(15.2, .3, 72, 97, 8.0, 5.6, .8, mirror=True)                                          # engines
    s.hull((48, 0, 4.0, 3.0, .8, .5, 2.0, 3.0), (60, 0, 4.6, 5.0, 2.4, 1.0, 3.0, 4.5),          # bridge
           (74, 0, 4.0, 3.0, 1.0, .8, 2.0, 2.6))
    s.box(0, 9.6, 57, 63, 4.0, 4.6, .7)                                                         # top turret
    s.hull((40, 0, -4.5, 3.0, 1.0, .8, 2.0, 2.0), (50, 0, -4.5, 5.0, 1.0, 2.6, 4.0, 3.0),        # keel
           (66, 0, -4.0, 3.0, 1.0, 1.0, 2.0, 2.0))


def redeemer(s: Ship) -> None:
    """A round-bellied gunship between two tall forked engine pods, V tail on a rising boom."""
    s.hull((0, 0, 0, .6, .5, .5, .4, .4), (3.5, 0, 0, 2.0, 1.4, 1.3, 1.0, 1.3),                 # body
           (8, 0, 0, 3.0, 3.0, 2.8, 1.6, 2.0), (17, 0, 0, 4.8, 4.8, 4.6, 2.6, 3.0),
           (28, 0, .5, 4.8, 4.6, 4.2, 2.6, 3.0), (33, 0, 2.2, 2.4, 2.2, 1.8, 1.4, 1.6),
           (48, 0, 7.3, .9, .8, .6, .6, .6))
    s.wing((4.0, 0, 14.5, 31, 2.4), (9.8, 0, 19, 25, 1.6))                                      # pylons
    s.box(10.8, 0, 17.5, 24, 1.9, 5.4, mirror=True)                                             # pod hubs
    for y in (6.3, -6.3):                                                                       # pod forks
        s.hull((22, 10.8, y * .2, 1.1, 1.8, 1.8, .8, .8), (29, 10.8, y * .62, 1.1, 1.5, 1.5, .8, .8),
               (36, 10.8, y, .7, .8, .8, .5, .5), mirror=True)
    s.hull((20, 0, 5.4, 1.6, .7, .7, 1.0, 1.0), (23, 0, 6.0, 1.9, 1.7, 1.0, 1.0, 1.4),          # turret
           (27, 0, 5.4, 1.4, .9, .7, .8, 1.0))
    s.wing((.8, 7.0, 41.5, 47, .5), (7.0, 8.6, 47, 50.5, .25))                                  # V tail
    s.tube(1.4, -2.2, (1.5, .25), (9, .25), sides=6, mirror=True)                               # nose guns


def retaliator(s: Ship) -> None:
    """A long bomber: broad flat cockpit, small canards, swept wings far aft, V fins."""
    s.hull((0, 0, 0, 1.8, .8, .8, 1.0, 1.4), (5, 0, .2, 4.4, 2.4, 2.0, 2.2, 3.0),               # fuselage
           (13, 0, .4, 7.2, 4.0, 2.6, 3.0, 5.0), (21, 0, .2, 5.0, 2.8, 2.0, 2.8, 4.0),
           (46, 0, .2, 5.2, 2.4, 2.0, 2.8, 4.0), (58, 0, .6, 3.4, 2.0, 1.4, 1.8, 2.4),
           (69.7, 0, 1.0, 1.0, .6, .6, .7, .7))
    s.wing((6.0, -.4, 10.5, 15.0, .7), (13.8, -1.0, 8.6, 10.2, .2))                             # canards
    s.hull((31, 8.4, -.6, 1.2, 1.0, 1.0, .7, .7), (36, 8.4, -.6, 2.0, 1.6, 1.6, 1.2, 1.2),      # engines
           (50, 8.4, -.4, 2.0, 1.6, 1.6, 1.2, 1.2), (60, 8.4, -.4, 1.0, .8, .8, .6, .6), mirror=True)
    s.wing((5.0, .2, 36, 53, 1.4), (21.25, -.4, 60.5, 65, .35))
    s.box(8.4, -.4, 58, 69.5, 2.0, 1.0, .35, mirror=True)                                       # prongs
    s.tube(8.4, -3.6, (30, .9), (44, .9), sides=6, mirror=True)                                 # slung pods
    s.fin(5.0, 1.8, 51, 62, 5.0, 7.5, 62, 67.5, .4)
    s.box(0, 4.8, 15, 19, 2.6, 2.0, .8)                                                         # turret


def sabre_flat(s: Ship, rear: str = "solid") -> None:
    """A flat stealth delta. Raven: a hole in each wing. Peregrine: a slot and a spike aft."""
    s.hull((0, 0, -.3, .3, .2, .2, .2, .2), (3.0, 0, 0, 1.0, .9, .9, .5, .6),                  # fuselage
           (8.0, 0, .1, 1.4, 1.5, 1.4, .7, 1.0), (17, 0, .1, 1.7, 1.2, 1.2, .9, 1.2),
           (23.6, 0, 0, .5, .3, .3, .3, .3))
    s.hull((7.0, 2.3, 0, .9, .7, .8, .8, .8), (9.0, 2.5, 0, 1.5, 1.0, 1.0, 1.1, 1.1),           # intakes
           (13, 2.3, 0, 1.0, .7, .7, .7, .7), mirror=True)
    if rear == "holes":
        s.wing((1.2, 0, 6.2, 19.0, .8), (2.6, 0, 5.8, 19.0, .8))                              # root
        s.wing((2.4, 0, 5.8, 12.4, .8), (5.4, -.2, 8.4, 12.4, .65))                             # front spar
        s.wing((5.4, -.2, 8.4, 17.4, .65), (6.8, -.35, 10.3, 16.0, .55))
        s.wing((6.3, -.3, 13.8, 17.0, .5), (1.2, 0, 17.8, 21.0, .6))                            # rear strut
    elif rear == "notch":
        s.wing((1.2, 0, 5.0, 21.0, .8), (4.0, -.1, 7.4, 19.0, .7))
        s.wing((4.0, -.1, 7.4, 13.8, .7), (6.8, -.35, 10.3, 16.0, .55))
        s.wing((6.4, -.3, 14.0, 16.2, .45), (5.2, -.15, 19.6, 20.2, .25))                       # spike
    else:
        s.wing((1.2, 0, 5.0, 21.3, .8), (5.4, -.2, 8.4, 17.4, .65), (6.8, -.35, 10.3, 16.0, .55))
    s.wing((6.8, -.35, 10.3, 16.0, .55), (9.4, -.95, 11.7, 13.4, .25))                          # tips
    s.fin(9.35, -.95, 11.7, 13.4, .65, .45, 12.9, 13.5, .12)
    s.tube(3.1, -.3, (4.3, .12), (9.0, .22), sides=6, mirror=True)                              # guns


def idris(s: Ship, railgun: bool = False) -> None:
    """A frigate: pointed flat hull, stacked engine pods far out on an open frame, arched bridge."""
    s.hull((0, 0, -2, 2, 2, 2, 1, 1), (31, 0, -2, 17.5, 9, 9, 12, 12), (62, 0, -2, 32, 12, 13, 24, 20),
           (125, 0, -2, 30, 12, 14, 22, 20), (165, 0, 0, 18, 9, 9, 12, 12), (196, 0, 2, 8, 4, 4, 5, 5))
    s.hull((188, 0, 3, 8, 3, 3, 5, 5), (200, 0, 3, 18, 4, 4, 11, 11), (218, 0, 3, 17, 4, 4, 10, 10),
           (233, 0, 3, 9, 2, 2, 5, 5))                                                          # stern
    s.wing((22, 1, 112, 134, 6), (50, 2, 160, 176, 4))                                          # frame
    s.wing((50, 2, 168, 188, 5), (12, 3, 196, 214, 5))
    for y in (10, -5):                                                                          # pods
        s.tube(57, y, (154, 4), (160, 6.3), (188, 6.3), (196, 4), mirror=True)
    s.box(53.5, 2, 166, 184, 10, 3, mirror=True)                                               # pod pylons
    s.tube(39, -7, (65, 3), (72, 6), (100, 6), (104, 4), mirror=True)
    s.box(31, -5, 78, 92, 12, 3, mirror=True)
    s.wing((45, 4, 160, 172, 3.5), (22, 17, 148, 160, 3.5), (0, 19, 144, 160, 4))               # arch
    s.hull((138, 0, 20, 5, 2, 2, 3, 3), (150, 0, 20, 10, 4, 3, 7, 7), (170, 0, 20, 7, 3, 3, 5, 5))
    s.fin(0, 5, 216, 222, 28, 0, 219, 221, 1.5, mirror=False)                                   # mast
    if railgun:                                                                                 # M
        s.hull((0, 0, -17, 3, 2, 2, 2, 2), (14, 0, -18, 6, 4, 4, 4, 4), (70, 0, -15, 7, 4, 5, 5, 5))


def javelin(s: Ship) -> None:
    """A destroyer: two long bow prongs, a spine of hull, four big engines and masts above and below."""
    s.hull((0, 18, 0, .8, .6, .6, .5, .5), (45, 17, 0, 7, 4, 4, 4, 4), (95, 16, 0, 9, 9, 9, 6, 6),
           mirror=True)                                                                         # prongs
    s.hull((82, 0, 0, 24, 11, 11, 16, 16), (135, 0, 0, 44, 17, 19, 22, 24), (270, 0, 0, 45, 19, 21, 22, 26),
           (335, 0, 0, 35, 21, 21, 20, 20), (400, 0, 0, 24, 18, 18, 16, 16))                    # hull
    s.wing((42, 0, 268, 350, 8), (80, 0, 322, 346, 3))                                          # side fins
    for y in (27, -27):                                                                         # engines
        s.tube(39, y, (355, 9), (375, 17), (440, 17), (469.8, 12), sides=6, mirror=True)
    s.box(68, 0, 362, 374, 62, 4, mirror=True)                                                  # pylons
    for x in (72, 100):                                                                         # outer pods
        s.tube(x, 0, (342, 5), (352, 9), (395, 9), (404, 6), sides=6, mirror=True)
    s.hull((230, 0, 24, 9, 5, 5, 6, 8), (255, 0, 27, 14, 10, 8, 8, 10), (295, 0, 24, 8, 4, 4, 5, 6))
    for height in (38, -38):                                                                    # masts
        s.fin(15, height * .5, 296, 322, height, 0, 312, 318, 2.5)


def nautilus(s: Ship) -> None:
    """A minelayer: a broad flat arrowhead with blades above and below, a drive pod on each side."""
    s.hull((0, 0, 0, 1.5, 1, 1, 1, 1), (20, 0, 0, 8, 3, 3, 3, 4), (37, 0, 0, 16, 4, 4, 5, 8),
           (57, 0, 0, 29, 5, 5, 8, 12), (90, 0, 0, 23, 5, 5, 10, 12), (104, 0, 0, 14, 4, 4, 8, 9),
           (125, 0, 0, 7, 2, 2, 4, 5))
    s.tube(32, 0, (68, 2), (72, 3.2), (92, 3.2), (95, 2), sides=6, flat=1.5, mirror=True)       # pods
    s.box(27, 0, 76, 86, 9, 3, mirror=True)
    s.box(24, 0, 46, 54, 5, 4, .8, mirror=True)                                                 # turrets
    s.fin(0, 4, 48, 92, 12, 0, 80, 98, 6, mirror=False)                                         # blades
    s.fin(0, -4, 50, 95, -11, 0, 76, 90, 6, mirror=False)


def reclaimer(s: Ship) -> None:
    """A salvage giant: tall boxy stern, and heavy claw blocks held out on arms at both sides."""
    s.hull((0, 0, -6, 4, 3, 3, 2, 2), (10, 0, -3, 9, 7, 8, 5, 5), (28, 0, 0, 14, 11, 12, 8, 8),
           (48, 0, 0, 17, 12, 19, 10, 10), (105, 0, 0, 17, 12, 17, 10, 10), (125, 0, -1, 15, 11, 11, 10, 10),
           (158, 0, 4, 12, 8, 8, 8, 8))                                                         # hull
    s.hull((78, 0, 12, 12, 2, 2, 9, 10), (102, 0, 15, 19, 15, 5, 12, 15),                       # stern box
           (155, 0, 14, 16, 13, 7, 11, 13))
    for z in (40, 57):                                                                          # arms
        s.box(27, 0, z, z + 9, 22, 5, mirror=True)
    s.box(44, -1, 34, 69, 13.4, 25, .92, mirror=True)                                           # claws
    s.box(33, 0, 72, 93, 12, 10, .9, mirror=True)
    s.box(22, 0, 79, 86, 12, 3, mirror=True)


def tiburon(s: Ship) -> None:
    """A rounded shark of a gunship: oval bow, turret arms, engine blocks and fins aft."""
    s.hull((0, 0, 0, 1.5, .8, .8, 1, 1), (5, 0, 0, 8, 2.5, 3, 5, 5), (19, 0, 0, 13.5, 4, 5, 8, 8),
           (42, 0, 0, 17.5, 5.5, 6.5, 10, 10), (68, 0, 0, 17, 5.5, 6.5, 10, 11), (96, 0, 0, 8, 3, 3, 5, 5),
           (120.9, 0, 0, 1, .5, .5, .5, .5))
    s.wing((15, 0, 50, 76, 3.5), (30, 0, 57, 66, 2))                                            # arms
    s.box(31.5, 0, 53, 68, 5, 5, .85, mirror=True)                                              # turrets
    s.tube(32, 0, (47, .7), (53, .9), sides=6, mirror=True)
    s.box(14.5, 0, 76, 104, 8, 6.5, .8, mirror=True)                                            # engines
    s.hull((45, 0, 6, 3, 1.5, 1, 2, 2.5), (54, 0, 7, 4, 4, 2, 2, 3), (66, 0, 6, 2.5, 1.5, 1, 1.5, 2))
    s.fin(13, 2, 80, 98, 7.5, 2, 93, 98, .8)                                                    # fins


def vulcan(s: Ship) -> None:
    """A stubby support ship: boxy body with side pods and a raised cockpit over the bow."""
    s.hull((2.5, 0, -.8, 3.6, 1.8, 1.8, 2.4, 2.4), (6, 0, -.3, 4.6, 2.6, 3.0, 3.0, 3.5),       # body
           (22, 0, -.2, 4.8, 3.0, 3.4, 3.0, 4.0), (31, 0, 0, 4.4, 3.0, 3.0, 3.0, 3.5),
           (38.5, 0, .5, 3.0, 1.5, 1.5, 2.0, 2.0))
    s.hull((2.0, 0, 2.0, 1.5, 1.2, .5, 1.0, 1.4), (6, 0, 3.4, 2.0, 1.9, 1.3, 1.3, 1.8),          # cockpit
           (11, 0, 2.5, 1.6, .7, .5, 1.0, 1.4))
    s.box(6.35, -1.0, 4, 17, 3.7, 6.8, .95, mirror=True)                                          # pods
    s.box(5.9, .2, 23, 33, 4.0, 4.0, .85, mirror=True)
    s.tube(2.0, -1.6, (0, .15), (3.0, .25), sides=6, mirror=True)                               # tools


SHIPS = {
    "aegs-avenger-stalker": avenger,
    "aegs-avenger-titan": avenger,
    "aegs-avenger-titan-renegade": avenger,
    "aegs-avenger-warlock": avenger,
    "aegs-eclipse": eclipse,
    "aegs-gladius": gladius,
    "aegs-gladius-dunlevy": gladius,
    "aegs-gladius-pirate-edition": gladius,
    "aegs-gladius-valiant": gladius,
    "aegs-hammerhead": hammerhead,
    "aegs-idris-m": partial(idris, railgun=True),
    "aegs-idris-p": idris,
    "aegs-javelin": javelin,
    "aegs-nautilus": nautilus,
    "aegs-reclaimer": reclaimer,
    "aegs-redeemer": redeemer,
    "aegs-retaliator": retaliator,
    "aegs-sabre": sabre,
    "aegs-sabre-comet": sabre,
    "aegs-sabre-firebird": sabre_flat,
    "aegs-sabre-peregrine": partial(sabre_flat, rear="notch"),
    "aegs-sabre-raven": partial(sabre_flat, rear="holes"),
    "aegs-sabre-raven-ex": partial(sabre_flat, rear="holes"),
    "aegs-tiburon": tiburon,
    "aegs-vanguard-harbinger": vanguard,
    "aegs-vanguard-hoplite": vanguard,
    "aegs-vanguard-sentinel": vanguard,
    "aegs-vanguard-warden": vanguard,
    "aegs-vulcan": vulcan,
}
