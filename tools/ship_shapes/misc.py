"""MISC."""
from ship_kit import Ship


def _freelancer(s: Ship, variant: str = "") -> None:
    """A fat tube with a round nose, two long side nacelles standing off it, swept hooked wings."""
    s.hull((0, 0, -.3, 1.1, .8, .9, .6, .7), (1.8, 0, -.1, 2.2, 1.9, 2.0, 1.1, 1.3),             # nose
           (7, 0, 0, 2.4, 2.7, 2.5, 1.3, 1.4), (12, 0, 0, 3.0, 2.8, 2.9, 1.7, 1.8),
           (16, 0, 0, 3.7, 3.0, 3.0, 2.0, 2.2), (22, 0, 0, 3.4, 2.9, 3.0, 2.0, 2.2))
    s.hull((22, 0, .2, 4.0, 3.2, 3.2, 3.0, 2.8), (29, 0, .2, 4.0, 3.4, 3.2, 3.0, 2.8),          # hold
           (36.7, 0, 0, 3.6, 2.4, 3.0, 2.4, 2.6))
    s.hull((22.5, 0, 3.2, 2.8, .2, .2, 2.0, 2.8), (25, 0, 3.4, 3.0, .8, .4, 2.0, 3.0),          # roof arch
           (30.5, 0, 3.4, 2.8, .2, .3, 2.0, 2.8))
    s.hull((28.8, 0, 4.0, .7, .3, .4, .4, .7), (31.8, 0, 4.0, .9, .5, .4, .5, .9))              # turret
    s.box(4.6, 0, 22.5, 25.5, 2.0, 1.0, mirror=True)                                            # pylons
    wide = variant == "max"
    x, half = (8.8, 2.8) if wide else (6.2, 1.35)
    s.hull((18.6, x, .3, half * .6, .8, .8, half * .4, half * .4),                              # nacelles
           (21, x, .3, half, 1.6, 1.7, half * .7, half * .7),
           (31, x, .3, half, 1.6, 1.7, half * .7, half * .7),
           (33, x, .4, half * .85, 1.1, 1.1, half * .6, half * .6), mirror=True)
    for dx in ((-1.3, 1.3) if wide else (0,)):
        s.tube(x + dx, .5, (33, 1.0), (35, .85), sides=8, mirror=True)                           # nozzles
    edge = x + half - .1
    tip = 15.7 if wide else 11.3
    s.wing((edge, -.4, 25, 33.5, .7), (tip - .6, -1.6, 29.2, 36.7, .35), (tip, -1.75, 31.5, 36.7, .25))
    s.box(4.4, -.2, 15.2, 18.2, 1.4, 1.2, .8, mirror=True)                                      # side guns
    s.tube(4.8, -.2, (11.8, .18), (15.2, .18), sides=6, mirror=True)
    s.hull((24, 0, -3.3, 1.8, .3, .6, 1.8, 1.4), (33, 0, -3.3, 1.8, .3, .6, 1.8, 1.4))          # belly box
    if variant == "dur":
        s.tube(9.3, 2.6, (22.5, .3), (23.8, .9), (31.5, .9), (32.5, .5), mirror=True)            # fuel tanks
        s.box(8.2, 1.7, 25, 29, 1.4, .5, mirror=True)
    if variant in ("dur", "mis"):
        s.tube(1.5, -1.6, (-.5, .25), (.8, .6), (3, .5), sides=6, mirror=True)                   # chin pods
    if variant == "mis":
        s.box(0, 3.0, 16.5, 22, 3.6, 1.0, .9)                                                    # missile bay


