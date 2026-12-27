"""Anvil."""
from functools import partial
from math import cos, pi, sin

from ship_kit import Ship


def _disc(s: Ship, x, y, z, radius, high, top=.8, sides=10, mirror=False) -> None:
    """A round, flat volume lying level: turret rings, dishes, domes."""
    s._skin([[(x + radius * k * cos(2 * pi * i / sides), y + h, z + radius * k * sin(2 * pi * i / sides))
              for i in range(sides)] for h, k in ((0, 1), (high, top))], mirror)


def anvl_arrow(s: Ship) -> None:
    """A pointed cranked delta with a V tail reaching behind it."""
    s.hull((0, 0, 0, .12, .1, .1, .08, .08), (2.2, 0, .1, .65, .55, .35, .3, .4),                # nose
           (5.0, 0, .2, 1.1, 1.0, .7, .4, .7), (8.5, 0, .3, 1.8, 1.0, 1.0, .8, 1.0),
           (13.8, 0, .4, 1.1, .7, .6, .7, .7))
    s.wing((.8, .4, 3.6, 12.6, .7), (2.2, .4, 6.3, 11.3, .5), (6.0, .15, 13.1, 15.0, .14))       # wings
    s.fin(1.6, .7, 10.6, 14.0, 1.8, 2.7, 15.8, 17.8, .25)                                        # V tail
    s.tube(0, .55, (12.2, .75), (14.2, .6))                                                      # engine


def anvl_gladiator(s: Ship) -> None:
    """A bomber with a round bay on its back, drooped wing tips and raised tail planes."""
    s.hull((2.0, 0, -.1, .55, .35, .45, .35, .4), (5.0, 0, .1, 1.2, 1.1, 1.1, .6, .9),           # cockpit
           (9.0, 0, .2, 2.0, 1.2, 1.5, 1.0, 1.4), (14.0, 0, .2, 3.2, .9, 1.7, 2.4, 2.2),
           (18.5, 0, .3, 2.0, .8, 1.0, 1.4, 1.4))
    s.hull((4.6, 0, 1.0, .5, .1, .2, .35, .4), (6.6, 0, 1.3, .75, .65, .3, .4, .6),              # canopy
           (9.2, 0, 1.3, .6, .3, .3, .35, .5))
    s.tube(0, -.15, (0, .06), (2.2, .12), sides=4)                                              # nose probe
    _disc(s, 0, .8, 13.2, 3.2, .9)                                                               # bay ring
    s.box(2.7, .1, 8.0, 14.0, 1.6, 1.6, .9, mirror=True)                                         # intakes
    s.wing((3.2, .2, 6.0, 13.2, .7), (8.0, .2, 10.0, 12.6, .35), (10.35, -1.9, 11.2, 12.2, .12)) # wings
    s.wing((2.4, .6, 15.0, 18.8, .5), (4.0, 1.5, 15.6, 19.5, .35), (6.2, 2.5, 17.6, 22.36, .15)) # tail planes
    s.tube(1.4, .4, (16.5, .85), (20.0, .65), sides=6, mirror=True)                              # engines


def anvl_hawk(s: Ship) -> None:
    """A thin body, long swept drooping wings and two blades raked down behind."""
    s.hull((0, 0, 0, .15, .1, .1, .1, .1), (3.0, 0, .1, .95, .8, .6, .5, .6),                    # cockpit
           (7.0, 0, .2, 1.5, 1.3, 1.3, .7, 1.0), (11.0, 0, .9, .9, .9, .8, .5, .6),
           (16.5, 0, 2.4, .65, .45, .45, .4, .4))                                                # raised tail
    s.wing((1.0, .2, 2.4, 9.0, .8), (5.2, -.4, 5.2, 8.4, .5), (11.45, -1.8, 9.8, 10.7, .14))     # wings
    s.wing((1.1, -.3, 7.0, 11.5, .5), (2.8, -1.8, 8.6, 15.0, .35), (4.3, -3.9, 12.0, 17.0, .2))  # blades
    s.box(2.1, .5, 5.5, 11.0, .9, .9, .8, mirror=True)                                           # guns
    s.box(1.2, .2, 9.0, 12.5, 1.2, 1.3, .85, mirror=True)                                        # engines


