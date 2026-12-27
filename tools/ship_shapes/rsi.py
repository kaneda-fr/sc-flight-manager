"""Roberts Space Industries."""
from functools import partial

from ship_kit import Ship


def aurora_mk_i(s: Ship) -> None:
    """A big glass cabin with a ring on each cheek, and four flat wing panels spread in a shallow X."""
    s.hull((0, 0, -.5, .5, .3, .35, .3, .3), (2.2, 0, -.1, 1.35, 1.3, 1.25, .8, .8),            # cabin
           (5.0, 0, 0, 1.4, 1.35, 1.25, .9, .9), (6.4, 0, 0, 1.1, 1.0, 1.0, .8, .8))
    s.tube(1.45, -.15, (3.8, .7), (4.3, 1.15), (5.4, 1.15), (5.9, .7), sides=8, mirror=True)    # rings
    s.hull((6.2, 0, .2, 1.3, .9, 1.0, 1.0, 1.0), (17.2, 0, .2, 1.3, .9, .9, 1.0, 1.0))         # spine
    s.wing((1.5, .7, 6.4, 17.6, .4), (2.7, 1.0, 7.8, 17.8, .35), (4.12, 1.9, 8.4, 16.4, .2))   # upper wings
    s.wing((1.5, -.5, 7.0, 16.8, .4), (2.7, -.8, 8.2, 17.0, .35), (4.12, -1.6, 9.0, 15.8, .2))  # lower wings
    s.box(0, 1.45, 5.6, 18.55, 1.3, .35)                                                       # top rail
    s.box(0, -1.05, 5.6, 17.6, 1.3, .35)                                                        # bottom rail


def aurora_mk_ii(s: Ship) -> None:
    """A dart between two very long wings raised in a V, with two short flat ones below."""
    s.hull((0, 0, -1.0, .35, .15, .15, .2, .2), (4, 0, -.6, 1.5, 1.0, .8, .7, .8),              # nose
           (9, 0, -.3, 2.6, 1.7, 1.2, 1.2, 1.6), (16, 0, -.3, 2.8, 1.4, 1.2, 1.5, 1.8),
           (19, 0, -.3, 1.8, .8, .8, 1.0, 1.2))
    s.wing((2.0, .2, 9.0, 15.0, .9), (5.5, 1.3, 13.0, 16.4, .5), (13.8, 4.9, 22.2, 23.6, .25))  # upper wings
    s.wing((2.4, -1.4, 11.0, 17.0, .6), (10.2, -2.0, 18.0, 20.5, .2))                           # lower wings
    s.wing((2.0, -.2, 16.0, 17.6, .5), (3.8, -.2, 19.0, 20.4, .4))                             # tail loops
    s.wing((3.8, -.2, 19.0, 20.4, .4), (2.0, -.2, 21.8, 23.0, .4))


def mantis(s: Ship, guns: bool = False) -> None:
    """A blunt bow, one long straight-edged plate on each side and two engine pods behind and above."""
    s.hull((0, 0, -.4, 1.7, .9, 1.0, 1.0, 1.0), (4.5, 0, 0, 3.0, 2.2, 2.0, 1.8, 2.0),           # cockpit
           (10, 0, .1, 3.3, 2.3, 2.1, 2.0, 2.4), (18, 0, .2, 2.8, 1.8, 1.6, 1.8, 2.0),
           (23, 0, .5, 2.0, .8, .8, 1.3, 1.3))
    s.hull((3.0, 3.8, -.9, .8, .4, .6, .5, .5), (8.0, 5.6, -.8, 2.7, 1.1, 1.5, 1.8, 2.0),      # side plates
           (19, 5.6, -.6, 2.7, 1.0, 1.2, 1.8, 2.0), (27.5, 8.0, -.3, .15, .2, .2, .1, .1),
           mirror=True)
    s.wing((2.5, 1.0, 17.0, 23.0, .5), (7.0, 1.6, 22.5, 25.0, .25))                             # pylons
    s.hull((20.5, 6.6, 1.8, .7, .5, .5, .4, .4), (23, 6.8, 1.9, 1.6, 1.0, .9, 1.0, 1.0),        # engine pods
           (26.5, 6.8, 1.9, 1.5, .9, .8, 1.0, 1.0), (29.6, 6.6, 1.9, .5, .3, .3, .3, .3), mirror=True)
    s.fin(7.5, 2.5, 22.5, 27.0, 1.0, .5, 25.5, 27.5)                                            # pod fins
    s.wing((1.5, 1.0, 20.0, 24.0, .4), (3.8, 1.5, 28.0, 29.0, .2))                              # tail blades
    if guns:
        s.tube(4.6, 1.3, (2.6, .25), (9.0, .25), (9.0, .6), (13.0, .6), sides=6, mirror=True)


