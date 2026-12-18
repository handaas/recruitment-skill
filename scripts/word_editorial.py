"""Original cover illustrations for news, public records, and people research."""

import math

from PIL import ImageColor


def _tone(color, paper, amount):
    return tuple(
        round(base + (value - base) * amount)
        for value, base in zip(ImageColor.getrgb(color), ImageColor.getrgb(paper))
    )


def _plane(center, angle):
    """Return a coordinate transform for an illustration's angled sheet."""
    cosine, sine = math.cos(angle), math.sin(angle)

    def place(points):
        return [
            (center[0] + x * cosine - y * sine, center[1] + x * sine + y * cosine)
            for x, y in points
        ]

    return place


def _rect(x, y, width, height):
    return ((x, y), (x + width, y), (x + width, y + height), (x, y + height))


def _disc(draw, x, y, radius, color, *, outline=None, width=1):
    draw.ellipse((x - radius, y - radius, x + radius, y + radius),
                 fill=color, outline=outline, width=width)


def _press(draw, ink, accent, soft, paper, variant):
    offset = (variant % 7 - 3) * 25
    for x, y, angle, density in (
        (660, 590, -.25, .48),
        (1350 + offset, 555, -.12, .70),
        (2160 + offset, 506, .08, .88),
        (2920, 565, .24, .57),
    ):
        at = _plane((x, y), angle)
        title_ink = _tone(ink, paper, density)
        fill = _tone(soft, paper, .34)
        page = _rect(-380, -345, 760, 690)
        draw.polygon(_plane((x + 17, y + 21), angle)(page), fill=_tone(soft, paper, .30))
        draw.polygon(at(page), fill=paper, outline=_tone(accent, paper, .41), width=4)
        # The main photograph on each sheet is represented by a paper-cut landscape.
        area = (-319, -197, 638, 310)
        draw.polygon(at(_rect(*area)), fill=fill)
        draw.polygon(at(((-319, 113), (-319, 63), (-104, -85), (58, 70), (165, -48),
                         (319, 37), (319, 113))), fill=_tone(accent, paper, .42))
        draw.polygon(at(((-319, 113), (-319, 96), (-155, 26), (-57, 80), (91, 8),
                         (319, 99), (319, 113))), fill=_tone(ink, paper, density * .38))
        draw.polygon(at(_rect(-319, -274, 314, 16)), fill=title_ink)
        draw.polygon(at(_rect(169, -272, 150, 9)), fill=_tone(accent, paper, .56))
        for row, left_width in enumerate((277, 249, 267, 134)):
            y_line = 167 + row * 37
            draw.line(at(((-319, y_line), (-319 + left_width, y_line))),
                      fill=_tone(ink, paper, density * .38), width=6)
            draw.line(at(((25, y_line), (320 - row % 2 * 28, y_line))),
                      fill=_tone(accent, paper, .40), width=6)


def _signal(draw, ink, accent, soft, paper, variant):
    center_x = 1760 + (variant % 9 - 4) * 32
    center_y = 526
    pulse = (variant % 7 - 3) * .11
    # A quiet sequence of widening aerial rings makes the source easy to read.
    for index, radius in enumerate((143, 225, 327, 440, 570, 718, 877)):
        tone = _tone(ink if index < 3 else accent, paper, max(.13, .69 - index * .09))
        box = (center_x - radius, center_y - radius * .49,
               center_x + radius, center_y + radius * .49)
        draw.arc(box, 12 + 7 * index, 165 + 5 * index, fill=tone, width=7 if index < 3 else 4)
        draw.arc(box, 195 + 5 * index, 345 - 4 * index, fill=tone, width=7 if index < 3 else 4)
    # Two packets spread away from the source. The tapered ends leave room for the page.
    for offset, amplitude, color in ((0, 250, accent), (28, 160, ink), (-37, 120, soft)):
        points = []
        for x in range(145, 3456, 8):
            t = (x - center_x) / 1700
            envelope = math.sin(math.pi * min(1., abs(t))) ** 1.3
            y = center_y + offset + amplitude * envelope * math.sin(8 * t + pulse + offset / 55)
            points.append((x, y))
        draw.line(points, fill=_tone(color, paper, .67), width=7, joint="curve")
    _disc(draw, center_x, center_y, 51, paper, outline=_tone(ink, paper, .75), width=7)
    _disc(draw, center_x, center_y, 24, _tone(accent, paper, .92))
    for x, y in ((575, 345), (765, 725), (2930, 340), (3090, 725)):
        _disc(draw, x, y, 10, paper, outline=_tone(accent, paper, .49), width=4)