def anvl_hurricane(s: Ship) -> None:
    """A broad arrowhead with long nose guns, a big turret behind and two rear engines."""
    s.hull((2.8, 0, 0, .35, .2, .25, .25, .25), (7.0, 0, .1, 1.4, .8, .7, .7, 1.0),              # nose
           (12.0, 0, .1, 2.8, 1.2, 1.6, 1.4, 2.0), (18.0, 0, .1, 3.3, 1.2, 1.4, 2.0, 2.4),
           (20.0, 0, .1, 2.4, .7, .7, 1.6, 1.8))
    s.wing((1.4, 0, 6.2, 18.6, .7), (4.2, 0, 11.6, 18.0, .55), (7.4, -.1, 14.6, 18.0, .35),      # wings
           (9.13, -1.4, 16.0, 18.4, .2))
    s.tube(.95, -.2, (0, .17), (6.0, .2), sides=5, mirror=True)                                  # nose guns
    _disc(s, 0, 1.0, 15.0, 2.3, .8)                                                              # turret
    s.box(0, 2.3, 13.2, 16.6, 1.8, 1.0, .9)
    s.tube(.75, 2.6, (11.4, .14), (15.0, .14), sides=4, mirror=True)
    s.tube(2.5, .2, (17.8, .95), (22.3, .8), mirror=True)                                        # engines
    s.fin(3.6, .3, 18.8, 21.6, 1.3, .7, 21.0, 23.35)                                             # tail fins


def anvl_hornet(s: Ship, mk2=False, super_=False, tracker=False, gun=False) -> None:
    """A ring on the back, drooped wings and two raised tail booms joined by a bar."""
    nose = (-1.5 if mk2 else -2.7) if super_ else 0                                              # two-seater: longer
    if mk2:                                                                                      # pointed nose
        s.hull((nose, 0, -.4, .3, .2, .25, .2, .2), (4.3, 0, -.1, 1.05, .9, .9, .55, .7),
               (8.5, 0, 0, 1.5, 1.3, 1.1, .9, 1.1), (13.0, 0, .1, 2.0, 1.0, 1.0, 1.3, 1.4),
               (18.0, 0, .2, 1.3, .7, .7, .8, .9))
        s.box(1.95, -.3, 5.4, 9.8, .9, 1.2, 1.25, mirror=True)                                   # intakes
    else:                                                                                        # square nose
        s.hull((nose, 0, -.45, .65, .35, .4, .45, .5), (4.3, 0, -.1, 1.15, .95, .95, .65, .8),
               (8.5, 0, 0, 1.5, 1.3, 1.1, .9, 1.1), (13.0, 0, .1, 2.0, 1.0, 1.0, 1.3, 1.4),
               (18.0, 0, .2, 1.3, .7, .7, .8, .9))
        s.box(2.3, -.3, 4.6, 9.4, 1.8, 1.5, .9, mirror=True)                                     # intakes
    end = 9.4 if super_ else 7.6                                                                 # canopy, two seats
    s.hull((2.6, 0, .55, .45, .1, .2, .3, .4), (4.8, 0, .85, .75, .55, .3, .4, .6),
           (end, 0, 1.0, .65, .4, .3, .35, .5))
    wide = 1.11 if super_ else 1.0
    if tracker:
        _disc(s, 0, 1.0, 11.0, 3.4, 2.2 if not mk2 else 1.4, .75)                                # radar dome
        if mk2:
            s.box(3.6, 1.2, 10.3, 11.7, .8, .8, mirror=True)
        else:
            _disc(s, 0, -2.2, 10.5, 1.5, 1.1)
    else:
        _disc(s, 0, 1.0, 10.8, 3.4, .8, .85)                                                     # ring
    if super_ or gun:                                                                            # turret
        s.box(0, 2.15, 9.8, 12.4, 1.6, .8, .85)
        s.tube(.55, 2.35, (7.6, .15), (10.0, .15), sides=4, mirror=True)
    s.wing((1.8, .1, 4.2, 10.0, .4), (4.1 * wide, -.1, 7.4, 9.4, .15))                           # strakes
    s.wing((2.8, 0, 7.4, 14.0, .6), (6.0 * wide, -.3, 9.2, 13.0, .4),                            # wings
           (10.8 * wide, -1.0, 10.8, 12.3, .18))
    s.tube(10.3 * wide, -1.3, (9.4, .2), (12.2, .2), sides=4, mirror=True)                       # tip guns
    rise = 2.9 if mk2 else 3.35                                                                  # Mk I booms stand higher
    s.fin(2.4, .5, 11.0, 16.5, rise, 1.1, 19.8, 22.5 if mk2 else 22.55, .55)                      # booms
    s.wing((0, rise + (.1 if mk2 else .2), 19.0, 20.2, .25), (3.35, rise + .2, 19.0, 20.4, .25))              # bar
    s.box(.75, .1, 17.0, 20.0, 1.3, 1.2, .8, mirror=True)                                        # engines


