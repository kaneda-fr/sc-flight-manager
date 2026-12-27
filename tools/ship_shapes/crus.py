"""Crusader."""
from functools import partial

from ship_kit import Ship


def crus_intrepid(s: Ship) -> None:
    """The cockpit is off centre, to port; a gun to starboard balances it."""
    s.hull((0, 1.8, -.2, .75, .25, .35, .5, .5), (3.6, 1.8, .1, 1.35, 1.05, 1.2, .7, .9),       # cockpit
           (8.5, 1.3, .2, 2.3, 1.75, 1.9, 1.2, 1.5))
    s.hull((1.0, 1.8, .45, .5, .1, .2, .35, .4), (3.7, 1.8, 1.05, .8, .22, .3, .5, .6))        # canopy
    s.hull((5.8, .3, 0, 2.2, .9, 1.3, 1.4, 1.6), (9.5, 0, .2, 4.0, 1.9, 2.0, 2.2, 3.0),         # body
           (17, 0, .3, 4.6, 2.1, 2.1, 2.6, 3.6), (21.7, 0, .3, 4.3, 1.5, 1.7, 2.6, 3.4))
    s.wing((3.0, .1, 5.2, 21.5, 2.7), (5.6, 0, 9.5, 21.6, 2.3), (8.7, -.15, 15.0, 21.7, 1.7),
           (10.1, -.2, 17.2, 21.7, 1.1))
    s.box(3.0, .35, 21.5, 23.0, 3.4, 2.0, .85, mirror=True)                                     # engines
    s.hull((11.3, 0, 2.2, .9, .35, .3, .5, .9), (13.5, 0, 2.3, 1.2, .55, .4, .8, 1.2),          # turret
           (19.5, 0, 2.2, .9, .4, .4, .5, .9))
    s.fin(2.6, 1.9, 17.4, 20.6, 1.3, .9, 18.9, 20.4)
    s.hull((6.2, -2.2, .5, .5, .45, .45, .3, .3), (12.5, -2.2, 1.5, .7, .7, .6, .4, .5))        # gun
    s.tube(-2.2, .5, (2.0, .2), (6.4, .2), sides=6)


def crus_hercules(s: Ship, gunship: bool = False) -> None:
    """A huge drooping delta, two nacelles reaching ahead of its tips and twin notched tails."""
    s.hull((0, 0, 1.0, .7, .6, .6, .3, .3), (7, 0, 1.5, 3.8, 3.2, 2.0, 1.6, 2.0),             # body
           (20, 0, 1.5, 7.0, 4.6, 3.2, 2.5, 4.0), (34, 0, 1.0, 11, 6.0, 7.0, 3.0, 4.0),
           (52, 0, 0, 13.5, 9.5, 12, 3.5, 4.5), (65, 0, 1, 13.5, 10, 10, 4.0, 4.5),
           (75, 0, 2, 10, 7.0, 6.0, 4.0, 6.0), (80, 0, 3, 4.5, 4.0, 3.0, 2.5, 2.5))
    s.wing((8, 2.0, 24, 74, 6.0), (16, -.2, 35, 72, 4.0), (27, -3.8, 47, 67, 2.0), (35, -7.4, 51, 65, 1.0))  # wings
    s.tube(23.8, -4.9, (33, 3.6), (35, 4.6), (53, 4.6), (56, 3.4), flat=.62, mirror=True)     # nacelles
    s.hull((66, 17.5, 1.5, 3.2, 1.8, 1.8, 2.0, 2.0), (80, 18, 4.0, 3.0, 1.1, 1.1, 2.0, 2.0),  # tail booms
           (93, 18, 5.6, 2.8, .5, .5, 2.0, 2.0), mirror=True)
    s.wing((11, 5.6, 86, 94, .8), (16, 5.6, 78, 94, 1.0), (23, 5.6, 82, 93.5, .6))             # notched tail planes
    s.fin(20, 4.5, 80, 93, 4.5, 1.8, 87, 94, thick=.8)                                        # tail blades
    s.box(5.5, -.5, 74, 81, 4.5, 4.0, .8, mirror=True)                                        # engines
    s.hull((2.0, 0, 2.6, 1.3, .3, .4, .7, 1.0), (6, 0, 4.2, 2.0, .8, .9, 1.1, 1.6),           # cockpit
           (12, 0, 4.8, 1.6, .4, .9, .8, 1.3))
    if gunship:
        s.box(0, -2.0, 3, 10, 1.0, 1.0)                                                       # nose gun
        s.box(15, -4.5, 49, 54, 1.2, 8, mirror=True)                                        # turret struts
        s.tube(15, -9.5, (47, 1.0), (49.5, 2.2), (54, 2.2), (56.5, 1.0), sides=6, mirror=True) # belly turrets
        s.box(15, -9.5, 41, 47, .8, .8, mirror=True)                                           # their barrels