def scorpius(s: Ship, turret: bool = True) -> None:
    """Four long wings in an open X behind a pointed nose."""
    s.hull((0, 0, -.2, .25, .15, .15, .15, .15), (5, 0, 0, 1.8, 1.1, .9, .8, 1.0),              # nose
           (9, 0, .2, 2.8, 1.7, 1.3, 1.5, 1.8), (16, 0, .2, 2.8, 1.4, 1.3, 1.6, 1.8),
           (21, 0, .2, 2.0, .9, .9, 1.2, 1.4))
    s.box(3.3, .1, 8.5, 20.0, 1.6, 1.7, .9, mirror=True)                                        # engine sides
    s.wing((3.6, .8, 8.0, 17.0, 1.0), (6.5, 2.2, 12.0, 17.0, .6), (16.3, 6.4, 20.0, 23.0, .3))  # upper wings
    s.wing((3.6, -.5, 9.0, 18.0, 1.0), (6.5, -1.9, 13.0, 18.5, .6), (16.3, -6.3, 20.0, 23.0, .3))
    s.box(16.3, 6.5, 18.2, 22.8, .35, .35, mirror=True)                                         # tip guns
    s.box(16.3, -6.4, 18.2, 22.8, .35, .35, mirror=True)
    if turret:
        s.hull((8.5, 0, 2.3, .6, .3, .3, .4, .5), (10, 0, 2.5, 1.0, .8, .5, .6, .8),
               (13, 0, 2.2, .8, .4, .3, .5, .6))
        s.box(.6, 3.3, 7.0, 10.5, .25, .25, mirror=True)


def constellation(s: Ship, length: float = 61.3, turrets: bool = True, bubble: bool = False,
                  lounge: bool = False) -> None:
    """A long flat hull with four separate engine pods: two high and close, two low and wide."""
    z = lambda v: v * length / 61.3
    nose = (((0, 3.0, 1.0), (z(1.8), 4.7, 1.7), (z(5), 5.1, 2.1)) if bubble else                # cockpit
            ((0, 2.2, .9), (z(5), 4.4, 2.0)))
    s.hull(*((at, 0, 0, half, up, up, half * .65, half * .7) for at, half, up in nose),
           (z(10), 0, 0, 3.8, 1.9, 1.8, 2.4, 2.8))
    s.hull((z(10), 0, 0, 3.6, 2.0, 1.9, 2.4, 2.6), (z(27), 0, 0, 3.8, 2.3, 2.1, 2.6, 2.8),      # neck
           (z(32), 0, .1, 6.0, 3.2, 2.9, 3.5, 4.0), (z(46), 0, .1, 6.0, 3.1, 2.9, 3.5, 4.0),
           (z(56), 0, .1, 4.0, 2.0, 1.8, 2.6, 3.0))
    s.wing((3.5, -.1, z(8), z(21), .9), (9.6, -.2, z(14), z(20), .35))                           # front vanes
    for x, y, start in ((7.3, 4.3, 33), (10.0, -5.0, 31)):
        s.hull((z(start), x, y, .9, .7, .7, .5, .5), (z(start + 8), x, y, 3.0, 1.6, 1.4, 2.0, 2.0),
               (z(start + 21), x, y, 3.1, 1.6, 1.4, 2.0, 2.0), (z(start + 28), x, y, 1.4, .7, .7, .9, .9),
               mirror=True)                                                                     # engine pods
    s.wing((4.0, 1.4, z(40), z(51), 1.0), (6.0, 3.6, z(43), z(52), .8))                         # upper pylons
    s.wing((3.0, -1.8, z(36), z(50), 1.6), (8.4, -4.6, z(40), z(50), 1.2))                      # lower pylons
    if lounge:
        s.hull((z(28), 0, 3.0, 2.6, .3, .8, 1.8, 2.2), (z(33), 0, 3.4, 4.6, 1.2, .8, 3.0, 4.0),  # upper deck
               (z(48), 0, 3.4, 4.6, 1.2, .8, 3.0, 4.0), (z(52), 0, 3.0, 3.2, .5, .8, 2.0, 2.8))
        s.box(0, 4.9, z(34), z(47), 3.0, .8)                                                    # roof window
        s.box(6.1, .7, z(34), z(39), .5, 1.1, mirror=True)                                      # side windows
        s.box(6.1, .7, z(41), z(45), .5, 1.1, mirror=True)
    elif turrets:
        s.box(0, 3.9, z(40), z(46), 2.6, 1.6, .7)
    if turrets:
        s.box(7.3, 6.5, z(43), z(46), 1.2, 1.4, .8, mirror=True)