def anvl_f8c(s: Ship) -> None:
    """Two long prongs beside the nose, wide swept wings and a framed, open tail."""
    s.hull((0, 0, 0, .15, .1, .1, .1, .1), (3.0, 0, .1, 1.0, .9, .6, .5, .7),                    # cockpit
           (8.0, 0, .2, 2.4, 1.5, 1.1, 1.0, 1.6), (16.0, 0, .2, 3.0, 1.4, 1.3, 1.8, 2.0),
           (20.5, 0, .3, 2.0, 1.0, .9, 1.2, 1.4))
    s.wing((1.1, -.1, .4, 10.0, .45), (3.6, -.2, 7.8, 10.8, .2))                                 # prongs
    s.wing((2.6, .1, 9.0, 19.0, .9), (6.2, -.2, 12.6, 17.0, .55), (12.8, -1.0, 18.2, 19.6, .16)) # wings
    s.wing((8.8, -.4, 15.4, 17.0, .35), (6.2, .2, 22.4, 24.0, .35))                              # frame
    s.wing((6.2, .2, 22.4, 24.0, .35), (2.0, .6, 22.4, 24.0, .35))
    s.fin(2.6, .9, 16.5, 21.0, 2.2, 1.7, 21.2, 23.4, .3)                                         # tail fins
    s.fin(2.0, -.6, 17.0, 20.5, -2.0, .5, 20.0, 21.5, .25)
    _disc(s, 0, 1.6, 14.0, 1.9, .9)                                                              # turret
    s.box(1.5, .3, 19.5, 22.8, 1.5, 1.2, .8, mirror=True)                                        # engines


def anvl_legionnaire(s: Ship) -> None:
    """A fat boarding hull carried between four upright engine pods, the aft pair held high."""
    s.hull((0, 0, -1.2, 2.2, 1.6, 2.0, 1.6, 1.8), (5.0, 0, -.6, 5.8, 3.4, 3.4, 3.0, 4.0),        # hull
           (13.0, 0, 0, 7.0, 4.0, 3.6, 3.6, 4.6), (19.0, 0, .6, 4.0, 2.8, 2.2, 2.4, 2.8))
    s.hull((18.0, 0, 1.8, 3.0, 1.4, 1.4, 1.8, 1.8), (27.0, 0, 3.4, 1.8, 1.1, .9, 1.1, 1.1))      # neck
    s.box(0, -.7, -.3, 2.5, 3.4, 2.8, 1.1)                                                       # ramp nose
    s.box(5.0, -2.2, .5, 6.5, 2.2, 2.4, 1.1, mirror=True)                                        # chin pods
    s.box(10.4, -.6, 7.0, 16.0, 3.0, 6.6, .95, mirror=True)                                      # fore pods
    s.wing((6.0, 0, 8.5, 15.0, 1.1), (9.0, -.4, 9.5, 14.0, .9))
    s.box(8.6, 4.2, 23.0, 32.0, 2.8, 4.8, .9, mirror=True)                                       # aft pods
    s.wing((1.4, 3.0, 22.5, 28.0, 1.0), (7.4, 4.0, 24.5, 28.5, .8))
    _disc(s, 0, 3.6, 12.5, 2.4, 1.6)                                                             # turret