def crus_spirit(s: Ship, turret: bool = False, gallery: bool = False) -> None:
    """A flat dart with a forked tail and two broad clipped wings outboard of long engine nacelles."""
    s.hull((0, 0, 0, 1.8, .4, .4, 1.0, 1.0), (5, 0, .2, 2.6, 1.3, 1.2, 1.5, 1.6),             # fuselage
           (17, 0, .4, 3.7, 2.8, 2.6, 2.2, 2.4), (30, 0, .6, 4.5, 2.9, 2.8, 2.6, 2.8),
           (40, 0, .9, 4.5, 2.2, 1.6, 2.8, 2.6))
    s.hull((38, 2.8, 2.6, 1.6, .9, .8, 1.0, .9), (46.7, 2.6, 3.1, 1.2, .5, .4, .8, .7), mirror=True)  # tail fork
    s.hull((16, 7.6, -1.2, .4, .4, .4, .2, .2), (25, 7.8, -1.3, 1.8, 1.3, 1.4, 1.2, 1.2),     # nacelles
           (42, 7.8, -1.3, 1.8, 1.2, 1.3, 1.3, 1.3), mirror=True)
    s.wing((3.5, .3, 18, 37, 1.6), (6.8, -.4, 22, 39, 1.2))                                   # roots
    s.wing((9.0, -.8, 20, 41.5, 1.3), (18, -1.5, 28.5, 39.5, .8), (22.6, -1.8, 30, 38, .5))   # wings
    s.fin(9.4, -.4, 27, 33, 2.3, .9, 32, 33.5)                                                # blades
    if turret:
        s.tube(0, 3.7, (23.5, 1.0), (24.5, 1.7), (26.5, 1.7), (27.5, 1.0), flat=.35)
    if gallery:
        s.hull((19, 0, 3.3, 1.3, .2, .3, .7, 1.1), (23, 0, 3.6, 1.8, 1.2, .5, 1.0, 1.5),
               (29, 0, 3.5, 1.5, .5, .4, .9, 1.3))                                            # raised lounge


def crus_genesis(s: Ship) -> None:
    """A long liner's body, small swept canards and huge crescent wings whose tips point forward."""
    s.hull((0, 0, -.5, 2.9, 2.0, 2.0, 1.6, 1.8), (9, 0, 0, 4.7, 3.6, 3.6, 2.2, 3.0),          # fuselage
           (26, 0, .5, 6.6, 6.5, 5.0, 2.8, 4.4), (50, 0, 1.5, 9.8, 10.0, 6.5, 3.2, 6.0),
           (68, 0, 1.5, 11, 8.0, 7.5, 3.5, 7.0), (79, 0, 2.0, 10, 5.5, 5.0, 4.0, 6.5),
           (85, 0, 2.0, 4.0, 2.5, 2.5, 2.0, 2.5))
    s.wing((4.0, .5, 7, 19, 1.0), (10, 1.0, 11.5, 17.5, .7), (16.3, 1.8, 15.5, 17, .3))       # canards
    s.wing((9, 1.5, 46, 82, 3.0), (20, 1.5, 57, 73, 1.8), (31, 2.2, 58, 65, 1.1),             # wings
           (41.5, 3.6, 53, 54.5, .4))


