"""Aopoa (Xi'an)."""
from functools import partial

from ship_kit import Ship

from ship_shapes.gama import petal


def xnaa_khartu(s: Ship) -> None:
    """Very tall: a great curved blade above, a short one below, four little wings and engines."""
    s.hull((0, 0, 0, .35, .4, .4, .2, .2), (2.5, 0, 0, 1.2, 1.7, 1.8, .7, .7),                # pod
           (6, 0, .5, 1.1, 1.5, 1.5, .6, .6), (10, 0, 2, .25, .4, .4, .2, .2))
    petal(s, (0, 1.6, 1.8, 8.5, .9), (0, 11.5, 5.4, 9.4, 1.0), (0, 20.6, 11.4, 12.0, .3), mirror=False)
    petal(s, (0, -1.4, 2.0, 8.0, .8), (0, -8.8, 1.3, 2.4, .25), mirror=False)                 # ventral blade
    petal(s, (.8, 4.5, 4.5, 9, .6), (4.5, 7.5, 8, 11, .6), (8.8, 10.6, 12, 12.8, .2))         # upper wings
    petal(s, (.8, 2.0, 4.5, 9, .6), (4.8, .5, 8, 11, .6), (9.2, -1.6, 12, 12.8, .2))          # lower wings
    for y in (6.0, 3.3):
        s.tube(4.0, y, (5.0, .7), (6.0, 1.2), (8.0, .8), mirror=True)                         # thrusters
    s.wing((.3, 4.6, 6.0, 7.5, .5), (3.5, 4.6, 6.2, 7.3, .5))


def xnaa_santokyai(s: Ship) -> None:
    """A dart cockpit between four curved blades, two high and two low, round thrusters inside."""
    s.hull((0, 0, 0, .4, .3, .3, .2, .2), (3, 0, 0, 1.8, 1.7, 1.7, 1.0, 1.0),                 # dart
           (10, 0, .3, 2.8, 2.0, 1.4, 1.2, 1.6), (13, 0, 1.0, 1.4, 1.2, .8, .7, .8),
           (21.2, 0, 5.8, .1, .1, .1, .05, .05))
    petal(s, (7.6, 1.6, 6, 13, 1.3), (9.8, 5.5, 8.5, 15, 1.6), (10.9, 11.2, 15, 16.5, .4))    # upper blades
    petal(s, (7.6, -.8, 6, 13, 1.3), (9.8, -5, 8, 14, 1.6), (10.9, -10.7, 13.5, 14.5, .4))    # lower blades
    for y in (2.6, -1.4):
        s.tube(7.2, y, (7.0, 1.0), (8.0, 1.7), (10.5, 1.5), (11.5, .8), mirror=True)          # thrusters
    s.wing((2.3, .2, 8, 12, .6), (6.0, .2, 9, 11, .5))                                        # arms


def xnaa_nox(s: Ship, guns=True) -> None:
    """A hover bike: a long shield prow, an open saddle and a forked tail."""
    s.hull((0, 0, -.3, .2, .25, .35, .12, .1), (1.2, 0, -.1, .45, .45, .5, .2, .25),          # prow
           (2.2, 0, .1, .5, .55, .55, .18, .25))
    s.hull((2.1, 0, -.05, .3, .2, .25, .2, .2), (3.9, 0, 0, .25, .2, .2, .15, .15))           # saddle
    petal(s, (.3, .05, 3.3, 4.6, .1), (.45, .5, 4.2, 5.16, .06))                              # tail fins
    petal(s, (.25, -.1, 3.2, 4.3, .12), (.42, -.17, 4.6, 5.1, .08))                           # lower prongs
    s.wing((.3, -.3, 2.3, 3.6, .1), (.66, -.42, 3.0, 3.8, .06))                               # side winglets
    if guns:
        s.tube(.35, -.55, (2.3, .06), (3.9, .1), sides=6, mirror=True)


SHIPS = {
    "xnaa-khartu-al": xnaa_khartu,
    "xnaa-san-tok-yai": xnaa_santokyai,
    "xnaa-nox": xnaa_nox,
    "xnaa-nox-kue": partial(xnaa_nox, guns=False),
}