def _prospector(s: Ship, fortune: bool = False) -> None:
    """Dark round cockpit, a thin open spine, four ore bags on it (salvage arms on the Fortune), two podded engines."""
    s.hull((0, 0, -.5, 1.4, .8, .7, .8, .8), (2.5, 0, -.1, 2.4, 1.9, 1.5, 1.2, 1.4),             # cockpit
           (6.5, 0, 0, 2.7, 2.6, 1.9, 1.5, 1.6), (9.6, 0, 0, 2.9, 2.4, 1.9, 1.7, 1.8))
    if fortune:
        s.hull((9.6, 0, -.2, 2.3, 1.6, 1.7, 1.6, 1.6), (15.8, 0, -.2, 2.3, 1.6, 1.7, 1.6, 1.6))  # scrap bay
        for x in (-1.6, 1.6):
            s.box(x, 2.0, 9.6, 15.8, .4, .5)                                                     # rails
        s.box(4.0, -.4, 5.8, 8.6, 1.8, 1.4, .8, mirror=True)                                     # salvage heads
    else:
        s.box(0, 0, 9.6, 15.8, 2.4, 2.4)                                                         # spine
        for z in (9.7, 12.8):
            s.hull((z, 3.9, -.1, .9, 1.8, 1.9, .5, .5), (z + .5, 3.9, -.1, 1.4, 1.8, 1.9, .9, .9),  # ore bags
                   (z + 2.3, 3.9, -.1, 1.4, 1.8, 1.9, .9, .9), (z + 2.8, 3.9, -.1, .9, 1.8, 1.9, .5, .5), mirror=True)
        s.box(2.0, -.1, 10.5, 15, 1.6, .8, mirror=True)                                          # bag mounts
    s.hull((15.8, 0, .2, 3.0, 2.6, 2.2, 1.8, 2.0), (17.5, 0, .2, 4.0, 2.6, 2.2, 2.4, 2.6),       # aft body
           (22, 0, .3, 3.9, 2.0, 1.7, 2.6, 2.8), (25.35, 0, .5, 3.2, 1.1, .7, 2.4, 2.4))
    s.box(4.4, 0, 18, 21, 1.8, .8, mirror=True)                                                  # pylons
    s.tube(6.35, 0, (16.6, .8), (17.4, 1.28), (21, 1.28), (22.2, .7), mirror=True)               # engines
    s.tube(0, -2.3, (.6, .2), (2, .55), (5, .7), sides=6)                                        # tool under the nose


def _starlite(s: Ship) -> None:
    """A pointed bow, a bare fuel drum held between two long sponsons, a roll bar and two end discs aft."""
    s.hull((0, 0, -.3, 1.3, .5, .6, .7, .7), (3, 0, -.1, 3.0, 1.6, 2.0, 1.6, 1.8),               # bow
           (7, 0, 0, 4.0, 2.6, 2.8, 2.0, 2.4), (13, 0, 0, 3.6, 2.5, 3.0, 2.0, 2.4))
    s.tube(0, .1, (13, 2.6), (13.8, 3.2), (23.2, 3.2), (24, 2.6), sides=10)                      # drum
    s.box(0, -2.7, 13, 25, 4.6, 1.6)                                                             # keel
    s.hull((4, 4.0, -.2, .3, .3, .3, .2, .2), (9, 5.0, -.3, 1.3, 1.3, 1.4, .7, .8),              # sponsons
           (14, 4.9, -.4, 1.4, 1.4, 1.5, .8, .9), (25, 4.8, -.4, 1.2, 1.5, 1.8, .8, .9),
           (29, 4.6, -.3, 1.0, 1.0, 1.4, .6, .7), mirror=True)
    s.hull((24.5, 0, .2, 3.6, 2.6, 3.0, 2.6, 2.8), (29.5, 0, .2, 3.6, 2.6, 3.0, 2.6, 2.8))       # engine block
    s.tube(1.7, 0, (29.5, 1.5), (32.3, 1.2), mirror=True)                                        # nozzles
    s.box(4.5, 3.4, 26, 28, .6, 2.6, mirror=True)                                                # roll bar
    s.box(0, 4.6, 26, 28, 9.4, .4)
    s.box(7.3, -.2, 26, 28.5, 3.0, .8, mirror=True)                                              # disc arms
    s.hull((23.5, 9.4, -.2, .4, .8, .8, .4, .4), (25.5, 9.4, -.2, .7, 1.7, 1.7, .5, .5),         # end discs
           (28.5, 9.4, -.2, .7, 1.7, 1.7, .5, .5), (30.2, 9.4, -.2, .4, .8, .8, .4, .4), mirror=True)


