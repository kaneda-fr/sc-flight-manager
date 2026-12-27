"""Origin."""
from functools import partial

from ship_kit import Ship


def orig_100(s: Ship) -> None:
    """A smooth flat drop with a long canopy and short wings at the very back, bladed at the tips."""
    s.hull((0, 0, -.45, .5, .15, .15, .3, .3), (2.5, 0, -.3, 1.25, .5, .5, .6, .8),           # body
           (7, 0, -.1, 2.1, .8, .9, 1.1, 1.4), (12, 0, 0, 2.5, .85, .95, 1.3, 1.7),
           (16.5, 0, .05, 2.4, .75, .8, 1.3, 1.7), (19.6, 0, .05, 1.8, .45, .5, 1.1, 1.3))
    s.hull((2.0, 0, .1, .35, .1, .1, .2, .2), (5.0, 0, .55, .9, .6, .2, .4, .7),              # canopy
           (8.3, 0, .65, .6, .25, .1, .35, .5))
    s.wing((2.2, 0, 10.8, 19.2, .7), (3.4, -.03, 13.4, 18.4, .5), (5.75, -.12, 14.7, 17.4, .22))
    s.fin(5.7, -.12, 14.9, 17.4, 1.65, .45, 16.4, 17.3, .14)                                  # tip blades
    s.fin(5.7, -.12, 15.2, 17.0, -1.35, .25, 16.3, 16.9, .12)


def orig_300(s: Ship, length=26.3, gun=0.0, racer=False) -> None:
    """Wings and two high struts from the wingtips back to the tail: a closed box seen from behind."""
    z = length - 26.3                                   # the nose moves, the rest stays
    s.hull((1.4 - z * .3, 0, -.5, .8, .4, .3, .4, .5), (5, 0, -.1, 1.7, 1.2, .9, .8, 1.1),    # body
           (10, 0, .1, 2.3, 1.55, 1.3, 1.1, 1.5), (17, 0, .15, 2.5, 1.45, 1.35, 1.2, 1.6),
           (23.5, 0, .2, 1.8, .9, 1.0, .9, 1.2))
    s.hull((3.4, 0, .55, .45, .1, .2, .3, .3), (6.5, 0, 1.45, .9, .6, .2, .4, .7),            # canopy
           (12.5, 0, 1.6, .75, .45, .2, .45, .6))
    s.hull((13, 0, 1.75, .8, .4, .3, .5, .7), (19, 0, 1.6, .7, .3, .3, .4, .6))               # spine
    s.wing((2.1, -.3, 10, 18.5, .7), (8.0, -.55, 17.6, 21.3, .35))                            # wings
    s.wing((8.0, -.55, 17.6, 21.3, .3), (7.0, .5, 19.6, 23.0, .25), (1.5, 3.6, 23.6, 26.3, .2))  # struts
    s.box(1.0, .2, 23.3, 25.0, 1.4, 1.3, .8, mirror=True)                                     # nozzles
    if gun:
        s.tube(0, -1.0, (-z - .2, .1), (-z + gun, .2), sides=6)                               # nose gun
    s.hull((2.0 - z * .3, 0, -.9, .25, .15, .25, .2, .15), (6, 0, -1.0, .45, .2, .35, .3, .3))  # chin mount
    if racer:
        s.box(.65, 2.1, 14, 22, .75, .7, .9, mirror=True)                                     # twin intakes


