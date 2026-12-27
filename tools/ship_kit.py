"""The simple volumes the ship models are made of. See tools/build_ship_models.py for the axes."""
from __future__ import annotations

from pathlib import Path

from check_ship_models import write_glb


class Ship:
    def __init__(self) -> None:
        self.points: list[tuple] = []
        self.faces: list[tuple] = []
        self.extended: Ship | None = None      # the second shape of a ship that extends, in the same metres

    def _add(self, points, faces, mirror: bool = False) -> None:
        """A closed volume, its faces all turned the same way; turned outwards here."""
        volume = 0.0
        for a, b, c in faces:
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = points[a], points[b], points[c]
            volume += ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)
        if volume < 0:
            faces = [(a, c, b) for a, b, c in faces]
        at = len(self.points)
        self.points += points
        self.faces += [(a + at, b + at, c + at) for a, b, c in faces]
        if mirror:
            self._add([(-x, y, z) for x, y, z in points], [(a, c, b) for a, b, c in faces])

    def _skin(self, rings, mirror: bool) -> None:
        n, points, faces = len(rings[0]), [p for ring in rings for p in ring], []
        for r in range(len(rings) - 1):
            for i in range(n):
                a, b = r * n + i, r * n + (i + 1) % n
                faces += [(a, b, b + n), (a, b + n, a + n)]
        last = len(points) - n
        for i in range(1, n - 1):
            faces += [(0, i + 1, i), (last, last + i, last + i + 1)]
        self._add(points, faces, mirror)

    def hull(self, *sections, mirror: bool = False) -> None:
        """Six-sided slices from front to back: (z, x, y, half, up, down, roof, floor). `half`: half
        width at height y; `up`, `down`: to the roof and to the floor, `roof`, `floor`: their half widths."""
        self._skin([[(x + roof, y + up, z), (x + half, y, z), (x + floor, y - down, z),
                     (x - floor, y - down, z), (x - half, y, z), (x - roof, y + up, z)]
                    for z, x, y, half, up, down, roof, floor in sections], mirror)

    def wing(self, *ribs, mirror: bool = True) -> None:
        """Slices from root to tip: (x, y, front, back, thick). Sharp edges in front, blunt behind."""
        self._skin([[(x, y, front), (x, y + thick / 2, front + (back - front) * .35), (x, y + thick * .3, back),
                     (x, y - thick * .3, back), (x, y - thick / 2, front + (back - front) * .35)]
                    for x, y, front, back, thick in ribs], mirror)

    def fin(self, x, y, front, back, height, lean, top_front, top_back, thick=.2, mirror: bool = True) -> None:
        """An upright blade standing at (x, y); `lean`: how far out its top is."""
        self._skin([[(px, py, f), (px + t, py, (f + b) / 2), (px, py, b), (px - t, py, (f + b) / 2)]
                    for px, py, f, b, t in ((x, y, front, back, thick / 2),
                                            (x + lean, y + height, top_front, top_back, thick / 3))], mirror)

    def box(self, x, y, z0, z1, wide, high, taper=1.0, mirror: bool = False) -> None:
        """Wide and high at z0, `taper` times that at z1."""
        self._skin([[(x + sx * wide * k / 2, y + sy * high * k / 2, z) for sx, sy in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
                    for z, k in ((z0, 1), (z1, taper))], mirror)

    def tube(self, x, y, *rings, sides=8, flat=1.0, mirror: bool = False) -> None:
        """Rings (z, radius) around an axis along z: engines, tanks, barrels."""
        from math import cos, pi, sin
        self._skin([[(x + r * cos(2 * pi * (i + .5) / sides), y + flat * r * sin(2 * pi * (i + .5) / sides), z)
                     for i in range(sides)] for z, r in rings], mirror)

    def _split(self, longest: float) -> None:
        """Halve the long edges. The page paints whole faces from far to near: long ones would cover
        what is in front of them. It draws no line between two faces that are level."""
        points, faces = self.points, self.faces

        def length(a, b):
            return sum((p - q) ** 2 for p, q in zip(points[a], points[b]))
        while True:
            halves: dict[tuple, int] = {}
            for t in faces:
                a, b = max(((t[i], t[(i + 1) % 3]) for i in range(3)), key=lambda e: (length(*e), min(e), max(e)))
                if length(a, b) > longest ** 2 and (key := (min(a, b), max(a, b))) not in halves:
                    halves[key] = len(points)
                    points.append(tuple((p + q) / 2 for p, q in zip(points[a], points[b])))
            if not halves:
                return
            done, todo = [], list(faces)
            while todo:
                a, b, c = todo.pop()
                for x, y, z in ((a, b, c), (b, c, a), (c, a, b)):
                    m = halves.get((min(x, y), max(x, y)))
                    if m is not None:
                        todo += [(x, m, z), (m, y, z)]
                        break
                else:
                    done.append((a, b, c))
            faces[:] = done

    def _box(self) -> tuple[list, list]:
        return tuple([f(p[i] for p in self.points) for i in range(3)] for f in (min, max))

    def _mesh(self, size: float) -> tuple[list, list]:
        """Split, centred on its own middle and scaled by `size`."""
        mid = [(a + b) / 2 for a, b in zip(*self._box())]
        self._split(size * .16)
        # z back to front, so the faces turn over
        return ([((x - mid[0]) / size, (y - mid[1]) / size, (mid[2] - z) / size) for x, y, z in self.points],
                [(a, c, b) for a, b, c in self.faces])

    def save(self, path: Path) -> None:
        low, high = (self.extended or self)._box()      # the larger shape sets the scale of both
        size = max(b - a for a, b in zip(low, high))
        write_glb(path, *self._mesh(size), extended=self.extended and self.extended._mesh(size))
