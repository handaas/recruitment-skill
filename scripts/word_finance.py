"""Original editorial cover illustrations for financial and verification reports."""

from PIL import ImageColor


def _tone(color, paper, coverage):
    return tuple(
        round(base + (channel - base) * coverage)
        for channel, base in zip(ImageColor.getrgb(color), ImageColor.getrgb(paper))
    )


def _midpoint(start, end, t):
    return tuple(a * (1 - t) + b * t for a, b in zip(start, end))


def _ledger(draw, ink, accent, soft, paper, variant):
    wide = variant % 2 == 1
    spine = 1740 if wide else 1620
    offset = (variant % 5 - 2) * 40
    line = _tone(ink, paper, .61)
    light = _tone(soft, paper, .65)
    shadow = _tone(soft, paper, .40)

    # Open folio, with board and paper edges visible beneath the two facing pages.
    draw.ellipse((385, 610, 3110, 1005), fill=shadow)
    left = [(720 + offset, 235), (spine - 510, 192), (spine - 238, 204), (spine, 294)]
    right = [(spine, 294), (spine + 204, 200), (spine + 482, 150), (2660 + offset, 177)]
    left_bottom = [(475, 715), (spine - 600, 688), (spine - 265, 713), (spine, 812)]
    right_bottom = [(spine, 812), (spine + 225, 702), (spine + 600, 656), (2960, 695)]
    for delta, fill in ((62, accent), (45, soft), (24, light), (12, soft), (0, paper)):
        for top, bottom, page in ((left, left_bottom, paper), (right, right_bottom, light)):
            page_outline = top + bottom[::-1]
            shifted = [(x, y + delta) for x, y in page_outline]
            draw.polygon(shifted, fill=page if delta == 0 else fill, outline=line, width=5)

    # The ink defines page hierarchy and ruled columns, without specific figures.
    for top, bottom in ((left[0::3], left_bottom[0::3]), (right[0::3], right_bottom[0::3])):
        for y in (.20, .38, .51, .64, .77):
            first, last = (_midpoint(a, b, y) for a, b in zip(top, bottom))
            for start, end in ((.13, .55), (.64, .77), (.81, .88)):
                draw.line(
                    (_midpoint(first, last, start), _midpoint(first, last, end)),
                    fill=line if y == .20 else _tone(accent, paper, .47),
                    width=14 if y == .20 else 6,
                )
    draw.line((left[-1], left_bottom[-1]), fill=line, width=10)

    if wide:
        # A diagonally placed pencil keeps the opposite page free of decoration.
        draw.line((2555, 841, 3255, 552), fill=ink, width=35)
        draw.line((2570, 830, 3255, 544), fill=accent, width=14)
        draw.polygon(((2554, 824), (2567, 857), (2487, 872)), fill=line)
    else:
        # Blank keys indicate a calculator without showing invented totals.
        body = (2445, 557, 3080, 925)
        draw.rounded_rectangle(body, radius=27, fill=ink)
        draw.rounded_rectangle((2450, 545, 3082, 888), radius=24, fill=accent)
        draw.rectangle((2509, 603, 3013, 670), fill=soft)
        for row in range(2):
            for column in range(5):
                x, y = 2509 + column * 104, 711 + row * 65
                draw.rounded_rectangle((x, y, x + 81, y + 47), radius=5, fill=paper)


def _verify(draw, ink, accent, soft, paper, variant):
    # The arrangement changes side and angle with the scenario.
    mirror = variant % 2 == 0
    slide = (variant % 5 - 2) * 62
    line = _tone(ink, paper, .60)

    def x_at(x):
        return 3600 - x if mirror else x

    def poly(points, fill, outline=None, width=1):
        draw.polygon([(x_at(x), y) for x, y in points], fill=fill, outline=outline, width=width)

    def stroke(points, fill, width):
        draw.line([(x_at(x), y) for x, y in points], fill=fill, width=width, joint="curve")

    def box(x, y, w, h):
        return (min(x_at(x), x_at(x + w)), y, max(x_at(x), x_at(x + w)), y + h)

    draw.ellipse(box(435, 615, 2750, 370), fill=_tone(soft, paper, .43))
    for x, y in ((610, 382), (760, 333), (903, 277), (1055, 234)):
        points = [(x, y + 496), (x + 286, y), (x + 1121, y - 56), (x + 1392, y + 417)]
        poly(points, paper, line, 6)
        poly((points[0], (x + 286, y), (x + 354, y - 5), (x + 53, y + 490)), soft)
    for i in range(5):
        y = 350 + i * 65
        stroke(((1334 - i * 22, y), (1985 - (i % 3) * 94, y - 44)), line, 10 if i == 0 else 6)

    x = 2295 + slide
    stroke(((x + 195, 624), (x + 741, 883)), ink, 75)
    stroke(((x + 216, 621), (x + 742, 871)), accent, 35)
    draw.ellipse(box(x - 306, 235, 612, 485), fill=accent, outline=ink, width=11)
    draw.ellipse(box(x - 263, 276, 526, 401), fill=_tone(accent, paper, .12), outline=ink, width=7)
    # The lens enlarges a single area of the adjacent document.
    for y, extent in ((396, 163), (462, 183), (528, 136)):
        stroke(((x - extent, y + 15), (x + extent, y - 15)), line, 15)
    draw.arc(box(x - 235, 298, 470, 355), 212 if mirror else 200, 283 if mirror else 272,
             fill=paper, width=15)


def draw_finance(draw, motif, ink, accent, soft, paper, variant):
    """Draw one finance illustration in the 3600 × 1080 artwork area."""
    render = {"ledger": _ledger, "verify": _verify}[motif]
    render(draw, ink, accent, soft, paper, variant)
