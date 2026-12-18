"""A4 中文研究报告。封面、章节、表格及页码均使用可编辑的 Word 内容。"""
from __future__ import annotations

import math
import re
import struct
import zlib
from functools import lru_cache

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from word_design import DESIGNS, illustration, tint

TEXT, TEAL, MUTED = "253C4B", "11666B", "516877"


@lru_cache(maxsize=1)
def cover_art() -> bytes:
    """Print-safe A4 linework, separate from the text. No fonts or browser needed."""
    width, height = 1680, 2376
    stride = 1 + 3 * width
    pixels = bytearray((b"\0" + b"\xff" * (stride - 1)) * height)
    for x in range(width):
        u = x / width
        for i in range(45):
            t = i / 44
            # Two gentle folds in the lower third, clear of the title and colophon.
            y = 1450 + 125 * t - 225 * math.exp(-((u - .87 - .25 * t) / .25) ** 2)
            y += 70 * math.sin(7.2 * u + 2.6 * t) - 40 * math.cos(4.3 * u - 2 * t)
            for iy in range(int(y) - 1, int(y) + 3):
                alpha = max(0., min(1., 1.32 - abs(iy - y))) * (.39 + .50 * u)
                offset = iy * stride + 1 + x * 3
                for k, rgb in enumerate((47 + 72 * t, 126 + 20 * t, 139 + 32 * t)):
                    pixels[offset + k] = min(pixels[offset + k], round(255 - (255 - rgb) * alpha))

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload)))

    ihdr = struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def _put(parent, name, **attrs):
    el = OxmlElement("w:" + name)
    for k, v in attrs.items():
        el.set(qn("w:" + k), str(v))
    if name in ("snapToGrid", "spacing"):
        parent.insert_element_before(el, "w:jc", "w:textDirection", "w:outlineLvl", "w:rPr", "w:sectPr")
    else:
        parent.append(el)
    return el


def _prune(node, *names):
    for key in names:
        for child in node.findall(qn("w:" + key)):
            node.remove(child)


def _text(node):
    return "".join(t.text or "" for t in node.iter(qn("w:t"))).strip()


def _font(run, size, color, bold=False):
    rp = run.get_or_add_rPr()
    _prune(rp, "color", "sz", "szCs", "shd", "highlight", "b", "bCs", "spacing", "kern")
    rp.get_or_add_b().val = bool(bold)
    rp.get_or_add_bCs().val = bool(bold)
    rp.get_or_add_color().set(qn("w:val"), color)
    rp.sz_val = Pt(size)


def _para(p, line, before=0, after=0, keep=False, align=None):
    """Use explicit rhythm instead of page grid rounding, retaining field and anchor runs."""
    pp = p.get_or_add_pPr()
    _prune(pp, "pBdr", "shd", "snapToGrid", "spacing", "ind", "contextualSpacing", "keepNext")
    pp.keepNext_val = keep
    pp.widowControl_val = True
    _put(pp, "snapToGrid", val="0")
    _put(pp, "spacing", before=int(before*20), after=int(after*20), line=int(line*20), lineRule="exact")
    if align:
        _prune(pp, "jc")
        _put(pp, "jc", val=align)


def _width(s):
    return sum(.56 if ord(c) < 128 else 1 for c in s)


def _date(s):
    return re.sub(r"(\d{4})-0?(\d{1,2})-0?(\d{1,2})", r"\1年\2月\3日", s)


def cover_elements(body):
    """Return only the marked first page, leaving the first real table in the body."""
    starts = body.xpath('./w:p[w:bookmarkStart[@w:name="_PLAN_A_INSTITUTIONAL_COVER"]]')
    if len(starts) != 1:
        return []
    elements = [starts[0]]
    for el in starts[0].itersiblings():
        if el.tag == qn("w:p") and el.xpath('.//w:br[@w:type="page"]'):
            return elements
        elements.append(el)
    return []


def _title_alignment(layout):
    return {"balance": "center", "summit": "center", "index": "right"}.get(layout, "left")


def _heading_color(design):
    return design.accent if design.layout in ("journal", "atlas") else design.ink


