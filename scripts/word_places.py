"""Original architectural illustrations for Word cover pages rendered at 3600 × 1080."""
from __future__ import annotations

from random import Random


def _mix(first: str, second: str, proportion: float) -> str:
    """Blend two RGB colors, using the paper color for printed tints."""
    channels = (
        round(int(first[i:i + 2], 16) * (1 - proportion) + int(second[i:i + 2], 16) * proportion)
        for i in (1, 3, 5)
    )
    return "#" + "".join(f"{value:02x}" for value in channels)


class _Drawing:
    """Draw in 1200 × 360 design units with three output pixels per unit."""

    def __init__(self, draw, ink: str, accent: str, soft: str, paper: str):
        self.draw = draw
        self.paper = paper
        self.ink = ink
        self.accent = accent
        self.soft = _mix(accent, soft, 0.78)
        self.light = _mix(accent, paper, 0.91)
        self.shade = _mix(ink, paper, 0.72)
        self.line_color = _mix(ink, paper, 0.43)

    @staticmethod
    def _point(point):
        return tuple(round(3 * coordinate) for coordinate in point)

    def polygon(self, points, fill):
        self.draw.polygon([self._point(pt) for pt in points], fill=fill)

    def line(self, points, color, width=1):
        self.draw.line([self._point(pt) for pt in points], fill=color, width=max(1, round(3 * width)))

    def rect(self, x, y, w, h, color):
        self.draw.rectangle([self._point((x, y)), self._point((x + w, y + h))], fill=color)

    def ellipse(self, x, y, w, h, color):
        self.draw.ellipse([self._point((x, y)), self._point((x + w, y + h))], fill=color)


def _tower(d, x, base, width, height, depth, fill, glazing, *, setback=0, floors=11, bays=4):
    y = base - height
    rise = depth * 0.41
    if setback:
        _tower(d, x + width * .18, base - height + 3, width * .63, setback, depth * .64,
               d.light, glazing, floors=3, bays=bays - 1)
    d.polygon([(x, y), (x + depth, y - rise), (x + width + depth, y - rise), (x + width, y)], d.paper)
    d.polygon([(x + width, y), (x + width + depth, y - rise),
               (x + width + depth, base - rise), (x + width, base)], d.soft)
    d.rect(x, y, width, height, fill)
    d.line([(x, base), (x, y), (x + depth, y - rise), (x + width + depth, y - rise),
            (x + width + depth, base - rise), (x + width, base), (x + width, y), (x, y)], d.line_color, .7)
    d.line([(x + width, y), (x + width + depth, y - rise)], d.line_color, .65)
    for floor in range(floors):
        top = y + 7 + floor * (height - 14) / floors
        for bay in range(bays):
            span = (width - 10) / bays
            d.rect(x + 6 + bay * span, top, span * .72, max(2, (height - 14) / floors * .49), glazing)
        d.line([(x + width + 3, top + 2), (x + width + depth - 3, top - rise + 5)], d.shade, .75)