def anvl_valkyrie(s: Ship, asgard=False) -> None:
    """A wide flat dropship with four engine pods, short wings and a broad tailplane."""
    s.hull((0, 0, 0, 1.8, 1.2, 1.0, 1.0, 1.2), (5.0, 0, .6, 3.2, 3.0, 2.2, 1.8, 2.4),            # nose
           (9.0, 0, .6, 7.4, 3.6, 4.2, 3.6, 5.4), (24.0, 0, .8, 8.6, 3.8, 4.8, 4.4, 6.4),        # hull
           (31.0, 0, 1.2, 5.6, 3.4, 2.8, 3.8, 4.0), (42.0, 0, 3.0, 4.6, 1.6, 1.2, 3.2, 3.2))
    s.wing((7.6, 1.8, 16.5, 27.5, 1.3), (16.9, 1.2, 25.0, 28.0, .5))                             # wings
    s.box(11.8, 1.0, 10.0, 18.0, 3.0, 3.2, .9, mirror=True)                                      # fore pods
    s.wing((7.8, 1.2, 12.5, 16.0, .7), (10.5, 1.0, 12.5, 16.0, .6))
    x, y = (14.6, 8.6) if asgard else (10.2, 2.0)                                                # aft pods
    s.box(x, y, 28.5, 37.5, 3.2, 4.6 if asgard else 3.4, .9, mirror=True)
    s.wing((5.0, 3.0, 30.0, 35.0, .8), (x - 1.4, y if asgard else 2.2, 31.0, 34.0, .6))
    s.wing((3.0, 4.4, 40.5, 44.0, .8), (12.6, 4.6, 41.5, 44.8, .5))                              # tailplane
    s.fin(12.9, 3.4, 41.6, 45.0, 3.6, .2, 42.8, 45.68, .6)
    _disc(s, 0, 4.2, 20.0, 3.8, 1.2)                                                             # turret ring
    if asgard:
        s.box(0, 6.1, 27.0, 36.0, 6.6, 4.0, .95)                                                 # spine module


def anvl_asgard(s: Ship) -> None:
    """The cargo Valkyrie: longer, with the aft pods and a spine module carried high."""
    anvl_valkyrie(s, asgard=True)
    s.points = [(x, y, z * 48.65 / 45.68) for x, y, z in s.points]


def anvl_pisces(s: Ship) -> None:
    """A small wedge-shaped shuttle with two little wings at the back."""
    s.hull((.8, 0, -.2, .9, .35, .45, .6, .6), (3.0, 0, 0, 1.9, 1.0, 1.1, .9, 1.3),              # nose
           (6.2, 0, .1, 2.9, 1.3, 1.4, 1.5, 2.1), (10.8, 0, .15, 3.0, 1.2, 1.25, 1.7, 2.3),
           (12.4, 0, .2, 2.3, .8, .8, 1.5, 1.8))
    s.hull((2.2, 0, .7, .65, .1, .2, .5, .5), (3.8, 0, 1.1, .85, .5, .3, .6, .7),                # canopy
           (5.2, 0, 1.15, .8, .3, .3, .6, .7))
    s.box(0, 1.35, 5.4, 11.6, 1.6, .5, .85)                                                      # spine
    s.wing((2.7, .15, 7.8, 12.0, .5), (5.1, 0, 10.6, 12.81, .14))                                # wings
    s.tube(.75, -.45, (0, .08), (1.6, .08), sides=4, mirror=True)                                # nose guns


def anvl_crucible(s: Ship) -> None:
    """A repair ship: a flat work deck between two long blade hulls, a dome aft."""
    s.hull((0, 0, -1.0, 10.0, 1.0, 1.5, 9.0, 9.0), (8.0, 0, 0, 13.5, 2.6, 3.0, 13.0, 12.0),       # deck
           (46.0, 0, 0, 13.5, 2.6, 3.0, 13.0, 12.0))
    s.hull((46.0, 0, 0, 7.0, 3.5, 3.5, 5.0, 5.0), (68.0, 0, 0, 8.5, 3.5, 3.5, 6.0, 6.0))         # bridge
    s.hull((5.0, 17.5, 0, .3, .3, .3, .2, .2), (45.0, 17.0, 0, 2.2, 2.6, 2.6, 1.2, 1.2),          # side hulls
           (60.0, 14.0, 0, 5.0, 3.6, 3.6, 3.0, 3.0), (74.0, 13.0, 0, 5.4, 2.6, 2.6, 3.4, 3.4),
           (90.0, 14.5, 0, 1.0, .6, .6, .6, .6), mirror=True)
    _disc(s, 0, 3.0, 56.0, 8.0, 5.5, .55)                                                        # dome
    s.tube(22.5, 0, (48.0, 3.0), (52.0, 4.2), (61.0, 4.2), (65.0, 3.0), mirror=True)             # thrusters
    s.fin(22.5, 3.5, 51.0, 61.0, 6.5, 2.0, 59.0, 63.0, .8)                                      # thruster fins
    s.fin(22.5, -3.5, 51.0, 61.0, -4.0, 2.0, 59.0, 63.0, .8)
    s.wing((18.0, 0, 53.0, 60.0, 2.0), (21.0, 0, 53.0, 60.0, 2.0))
    s.wing((25.0, 0, 48.5, 51.0, .8), (36.4, 0, 45.0, 46.0, .4))                                 # antennae
    s.wing((25.0, 0, 62.0, 64.5, .8), (36.4, 0, 66.0, 67.0, .4))