def _matches_paragraph(p, color, alignment):
    if p.xpath("./w:pPr/w:jc/@w:val") != [alignment]:
        return False
    runs = [r for r in p.findall(qn("w:r")) if _text(r)]
    return bool(runs) and all(r.xpath("./w:rPr/w:color/@w:val") == [color] for r in runs)


def _matches_artwork(blob, number):
    """Ignore differences in PNG compression when a document is checked elsewhere."""
    from io import BytesIO

    from PIL import Image

    expected = illustration(number)
    if blob == expected:
        return True
    try:
        with Image.open(BytesIO(expected)) as ref, Image.open(BytesIO(blob), formats=["PNG"]) as actual:
            return actual.size == ref.size and actual.convert("RGBA").tobytes() == ref.convert("RGBA").tobytes()
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


def scenario_style_errors(doc, cover, number):
    """Validate saved, visible formatting against the report data, independently of the shape name."""
    if not number:
        return ["Word 未识别业务场景，请核对报告类型和分析模式"]
    body = doc.element.body
    design = DESIGNS[number]
    if not cover or cover[0] is not body[0] or any(p.tag != qn("w:p") for p in cover):
        return ["Word 场景封面须从首页开始，以可编辑段落排版并独立分页"]
    errors = []
    page = doc.sections[0]
    if abs((page.page_width or 0) - Cm(21)) > 1000 or abs((page.page_height or 0) - Cm(29.7)) > 1000:
        errors.append("Word 场景封面页面尺寸应为 A4 纵向")
    anchors = [a for p in cover for a in p.iter(qn("wp:anchor"))]
    if len(anchors) != 1 or anchors[0].get("behindDoc") != "1":
        errors.append("Word 场景封面须包含一张置于文字下方的插图")
    else:
        anchor = anchors[0]
        positions = [anchor.find(qn("wp:position" + axis)) for axis in ("H", "V")]
        if anchor.get("simplePos") != "0" or any(
            pos is None or pos.get("relativeFrom") != "page" or pos.findtext(qn("wp:posOffset")) != "0"
            for pos in positions
        ):
            errors.append("Word 场景封面插图应与页面左上角对齐")
        if any(rect.get(side, "0") != "0" for rect in anchor.iter(qn("a:srcRect")) for side in "ltrb"):
            errors.append("Word 场景封面插图被裁切")
        extent = anchor.find(qn("wp:extent"))
        if extent is None or (extent.get("cx"), extent.get("cy")) != ("7560000", "10692000"):
            errors.append("Word 场景封面插图尺寸与 A4 页面不符")
        shape = anchor.find(qn("wp:docPr"))
        blip = anchor.find(".//" + qn("a:blip"))
        part = doc.part.related_parts.get(blip.get(qn("r:embed"))) if blip is not None else None
        if (shape is None or shape.get("name") != "封面插图 " + design.label
                or part is None or not _matches_artwork(part.blob, number)):
            errors.append(f"Word 封面插图与「{design.label}」场景不符")
    titles = [p for p in cover if p.style == "封面主标题"]
    title_color = "FFFFFF" if design.layout == "dossier" else design.ink
    if len(titles) != 1 or not _matches_paragraph(titles[0], title_color, _title_alignment(design.layout)):
        errors.append(f"Word 封面主标题缺失或与「{design.label}」场景的配色、对齐方式不符")
    align = "center" if design.layout in ("balance", "summit") else "left"
    headings = [p for p in body.findall(qn("w:p")) if p.style == "Heading1" and _text(p)]
    if not headings or not all(_matches_paragraph(p, _heading_color(design), align) for p in headings):
        errors.append(f"Word 正文一级标题缺失或与「{design.label}」场景的配色、对齐方式不符")
    header_color = tint(design.accent, .105)
    for table in body.findall(qn("w:tbl")):
        rows = table.findall(qn("w:tr"))
        cells = rows[0].findall(qn("w:tc")) if rows else []
        if not cells or _table_kind(table, rows, cells) != "data":
            continue
        repeat = rows[0].find(qn("w:trPr") + "/" + qn("w:tblHeader"))
        if repeat is None or repeat.get(qn("w:val")) in ("0", "false", "off"):
            errors.append(f"Word「{design.label}」场景的数据表缺少跨页重复表头")
            break
        if any(tc.xpath("./w:tcPr/w:shd/@w:fill") != [header_color] for tc in cells):
            errors.append(f"Word 数据表表头与「{design.label}」场景配色不符")
            break
    return errors