def orig_85x(s: Ship) -> None:
    """A snub with a round two-seat bubble, pinched waist and short drooping wings."""
    s.hull((0, 0, -.45, .65, .25, .3, .45, .45), (1.3, 0, -.3, 1.4, .55, .6, .9, 1.0),        # nose tub
           (3.2, 0, -.15, 1.9, .65, .8, 1.3, 1.3), (6.0, 0, -.05, 1.4, .8, .85, .9, 1.0),
           (10, 0, .1, 1.8, .75, .8, 1.1, 1.3), (13.1, 0, .15, 1.3, .55, .55, .9, 1.0))
    s.hull((2.1, 0, .35, 1.1, .35, .1, .6, .9), (3.5, 0, .5, 1.25, .75, .1, .7, 1.0),         # bubble
           (5.2, 0, .55, .9, .35, .1, .55, .7))
    s.wing((1.5, .1, 6.6, 11.2, .6), (5.05, -.7, 7.7, 8.6, .18))                              # wings
    s.fin(1.5, .6, 9.4, 12.2, .8, .2, 11.4, 12.4, .2)                                         # rear hoop
    s.wing((0, 1.45, 11.4, 12.4, .15), (1.7, 1.4, 11.4, 12.4, .15))


def orig_400i(s: Ship) -> None:
    """A long needle beak with a chin blade, a raised bridge and broad thin wings at the back."""
    s.hull((0, 0, .6, .45, .3, .3, .3, .3), (17, 0, .3, 2.7, 1.1, 1.4, 1.5, 1.8),             # beak and body
           (26, 0, .1, 4.8, 2.2, 2.6, 2.6, 3.2), (37, 0, 0, 7.2, 2.7, 3.4, 4.5, 5.0),
           (48, 0, 0, 8.6, 2.9, 3.5, 6.0, 6.0), (59, 0, .2, 6.8, 2.3, 2.4, 5.0, 4.8))
    s.fin(0, .5, .2, 4.5, -5.5, 0, .8, 2.8, .5, mirror=False)                                 # chin blade
    s.hull((25, 0, 2.3, 2.4, .3, .4, 1.6, 2.0), (31, 0, 3.6, 4.6, 1.9, .9, 3.0, 4.2),         # bridge
           (41, 0, 3.8, 4.9, 1.9, .9, 3.4, 4.4), (50, 0, 3.2, 3.4, 1.0, .5, 2.2, 3.0))
    s.wing((6.5, -.2, 30, 57, 1.8), (10, -.2, 39, 53, 1.1), (15.8, -.2, 43, 47.5, .5))        # wings
    s.fin(15.7, -.2, 43.5, 47.5, 2.6, .7, 46, 47.5, .35)                                      # tip blades
    s.fin(15.7, -.2, 43.5, 47.5, -2.2, .4, 46, 47, .3)


def orig_600i(s: Ship) -> None:
    """A broad flat yacht: pointed bow, deep centre body and two slab engine sponsons aft."""
    s.hull((0, 0, -.8, 4.0, 1.8, 1.8, 2.6, 2.6), (15, 0, -.3, 8.6, 4.2, 4.2, 5.0, 5.6),       # centre body
           (40, 0, 0, 12.5, 7.2, 6.8, 7.0, 8.5), (65, 0, 0, 12.5, 7.6, 7.2, 7.0, 9.0),
           (91.6, 0, .3, 9.0, 3.6, 3.8, 6.0, 6.5))
    s.hull((31, 0, 6.6, 2.5, .6, .6, 1.5, 2.0), (43, 0, 7.6, 5.4, 2.4, 1.0, 3.4, 4.8),        # dorsal cabin
           (60, 0, 7.4, 4.6, 1.8, 1.0, 3.0, 4.0))
    s.hull((43, 14, -.5, 1.5, 1.5, 1.5, 1.0, 1.0), (55, 18.5, -.5, 7.5, 3.8, 4.2, 5.0, 5.0),    # sponsons
           (68, 18.7, -.5, 7.3, 4.6, 4.8, 4.8, 4.8), (84, 17, -.5, 6.0, 3.2, 3.4, 3.4, 3.4),
           mirror=True)