def anvl_odin(s: Ship) -> None:
    """A battlecruiser: a long dagger hull, a tall command tower aft and a deep keel."""
    s.hull((0, 0, 0, 2, 2, 2, 1, 1), (180, 0, 0, 40, 18, 18, 18, 22),                            # dagger hull
           (420, 0, 0, 82, 30, 34, 36, 44), (560, 0, 0, 108, 30, 36, 44, 56),
           (690, 0, 0, 55, 22, 24, 30, 30), (752, 0, 5, 8, 6, 6, 5, 5))
    s.hull((240, 0, 24, 14, 10, 8, 8, 14), (420, 0, 34, 40, 24, 10, 24, 40),                     # decks
           (640, 0, 32, 34, 18, 10, 22, 34))
    s.hull((260, 0, -26, 10, 6, 8, 6, 6), (400, 0, -50, 36, 20, 22, 22, 20),                     # keel
           (540, 0, -48, 30, 20, 26, 20, 14))
    s.box(0, 78, 425, 475, 30, 56, .8)                                                           # tower
    s.wing((0, 108, 430, 465, 7), (48, 110, 445, 468, 4))                                        # bridge arms
    s.box(0, 123, 430, 462, 34, 9, .9)
    s.wing((84, -4, 440, 520, 14), (111, -8, 500, 540, 4))                                       # side sponsons
    _disc(s, 0, 20, 150, 16, 10)                                                                 # bow turret
    s.tube(32, -4, (690, 20), (752, 16), sides=6, mirror=True)                                   # engines


def anvl_paladin(s: Ship) -> None:
    """A wide gunship with short wings, a top turret and two heavy tail booms."""
    s.hull((0, 0, -1.0, 2.2, 1.4, 1.6, 1.4, 1.6), (6.0, 0, 0, 4.0, 3.4, 3.2, 2.0, 3.0),          # nose
           (13.0, 0, 0, 9.0, 3.8, 5.2, 4.0, 6.0), (30.0, 0, .2, 10.0, 3.8, 5.4, 5.0, 7.0),       # hull
           (38.0, 0, .6, 6.0, 2.8, 2.4, 4.0, 4.0))
    s.wing((8.8, .4, 16.0, 31.0, 1.6), (13.5, 0, 22.0, 30.0, 1.0), (18.7, -.3, 26.0, 30.0, .5))  # wings
    s.hull((30.0, 7.8, .6, 2.6, 2.2, 2.2, 1.6, 1.6), (50.0, 7.8, .8, 2.4, 1.8, 1.8, 1.5, 1.5),   # booms
           (53.13, 7.8, .8, 1.8, 1.2, 1.2, 1.0, 1.0), mirror=True)
    s.fin(10.6, -2.0, 47.0, 51.0, 5.4, .4, 48.0, 51.5, .7)                                       # boom fins
    s.box(12.6, .4, 36.0, 42.0, 2.0, 2.2, .9, mirror=True)                                       # side engines
    s.wing((9.0, .4, 37.0, 40.0, .7), (11.8, .4, 37.0, 40.0, .6))
    _disc(s, 0, 3.6, 22.0, 3.8, 1.4)                                                             # turret
    s.box(0, 6.6, 19.5, 24.5, 3.0, 2.8, .85)
    s.tube(1.0, 7.4, (13.0, .3), (20.0, .3), sides=4, mirror=True)