def cover_text(doc, category, title, subtitle, scope, metadata, disclaimer, design):
    """Keep type in native paragraphs, spaced around a separate A4 illustration."""
    meta = dict(metadata)
    subject = meta.get("研究对象", "").replace("_", "·")
    issue, _, basis = meta.get("编制日期", "").partition("（")
    if subject and _width(subject) <= 21 and subtitle.startswith(subject + " · "):
        title, subtitle = subject, subtitle[len(subject) + 3:]
    lead = design.label if design != DESIGNS[0] else category.removesuffix(" · 专项决策报告").strip()
    if lead in (title, subtitle, subject) or lead.startswith(title + " · "):
        lead = ""
    lead = f"{lead}    /    专项决策报告" if lead and _width(lead) < 24 else "专项决策报告"
    if "离线样例" in meta.get("报告类别", ""):
        lead = "专项决策报告    /    离线样例演练数据"

    layout = design.layout
    dark = layout == "dossier"
    alignment = _title_alignment(layout)
    created = []
    cursor = 63  # A4 points from the top, including the one-point illustration anchor.

    def paragraph(role, leading, y=0, align="left", lines=1):
        nonlocal cursor
        name = "封面" + role
        if name not in doc.styles:
            doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH).base_style = doc.styles["Normal"]
        p = doc.add_paragraph(style=name)
        before = max(0, y - cursor)
        _para(p._p, leading, before=before, align=align)
        cursor += before + lines * leading
        created.append(p._p)
        return p

    def line(role, text, size, leading, color, y, bold=False, align="left"):
        lines = sum(max(1, math.ceil(_width(part) * size / 466)) for part in text.splitlines())
        p = paragraph(role, leading, y, align, lines)
        _font(p.add_run(text)._r, size, color, bold)
        return p

    p = paragraph("分类与日期", 19)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(16.52), WD_TAB_ALIGNMENT.RIGHT)
    _font(p.add_run(lead)._r, 10, "FFFFFF" if dark else design.accent, True)
    if issue:
        _font(p.add_run("\t" + _date(issue))._r, 10, "FFFFFF" if dark else MUTED)

    # A scope copied from the source title adds no information on the cover.
    if re.sub(r"[\s·。]", "", scope) == re.sub(r"[\s·。]", "", title):
        scope = ""
    if _width(title) > 21 and " · " in title:
        title = title.replace(" · ", "\n", 1)
    # Word inserts extra spacing at Han/Latin boundaries in display type.
    longest = max((sum(.75 if c.isascii() and c.isalnum() else _width(c) for c in part)
                   for part in title.splitlines()), default=1)
    top = {"atlas": 342, "summit": 340, "journal": 133, "dossier": 127, "balance": 160, "index": 155}.get(layout, 158)
    display_size = {"atlas": 31, "journal": 29, "summit": 34, "index": 34}.get(layout, 32)
    title_size = min(28 if "\n" in title else display_size, max(17, int(443 / max(longest, 1))))
    line("主标题", title, title_size, title_size * 1.4, "FFFFFF" if dark else design.ink, top, True, alignment)
    if subtitle and subtitle != title:
        size = min(title_size - 1, 19, max(14, int(452 / max(1, _width(subtitle)))))
        color = tint(design.accent, .20) if dark else design.accent
        line("副标题", subtitle, size, size * 1.55, color, cursor + 10, True, alignment)
    if scope:
        y = {"journal": 502, "dossier": 327}.get(layout, cursor + 24)
        width = _width(scope)
        p = line("研究范围", scope, 11, 20, MUTED, y, align=alignment if width <= 40 else "left")
        # Avoid leaving just a date or the final word on a new line.
        if width > 42 and width % 42 < 8:
            p.paragraph_format.right_indent = Pt(65)

    notes = []
    if subject and subject not in title and subject not in subtitle:
        notes.append(("研究对象", subject))
    if basis:
        notes.append(("资料口径", basis.removesuffix("）").replace("截至当日", "截至编制日")))
    notes.extend((k, v) for k, v in metadata if k not in {"研究对象", "报告类别", "编制日期"})
    bottom = 655 if dark else 642
    for key, value in notes:
        p = paragraph("资料说明", 16, max(bottom, cursor + 3))
        p.paragraph_format.tab_stops.add_tab_stop(Pt(56))
        p.paragraph_format.left_indent = Pt(56)
        p.paragraph_format.first_line_indent = Pt(-56)
        _font(p.add_run(key + "\t")._r, 9, design.accent, True)
        _font(p.add_run(value)._r, 9.5, design.ink)
    if disclaimer:
        line("附注", disclaimer, 9, 15, MUTED, max(bottom, cursor + 8))
    return created