def orig_890(s: Ship) -> None:
    """A superyacht: a very long flat foredeck, a tiered bridge and a broad stern."""
    s.hull((0, 0, 5.5, 1.5, 1.5, 1.5, 1.2, .8), (45, 0, 3, 13, 5, 10, 12, 4),                 # hull
           (94, 0, 1, 25, 7, 15, 20, 10), (127, 0, 0, 34, 8, 16, 24, 16),
           (175, 0, 0, 33, 8, 14, 23, 17), (205.5, 0, 2, 19, 5, 9, 14, 10))
    s.hull((86, 0, 9.5, 5, 1, 2, 3, 4), (110, 0, 12, 17, 4.5, 3, 11, 15),                     # lower tier
           (150, 0, 12, 21, 4.5, 3, 15, 19), (186, 0, 10, 14, 3, 2, 10, 12))
    s.hull((108, 0, 17, 6, 1, 1, 4, 5), (128, 0, 18, 13, 4, 1.5, 9, 12),                      # bridge
           (165, 0, 18, 12, 3.5, 1.5, 8, 11), (178, 0, 16, 8, 1.5, 1, 6, 7))
    s.tube(31, -2, (130, 3), (140, 5.5), (165, 5.5), (178, 3), mirror=True)                   # side intakes
    s.fin(0, 6, .5, 16, -9, 0, 5, 12, 1.0, mirror=False)                                      # prow


def _m_body(s: Ship, length: float, z: float) -> None:
    """The racers' shared body: a pointed nose, a fat middle and two nozzles; `z` stretches the nose."""
    s.hull((0, 0, -.2, .25, .15, .15, .15, .15), (2.4 + z, 0, -.15, 1.1, .45, .5, .5, .7),
           (5.0 + z, 0, 0, 1.55, .7, .75, .8, 1.0), (8.0 + z, 0, .05, 1.5, .55, .65, .9, 1.0),
           (length - 1.4, 0, .05, 1.2, .5, .5, .8, .9))
    s.hull((2.9 + z, 0, .35, .25, .05, .1, .15, .2), (4.3 + z, 0, .6, .45, .35, .1, .2, .35),  # canopy
           (5.6 + z, 0, .6, .35, .15, .1, .2, .3))
    s.tube(.65, .05, (length - 2.0, .55), (length, .5), mirror=True)                          # nozzles


def orig_m50(s: Ship) -> None:
    """A tiny racer: straight blade wings, two engines on the back under a tail bar."""
    _m_body(s, 11.06, 0)
    s.box(.65, .7, 6.0, 9.6, .8, .55, .8, mirror=True)                                        # top engines
    s.wing((1.4, -.1, 5.9, 8.4, .35), (5.02, -.1, 6.2, 7.0, .1))                              # wings
    s.wing((.3, -.25, .7, 1.7, .12), (1.2, -.3, 1.3, 1.9, .08))                               # canards
    s.fin(1.6, .3, 9.0, 10.6, 1.25, .1, 10.2, 11.0, .18)                                       # tail posts
    s.wing((0, 1.6, 10.1, 10.9, .14), (1.75, 1.6, 10.1, 10.9, .14))                         # tail bar


def orig_m60(s: Ship) -> None:
    """The M50's sister: a longer nose, drooping wings with two guns each and a low rear hoop."""
    _m_body(s, 11.74, .6)
    s.wing((1.4, .1, 6.2, 9.4, .35), (3.2, -.2, 6.9, 8.9, .24), (5.32, -.85, 7.3, 8.2, .1))   # wings
    for x, y in ((2.7, -.45), (3.5, -.65)):                                                   # guns
        s.tube(x, y, (5.2, .09), (7.8, .12), sides=6, mirror=True)
    s.wing((.3, -.2, 1.0, 2.0, .12), (1.3, -.35, 1.6, 2.1, .08))                              # canards
    s.fin(1.1, .4, 9.2, 10.8, .65, .1, 10.4, 11.0, .18)                                       # hoop
    s.wing((0, 1.05, 10.4, 11.0, .12), (1.2, 1.05, 10.4, 11.0, .12))