def _expanse(s: Ship) -> None:
    """A deep belly, two long nacelles high on the back, two rows of four ore bags slung outboard."""
    s.hull((0, 0, -1, 1.4, .9, 1.0, .8, .8), (3, 0, -.8, 2.3, 1.9, 1.8, 1.2, 1.4),               # cockpit
           (9, 0, -.6, 2.8, 2.6, 3.2, 1.8, 1.6), (13, 0, -.3, 3.6, 2.8, 4.4, 2.6, 1.8),
           (25, 0, -.3, 3.6, 2.8, 4.4, 2.6, 1.8), (31, 0, .8, 3.0, 2.0, 2.6, 2.2, 1.4),
           (33.5, 0, 1.5, 2.2, 1.0, 1.0, 1.6, 1.2))
    s.hull((10, 4.7, 3.2, .8, .8, .8, .5, .5), (12.5, 5.0, 3.2, 1.5, 1.6, 1.5, .9, .9),          # nacelles
           (27, 5.2, 3.2, 1.6, 1.6, 1.5, 1.0, 1.0), (35.5, 5.2, 3.2, 1.3, .9, .9, .9, .9), mirror=True)
    for z in (16.3, 19.4, 22.5, 25.6):
        s.box(9.35, -2.0, z, z + 2.7, 2.5, 3.6, mirror=True)                                     # ore bags
    s.box(6.0, -.1, 17.5, 27, 5.0, .6, mirror=True)                                              # bag arms
    s.wing((2.8, 1.6, 14, 29, 1.4), (4.5, 2.8, 16, 29, 1.2))                                     # shoulders
    s.wing((2.2, -.8, 3.2, 6.6, .5), (5.2, -1.1, 4.5, 6.4, .3))                                  # canards
    s.box(0, 2.9, 15, 23, 3.6, .8, .9)                                                           # refinery hatch


def _reliant(s: Ship, variant: str = "kore") -> None:
    """A flying wing stood on edge: two tall blades above and below, a round engine pod on each side."""
    s.hull((1.5, 0, 0, .7, 1.1, 1.1, .4, .4), (2.4, 0, 0, 1.25, 2.4, 2.4, .7, .7),                # cockpit
           (4.0, 0, 0, 1.25, 2.3, 2.3, .7, .7), (5.0, 0, 0, 1.0, 1.7, 1.7, .6, .6))
    s.hull((5.0, 0, 0, 1.6, 1.5, 1.5, .9, .9), (7.0, 0, 0, 2.8, 1.4, 1.4, 1.6, 1.6),              # flat tail
           (12, 0, 0, 2.8, 1.2, 1.2, 1.8, 1.8), (15.83, 0, 0, 2.2, .7, .7, 1.6, 1.6))
    s.tube(0, 0, (0, .08), (1.6, .14), sides=4)                                                  # probe
    for up in (1, -1):
        s.fin(0, up * 1.4, 3.4, 7.4, up * 2.0, 0, 3.3, 7.0, .5, mirror=False)                     # root strut
        s.fin(0, up * 3.4, 3.1, 10.5, up * 3.2, 0, 3.1, 13.4, .7, mirror=False)                   # inner wing
        s.fin(0, up * 6.6, 3.1, 12.0, up * 8.4, 0, 3.4, 6.2, .6, mirror=False)                    # outer wing
        s.tube(0, up * 14.8, (2.4, .3), (3.4, .55), (6.0, .55), (7.0, .3), sides=6)              # tip pod
    s.box(3.0, 0, 7.6, 9.4, 1.0, .7, mirror=True)                                                # pylons
    s.tube(4.2, 0, (6.4, .6), (7.2, 1.3), (8.8, 1.35), (10, 1.0), mirror=True)                   # engines
    s.tube(4.2, 0, (10, .8), (11.2, .65), sides=6, mirror=True)
    if variant == "tana":
        for y in (14.8, -14.8):
            s.tube(0, y, (0, .14), (2.4, .2), sides=4)                                           # tip guns
    if variant == "sen":
        s.tube(0, -14.8, (2.6, .4), (3.4, .9), (5.0, .9), (5.8, .4), sides=6)                    # sensor cluster


