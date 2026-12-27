"""Kruger."""
from ship_kit import Ship


def _wolf(s: Ship, alpha: bool = False) -> None:
    """A long needle nose, a bubble canopy and two engine pods held out on short wings."""
    s.hull((0, 0, 0, .05, .05, .05, .03, .03), (4.6, 0, 0, 1.0, .45, .6, .4, .5),              # needle
           (9.8, 0, 0, 1.45, .9, 1.3, .6, .8), (15.5, 0, 0, 1.4, .9, 1.1, .7, .9),
           (21.54, 0, .2, .35, .25, .25, .2, .2))
    s.hull((8.5, 0, .9, .25, .15, .1, .15, .2), (10.3, 0, 1.0, .6, .75, .1, .3, .5),            # canopy
           (13, 0, .9, .35, .3, .1, .2, .3))
    s.wing((1.1, -.1, 5.6, 15.4, .5), (2.4, -.3, 9.2, 13.4, .35), (3.9, -.7, 9.6, 12.4, .3))     # wings
    s.hull((6.8, 4.35, -.7, .1, .1, .1, .05, .05), (9, 4.4, -.75, .8, .65, .65, .45, .45),       # pods
           (12.5, 4.45, -.75, .85, .75, .75, .5, .5), (13.9, 4.45, -.75, .55, .5, .5, .3, .3), mirror=True)
    s.wing((1.1, .1, 15.4, 18.2, .25), (2.5, .1, 17.0, 18.4, .15))                               # tail stubs
    if alpha:
        s.fin(2.3, .1, 15.6, 17.8, 2.0, .7, 15.3, 16.6, .15)                                    # V fins


def _merlin(s: Ship, arch: bool = False) -> None:
    """A spoon nose, a hollow loop each side of the slim body, straight wings out of the loops."""
    bulb = .95 if arch else .8
    s.hull((0, 0, -.1, .2, .12, .15, .12, .12), (1.2, 0, -.1, bulb, .35, .45, .5, .5),           # spoon nose
           (2.6, 0, -.1, bulb * .9, .35, .45, .5, .5), (4.2, 0, 0, .42, .35, .45, .28, .3),
           (7.2, 0, 0, .75, .55, .8, .4, .5), (9.6, 0, .05, .85, .55, .7, .5, .6),
           (11.4, 0, .1, .6, .35, .4, .4, .4))
    s.hull((7.3, 0, .55, .25, .1, .1, .15, .2), (8.3, 0, .65, .42, .55, .1, .22, .35),           # canopy
           (9.8, 0, .55, .3, .15, .1, .2, .25))
    s.hull((4.5, .45, 0, .2, .12, .12, .12, .12), (5.7, 1.45, 0, .32, .15, .15, .2, .2),         # loops
           (7.0, 1.85, 0, .42, .15, .15, .25, .25), (8.3, 1.65, 0, .32, .15, .15, .2, .2),
           (9.6, .9, 0, .3, .15, .15, .2, .2), mirror=True)
    tip = 4.06 if arch else 3.85
    s.wing((2.1, 0, 5.9, 8.5, .25), (2.6, -.04, 6.4, 8.1, .2), (tip, -.2, 6.2, 7.4, .1))         # wings
    s.box(.9, -.05, 9.3, 12.0, .75, .75, .8, mirror=True)                                       # engines
    for x in ((2.7, 3.2) if arch else (3.0,)):
        s.tube(x, -.45, (5.4, .09), (7.4, .09), sides=4, mirror=True)                           # guns
    if arch:
        s.fin(4.0, -.2, 6.5, 7.4, .55, .06, 7.1, 7.6, .1)                                       # turned-up tips


def _stingray(s: Ship) -> None:
    """A swept flying wing with a swollen centre and a long sting behind."""
    s.hull((0, 0, -.3, .7, .25, .35, .4, .4), (2.5, 0, 0, 1.7, 1.2, 1.3, .8, .9),               # body
           (6.5, 0, 0, 2.6, 1.6, 1.8, 1.0, 1.4), (10.5, 0, .1, 2.2, 1.0, 1.0, .9, 1.2),
           (13.2, 0, .2, .7, .4, .4, .4, .4))
    s.wing((1.4, -.1, 1.2, 12.8, 1.1), (3.0, -.05, 2.6, 10.4, .8), (5.0, .1, 4.6, 9.6, .55),     # wings
           (11.0, 1.2, 10.2, 13.4, .2), (12.15, 1.4, 11.2, 13.0, .1))
    s.tube(0, .2, (13, .55), (15.5, .4), (15.6, .18), (22.17, .05), sides=6)                    # sting


SHIPS = {"krig-l-21-wolf": _wolf,
         "krig-l-22-alpha-wolf": lambda s: _wolf(s, True),
         "krig-p-52-merlin": _merlin,
         "krig-p-72-archimedes": lambda s: _merlin(s, True),
         "krig-p-72-archimedes-emerald": lambda s: _merlin(s, True),
         "krig-s-65-stingray": _stingray}