def centaurus(s: Ship) -> None:
    """A broad arrowhead deck with engine pods stacked above and below its stern."""
    s.hull((0, 0, -.5, 2.0, .9, 1.0, 1.2, 1.4), (10, 0, 0, 6.0, 3.0, 2.5, 3.5, 4.0),            # bow
           (22, 0, .2, 9.0, 4.2, 3.4, 4.5, 6.0))
    s.hull((22, 0, .2, 9.5, 4.2, 3.6, 4.5, 6.5), (48, 0, .5, 16.5, 4.5, 4.0, 8.0, 11.0),        # deck
           (66, 0, .5, 13.0, 3.5, 3.5, 7.0, 9.0), (73, 0, .5, 9.0, 2.0, 2.0, 5.0, 6.0))
    s.hull((48, 14.0, 4.6, 2.0, 1.0, 1.0, 1.2, 1.2), (56, 15.0, 5.0, 5.0, 2.4, 2.0, 3.0, 3.0),  # upper pods
           (70, 15.0, 5.0, 4.6, 2.2, 2.0, 3.0, 3.0), (76, 15.0, 5.0, 2.0, 1.0, 1.0, 1.2, 1.2),
           mirror=True)
    ring = ((7.5, -5.2), (9.5, -8.8), (13.5, -9.0), (17.5, -6.0), (23.3, -2.0), (14.0, -3.6))  # lower pods,
    s._skin([[(13 + (x - 13) * k, -5.5 + (y + 5.5) * k, z) for x, y in ring]                    # splayed out
             for z, k in ((44, .3), (54, 1.0), (72, 1.0), (79, .45))], True)
    s.wing((8.0, -2.0, 55, 68, 1.4), (11.0, -5.0, 58, 70, 1.2))                                 # pylons
    s.wing((13.0, .5, 46, 60, .9), (23.3, -.2, 57, 62, .4))                                     # side blades
    s.hull((28, 0, 4.8, 2.0, .5, .5, 1.2, 1.6), (36, 0, 5.2, 3.5, 2.6, 1.0, 2.0, 2.8),          # superstructure
           (58, 0, 4.8, 3.0, 1.8, 1.0, 2.0, 2.6))
    s.fin(6.0, 3.5, 66, 78, 7.0, 2.5, 78, 82.1)                                                 # tail fins