def orig_m80(s: Ship) -> None:
    """A long pointed fighter: a humped spine, clipped swept wings and two belly nacelles."""
    s.hull((0, 0, -.6, .12, .1, .1, .1, .1), (7.7, 0, -.2, 2.4, 1.0, .8, .7, 1.4),            # body
           (15, 0, .3, 3.6, 2.45, 1.55, 1.1, 2.4), (22, 0, .2, 3.8, 1.8, 1.2, 1.4, 2.6),
           (31.9, 0, 0, 2.6, .7, .8, 1.6, 1.8))
    s.hull((3.8, 0, -.05, .25, .05, .1, .15, .2), (8, 0, .8, .8, .45, .2, .4, .6),            # canopy
           (11, 0, 1.5, .6, .4, .2, .3, .5))
    s.hull((15, 5.0, -1.0, .6, .4, .4, .4, .4), (21, 5.2, -1.1, 1.7, .9, 1.0, 1.1, 1.1),      # nacelles
           (29, 5.0, -1.0, 1.3, .7, .8, .9, .9), mirror=True)
    s.wing((3.3, 0, 15.5, 29, 1.0), (6.0, -.3, 19.5, 27.5, .6), (8.8, -.7, 24, 29.5, .3))     # wings
    s.fin(3.0, 1.0, 24, 29, 1.3, 1.0, 28, 30, .3)                                             # fins


def orig_x1(s: Ship, gun=False, wings=False) -> None:
    """An open hover bike: a split nose, two long tail prongs and a belly fin."""
    s.hull((1.7, 0, -.05, .5, .15, .25, .3, .25), (2.7, 0, 0, .62, .28, .3, .35, .3),         # waist
           (3.5, 0, .05, .45, .2, .2, .25, .2))
    s.hull((.1, .42, .05, .03, .04, .04, .02, .02), (1.0, .46, 0, .14, .14, .14, .08, .08),   # nose prongs
           (2.0, .45, 0, .16, .18, .16, .1, .1), mirror=True)
    s.hull((3.0, .43, .1, .17, .14, .14, .1, .1), (5.27, .5, .22, .04, .04, .04, .02, .02), mirror=True)
    s.wing((.42, -.1, 3.2, 3.8, .06), (.5, .14, 4.9, 5.2, .05))                               # lower tail rails
    s.hull((.9, 0, -.05, .04, .04, .04, .03, .03), (1.8, 0, .1, .3, .15, .25, .15, .2))       # dash
    s.hull((2.6, 0, .3, .35, .35, .05, .1, .3), (3.9, 0, .25, .25, .15, .1, .08, .2))         # seat back
    s.fin(0, -.25, 1.6, 2.7, -.65, 0, 2.0, 2.45, .3, mirror=False)                            # belly fin
    if gun:
        s.tube(0, -.3, (0, .05), (1.6, .09), sides=6)
    if wings:
        s.wing((.4, -.15, 2.5, 3.3, .08), (.92, -.6, 2.9, 3.2, .04))


SHIPS = {
    **{f"orig-{n}": orig_100 for n in ("100i", "125a", "135c")},
    "orig-300i": partial(orig_300, gun=2.0),
    "orig-315p": partial(orig_300, length=24.84, gun=1.5),
    "orig-325a": partial(orig_300, length=27.55, gun=4.0),
    "orig-350r": partial(orig_300, gun=2.0, racer=True),
    "orig-85x": orig_85x,
    "orig-400i": orig_400i,
    **{f"orig-600i-{n}": orig_600i for n in ("executive-edition", "explorer", "touring")},
    "orig-890-jump": orig_890,
    "orig-m50": orig_m50,
    "orig-m60": orig_m60,
    "orig-m80": orig_m80,
    "orig-x1": orig_x1,
    "orig-x1-force": partial(orig_x1, gun=True),
    "orig-x1-velocity": partial(orig_x1, wings=True),
}