def _starfarer(s: Ship, gemini: bool = False) -> None:
    """A low head under a broad tanker back whose sides slope out and down; two long spines joined at the tail."""
    s.hull((0, 0, -4, 2.8, 2.0, 2.2, 2.0, 2.0), (4, 0, -3.8, 6.0, 3.6, 4.0, 3.4, 3.8),          # head
           (17, 0, -3, 6.8, 5.2, 5.6, 4.2, 4.6))
    s.hull((15, 0, -1, 7.0, 6.0, 8.0, 4.5, 6.0), (26, 0, -1, 9.0, 9.0, 10, 5.5, 9.0),           # body
           (58, 0, -1, 9.0, 8.5, 10, 5.5, 9.0), (66, 0, 0, 6.0, 5.0, 5.0, 4.0, 4.0))
    s.hull((15, 9.0, 4.5, 1.6, 1.5, 2.0, 1.0, 1.0), (24, 9.4, 6.5, 3.0, 3.5, 3.0, 2.0, 2.0),    # spines
           (52, 9.4, 6.5, 3.0, 3.5, 3.0, 2.0, 2.0), (68, 9.4, 4.5, 2.8, 2.2, 2.0, 2.0, 2.0),
           (97, 9.6, 3.5, 2.5, 2.0, 1.8, 1.8, 1.8), mirror=True)
    for z0, z1, z2, z3 in ((19, 25, 52, 59), (62, 68, 81, 87)):                                 # sloping sides
        s._skin([[(8.0, -1 + 8.0 * k, z), (8.0 + 6.0 * k, -1 + 6.5 * k, z), (8.0 + 15.3 * k, -1 - 10 * k, z),
                  (8.0, -1 - 9.0 * k, z)] for z, k in ((z0, .55), (z1, 1), (z2, 1), (z3, .55))], True)
    s.box(0, 5.0, 87, 93, 15, 1.6)                                                              # tail bridge
    s.fin(10.5, 5, 85, 97, 5.5, 1.0, 95, 101, .8)                                               # tail fins
    s.hull((36, 0, 7.5, 2.0, .5, 1.0, 1.0, 2.0), (43, 0, 8.5, 3.6, 2.0, 2.0, 2.2, 3.6),         # dorsal hump
           (57, 0, 7.5, 2.4, 1.0, 1.5, 1.4, 2.4))
    s.tube(0, 9.2, (25, 1.6), (27, 2.4), (30, 2.4), (32, 1.4))                                  # top turret
    if gemini:
        s.tube(16, 2.8, (58, .5), (66, .7), (78, 1.3), (84, .9), sides=6, mirror=True)           # side guns