def zeus(s: Ship, military: bool = False) -> None:
    """A flat arrowhead with a canted fin at each wing tip."""
    s.hull((0, 0, -.6, .5, .2, .2, .3, .3), (8, 0, 0, 2.6, 1.3, 1.1, 1.3, 1.6),                 # spine
           (20, 0, .3, 3.8, 2.4, 1.9, 2.0, 2.8), (36, 0, .3, 4.0, 2.2, 1.8, 2.2, 3.0),
           (44.5, 0, .2, 3.4, 1.2, 1.1, 2.0, 2.4))
    s.wing((1.5, -.3, 4.0, 38.0, 2.4), (5.5, -.3, 17.5, 40.0, 2.0), (11.0, -.4, 33.5, 40.0, .9))  # delta
    s.wing((5.0, -.1, 33.0, 44.0, 1.2), (10.0, -.3, 40.5, 45.6, .5))                            # tail vanes
    s.wing((10.5, -.4, 33.0, 40.0, .8), (12.8, -.4, 36.5, 41.0, .5))                            # tip roots
    s.fin(12.4, -.4, 35.0, 41.5, 4.2, 4.6, 41.0, 43.5, thick=.4)                                # tip fins
    s.box(5.0, .2, 35.0, 45.0, 2.4, 1.8, .8, mirror=True)                                       # engines
    if military:
        s.hull((19, 0, 2.9, .8, .3, .3, .5, .6), (22, 0, 3.2, 1.6, 1.3, .5, .9, 1.2),           # turrets
               (26, 0, 2.8, 1.2, .5, .4, .7, .9))
        s.box(.6, 4.0, 16.0, 21.0, .35, .35, mirror=True)
        s.box(0, -2.4, 20.0, 25.0, 2.0, 1.4, .7)


def apollo(s: Ship, length: float = 64.8) -> None:
    """A smooth flat hexagon with a small engine pod held out on each side at the back."""
    z = lambda v: v * length / 64.8
    s.hull((0, 0, -.5, 4.5, 1.6, 1.6, 3.0, 3.0), (z(7), 0, 0, 9.5, 3.4, 3.2, 5.0, 6.0),         # hull
           (z(22), 0, .2, 13.5, 4.6, 4.2, 7.0, 9.0), (z(44), 0, .2, 11.5, 4.6, 3.8, 7.0, 8.0),
           (z(60), 0, .4, 9.5, 3.6, 2.8, 6.0, 7.0), (z(64.8), 0, .4, 7.5, 2.0, 1.8, 5.0, 5.0))
    s.hull((z(17), 0, 4.3, 2.4, .4, .4, 1.4, 1.8), (z(23), 0, 4.8, 3.0, 1.6, .4, 2.0, 2.4),     # roof window
           (z(33), 0, 4.6, 2.6, 1.0, .4, 1.8, 2.0))
    s.wing((9.5, .2, z(43), z(56), 1.6), (17.0, .2, z(49), z(55), 1.0))                         # pylons
    s.hull((z(39), 19.0, .2, .8, .6, .6, .5, .5), (z(47), 20.0, .2, 4.2, 2.2, 2.0, 2.2, 2.2),   # pods
           (z(56), 19.5, .2, 3.8, 2.0, 1.8, 2.4, 2.4), (z(64.8), 19.0, .2, 1.2, .8, .8, .8, .8),
           mirror=True)
    s.wing((22.5, .2, z(45), z(49), .5), (27.5, .2, z(40), z(41), .25))                         # antennae


def perseus(s: Ship) -> None:
    """A gunship: a sharp bow, a raised bridge, swept side blades and paired engines."""
    s.hull((0, 0, -1.0, .6, .4, .4, .4, .4), (22, 0, -.5, 8.0, 3.0, 2.8, 4.0, 5.0),             # bow
           (45, 0, 0, 14.0, 5.0, 5.0, 7.0, 9.0), (70, 0, 0, 16.0, 6.0, 6.5, 8.0, 11.0),
           (86, 0, 0, 13.0, 5.0, 5.0, 7.0, 9.0), (93, 0, 0, 9.0, 3.0, 3.0, 5.0, 6.0))
    s.hull((44, 0, 6.0, 3.0, .5, 1.0, 2.0, 2.5), (52, 0, 7.0, 6.0, 4.0, 2.0, 3.5, 5.0),         # bridge
           (72, 0, 6.5, 6.5, 2.5, 2.0, 4.0, 5.5))
    s.box(0, 4.6, 18, 30, 7.0, 3.0, .8)                                                         # fore turret
    s.box(1.6, 6.4, 8, 20, .9, .9, mirror=True)
    s.wing((13.0, 0, 55, 76, 1.8), (19.0, 0, 67, 77, 1.0), (28.3, 0, 78, 82, .4))               # side blades
    s.hull((74, 14.5, 1.0, 2.0, 1.5, 1.5, 1.2, 1.2), (80, 15.0, 1.0, 4.4, 3.2, 3.0, 2.6, 2.6),  # engines
           (94, 15.0, 1.0, 4.2, 3.0, 2.8, 2.6, 2.6), (100.5, 15.0, 1.0, 2.4, 1.6, 1.6, 1.5, 1.5),
           mirror=True)
    s.fin(13.0, 4.0, 62, 76, 7.5, .5, 73, 77, thick=.8)                                         # upper fins
    s.wing((9.0, -4.5, 58, 74, 1.6), (15.0, -10.8, 70, 76, .8))                                 # low fins


