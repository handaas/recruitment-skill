"""Original illustrations of export logistics and trade exhibitions."""
from __future__ import annotations

from random import Random

from word_places import _Drawing, _mix


def _freight(d: _Drawing, variant: int) -> None:
    rng = Random(variant)
    horizon = 249
    quay = 93 if variant % 2 else 673
    pale = _mix(d.accent, d.paper, .84)
    d.polygon([(32, horizon), (1170, horizon), (1135, 295), (79, 295)], d.light)
    d.line([(32, horizon), (1170, horizon)], d.soft)
    for x in (quay, quay + 138, quay + 262):
        height = rng.randrange(58, 99)
        high = horizon - height - 58
        arm = x + 104
        d.line([(x, horizon), (x + 26, high), (arm, high + 31)], d.shade, 3)
        d.line([(x + 34, horizon), (x + 26, high)], d.shade, 2)
        d.line([(x + 7, horizon - 28), (x + 32, horizon - 57)], d.shade)
        d.line([(x + 26, high), (x + 90, high + 14), (arm, high + 31)], d.soft)
        d.line([(arm, high + 31), (arm, high + 64)], d.line_color)
        d.rect(arm - 9, high + 64, 18, 7, d.soft)

    offset = 53 if variant % 2 else -75
    x, y = 201 + offset, 243
    width = 710 if variant % 3 else 624
    bow = x + width
    d.polygon([(x, y), (bow - 47, y), (bow, y - 19), (bow - 21, y + 24),
               (bow - 75, y + 49), (x + 55, y + 49), (x + 21, y + 36)], d.ink)
    d.polygon([(x + 21, y + 33), (bow - 28, y + 33), (bow - 75, y + 49), (x + 55, y + 49)],
              d.accent)
    d.line([(x + 10, y + 8), (bow - 67, y + 8), (bow - 10, y - 8)], d.soft, 2)
    d.rect(x + 33, y - 52, 55, 52, d.paper)
    d.rect(x + 34, y - 57, 57, 8, d.accent)
    d.rect(x + 41, y - 44, 40, 11, d.shade)
    d.rect(x + 50, y - 68, 13, 11, d.ink)
    d.line([(x + 69, y - 57), (x + 69, y - 83), (x + 87, y - 83)], d.line_color)
    colors = (pale, d.soft, d.accent, d.shade)
    for column in range((width - 172) // 53):
        left = x + 113 + column * 53
        for level in range(rng.randrange(2, 5)):
            top = y - 18 * (level + 1)
            color = rng.choice(colors)
            d.rect(left, top, 48, 16, color)
            for rib in range(5, 45, 6):
                d.line([(left + rib, top + 3), (left + rib, top + 13)], _mix(color, d.ink, .21), .67)

    for layer in range(5):
        y_water = 285 + layer * 11
        for _ in range(8):
            start = rng.randrange(55, 1080)
            stop = min(1160, start + rng.randrange(13, 136))
            if layer == 0 and start < bow and stop > x:
                continue
            d.line([(start, y_water), (stop, y_water)], _mix(d.soft, d.paper, layer * .16), 1.25)


def _exhibit(d: _Drawing, variant: int) -> None:
    rng = Random(variant)
    axis = (477, 596, 706)[variant % 3]
    back = [(axis - 173, 100), (axis + 173, 100), (axis + 173, 215), (axis - 173, 215)]
    d.polygon([(56, 319), back[3], back[2], (1146, 319)], d.light)
    for height in (235, 263, 295, 317):
        length = (height - 215) * 2.9
        d.line([(back[3][0] - length, height), (back[2][0] + length, height)], d.soft, .8)
    for floor_x in (70, 252, 431, 592, 758, 946, 1125):
        d.line([(axis + (floor_x - 592) * .20, 215), (floor_x, 319)], d.soft, .9)
    d.polygon(back, _mix(d.accent, d.paper, .95))
    d.line(back, d.soft)
    d.line([(56, 59), back[0], back[1], (1146, 59)], d.shade, 2)
    for depth in (.18, .39, .60, .80):
        end_l = (back[0][0] + (56 - back[0][0]) * depth, 100 - 41 * depth)
        end_r = (back[1][0] + (1146 - back[1][0]) * depth, 100 - 41 * depth)
        arch = (axis + (595 - axis) * depth, end_l[1] - (15 + 32 * depth))
        d.line([end_l, arch, end_r], d.shade, 2.3)
        d.line([(end_l[0] + 73 * depth, end_l[1] + 3), (end_r[0] - 73 * depth, end_r[1] + 3)],
               d.soft, 1.5)
    for sign in (-1, 1):
        for depth in (0.32, 0.59, 0.87):
            base = 203 + 102 * depth
            left = axis + sign * (103 + 306 * depth) - (31 + 48 * depth)
            width, high, side = 56 + 89 * depth, 23 + 64 * depth, 16 + 26 * depth
            top = base - high
            colors = (_mix(d.accent, d.paper, .39), d.shade, d.accent)
            color = rng.choice(colors)
            d.polygon([(left, top), (left + side, top - 16),
                       (left + width + side, top - 16), (left + width, top)], d.soft)
            d.rect(left, top, width, high, color)
            d.polygon([(left + width, top), (left + width + side, top - 16),
                       (left + width + side, base - 16), (left + width, base)], d.shade)
            d.rect(left + 5, top + high * .24, width - 10, high * .55, d.paper)
            d.rect(left + 10, base - high * .41, width - 20, high * .28, d.light)
            d.rect(left + width * .58, top + high * .33, width * .27, high * .15, d.soft)
    for i in range(14):
        base = 223 + i * 6
        x = axis + rng.randrange(-95, 96) * (base - 189) / 82
        size = 2 + (base - 214) * .04
        fill = rng.choice((d.accent, d.line_color, d.ink))
        d.ellipse(x - size / 2, base - size * 3.6, size, size, fill)
        d.polygon([(x - size * .64, base - size * 2.45), (x + size * .64, base - size * 2.45),
                   (x + size * .45, base - size * 1.05), (x - size * .44, base - size * 1.05)], fill)
        for sign in (-1, 1):
            d.line([(x + sign * size * .21, base - size * 1.16), (x + sign * size * .32, base)],
                   fill, size * .23)


def draw_trade(draw, motif: str, ink: str, accent: str, soft: str, paper: str, variant: int) -> None:
    """Draw a scene in the shared 3600 × 1080 cover illustration area."""
    drawing = _Drawing(draw, ink, accent, soft, paper)
    {"freight": _freight, "exhibit": _exhibit}[motif](drawing, variant)
