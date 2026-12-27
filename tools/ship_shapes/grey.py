"""Grey's Market."""
from ship_kit import Ship


def basher(s: Ship) -> None:
    """A skeletal racer-fighter: a spiked nose, an engine at each wingtip, a spar arched over the back."""
    s.hull((1.8, 0, .1, .4, .3, .4, .3, .3), (4.5, 0, .1, .9, .7, .8, .6, .6),                # nose
           (8.5, 0, .3, 1.5, 1.0, 1.1, .8, 1.0), (11.0, 0, .5, 1.4, 1.4, 1.1, .7, .9),        # cockpit
           (13.64, 0, .6, .8, .7, .6, .5, .5))
    s.tube(0, -.1, (0, .06), (2.4, .12), sides=5)                                               # lance
    s.tube(.7, 0, (1.0, .1), (4.5, .16), sides=5, mirror=True)
    s.wing((1.2, .2, 6.6, 12.0, .35), (3.8, .1, 9.0, 11.0, .2))
    s.tube(4.65, 0, (7.6, .65), (8.2, .9), (10.6, .9), (11.8, .7), mirror=True)                 # engines
    s.hull((4.6, 0, 2.3, .12, .12, .12, .08, .08), (11.5, 0, 2.5, .2, .18, .18, .12, .12))     # spar
    s.fin(0, 1.3, 10.6, 12.6, 2.1, 0, 12.2, 12.8, .2, mirror=False)
    s.fin(0, .7, 4.7, 5.8, 1.6, 0, 4.4, 4.9, .15, mirror=False)                                 # its prop


def shiv(s: Ship) -> None:
    """A long-nosed gunship with swept gull wings ending in upright engine pods."""
    s.hull((0, 0, -2.3, .9, .7, .6, .6, .6), (7, 0, -1.0, 2.0, 1.9, 1.7, 1.0, 1.4),           # nose
           (13, 0, -.4, 2.8, 2.8, 2.6, 1.6, 2.0), (22, 0, 0, 4.2, 3.0, 3.4, 2.4, 2.6),        # hold
           (30, 0, .8, 3.8, 2.6, 2.0, 2.4, 2.4), (33, 0, 2.2, 2.0, 1.2, 1.0, 1.4, 1.4))
    s.tube(3.9, -1.7, (6.5, .6), (9.0, 1.2), (18.0, 1.2), (21.0, .8), mirror=True)              # flank tanks
    s.wing((3.4, .6, 16.0, 29.0, 1.4), (7.0, 1.6, 23.0, 30.0, .9), (11.2, 2.0, 27.0, 31.5, .6))
    s.hull((25.5, 12.5, 1.8, .7, 1.2, 1.2, .5, .5), (28.0, 12.5, 1.8, 1.35, 2.3, 2.3, .9, .9),  # pods
           (35.72, 12.5, 1.8, 1.2, 2.0, 2.0, .8, .8), mirror=True)


SHIPS = {"grey-basher": basher, "grey-shiv": shiv}