def polaris(s: Ship) -> None:
    """A long narrow bow swelling to its widest near the stern, four engines on an X of struts."""
    s.hull((0, 0, -1.0, 2.5, 1.5, 1.5, 1.5, 1.5), (35, 0, 0, 7.0, 4.5, 4.0, 4.0, 4.5),          # bow
           (60, 0, 0, 13, 6.5, 6.0, 7, 8))
    s.hull((60, 0, 0, 14, 7.0, 6.5, 8, 9), (95, 0, 0, 26, 10.0, 9.0, 13, 17),                   # body
           (125, 0, 0, 36, 11.0, 10.0, 19, 25), (142, 0, 0, 32, 10.0, 10.0, 18, 22),
           (156, 0, 0, 20, 7.0, 7.0, 12, 14))
    s.hull((78, 0, 9.5, 5, 1.0, 1.0, 3, 4), (105, 0, 11.0, 14, 3.0, 2.0, 9, 11),                # deck
           (138, 0, 10.5, 13, 3.0, 2.0, 9, 11))
    for y in (14.5, -14.0):
        s.hull((128, 30, y, 2.5, 2.0, 2.0, 1.5, 1.5), (138, 30, y, 7.5, 6.0, 6.0, 4.0, 4.0),    # engines
               (158, 30, y, 7.5, 6.0, 6.0, 4.0, 4.0), (165.7, 30, y, 4.0, 3.0, 3.0, 2.5, 2.5),
               mirror=True)
        s.wing((18, y * .25, 132, 156, 4.0), (29, y * .9, 138, 156, 2.5))                       # struts
        s.wing((32, y * 1.2, 142, 156, 1.6), (41.4, y * 1.65, 148, 154, .8))                    # strut tips


def galaxy(s: Ship) -> None:
    """A wide flat lens, hexagonal from above, its broad rim closing round the stern."""
    s.hull((0, 0, -1.0, .8, .5, .5, .5, .5), (30, 0, -1.0, 14.5, 5.5, 4.5, 6, 7),               # lens
           (67, 0, -1.0, 31.2, 10.0, 8.5, 12, 14), (78, 0, -1.0, 17, 10.0, 8.5, 9, 10),
           (104, 0, -.5, 9, 6.0, 5.0, 5, 6))
    s.wing((27.5, -1.0, 62, 79, 4.5), (17.0, -.5, 100, 116, 4.0))                               # rim sides
    s.wing((0, -.5, 106, 116, 3.5), (17.0, -.5, 100, 116, 4.0))                                 # rim stern
    s.hull((103, 11, 0, 2.0, 2.0, 2.0, 1.2, 1.2), (108, 12, 0, 5.0, 5.0, 5.0, 3.0, 3.0),        # engines
           (119.8, 12, 0, 4.0, 4.0, 4.0, 2.5, 2.5), mirror=True)