def _starlancer(s: Ship, tac: bool = False) -> None:
    """A long pointed nose, a broad rounded back, two square intakes and C-shaped blades out on the sides."""
    s.hull((0, 0, -.6, 1.0, .7, .9, .6, .6), (8, 0, -.3, 3.6, 1.8, 2.3, 2.0, 2.2),              # nose
           (26, 0, 0, 5.0, 3.0, 3.8, 3.0, 3.2), (33, 0, 0, 8.0, 4.2, 5.5, 5.0, 5.0))
    s.hull((33, 0, 0, 9.0, 4.4, 6.0, 6.0, 6.0), (42, 0, -.5, 9.5, 5.0, 7.5, 6.5, 6.5),          # back
           (65, 0, -.5, 10.5, 4.8, 7.0, 7.0, 6.5), (76, 0, 0, 10.0, 3.5, 4.5, 7.0, 6.0),
           (83.48, 0, 0, 6.0, 1.8, 2.0, 4.0, 3.5))
    s.hull((35, 13.8, .2, 2.8, 2.4, 2.4, 2.2, 2.2), (41, 14, .2, 4.3, 3.6, 3.6, 3.2, 3.2),      # nacelles
           (58, 14, .2, 4.3, 3.6, 3.6, 3.2, 3.2), (72, 13, .2, 3.0, 2.0, 2.0, 2.0, 2.0), mirror=True)
    s.wing((17.5, 1.6, 50, 57, .9), (21.0, 1.8, 51, 56, .7))                                     # blade struts
    s.wing((17.5, 1.6, 68, 74, .9), (21.0, 1.8, 69, 73, .7))
    s.hull((47, 22.5, 1.8, .7, .5, .5, .4, .4), (52, 23.3, 1.8, 2.3, .6, .6, 1.8, 1.8),         # side blades
           (73, 23.3, 1.8, 2.3, .6, .6, 1.8, 1.8), (75, 22.5, 1.8, .8, .5, .5, .5, .5), mirror=True)
    s.tube(0, 6.0, (30, 1.2), (33, 2.4), (37, 1.4))                                              # turrets
    s.tube(0, 5.6, (62, 1.4), (66, 2.8), (70, 1.6))
    if tac:
        s.tube(0, -7.5, (36, 1.2), (39, 2.0), (42, 1.2))                                         # belly turret
        s.tube(1.0, -7.8, (27, .35), (37, .35), sides=4, mirror=True)


def _hull_train(s: Ship, length: float, arm: float, reach: float, blocks: tuple, deep: float) -> None:
    """The big haulers, loaded: a cab, a thin spine carrying cross-shaped stacks of cargo, a four-engine tug."""
    u = length / 209
    s.hull((0, 0, -2 * u, 3 * u, 2 * u, 2.5 * u, 2 * u, 2 * u), (12 * u, 0, 0, 8 * u, 6 * u, 7 * u, 5 * u, 5 * u),   # cab
           (38 * u, 0, 0, 10 * u, 9 * u, 8 * u, 6 * u, 6 * u), (52 * u, 0, 0, 7 * u, 6 * u, 6 * u, 4 * u, 4 * u))
    s.box(0, 0, 52 * u, 150 * u, 4 * u, 4 * u)                                                  # spine
    side = (reach - arm / 2)
    for z in blocks:
        s.box(0, 0, z, z + deep, arm, arm)                                                      # hub
        s.box(arm / 2 + side / 2 + .4, 0, z, z + deep, side, arm, mirror=True)                  # side stacks
        for y in (1, -1):
            s.box(0, y * (arm / 2 + side / 2 + .4), z, z + deep, arm, side)                     # top and bottom
    s.hull((145 * u, 0, 0, 5 * u, 5 * u, 5 * u, 3 * u, 3 * u), (163 * u, 0, 0, 11 * u, 11 * u, 9 * u, 6 * u, 6 * u),  # tug
           (190 * u, 0, 0, 10 * u, 8 * u, 8 * u, 6 * u, 6 * u), (200 * u, 0, 0, 6 * u, 4 * u, 4 * u, 4 * u, 4 * u))
    for y in (14 * u, -14 * u):
        s.tube(20 * u, y, (166 * u, 3 * u), (172 * u, 6 * u), (198 * u, 6 * u), (209 * u, 4 * u), mirror=True)   # engines
        s.wing((7 * u, y * .3, 172 * u, 190 * u, 3 * u), (16 * u, y * .85, 178 * u, 194 * u, 2 * u))  # engine arms


def _hull_d(s: Ship) -> None:
    """Three cross-shaped cargo stacks."""
    _hull_train(s, 209, 17, 38, (60, 86, 112), 22)


