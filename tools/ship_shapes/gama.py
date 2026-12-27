"""Gatac."""
from functools import partial
from math import hypot

from ship_kit import Ship


def petal(s: Ship, *ribs, mirror: bool = True) -> None:
    """Like Ship.wing, but thick across its own span, so it holds at any angle. Ribs: (x, y, front, back, thick)."""
    dx, dy = ribs[-1][0] - ribs[0][0], ribs[-1][1] - ribs[0][1]
    nx, ny = -dy / hypot(dx, dy), dx / hypot(dx, dy)
    s._skin([[(x + nx * t * k, y + ny * t * k, z) for k, z in
              ((0, f), (.5, f + (b - f) * .35), (.3, b), (-.3, b), (-.5, f + (b - f) * .35))]
             for x, y, f, b, t in ribs], mirror)


def gama_syulen(s: Ship) -> None:
    """Five petal wings spread round a short body: one up, two down and out, two small ones."""
    s.hull((0, 0, 0, .9, .7, .7, .5, .5), (4, 0, 0, 3.2, 2.8, 3.0, 1.6, 1.8),                 # body
           (10, 0, 0, 3.0, 2.6, 2.6, 1.6, 1.6), (15.2, 0, 0, 1.8, 1.5, 1.6, 1.0, 1.0))
    petal(s, (0, 2.4, 1.0, 9, 2.0), (0, 9, 4.5, 9.2, 2.6), (0, 15.8, 8.2, 9.4, .5), mirror=False)  # top
    petal(s, (2.4, -1.8, .5, 8, 2.2), (8, -5.8, 3.8, 9.5, 2.8), (14.2, -8.8, 8.4, 10.2, .5))  # lower
    petal(s, (2.8, 1.4, 4, 9.5, 1.0), (8.2, 4.4, 8.2, 11, .4))                                # side
    petal(s, (0, -2.6, 3.5, 10, 1.0), (0, -9.2, 7.5, 10, .4), mirror=False)                   # keel


def gama_railen(s: Ship, length=49.9, fat=1.0) -> None:
    """Four huge wings in an X round a long body with a round engine on each flank."""
    s.hull((0, 0, 0, 2.5, 3.5, 3.5, 1.5, 1.5), (9, 0, 0, 7, 9, 9, 4, 4),                      # body
           (28, 0, 0, 9 * fat, 8 * fat, 8 * fat, 5 * fat, 5 * fat),
           (length - 6, 0, 0, 7 * fat ** 3, 6 * fat ** 3, 6 * fat ** 3, 4 * fat ** 2, 4 * fat ** 2),
           (length, 0, 0, 4 * fat ** 3, 3 * fat ** 3, 3 * fat ** 3, 2.5, 2.5))
    for up in (1, -1):                                                                        # wings
        petal(s, (4, 6 * up, 3, 21, 4.5), (13, 17.5 * up, 8, 18, 4.5), (25, 33 * up, 13.5, 17, 1.5))
    s.wing((7, 0, 16, 22, 2), (17, 0, 17, 21, 1.5))                                           # engine arms
    s.tube(19.5, 0, (13, 2.5), (15, 4), (21, 4), (23, 2.5), mirror=True)                      # engines


def gama_hyun(s: Ship) -> None:
    """Two great slabs hinged at the nose and gaping towards the tail, arms on the flanks."""
    s.hull((0, 0, 1.5, 3.0, 1.5, 2.0, 2.0, 2.0), (9, 0, 7.5, 7.2, 4.5, 5.5, 4.5, 4.0),        # upper slab
           (20, 0, 11.5, 5.5, 3.2, 3.8, 3.8, 3.0), (36.8, 0, 15.5, 2.8, .9, .9, 2.0, 2.0))
    s.hull((2.5, 0, -4, 3.0, 2.0, 3.0, 2.0, 2.0), (16, 0, -9, 6.2, 3.0, 6.0, 4.0, 3.5),     # lower slab
           (33, 0, -12, 3.0, 1.0, 1.4, 2.0, 2.0))
    s.hull((4, 9.6, -2.5, .7, .8, .8, .4, .4), (10, 9.8, -3, 1.6, 2.2, 2.2, 1.0, 1.0),        # side arms
           (22, 10.6, -3.5, .6, .5, .5, .4, .4), mirror=True)
    s.wing((2.0, -7, 9, 14, 1.2), (9.6, -3.2, 10, 13, .9))                                   # arm struts
    s.box(0, -1.2, 2.0, 6.0, 4.0, 3.0, .8)                                                   # hinge


SHIPS = {
    "gama-syulen": gama_syulen,
    "gama-railen": gama_railen,
    "gama-tyilui": partial(gama_railen, length=58.45, fat=1.2),
    "gama-hyun": gama_hyun,
}