def orion(s: Ship) -> None:
    """A miner: a long thin spine, an X of twelve ore pods amidships and four engines astern."""
    s.hull((0, 0, -8, 4, 3, 3, 2, 2), (40, 0, -4, 12, 9, 9, 6, 6), (110, 0, 0, 11, 11, 11, 6, 6),  # spine
           (145, 0, 0, 17, 17, 17, 9, 9), (255, 0, 0, 17, 17, 17, 9, 9), (270, 0, 0, 9, 9, 9, 5, 5))

    def block(z0, z1, near, far, half, sx, sy):
        """A box on a diagonal arm: its cross section turned 45 degrees."""
        k = .7071
        ring = [(sx * (r - t) * k, sy * (r + t) * k) for r, t in ((near, -half), (far, -half), (far, half), (near, half))]
        s._skin([[(x, y, z) for x, y in ring] for z in (z0, z1)], False)

    for sx in (1, -1):
        for sy in (1, -1):
            for z0 in (148, 183, 218):
                block(z0, z0 + 29, 26, 66, 10, sx, sy)                                          # ore pods
            block(160, 230, 12, 28, 3, sx, sy)                                                  # arms
            block(262, 280, 8, 36, 5, sx, sy)
            s.tube(sx * 27, sy * 27, (255, 9), (275, 17), (320, 17), (340, 11), sides=6)        # engines


def arrastra(s: Ship) -> None:
    """Three parallel hulls of nearly equal length reaching the bow, flared engines astern."""
    s.hull((2, 0, -1, 7, 2.5, 2.5, 4, 5), (30, 0, 0, 9, 6, 6, 6, 7), (70, 0, 0, 12, 9, 8, 8, 9),  # centre
           (104, 0, 0, 12, 4, 4, 8, 9))
    s.hull((0, 18, -1.5, 2.5, 1.5, 1.5, 1.5, 1.5), (12, 19, -1, 5.5, 3, 3, 3, 3.5),             # outer hulls
           (45, 22, -.5, 7, 5, 5, 4, 5), (84, 23, 0, 7, 4.5, 4.5, 4, 5), mirror=True)
    s.wing((8, 0, 42, 92, 5.0), (17, -.5, 40, 90, 4.0))                                         # bridging deck
    s.wing((27, -1, 40, 80, 3.0), (33.6, -1.5, 55, 75, 1.0))                                    # flanks
    s.hull((84, 21, 0, 5, 3.5, 3.5, 3, 3), (102, 24, 0, 8, 5, 5, 5, 5),                         # engines
           (124, 25.5, 0, 8.1, 4, 4, 5, 5), mirror=True)
    s.hull((38, 0, 8.5, 7, 1, 1, 4, 5), (55, 0, 9.0, 11, 4, 1, 7, 9),                           # bridge deck
           (88, 0, 8.0, 10, 3, 1, 6, 8))


def bengal(s: Ship) -> None:
    """A carrier: a flat flight deck on a narrow neck, a huge stern, a hangar pod on each side."""
    s.hull((0, 0, 0, 80, 8, 10, 70, 60), (25, 0, 0, 100, 10, 16, 90, 70),                       # bow deck
           (80, 0, 0, 100, 10, 18, 90, 70), (125, 0, 0, 55, 12, 25, 45, 35))
    s.hull((125, 0, 0, 55, 14, 30, 45, 35), (300, 0, 0, 65, 18, 40, 50, 40),                    # neck
           (450, 0, -5, 135, 25, 55, 100, 70), (850, 0, -5, 145, 28, 60, 110, 80),
           (985, 0, -5, 100, 20, 40, 70, 50))
    s.hull((550, 210, -30, 25, 25, 25, 16, 16), (600, 215, -30, 55, 55, 55, 34, 34),            # hangar pods
           (850, 215, -30, 55, 55, 55, 34, 34), (895, 210, -30, 30, 30, 30, 20, 20), mirror=True)
    s.wing((120, -20, 620, 830, 20), (170, -30, 660, 820, 16))                                  # pod pylons
    s.hull((540, 150, 85, 18, 14, 14, 10, 10), (600, 152, 88, 36, 28, 26, 20, 20),              # upper nacelles
           (840, 152, 88, 36, 28, 26, 20, 20), mirror=True)
    s.wing((110, 10, 650, 790, 14), (140, 68, 670, 780, 10))                                    # nacelle pylons
    s.hull((430, 0, 30, 45, 8, 10, 30, 36), (480, 0, 35, 55, 30, 10, 36, 45),                   # island
           (760, 0, 35, 50, 24, 10, 34, 42))
    s.hull((520, 0, 75, 20, 8, 10, 12, 16), (550, 0, 85, 24, 40, 20, 14, 18),                   # bridge tower
           (620, 0, 80, 20, 25, 15, 12, 16))
    s.fin(165, 105, 700, 730, 80, 45, 670, 675, thick=5)                                       # masts
    s.fin(215, -75, 700, 730, -90, 50, 790, 795, thick=5)


