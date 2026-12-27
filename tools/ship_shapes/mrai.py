"""Mirai."""
from functools import partial

from ship_kit import Ship


def mrai_fury(s: Ship, nose=0.0, frame=False, shield=False, out=1.95) -> None:
    """A ball cockpit in the middle of four separate pronged arms, a round thruster in each."""
    s.hull((1.9, 0, 0, .45, .55, .55, .25, .25), (2.7, 0, 0, .95, 1.0, 1.0, .5, .5),          # pod
           (3.8, 0, 0, 1.0, 1.0, 1.0, .65, .65), (5.8, 0, 0, 1.15, .85, .85, .7, .7),
           (7.0, 0, 0, .75, .5, .5, .45, .45))
    for y in (.82, -.82):
        x = out
        s.hull((.9, x - .2, y, .08, .05, .05, .05, .05), (4.0, x - .1, y, .4, .16, .16, .3, .3),  # arm
               (4.8, x - .1, y, .65, .18, .18, .5, .5), mirror=True)
        s.hull((4.8, x - .62, y, .15, .18, .18, .1, .1), (6.9, x - .45, y, .15, .15, .15, .1, .1), mirror=True)
        if not frame:                                                                         # outer prong
            s.hull((4.8, x + .5, y, .18, .18, .18, .1, .1), (6.2, x + .7, y, .2, .18, .18, .12, .12),
                   (7.0, x + .45, y, .15, .15, .15, .1, .1), mirror=True)
        s.box(x + .05, y, 6.5, 7.0, 1.2, .24, .8, mirror=True)
        s.tube(x, y, (4.9, .25), (5.3, .5), (5.9, .5), (6.3, .3), sides=6, mirror=True)       # thruster
        s.wing((.9, y * .5, 4.2, 4.7, .14), (1.5, y, 4.2, 4.7, .12))                          # arm root
        if nose:
            s.box(x - .1, y, .9 - nose, 2.2, .14, .14, mirror=True)                           # guns
        if frame:                                                                             # open frame
            s.wing((x - .1, y, .9, 1.5, .1), (x + .7, y, .6, 2.4, .1))
    if shield:
        s.hull((1.3, 0, 0, .45, .65, .65, .3, .3), (2.2, 0, 0, .65, 1.1, 1.1, .4, .4))        # nose cover


def mrai_guardian(s: Ship, big=1.0, rail=False) -> None:
    """A slim core between four long wedge booms, two above and two below, open in front."""
    s.hull((6.8, 0, 0, 1.0, 1.1, 1.1, .6, .6), (10, 0, 0, 2.3, 1.7, 1.6, 1.3, 1.3),           # core
           (18, 0, 0, 2.9, 1.9, 1.5, 1.6, 1.6), (25, 0, 0, 1.9, 1.2, 1.0, 1.2, 1.2))
    for side, tall in ((1, big), (-1, big * 1.05)):
        s.hull((0, 4.9, 1.6 * side, .5, .2, .2, .35, .35),                                    # boom
               (9, 5.2 * big, 2.2 * side * tall, 1.5 * big, .7 * tall, .7 * tall, .9, .9),
               (17, 5.7 * big, 2.8 * side * tall, 2.6 * big, 1.6 * tall, 1.6 * tall, 1.4, 1.4),
               (23, 5.5 * big, 2.6 * side * tall, 1.7 * big, 1.1 * tall, 1.1 * tall, 1.0, 1.0), mirror=True)
    s.tube(4.9 * big, 0, (18.5, 1.0), (21, 1.6), (23.5, 1.6), (25.1, 1.1), mirror=True)      # thrusters
    s.wing((2.2, 0, 14, 17, .4), (4.0, 0, 15, 18, .4))                                        # arms
    s.wing((2.0, .9, 12, 14, .3), (4.6, 2.3 * big, 13, 15, .3))
    s.wing((2.0, -.9, 12, 14, .3), (4.6, -2.3 * big, 13, 15, .3))
    if rail:
        s.box(0, 2.2, 11, 25.3, 1.1, .7, .8)                                                  # dorsal rail


def mrai_razor(s: Ship) -> None:
    """A needle racer: a front splitter and two pairs of thin tail wings spread like an X."""
    s.hull((0, 0, -.35, .35, .15, .2, .25, .25), (3.0, 0, -.2, .95, .45, .55, .5, .7),        # body
           (6.3, 0, 0, 1.65, .7, .8, .8, 1.1), (9.0, 0, .05, 1.25, .65, .75, .7, .9),
           (11.46, 0, .05, .85, .5, .55, .5, .6))
    s.hull((3.8, 0, .25, .3, .05, .1, .2, .2), (5.4, 0, .75, .55, .4, .1, .25, .45),          # canopy
           (7.4, 0, .7, .35, .15, .1, .2, .3))
    s.wing((.3, -.45, .2, .9, .12), (1.65, -.45, .5, 1.5, .1))                                # splitter
    s.wing((1.55, -.45, 0, 1.6, .1), (1.75, -.45, 0, 1.6, .1))
    s.tube(1.2, .15, (7.0, .3), (8.2, .5), (11.0, .5), mirror=True)                           # engines
    s.wing((1.3, .35, 8.4, 10.6, .25), (3.3, 1.0, 9.6, 10.6, .1))                             # upper wings
    s.wing((1.3, -.2, 8.8, 10.8, .22), (3.96, -.95, 10.2, 11.2, .08))                         # lower wings


SHIPS = {
    "mrai-fury": partial(mrai_fury, nose=.9),
    "mrai-fury-lx": partial(mrai_fury, frame=True, out=1.65),
    "mrai-fury-mx": partial(mrai_fury, nose=.7, shield=True),
    "mrai-guardian": mrai_guardian,
    "mrai-guardian-mx": partial(mrai_guardian, big=1.2),
    "mrai-guardian-qi": partial(mrai_guardian, rail=True),
    **{f"mrai-razor{n}": mrai_razor for n in ("", "-ex", "-lx")},
}
