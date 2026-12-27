"""Argo."""
from functools import partial

from ship_kit import Ship


def argo_mole(s: Ship, salvage: bool = False) -> None:
    """A chunky miner: cab slung under the nose, side pods amidships, engines splayed high at the stern."""
    s.hull((0, 0, 2.2, 2.7, 1.8, 1.0, 1.8, 2.0), (6, 0, 2.0, 4.8, 2.8, 2.6, 2.4, 3.4),       # body
           (15, 0, 1.0, 7.0, 4.0, 4.4, 3.0, 4.6), (22, 0, 1.0, 4.3, 4.2, 4.0, 2.8, 3.0),
           (38, 0, 1.5, 3.8, 2.8, 2.8, 2.4, 2.6))
    s.hull((1.0, 0, -2.6, 1.2, 1.2, 2.2, .8, .8), (6.0, 0, -2.4, 1.9, 1.4, 2.6, 1.2, 1.2))   # lower cab
    s.box(6.6, -.5, 6.5, 15.5, 3.6, 5.6, .9, mirror=True)                                    # front pods
    s.box(10.6, .3, 16.5, 28.5, 2.6, 6.4, mirror=True)                                       # side pods
    s.box(6.4, .3, 20, 23, 5.8, 1.6, mirror=True)                                            # their struts
    s.wing((4.0, 3.2, 31, 42.7, 3.8), (8.8, 7.0, 32, 42.7, 2.6))                             # upper engines
    s.box(7.6, -1.6, 31, 42.7, 5.0, 5.4, .85, mirror=True)                                   # lower engines
    s.box(12.1, -1.4, 32.5, 41.5, 1.4, 3.6, mirror=True)                                     # their plates
    if not salvage:
        s.box(10.6, .3, 8.0, 16.5, 1.2, 1.2, mirror=True)                                    # side mining arms
        s.box(10.6, .3, 8.0, 11.0, 2.2, 2.4, .9, mirror=True)                                # their laser heads
        s.box(0, -4.2, -1.2, 1.2, 1.2, 1.2)                                                  # nose mining laser
    else:
        s.box(5.2, -.8, -.8, 6.8, 2.0, 2.0, mirror=True)                                     # salvage arms
        s.box(5.2, -.8, -2.3, -.8, 3.4, 3.0, .7, mirror=True)                                # their heads
        s.box(0, 5.4, 13, 16, 3.0, 1.0)                                                      # top array


def argo_raft(s: Ship) -> None:
    """A round-shouldered tug, an open cargo frame behind it and a thruster pod at each corner."""
    s.hull((0, 0, 1.0, 4.4, 1.6, 1.2, 2.5, 3.2), (5, 0, 1.5, 6.9, 3.0, 1.8, 3.5, 5.0),       # saucer
           (12, 0, 1.8, 7.6, 3.2, 1.8, 4.0, 5.4), (19, 0, 1.8, 5.8, 2.6, 1.6, 3.5, 4.4))
    s.hull((1.2, 0, -2.4, 3.2, 1.8, 2.2, 3.0, 2.6), (14, 0, -2.2, 3.6, 1.8, 1.9, 3.2, 3.0))  # cab
    s.box(4.6, 1.2, 18.5, 38.5, 1.8, 3.0, mirror=True)                                       # rails
    for z0, z1 in ((26.5, 28), (36.5, 39)):
        s.box(0, 1.2, z0, z1, 7.4, 1.6)                                                      # cross frames
    for z in (8, 30):
        s.box(10.0, 0, z, z + 9, 3.0, 4.0, mirror=True)                                      # pods
        s.box(7.0, 0, z + 3, z + 6, 3.2, 1.4, mirror=True)                                   # pod struts
    s.box(0, 5.4, 11, 14, 2.2, .9)                                                           # turret


def argo_srv(s: Ship) -> None:
    """A tow ship: two long rear booms, the tractor mast and its dish between them, tall radiators."""
    s.hull((0, 0, -.6, 2.6, 1.4, 1.8, 1.6, 2.2), (6, 0, 0, 3.8, 2.6, 3.0, 2.0, 3.0),         # body
           (12, 0, 0, 4.4, 3.5, 3.2, 2.2, 3.4), (20.5, 0, .2, 3.0, 2.0, 2.0, 2.0, 2.4))
    s.hull((13.5, 5.9, 0, 1.2, 1.2, 1.2, .8, .8), (18, 6.0, 0, 2.2, 1.9, 1.9, 1.4, 1.4),     # booms
           (31.4, 6.0, 0, 1.8, 1.5, 1.5, 1.2, 1.2), mirror=True)
    s.box(3.9, 0, 15, 18, 1.8, 1.6, mirror=True)                                             # shoulders
    s.tube(0, .3, (20.5, .55), (28.2, .55), sides=6)                                         # mast
    s.tube(0, .3, (28.2, 1.8), (29.0, 1.8))                                                  # dish
    for x, z, high in ((9.9, 17.3, 7.4), (9.9, 26.8, 7.4), (5.0, 7.2, 6.6)):
        s.box(x, 0, z, z + 3, 1.3, high, mirror=True)                                        # radiators
    for z in (18.3, 27.8):
        s.box(8.6, 0, z, z + 1, 1.3, .9, mirror=True)                                        # their stubs


def argo_mpuv(s: Ship, cabin: bool = False, tractor: bool = False) -> None:
    """A cab hanging in front of a thin high wing with a thruster pod on each side."""
    s.hull((0, 0, -1.0, .8, .4, .55, .6, .7), (1.3, 0, -.2, .95, 1.5, 1.4, .65, .7),          # cab
           (2.8, 0, .55, .85, 1.0, .8, .7, .6))
    s.hull((2.3, 0, 1.15, .85, .35, .3, .65, .65), (4.0, 0, 1.15, 1.25, .35, .3, 1.0, 1.0),   # platform
           (6.6, 0, 1.1, 2.4, .4, .35, 1.8, 1.8), (8.2, 0, .95, 1.9, .55, .65, 1.4, 1.4),
           (9.2, 0, .95, 1.4, .45, .5, 1.1, 1.1))
    s.box(3.25, .95, 4.8, 8.7, 1.25, 1.4, mirror=True)                                        # pods
    s.box(2.4, 1.05, 6.0, 7.2, .7, .5, mirror=True)                                           # pod struts
    if cabin:
        s.hull((3.8, 0, -.3, 1.1, 1.0, .9, .8, .8), (5.0, 0, -.3, 1.5, 1.1, 1.1, 1.1, 1.1),   # passenger pod
               (8.6, 0, -.2, 1.3, .9, .9, 1.0, 1.0))
    if tractor:
        s.tube(0, 2.1, (4.6, .55), (6.0, .55), sides=6)                                       # tractor turret
        s.box(0, 2.1, 2.6, 4.6, .3, .3)


SHIPS = {"argo-mole": argo_mole, "argo-moth": partial(argo_mole, salvage=True), "argo-raft": argo_raft,
         "argo-srv": argo_srv, "argo-mpuv": argo_mpuv,
         "argo-mpuv-personnel": partial(argo_mpuv, cabin=True),
         "argo-mpuv-tractor": partial(argo_mpuv, tractor=True)}
