"""Decorative technical illustration for Word covers, without labels or data."""
from __future__ import annotations

from math import cos, pi, sin


def draw_technology(draw, motif: str, ink: str, accent: str, soft: str, paper: str, variant: int) -> None:
    """Draw a technical subject across a 3600 × 1080 RGB canvas."""
    illustrator = _Illustration(draw, ink, accent, soft, paper, variant)
    painters = {
        "patent": illustrator.patent,
        "chip": illustrator.chip,
        "crystal": illustrator.crystal,
        "orbit": illustrator.orbit,
    }
    painters[motif]()


class _Illustration:
    """Work in 1200 × 360 coordinates and mirror alternate compositions."""

    def __init__(self, draw, ink, accent, soft, paper, variant):
        self.draw = draw
        self.ink = ink
        self.accent = accent
        self.soft = soft
        self.paper = paper
        self.variant = variant
        self.mirror = variant % 2 == 0

    def points(self, points):
        return [(round(3 * (1200 - x if self.mirror else x)), round(3 * y)) for x, y in points]

    def line(self, points, color, width=1):
        self.draw.line(self.points(points), fill=color, width=max(1, round(width * 3)), joint="curve")

    def shape(self, points, fill, outline=None, width=1):
        pixels = self.points(points)
        self.draw.polygon(pixels, fill=fill)
        if outline:
            self.draw.line([*pixels, pixels[0]], fill=outline, width=round(3 * width), joint="curve")

    def oval(self, x, y, rx, ry, *, color=None, fill=None, width=1):
        p, q = self.points([(x-rx, y-ry), (x+rx, y+ry)])
        self.draw.ellipse((min(p[0], q[0]), p[1], max(p[0], q[0]), q[1]), fill=fill,
                          outline=color, width=max(1, round(3 * width)))

    def terminal(self, point, radius=4):
        x, y = point
        self.oval(x, y, radius, radius, color=self.accent, fill=self.paper, width=1.2)

    def patent(self):
        """Exploded view of a machined coupling and flanged housing."""
        cy = 179 + 3 * (self.variant % 5)
        for x in range(86, 1115, 21):
            self.line([(x, cy), (x + 10, cy)], self.accent, .7)
        self.line([(110, 286), (110, 312), (1055, 312), (1055, 281)], self.soft)
        for x in (110, 284, 540, 785, 1055):
            self.line([(x - 5, 320), (x + 5, 304)], self.accent, .8)
        for x, top in ((236, 105), (377, 86), (638, 60), (819, 79), (1028, 105)):
            self.line([(x, top), (x, top - 25), (x + 57, top - 25)], self.accent, .8)
            self.terminal((x + 57, top - 25), 3)
        self._shaft(120, cy, 24, 44, 112, bore=False)
        self._shaft(340, cy, 40, 73, 38, bore=True)
        self._shaft(506, cy, 50, 98, 132, bore=True)
        self._shaft(777, cy, 45, 93, 42, bore=True)
        self._shaft(928, cy, 26, 55, 100, bore=True)
        for x, rx, ry in ((378, 40, 73), (638, 50, 98), (819, 45, 93)):
            for step in range(6):
                angle = (step + .5) * pi / 3
                self.oval(x + rx * .8 * cos(angle), cy + ry * .8 * sin(angle), 3, 5,
                          color=self.accent, fill=self.paper)

    def _shaft(self, x, y, rx, ry, depth, *, bore):
        far = x + depth
        self.oval(x, y, rx, ry, color=self.ink, fill=self.paper, width=1.6)
        self.shape([(x, y-ry), (far, y-ry), (far, y+ry), (x, y+ry)], self.soft)
        for fraction in (-1, -.88, -.63, .57, .84, 1):
            height = y + ry * fraction
            self.line([(x, height), (far, height)], self.ink if abs(fraction) == 1 else self.accent,
                      1.5 if abs(fraction) == 1 else .65)
        self.oval(far, y, rx, ry, color=self.ink, fill=self.paper, width=1.7)
        self.oval(far, y, rx * .92, ry * .92, color=self.accent)
        if bore:
            self.oval(far, y, rx * .5, ry * .5, color=self.ink, fill=self.soft, width=1.4)
            self.oval(far-4, y, rx * .34, ry * .43, color=self.accent, fill=self.paper)

    def chip(self):
        """Isometric integrated circuit with routed leads and a ceramic carrier."""
        cx = 575 + 8 * (self.variant % 7)
        cy = 182

        def project(u, v, h=0):
            return cx + (u-v) * 1.31, cy + (u+v) * .38 - h

        def plate(size, bottom, top, fill):
            a, b, c, d = [project(u, v, top) for u, v in
                          ((-size, -size), (size, -size), (size, size), (-size, size))]
            lower = [project(u, v, bottom) for u, v in
                     ((size, -size), (size, size), (-size, size))]
            self.shape([d, c, lower[1], lower[2]], self.soft, self.ink, 1.4)
            self.shape([b, c, lower[1], lower[0]], self.accent, self.ink, 1.4)
            self.shape([a, b, c, d], fill, self.ink, 1.6)

        for side in (-1, 1):
            for index, track in enumerate(range(-102, 103, 23)):
                for reflect in (False, True):
                    uv = [(track, side * 125), (track, side * (163 + 8 * (index % 3))),
                          (track + 28 * (-1 if index < 4 else 1), side * 226),
                          (track * 1.13 + 38 * (-1 if index < 4 else 1), side * (238 + 9 * (index % 4)))]
                    route = [project(v, u) if reflect else project(u, v) for u, v in uv]
                    self.line(route, self.accent, 1.35)
                    self.terminal(route[-1], 3.4)
        plate(131, 0, 14, self.soft)
        for side in (-1, 1):
            for index in range(-90, 91, 20):
                for reflect in (False, True):
                    points = [(index, side * bound) for bound in (77, 95, 121)]
                    self.line([project(v, u, h) if reflect else project(u, v, h)
                               for (u, v), h in zip(points, (31, 24, 14))], self.ink, 2)
        plate(79, 24, 47, self.paper)
        for size in (63, 55):
            points = [project(u, v, 47) for u, v in
                      ((-size, -size), (size, -size), (size, size), (-size, size))]
            self.line([*points, points[0]], self.accent, 1)
        for u in range(-39, 40, 13):
            for v in range(-39, 40, 13):
                self.oval(*project(u, v, 47), 2.5, 1.6, fill=self.accent)

    def crystal(self):
        """Faceted crystal cluster on a sparse isometric material lattice."""
        center = 598 + 11 * (self.variant % 6)
        for row in range(5):
            y = 93 + row * 45
            for slot in range(17):
                x = 153 + slot * 54 + 27 * (row % 2)
                if slot:
                    self.line([(x-54, y), (x, y)], self.soft, .9)
                if row and 0 < slot < 16:
                    for delta in (-27, 27):
                        self.line([(x+delta, y-45), (x, y)], self.soft, .9)
                if (slot + 3 * row + self.variant) % 7 == 0:
                    self.oval(x, y, 4, 4, color=self.accent, fill=self.paper)
        for x, y, radius, height in (
            (center-266, 245, 85, 70),
            (center+250, 230, 95, 91),
            (center-113, 235, 109, 126),
            (center+136, 270, 101, 90),
            (center+11, 306, 143, 152),
        ):
            self._prism(x, y, radius, height)

    def _prism(self, x, y, radius, height):
        lower = [(x + radius * cos(i*pi/3), y + radius * .32 * sin(i*pi/3)) for i in range(6)]
        shoulder = [(px, py-height*.72) for px, py in lower]
        top = [(x + (px-x)*.58, y - height + (py-y)*.58) for px, py in lower]
        for i, color in enumerate((self.accent, self.soft, self.paper)):
            self.shape([lower[i], lower[i+1], shoulder[i+1], shoulder[i]], color, self.ink, 1.3)
        for i in range(6):
            j = (i+1) % 6
            self.shape([shoulder[i], shoulder[j], top[j], top[i]],
                       self.soft if i % 3 == 0 else self.paper, self.ink, 1.1)
        self.shape(top, self.paper, self.ink, 1.4)
        self.line([top[0], top[2], top[4], top[0]], self.accent, .8)
        self.line([top[1], top[3], top[5], top[1]], self.accent, .8)

    def orbit(self):
        """Engraved circular mark and registration geometry for IP reports."""
        cx = 596 + 11 * (self.variant % 6)
        cy = 180
        for side in (-1, 1):
            for i in range(4):
                rad = 180 + i * 38
                sweep = ([(cx+side*(rad + 115*sin(pi*t/45)), cy-123+t*5.45)
                          for t in range(46)])
                self.line(sweep, self.soft if i % 2 == 0 else self.accent, 1.2)
                self.terminal(sweep[10 + i * 7], 4)
        self.oval(cx, cy, 146, 146, color=self.ink, fill=self.paper, width=1.3)
        self.oval(cx, cy, 133, 133, color=self.accent)
        self.oval(cx, cy, 118, 118, color=self.soft, width=2)
        spokes = 60 if self.variant % 3 else 72
        for i in range(spokes):
            angle = i * 2 * pi / spokes
            r = 135 if i % 5 else 126
            self.line([(cx+r*cos(angle), cy+r*sin(angle)),
                       (cx+143*cos(angle), cy+143*sin(angle))], self.accent, .85)
        petals = 5 + self.variant % 4
        for offset in range(18):
            points = []
            for i in range(361):
                angle = i * pi / 180
                radius = 86 + 20 * cos(petals * angle + offset * pi / 13)
                points.append((cx + radius * cos(angle), cy + radius * sin(angle)))
            self.line(points, self.accent if offset % 4 == 0 else self.soft, 1.05)
        self.oval(cx, cy, 46, 46, color=self.ink, width=1.2)
        self.oval(cx, cy, 39, 39, color=self.accent)
        angle = self.variant * pi / 8
        core = [(cx + 29*cos(angle+i*pi/3), cy + 29*sin(angle+i*pi/3)) for i in range(6)]
        self.shape(core, self.soft, self.ink, 1.4)
        for i in range(3):
            self.line([core[i], (cx, cy), core[i+3]], self.accent, 1)