def _hull_e(s: Ship) -> None:
    """Four cross-shaped cargo stacks."""
    _hull_train(s, 372.05, 25, 56, (112, 149, 186, 223), 33)


def _odyssey(s: Ship) -> None:
    """A long spearhead bow, a very broad flat after body, big nacelles and blades along its sides."""
    s.tube(0, -1.5, (0, .3), (15, .6), sides=4)                                                 # probe
    s.hull((13, 0, -2, 4, 2, 3, 2.5, 2.5), (25, 0, -1, 8, 4.5, 5, 5, 4.5),                      # bow
           (50, 0, 0, 12, 7, 8, 7, 7), (68, 0, 0, 15, 9, 10, 10, 9))
    s.hull((68, 0, 0, 20, 10, 11, 15, 14), (90, 0, 0, 21, 11, 13, 17, 15),                      # after body
           (130, 0, 0, 21, 10, 11, 17, 14), (152.3, 0, 2, 17, 6, 6, 14, 10))
    s.hull((46, 20, 0, 3, 3, 3, 2, 2), (50, 21, 0, 5.5, 4.5, 4.5, 3.5, 3.5),                    # bow pods
           (65, 21, 0, 4.5, 3.5, 3.5, 3, 3), mirror=True)
    s.box(14, 0, 55, 62, 9, 3, mirror=True)
    s.hull((84, 25, 4, 4, 4, 4, 3, 3), (92, 26, 4, 6, 5.5, 5.5, 4, 4),                          # nacelles
           (135, 26, 4, 6, 5.5, 5.5, 4, 4), (148, 25, 4, 4, 3.5, 3.5, 3, 3), mirror=True)
    s.tube(22, -8, (80, 3.5), (84, 5), (125, 5), (135, 3), mirror=True)                         # lower engines
    s.wing((31.5, 4, 92, 132, 1.6), (39.5, 3, 101, 122, 1.0))                                   # blades
    s.hull((72, 0, 10, 4, .5, 1, 3, 4), (84, 0, 11, 7, 3, 2, 5, 7), (100, 0, 10, 4, 1, 1, 3, 4))  # bridge deck


def _endeavor(s: Ship) -> None:
    """Six hundred metres of spine between a head with two round lobes and a broad stern."""
    s.hull((0, 0, -4, 8, 5, 6, 5, 5), (30, 0, 0, 18, 12, 12, 12, 12), (105, 0, 0, 16, 14, 14, 10, 10),  # head
           (130, 0, 0, 26, 18, 18, 18, 18), (200, 0, 0, 24, 16, 18, 16, 16), (225, 0, 0, 10, 8, 8, 6, 6))
    s.tube(52, 0, (128, 10), (142, 18), (188, 18), (202, 11), mirror=True)                      # front lobes
    s.box(30, 0, 148, 185, 20, 12, mirror=True)
    s.box(0, 0, 225, 420, 20, 18)                                                               # spine
    s.hull((285, 0, 0, 10, 12, 12, 7, 7), (300, 0, 0, 22, 16, 16, 14, 14),                      # hub
           (330, 0, 0, 22, 16, 16, 14, 14), (345, 0, 0, 10, 12, 12, 7, 7))
    s.hull((415, 0, 0, 14, 10, 10, 9, 9), (440, 0, 0, 34, 22, 20, 24, 22),                      # stern
           (570, 0, 0, 34, 20, 18, 24, 22), (600, 0, 0, 24, 12, 12, 18, 16))
    s.hull((420, 53, 0, 10, 10, 10, 7, 7), (440, 54, 0, 17, 17, 17, 10, 10),                    # stern drums
           (540, 54, 0, 17, 17, 17, 10, 10), (560, 52, 0, 10, 9, 9, 7, 7), mirror=True)
    s.tube(42, -27, (130, 8), (140, 13), (195, 13), (205, 8), mirror=True)                      # tanks below
    s.tube(42, -27, (460, 8), (470, 13), (550, 13), (560, 8), mirror=True)