def salvation(s: Ship) -> None:
    """A tiny flat hexagon: a swept slab on each side and a tank on its back."""
    s.hull((0, 0, -.2, .7, .35, .5, .4, .4), (2.5, 0, 0, 1.2, 1.1, 1.4, .8, .7),                # cockpit
           (8.0, 0, 0, 1.3, 1.2, 1.5, .8, .7), (11.0, 0, 0, .9, .6, .7, .5, .5))
    s.wing((1.0, 0, 2.0, 8.0, 1.8), (2.7, 0, 1.3, 9.0, 1.4), (4.17, 0, 6.0, 8.5, .4))           # side slabs
    s.wing((1.0, .1, 7.0, 11.0, 1.0), (3.6, .1, 10.5, 12.9, .4))                                # tail slabs
    s.tube(0, 1.35, (4.6, .5), (5.0, .8), (8.6, .8), (9.0, .5))                                 # tank
    s.box(3.5, -.1, .9, 7.0, .25, .25, mirror=True)                                             # side rails


def skylark(s: Ship) -> None:
    """A stubby arrowhead with a forked nose, little tip fins and a gun slung underneath."""
    s.hull((.9, 0, 0, .45, .25, .25, .25, .3), (2.6, 0, .2, 1.0, .85, .7, .55, .6),             # body
           (5.0, 0, .3, 1.3, .85, .75, .8, .9), (6.6, 0, .25, 1.1, .5, .45, .7, .8))
    s.wing((.6, 0, 0, 5.6, .55), (2.4, -.05, 4.3, 6.2, .3), (3.0, -.05, 6.0, 6.5, .1))          # wings
    s.fin(1.0, .85, 3.9, 5.6, .7, .35, 5.4, 6.0, thick=.12)                                     # upper fins
    s.fin(2.5, 0, 5.0, 6.3, .45, .5, 6.3, 6.82, thick=.12)                                      # tip fins
    s.box(0, -1.15, 2.6, 5.6, .4, .4)                                                           # gun
    s.box(0, -.7, 4.2, 5.0, .2, .7)


SHIPS = {
    **{f"rsi-aurora-mk-i-{v}": aurora_mk_i for v in ("cl", "es", "ln", "lx", "mr", "se")},
    "rsi-aurora-mk-ii": aurora_mk_ii,
    "rsi-mantis": mantis,
    "rsi-meteor": partial(mantis, guns=True),
    "rsi-scorpius": scorpius,
    "rsi-scorpius-antares": partial(scorpius, turret=False),
    "rsi-constellation-mk-iv-andromeda": constellation,
    "rsi-constellation-mk-iv-aquila": partial(constellation, bubble=True),
    "rsi-constellation-mk-iv-phoenix": partial(constellation, length=66.8, lounge=True),
    "rsi-constellation-mk-iv-taurus": partial(constellation, length=68.8, turrets=False),
    "rsi-constellation-mk-v-centaurus": centaurus,
    "rsi-zeus-mk-ii-cl": zeus,
    "rsi-zeus-mk-ii-es": zeus,
    "rsi-zeus-mk-ii-mr": partial(zeus, military=True),
    "rsi-apollo-medivac": apollo,
    "rsi-apollo-triage": apollo,
    "rsi-hermes": partial(apollo, length=67.3),
    "rsi-perseus": perseus,
    "rsi-polaris": polaris,
    "rsi-galaxy": galaxy,
    "rsi-orion": orion,
    "rsi-arrastra": arrastra,
    "rsi-bengal": bengal,
    "rsi-salvation": salvation,
    "rsi-skylark": skylark,
}
