"""Consolidated Outland."""
from functools import partial

from ship_kit import Ship


def cnou_mustang(s: Ship, guns: bool = True, missiles: bool = False) -> None:
    """A long glass nose between two high engine pods; forward-swept wings that droop, tip rails aft."""
    s.hull((.9, 0, .1, .35, .2, .25, .2, .2), (3.5, 0, .4, .9, .8, .9, .5, .6),               # nose
           (7.5, 0, .5, 1.3, 1.2, 1.5, .7, .9), (13, 0, .7, 1.4, 1.4, 1.7, .8, 1.0),
           (18.5, 0, 1.1, 1.1, 1.0, .9, .7, .7))
    s.hull((1.6, 0, .55, .45, .15, .2, .2, .35), (5.0, 0, 1.2, .85, .6, .3, .35, .7),          # canopy
           (8.0, 0, 1.6, .55, .45, .3, .3, .4))
    s.hull((7.4, 2.5, 1.8, .4, .4, .4, .2, .2), (11, 3.0, 2.2, 1.2, 1.2, 1.0, .8, .7),         # engine pods
           (17, 3.0, 2.4, 1.2, 1.1, .9, .9, .7), (21.8, 3.0, 2.6, .95, .65, .55, .7, .6), mirror=True)
    s.wing((1.0, 1.3, 7.8, 14.5, 1.0), (2.3, 1.9, 9.0, 14.5, .9))                             # shoulders
    s.wing((3.8, 1.4, 8.3, 14.6, .7), (8.9, -1.7, 6.0, 9.0, .3))                               # wings
    s.box(8.9, -1.7, 7.6, 13.8, .25, .35, .5, mirror=True)                                     # tip rails
    s.wing((3.8, 2.5, 16.8, 19.8, .35), (6.9, 3.4, 20.2, 21.1, .2))                            # tail planes
    if guns:
        s.box(.55, -.45, -.1, 3.2, .3, .3, mirror=True)
    if missiles:
        for x, y in ((5.8, -.3), (7.2, -1.15)):
            s.tube(x, y, (7.0, .1), (7.8, .32), (10.2, .32), sides=6, mirror=True)


def cnou_nomad(s: Ship) -> None:
    """A sharp faceted wedge of a body, a small glass nose, an open bed aft between raked blades."""
    s._skin([[(0, groove, z), (sx, sy, z), (half, .6, z), (fx, fy, z), (0, keel, z),           # body facets
              (-fx, fy, z), (-half, .6, z), (-sx, sy, z)]
             for z, half, sx, sy, groove, fx, fy, keel in (
                 (1.3, 3.5, 1.8, 2.1, 1.7, 1.2, -.7, -1.0), (8.2, 8.8, 3.9, 3.3, 2.4, 3.2, -2.0, -2.8),
                 (10.6, 9.35, 4.0, 3.6, 2.7, 3.2, -2.2, -3.0), (14.0, 7.3, 3.7, 3.7, 2.9, 3.2, -2.0, -2.8),
                 (17.6, 3.8, 3.2, 3.4, 2.8, 2.6, -1.4, -2.1))], False)
    s.hull((0, 0, .8, .65, .9, 1.0, .35, .35), (2.2, 0, 1.0, 1.1, 1.7, 1.4, .6, .5),          # cockpit
           (7.0, 0, 2.4, 1.0, 1.0, 1.0, .5, .5))
    s.wing((6.8, .6, 11.8, 14.4, .5), (8.3, .6, 15.2, 16.0, .2))                             # tip spurs
    s.hull((17.4, 0, 0, 3.8, .6, 1.6, 3.6, 2.0), (24.4, 0, 0, 2.9, .4, .8, 2.6, 2.0))         # bed
    s.box(3.1, 1.6, 17.5, 23.8, .8, 2.0, .6, mirror=True)                                     # bed walls
    s.box(0, 1.8, 23.0, 23.8, 5.6, .5)                                                        # tail frame
    s.wing((3.4, 2.4, 18.5, 22.5, .35), (6.0, 5.1, 25.0, 25.9, .15))                          # blades
    s.box(0, 3.9, 12.5, 16.5, .5, .5)                                                         # top gun


def cnou_pioneer(s: Ship) -> None:
    """A colossal flat building deck with two prongs, a port boom and a raised aft platform."""
    s.hull((8, 0, 6, 25, 10, 8, 25, 18), (120, 0, 6, 27, 12, 11, 27, 20), (200, 0, 6, 29, 12, 14, 29, 20))  # deck
    s.box(33, 9, 0, 125, 13, 10, mirror=True)                                                 # prongs
    s.wing((-26, 6, 60, 200, 14), (-63, 6, 128, 196, 12), mirror=False)                       # starboard flank
    s.box(-43, 15, 132, 176, 33, 9)                                                           # housing
    s.box(55, 3, 55, 232, 17, 14)                                                             # port boom
    s.hull((196, 6, 4, 42, 10, 12, 38, 30), (230, 6, 4, 57, 13, 14, 50, 36),                  # stern block
           (247, 4, 4, 34, 8, 9, 30, 24))
    for x, z in ((46, 40), (62, 188), (62, 216)):
        s.box(x, -1, z, z + 14, 13, 25, .9, mirror=True)                                      # thrusters
    s.box(0, 21, 200, 222, 20, 10)                                                            # platform stem
    s.box(4, 28, 185, 232, 84, 4)                                                             # platform
    s.box(24, 35, 210, 213, 2.5, 12, mirror=True)                                             # masts


SHIPS = {f"cnou-mustang-{name}": partial(cnou_mustang, **kw) for name, kw in (
    ("alpha", {}), ("alpha-vindicator", {}), ("beta", {}), ("delta", {"missiles": True}),
    ("gamma", {"guns": False}), ("omega", {"guns": False}))}
SHIPS |= {"cnou-nomad": cnou_nomad, "cnou-pioneer": cnou_pioneer}