# Map semantic runs from the insight tokenizer to print colors. Distinguish
# quantified evidence, positive signals, opportunities and explicit risks.
_EVIDENCE = {
    "0F3A6E": "29475C", "1D4ED8": "165C7B", "1E3A5F": "314C62",
    "047857": "17674A", "B91C1C": "93451F", "DC2626": "93451F",
    "0369A1": TEAL, "263447": TEXT,
}


def _runs(p, size, color, bold=False, *, emphasis=False):
    for run in p.iter(qn("w:r")):
        if run.find(qn("w:drawing")) is not None:
            continue
        rp = run.find(qn("w:rPr"))
        strong = emphasis and rp is not None and rp.b is not None and rp.b.val
        tone = color
        if emphasis and rp is not None and rp.color is not None:
            prior = rp.color.get(qn("w:val"), "")
            tone = prior if prior in _EVIDENCE.values() else _EVIDENCE.get(prior, TEAL if strong else color)
        _font(run, size, tone, bold or strong)


def _strip_marker(p):
    for t in p.iter(qn("w:t")):
        if t.text:
            t.text = re.sub(r"^[◆■▎]\s*", "", t.text)
            break


def _attach_toc_break(p):
    # An empty paragraph containing a hard break can occupy a page by itself.
    # Only consume the exact structure created by Document.add_page_break().
    prev = p.getprevious()
    if prev is None or prev.tag != qn("w:p") or len(prev) != 1 or len(prev[0]) != 1:
        return
    if not prev.xpath('./w:r/w:br[@w:type="page"]'):
        return
    parent = p.getparent()
    parent.remove(prev)
    p.get_or_add_pPr().pageBreakBefore_val = True
    spacer = p.getprevious()
    if (spacer is not None and spacer.tag == qn("w:p") and all(c.tag == qn("w:pPr") for c in spacer)
            and not spacer.xpath("./w:pPr/w:sectPr | ./w:pPr/w:pageBreakBefore")):
        parent.remove(spacer)


def _body_paragraph(p, design):
    value = _text(p)
    if not value:
        if p.find(".//" + qn("w:drawing")) is None and p.find(".//" + qn("w:br")) is None:
            _para(p, 5)
        return
    style = p.style or ""
    if style in ("报告目录条目", "TOC1") or p.find(qn("w:hyperlink")) is not None:
        return
    _strip_marker(p)
    if style == "Heading1" or value in ("数据洞察", "目录", "报告摘要"):
        first = value in ("报告摘要", "目录", "数据洞察")
        if value == "目录":
            _attach_toc_break(p)
        centered = design.layout in ("balance", "summit")
        color = _heading_color(design)
        size = 16.5 if design.layout == "dossier" else 16 if first else 15.5
        _para(p, 26, 0 if value == "报告摘要" else 16, 9, True, align="center" if centered else "left")
        _runs(p, size, color, True)
        if value.startswith("一、") and p.getprevious() is not None and p.getprevious().find(qn("w:hyperlink")) is not None:
            p.get_or_add_pPr().pageBreakBefore_val = True
    elif style.startswith("Heading") or value.startswith(("■ ", "表 ", "图 ")):
        _para(p, 17, 6, 5, True, align="left")
        _runs(p, 11.5 if style.startswith("Heading") else 10.5, design.ink, True)
    elif value.startswith(("章节覆盖", "数据来源", "▎", "注：", "说明：")):
        _para(p, 15, 1, 6, value.startswith(("章节覆盖", "▎")))
        _runs(p, 9.5, MUTED)
    else:
        _para(p, 18, 1, 6)
        _runs(p, 10.5, TEXT, emphasis=True)