def _folder(draw, place, ink, accent, soft, paper, index):
    back = ((-460, 310), (-460, -230), (-170, -230), (-105, -153), (438, -153), (452, 310))
    draw.polygon(place(back), fill=_tone(soft, paper, .72),
                 outline=_tone(accent, paper, .52), width=4)
    sheet = ((-359, 197), (-359, -322), (222, -322), (330, -217), (330, 197))
    draw.polygon(place(sheet), fill=paper, outline=_tone(ink, paper, .37), width=4)
    draw.polygon(place(((222, -322), (330, -217), (222, -217))), fill=_tone(soft, paper, .65))
    for y, length in ((-199, 325), (-140, 267), (-93, 455)):
        draw.line(place(((-285, y), (-285 + length, y))),
                  fill=_tone(ink, paper, .54 if y == -199 else .33), width=8 if y == -199 else 5)
    # The low front pocket partially conceals the folded sheet.
    flap = ((-460, 312), (-409, -12), (-60, -12), (36, 47), (478, 47), (451, 312))
    draw.polygon(place(flap), fill=_tone(accent, paper, .49 + (index % 3) * .11),
                 outline=_tone(ink, paper, .42), width=4)
    draw.polygon(place(_rect(214, 193, 141, 11)), fill=_tone(paper, accent, .74))


def _index(draw, ink, accent, soft, paper, variant):
    shift = (variant % 7 - 3) * 31
    for index, (x, y, angle) in enumerate(
        ((700, 565, -.23), (1415 + shift, 554, -.13), (2110 + shift, 505, .07), (2845, 557, .21))
    ):
        _folder(draw, _plane((x, y), angle), ink, accent, soft, paper, index)


def _person(draw, x, y, scale, ink, accent, paper, lightness):
    def shape(points):
        return [(x + px * scale, y + py * scale) for px, py in points]

    # Rounded shoulders and a separate head make a legible silhouette at small sizes.
    collar = (y - 36 * scale, y + 264 * scale)
    draw.ellipse((x - 222 * scale, collar[0], x + 222 * scale, collar[1]),
                 fill=_tone(accent, paper, lightness))
    draw.polygon(shape(((-220, 112), (-220, 241), (-192, 267), (192, 267), (220, 241), (220, 112))),
                 fill=_tone(accent, paper, lightness))
    _disc(draw, x, y - 155 * scale, 94 * scale, _tone(ink, paper, lightness))
    draw.line(shape(((-102, 79), (-63, 42), (0, 67), (65, 43), (106, 80))),
              fill=_tone(paper, accent, .65), width=max(3, int(6 * scale)), joint="curve")


def _people(draw, ink, accent, soft, paper, variant):
    sway = (variant % 7 - 3) * 29
    # A pale back row and two larger front figures suggest a cohort in depth.
    for x, y, radius in ((845, 481, 335), (1860 + sway, 500, 426), (2770, 487, 380)):
        _disc(draw, x, y, radius, _tone(soft, paper, .33))
    for index, (x, y, scale) in enumerate(
        ((425, 555, .72), (948, 434, .73), (1375, 600, .87), (1880 + sway, 469, 1.05),
         (2305, 594, 1.18), (2740, 450, .87), (3125, 600, .74))
    ):
        coverage = (.61, .42, .76, .52, .89, .58, .66)[index]
        _person(draw, x, y, scale, ink, accent if index % 3 != 1 else ink, paper, coverage)


def draw_editorial(draw, motif, ink, accent, soft, paper, variant):
    """Draw one illustration in the 3600 × 1080 artwork area."""
    render = {"press": _press, "signal": _signal, "index": _index, "people": _people}[motif]
    render(draw, ink, accent, soft, paper, variant)
