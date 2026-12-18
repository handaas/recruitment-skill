"""Original cover illustrations for trade, regional research and relationships."""

import math
import random

from PIL import ImageColor


def _tint(color, paper, coverage):
    color_rgb, paper_rgb = ImageColor.getrgb(color), ImageColor.getrgb(paper)
    return tuple(round(p + (c - p) * coverage) for c, p in zip(color_rgb, paper_rgb))


def _bezier(start, control_a, control_b, end, steps=72):
    points = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        points.append(tuple(
            u**3 * a + 3 * u**2 * t * b + 3 * u * t**2 * c + t**3 * d
            for a, b, c, d in zip(start, control_a, control_b, end)
        ))
    return points


def _dot(draw, point, radius, fill, *, outline=None, width=1):
    x, y = point
    draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=fill, outline=outline, width=width)


def _globe_point(lat, lon, angle, center, radius):
    x = math.cos(lat) * math.sin(lon - angle)
    y = math.sin(lat)
    z = math.cos(lat) * math.cos(lon - angle)
    pitch = 0.18
    depth = y * math.sin(pitch) + z * math.cos(pitch)
    return (
        center[0] + radius * x,
        center[1] + radius * (z * math.sin(pitch) - y * math.cos(pitch)),
        depth,
    )


def _routes(draw, ink, accent, soft, paper, variant):
    """An orthographic globe with crossing trade routes and dock marks."""
    center = (2250 + (variant % 5 - 2) * 30, 545)
    radius = 420
    x, y = center
    angle = (variant % 9 - 4) * 0.061
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=_tint(soft, paper, .27))
    grid = _tint(accent, paper, .34)
    for coordinate, latitude in [(d, True) for d in (-64, -40, -16, 8, 32, 56)] + [
        (d, False) for d in range(-165, 180, 23)
    ]:
        run = []
        for degrees in range(-180 if latitude else -90, (180 if latitude else 90) + 1, 2):
            lat, lon = (coordinate, degrees) if latitude else (degrees, coordinate)
            px, py, depth = _globe_point(math.radians(lat), math.radians(lon), angle, center, radius)
            if depth >= 0:
                run.append((px, py))
            elif len(run) > 1:
                draw.line(run, fill=grid, width=3)
                run = []
            else:
                run = []
        if len(run) > 1:
            draw.line(run, fill=grid, width=3)
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), outline=_tint(ink, paper, .62), width=5)

    hubs = [
        _globe_point(math.radians(lat), math.radians(lon), angle, center, radius)[:2]
        for lat, lon in ((30, -50), (8, -20), (29, 49), (-29, 37), (52, 2))
    ]
    terminals = ((110, 790), (370, 350), (910, 180), (3450, 320), (3430, 815))
    for index, (terminal, hub) in enumerate(zip(terminals, hubs)):
        xa, ya = terminal
        xb, yb = hub
        rise = (-170, -165, -100, -110, 215)[index]
        points = _bezier(terminal, (xa + (xb - xa) * .28, ya + rise),
                         (xb - (xb - xa) * .38, yb + rise), hub)
        color = _tint(accent if index % 2 == 0 else ink, paper, .83 if index in (0, 3) else .48)
        if index in (1, 2):
            for i in range(0, len(points)-2, 4):
                draw.line(points[i:i+3], fill=color, width=4, joint="curve")
        else:
            draw.line(points, fill=color, width=6 if index in (0, 3) else 4)
        _dot(draw, terminal, 8, paper, outline=color, width=4)
        _dot(draw, hub, 18, paper, outline=color, width=4)
        _dot(draw, hub, 6, fill=color)


def _formation(draw, center, scales, layers, ink, accent, soft, paper, phase, reverse=False):
    cx, cy = center
    sx, sy = scales
    direction = -1 if reverse else 1
    for layer in range(layers, 0, -1):
        scale = .15 + layer / layers * .85
        points = []
        for i in range(241):
            theta = math.tau * i / 240
            warp = 1 + .14 * math.sin(3 * theta + phase) + .07 * math.sin(5 * theta - .42 * phase)
            points.append((
                cx + scale * sx * (math.cos(theta) * warp + direction * .13 * math.sin(2 * theta)),
                cy + scale * sy * (math.sin(theta) * warp + .14 * direction * math.cos(theta)),
            ))
        if layer == layers:
            draw.polygon(points, fill=_tint(soft, paper, .21))
        elif layer == layers // 2:
            draw.polygon(points, fill=_tint(soft, paper, .42))
        strong = layer % 5 == 1
        draw.line(points, fill=_tint(ink if strong else accent, paper, .56 if strong else .31),
                  width=5 if strong else 3)