def anvl_terrapin(s: Ship, medic=False) -> None:
    """A thick armoured shell with four side thrusters and two upright fins."""
    s.hull((0, 0, -.8, 1.8, .8, .9, 1.0, 1.0), (4.0, 0, -.2, 5.0, 2.0, 2.0, 2.2, 3.0),           # shell
           (9.0, 0, 0, 5.6, 2.9, 2.3, 2.4, 3.4), (15.0, 0, 0, 5.2, 2.5, 2.2, 2.4, 3.2),
           (19.7, 0, 0, 3.4, 1.3, 1.3, 2.0, 2.4))
    s.hull((1.4, 0, .5, .6, .2, .3, .4, .4), (3.2, 0, 1.4, .9, .7, .4, .5, .7),                  # cockpit
           (5.0, 0, 1.6, .8, .4, .4, .5, .7))
    s.box(6.4, -.4, 4.6, 7.8, 2.0, 2.2, mirror=True)                                             # fore thrusters
    s.box(6.6, -.4, 13.6, 17.6, 2.2, 2.8, mirror=True)                                           # aft thrusters
    s.wing((4.6, -.4, 5.4, 7.2, 1.0), (5.6, -.4, 5.4, 7.2, .9))                                  # thruster stubs
    s.wing((4.6, -.4, 14.4, 16.8, 1.2), (5.6, -.4, 14.4, 16.8, 1.1))
    s.fin(7.3, .8, 13.6, 17.4, 3.6, 0, 14.6, 16.6, .5)                                           # fins
    if medic:
        s.box(0, 3.1, 8.0, 12.4, 4.0, .6, .95)                                                   # square hatch
    else:
        _disc(s, 0, 2.8, 10.2, 2.6, .8)                                                          # round scanner


_hornet_1 = anvl_hornet
_hornet_2 = partial(anvl_hornet, mk2=True)
SHIPS = {
    "anvl-arrow": anvl_arrow,
    "anvl-asgard": anvl_asgard,
    "anvl-c8-pisces": anvl_pisces,
    "anvl-c8r-pisces": anvl_pisces,
    "anvl-c8x-pisces-expedition": anvl_pisces,
    "anvl-crucible": anvl_crucible,
    "anvl-f7a-hornet-mk-i": partial(anvl_hornet, gun=True),
    "anvl-f7a-hornet-mk-ii": partial(anvl_hornet, mk2=True, gun=True),
    "anvl-f7c-hornet-mk-i": _hornet_1,
    "anvl-f7c-hornet-mk-ii": _hornet_2,
    "anvl-f7c-hornet-wildfire-mk-i": partial(anvl_hornet, gun=True),
    "anvl-f7c-m-hornet-heartseeker-mk-ii": partial(anvl_hornet, mk2=True, super_=True),
    "anvl-f7c-m-super-hornet-heartseeker-mk-i": partial(anvl_hornet, super_=True),
    "anvl-f7c-m-super-hornet-mk-i": partial(anvl_hornet, super_=True),
    "anvl-f7c-m-super-hornet-mk-ii": partial(anvl_hornet, mk2=True, super_=True),
    "anvl-f7c-r-hornet-tracker-mk-i": partial(anvl_hornet, tracker=True),
    "anvl-f7c-r-hornet-tracker-mk-ii": partial(anvl_hornet, mk2=True, tracker=True),
    "anvl-f7c-s-hornet-ghost-mk-i": _hornet_1,
    "anvl-f7c-s-hornet-ghost-mk-ii": _hornet_2,
    "anvl-f8c-lightning": anvl_f8c,
    "anvl-f8c-lightning-executive-edition": anvl_f8c,
    "anvl-gladiator": anvl_gladiator,
    "anvl-hawk": anvl_hawk,
    "anvl-hurricane": anvl_hurricane,
    "anvl-legionnaire": anvl_legionnaire,
    "anvl-odin": anvl_odin,
    "anvl-paladin": anvl_paladin,
    "anvl-terrapin": anvl_terrapin,
    "anvl-terrapin-medic": partial(anvl_terrapin, medic=True),
    "anvl-valkyrie": anvl_valkyrie,
    "anvl-valkyrie-liberator": anvl_valkyrie,
}