def _table_theme(tbl, kind, dense, *, compact_glossary=False):
    prop = tbl.tblPr
    _prune(prop, "tblCellMar", "shd", "tblStyle")
    # Only data tables need an inset on both sides. Align prose with the page margin.
    vertical, left, right = {
        "data": (66, 66, 66) if dense else (82, 98, 98),
        "metrics": (105, 0, 100),
        "scope": (72, 0, 48),
        "insight": (102, 0, 0),
        "figure": (62, 0, 0),
    }.get(kind, (52, 0, 0))
    # Reserve space for the implicit line after the closing table in WPS.
    if compact_glossary:
        vertical = 60
    mar = OxmlElement("w:tblCellMar")
    for side, size in (("top", vertical), ("left", left), ("bottom", vertical), ("right", right)):
        _put(mar, side, type="dxa", w=size)
    prop.insert_element_before(mar, "w:tblLook", "w:tblCaption")


def _cell_paragraph(p, kind, row, col, index, keep, dense, design):
    _strip_marker(p)
    if kind == "metrics":
        value = _text(p)
        num_size = 15 if _width(value) < 7 else 11.5 if _width(value) <= 10 else 10
        size, line, tone = [(9.5, 14, TEXT), (num_size, num_size + 7, design.accent), (8.5, 13, MUTED)][min(index, 2)]
        _para(p, line, keep=keep)
        _runs(p, size, tone, index == 1)
    elif kind == "insight":
        _para(p, 17, after=3 if index == 0 else 0)
        if index == 0:
            for run in p.iter(qn("w:r")):
                tag = "【" in _text(run)
                _font(run, 9 if tag else 11, MUTED if tag else design.ink, not tag)
        else:
            _runs(p, 10, TEXT, emphasis=True)
    elif kind == "figure":
        if p.find(".//" + qn("w:drawing")) is not None:
            # Never give the native graphic an exact text line height.
            pp = p.get_or_add_pPr()
            pp.keepNext_val = True
            _prune(pp, "pBdr", "shd")
            return
        _para(p, 16 if row != 1 else 13, keep=keep)
        _runs(p, (10.5, 8.5, 10)[min(row, 2)], (design.ink, MUTED, design.accent)[min(row, 2)], row == 0)
    elif kind == "scope":
        _para(p, 15, keep=keep)
        _runs(p, 9.5, design.accent if not col else TEXT, not col)
    elif kind == "data":
        _para(p, 13.5 if dense else 14.5, keep=keep)
        _runs(p, 9 if dense else 9.5, design.accent if not row else TEXT, row == 0)
    else:
        _para(p, 18, before=2 if index else 0, keep=keep)
        _runs(p, 10.5, TEXT, emphasis=(kind == "note"))


def _table_kind(tbl, rows, first):
    role = tbl.tblPr.find(qn("w:tblCaption"))
    name = role.get(qn("w:val")) if role is not None else ""
    if name in ("核心指标", "报告口径"):
        return "metrics" if name == "核心指标" else "scope"
    if len(first) == 1:
        if tbl.find(".//" + qn("w:drawing")) is not None:
            return "figure"
        return "insight" if re.match(r"^0?\d\s*[｜|]", _text(first[0])) else "note"
    return "scope" if _text(first[0]) == "数据范围" and len(rows) == 2 else "data"