def crus_ares(s: Ship, ion: bool = False) -> None:
    """A wide, flat, drooping delta with the big gun slung along the starboard side of the cockpit."""
    s.hull((.8, 0, .4, .8, .4, .4, .4, .5), (5, 0, .5, 1.25, 1.2, 1.3, .6, .8),               # fuselage
           (13, 0, .6, 1.4, 2.0, 2.0, .8, 1.0), (25.5, 0, .7, 1.4, 1.4, 1.1, .9, 1.0))
    s.hull((13.5, 4.2, .5, 1.0, .9, .9, .6, .6), (17, 4.3, .6, 1.6, 1.6, 1.2, 1.1, 1.0),      # engines
           (26.5, 4.3, .8, 1.4, 1.1, .9, 1.0, .9), mirror=True)
    s.wing((1.2, .4, 3, 23, 1.6), (5.6, 0, 7, 21, 1.1), (8.0, -.6, 10, 21, .9))               # wings
    s.wing((8.0, -.6, 10, 25.3, .9), (10.5, -1.2, 12, 24, .7), (14.9, -2.5, 16.5, 19.5, .3))
    s.box(-4.1, 1.5, 6, 15.5, 1.7, 1.5)                                                       # gun body
    if ion:
        s.tube(-4.1, 1.5, (0, .12), (6, .6), sides=6)                                         # lance
    else:
        s.tube(-4.1, 1.5, (0, .55), (6, .55), sides=6)                                        # rotary barrels


def crus_mercury(s: Ship) -> None:
    """A broad arrowhead with drooping wings, a long nose and turrets above and below."""
    s.hull((0, 0, 0, 1.6, .5, .5, .9, 1.0), (9, 0, .7, 2.6, 2.0, 2.2, 1.5, 1.6),              # spine
           (28, 0, 1.3, 3.8, 6.0, 4.6, 2.2, 3.0), (36, 0, 1.6, 4.0, 5.4, 4.4, 2.4, 3.0))
    s.hull((36, 0, -.6, 6.5, 1.4, 2.4, 6.2, 3.4), (50, 0, -.4, 6.5, 1.4, 1.8, 6.2, 3.0))     # sunken engine deck
    s.box(2.4, 1.6, 40, 51, 2.4, 2.4, mirror=True)                                            # engines on it
    s.wing((2.0, 1.0, 5, 36, 4.4), (6.5, .6, 7, 36, 4.3))                                     # forward wing roots
    s.wing((6.5, .8, 7, 54, 4.6), (11.5, -.2, 10, 54, 4.0), (16, -1.8, 27, 50, 2.4),          # wings
           (20.5, -3.3, 29, 46, 1.2), (25, -5.0, 31, 33.5, .4))
    s.wing((-2.0, .8, 1.5, 24, 1.8), (-9.0, .2, 5, 24, 1.0), mirror=False)                    # starboard chine
    s.box(0, 8.2, 31, 35.5, 2.2, 1.0)                                                         # turret neck
    s.box(0, 9.4, 30, 35, 3.0, 1.4, .7)                                                       # top turret
    s.box(0, -4.9, 29, 33.5, 2.6, 2.6, .7)                                                    # belly turret


SHIPS = {"crus-intrepid": crus_intrepid, "crus-a1-spirit": partial(crus_spirit, turret=True),
         "crus-c1-spirit": crus_spirit, "crus-e1-spirit": partial(crus_spirit, gallery=True),
         "crus-genesis": crus_genesis, "crus-ares-inferno": crus_ares,
         "crus-ares-ion": partial(crus_ares, ion=True), "crus-mercury-star-runner": crus_mercury,
         "crus-a2-hercules": partial(crus_hercules, gunship=True), "crus-c2-hercules": crus_hercules,
         "crus-m2-hercules": crus_hercules}