def _terrain(draw, ink, accent, soft, paper, variant):
    """A relief illustration with ridge contours and a route through a saddle."""
    phase = .26 * (variant % 13)
    _formation(draw, (920, 650), (750, 325), 16, ink, accent, soft, paper, phase, reverse=True)
    _formation(draw, (2370, 470), (855, 325), 18, ink, accent, soft, paper, phase + .8)
    _formation(draw, (3150, 835), (310, 141), 8, ink, accent, soft, paper, phase + 1.2)
    landmarks = ((300, 750), (925, 635), (1640, 800), (2300, 482), (3020, 225), (3450, 170))
    for index, (a, b) in enumerate(zip(landmarks, landmarks[1:])):
        span = (b[0] - a[0]) * .48
        points = _bezier(a, (a[0] + span, a[1]), (b[0] - span, b[1]), b)
        draw.line(points, fill=paper, width=17)
        draw.line(points, fill=accent, width=6)
        if index % 2 == 0:
            _dot(draw, points[37], 7, fill=accent)
    for i, hub in enumerate(landmarks):
        _dot(draw, hub, 23 if i in (1, 3) else 14, paper, outline=accent, width=5)
        if i in (1, 3):
            _dot(draw, hub, 8, ink)


def _network(draw, ink, accent, soft, paper, variant):
    """Incoming and outgoing relationships pass through linked focal nodes."""
    rng = random.Random(variant)
    left = [(280 + rng.randrange(0, 240), 175 + i * 235) for i in range(4)]
    right = [(3120 + rng.randrange(0, 305), 150 + i * 246) for i in range(4)]
    left[1] = (175 + variant % 29, left[1][1])
    right[2] = (3410 - variant % 21, right[2][1])
    inner = ((1310 + rng.randrange(-90, 90), 555 + rng.randrange(-60, 60)),
             (2160 + rng.randrange(-90, 90), 530 + rng.randrange(-60, 60)))
    satellites = ((970, 215), (1050, 875), (2490, 205), (2620, 840))
    for index, hub in enumerate(inner):
        _dot(draw, hub, 197 if index == 0 else 148, _tint(soft, paper, .28))
        _dot(draw, hub, 124 if index == 0 else 110, _tint(soft, paper, .43))

    def join(a, b, color, width):
        span = (b[0] - a[0]) * .52
        draw.line(_bezier(a, (a[0] + span, a[1]), (b[0] - span, b[1]), b), fill=color, width=width)

    for ends, main, outer in [(left, inner[0], satellites[:2]), (right, inner[1], satellites[2:])]:
        for i, node in enumerate(ends):
            join(node, main if i in (1, 2) else outer[i // 2],
                 _tint(ink if i % 2 else accent, paper, .44), 5 if i in (1, 2) else 4)
        for node in outer:
            join(node, main, _tint(accent, paper, .65), 5)
    join(inner[0], inner[1], _tint(accent, paper, .3), 41)
    join(inner[0], inner[1], accent, 8)
    for i, node in enumerate((*left, *right)):
        color = ink if i % 2 else accent
        _dot(draw, node, 25 if i in (1, 5) else 15, paper, outline=color, width=5)
    for node in satellites:
        _dot(draw, node, 15, _tint(soft, paper, .62), outline=accent, width=4)
    for i, node in enumerate(inner):
        radius = 76 if i == 0 else 60
        _dot(draw, node, radius, paper, outline=ink, width=6)
        _dot(draw, node, radius - 21, accent if i == 0 else ink)


def _compare(draw, ink, accent, soft, paper, variant):
    """Two continuous ribbons, with a short overpass where they cross."""
    phase = (variant % 11 - 5) * 0.066

    def ribbon(p0, p1, p2, p3, color, amplitude, lower=False):
        axis = _bezier(p0, p1, p2, p3, steps=150)
        top, bottom = [], []
        for i, (x, y) in enumerate(axis):
            u = i / (len(axis) - 1)
            width = 10 + amplitude * math.sin(math.pi * u)**1.15 * (.93 + .12 * math.cos(math.tau * u + phase))
            tilt = math.sin(math.tau * u + phase) * (0.7 if lower else -.6)
            top.append((x + width * tilt, y - width))
            bottom.append((x - width * tilt, y + width))
        draw.polygon([*top, *reversed(bottom)], fill=_tint(color, paper, .24 if lower else .32))
        for j in range(9):
            fraction = j / 8
            draw.line([((1 - fraction) * ax + fraction * bx, (1 - fraction) * ay + fraction * by)
                       for (ax, ay), (bx, by) in zip(top, bottom)],
                      fill=_tint(color, paper, .54 + .32 * math.cos(fraction * math.pi / 2)),
                      width=4 if j in (0, 8) else 2)

    rise = 98 * math.sin(phase)
    ribbon((145, 285), (1340, 1035), (2580, 835), (3490, 232 + rise), ink, 139, lower=True)
    ribbon((120, 810), (1250, 175), (2530, 210 - rise), (3500, 720), accent, 144)
    for start in (185, 355, 520):
        center = (start, 1008 - .05 * start)
        draw.line(_bezier(center, (1120, 851), (2660, 1015), (3450, 897 - start * .11)),
                  fill=_tint(soft, paper, .73), width=2)


_DRAW = {"routes": _routes, "terrain": _terrain, "network": _network, "compare": _compare}


def draw_connections(draw, motif, ink, accent, soft, paper, variant):
    """Draw the selected motif on a 3600-by-1080 RGB illustration strip."""
    _DRAW[motif](draw, ink, accent, soft, paper, variant)