def _table(tbl, design):
    rows = tbl.findall(qn("w:tr"))
    first = rows[0].findall(qn("w:tc")) if rows else []
    if not first:
        return
    dense = len(first) >= 6
    kind = _table_kind(tbl, rows, first)
    ma_glossary = design == DESIGNS[77] and _text(first[0]) == "专业术语"
    _table_theme(tbl, kind, dense, compact_glossary=ma_glossary)
    header, band = tint(design.accent, .105), tint(design.accent, .04)
    for i, tr in enumerate(rows):
        tp = tr.get_or_add_trPr()
        _prune(tp, "trHeight", "tblHeader", "cantSplit")
        _put(tp, "cantSplit")
        if kind == "data" and i == 0:
            _put(tp, "tblHeader")
        keep = i < len(rows) - 1 and (i == 0 or kind == "figure" or i == len(rows) - 2)
        for j, tc in enumerate(tr.findall(qn("w:tc"))):
            cp = tc.get_or_add_tcPr()
            _prune(cp, "tcBorders", "shd", "tcMar", "noWrap")
            if kind == "data" and (not i or (len(rows) >= 5 and i % 2 == 0)):
                shade = OxmlElement("w:shd")
                shade.set(qn("w:val"), "clear")
                shade.set(qn("w:color"), "auto")
                shade.set(qn("w:fill"), header if not i else band)
                cp.insert_element_before(shade, "w:textDirection", "w:vAlign")
            for k, p in enumerate(tc.findall(qn("w:p"))):
                _cell_paragraph(p, kind, i, j, k, keep, dense, design)


def _report_parts(doc):
    yield doc.element.body
    for rel in doc.part.rels.values():
        if rel.reltype in (RT.HEADER, RT.FOOTER):
            yield rel.target_part.element


def _border_groups(doc):
    """Include inherited borders, without editing unused Word template styles."""
    parts = list(_report_parts(doc))
    styles = {s.get(qn("w:styleId")): s for s in doc.styles.element.iter(qn("w:style"))}
    used = {key for key, style in styles.items() if style.get(qn("w:default")) in ("1", "true")}
    for part in parts:
        for ref in part.iter(qn("w:pStyle"), qn("w:rStyle"), qn("w:tblStyle")):
            used.add(ref.get(qn("w:val")))
    while used:
        style = styles.pop(used.pop(), None)
        if style is None:
            continue
        parts.append(style)
        base = style.find(qn("w:basedOn"))
        if base is not None:
            used.add(base.get(qn("w:val")))
    for part in parts:
        yield from part.iter(qn("w:tblBorders"), qn("w:tcBorders"), qn("w:pBdr"), qn("w:pgBorders"), qn("w:bdr"))


def has_visible_borders(doc):
    for group in _border_groups(doc):
        edges = [group] if group.tag == qn("w:bdr") else group
        if any(edge.get(qn("w:val")) not in (None, "nil", "none") for edge in edges):
            return True
    return False


def clear_report_borders(doc):
    # Remove legacy row exceptions and cell diagonals as well as paragraph rules.
    for group in list(_border_groups(doc)):
        group.getparent().remove(group)
    for part in _report_parts(doc):
        for prop in part.iter(qn("w:tblPr")):
            borders = OxmlElement("w:tblBorders")
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                _put(borders, side, val="nil")
            prop.insert_element_before(borders, "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook", "w:tblCaption")


def apply_word_style(doc):
    """Set the final print hierarchy after native tables, headings and charts exist."""
    body = doc.element.body
    elements = cover_elements(body)
    illustration = next(elements[0].iter(qn("wp:docPr")), None) if elements else None
    name = illustration.get("name", "") if illustration is not None else ""
    design = next((d for d in DESIGNS.values() if name == "封面插图 " + d.label), DESIGNS[0])
    cover = set(elements)
    # A spacer after the final table can push an empty last page onto the printout.
    last = body.sectPr.getprevious() if body.sectPr is not None else None
    while last is not None and last.tag == qn("w:p") and all(x.tag == qn("w:pPr") for x in last):
        if last.find(".//" + qn("w:sectPr")) is not None or last.find(".//" + qn("w:pageBreakBefore")) is not None:
            break
        prev = last.getprevious()
        body.remove(last)
        last = prev
    for el in body:
        if el in cover:
            continue
        if el.tag == qn("w:p"):
            _body_paragraph(el, design)
        elif el.tag == qn("w:tbl"):
            _table(el, design)
    clear_report_borders(doc)
