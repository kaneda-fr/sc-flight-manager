"""Esperia: the Vanduul and Tevarin replicas."""
from ship_kit import Ship


def rod(s: Ship, x: float, start: tuple, end: tuple, thick: float) -> None:
    """A square rod on each side, from (z, y) to (z, y): tube() cannot climb."""
    s._skin([[(x + i * thick, y + j * thick, z) for i, j in ((.5, .5), (.5, -.5), (-.5, -.5), (-.5, .5))]
             for z, y in (start, end)], mirror=True)


def blade(s: Ship) -> None:
    """A slim body and two scythe wings curving forward and down."""
    s.hull((3.3, 0, -.8, .4, .3, .3, .2, .2), (6.5, 0, -.3, 1.1, 1.0, .8, .5, .6),            # head
           (11.5, 0, .2, 2.2, 1.3, 1.1, .9, 1.2), (19.97, 0, .4, 1.9, 1.0, .8, .9, 1.2))
    s.wing((1.6, .3, 7.5, 18.0, .9), (4.6, .9, 8.0, 14.8, .6), (7.4, .1, 6.0, 11.0, .4),
           (9.0, -1.0, 3.0, 7.0, .3), (10.3, -2.2, 0, .6, .12))
    s.fin(.8, 1.2, 15.0, 18.0, 1.8, .2, 18.0, 19.0)


def glaive(s: Ship) -> None:
    """Two huge hanging blades with gun booms reaching forward beside a small cockpit."""
    s.hull((11.4, 0, -.5, .4, .3, .3, .2, .2), (16, 0, 0, 1.4, 1.3, 1.1, .6, .7),             # head
           (22, 0, .3, 3.0, 1.6, 1.4, 1.2, 1.6), (29.5, 0, .6, 2.6, 1.2, 1.0, 1.4, 1.6))
    s.wing((2.4, .2, 17.5, 25.0, 1.0), (7.5, -.4, 14.0, 24.0, .9), (9.0, -1.0, 15.0, 22.0, .6))                             # shoulders
    s.wing((8.8, -1.0, 9.0, 23.0, .5), (10.0, -1.7, 0, 22.5, .5), (13.0, -3.2, 5.0, 22.0, .4),  # blades
           (15.35, -4.6, 14.0, 21.0, .2))
    s.tube(7.6, -.5, (1.6, .3), (4.0, .65), (13.0, .65), (17.0, 1.0), mirror=True)             # booms
    s.tube(1.2, .2, (27, 1.0), (30.69, .85), mirror=True)


def prowler(s: Ship, upright: bool = False) -> None:
    """A deep beaked hull, two pods carried high on long wings, a split tail."""
    s.hull((0, 0, -1.2, 1.2, 2.3, 2.3, .5, .5), (3.5, 0, -1.0, 3.0, 3.8, 3.9, 1.4, 1.2),      # beak
           (10, 0, -.5, 3.5, 3.4, 3.5, 1.8, 1.8), (18, 0, -1.3, 2.8, 2.2, 2.3, 1.6, 1.6),
           (26, 0, -3.1, 1.4, .9, 1.1, .8, .8))
    s.wing((1.6, -2.8, 21.0, 26.5, .8), (3.8, -3.2, 26.0, 30.0, .6), (5.8, -3.1, 29.0, 31.5, .4))  # tail
    s.fin(5.8, -4.3, 28.8, 32.8, 4.3, .3, 30.4, 33.2, .5)
    s.wing((2.6, 2.0, 6.5, 14.5, 1.0), (6.0, 3.2, 8.0, 13.0, .7), (13.0, 5.0, 8.6, 11.4, .5))
    if upright:
        s.hull((6.0, 13.5, 1.0, .5, 5.0, 5.0, .3, .3), (8.0, 13.5, 1.0, 1.1, 6.8, 6.8, .6, .6),  # pods
               (11.8, 13.5, 1.0, .9, 6.2, 6.4, .5, .5), mirror=True)
    else:
        s.hull((4.0, 14.2, 5.2, .7, .8, .8, .5, .5), (7.0, 14.2, 5.3, 1.3, 2.2, 1.6, .8, .9),  # pods
               (13.5, 14.2, 5.3, 1.3, 2.2, 1.6, .8, .9), (18.0, 14.2, 5.0, .8, .8, .8, .5, .5), mirror=True)


def prowler_utility(s: Ship) -> None:
    """The Prowler with its wingtip pods turned upright into tall slabs."""
    prowler(s, upright=True)


def stinger(s: Ship) -> None:
    """A great arched manta: two wings bowed downwards, their tips reaching forward past the head."""
    s.hull((2.3, 0, -.4, .6, .5, .5, .3, .3), (6.0, 0, 0, 1.4, 1.1, 1.0, .7, .8),             # head
           (10, 0, .3, 2.6, 2.0, 1.8, 1.0, 1.2), (20, 0, 1.0, 3.0, 2.6, 2.4, 1.4, 1.4),
           (30, 0, 2.0, 1.6, 1.4, 1.2, .8, .8))
    s.wing((1.4, 3.8, 9.0, 31.0, 1.0), (5.0, 3.9, 8.0, 34.6, .8), (9.0, 2.4, 10.5, 27.0, .6),
           (12.5, .2, 7.0, 19.0, .5), (15.65, -4.4, 0, 3.0, .15))


def talon(s: Ship) -> None:
    """A beaked bird: two shield shoulders, thin wings swept far back, two long tail rods."""
    s.hull((0, 0, -1.6, .2, .3, .4, .1, .1), (3.5, 0, -.2, 1.3, 1.5, 2.0, .6, .5),            # beak
           (8.5, 0, .5, 1.9, 1.8, 2.2, 1.0, 1.0), (14.8, 0, 1.0, 1.0, .8, .9, .6, .6))
    s.hull((1.8, 3.2, -.4, .3, .4, .5, .2, .2), (5.0, 3.8, .3, 2.0, 1.2, 1.0, 1.2, 1.2),      # shoulders
           (9.5, 3.5, .6, 1.3, .8, .7, .8, .8), mirror=True)
    s.wing((4.6, .6, 4.5, 10.0, .5), (11.0, 1.8, 18.5, 21.5, .3))
    rod(s, 2.3, (8.5, 1.9), (24.19, 4.0), .45)                                                 # tail rods
    s.wing((1.2, 1.0, 10.5, 14.5, .3), (5.0, 1.3, 17.0, 18.0, .1))                              # feathers


SHIPS = {"espr-blade": blade, "espr-glaive": glaive, "espr-prowler": prowler,
         "espr-prowler-utility": prowler_utility, "espr-stinger": stinger, "espr-talon": talon,
         "espr-talon-shrike": talon}