def _skyline(d, variant):
    rnd = Random(variant)
    for index, x in enumerate(range(56, 1140, 56)):
        width = rnd.randrange(31, 57)
        height = rnd.randrange(47, 111)
        base = 269 + rnd.randrange(-12, 15)
        d.rect(x, base - height, width, height, d.light)
        if index % 3 == 0:
            d.rect(x + 5, base - height - 6, width - 12, 6, d.light)
        for y in range(base - height + 8, base - 4, 10):
            d.line([(x + 5, y), (x + width - 6, y)], d.soft, .7)

    buildings = [
        (39, 296, 66, 93, 26), (132, 303, 81, 182, 38), (247, 309, 102, 134, 31),
        (376, 293, 71, 238, 34), (482, 316, 113, 170, 36), (627, 300, 70, 126, 24),
        (726, 304, 114, 211, 29), (878, 317, 89, 154, 29), (1002, 308, 103, 99, 31),
    ]
    for index, (x, base, width, height, depth) in enumerate(buildings):
        height += rnd.randrange(-13, 14)
        fill = d.soft if index in (1, 3, 6) else d.light
        glazing = d.accent if index in (1, 6) else d.shade
        _tower(d, x, base, width, height, depth, fill, glazing,
               setback=13 if index in (3, 7) else 0, floors=max(5, height // 15), bays=3 + index % 3)

    d.polygon([(25, 316), (235, 314), (514, 320), (856, 328), (1175, 322), (1067, 335),
               (715, 338), (417, 332), (129, 332)], d.light)
    d.line([(39, 326), (219, 325), (499, 330), (825, 336), (1128, 328)], d.shade, .85)
    for x, y in [(45, 316), (62, 317), (94, 319), (341, 324), (354, 324), (661, 328),
                 (674, 328), (681, 329), (973, 328), (985, 327), (1130, 322), (1140, 321)]:
        d.line([(x, y - 9), (x, y + 2)], d.line_color, .8)
        d.ellipse(x - 4, y - 13, 8, 10, d.soft)


def _shed(d, x, y, width, depth, height, shift=0):
    # Sawtooth roof and continuous industrial clerestory.
    eject_x, eject_y = depth, -depth * .51
    elevation = y - height
    d.polygon([(x + width, elevation), (x + width + eject_x, elevation + eject_y),
               (x + width + eject_x, y + eject_y), (x + width, y)], d.soft)
    steps = 5
    span = width / steps
    for i in range(steps):
        left = x + i * span
        right = left + span
        peak = right - span * .23
        top = elevation - 39 - (i + shift) % 3 * 2
        d.polygon([(left, elevation), (peak, top), (peak + eject_x, top + eject_y),
                   (left + eject_x, elevation + eject_y)], d.light)
        d.polygon([(peak, top), (right, elevation),
                   (right + eject_x, elevation + eject_y), (peak + eject_x, top + eject_y)], d.accent)
        for line in range(1, 6):
            portion = line / 6
            jx, jy = eject_x * portion, eject_y * portion
            d.line([(left + jx, elevation + jy), (peak + jx, top + jy)], d.shade, .65)
            d.line([(peak + jx, top + jy), (right + jx, elevation + jy)], d.paper, .72)
        d.line([(left, elevation), (peak, top), (peak + eject_x, top + eject_y),
                (left + eject_x, elevation + eject_y), (left, elevation)], d.line_color, .95)
    d.rect(x, elevation, width, height, d.light)
    d.rect(x, elevation + 17, width, 22, d.soft)
    for i in range(1, int(width / 11)):
        d.line([(x + i * 11, elevation + 17), (x + i * 11, elevation + 39)], d.paper, 1)
    for bay in range(steps):
        left = x + bay * span
        d.line([(left + 2, elevation + 42), (left + 2, y)], d.shade, .8)
        d.rect(left + span * .28, y - 43, span * .44, 42, d.soft)
        for stripe in range(1, 8):
            level = y - 43 + stripe * 5
            d.line([(left + span * .28, level), (left + span * .72, level)], d.shade, .62)
    d.line([(x, y), (x, elevation), (x + width, elevation), (x + width, y),
            (x + width + eject_x, y + eject_y), (x + width + eject_x, elevation + eject_y)], d.line_color, 1)


def _factory(d, variant):
    rnd = Random(variant)
    d.polygon([(33, 281), (427, 178), (1166, 214), (948, 337), (170, 333)], d.light)
    for dx in (7, 38, 67):
        d.line([(722 + dx, 327), (931 + dx, 219), (1135, 225 + dx * .17)], d.soft, 1)

    x = 146 + rnd.randrange(-10, 11)
    for index in range(3):
        px, py = x + index * 44, 115 + index * 8
        width, height = 27, 100 + rnd.randrange(-18, 20)
        top = py - height + 34
        d.rect(px, top, width, py - top + 63, d.soft)
        d.ellipse(px, top - 5, width, 10, d.shade)
        d.ellipse(px + 3, top - 3, width - 6, 5, d.light)
        for level in range(top + 17, py + 48, 19):
            d.line([(px, level), (px + width, level)], d.shade, .75)
    _shed(d, 666, 262, 327, 150, 71, variant + 1)
    _shed(d, 103, 276, 533, 147, 93, variant)

    # Loading ramps and two trailers give the facade scale.
    for x, y in [(246, 297), (406 + rnd.randrange(-38, 24), 318), (875, 287)]:
        d.polygon([(x, y), (x + 23, y - 14), (x + 95, y - 14), (x + 69, y)], d.light)
        d.rect(x, y - 1, 69, 15, d.paper)
        d.line([(x, y + 14), (x, y), (x + 23, y - 14), (x + 95, y - 14),
                (x + 95, y), (x + 69, y + 14), (x + 69, y), (x, y)], d.line_color, .8)
        d.polygon([(x + 69, y), (x + 85, y - 8), (x + 108, y - 8), (x + 112, y + 4),
                   (x + 106, y + 14), (x + 69, y + 14)], d.soft)
        d.rect(x + 91, y + 1, 16, 5, d.shade)
        for axle in (12, 41, 93):
            d.ellipse(x + axle, y + 10, 9, 9, d.ink)


def _storefront(d, x, floor, width, height, style, rnd):
    roof = floor - height
    wall = d.light if style % 3 != 2 else d.soft
    recess = d.soft if style % 2 else d.shade
    d.rect(x, roof, width, height, wall)
    d.rect(x - 2, roof, width + 4, 6, d.accent if style % 3 == 0 else d.shade)
    d.rect(x + 4, roof + 8, width - 8, 2, d.paper)
    d.line([(x + width, roof + 6), (x + width, floor)], d.line_color, .9)
    windows = 4 if width > 131 else 3
    available = (width - 20) / windows
    for row in range(max(0, (height - 74) // 35)):
        for window in range(windows):
            wx = x + 10 + window * available + 3
            wy = roof + 19 + row * 35
            d.rect(wx, wy, available - 12, 22, d.paper)
            d.rect(wx + 2, wy + 2, available - 16, 18, recess)
            d.line([(wx + available / 2 - 6, wy), (wx + available / 2 - 6, wy + 23)], d.paper, .8)
            d.line([(wx - 2, wy + 22), (wx + available - 10, wy + 22)], d.line_color, .85)

    door_x = x + width * (.72 if style % 2 else .24)
    d.rect(x + 6, floor - 51, width - 12, 48, d.soft)
    for window in range(windows):
        wx = x + 10 + window * available
        d.rect(wx, floor - 47, available - 4, 33, recess)
        d.line([(wx + 3, floor - 18), (wx + available - 9, floor - 42)], d.paper, .85)
        d.line([(wx + 4, floor - 16), (wx + available - 6, floor - 37)], d.paper, .5)
    d.rect(door_x, floor - 46, 19, 45, d.paper)
    d.rect(door_x + 3, floor - 42, 13, 36, recess)
    d.rect(door_x + 4, floor - 20, 5, 2, d.ink)

    if style % 4 != 1:
        parts = rnd.choice((7, 9, 11))
        for idx in range(parts):
            left = x + 5 + idx * (width - 10) / parts
            right = x + 5 + (idx + 1) * (width - 10) / parts
            fill = d.accent if (idx + style) % 2 else d.paper
            d.polygon([(left, floor - 66), (right, floor - 66),
                       (right + 5, floor - 48), (left + 5, floor - 48)], fill)
            d.rect(left + 5, floor - 48, right - left, 5, _mix(fill, d.ink, .14))
    else:
        d.rect(x + 5, floor - 61, width - 10, 10, d.accent)
        d.line([(x + 5, floor - 51), (x + width - 5, floor - 51)], d.line_color, 1)


def _retail(d, variant):
    rnd = Random(variant)
    roofs = [(48, 125, 147), (173, 141, 221), (314, 114, 178), (428, 159, 206),
             (587, 117, 143), (704, 148, 226), (852, 132, 171), (984, 160, 195)]
    for index, (x, width, height) in enumerate(roofs):
        _storefront(d, x, 293, width, height + rnd.randrange(-11, 12), index + variant, rnd)
    d.polygon([(30, 293), (1168, 293), (1137, 319), (163, 327), (41, 317)], d.light)
    d.line([(44, 318), (163, 327), (1137, 319)], d.shade, 1)
    d.line([(38, 299), (1147, 299)], d.shade, .9)
    for x in (101, 256, 371, 548, 643, 804, 948, 1078):
        x += rnd.randrange(-14, 15)
        y = 304 + rnd.randrange(0, 9)
        d.ellipse(x - 7, y - 3, 19, 6, d.soft)
        d.line([(x, y), (x, y - 27)], d.line_color, 2)
        d.ellipse(x - 15, y - 51, 30, 32, d.soft)
        d.ellipse(x - 9, y - 55, 18, 25, d.accent)
        d.line([(x, y - 15), (x, y - 38)], d.line_color, 1)


def _district(d, variant):
    rnd = Random(variant)

    def project(u, v, z=0):
        return 259 + .80 * u - .69 * v, 72 + .148 * u + .46 * v - .85 * z

    def parcel(u, v, width, depth, color, z=0):
        corners = [(u, v), (u + width, v), (u + width, v + depth), (u, v + depth)]
        d.polygon([project(u0, v0, z) for u0, v0 in corners], color)

    def block(u, v, width, depth, height, glazing, greenery=False):
        a, b, c, e = (project(*point, height) for point in
                      [(u, v), (u + width, v), (u + width, v + depth), (u, v + depth)])
        base_c = project(u + width, v + depth)
        base_b = project(u + width, v)
        base_e = project(u, v + depth)
        d.polygon([e, c, base_c, base_e], d.light)
        d.polygon([b, c, base_c, base_b], d.soft)
        d.polygon([a, b, c, e], d.paper)
        d.line([a, b, c, e, a], d.line_color, .72)
        d.line([e, base_e, base_c, base_b, b], d.line_color, .72)
        d.line([c, base_c], d.line_color, .72)
        if greenery:
            parcel(u + width * .13, v + depth * .15, width * .74, depth * .7, d.light, height)
            parcel(u + width * .2, v + depth * .24, width * .41, depth * .43, d.soft, height)
        for z in range(10, height - 6, 10):
            for bay in range(6, width - 6, 12):
                d.line([project(u + bay, v + depth, z), project(u + bay + 6, v + depth, z)], glazing, 1.45)
            for bay in range(6, depth - 6, 10):
                d.line([project(u + width, v + bay, z), project(u + width, v + bay + 4, z)], glazing, 1.15)

    parcel(0, 0, 1075, 215, d.light)
    parcel(0, 91, 1075, 23, d.paper)
    for cross in (267, 531, 792):
        parcel(cross, 0, 20, 215, d.paper)
    for section in range(4):
        base = section * 264 + 20
        for v, depth in ((10, 68), (130, 72)):
            for index in range(8):
                u = base + 27 * index
                cx, cy = project(u, v + depth - 3)
                d.line([(cx, cy), (cx, cy - 6)], d.line_color, .75)
                d.ellipse(cx - 4, cy - 11, 8, 8, d.accent if index % 4 == 1 else d.soft)

    # Roads divide the site into a park, offices, and low-rise buildings.
    for section in range(4):
        u = section * 264 + 24
        height = 32 + rnd.randrange(8, 47)
        block(u + 91, 25, 112, 44, height + 12, d.accent, True)
        block(u, 21, 64, 47, height, d.shade)
        if section == (variant - 1) % 4:
            parcel(u + 3, 142, 210, 59, d.soft)
            for index in range(7):
                cx, cy = project(u + 20 + index * 28, 155 + 8 * (index % 3))
                d.line([(cx, cy), (cx, cy - 7)], d.line_color, .75)
                d.ellipse(cx - 4, cy - 12, 8, 9, d.accent)
            d.line([project(u + 4, 181), project(u + 64, 181),
                    project(u + 144, 165), project(u + 204, 165)], d.paper, 2.15)
        else:
            block(u + 83, 136, 114, 52, 26 + rnd.randrange(0, 19), d.shade, True)
            block(u, 147, 55, 39, 31 + rnd.randrange(0, 25), d.accent)


def draw_places(draw, motif: str, ink: str, accent: str, soft: str, paper: str, variant: int) -> None:
    """Paint an editorial illustration on an RGB ImageDraw context."""
    illustrations = {"skyline": _skyline, "factory": _factory, "retail": _retail, "district": _district}
    illustrations[motif](_Drawing(draw, ink, accent, soft, paper), variant)