def _slab(s: Ship, a: tuple, b: tuple, z0: float, z1: float, thick: float) -> None:
    """A mirrored plate from a to b in the (x, y) plane, `thick` across: the haulers' arms and cargo pads."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    k = thick / 2 / (dx * dx + dy * dy) ** .5
    nx, ny = -dy * k, dx * k
    s._skin([[(a[0] + nx, a[1] + ny, z), (b[0] + nx, b[1] + ny, z), (b[0] - nx, b[1] - ny, z),
              (a[0] - nx, a[1] - ny, z)] for z in (z0, z1)], True)


def _extends(shape, gap: float):
    """The two shapes of a ship that extends: `shape(ship, 0)` closed, `shape(ship, gap)` out."""
    def closed(s: Ship) -> None:
        shape(s, 0)
    closed.extended = lambda s: shape(s, gap)
    return closed


def _hull_a(s: Ship, gap: float) -> None:
    """A blunt cab with swept side blades, a short neck, a boxy tail."""
    s.hull((0, 0, -.3, 1.6, 1.0, 1.1, 1.1, 1.0), (3, 0, 0, 2.3, 2.0, 2.0, 1.4, 1.5),             # front
           (8, 0, 0, 2.9, 2.7, 2.5, 1.7, 1.9), (14, 0, 0, 2.7, 2.4, 2.3, 1.7, 1.9),
           (16.8, 0, 0, 1.9, 1.6, 1.6, 1.2, 1.3))
    s.wing((2.4, .8, 7.0, 16.8, .5), (4.65, 1.6, 11.2, 14.8, .2))                                # upper blades
    s.wing((2.0, -1.2, 9.0, 15.5, .4), (3.9, -2.6, 12.0, 14.5, .2))                              # lower blades
    s.box(0, 0, 16.6, 18.0 + gap, 1.4, 1.4)                                                      # neck
    s.hull((17.8 + gap, 0, 0, 2.4, 1.9, 1.9, 1.8, 1.8), (23.42 + gap, 0, 0, 2.4, 1.7, 1.7, 1.8, 1.8))  # tail
    if gap:
        for y in (1, -1):
            _slab(s, (.5, .4 * y), (3.3, 2.0 * y), 19.4, 21.0, .5)                               # arms
            _slab(s, (2.6, 3.0 * y), (4.4, .9 * y), 18.0, 22.4, .5)                              # pads


def _hull_b(s: Ship, gap: float) -> None:
    """One wide flat hull with a spearhead bow; its two halves part to let the cargo arms out."""
    s.hull((0, 0, -.6, 2.0, .7, .9, 1.3, 1.3), (6, 0, -.3, 4.6, 1.7, 2.0, 2.6, 3.0),             # bow
           (13, 0, 0, 7.0, 2.8, 3.0, 4.0, 4.4), (29, 0, 0, 7.4, 3.2, 3.2, 4.4, 4.8))
    s.hull((29 + gap, 0, 0, 8.3, 4.0, 3.6, 5.2, 5.2), (41 + gap, 0, 0, 7.6, 3.6, 3.2, 5.0, 4.8),  # stern
           (46.73 + gap, 0, 0, 5.3, 2.6, 2.4, 3.6, 3.6))
    s.hull((11, 0, 3.0, 2.0, .4, .5, 1.2, 2.0), (16, 0, 3.4, 2.8, .9, .6, 1.8, 2.8),             # top hatch
           (28, 0, 3.4, 2.4, .7, .6, 1.6, 2.4))
    s.wing((5.0, -.4, 8, 17, .6), (8.3, -.8, 14, 17, .3))                                        # strakes
    if gap:
        s.box(0, 0, 29, 29 + gap, 2.4, 2.4)                                                      # spine
        mid = 29 + gap / 2
        for y in (1, -1):
            _slab(s, (1.0, 1.0 * y), (5.2, 5.2 * y), mid - 2, mid + 2, 1.0)                      # arms
            _slab(s, (3.2, 7.6 * y), (7.8, 3.0 * y), 31, 27 + gap, .9)                           # pads


def _hull_c(s: Ship, gap: float) -> None:
    """A long straight trunk, a deep stern with a ridge, an engine cluster standing out on each side."""
    s.hull((0, 0, -2, 2.6, 1.4, 1.6, 1.6, 1.6), (7, 0, -1, 5.6, 4.0, 4.6, 3.0, 3.4),             # trunk
           (14, 0, 0, 6.6, 6.0, 6.6, 3.6, 4.0), (55, 0, 0, 6.8, 6.6, 7.0, 3.6, 4.0))
    z = gap
    s.hull((55 + z, 0, 0, 8.0, 8.0, 8.0, 4.5, 5.0), (64 + z, 0, 0, 10.6, 10.0, 8.4, 5.0, 7.0),   # stern
           (80 + z, 0, 0, 9.6, 9.0, 8.0, 4.5, 6.5), (91 + z, 0, 0, 5.4, 5.0, 5.0, 3.0, 3.5))
    s.hull((58 + z, 0, 10, 2.0, .5, .5, 1.0, 2.0), (68 + z, 0, 11, 2.6, 3.0, 1.5, .4, 2.6),      # ridge
           (82 + z, 0, 9, 1.6, 1.0, 1.0, .6, 1.6))
    s.hull((60 + z, 13.5, -1.5, 2.2, 3.0, 3.5, 1.5, 1.8), (68 + z, 14, -1.5, 4.0, 6.5, 7.0, 2.6, 2.8),  # engines
           (81 + z, 14, -1.5, 3.8, 6.0, 6.5, 2.4, 2.6), (88 + z, 13.5, -1.5, 2.4, 3.0, 3.4, 1.6, 1.8), mirror=True)
    s.box(10.0, -1.5, 68 + z, 76 + z, 3.0, 3.0, mirror=True)                                     # cluster roots
    if gap:
        s.box(0, 0, 55, 55 + gap, 4.0, 4.0)                                                      # spine
        for at in (66, 80):
            _slab(s, (1.5, 0), (19, 0), at - 2, at + 2, 2.0)                                     # side arms
            _slab(s, (19.8, -5), (19.8, 5), at - 5, at + 5, 1.6)                                 # side pads
            for y in (1, -1):
                _slab(s, (0, 1.5 * y), (0, 19 * y), at - 2, at + 2, 1.0)                         # top, bottom
                _slab(s, (0, 19.8 * y), (5, 19.8 * y), at - 5, at + 5, 1.6)


SHIPS = {"misc-freelancer": _freelancer,
         "misc-freelancer-dur": lambda s: _freelancer(s, "dur"),
         "misc-freelancer-max": lambda s: _freelancer(s, "max"),
         "misc-freelancer-mis": lambda s: _freelancer(s, "mis"),
         "misc-prospector": _prospector,
         "misc-fortune": lambda s: _prospector(s, True),
         "misc-starlite": _starlite,
         "misc-expanse": _expanse,
         "misc-hull-a": _extends(_hull_a, 6),
         "misc-hull-b": _extends(_hull_b, 26),
         "misc-hull-c": _extends(_hull_c, 35),
         "misc-hull-d": _hull_d,
         "misc-hull-e": _hull_e,
         "misc-odyssey": _odyssey,
         "misc-endeavor": _endeavor,
         "misc-starfarer": _starfarer,
         "misc-starfarer-gemini": lambda s: _starfarer(s, True),
         "misc-starlancer-max": _starlancer,
         "misc-starlancer-bld": _starlancer,
         "misc-starlancer-tac": lambda s: _starlancer(s, True),
         "misc-reliant-kore": _reliant,
         "misc-reliant-mako": _reliant,
         "misc-reliant-sen": lambda s: _reliant(s, "sen"),
         "misc-reliant-tana": lambda s: _reliant(s, "tana")}
