"""Banu."""
from ship_kit import Ship


def banu_defender(s: Ship) -> None:
    """Two long curved prongs reaching far ahead of a small twin-cockpit body."""
    s.hull((0, 4.2, -1.1, .9, .4, .4, .5, .5), (6, 5.3, -.8, 1.3, .8, .7, .7, .7),            # prongs
           (12.5, 6.4, -.5, 1.9, 1.2, 1.8, .9, 1.0), (18, 6.6, -.1, 1.4, 1.0, 1.2, .8, .8),
           (23.5, 6.1, .1, .8, .6, .6, .4, .4), mirror=True)
    s.wing((3.0, .1, 23.0, 28.0, 1.2), (6.3, .1, 21.8, 24.5, .7))                             # prong roots
    s.hull((23.0, 0, -.2, 1.3, 1.3, 1.5, .7, .7), (26, 0, -.1, 2.2, 2.0, 2.2, 1.1, 1.1),     # spine
           (31, 0, .1, 2.4, 1.9, 1.9, 1.3, 1.3), (34, 0, 0, 1.6, 1.0, 1.0, .9, .9))
    s.hull((21, 2.8, .7, .6, .5, .5, .3, .3), (24, 2.9, .8, 1.3, 1.4, 1.3, .7, .7),           # cockpit pods
           (30, 3.6, .3, 1.8, 1.1, 1.2, .9, .9), (34.5, 3.9, .1, .6, .5, .5, .3, .3), mirror=True)
    s.wing((4.2, .1, 31, 34.5, .6), (3.9, .1, 37.4, 37.8, .2))                                # tail spikes
    s.fin(0, 1.8, 26, 31.5, 1.7, 0, 30, 31.5, thick=.6, mirror=False)


def banu_merchantman(s: Ship) -> None:
    """A long tapering neck, forward-swept wings, a dome aft and two claws hanging below."""
    s.hull((0, 0, 10, 4.5, 4, 4, 2.5, 2.5), (30, 0, 9, 9, 9, 10, 4, 5),                      # neck and body
           (75, 0, 8, 13, 13, 17, 6, 8), (105, 0, 9, 19, 14, 19, 10, 10),
           (138, 0, 9, 34, 17, 19, 16, 14), (170, 0, 9, 25, 14, 14, 14, 12))
    s.wing((15, 8, 90, 168, 9), (22, 7.5, 108, 166, 8), (31, 6.5, 119, 158, 6.5),             # curved wings
           (43, 5, 123, 149, 4.5), (62, 3, 120, 139, 3.2), (85, 1, 112, 126, 2))
    s.box(0, 31, 126, 146, 11, 18, .65)                                                      # dome
    s.tube(9, 11, (168, 7), (193.5, 6), sides=6, mirror=True)                                # engines
    s.tube(21, 6, (163, 5.5), (187, 4.5), sides=6, mirror=True)
    s._skin([[(x - t / 2, y, mid), (x, y, front), (x + t / 2, y, mid), (x, y, back)]          # curved claws
             for x, y, front, back, t, mid in ((10, -7, 126, 162, 7, 144), (15, -28, 125, 148, 6, 136),
                                              (7, -53, 128, 134, 3, 131))], True)


SHIPS = {"banu-defender": banu_defender, "banu-merchantman": banu_merchantman}
