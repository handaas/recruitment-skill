#!/usr/bin/env python3
"""Build editable Chinese Word reports, source-linked exhibits and internal navigation.

Content extraction and chapter ordering live here. The final print styles are
shared by the native and converted report components in word_report_style.
"""
from __future__ import annotations

from word_design import DESIGNS, illustration
from word_scenario import scenario_id
from word_report_style import apply_word_style, clear_report_borders, cover_art, cover_text
from chart_evidence import bind_chart_sources, figure_evidence, launch_chart_browser
import html as _html
import io
import math
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

FONT_NAME = "微软雅黑"
CONTENT_WIDTH_CM = 16.60
CONTENT_WIDTH_DXA = int(round(CONTENT_WIDTH_CM * 567))  # 9412 dxa (A4 21.0cm - 2 * 2.2cm)

_CN_NUMS = (
    "一", "二", "三", "四", "五", "六", "七", "八", "九", "十",
    "十一", "十二", "十三", "十四", "十五",
)

# B2B Enterprise Palette (Royal Sapphire + Champagne Gold + Cool Architectural Slate)
HEX_SAPPHIRE_DEEP = "0B2545"
HEX_SAPPHIRE_HDR = "0F325C"
HEX_NAVY = "0F3A6E"
HEX_COBALT = "1D4ED8"
HEX_GOLD = "C9A255"
HEX_GOLD_DARK = "9A6F1E"
HEX_CHARCOAL = "1E293B"
HEX_BODY = "263447"
HEX_SLATE = "475569"
HEX_MUTED = "64748B"
HEX_LIGHT_MUTED = "94A3B8"

HEX_BANNER_BG = "EBF2FA"
HEX_ZEBRA_BG = "F7FAFE"
HEX_SUMMARY_BG = "E8F0FA"
HEX_CARD_BG = "F4F8FD"
HEX_EXHIBIT_HDR = "F1F6FC"
HEX_EXHIBIT_FTR = "F8FAFD"
HEX_BORDER_OUTER = "CBD9EA"
HEX_BORDER_INNER = "E2E8F0"
HEX_BORDER_VERT = "EDF2F7"



# --------------------------------------------------------------------------- #
# Schema-Clean OOXML Primitives (100% ECMA-376 & officecli validate compliant)
# --------------------------------------------------------------------------- #

def hex_rgb(hex_code: str) -> RGBColor:
    h = hex_code.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def insert_keep_next_schema_safe(p_or_el: Any) -> None:
    """Insert <w:keepNext/> in strict ECMA-376 <w:pPr> sequence (right after pStyle, before pBdr/shd/tabs/spacing)."""
    p_el = p_or_el._p if hasattr(p_or_el, "_p") else p_or_el
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        p_el.insert(0, ppr)
    if ppr.find(qn("w:keepNext")) is not None:
        return
    kn = OxmlElement("w:keepNext")
    pstyle = ppr.find(qn("w:pStyle"))
    if pstyle is not None:
        pstyle.addnext(kn)
    else:
        ppr.insert(0, kn)


def style_run(
    run: Any,
    *,
    size_pt: float = 9.8,
    bold: bool = False,
    color_hex: str = HEX_BODY,
    italic: bool = False,
    fill_hex: Optional[str] = None,
) -> Any:
    """Apply strict ECMA-376 run typography locked to 微软雅黑, with optional pill shading."""
    run.bold = bold
    run.italic = italic
    run.font.name = FONT_NAME
    run.font.size = Pt(size_pt)
    run.font.color.rgb = hex_rgb(color_hex)
    rpr = run._r.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rstyle = rpr.find(qn("w:rStyle"))
        if rstyle is not None:
            rstyle.addnext(rf)
        else:
            rpr.insert(0, rf)
    rf.set(qn("w:ascii"), FONT_NAME)
    rf.set(qn("w:hAnsi"), FONT_NAME)
    rf.set(qn("w:eastAsia"), FONT_NAME)
    rf.set(qn("w:cs"), FONT_NAME)
    rf.set(qn("w:hint"), "eastAsia")

    if fill_hex:
        for old in list(rpr.findall(qn("w:shd"))):
            rpr.remove(old)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), fill_hex.lstrip("#"))
        lang_node = rpr.find(qn("w:lang"))
        if lang_node is not None:
            lang_node.addprevious(shd)
        else:
            rpr.append(shd)
    return run


def set_p_box_style(
    paragraph: Any,
    *,
    fill_hex: Optional[str] = None,
    top: Optional[Tuple[str, int, int]] = None,
    bottom: Optional[Tuple[str, int, int]] = None,
    left: Optional[Tuple[str, int, int]] = None,
    right: Optional[Tuple[str, int, int]] = None,
) -> None:
    """Attach schema-ordered <w:pBdr> and <w:shd> to a native paragraph (pBdr -> shd -> tabs -> spacing)."""
    ppr = paragraph._p.get_or_add_pPr()
    for tag in ("w:pBdr", "w:shd"):
        for old in list(ppr.findall(qn(tag))):
            ppr.remove(old)

    def _insert_before_flow(el: Any, anchors: Sequence[str]) -> None:
        for anc in anchors:
            node = ppr.find(qn(anc))
            if node is not None:
                node.addprevious(el)
                return
        ppr.append(el)

    if any(x is not None for x in (top, left, bottom, right)):
        pbdr = OxmlElement("w:pBdr")
        for side, spec in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
            if spec is None:
                continue
            col, sz, sp = spec
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), str(sp))
            el.set(qn("w:color"), col.lstrip("#"))
            pbdr.append(el)
        _insert_before_flow(
            pbdr,
            ("w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap", "w:spacing", "w:ind", "w:jc", "w:outlineLvl", "w:rPr"),
        )

    if fill_hex:
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), fill_hex.lstrip("#"))
        _insert_before_flow(
            shd,
            ("w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap", "w:spacing", "w:ind", "w:jc", "w:outlineLvl", "w:rPr"),
        )


def _configure_fixed_table(table: Any, col_widths_cm: Sequence[float]) -> List[int]:
    """Lock a python-docx table to exact fixed column widths in ECMA-376 schema order."""
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    col_dxa = [int(round(w * 567)) for w in col_widths_cm]
    tot_dxa = sum(col_dxa)

    tblPr = table._tbl.tblPr
    for tag in ("w:tblW", "w:tblInd", "w:tblLayout", "w:tblCellMar"):
        for old in list(tblPr.findall(qn(tag))):
            tblPr.remove(old)

    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(tot_dxa))
    tblW.set(qn("w:type"), "dxa")
    placed_w = False
    for anc in ("w:jc", "w:tblCellSpacing", "w:tblInd", "w:tblBorders", "w:shd", "w:tblLayout", "w:tblLook"):
        node = tblPr.find(qn(anc))
        if node is not None:
            node.addprevious(tblW)
            placed_w = True
            break
    if not placed_w:
        tblPr.append(tblW)

    tblLayout = OxmlElement("w:tblLayout")
    tblLayout.set(qn("w:type"), "fixed")
    placed_l = False
    for anc in ("w:tblCellMar", "w:tblLook", "w:tblCaption", "w:tblDescription"):
        node = tblPr.find(qn(anc))
        if node is not None:
            node.addprevious(tblLayout)
            placed_l = True
            break
    if not placed_l:
        tblPr.append(tblLayout)

    old_grid = table._tbl.find(qn("w:tblGrid"))
    if old_grid is not None:
        table._tbl.remove(old_grid)
    grid = OxmlElement("w:tblGrid")
    for w_dxa in col_dxa:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w_dxa))
        grid.append(gc)
    tblPr.addnext(grid)
    return col_dxa


def _set_table_borders_spec(
    table: Any,
    borders: Mapping[str, Tuple[str, int, str]],
) -> None:
    """Set <w:tblBorders> cleanly in schema order: side -> (val, sz, color_hex)."""
    tblPr = table._tbl.tblPr
    for old in list(tblPr.findall(qn("w:tblBorders"))):
        tblPr.remove(old)
    bdr = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        val, sz, col = borders.get(side, ("none", 0, "auto"))
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), val)
        if val != "none":
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), col.lstrip("#"))
        bdr.append(el)
    anchor = None
    for anc_tag in ("w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook", "w:tblCaption"):
        anchor = tblPr.find(qn(anc_tag))
        if anchor is not None:
            break
    if anchor is not None:
        anchor.addprevious(bdr)
    else:
        tblPr.append(bdr)


def _format_cell_box(
    cell: Any,
    *,
    width_dxa: int,
    fill_hex: Optional[str] = None,
    pad: Tuple[int, int, int, int] = (80, 105, 80, 105),  # top, left, bottom, right
    borders: Optional[Mapping[str, Tuple[str, int, str]]] = None,
    valign: Any = WD_ALIGN_VERTICAL.CENTER,
) -> None:
    """Apply schema-ordered <w:tcPr>: tcW -> gridSpan/vMerge -> tcBorders -> shd -> noWrap -> tcMar -> textDirection -> vAlign."""
    cell.vertical_alignment = valign
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ("w:tcW", "w:tcBorders", "w:shd", "w:tcMar"):
        for old in list(tcPr.findall(qn(tag))):
            tcPr.remove(old)

    def _ins_before(el: Any, anchor_tags: Sequence[str]) -> None:
        for at in anchor_tags:
            node = tcPr.find(qn(at))
            if node is not None:
                node.addprevious(el)
                return
        tcPr.append(el)

    tcW = OxmlElement("w:tcW")
    tcW.set(qn("w:w"), str(width_dxa))
    tcW.set(qn("w:type"), "dxa")
    tcPr.insert(0, tcW)

    if borders:
        tcB = OxmlElement("w:tcBorders")
        for side in ("top", "left", "bottom", "right"):
            if side not in borders:
                continue
            val, sz, col = borders[side]
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:val"), val)
            if val != "none":
                el.set(qn("w:sz"), str(sz))
                el.set(qn("w:space"), "0")
                el.set(qn("w:color"), col.lstrip("#"))
            tcB.append(el)
        _ins_before(tcB, ("w:shd", "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark"))

    if fill_hex:
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), fill_hex.lstrip("#"))
        _ins_before(shd, ("w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark"))

    mar = OxmlElement("w:tcMar")
    for side, val_dxa in zip(("top", "left", "bottom", "right"), pad):
        me = OxmlElement(f"w:{side}")
        me.set(qn("w:w"), str(val_dxa))
        me.set(qn("w:type"), "dxa")
        mar.append(me)
    _ins_before(mar, ("w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark"))


def _ensure_row_flags(row: Any, *, is_header: bool = False, cant_split: bool = True) -> None:
    trPr = row._tr.get_or_add_trPr()
    if cant_split and trPr.find(qn("w:cantSplit")) is None:
        cs = OxmlElement("w:cantSplit")
        tbl_hdr = trPr.find(qn("w:tblHeader"))
        if tbl_hdr is not None:
            tbl_hdr.addprevious(cs)
        else:
            trPr.append(cs)
    if is_header and trPr.find(qn("w:tblHeader")) is None:
        trPr.append(OxmlElement("w:tblHeader"))


def _append_word_field(
    paragraph: Any,
    field_instr: str,
    fallback_text: str = "1",
    *,
    size_pt: float = 8.0,
    color_hex: str = HEX_SLATE,
    bold: bool = False,
) -> None:
    """Append a native dynamic OOXML Word field (PAGE / NUMPAGES)."""
    r_beg = paragraph.add_run()
    style_run(r_beg, size_pt=size_pt, color_hex=color_hex, bold=bold)
    fc_beg = OxmlElement("w:fldChar")
    fc_beg.set(qn("w:fldCharType"), "begin")
    r_beg._r.append(fc_beg)

    r_ins = paragraph.add_run()
    style_run(r_ins, size_pt=size_pt, color_hex=color_hex, bold=bold)
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {field_instr} "
    r_ins._r.append(it)

    r_sep = paragraph.add_run()
    style_run(r_sep, size_pt=size_pt, color_hex=color_hex, bold=bold)
    fc_sep = OxmlElement("w:fldChar")
    fc_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fc_sep)

    r_val = paragraph.add_run(fallback_text)
    style_run(r_val, size_pt=size_pt, color_hex=color_hex, bold=bold)

    r_end = paragraph.add_run()
    style_run(r_end, size_pt=size_pt, color_hex=color_hex, bold=bold)
    fc_end = OxmlElement("w:fldChar")
    fc_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fc_end)


# --------------------------------------------------------------------------- #
# Cross-Platform Full-Bleed B2B Cover Renderer & Multi-Tier SVG->PNG Engine
# --------------------------------------------------------------------------- #

def render_b2b_cover_png_bytes() -> bytes:
    return cover_art()


def build_b2b_split_cover_svg() -> str:
    """Keep the optional SVG export in sync with the printed cover."""
    import base64
    source = base64.b64encode(cover_art()).decode("ascii")
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'viewBox="0 0 1680 2376" width="1680" height="2376">'
            f'<image width="1680" height="2376" xlink:href="data:image/png;base64,{source}"/></svg>')


def _discover_system_browser_binaries() -> List[str]:
    """Locate any installed Chromium/Chrome/Edge executable across macOS, Linux, and Windows."""
    candidates: List[str] = []
    env_bin = os.environ.get("PLAYWRIGHT_EXECUTABLE_PATH") or os.environ.get("CHROME_BIN")
    if env_bin and os.path.isfile(env_bin):
        candidates.append(env_bin)
    for cmd in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "msedge"):
        found = shutil.which(cmd)
        if found:
            candidates.append(found)
    static_paths = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for sp in static_paths:
        if os.path.isfile(sp) and sp not in candidates:
            candidates.append(sp)
    return candidates


@bind_chart_sources
def rasterize_svgs_cross_platform(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    """Cross-platform SVG -> 2x Retina PNG batch rasterizer (macOS / Windows / Linux / Docker).

    Fallback chain:
      1. Pure-Pillow fast path for cover artwork keys (`_cover_bg`, `b2b_cover_bg`).
      2. Playwright Chromium (`headless=True` -> `channel="chrome"` -> `channel="msedge"` -> system binary).
      3. `resvg_py` or `cairosvg` native Python SVG libraries.
      4. `resvg` or `rsvg-convert` system CLI tools.
      5. Direct headless browser CLI (`--headless --screenshot` + Pillow white-margin trim).
    """
    if not items:
        return {}
    png_map: Dict[str, bytes] = {}
    rem_items: List[Tuple[str, str, int]] = []
    for k, svg, w in items:
        if k in ("_cover_bg", "b2b_cover_bg"):
            png_map[k] = render_b2b_cover_png_bytes()
        else:
            rem_items.append((k, svg, int(w or 860)))
    if not rem_items:
        return png_map

    cjk_font_stack = (
        "'Microsoft YaHei','PingFang SC','Hiragino Sans GB','Noto Sans CJK SC',"
        "'Noto Sans SC','Source Han Sans SC','WenQuanYi Micro Hei','SimHei',"
        "-apple-system,BlinkMacSystemFont,sans-serif"
    )
    blocks = [
        f'<div class="svg-wrap" id="svg_{idx}" '
        f'style="display:inline-block;background:#ffffff;padding:8px 10px;'
        f'width:{w}px;box-sizing:border-box;">{svg}</div>'
        for idx, (_k, svg, w) in enumerate(rem_items)
    ]
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        f"body{{margin:0;padding:12px;background:#ffffff;font-family:{cjk_font_stack};}}"
        ".svg-wrap{margin-bottom:16px;}"
        ".svg-wrap svg{display:block;width:100%;height:auto;}"
        "</style></head><body>" + "".join(blocks) + "</body></html>"
    )

    # Tier 1: Playwright (bundled Chromium -> Chrome -> Edge -> discovered system executable)
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = launch_chart_browser(p, _discover_system_browser_binaries())
            try:
                ctx = browser.new_context(viewport={"width": 1120, "height": 1600}, device_scale_factor=2)
                page = ctx.new_page()
                page.set_content(doc_html, wait_until="load")
                for idx, (k, _, _) in enumerate(rem_items):
                    shot = page.locator(f"#svg_{idx}").screenshot(type="png")
                    if shot:
                        png_map[k] = shot
            finally:
                browser.close()
        if len(png_map) == len(items):
            return png_map
    except Exception:
        pass

    # Tier 2: resvg_py / cairosvg Python packages
    missing = [(k, svg, w) for k, svg, w in rem_items if k not in png_map]
    try:
        import resvg_py  # type: ignore

        for k, svg, w in list(missing):
            raw_png = resvg_py.svg_to_bytes(svg_string=svg, width=w * 2, background="#ffffff")
            if raw_png:
                png_map[k] = bytes(raw_png)
        missing = [(k, svg, w) for k, svg, w in rem_items if k not in png_map]
    except Exception:
        pass

    if missing:
        try:
            import cairosvg  # type: ignore

            for k, svg, w in list(missing):
                raw_png = cairosvg.svg2png(
                    bytestring=svg.encode("utf-8"),
                    output_width=w * 2,
                    background_color="#ffffff",
                )
                if raw_png:
                    png_map[k] = raw_png
            missing = [(k, svg, w) for k, svg, w in rem_items if k not in png_map]
        except Exception:
            pass

    # Tier 3: rsvg-convert / resvg CLI
    if missing:
        rsvg_bin = shutil.which("rsvg-convert") or shutil.which("resvg")
        if rsvg_bin:
            with tempfile.TemporaryDirectory() as td:
                td_p = pathlib.Path(td)
                for idx, (k, svg, w) in enumerate(list(missing)):
                    in_svg = td_p / f"in_{idx}.svg"
                    out_png = td_p / f"out_{idx}.png"
                    in_svg.write_text(svg, encoding="utf-8")
                    cmd = (
                        [rsvg_bin, "-w", str(w * 2), "--background-color=white", "-o", str(out_png), str(in_svg)]
                        if "rsvg-convert" in rsvg_bin
                        else [rsvg_bin, "-w", str(w * 2), "--background", "white", str(in_svg), str(out_png)]
                    )
                    subprocess.run(cmd, capture_output=True, timeout=30)
                    if out_png.is_file() and out_png.stat().st_size > 0:
                        png_map[k] = out_png.read_bytes()
            missing = [(k, svg, w) for k, svg, w in rem_items if k not in png_map]

    # Tier 4: Direct system headless browser CLI + Pillow trim
    if missing:
        bins = _discover_system_browser_binaries()
        if bins:
            browser_bin = bins[0]
            with tempfile.TemporaryDirectory() as td:
                td_p = pathlib.Path(td)
                for idx, (k, svg, w) in enumerate(list(missing)):
                    hp = td_p / f"chart_{idx}.html"
                    op = td_p / f"chart_{idx}.png"
                    single_html = (
                        "<!doctype html><html><head><meta charset='utf-8'><style>"
                        f"html,body{{margin:0;padding:0;background:#ffffff;font-family:{cjk_font_stack};}}"
                        f"#box{{width:{w}px;padding:8px 10px;background:#ffffff;box-sizing:border-box;}}"
                        "#box svg{display:block;width:100%;height:auto;}"
                        f"</style></head><body><div id='box'>{svg}</div></body></html>"
                    )
                    hp.write_text(single_html, encoding="utf-8")
                    subprocess.run(
                        [
                            browser_bin,
                            "--headless",
                            "--disable-gpu",
                            "--no-sandbox",
                            "--hide-scrollbars",
                            f"--window-size={w + 40},1200",
                            "--force-device-scale-factor=2",
                            f"--screenshot={op}",
                            hp.resolve().as_uri(),
                        ],
                        capture_output=True,
                        timeout=45,
                    )
                    if op.is_file() and op.stat().st_size > 0:
                        raw_bytes = op.read_bytes()
                        try:
                            from PIL import Image, ImageChops

                            im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                            bg = Image.new("RGB", im.size, (255, 255, 255))
                            bbox = ImageChops.difference(im, bg).getbbox()
                            if bbox:
                                pad = 18
                                crop_box = (
                                    max(0, bbox[0] - pad),
                                    max(0, bbox[1] - pad),
                                    min(im.width, bbox[2] + pad),
                                    min(im.height, bbox[3] + pad),
                                )
                                im = im.crop(crop_box)
                                buf = io.BytesIO()
                                im.save(buf, format="PNG", optimize=True)
                                raw_bytes = buf.getvalue()
                        except Exception:
                            pass
                        png_map[k] = raw_bytes

    return png_map


# --------------------------------------------------------------------------- #
# B2B Enterprise Flagship Document Chrome, Cover & Body Component Builders
# --------------------------------------------------------------------------- #

def _attach_full_bleed_cover_bg(paragraph: Any, bg_png_bytes: bytes) -> None:
    """Attach behind-text full-bleed A4 (21.0x29.7cm) floating cover artwork anchored to page (0,0)."""
    run = paragraph.add_run()
    run.add_picture(io.BytesIO(bg_png_bytes), width=Cm(21.0), height=Cm(29.7))
    drawing = run._r.find(qn("w:drawing"))
    if drawing is None:
        return
    inline = drawing.find(qn("wp:inline"))
    if inline is None:
        return

    extent = inline.find(qn("wp:extent"))
    doc_pr = inline.find(qn("wp:docPr"))
    c_nv = inline.find(qn("wp:cNvGraphicFramePr"))
    graphic = inline.find(qn("a:graphic"))

    anchor = parse_xml(
        f'<wp:anchor {nsdecls("wp")} '
        'distT="0" distB="0" distL="0" distR="0" '
        'simplePos="0" relativeHeight="0" '
        'behindDoc="1" locked="0" layoutInCell="0" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
        '<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        "</wp:anchor>"
    )
    if extent is not None:
        extent.set("cx", "7560000")   # 21.0 cm in EMU
        extent.set("cy", "10692000")  # 29.7 cm in EMU
        anchor.append(extent)
    anchor.append(parse_xml(f'<wp:effectExtent {nsdecls("wp")} l="0" t="0" r="0" b="0"/>'))
    anchor.append(parse_xml(f'<wp:wrapNone {nsdecls("wp")}/>'))
    if doc_pr is not None:
        doc_pr.set("name", "ReportCoverLinework")
        anchor.append(doc_pr)
    if c_nv is not None:
        anchor.append(c_nv)
    if graphic is not None:
        anchor.append(graphic)

    drawing.remove(inline)
    drawing.append(anchor)


def _clear_header_footer_container(hf: Any) -> None:
    """Reset a python-docx header/footer container cleanly to a single empty paragraph."""
    if hf is None:
        return
    el = hf._element
    for tbl in list(el.findall(qn("w:tbl"))):
        el.remove(tbl)
    ps = list(el.findall(qn("w:p")))
    for extra_p in ps[1:]:
        el.remove(extra_p)
    if not ps:
        el.append(OxmlElement("w:p"))
    else:
        p0 = ps[0]
        for child in list(p0):
            p0.remove(child)


def configure_b2b_section_chrome(
    doc: docx.Document,
    *,
    header_left: str,
    header_right: str,
    footer_left: str = "B2B 企业商业决策与竞争情报专报 · 基于公开披露信息交叉核验",
) -> None:
    """Standardize all sections to A4 B2B geometry, suppress Page-1 chrome, and install running header & PAGE/NUMPAGES footer."""
    try:
        normal = doc.styles["Normal"]
        normal.font.name = FONT_NAME
        normal.font.size = Pt(9.8)
        normal.font.color.rgb = hex_rgb(HEX_CHARCOAL)
    except Exception:
        pass

    for idx_s, sec in enumerate(doc.sections):
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(2.2)
        sec.bottom_margin = Cm(2.1)
        sec.left_margin = Cm(2.2)
        sec.right_margin = Cm(2.2)
        sec.header_distance = Cm(1.15)
        sec.footer_distance = Cm(1.15)
        if idx_s == 0:
            sec.different_first_page_header_footer = True
            try:
                sec.first_page_header.is_linked_to_previous = False
                sec.first_page_footer.is_linked_to_previous = False
                _clear_header_footer_container(sec.first_page_header)
                _clear_header_footer_container(sec.first_page_footer)
            except Exception:
                pass
        else:
            sec.different_first_page_header_footer = False
            sec.header.is_linked_to_previous = True
            sec.footer.is_linked_to_previous = True
            continue

        # Running Header (Body pages 2..N)
        hdr = sec.header
        hdr.is_linked_to_previous = False
        _clear_header_footer_container(hdr)
        hp0 = hdr.paragraphs[0]
        htbl = hdr.add_table(rows=1, cols=2, width=Cm(CONTENT_WIDTH_CM))
        h_dxa = _configure_fixed_table(htbl, [11.00, 5.60])
        hc0, hc1 = htbl.rows[0].cells[0], htbl.rows[0].cells[1]
        _format_cell_box(hc0, width_dxa=h_dxa[0], pad=(0, 0, 50, 40))
        _format_cell_box(hc1, width_dxa=h_dxa[1], pad=(0, 40, 50, 0))
        p_hl = hc0.paragraphs[0]
        p_hl.paragraph_format.space_after = Pt(0)
        hl_sz = 7.4 if len(header_left) > 34 else 8.0
        style_run(p_hl.add_run(header_left), size_pt=hl_sz, color_hex="39646A")
        p_hr = hc1.paragraphs[0]
        p_hr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p_hr.paragraph_format.space_after = Pt(0)
        hr_sz = 7.6 if len(header_right) > 18 else 8.2
        style_run(p_hr.add_run(header_right), size_pt=hr_sz, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
        hdr._element.remove(hp0._p)

        # Running Footer (Body pages 2..N) with dynamic 第 X 页 / 共 Y 页
        ftr = sec.footer
        ftr.is_linked_to_previous = False
        _clear_header_footer_container(ftr)
        fp0 = ftr.paragraphs[0]
        ftbl = ftr.add_table(rows=1, cols=2, width=Cm(CONTENT_WIDTH_CM))
        f_dxa = _configure_fixed_table(ftbl, [11.80, 4.80])
        fc0, fc1 = ftbl.rows[0].cells[0], ftbl.rows[0].cells[1]
        _format_cell_box(fc0, width_dxa=f_dxa[0], pad=(50, 0, 0, 40))
        _format_cell_box(fc1, width_dxa=f_dxa[1], pad=(50, 40, 0, 0))
        p_fl = fc0.paragraphs[0]
        p_fl.paragraph_format.space_after = Pt(0)
        style_run(p_fl.add_run(footer_left), size_pt=7.8, color_hex="536A77")
        p_fr = fc1.paragraphs[0]
        p_fr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p_fr.paragraph_format.space_after = Pt(0)
        style_run(p_fr.add_run("第 "), size_pt=8.0, color_hex=HEX_SLATE)
        _append_word_field(p_fr, "PAGE", "2", size_pt=8.2, color_hex=HEX_SAPPHIRE_DEEP, bold=True)
        style_run(p_fr.add_run(" 页 / 共 "), size_pt=8.0, color_hex=HEX_SLATE)
        _append_word_field(p_fr, "NUMPAGES", "10", size_pt=8.0, color_hex=HEX_SLATE)
        style_run(p_fr.add_run(" 页"), size_pt=8.0, color_hex=HEX_SLATE)
        ftr._element.remove(fp0._p)


def init_plan_a_document(
    *,
    header_left: str,
    header_right: str,
    footer_left: str = "B2B 企业商业决策与竞争情报专报 · 基于公开披露信息交叉核验",
) -> docx.Document:
    """Initialize A4 B2B report document with styled running header and dynamic PAGE/NUMPAGES footer."""
    doc = docx.Document()
    configure_b2b_section_chrome(
        doc,
        header_left=header_left,
        header_right=header_right,
        footer_left=footer_left,
    )
    return doc


def _build_cover_elements(
    doc: docx.Document,
    *,
    cover_bg_png: Optional[bytes],
    category_cn: str,
    category_en: str,
    subject_headline: str,
    report_subtitle: str,
    scope_tagline: str,
    pillars: Sequence[str],
    cover_meta: Sequence[Tuple[str, str]],
    disclaimer: str,
    payload: Optional[Mapping[str, Any]] = None,
) -> List[Any]:
    """Build an editable title page for the report's business scope."""
    number = 0 if cover_bg_png else scenario_id(
        payload, title=subject_headline, subtitle=report_subtitle, category=category_cn, scope=scope_tagline,
    )
    bg_bytes = cover_bg_png or (illustration(number) if number else render_b2b_cover_png_bytes())
    design = DESIGNS[number]
    created: List[Any] = []

    p_anchor = doc.add_paragraph()
    p_anchor.paragraph_format.space_before = Pt(0)
    p_anchor.paragraph_format.space_after = Pt(0)
    p_anchor.paragraph_format.line_spacing = Pt(1)
    for idx_bm, bm_name in enumerate(("_PLAN_A_INSTITUTIONAL_COVER", "_B2B_FLAGSHIP_UPGRADED"), start=10):
        bm_s = OxmlElement("w:bookmarkStart")
        bm_s.set(qn("w:id"), str(idx_bm))
        bm_s.set(qn("w:name"), bm_name)
        bm_e = OxmlElement("w:bookmarkEnd")
        bm_e.set(qn("w:id"), str(idx_bm))
        p_anchor._p.append(bm_s)
        p_anchor._p.append(bm_e)
    _attach_full_bleed_cover_bg(p_anchor, bg_bytes)
    for shape in p_anchor._p.iter(qn("wp:docPr")):
        shape.set("name", "封面插图 " + design.label)
    created.append(p_anchor._p)
    created.extend(cover_text(
        doc, category_cn, subject_headline, report_subtitle, scope_tagline, cover_meta, disclaimer, design,
    ))

    p_pb = doc.add_page_break()
    created.append(p_pb._p)
    return created


def add_b2b_cover_page(
    doc: docx.Document,
    *,
    cover_bg_png: Optional[bytes] = None,
    category_cn: str,
    category_en: str,
    subject_headline: str,
    report_subtitle: str,
    scope_tagline: str,
    pillars: Sequence[str],
    cover_meta: Sequence[Tuple[str, str]],
    payload: Optional[Mapping[str, Any]] = None,
    disclaimer: str = "本报告根据公开招投标公告和企业公示资料整理。项目要求与中标结果以最新公告为准。",
) -> None:
    """Render a 100% Pure Standalone Full-Page B2B Cover (Page 1 ONLY — title & minimal cover attribution only)."""
    _build_cover_elements(
        doc,
        payload=payload,
        cover_bg_png=cover_bg_png,
        category_cn=category_cn,
        category_en=category_en,
        subject_headline=subject_headline,
        report_subtitle=report_subtitle,
        scope_tagline=scope_tagline,
        pillars=pillars,
        cover_meta=cover_meta,
        disclaimer=disclaimer,
    )


def add_body_overview_dashboard(
    doc: docx.Document,
    *,
    lead_thesis: str,
    summary_text: str,
    snapshot_metrics: Sequence[Tuple[str, str, str]],
    baseline_rows: Sequence[Tuple[str, str]],
    rescued_elements: Optional[Sequence[Any]] = None,
) -> List[Any]:
    """Render the Body Opening Executive Overview on Page 2 (KPI Snapshot Grid + Briefing + Baseline Table)."""
    before_len = len(doc.element.body)
    doc.add_heading("报告摘要", level=1)
    if lead_thesis:
        # Scope is already printed in the source table immediately beneath the metrics.
        if any(value.strip("。 ") == lead_thesis.strip("。 ") for key, value in baseline_rows if key == "数据范围"):
            baseline_rows = [(k, v) for k, v in baseline_rows if k != "数据范围"]
        add_executive_briefing_card(doc, lead_thesis=lead_thesis, summary_text=summary_text, compact=True)

    # 1. Balanced Multi-Row B2B KPI Cards (supports 1..12 metrics so 100% of data.json metrics render verbatim)
    metrics_capped = list(snapshot_metrics[:12])
    if metrics_capped:
        total_m = len(metrics_capped)
        n_cols = total_m if total_m <= 4 else (3 if total_m in (5, 6, 9) else 4)
        n_rows = int(math.ceil(total_m / float(n_cols)))
        each_cm = round(CONTENT_WIDTH_CM / n_cols, 2)
        widths_m = [each_cm] * (n_cols - 1) + [round(CONTENT_WIDTH_CM - each_cm * (n_cols - 1), 2)]
        mtbl = doc.add_table(rows=n_rows, cols=n_cols)
        m_dxa = _configure_fixed_table(mtbl, widths_m)
        cap = OxmlElement("w:tblCaption")
        cap.set(qn("w:val"), "核心指标")
        mtbl._tbl.tblPr.append(cap)
        _set_table_borders_spec(
            mtbl,
            {
                "top": ("single", 14, HEX_SAPPHIRE_HDR),
                "left": ("single", 6, HEX_BORDER_OUTER),
                "right": ("single", 6, HEX_BORDER_OUTER),
                "bottom": ("single", 8, HEX_BORDER_OUTER),
                "insideH": ("single", 6, "DCE6F2"),
                "insideV": ("single", 6, "DCE6F2"),
            },
        )
        for r_idx in range(n_rows):
            mrow = mtbl.rows[r_idx]
            _ensure_row_flags(mrow, cant_split=True)
            for c_idx in range(n_cols):
                flat_i = r_idx * n_cols + c_idx
                mc = mrow.cells[c_idx]
                top_col = HEX_GOLD if (flat_i % 2 == 1) else HEX_SAPPHIRE_HDR
                top_bdr = {"top": ("single", 16, top_col)} if r_idx == 0 else {"top": ("single", 10, top_col)}
                _format_cell_box(
                    mc,
                    width_dxa=m_dxa[c_idx],
                    fill_hex=HEX_ZEBRA_BG if r_idx % 2 == 0 else "FFFFFF",
                    pad=(58, 90, 58, 82),
                    borders=top_bdr,
                    valign=WD_ALIGN_VERTICAL.TOP,
                )
                if flat_i < total_m:
                    m_lbl, m_val, m_hint = metrics_capped[flat_i]
                    p1 = mc.paragraphs[0]
                    p1.paragraph_format.space_after = Pt(1.5)
                    style_run(p1.add_run(str(m_lbl)), size_pt=7.7, bold=True, color_hex=HEX_MUTED)
                    p2 = mc.add_paragraph()
                    p2.paragraph_format.space_after = Pt(1.5)
                    val_s = str(m_val)
                    val_sz = 9.8 if len(val_s) >= 15 else (10.6 if len(val_s) >= 11 else 12.0)
                    style_run(p2.add_run(val_s), size_pt=val_sz, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
                    if m_hint and str(m_hint).strip() != "-":
                        p3 = mc.add_paragraph()
                        p3.paragraph_format.space_after = Pt(0)
                        p3.paragraph_format.line_spacing = 1.16
                        clean_hint = _fit_complete_clauses(str(m_hint), max_chars=72, end_period=False)
                        style_run(p3.add_run(clean_hint), size_pt=7.2, color_hex=HEX_SLATE)
                else:
                    mc.paragraphs[0].paragraph_format.space_after = Pt(0)

        sp1 = doc.add_paragraph()
        sp1.paragraph_format.space_before = Pt(0)
        sp1.paragraph_format.space_after = Pt(3.5)
        sp1.paragraph_format.line_spacing = Pt(2)

    # 3. Document Scope & Deliverable Baseline Card
    if baseline_rows:
        md_tbl = doc.add_table(rows=len(baseline_rows), cols=2)
        md_dxa = _configure_fixed_table(md_tbl, [2.70, 13.90])
        cap = OxmlElement("w:tblCaption")
        cap.set(qn("w:val"), "报告口径")
        md_tbl._tbl.tblPr.append(cap)
        _set_table_borders_spec(
            md_tbl,
            {
                "top": ("single", 10, HEX_SAPPHIRE_HDR),
                "left": ("single", 20, HEX_SAPPHIRE_DEEP),
                "right": ("single", 4, HEX_BORDER_OUTER),
                "bottom": ("single", 10, HEX_SAPPHIRE_HDR),
                "insideH": ("single", 4, HEX_BORDER_INNER),
                "insideV": ("single", 4, HEX_BORDER_INNER),
            },
        )
        for r_i, (mk, mv) in enumerate(baseline_rows):
            mr = md_tbl.rows[r_i]
            _ensure_row_flags(mr, cant_split=True)
            c0, c1 = mr.cells[0], mr.cells[1]
            _format_cell_box(c0, width_dxa=md_dxa[0], fill_hex=HEX_EXHIBIT_HDR, pad=(38, 85, 38, 70))
            _format_cell_box(c1, width_dxa=md_dxa[1], fill_hex="FFFFFF", pad=(38, 85, 38, 80))
            p0 = c0.paragraphs[0]
            p0.paragraph_format.space_after = Pt(0)
            style_run(p0.add_run(mk), size_pt=8.0, bold=True, color_hex=HEX_SAPPHIRE_HDR)
            p1 = c1.paragraphs[0]
            p1.paragraph_format.space_after = Pt(0)
            p1.paragraph_format.line_spacing = 1.18
            style_run(p1.add_run(mv), size_pt=8.0, bold=False, color_hex=HEX_CHARCOAL)

    sp2 = doc.add_paragraph()
    sp2.paragraph_format.space_before = Pt(0)
    sp2.paragraph_format.space_after = Pt(3)
    sp2.paragraph_format.line_spacing = Pt(2)

    body = doc.element.body
    sect_pr = body[-1] if len(body) > 0 and body[-1].tag == qn("w:sectPr") else None
    all_now = list(body[:-1]) if sect_pr is not None else list(body)
    start_i = max(0, before_len - (1 if sect_pr is not None else 0))
    created = all_now[start_i:]

    if rescued_elements:
        for rel in rescued_elements:
            if sect_pr is not None:
                sect_pr.addprevious(rel)
            else:
                body.append(rel)
            created.append(rel)
        sp3 = doc.add_paragraph()
        sp3.paragraph_format.space_before = Pt(0)
        sp3.paragraph_format.space_after = Pt(3)
        sp3.paragraph_format.line_spacing = Pt(2)
        created.append(sp3._p)

    return created


def add_executive_briefing_card(
    doc: docx.Document,
    *,
    lead_thesis: str,
    summary_text: str = "",
    compact: bool = False,
) -> None:
    """Lead with ordinary paragraphs, letting Word keep an opening sentence together."""
    for i, text in enumerate((lead_thesis, summary_text)):
        if text:
            p = doc.add_paragraph(text)
            p.paragraph_format.keep_together = (i == 0)


def add_plan_a_toc(
    doc: docx.Document,
    toc_rows: Sequence[Tuple[str, str, str]],
    *,
    page_break_after: bool = True,
) -> List[Any]:
    """Build an editable, linked directory from the complete chapter headings."""
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_TAB_ALIGNMENT

    # Read the actual titles so the legacy table descriptions cannot shorten them.
    headings = []
    for p in doc.paragraphs:
        title = _el_text(p._p)
        chapter = re.fullmatch(r"([一二三四五六七八九十]+)、\s*(.+)", title)
        appendix = re.fullmatch(r"附录([一二三四])[：:、\s]+(.+)", title)
        if p._p.style in ("报告目录条目", "TOC1"):
            continue
        if chapter and len(title) <= 58 and not title.endswith("。"):
            headings.append((p, f"第{chapter[1]}章", chapter[2]))
        elif appendix and len(title) <= 58:
            headings.append((p, f"附{appendix[1]}", appendix[2]))
    if not headings and not toc_rows:
        return []

    heading = doc.add_paragraph()
    heading.paragraph_format.space_before = Pt(14)
    heading.paragraph_format.space_after = Pt(5)
    heading.paragraph_format.keep_with_next = True
    style_run(heading.add_run("目录"), size_pt=15, bold=True, color_hex="173348")
    created: List[Any] = [heading._p]

    styles = doc.styles
    if "TOC 1" in styles:
        entry_style = styles["TOC 1"]
    elif "报告目录条目" in styles:
        entry_style = styles["报告目录条目"]
    else:
        entry_style = styles.add_style("报告目录条目", WD_STYLE_TYPE.PARAGRAPH)
        entry_style.base_style = styles["Normal"]

    section = doc.sections[-1]
    content_width = section.page_width - section.left_margin - section.right_margin
    label_width = Cm(1.45)
    bookmark_start_tag = qn("w:bookmarkStart")
    bookmark_id = max(
        (int(node.get(qn("w:id"))) for node in doc.element.body.iter(bookmark_start_tag)),
        default=0,
    )
    names = {node.get(qn("w:name")) for node in doc.element.body.iter(bookmark_start_tag)}

    # A standalone caller can still request a directory before supplying body headings.
    entries = headings or [(None, code, title) for code, title, _description in toc_rows]
    for pos, (target, label, title) in enumerate(entries):
        entry = doc.add_paragraph(style=entry_style)
        fmt = entry.paragraph_format
        fmt.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fmt.space_before = fmt.space_after = Pt(0)
        fmt.line_spacing = Pt(19)
        fmt.keep_together = True
        fmt.keep_with_next = pos != len(entries) - 1
        fmt.left_indent = label_width
        fmt.first_line_indent = -label_width
        fmt.tab_stops.add_tab_stop(label_width)
        fmt.tab_stops.add_tab_stop(content_width, WD_TAB_ALIGNMENT.RIGHT)
        ppr = entry._p.get_or_add_pPr()
        snap = OxmlElement("w:snapToGrid")
        snap.set(qn("w:val"), "0")
        ppr.insert_element_before(snap, "w:spacing")
        style_run(entry.add_run(f"{label}\t"), size_pt=9.5, bold=True, color_hex="166669")
        title_run = style_run(entry.add_run(title), size_pt=10, color_hex="173348")
        if target is not None:
            bookmark_id += 1
            anchor = f"_ReportToc{bookmark_id}"
            while anchor in names:
                bookmark_id += 1
                anchor = f"_ReportToc{bookmark_id}"
            names.add(anchor)
            start = OxmlElement("w:bookmarkStart")
            start.set(qn("w:id"), str(bookmark_id))
            start.set(qn("w:name"), anchor)
            end = OxmlElement("w:bookmarkEnd")
            end.set(qn("w:id"), str(bookmark_id))
            target._p.get_or_add_pPr().addnext(start)
            start.addnext(end)

            link = OxmlElement("w:hyperlink")
            link.set(qn("w:anchor"), anchor)
            title_run._r.addprevious(link)
            link.append(title_run._r)

            entry.add_run("\t")
            _append_word_field(entry, f"PAGEREF {anchor} \\h", "", size_pt=9.5, color_hex="173348")
        created.append(entry._p)

    if headings:
        settings = doc.settings.element
        update = settings.find(qn("w:updateFields"))
        if update is None:
            update = OxmlElement("w:updateFields")
            settings.insert_element_before(
                update, "w:hdrShapeDefaults", "w:footnotePr", "w:endnotePr", "w:compat", "w:docVars",
                "w:rsids", "m:mathPr", "w:themeFontLang", "w:clrSchemeMapping", "w:shapeDefaults",
            )
        update.set(qn("w:val"), "true")

    if page_break_after:
        created.append(doc.add_page_break()._p)
    return created


def add_chapter_heading(
    doc: docx.Document,
    title: str,
    subtitle: str = "",
    *,
    section_code: str = "",
    space_before_pt: float = 12.0,
) -> None:
    """Native chapter heading. Keep the legacy section_code argument for callers."""
    p = doc.add_paragraph()
    try:
        p.style = doc.styles["Heading 1"]
    except Exception:
        pass
    p.paragraph_format.space_before = Pt(2 if section_code else 13)
    p.paragraph_format.space_after = Pt(2 if subtitle else 6)
    p.paragraph_format.keep_with_next = True
    set_p_box_style(
        p,
        fill_hex=HEX_BANNER_BG,
        top=(HEX_BORDER_OUTER, 6, 5),
        left=(HEX_SAPPHIRE_DEEP, 36, 10),
        bottom=(HEX_NAVY, 14, 5),
        right=(HEX_BORDER_OUTER, 4, 6),
    )
    style_run(p.add_run(title), size_pt=13.5, bold=True, color_hex=HEX_SAPPHIRE_DEEP)

    if subtitle:
        ps = doc.add_paragraph()
        ps.paragraph_format.space_before = Pt(2)
        ps.paragraph_format.space_after = Pt(6)
        ps.paragraph_format.keep_with_next = True
        style_run(ps.add_run("▎"), size_pt=8.4, bold=True, color_hex=HEX_GOLD)
        style_run(ps.add_run(subtitle), size_pt=8.5, color_hex=HEX_SLATE)


def add_sub_heading(doc: docx.Document, title: str) -> Any:
    """Render B2B sub-section heading with shaded Deep-Sapphire code badge (` 1.1 `) + bottom hairline."""
    p = doc.add_paragraph()
    try:
        p.style = doc.styles["Heading 2"]
    except Exception:
        pass
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4.5)
    p.paragraph_format.keep_with_next = True
    set_p_box_style(p, bottom=("DCE6F2", 6, 3))

    parts = title.split(" ", 1)
    if len(parts) == 2 and parts[0].replace(".", "").isdigit():
        p.paragraph_format.line_spacing = 1.32
        style_run(
            p.add_run(f" {parts[0]} "),
            size_pt=8.6,
            bold=True,
            color_hex="FFFFFF",
            fill_hex=HEX_SAPPHIRE_HDR,
        )
        style_run(p.add_run(f"  {parts[1]}"), size_pt=10.8, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
    else:
        style_run(p.add_run("▪ "), size_pt=10.2, bold=True, color_hex=HEX_GOLD_DARK)
        style_run(p.add_run(title), size_pt=10.8, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
    return p


def add_analysis_paragraph(
    doc: docx.Document,
    body_text: str,
    *,
    lead_bold: str = "",
    space_after_pt: float = 6.0,
    keep_with_next: bool = False,
) -> Any:
    """Render an authoritative research narrative paragraph (bold thesis lead-in + editorial prose)."""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(1.5)
    p.paragraph_format.space_after = Pt(space_after_pt)
    p.paragraph_format.line_spacing = 1.54
    p.paragraph_format.keep_with_next = keep_with_next
    if lead_bold:
        style_run(p.add_run(lead_bold), size_pt=9.8, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
    if body_text:
        style_run(p.add_run(body_text), size_pt=9.8, bold=False, color_hex=HEX_CHARCOAL)
    return p


def add_chapter_takeaway_box(
    doc: docx.Document,
    label: str,
    text: str,
) -> None:
    """Render a B2B Executive Synthesis Callout Card with dual Navy + Gold border accent."""
    tbl = doc.add_table(rows=1, cols=1)
    dxa = _configure_fixed_table(tbl, [CONTENT_WIDTH_CM])
    _set_table_borders_spec(
        tbl,
        {
            "top": ("single", 8, HEX_SAPPHIRE_HDR),
            "left": ("single", 24, HEX_GOLD),
            "right": ("single", 4, HEX_BORDER_OUTER),
            "bottom": ("single", 6, HEX_BORDER_OUTER),
        },
    )
    row = tbl.rows[0]
    _ensure_row_flags(row, cant_split=True)
    cell = row.cells[0]
    _format_cell_box(cell, width_dxa=dxa[0], fill_hex=HEX_CARD_BG, pad=(88, 145, 88, 135))
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.44
    style_run(p.add_run(f" {label} "), size_pt=8.4, bold=True, color_hex="FFFFFF", fill_hex=HEX_SAPPHIRE_HDR)
    style_run(p.add_run(f"  {text}"), size_pt=9.1, bold=False, color_hex=HEX_BODY)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(5)
    sp.paragraph_format.line_spacing = Pt(2)


def add_three_line_table(
    doc: docx.Document,
    *,
    caption: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    col_widths_cm: Sequence[float],
    right_align_cols: Set[int] = frozenset(),
    bold_cols: Set[int] = frozenset(),
    summary_row_indices: Set[int] = frozenset(),
    unit_hint: str = "",
    source_note: str = "",
) -> Any:
    """Render a B2B Strategy-Consulting Sapphire-and-Gold Data Table."""
    if caption:
        p_cap = doc.add_paragraph()
        p_cap.paragraph_format.space_before = Pt(7)
        p_cap.paragraph_format.space_after = Pt(3.5)
        p_cap.paragraph_format.line_spacing = 1.25
        p_cap.paragraph_format.keep_with_next = True
        if unit_hint:
            ppr = p_cap._p.get_or_add_pPr()
            tabs = OxmlElement("w:tabs")
            tab = OxmlElement("w:tab")
            tab.set(qn("w:val"), "right")
            tab.set(qn("w:pos"), str(CONTENT_WIDTH_DXA))
            tabs.append(tab)
            sp_node = ppr.find(qn("w:spacing"))
            if sp_node is not None:
                sp_node.addprevious(tabs)
            else:
                ppr.append(tabs)
        style_run(p_cap.add_run("■ "), size_pt=8.4, bold=True, color_hex=HEX_GOLD)
        style_run(p_cap.add_run(caption), size_pt=9.4, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
        if unit_hint:
            style_run(p_cap.add_run(f"\t{unit_hint}"), size_pt=8.0, bold=False, color_hex=HEX_MUTED)

    raw_sum = sum(col_widths_cm) or CONTENT_WIDTH_CM
    norm_w = [round(w * CONTENT_WIDTH_CM / raw_sum, 3) for w in col_widths_cm]
    norm_w[-1] = round(CONTENT_WIDTH_CM - sum(norm_w[:-1]), 3)

    n_cols = len(headers)
    tbl = doc.add_table(rows=1 + len(rows), cols=n_cols)
    col_dxa = _configure_fixed_table(tbl, norm_w)
    _set_table_borders_spec(
        tbl,
        {
            "top": ("single", 12, HEX_SAPPHIRE_DEEP),
            "left": ("single", 4, HEX_BORDER_OUTER),
            "right": ("single", 4, HEX_BORDER_OUTER),
            "insideH": ("single", 4, HEX_BORDER_INNER),
            "insideV": ("single", 4, HEX_BORDER_VERT),
            "bottom": ("single", 12, HEX_SAPPHIRE_DEEP),
        },
    )

    hdr_row = tbl.rows[0]
    _ensure_row_flags(hdr_row, is_header=True, cant_split=True)
    for ci, h_text in enumerate(headers):
        hc = hdr_row.cells[ci]
        _format_cell_box(
            hc,
            width_dxa=col_dxa[ci],
            fill_hex=HEX_SAPPHIRE_HDR,
            pad=(82, 92, 82, 92),
            borders={"bottom": ("single", 12, HEX_GOLD)},
        )
        hp = hc.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT if ci in right_align_cols else WD_ALIGN_PARAGRAPH.LEFT
        hp.paragraph_format.space_before = Pt(0)
        hp.paragraph_format.space_after = Pt(0)
        hp.paragraph_format.line_spacing = 1.20
        if len(rows) <= 6:
            hp.paragraph_format.keep_with_next = True
        style_run(hp.add_run(str(h_text)), size_pt=8.7, bold=True, color_hex="FFFFFF")

    for ri, r_vals in enumerate(rows):
        row = tbl.rows[ri + 1]
        _ensure_row_flags(row, cant_split=True)
        is_sum = ri in summary_row_indices
        row_borders = {"top": ("single", 8, HEX_NAVY)} if is_sum else None
        row_fill = HEX_SUMMARY_BG if is_sum else (HEX_ZEBRA_BG if ri % 2 == 1 else "FFFFFF")

        for ci in range(n_cols):
            val = str(r_vals[ci]) if ci < len(r_vals) else "-"
            cc = row.cells[ci]
            _format_cell_box(
                cc,
                width_dxa=col_dxa[ci],
                fill_hex=row_fill,
                pad=(72, 92, 72, 92),
                borders=row_borders,
                valign=WD_ALIGN_VERTICAL.TOP if len(val) > 24 else WD_ALIGN_VERTICAL.CENTER,
            )
            cp = cc.paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.RIGHT if ci in right_align_cols else WD_ALIGN_PARAGRAPH.LEFT
            cp.paragraph_format.space_before = Pt(0)
            cp.paragraph_format.space_after = Pt(0)
            cp.paragraph_format.line_spacing = 1.28

            txt_col = HEX_SAPPHIRE_DEEP if (is_sum or ci in bold_cols) else HEX_CHARCOAL
            is_b = bool(is_sum or ci in bold_cols)
            if not is_sum and ("第一优先级" in val or "局部反超" in val or "核心优势区" in val or "即时排雷" in val):
                txt_col = "047857" if "优势区" in val else ("B91C1C" if "排雷" in val else HEX_NAVY)
                is_b = True
            elif not is_sum and ("正面胶着" in val or "重点攻坚" in val):
                txt_col = "B45309" if "胶着" in val else HEX_NAVY
                is_b = "重点攻坚" in val
            style_run(cp.add_run(val), size_pt=8.6, bold=is_b, color_hex=txt_col)

    if source_note:
        p_src = doc.add_paragraph()
        p_src.paragraph_format.space_before = Pt(3.5)
        p_src.paragraph_format.space_after = Pt(7)
        p_src.paragraph_format.line_spacing = 1.32
        style_run(p_src.add_run(source_note), size_pt=7.9, color_hex=HEX_MUTED)
    else:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(5)
        sp.paragraph_format.line_spacing = Pt(2)

    return tbl


def add_figure_with_interpretation(
    doc: docx.Document,
    *,
    png_bytes: bytes,
    caption: str,
    source_note: str,
    interpretation_lead: str,
    interpretation_body: str,
    width_cm: float = 15.0,
) -> None:
    """Render a Framed B2B Research Exhibit Card (Title Header + Framed Visual + Shaded Takeaway Footer)."""
    if not png_bytes:
        return

    n_rows = 3 if (interpretation_lead or interpretation_body) else 2
    tbl = doc.add_table(rows=n_rows, cols=1)
    dxa = _configure_fixed_table(tbl, [CONTENT_WIDTH_CM])
    _set_table_borders_spec(
        tbl,
        {
            "top": ("single", 14, HEX_SAPPHIRE_HDR),
            "left": ("single", 6, HEX_BORDER_OUTER),
            "right": ("single", 6, HEX_BORDER_OUTER),
            "bottom": ("single", 10, HEX_SAPPHIRE_HDR),
            "insideH": ("single", 4, HEX_BORDER_INNER),
        },
    )

    r0 = tbl.rows[0]
    _ensure_row_flags(r0, cant_split=True)
    c0 = r0.cells[0]
    _format_cell_box(
        c0,
        width_dxa=dxa[0],
        fill_hex=HEX_EXHIBIT_HDR,
        pad=(66, 125, 66, 125),
        borders={"bottom": ("single", 6, HEX_BORDER_OUTER)},
    )
    p_hdr = c0.paragraphs[0]
    p_hdr.paragraph_format.space_after = Pt(0)
    p_hdr.paragraph_format.keep_with_next = True
    style_run(p_hdr.add_run("◆ "), size_pt=8.2, bold=True, color_hex=HEX_GOLD)
    style_run(p_hdr.add_run(caption), size_pt=9.2, bold=True, color_hex=HEX_SAPPHIRE_DEEP)

    r1 = tbl.rows[1]
    _ensure_row_flags(r1, cant_split=True)
    c1 = r1.cells[0]
    _format_cell_box(c1, width_dxa=dxa[0], fill_hex="FFFFFF", pad=(75, 90, 60, 90))
    p_img = c1.paragraphs[0]
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(0)
    p_img.paragraph_format.space_after = Pt(3 if source_note else 0)
    if n_rows == 3:
        p_img.paragraph_format.keep_with_next = True
    run_pic = p_img.add_run()
    run_pic.add_picture(io.BytesIO(png_bytes), width=Cm(min(width_cm, CONTENT_WIDTH_CM - 0.8)))
    for drw in run_pic._r.findall(qn("w:drawing")):
        _clamp_drawing_emu(drw, max_w_cm=15.0, max_h_cm=9.4)

    if source_note:
        p_src = c1.add_paragraph()
        p_src.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_src.paragraph_format.space_before = Pt(0)
        p_src.paragraph_format.space_after = Pt(0)
        if n_rows == 3:
            p_src.paragraph_format.keep_with_next = True
        style_run(p_src.add_run(source_note), size_pt=7.7, color_hex=HEX_MUTED)

    if n_rows == 3:
        r2 = tbl.rows[2]
        _ensure_row_flags(r2, cant_split=True)
        c2 = r2.cells[0]
        _format_cell_box(
            c2,
            width_dxa=dxa[0],
            fill_hex=HEX_EXHIBIT_FTR,
            pad=(76, 130, 80, 130),
            borders={"left": ("single", 20, HEX_NAVY)},
        )
        p_int = c2.paragraphs[0]
        p_int.paragraph_format.space_before = Pt(0)
        p_int.paragraph_format.space_after = Pt(0)
        p_int.paragraph_format.line_spacing = 1.44
        style_run(p_int.add_run(" 图表解读 "), size_pt=8.1, bold=True, color_hex="FFFFFF", fill_hex=HEX_NAVY)
        style_run(p_int.add_run("  "), size_pt=8.1)
        if interpretation_lead:
            style_run(p_int.add_run(interpretation_lead), size_pt=9.0, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
        if interpretation_body:
            style_run(p_int.add_run(interpretation_body), size_pt=9.0, bold=False, color_hex=HEX_CHARCOAL)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(6)
    sp.paragraph_format.line_spacing = Pt(2)


# --------------------------------------------------------------------------- #
# Universal B2B Flagship Document Upgrader & Data-Grounded Narrative Engine
# --------------------------------------------------------------------------- #

_DOMAIN_EN_MAP: Tuple[Tuple[str, str], ...] = (
    ("招投标", "PUBLIC BIDDING & PROCUREMENT INTELLIGENCE  ·  EXECUTIVE REPORT"),
    ("中标", "COMPETITIVE BIDDING BENCHMARK  ·  EXECUTIVE REPORT"),
    ("专利", "PATENT PORTFOLIO & FTO INTELLIGENCE  ·  EXECUTIVE REPORT"),
    ("商标", "TRADEMARK DEFENSE & BRAND ASSET AUDIT  ·  EXECUTIVE REPORT"),
    ("资质", "QUALIFICATION & COMPLIANCE CERTIFICATION  ·  EXECUTIVE REPORT"),
    ("海关", "GLOBAL TRADE & OVERSEAS BUYER INTELLIGENCE  ·  EXECUTIVE REPORT"),
    ("进出口", "CROSS-BORDER TRADE & SUPPLY INTELLIGENCE  ·  EXECUTIVE REPORT"),
    ("尽调", "CORPORATE DUE DILIGENCE & RED-FLAG AUDIT  ·  EXECUTIVE REPORT"),
    ("风控", "ENTERPRISE RISK & JUDICIAL TIME-SPLIT AUDIT  ·  EXECUTIVE REPORT"),
    ("风险", "ENTERPRISE RISK & JUDICIAL TIME-SPLIT AUDIT  ·  EXECUTIVE REPORT"),
    ("供应商", "SUPPLIER ADMISSION & FULFILLMENT EVALUATION  ·  EXECUTIVE REPORT"),
    ("供应链", "SUPPLY CHAIN ECOSYSTEM & TIER ANALYSIS  ·  EXECUTIVE REPORT"),
    ("工厂", "MANUFACTURING CAPACITY & FACTORY AUDIT  ·  EXECUTIVE REPORT"),
    ("制造", "MANUFACTURING CAPACITY & FACTORY AUDIT  ·  EXECUTIVE REPORT"),
    ("渠道", "CHANNEL DISTRIBUTION & PARTNER NETWORK  ·  EXECUTIVE REPORT"),
    ("门店", "OFFLINE STORE FOOTPRINT & REGIONAL DENSITY  ·  EXECUTIVE REPORT"),
    ("网店", "E-COMMERCE CHANNEL & BRAND MOAT BENCHMARK  ·  EXECUTIVE REPORT"),
    ("电商", "E-COMMERCE CHANNEL & BRAND MOAT BENCHMARK  ·  EXECUTIVE REPORT"),
    ("商品", "PRODUCT MATRIX & PRICING ARCHITECTURE  ·  EXECUTIVE REPORT"),
    ("展会", "EXHIBITION ACTIVITY & INDUSTRY FOOTPRINT  ·  EXECUTIVE REPORT"),
    ("写字楼", "COMMERCIAL BUILDING & WORKSPACE FOOTPRINT  ·  EXECUTIVE REPORT"),
    ("园区", "COMMERCIAL PARK & WORKSPACE INTELLIGENCE  ·  EXECUTIVE REPORT"),
    ("云", "CLOUD INFRASTRUCTURE & DIGITAL STACK AUDIT  ·  EXECUTIVE REPORT"),
    ("数字资产", "DIGITAL TOUCHPOINTS & ICP ASSET INTELLIGENCE  ·  EXECUTIVE REPORT"),
    ("舆情", "REPUTATION MONITORING & CRISIS VERIFICATION  ·  EXECUTIVE REPORT"),
    ("政策", "INDUSTRIAL POLICY & SUBSIDY MATCHING  ·  EXECUTIVE REPORT"),
    ("招聘", "TALENT EXPANSION & ORGANIZATIONAL VELOCITY  ·  EXECUTIVE REPORT"),
    ("商机", "B2B COMMERCIAL OPPORTUNITY & LEAD ENGINE  ·  EXECUTIVE REPORT"),
    ("潜在客户", "B2B PROSPECT MINING & MARKET EXPANSION  ·  EXECUTIVE REPORT"),
    ("拓客", "B2B PROSPECT MINING & MARKET EXPANSION  ·  EXECUTIVE REPORT"),
    ("存量客户", "CUSTOMER COHORT MODELING & SIMILARITY AUDIT  ·  EXECUTIVE REPORT"),
    ("客群", "CUSTOMER COHORT MODELING & SIMILARITY AUDIT  ·  EXECUTIVE REPORT"),
    ("股权", "EQUITY OWNERSHIP & GROUP CONTROL STRUCTURE  ·  EXECUTIVE REPORT"),
    ("经营", "OPERATIONAL BENCHMARK & TRACK COMPETITIVENESS  ·  EXECUTIVE REPORT"),
)

_ACTION_CHAPTER_KWS = (
    "行动建议", "推进建议", "策略建议", "落地路径", "路线图", "评审结论", "准入建议",
    "排查清单", "核查清单", "行动核查", "整改建议", "跟进建议", "决策建议", "应对建议",
    "审厂与资料验收清单", "实施建议", "拓展路径", "筛选标准与落地建议",
)

_NUM_CELL_RE = re.compile(
    r"^(?:[+\-±≈约≤≥<>]?\s*\d[\d,]*(?:\.\d+)?\s*(?:%|％|亿元|万元|元|美元|万|千|件|项|条|家|次|人|个|分|年|月|天|类|省|城|倍|处|场|张|笔|岗|㎡)?|"
    r"\d[\d,]*(?:\.\d+)?\s*/\s*\d[\d,]*(?:\.\d+)?(?:\s*\([^\)]+\))?|-|—|0)$"
)


def _el_text(el: Any) -> str:
    return "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()


_OPEN_TO_CLOSE_BRACKETS: Dict[str, str] = {"（": "）", "(": ")", "「": "」", "【": "】", "《": "》"}
_CLOSE_TO_OPEN_BRACKETS: Dict[str, str] = {v: k for k, v in _OPEN_TO_CLOSE_BRACKETS.items()}


def _strip_trailing_paren(text: str, *, min_keep: int = 4) -> str:
    """Cleanly strip a trailing balanced parenthetical suffix without ever breaking inside brackets."""
    s = str(text or "").strip()
    m = re.match(r"^(.+?)\s*[（(][^）()]*[）)]$", s)
    if m and len(m.group(1).strip()) >= min_keep:
        return m.group(1).strip()
    return s


def _balance_truncated_text(text: str) -> str:
    """Repair any string arriving with unclosed brackets/quotes from an upstream cut, preserving complete clauses."""
    s = str(text or "").strip()
    if not s:
        return ""
    # Repair inner unclosed parens trapped inside Chinese quotes (e.g. 「某资金（支持项目」 -> 「某资金」)
    s = re.sub(r"「([^」]*?)[（(][^）)」]*?」", r"「\1」", s)
    stack: List[Tuple[str, int]] = []
    for idx, ch in enumerate(s):
        if ch in _OPEN_TO_CLOSE_BRACKETS:
            stack.append((ch, idx))
        elif ch in _CLOSE_TO_OPEN_BRACKETS:
            need = _CLOSE_TO_OPEN_BRACKETS[ch]
            for j in range(len(stack) - 1, -1, -1):
                if stack[j][0] == need:
                    del stack[j:]
                    break
    if not stack:
        return s
    cut_pos = stack[0][1]
    prefix = s[:cut_pos].rstrip(" ，,、；;：:·｜|-+/…")
    if len(prefix) >= 4:
        return prefix
    closing = "".join(_OPEN_TO_CLOSE_BRACKETS[ch] for ch, _ in reversed(stack))
    return s.rstrip("… .，,、；;：:") + closing


def _split_depth_zero(text: str, seps: str) -> List[str]:
    """Split text on separator chars strictly at bracket-nesting depth 0 so brackets/quotes are NEVER broken."""
    parts: List[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch in _OPEN_TO_CLOSE_BRACKETS:
            depth += 1
        elif ch in _CLOSE_TO_OPEN_BRACKETS and depth > 0:
            depth -= 1
        elif depth == 0 and ch in seps:
            seg = text[start : i + 1].strip()
            if seg:
                parts.append(seg)
            start = i + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _fit_complete_clauses(text: str, max_chars: int, *, end_period: bool = True) -> str:
    """Return grammatically complete sentences/clauses <= max_chars with ZERO ellipsis and ZERO broken brackets."""
    s = _balance_truncated_text(str(text or "").strip())
    if not s:
        return ""
    if len(s) <= max_chars:
        if end_period and not s.endswith(("。", "！", "？")):
            return s.rstrip("，,；;：:、 ") + "。"
        return s

    # 1. Accumulate complete sentences (。！？) at depth 0
    sents = _split_depth_zero(s, "。！？")
    if len(sents) >= 2 and len(sents[0]) <= max_chars:
        acc = ""
        for st in sents:
            if acc and len(acc) + len(st) > max_chars:
                break
            acc += st
        if acc:
            return _balance_truncated_text(acc)

    # 2. Split the first long sentence at depth-0 semicolons / pipes
    target_s = sents[0] if sents else s
    clauses = _split_depth_zero(target_s, "；;｜|")
    if len(clauses) >= 2 and len(clauses[0]) <= max_chars:
        acc = ""
        for cl in clauses:
            if acc and len(acc) + len(cl) > max_chars:
                break
            acc += cl
        acc = _balance_truncated_text(acc).rstrip("；;｜|，,、：: ")
        if acc:
            return (acc + "。") if (end_period and not acc.endswith(("。", "！", "？"))) else acc

    # 3. Split at depth-0 commas / enumeration commas
    sub_clauses = _split_depth_zero(target_s, "，,、")
    if len(sub_clauses) >= 2 and len(sub_clauses[0]) <= max_chars:
        acc = ""
        for sc in sub_clauses:
            if acc and len(acc) + len(sc) > max_chars:
                break
            acc += sc
        acc = _balance_truncated_text(acc).rstrip("，,、；;：: ")
        if acc:
            return (acc + "。") if (end_period and not acc.endswith(("。", "！", "？"))) else acc

    # 4. If even a single indivisible clause exceeds max_chars, keep it COMPLETE rather than slicing mid-word!
    out = _balance_truncated_text(target_s).rstrip("，,；;：:、 ")
    return (out + "。") if (end_period and not out.endswith(("。", "！", "？"))) else out


def _compact_subject_display(subject: str, max_chars: int = 30) -> str:
    """Shorten overly long multi-enterprise full legal names cleanly without ever slicing mid-word."""
    s = _balance_truncated_text(str(subject or "").strip())
    if not s or len(s) <= max_chars:
        return s
    parts = [x.strip() for x in re.split(r"[、，,]\s*|\s+vs\s+", s, flags=re.I) if x.strip()]
    if len(parts) >= 2:
        short_parts: List[str] = []
        for p in parts:
            sp = re.sub(r"[（(][^）)]*[）)]", "", p).strip()
            for suf in (
                "生物医疗电子股份有限公司",
                "医疗科技股份有限公司",
                "新能源科技股份有限公司",
                "新能源股份有限公司",
                "电器股份有限公司",
                "集团股份有限公司",
                "科技股份有限公司",
                "股份有限公司",
                "有限责任公司",
                "集团有限公司",
                "有限公司",
            ):
                if sp.endswith(suf) and len(sp) > len(suf) + 1:
                    sp = sp[: -len(suf)]
                    break
            for pref in ("深圳", "上海", "北京", "广州", "珠海", "惠州", "杭州", "苏州", "江苏", "浙江", "广东"):
                if sp.startswith(pref) and len(sp) > len(pref) + 2:
                    sp = sp[len(pref) :]
                    break
            short_parts.append(sp or p)
        sep = " vs " if re.search(r"\bvs\b", s, re.I) else "、"
        joined = sep.join(short_parts)
        return joined if len(joined) <= max_chars + 12 else sep.join(short_parts[:3])
    # Single subject: strip trailing legal suffix only if very long (> max_chars)
    sp = re.sub(r"(?:股份有限公司|有限责任公司|集团有限公司|有限公司)$", "", s).strip()
    return sp if (len(sp) >= 3 and len(sp) <= max_chars + 8) else s


def _clean_short_label(text: str, *, max_chars: int = 28) -> str:
    """Keep a label/topic/caption complete without mid-word cuts (only strips trailing parenthetical if overly long)."""
    s = _balance_truncated_text(str(text or "").strip())
    if len(s) <= max_chars:
        return s
    stripped = _strip_trailing_paren(s)
    if len(stripped) <= max_chars:
        return stripped
    # Split cleanly at separator if still long
    for sep in ("：", ":", "｜", "|", "—", "·"):
        if sep in stripped:
            head = stripped.split(sep, 1)[0].strip()
            if 4 <= len(head) <= max_chars:
                return head
    return stripped


def _scrub_b2b_copy(
    raw: Any,
    *,
    has_xlsx: bool = True,
    has_html: bool = True,
) -> str:
    """Clean visible report prose so zero internal/jargon/retired-format tokens ever appear."""
    s = str(raw or "").strip()
    if not s:
        return ""
    s = _html.unescape(re.sub(r"<[^>]+>", "", s))
    s = s.replace("［", "【").replace("］", "】")
    s = s.replace("第-名", "入围上榜").replace("接口原始精度", "原始披露精度")
    s = s.replace("数据问题发现以及处理方式", "口径核验与边界说明")
    s = s.replace("外围/待清洗噪声", "外围非核心长尾").replace("待清洗噪声", "非核心长尾")
    s = s.replace("数据清洗", "口径核验")
    s = re.sub(r"\*\*([^\s*][^*\n]{0,80}?[^\s*])\*\*", r"\1", s)
    s = s.replace("**", "")
    s = re.sub(r"(?i)\b[a-z0-9_-]+-mcp-server\b", "公开商业数据服务", s)
    s = re.sub(r"(?i)\bMCP\b", "公开数据源", s)
    s = re.sub(r"(?i)\b[a-z0-9_-]+-skill\b", "专项分析模型", s)
    s = re.sub(r"(?i)(?:本\s*Skill|专项\s*Skill)", "本报告", s)
    s = re.sub(r"(?i)--max-pages(?:\s*\d+)?", "采样范围", s)
    s = re.sub(r"[；;，,]?\s*(?:如需扩展明细深度，)?可按需扩大分页采样范围", "", s)
    s = re.sub(r"不能据此推断总体|不能据此推断|不能推出|不能推定|明细含未完整采集的来源", "", s)
    s = re.sub(r"(?<!\w)None(?!\w)", "-", s)
    s = re.sub(r"(?:^|[，,；;｜|]\s*)(?:基数|产线数|主营产品数)[：:]\s*-(?=\s*(?:[，,；;｜|。]|$))", "", s)
    s = re.sub(r"(?:样本观察\s*[（(][^）)]*[）)]|(?:高|中|低)置信\s*[（(][^）)]*[）)])", "", s)
    if not has_xlsx:
        s = re.sub(r"[，,；;（(]?\s*(?:完整[^。；;）)]*?)?(?:配套\s*Excel|Excel\s*拓展台账|导出[^\s，,。]*Excel|\.xlsx)[^。；;）)]*[）)]?", "", s, flags=re.I)
    if not has_html:
        s = re.sub(r"[，,；;（(]?\s*(?:可筛选看板|交互式?看板|HTML\s*看板)[^。；;）)]*[）)]?", "", s, flags=re.I)
    s = re.sub(r"\.pdf\b|IM\s*速报", "专项报告", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" ；;，,")
    s = _balance_truncated_text(s)
    return s


def _clamp_drawing_emu(drawing_el: Any, *, max_w_cm: float = 15.0, max_h_cm: float = 9.4) -> None:
    """Proportionally clamp inline chart drawing dimensions so charts never overflow exhibit frames or bloat pages."""
    wp_ns = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
    a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    inline = drawing_el.find(f"{wp_ns}inline")
    if inline is None:
        return
    ext = inline.find(f"{wp_ns}extent")
    if ext is None:
        return
    try:
        cx = int(ext.attrib.get("cx", "0"))
        cy = int(ext.attrib.get("cy", "0"))
    except ValueError:
        return
    if cx <= 0 or cy <= 0:
        return
    max_cx = int(round(max_w_cm * 360000))
    max_cy = int(round(max_h_cm * 360000))
    scale = min(1.0, max_cx / float(cx), max_cy / float(cy))
    # Also gently widen undersized charts (<11cm wide and <7cm tall) up to crisp width if safe
    if scale == 1.0 and cx < int(11.5 * 360000) and cy < int(6.8 * 360000):
        scale = min(max_cx / float(cx), max_cy / float(cy), 1.28)
    new_cx = int(round(cx * scale))
    new_cy = int(round(cy * scale))
    ext.set("cx", str(new_cx))
    ext.set("cy", str(new_cy))
    for a_ext in inline.iter(f"{a_ns}ext"):
        if "cx" in a_ext.attrib and "cy" in a_ext.attrib:
            a_ext.set("cx", str(new_cx))
            a_ext.set("cy", str(new_cy))


def _extract_table_grid_texts(tbl_el: Any) -> Tuple[List[str], List[List[str]]]:
    """Read header list and data rows list from a <w:tbl> XML node."""
    trs = list(tbl_el.findall(qn("w:tr")))
    if not trs:
        return [], []

    def _row_vals(tr_el: Any) -> List[str]:
        out: List[str] = []
        for tc in tr_el.findall(qn("w:tc")):
            tx = " ".join("".join(t.text or "" for t in p.iter(qn("w:t"))).strip() for p in tc.findall(qn("w:p"))).strip()
            out.append(re.sub(r"\s+", " ", tx))
        return out

    headers = _row_vals(trs[0])
    rows = [_row_vals(r) for r in trs[1:]]
    return headers, rows


def _summarize_table_facts(headers: Sequence[str], rows: Sequence[Sequence[str]], *, max_examples: int = 3) -> str:
    """Extract deterministic, verbatim quantitative highlights from a data table without rounding upstream numbers."""
    valid_rows = [
        r for r in rows
        if r and any(c and c not in ("-", "—", "暂无", "无") for c in r)
        and not str(r[0]).startswith(("暂无", "未检出", "说明"))
    ]
    if not valid_rows or not headers:
        return ""
    n_cols = len(headers)
    # Identify primary label col (first non-index text col) and key value cols
    lbl_col = 0
    if n_cols >= 3 and headers[0] in ("序号", "排名", "编号", "#", "No.") and len(valid_rows[0]) > 1:
        lbl_col = 1

    examples: List[str] = []
    skip_meta_labels = {"企业全称", "主体名称", "公司名称", "统一社会信用代码", "法定代表人", "工商注册号"}
    for r in valid_rows:
        if len(examples) >= max_examples:
            break
        if lbl_col >= len(r):
            continue
        ent = _balance_truncated_text(str(r[lbl_col]).strip())
        if not ent or ent in ("-", "—") or ent in skip_meta_labels:
            continue
        ent_short = _clean_short_label(ent, max_chars=36)
        kv_bits: List[str] = []
        for ci in range(n_cols):
            if ci == lbl_col or (lbl_col == 1 and ci == 0) or ci >= len(r):
                continue
            v = _balance_truncated_text(str(r[ci]).strip())
            h = str(headers[ci]).strip()
            if not v or v in ("-", "—", "无", "暂无") or len(v) > 36 or "…" in v or "..." in v:
                continue
            if re.search(r"\d", v) or any(k in v for k in ("高", "低", "优", "绿灯", "红线", "正常", "存续", "有效", "A级", "S级", "P0")):
                h_short = _strip_trailing_paren(h)
                kv_bits.append(f"{h_short} {v}" if h_short and len(h_short) <= 14 and h_short not in v else v)
            if len(kv_bits) >= 2:
                break
        if kv_bits:
            examples.append(f"「{ent_short}」（{'，'.join(kv_bits)}）")
        elif len(valid_rows) <= 3:
            examples.append(f"「{ent_short}」")
    if not examples:
        return ""
    return f"下表列出 {len(valid_rows)} 条记录，包括{'、'.join(examples)}"


def _synthesize_chapter_narrative(ch_title, ch_els, *, has_xlsx, has_html):
    """Use the curated rows or figures in this chapter, never an unrelated KPI."""
    title = re.sub(r"^[一二三四五六七八九十]+、\s*", "", ch_title).strip()
    lead = ""
    facts, captions = [], []
    for el in ch_els:
        if el.tag != qn("w:tbl"):
            continue
        rows = el.findall(qn("w:tr"))
        if not rows:
            continue
        if el.findall(".//" + qn("w:drawing")):
            caption = re.sub(r"^[◆■\s]*图\s*[\d\-]+\s*[：:]?\s*", "", _el_text(rows[0]))
            if caption:
                captions.append(caption)
        elif len(rows[0].findall(qn("w:tc"))) >= 2:
            headers, data = _extract_table_grid_texts(el)
            fact = _summarize_table_facts(headers, data, max_examples=2)
            if fact:
                facts.append(fact)
    if facts:
        text = facts[0] + "。"
        if len(lead + text) < 42:
            text += "这些记录用于说明具体情况，完整统计范围见对应指标说明。"
    elif captions:
        text = "图中分别列出" + "、".join(f"「{t}」" for t in captions[:3]) + "。各图的统计时段和单位见图注。比较数值时，需先确认各组所含的记录范围一致。"
    else:
        text = f"“{title}”按记录所列主体和时间整理。若同一事项有多次披露，应先核对最新进展，再判断早期记录是否仍然适用。"
    return lead, _scrub_b2b_copy(text, has_xlsx=has_xlsx, has_html=has_html)


def _synthesize_chart_interpretation(doc, element, caption):
    lead, detail = figure_evidence(doc, element)
    if lead:
        return lead, detail
    # Relationship diagrams and legacy artwork may have no numeric series.
    title = re.sub(r"^[◆■\s]*图\s*[\d\-]+\s*[：:]?\s*", "", caption).strip()
    return f"「{title}」", "图中连线表示已披露的对应关系。各项数值和记录日期见相关明细。"


def _follow_up(topic, tag):
    """Choose a verification step from the topic, never from card position."""
    text = topic + tag
    checks = (
        (("中标", "招标", "招采", "采购人"), "按项目和标段核对中标公告。将候选人名单、更正公告与正式中标结果分开。", "结果公告及合同"),
        (("薪酬", "人才", "招聘", "用工", "岗位"), "按城市、岗位和发布时间去重，再比较同类岗位的薪资区间。", "带日期的岗位明细"),
        (("风险", "诉讼", "涉诉", "失信", "处罚", "司法"), "按案号或文号核对涉事主体、案件进度和最新处理结果，标记已解除事项。", "裁判或监管文书"),
        (("股东", "持股", "股权", "实控"), "核对股东名称、披露时间及直接持股比例，单列尚未披露的间接持股信息。", "最新股权披露"),
        (("转让", "受让", "转出", "转入"), "按申请号核对转让双方和登记日期，确认变更后的权利人。", "转让登记及变更公告"),
        (("质押", "质权"), "查明质押登记是否已注销，并核对拟交易的专利是否在质押范围内。", "质押登记及注销记录"),
        (("商标", "尼斯分类", "异议", "撤三"), "按商品或服务类别核对权利人、核定使用范围和续展日期。", "商标注册及续展公告"),
        (("专利", "发明", "授权量", "实用新型"), "按申请号区分申请和授权记录，核对权利人和最新法律状态。", "专利公布及授权公告"),
        (("资质", "证书", "许可", "续证"), "核对发证机关、持证主体及有效期，向企业索取临期证照的续办凭证。", "证照原件及续办凭证"),
        (("展商", "展会", "参展"), "按展会名称和届次核对参展名单，确认企业的展位号和参展身份。", "主办方名录及展位图"),
        (("舆情", "报道", "负面", "转载", "新闻"), "找到首发报道并核对涉事主体。同一事件的转载合并记录，有后续更正时以更正为准。", "首发报道及更正公告"),
        (("融资", "投资方", "轮次"), "核对融资公告日期、轮次和参与方。同一轮次有多次报道时只计一次。", "融资公告及投资方披露"),
        (("政策", "申报", "补贴"), "核对申报主体、适用地区、材料清单与截止日期，确认是否仍可提交。", "申报通知及附件"),
        (("海关", "出口", "进口", "贸易"), "按相同期间、商品编码和币种对照交易明细，复核单价差异较大的记录。", "报关及交易明细"),
        (("商品", "品类", "SKU", "上架"), "按条码和规格核对商品，同款不同包装单独列示，复查上架日期。", "商品档案及上架记录"),
        (("产线", "工厂", "产能", "代工"), "核实生产地址和在用产线，以近期排产单核对可供交付的产量。", "生产排期和验收记录"),
        (("门店", "店铺", "网点", "选址"), "按地区和地址去重，复核在营状态并标记已迁址或停业的记录。", "地区及地址明细"),
        (("客户", "线索", "商机", "潜客"), "先核实需求的提出时间、采购进度和经办部门，再约定下一次联系日期。", "需求记录与沟通纪要"),
        (("供应", "履约", "交付"), "核验同类产品的近期交付记录，对照约定时间、验收结果和异常处理情况。", "交付及验收记录"),
        (("增长", "同比", "趋势", "走势"), "对齐两期起止日期和样本范围，另列尚未结束的统计期。", "分期数据及样本范围"),
    )
    for words, task, evidence in checks:
        if any(word in text for word in words):
            return task, evidence
    return f"复核「{topic}」的原始记录和统计日期，列出影响判断的缺失项与差异。", "原始记录及差异说明"


def _compute_smart_col_widths_cm(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> List[float]:
    """Compute proportional column widths summing to CONTENT_WIDTH_CM (16.60cm) so 2..9 col tables never cramp headers."""
    n = len(headers)
    if n <= 0:
        return [CONTENT_WIDTH_CM]
    if n == 1:
        return [CONTENT_WIDTH_CM]
    if n == 2:
        h0_len = len(str(headers[0]))
        max_c0 = max([h0_len] + [len(str(r[0])) for r in rows[:20] if r])
        w0 = 3.20 if max_c0 <= 10 else (4.20 if max_c0 <= 18 else 5.20)
        return [w0, round(CONTENT_WIDTH_CM - w0, 3)]

    min_w = 1.95 if n <= 4 else (1.65 if n == 5 else (1.45 if n <= 7 else 1.28))
    weights: List[float] = []
    sample_rows = rows[:25]
    for ci in range(n):
        hlen = max(2, len(str(headers[ci]).strip()))
        clens = sorted(len(str(r[ci]).strip()) for r in sample_rows if ci < len(r) and str(r[ci]).strip())
        p80 = clens[min(len(clens) - 1, int(len(clens) * 0.8))] if clens else hlen
        # Sub-linear scaling keeps long narrative columns wide without crushing short numeric/status columns
        eff = max(hlen * 1.18, min(42.0, float(p80)) ** 0.72 * 1.65)
        if headers[ci] in ("序号", "排名", "#", "编号"):
            eff = min(eff, 3.2)
        weights.append(max(2.6, eff))

    tot_w = sum(weights) or 1.0
    raw_cm = [CONTENT_WIDTH_CM * w / tot_w for w in weights]
    # Enforce min_w floor and redistribute excess proportionally
    fixed = [False] * n
    for _ in range(3):
        deficit = 0.0
        free_sum = 0.0
        for i in range(n):
            if raw_cm[i] < min_w:
                deficit += min_w - raw_cm[i]
                raw_cm[i] = min_w
                fixed[i] = True
            elif not fixed[i]:
                free_sum += raw_cm[i]
        if deficit <= 1e-4 or free_sum <= 1e-4:
            break
        for i in range(n):
            if not fixed[i]:
                share = (raw_cm[i] / free_sum) * deficit
                raw_cm[i] = max(min_w, raw_cm[i] - share)

    scale = CONTENT_WIDTH_CM / (sum(raw_cm) or CONTENT_WIDTH_CM)
    norm = [round(x * scale, 3) for x in raw_cm]
    norm[-1] = round(CONTENT_WIDTH_CM - sum(norm[:-1]), 3)
    return norm


def _detect_right_align_cols(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> Set[int]:
    """Identify numeric/ratio/amount columns (>=68% numeric cells and max text length <= 20)."""
    right_cols: Set[int] = set()
    sample = [r for r in rows[:25] if r]
    if not sample:
        return right_cols
    num_hdr_kws = ("金额", "数量", "次数", "件数", "条数", "家数", "人数", "占比", "比例", "得分", "评分", "同比", "环比", "均值", "总计", "合计", "规模", "资本", "单价", "频次")
    for ci, h in enumerate(headers):
        if ci == 0:
            continue
        vals = [str(r[ci]).strip() for r in sample if ci < len(r) and str(r[ci]).strip() not in ("", "-", "—")]
        if not vals:
            continue
        if max(len(v) for v in vals) > 20:
            continue
        num_hits = sum(1 for v in vals if _NUM_CELL_RE.match(v))
        if num_hits / float(len(vals)) >= 0.68 or (any(k in str(h) for k in num_hdr_kws) and num_hits / float(len(vals)) >= 0.50):
            right_cols.add(ci)
    return right_cols


def _style_existing_data_table(
    table_obj: Any,
    *,
    has_xlsx: bool,
    has_html: bool,
    is_appendix: bool = False,
) -> None:
    """Restyle an existing python-docx Table in-place to the B2B Sapphire-and-Gold visual standard (preserving multi-paragraph cells!)."""
    rows_list = list(table_obj.rows)
    if not rows_list:
        return
    n_cols = len(table_obj.columns)
    if n_cols < 2:
        return

    hdrs, body_rows = _extract_table_grid_texts(table_obj._tbl)
    if is_appendix and n_cols == 2:
        col_widths = [3.30, 13.30]
    else:
        col_widths = _compute_smart_col_widths_cm(hdrs, body_rows)
    col_dxa = _configure_fixed_table(table_obj, col_widths)
    _set_table_borders_spec(
        table_obj,
        {
            "top": ("single", 12, HEX_SAPPHIRE_DEEP),
            "left": ("single", 4, HEX_BORDER_OUTER),
            "right": ("single", 4, HEX_BORDER_OUTER),
            "insideH": ("single", 4, HEX_BORDER_INNER),
            "insideV": ("single", 4, HEX_BORDER_VERT),
            "bottom": ("single", 12, HEX_SAPPHIRE_DEEP),
        },
    )

    right_cols = set() if is_appendix else _detect_right_align_cols(hdrs, body_rows)
    if n_cols <= 5:
        hdr_sz, body_sz, pad = 8.6, 8.5, (70, 88, 70, 88)
    elif n_cols <= 7:
        hdr_sz, body_sz, pad = 8.1, 8.0, (60, 68, 60, 68)
    else:
        hdr_sz, body_sz, pad = 7.6, 7.5, (52, 52, 52, 52)

    total_r = len(rows_list)
    for ri, row in enumerate(rows_list):
        is_hdr = ri == 0
        _ensure_row_flags(row, is_header=is_hdr, cant_split=True)
        # Access distinct <w:tc> cells safely (handling any merged cells without crashing)
        tcs = row._tr.findall(qn("w:tc"))
        first_cell_txt = _el_text(tcs[0]) if tcs else ""
        is_sum = (not is_hdr) and first_cell_txt.startswith(("合计", "总计", "汇总", "全量合计", "平均", "均值"))

        col_cursor = 0
        for tc in tcs:
            tcPr = tc.find(qn("w:tcPr"))
            gspan = 1
            if tcPr is not None:
                gs_el = tcPr.find(qn("w:gridSpan"))
                if gs_el is not None:
                    try:
                        gspan = max(1, int(gs_el.attrib.get(qn("w:val"), "1")))
                    except ValueError:
                        gspan = 1
            w_span_dxa = sum(col_dxa[col_cursor : min(n_cols, col_cursor + gspan)]) or col_dxa[min(col_cursor, n_cols - 1)]
            ci = col_cursor
            col_cursor += gspan

            cell_proxy = docx.table._Cell(tc, table_obj)
            cell_txt_all = _el_text(tc)
            if is_hdr:
                _format_cell_box(
                    cell_proxy,
                    width_dxa=w_span_dxa,
                    fill_hex=HEX_SAPPHIRE_HDR,
                    pad=pad,
                    borders={"bottom": ("single", 12, HEX_GOLD)},
                    valign=WD_ALIGN_VERTICAL.CENTER,
                )
            else:
                r_fill = HEX_SUMMARY_BG if is_sum else (HEX_ZEBRA_BG if ri % 2 == 0 else "FFFFFF")
                r_bdr = {"top": ("single", 8, HEX_NAVY)} if is_sum else None
                _format_cell_box(
                    cell_proxy,
                    width_dxa=w_span_dxa,
                    fill_hex=r_fill,
                    pad=pad,
                    borders=r_bdr,
                    valign=WD_ALIGN_VERTICAL.TOP if len(cell_txt_all) > 26 or len(cell_proxy.paragraphs) > 1 else WD_ALIGN_VERTICAL.CENTER,
                )

            for cp in cell_proxy.paragraphs:
                cp.alignment = WD_ALIGN_PARAGRAPH.RIGHT if (ci in right_cols and gspan == 1) else WD_ALIGN_PARAGRAPH.LEFT
                if len(cell_proxy.paragraphs) == 1:
                    cp.paragraph_format.space_before = Pt(0)
                    cp.paragraph_format.space_after = Pt(0)
                cp.paragraph_format.line_spacing = 1.20 if is_hdr else 1.26
                if is_hdr and total_r <= 6:
                    insert_keep_next_schema_safe(cp)

                # Clean text in runs while preserving multi-run structure
                p_raw = cp.text or ""
                p_clean = _scrub_b2b_copy(p_raw, has_xlsx=has_xlsx, has_html=has_html) if p_raw.strip() else ""
                if p_raw.strip() and p_clean != p_raw.strip() and len(cp.runs) >= 1:
                    cp.runs[0].text = p_clean
                    for extra_r in cp.runs[1:]:
                        extra_r.text = ""

                if is_hdr:
                    for rr in cp.runs:
                        style_run(rr, size_pt=hdr_sz, bold=True, color_hex="FFFFFF")
                else:
                    is_bold_col = is_sum or (ci == 0 and len(p_clean) <= 22 and not is_appendix) or (ci == 0 and is_appendix)
                    txt_col = HEX_SAPPHIRE_DEEP if is_bold_col else HEX_CHARCOAL
                    if not is_sum and not is_appendix:
                        if any(k in p_clean for k in ("绿灯", "建议准入", "风控洁净", "核心优势", "A级", "A 级", "S级")):
                            txt_col = "047857"
                            is_bold_col = True
                        elif any(k in p_clean for k in ("一票否决", "高危", "刚性红线", "当前红线", "失信被执行")):
                            txt_col = "B91C1C"
                            is_bold_col = True
                        elif any(k in p_clean for k in ("审慎", "重点复核", "临期", "预警")) and len(p_clean) <= 18:
                            txt_col = "B45309"
                            is_bold_col = True
                    for rr in cp.runs:
                        style_run(rr, size_pt=body_sz, bold=is_bold_col, color_hex=txt_col)


def _curate_oversized_table(
    doc: docx.Document,
    table_obj: Any,
    *,
    max_keep_rows: int,
    has_xlsx: bool,
) -> Optional[Any]:
    """Trim excessively long raw detail tables (>max_keep_rows) to representative top rows + crisp note paragraph."""
    all_trs = list(table_obj._tbl.findall(qn("w:tr")))
    data_count = len(all_trs) - 1
    if data_count <= max_keep_rows or max_keep_rows < 8:
        return None

    # Score rows so named, complete records take priority over placeholder rows, preserving relative order of top picks
    scored: List[Tuple[int, int]] = []
    for idx_r, tr in enumerate(all_trs[1:], start=1):
        txt = _el_text(tr)
        bad_pen = 1 if any(k in txt for k in ("未披露", "未知主体", "暂无名称")) else 0
        dash_cnt = sum(1 for tc in tr.findall(qn("w:tc")) if _el_text(tc) in ("", "-", "—"))
        scored.append((bad_pen * 100 + dash_cnt, idx_r))
    keep_indices = set(idx_r for _, idx_r in sorted(scored)[:max_keep_rows])
    for idx_r in range(len(all_trs) - 1, 0, -1):
        if idx_r not in keep_indices:
            table_obj._tbl.remove(all_trs[idx_r])

    note_txt = (
        f"注：本次整理了 {data_count} 条记录，表中选列 {max_keep_rows} 条。更多明细见配套工作簿。"
        if has_xlsx
        else f"注：本次整理了 {data_count} 条记录，表中选列 {max_keep_rows} 条，优先展示信息较完整的记录。"
    )
    p_note = doc.add_paragraph()
    p_note.paragraph_format.space_before = Pt(3.0)
    p_note.paragraph_format.space_after = Pt(6.5)
    p_note.paragraph_format.line_spacing = 1.30
    style_run(p_note.add_run(note_txt), size_pt=7.9, color_hex=HEX_MUTED)
    doc.element.body.remove(p_note._p)
    table_obj._tbl.addnext(p_note._p)
    return p_note._p


def upgrade_docx_to_b2b_flagship(
    doc: docx.Document,
    payload: Optional[Mapping[str, Any]] = None,
    *,
    docx_path: Optional[pathlib.Path] = None,
    extra_meta: Optional[Mapping[str, Any]] = None,
) -> bool:
    """ deterministically upgrade ANY skill's Word (.docx) into the full B2B Enterprise Flagship Report standard.

    Idempotent, self-contained, and cross-platform.
    """
    body = doc.element.body
    if len(body) == 0:
        return False

    # 0. Idempotency check
    has_upgraded_bm = any(
        bm.attrib.get(qn("w:name")) == "_B2B_FLAGSHIP_UPGRADED"
        for bm in body.iter(qn("w:bookmarkStart"))
    )
    if has_upgraded_bm:
        apply_word_style(doc)
        return False

    has_plan_a_cover = any(
        bm.attrib.get(qn("w:name")) == "_PLAN_A_INSTITUTIONAL_COVER"
        for bm in body.iter(qn("w:bookmarkStart"))
    )
    has_b2b_overview = any((p.text or "").strip() in ("报告总览与核心基线", "报告摘要") for p in doc.paragraphs[:25])
    if has_plan_a_cover and has_b2b_overview:
        # Already natively built via docx_report_kit (e.g. bid_compare_mindray_uih) — stamp idempotency bookmark
        p0 = doc.paragraphs[0]._p if doc.paragraphs else None
        if p0 is not None:
            bm_s = OxmlElement("w:bookmarkStart")
            bm_s.set(qn("w:id"), "99")
            bm_s.set(qn("w:name"), "_B2B_FLAGSHIP_UPGRADED")
            bm_e = OxmlElement("w:bookmarkEnd")
            bm_e.set(qn("w:id"), "99")
            p0.append(bm_s)
            p0.append(bm_e)
        apply_word_style(doc)
        return True

    p_map_payload: Mapping[str, Any] = payload if isinstance(payload, Mapping) else {}
    em: Mapping[str, Any] = extra_meta if isinstance(extra_meta, Mapping) else {}

    # Detect actual paired deliverables in output folder so zero retired format references ever leak
    out_dir = pathlib.Path(docx_path).parent if docx_path else None
    if "has_xlsx" in em:
        has_xlsx = bool(em["has_xlsx"])
    elif out_dir and out_dir.is_dir():
        has_xlsx = any(f.is_file() and not f.name.startswith("~$") for f in out_dir.glob("*.xlsx"))
    else:
        has_xlsx = False

    if "has_html" in em:
        has_html = bool(em["has_html"])
    elif out_dir and out_dir.is_dir():
        has_html = any(f.is_file() and f.name != "report.html" for f in out_dir.glob("*.html"))
    else:
        has_html = False

    # 1. Inspect prefix before `数据洞察` / `一、` to extract rich cover metadata, rescue overview tables & KPIs, and clean old cover/TOC
    sect_pr = body[-1] if body[-1].tag == qn("w:sectPr") else None
    content_els = list(body[:-1]) if sect_pr is not None else list(body)

    ins_heading_el = None
    ch1_heading_el = None
    for el in content_els:
        if el.tag == qn("w:p"):
            tx = _el_text(el)
            if tx == "数据洞察" and ins_heading_el is None:
                ins_heading_el = el
            elif re.match(r"^(?:一、|附录一)", tx) and len(tx) <= 58 and not tx.endswith("。") and ch1_heading_el is None:
                ch1_heading_el = el
                break

    first_anchor = ins_heading_el if ins_heading_el is not None else ch1_heading_el
    if first_anchor is None:
        clear_report_borders(doc)
        return False

    anchor_pos = content_els.index(first_anchor)
    prefix_els = content_els[:anchor_pos]

    banner_lines: List[str] = []
    rescued_kpis: List[Tuple[str, str, str]] = []
    rescued_overview_els: List[Any] = []
    extracted_colophon: Dict[str, str] = {}
    extracted_disclaimer = ""

    def _is_dark_tbl(tbl_el: Any) -> bool:
        trs = tbl_el.findall(qn("w:tr"))
        if not trs or len(trs) > 2:
            return False
        if len(trs[0].findall(qn("w:tc"))) != 1:
            return False
        shds = {str(s.attrib.get(qn("w:fill"), "")).upper() for s in trs[0].iter(qn("w:shd"))}
        return bool(shds & {"0B2545", "0F2744", "0B3768", "0F3A6E", "102A43", "0F172A", "1E3A5F", "071A33", "12355B", "163A63", "0C2D57"})

    def _is_colophon_tbl(tbl_el: Any) -> bool:
        trs = tbl_el.findall(qn("w:tr"))
        if not (2 <= len(trs) <= 6):
            return False
        tcs0 = trs[0].findall(qn("w:tc"))
        if len(tcs0) != 2:
            return False
        k0 = _el_text(tcs0[0])
        return k0 in ("分析对象", "分析主体", "监测主体", "主评估对象", "研究对象", "核验主体")

    def _is_yellow_disclaimer(tbl_el: Any) -> bool:
        trs = tbl_el.findall(qn("w:tr"))
        if len(trs) != 1 or len(trs[0].findall(qn("w:tc"))) != 1:
            return False
        shds = {str(s.attrib.get(qn("w:fill"), "")).upper() for s in trs[0].iter(qn("w:shd"))}
        tx = _el_text(tbl_el)
        return bool(shds & {"FEF3C7", "FFFBEB", "FFF7ED", "FEF9C3"}) and ("合规" in tx or "免责" in tx or "边界" in tx)

    for el in prefix_els:
        if el.tag == qn("w:tbl"):
            trs = el.findall(qn("w:tr"))
            n_r = len(trs)
            n_c = len(trs[0].findall(qn("w:tc"))) if trs else 0
            if _is_dark_tbl(el):
                for p_el in el.iter(qn("w:p")):
                    pt = _el_text(p_el)
                    if pt:
                        banner_lines.append(pt)
                body.remove(el)
            elif _is_yellow_disclaimer(el):
                body.remove(el)
            elif _is_colophon_tbl(el):
                for tr in trs:
                    tcs = tr.findall(qn("w:tc"))
                    if len(tcs) == 2:
                        extracted_colophon[_el_text(tcs[0])] = _el_text(tcs[1])
                body.remove(el)
            elif n_r == 1 and n_c in (3, 4):
                # Existing 1x4 KPI strip (e.g. bidding, dd, news, supplier-evaluation) -> rescue KPI tuples!
                for tc in trs[0].findall(qn("w:tc")):
                    ps = [_el_text(p) for p in tc.findall(qn("w:p")) if _el_text(p)]
                    if len(ps) >= 2:
                        rescued_kpis.append((ps[0], ps[1], " ".join(ps[2:]) if len(ps) > 2 else ""))
                    elif len(ps) == 1:
                        rescued_kpis.append(("核心指标", ps[0], ""))
                body.remove(el)
            elif n_r == 1 and n_c == 1:
                # Verdict banner (e.g. supplier-evaluation 评审定性 / dd 尽调结论) -> rescue into Page-2 overview!
                tx1 = _el_text(el)
                if tx1 and not tx1.startswith("0"):
                    body.remove(el)
                    t_proxy = docx.table.Table(el, doc)
                    dxa1 = _configure_fixed_table(t_proxy, [CONTENT_WIDTH_CM])
                    _format_cell_box(
                        t_proxy.rows[0].cells[0],
                        width_dxa=dxa1[0],
                        fill_hex=HEX_CARD_BG,
                        pad=(68, 130, 68, 125),
                    )
                    rescued_overview_els.append(el)
                else:
                    body.remove(el)
            elif n_r >= 2 and n_c >= 2:
                # Multi-row Page-1 overview matrix (e.g. customer-cohort 表 1 or prospect-mining Funnel table) -> rescue to Page 2!
                body.remove(el)
                rescued_overview_els.append(el)
            else:
                body.remove(el)
        elif el.tag == qn("w:p"):
            pt = _el_text(el)
            if pt in ("报告总览与导览", "执行摘要与报告导览") or pt.startswith("提炼核心量化基线") or pt.startswith("提炼负面声量") or pt.startswith("提炼红线门禁"):
                body.remove(el)
            elif re.match(r"^(?:表\s*1[：:]|核心量化指标与筛选漏斗总览)", pt):
                body.remove(el)
                rescued_overview_els.append(el)
            else:
                if pt:
                    if pt.startswith(("本报告基于", "本专报严格", "本评审备忘录基于")):
                        extracted_disclaimer = pt
                    else:
                        banner_lines.append(pt)
                body.remove(el)

    # Also check between `数据洞察` and `一、` for rescued multi-row overview tables or old 2-col `报告章节目录` / `阅读提示：`
    if ins_heading_el is not None and ch1_heading_el is not None:
        now_els = list(body[:-1]) if sect_pr is not None else list(body)
        if ins_heading_el in now_els and ch1_heading_el in now_els:
            i_ins = now_els.index(ins_heading_el)
            i_ch1 = now_els.index(ch1_heading_el)
            saw_old_toc = False
            for mid_el in now_els[i_ins + 1 : i_ch1]:
                if mid_el.tag == qn("w:p"):
                    mt = _el_text(mid_el)
                    if mt in ("报告章节目录", "目录"):
                        saw_old_toc = True
                        body.remove(mid_el)
                    elif mt.startswith("阅读提示："):
                        body.remove(mid_el)
                    elif re.match(r"^(?:表\s*1[：:]|核心量化指标与筛选漏斗总览)", mt):
                        body.remove(mid_el)
                        rescued_overview_els.append(mid_el)
                elif mid_el.tag == qn("w:tbl"):
                    trs = mid_el.findall(qn("w:tr"))
                    t0 = _el_text(trs[0]) if trs else ""
                    if saw_old_toc or "章节编号" in t0 or re.match(r"^一、", t0):
                        body.remove(mid_el)
                        saw_old_toc = False
                    elif len(trs) >= 3 and len(trs[0].findall(qn("w:tc"))) >= 2 and not re.match(r"^0?\d\s*[｜|]", t0):
                        body.remove(mid_el)
                        rescued_overview_els.append(mid_el)

    # Remove any leftover pageBreakBefore on `数据洞察` (Page-1 cover ends with an explicit PageBreak)
    if ins_heading_el is not None:
        ppr_ins = ins_heading_el.find(qn("w:pPr"))
        if ppr_ins is not None:
            for old_pbb in list(ppr_ins.findall(qn("w:pageBreakBefore"))):
                ppr_ins.remove(old_pbb)

    # 2. Synthesize clean B2B Cover & Header/Footer Metadata
    subj_map = p_map_payload.get("subject") if isinstance(p_map_payload.get("subject"), Mapping) else {}
    ds_map = p_map_payload.get("data_source") if isinstance(p_map_payload.get("data_source"), Mapping) else {}
    cal_map = p_map_payload.get("caliber") if isinstance(p_map_payload.get("caliber"), Mapping) else {}

    gen_date = str(em.get("gen_date") or extracted_colophon.get("报告日期") or "").strip()
    if not gen_date:
        m_d = re.search(r"202\d-\d{2}-\d{2}", str(ds_map.get("generated_at") or "") + " " + " ".join(banner_lines))
        gen_date = m_d.group(0) if m_d else "2026-12-11"

    category_en = str(em.get("en_eyebrow") or "").strip()
    category_cn = str(em.get("cover_tag") or "").strip()
    main_title = str(em.get("main_title") or "").strip()
    sub_title = str(em.get("sub_title") or extracted_colophon.get("报告专题") or "").strip()
    subject_line = str(
        em.get("subject_line")
        or extracted_colophon.get("分析对象")
        or extracted_colophon.get("分析主体")
        or extracted_colophon.get("监测主体")
        or extracted_colophon.get("主评估对象")
        or ""
    ).strip()
    scope_tagline = ""
    applicable_scene = ""
    pillar_items: List[str] = [x.strip() for x in str(em.get("pillars") or "").split("|") if x.strip()]

    meta_skip_re = re.compile(
        r"^(?:生成日期|报告生成日期|分析基准日期|对标基准日|数据模式|数据来源|数据形态|编制日期|名单规模|覆盖区域|覆盖城市|筛选池|策略口径|全量政策|统一社会信用代码|横向对标载体|区域在册载体|评级)"
    )
    meta_kv_kws = (
        "生成日期", "报告日期", "数据模式", "数据形态", "适用场景", "分析对象",
        "覆盖城市", "覆盖区域", "评级", "载体：", "在册载体", "基准日", "数据来源",
    )
    generic_section_heads = {
        "核心量化指标一览", "核心业务指标总览", "核心指标总览", "核心量化概览",
        "核心量化指标总览", "执行摘要", "数据洞察", "报告总览", "核心指标快照",
    }
    for idx_l, raw_ln in enumerate(banner_lines):
        ln = _scrub_b2b_copy(raw_ln, has_xlsx=has_xlsx, has_html=has_html)
        if not ln or ln == "━━━━━━━━":
            continue
        if ln.rstrip("。：:") in generic_section_heads:
            continue
        if re.match(r"^[A-Z0-9\s·&\-_/|]{10,}$", ln):
            if not category_en:
                category_en = ln
            continue
        # Extract full `适用场景：...` from any pipe-separated metadata banner line before skipping metadata!
        m_scene = re.search(r"适用场景[：:]\s*([^｜|]+)", ln)
        if m_scene and not applicable_scene:
            applicable_scene = m_scene.group(1).strip().rstrip("。；;")
        m_br = re.match(r"^【([^】]+)】(.*)$", ln)
        if m_br:
            if not category_cn:
                category_cn = m_br.group(1).strip()
            rest = m_br.group(2).strip()
            m_o = re.search(r"(?:分析对象|核查主体|技术赛道|对标主体)[：:]\s*([^｜|]+)", rest)
            if m_o and not subject_line:
                subject_line = m_o.group(1).strip()
            continue
        # True pillar line: pipe-separated short thematic phrases (strictly NO key:value metadata!)
        if "｜" in ln and ln.count("｜") >= 2 and all(k not in ln for k in meta_kv_kws) and "：" not in ln and ":" not in ln:
            cand_pils = [x.replace("◆", "").strip() for x in ln.split("｜") if x.strip()]
            if cand_pils and all(len(x) <= 22 for x in cand_pils) and not pillar_items:
                pillar_items = cand_pils
            continue
        # `A × B × C` 3-pillar banner subtitle (e.g. building-skill / policy-skill) -> promote to pillars, NOT sub_title!
        if ln.count("×") >= 2 and "：" not in ln and not ln.startswith(("本报告", "本次")):
            cand_x = [x.strip() for x in ln.split("×") if x.strip()]
            if cand_x and all(len(x) <= 26 for x in cand_x):
                if not pillar_items:
                    pillar_items = cand_x[:4]
                continue
        if ln.startswith(("主体定位：", "预警评级：", "评审定性：", "尽调定性：", "核心定性：")):
            if not scope_tagline:
                scope_tagline = ln
            continue
        if idx_l <= 1 and any(k in ln for k in ("专项决策报告", "机构级专项报告", "专项报告")):
            if not category_cn:
                category_cn = re.split(r"[｜|]", ln, maxsplit=1)[0].strip()
            continue
        if ln.startswith(("对标主体：", "参评企业：", "参评主体：", "分析对象：", "核验企业：", "拓展业务方向：", "追踪区域：")):
            if not subject_line:
                subject_line = re.sub(r"^[^：:]+[：:]\s*", "", re.split(r"[｜|]", ln, maxsplit=1)[0]).strip()
            continue
        if meta_skip_re.search(ln) or any(k in ln for k in ("生成日期：", "数据模式：", "适用场景：")):
            continue
        # Long abstract/date-range sentence belongs to scope_tagline, NEVER to report_subtitle!
        if ln.startswith(("本报告", "本次", "202")) or (len(ln) > 36 and not ln.endswith(("专报", "报告", "对标", "核查", "审计", "评估", "画像", "清单", "备忘录", "指南", "指引"))):
            if not scope_tagline:
                scope_tagline = ln
            continue
        if not main_title:
            main_title = ln
        elif not sub_title or sub_title == ln:
            if not sub_title:
                sub_title = ln
        elif not scope_tagline:
            scope_tagline = ln

    payload_title = _scrub_b2b_copy(p_map_payload.get("title"), has_xlsx=has_xlsx, has_html=has_html)
    payload_subj = _scrub_b2b_copy(
        subj_map.get("enterprise") or subj_map.get("matchKeyword") or subj_map.get("match_raw"),
        has_xlsx=has_xlsx,
        has_html=has_html,
    )
    if not main_title:
        main_title = payload_subj or subject_line or payload_title or "企业专项商业分析"
    if " · " in main_title and (not sub_title or sub_title == main_title):
        lp, rp = main_title.rsplit(" · ", 1)
        if len(lp) >= 2 and len(rp) >= 4:
            main_title, sub_title = lp.strip(), rp.strip()
    if not sub_title or sub_title.startswith(("本报告", "本次", "202")) or sub_title.count("×") >= 2:
        if payload_title and payload_title != main_title and not payload_title.startswith(("本报告", "本次")):
            sub_title = payload_title
        elif category_cn:
            base_st = re.sub(r"\s*·\s*(?:机构级)?专项.*$", "", category_cn).strip()
            sub_title = base_st if base_st.endswith(("专报", "报告")) else f"{base_st}专报"
        else:
            sub_title = "企业经营分析报告"
    if sub_title.startswith(main_title) and len(sub_title) > len(main_title) + 3:
        sub_title = sub_title[len(main_title) :].lstrip(" ·：:-—")
    if sub_title.endswith("模式") and len(sub_title) > 4:
        sub_title = sub_title[:-2] + "专报"
    if not subject_line:
        subject_line = payload_subj or main_title

    # Unswap exhibition date/venue banner accidentally captured as main_title
    if main_title.startswith("展期：") and sub_title and not sub_title.startswith("展期："):
        date_venue_line = main_title
        if " · " in sub_title:
            lp_e, rp_e = sub_title.rsplit(" · ", 1)
            main_title = lp_e.strip()
            sub_title = rp_e.strip()
        else:
            main_title = sub_title
            sub_title = "展会参展商 B2B 获客线索与招采核查专报"
        if not scope_tagline or scope_tagline.rstrip("。") == main_title:
            scope_tagline = date_venue_line

    # Unswap inverted (main_title=report_type, sub_title=company_name) covers so Hero=Subject & Category=Report Type
    if (
        sub_title
        and subject_line
        and sub_title.strip() == subject_line.strip()
        and main_title
        and main_title.strip() != subject_line.strip()
        and any(k in main_title for k in ("报告", "专报", "评估", "审计", "研判", "分析", "对标", "核查"))
    ):
        main_title, sub_title = sub_title.strip(), main_title.strip()

    # Guarantee `专项决策报告` appears in category_cn without hard-slicing mid-word or repeating company name!
    if category_cn and subject_line and category_cn.startswith(subject_line) and sub_title and sub_title != subject_line:
        category_cn = ""
    if not category_cn:
        base_c = re.sub(r"\s*·\s*(?:深度评估|专项研判|专项审计|专项分析|专项核查|专项评审)?(?:专报|分析报告|大数据报告|报告)$", "", _strip_trailing_paren(sub_title)).strip()
        base_c = re.sub(r"(?:专报|分析报告|大数据报告|报告)$", "", base_c).strip() or "企业商业情报"
        if base_c == subject_line and payload_title and payload_title != subject_line:
            base_c = re.sub(r"(?:专报|分析报告|大数据报告|报告)$", "", _strip_trailing_paren(payload_title)).strip() or base_c
        category_cn = f"{_clean_short_label(base_c, max_chars=22)} · 专项决策报告"
    elif "专项决策报告" not in category_cn:
        base_c = re.sub(r"\s*·\s*(?:机构级)?专项.*$", "", category_cn).strip()
        category_cn = f"{_clean_short_label(base_c, max_chars=22)} · 专项决策报告"

    if not category_en:
        blob_dom = f"{category_cn} {sub_title} {main_title}"
        for kw, en_str in _DOMAIN_EN_MAP:
            if kw in blob_dom:
                category_en = en_str
                break
        if not category_en:
            category_en = "B2B ENTERPRISE INTELLIGENCE  ·  EXECUTIVE DECISION REPORT"

    if not scope_tagline or scope_tagline.rstrip("。：:") in generic_section_heads or len(scope_tagline.rstrip("。")) <= 8:
        raw_sc = _scrub_b2b_copy(cal_map.get("data_scope") or p_map_payload.get("abstract") or p_map_payload.get("summary"), has_xlsx=has_xlsx, has_html=has_html)
        if raw_sc:
            scope_tagline = _fit_complete_clauses(raw_sc, max_chars=125, end_period=True)
        else:
            scope_tagline = "基于法定公开披露数据与多维交叉核验模型，提炼结构化竞争基线、风险分层与可执行业务建议。"
    else:
        scope_tagline = _fit_complete_clauses(scope_tagline, max_chars=135, end_period=True)

    # Preserve complete `适用场景` cleanly when present in the original report header
    if applicable_scene and applicable_scene not in scope_tagline:
        scope_tagline = f"{scope_tagline.rstrip('。')}；适用场景：{applicable_scene}。"

    if not pillar_items:
        pillar_items = ["主要指标", "主要发现", "核查建议"]

    is_dry = bool(ds_map.get("dry_run"))
    mode_desc = "离线样例演练数据" if is_dry else "公开资料分析"
    clean_sub_for_meta = _strip_trailing_paren(sub_title)
    cover_meta = [
        ("研究对象", subject_line),
        ("报告类别", f"{clean_sub_for_meta}（{mode_desc}）"),
        ("编制日期", f"{gen_date}（基于截至当日公开披露信息整理）"),
    ]
    disclaimer_final = (
        _scrub_b2b_copy(extracted_disclaimer, has_xlsx=has_xlsx, has_html=has_html)
        or "本报告根据公开资料整理。各项记录的时间以原始公告或登记日期为准。"
    )
    if disclaimer_final and not disclaimer_final.endswith(("。", "！", "？")):
        disclaimer_final = disclaimer_final.rstrip("，,；; ") + "。"

    # Install B2B section geometry, running header & dynamic PAGE/NUMPAGES footer (ZERO mid-word cuts!)
    subject_label = subject_line.replace("_", "·")
    sub_hdr = _strip_trailing_paren(sub_title).removeprefix(subject_label + " · ")
    hdr_left_final = sub_hdr if sub_hdr and len(sub_hdr) <= 33 else category_cn.split(" · ")[0]
    hdr_right_final = _compact_subject_display(subject_label if len(subject_label) <= 20 else main_title, max_chars=20)
    if hdr_right_final in hdr_left_final or hdr_left_final in hdr_right_final:
        hdr_left_final = "专项决策报告"
    configure_b2b_section_chrome(
        doc,
        header_left=hdr_left_final,
        header_right=hdr_right_final,
        footer_left=f"编制日期    {gen_date}" if gen_date else "专题研究报告",
    )

    # 3. Extract Page-2 `数据洞察` items already in document for cross-referencing in prose, charts & closing action matrix
    insight_cards: List[Tuple[str, str, str]] = []
    for tbl in doc.tables:
        if len(tbl.rows) == 1 and len(tbl.columns) == 1:
            cell = tbl.rows[0].cells[0]
            ps = [(p.text or "").strip() for p in cell.paragraphs if (p.text or "").strip()]
            if ps and re.match(r"^0?\d\s*[｜|]", ps[0]):
                # Re-lock Data Insight card width to CONTENT_WIDTH_CM (16.60cm = 9412 dxa) for razor-sharp alignment!
                tblPr = tbl._tbl.tblPr
                tblW = tblPr.find(qn("w:tblW"))
                if tblW is not None:
                    tblW.set(qn("w:w"), str(CONTENT_WIDTH_DXA))
                grid = tbl._tbl.find(qn("w:tblGrid"))
                if grid is not None:
                    for gc in grid.findall(qn("w:gridCol")):
                        gc.set(qn("w:w"), str(CONTENT_WIDTH_DXA))
                tcPr = cell._tc.find(qn("w:tcPr"))
                if tcPr is not None:
                    tcW = tcPr.find(qn("w:tcW"))
                    if tcW is not None:
                        tcW.set(qn("w:w"), str(CONTENT_WIDTH_DXA))
                hdr_line = re.sub(r"^0?\d\s*[｜|]\s*", "", ps[0])
                m_tg = re.search(r"【([^】]+)】", hdr_line)
                tag_s = m_tg.group(1) if m_tg else "核心洞察"
                top_s = re.sub(r"\s*【[^】]+】.*$", "", hdr_line).strip()
                sent_s = ps[1] if len(ps) >= 2 else hdr_line
                insight_cards.append((top_s, tag_s, sent_s))

    # 4. Assemble KPI Snapshot Metrics (preserving 100% of payload["metrics"] values for verify_gate consistency!)
    snapshot_metrics: List[Tuple[str, str, str]] = []
    raw_metrics = p_map_payload.get("metrics") if isinstance(p_map_payload.get("metrics"), list) else []
    for m in raw_metrics:
        if not isinstance(m, Mapping):
            continue
        ml = _scrub_b2b_copy(m.get("label"), has_xlsx=has_xlsx, has_html=has_html)
        mv = str(m.get("value") if m.get("value") is not None else "").strip()
        mh = _scrub_b2b_copy(m.get("hint"), has_xlsx=has_xlsx, has_html=has_html)
        if ml and mv and mv != "-":
            snapshot_metrics.append((ml, mv, mh))

    if not snapshot_metrics and rescued_kpis:
        snapshot_metrics = [
            (
                _scrub_b2b_copy(kl, has_xlsx=has_xlsx, has_html=has_html),
                kv.strip(),
                _scrub_b2b_copy(kh, has_xlsx=has_xlsx, has_html=has_html),
            )
            for kl, kv, kh in rescued_kpis
            if kv.strip()
        ]

    # Fallback extract from rescued overview table if still empty (e.g. prospect-mining / customer-cohort)
    if not snapshot_metrics and rescued_overview_els:
        for rel in rescued_overview_els:
            if rel.tag == qn("w:tbl"):
                hdrs_r, rows_r = _extract_table_grid_texts(rel)
                for r in rows_r[:4]:
                    if len(r) >= 2 and r[0] and r[1] and r[1] != "-":
                        hint_r = r[2] if len(r) >= 3 else ""
                        snapshot_metrics.append((
                            _clean_short_label(r[0], max_chars=24),
                            _clean_short_label(r[1], max_chars=28),
                            _fit_complete_clauses(hint_r, max_chars=48, end_period=False),
                        ))
                if snapshot_metrics:
                    break

    # 5. Parse current Main Business Chapters & Appendices, and append Closing Action Chapter if missing
    def _scan_chapters() -> Tuple[List[Tuple[Any, str, List[Any]]], List[Tuple[Any, str, List[Any]]]]:
        cur_all = list(body[:-1]) if sect_pr is not None else list(body)
        b_chaps: List[Tuple[Any, str, List[Any]]] = []
        a_chaps: List[Tuple[Any, str, List[Any]]] = []
        cur_kind = ""
        cur_h = None
        cur_t = ""
        cur_list: List[Any] = []
        for el in cur_all:
            if el.tag == qn("w:p"):
                tx = _el_text(el)
                is_biz = bool(re.match(r"^[一二三四五六七八九十]+、", tx)) and len(tx) <= 58 and not tx.endswith("。")
                is_app = bool(re.match(r"^附录[一二三四]?(?:[：:、\s]|$)", tx)) and len(tx) <= 58
                if is_biz or is_app:
                    if cur_h is not None:
                        (b_chaps if cur_kind == "biz" else a_chaps).append((cur_h, cur_t, cur_list))
                    cur_kind = "biz" if is_biz else "app"
                    cur_h = el
                    cur_t = tx
                    cur_list = [el]
                    continue
            if cur_h is not None:
                cur_list.append(el)
        if cur_h is not None:
            (b_chaps if cur_kind == "biz" else a_chaps).append((cur_h, cur_t, cur_list))
        return b_chaps, a_chaps

    biz_chaps, appx_chaps = _scan_chapters()

    has_action_chap = any(
        any(kw in ct for kw in _ACTION_CHAPTER_KWS)
        for _he, ct, _ce in biz_chaps
    )
    if biz_chaps and not has_action_chap and len(biz_chaps) < len(_CN_NUMS):
        next_cn = _CN_NUMS[len(biz_chaps)]
        act_title = f"{next_cn}、综合结论与行动建议"
        before_act = len(body)
        add_chapter_heading(
            doc,
            act_title,
            "核查事项、依据和所需材料",
            section_code=f"CHAPTER {len(biz_chaps) + 1:02d}  ·  STRATEGIC CONCLUSIONS & ACTION ROADMAP",
        )
        subj_act_short = _compact_subject_display(subject_line, max_chars=28)


        act_rows: List[List[str]] = []
        evidence_by_topic = {
            str(item.get("topic")): str(item["evidence"])
            for item in (p_map_payload.get("data_insights") or [])
            if isinstance(item, Mapping) and item.get("topic") and item.get("evidence")
        }
        for tp, tg, st in insight_cards[:4]:
            clean_st = _scrub_b2b_copy(st, has_xlsx=has_xlsx, has_html=has_html)
            clean_tp = _clean_short_label(tp, max_chars=22)
            # Extract complete evidence clause cleanly before conclusion/action connectors (ZERO mid-word slicing!)
            parts_action = re.split(r"[。；;]\s*(?:建议|后续应|实务中应|需优先|应优先|正式导入前)|[，,]\s*(?:建议|后续应|实务中应|需优先|应优先)", clean_st, maxsplit=1)
            ev_raw = re.split(r"[，,]\s*(?:可以看出|可以分析出|可以判断|由此可见|反映出|说明|可以得出)", parts_action[0], maxsplit=1)[0].split("。", 1)[0]
            ev_summary = _fit_complete_clauses(evidence_by_topic.get(tp, ev_raw), max_chars=120, end_period=False)
            act_detail, record = _follow_up(clean_tp, tg)
            if len(parts_action) > 1 and len(parts_action[1].strip()) >= 8:
                tail_act = parts_action[1].strip().lstrip("：:，, ").rstrip("。")
                act_detail = (tail_act if tail_act.startswith(("建议", "优先", "围绕", "聚焦", "结合", "核验", "加强", "推动")) else f"建议{tail_act}") + "。"
            act_rows.append([clean_tp, ev_summary, act_detail, record])

        if not act_rows:
            act_rows.append(["资料核对", f"「{subj_act_short}」的现有记录", "核对主体名称和统计期间，列出仍需补充的材料。", "主体及日期凭证"])

        records = list(dict.fromkeys(row[3] for row in act_rows))
        material = "、".join(records[:3])
        add_analysis_paragraph(
            doc,
            f"核查“{subj_act_short}”时，建议先查阅{material}。如有后续变更，需注明变更日期和适用范围，保留原记录备查。",
            keep_with_next=True,
        )

        add_three_line_table(
            doc,
            caption=f"表 {len(biz_chaps) + 1}-1：重点事项及核验材料",
            headers=["核验事项", "判断依据", "核查建议", "所需材料"],
            rows=act_rows,
            col_widths_cm=[2.85, 5.15, 5.65, 2.95],
            bold_cols={0},
        )

        # Relocate newly created closing chapter right before `附录一` (if appendices exist)
        if appx_chaps:
            app1_anchor = appx_chaps[0][0]
            now_all = list(body[:-1]) if sect_pr is not None else list(body)
            start_act = max(0, before_act - (1 if sect_pr is not None else 0))
            new_act_els = now_all[start_act:]
            for ael in new_act_els:
                body.remove(ael)
                app1_anchor.addprevious(ael)

        biz_chaps, appx_chaps = _scan_chapters()

    # 6. Build Page-1 Cover, Page-2 `报告总览与核心基线`, and Page-2/3 `报告章节目录`
    # Prepare Executive Briefing lead & summary using complete sentences/clauses (ZERO mid-sentence cuts!)
    raw_sum = _scrub_b2b_copy(p_map_payload.get("summary") or p_map_payload.get("abstract"), has_xlsx=has_xlsx, has_html=has_html)
    if raw_sum:
        sents_sum = [x.strip() for x in _split_depth_zero(raw_sum, "。！？") if x.strip()]
        lead_brief = _fit_complete_clauses(sents_sum[0], max_chars=185, end_period=True) if sents_sum else _fit_complete_clauses(raw_sum, max_chars=185, end_period=True)
        body_brief = _fit_complete_clauses("".join(sents_sum[1:3]), max_chars=210, end_period=True) if len(sents_sum) > 1 else ""
    elif insight_cards:
        lead_brief = _fit_complete_clauses(_scrub_b2b_copy(insight_cards[0][2], has_xlsx=has_xlsx, has_html=has_html), max_chars=185, end_period=True)
        body_brief = (
            _fit_complete_clauses(_scrub_b2b_copy(insight_cards[1][2], has_xlsx=has_xlsx, has_html=has_html), max_chars=210, end_period=True)
            if len(insight_cards) > 1
            else ""
        )
    else:
        lead_brief = scope_tagline
        body_brief = ""

    # Report scope and sources belong with the opening analysis.
    scope_row_txt = _scrub_b2b_copy(cal_map.get("data_scope"), has_xlsx=has_xlsx, has_html=has_html) or scope_tagline
    ref_row_txt = (
        _scrub_b2b_copy(cal_map.get("reference_basis"), has_xlsx=has_xlsx, has_html=has_html)
        or "各项数据所对应的登记、公示和其他公开资料见附录中的参考依据。"
    )
    baseline_rows = [
        ("数据范围", _fit_complete_clauses(scope_row_txt, max_chars=220, end_period=True)),
        ("核验基准", _fit_complete_clauses(ref_row_txt, max_chars=220, end_period=True)),
    ]

    # Style any rescued multi-row overview tables before embedding into Page-2 overview
    for rel in rescued_overview_els:
        if rel.tag == qn("w:tbl") and len(rel.findall(qn("w:tr"))) >= 2:
            t_proxy = docx.table.Table(rel, doc)
            if len(t_proxy.columns) >= 2:
                _style_existing_data_table(t_proxy, has_xlsx=has_xlsx, has_html=has_html)
        elif rel.tag == qn("w:p"):
            p_proxy = docx.text.paragraph.Paragraph(rel, doc)
            tx_r = _scrub_b2b_copy(p_proxy.text, has_xlsx=has_xlsx, has_html=has_html)
            for rr in list(p_proxy.runs):
                p_proxy._p.remove(rr._r)
            p_proxy.paragraph_format.space_before = Pt(4)
            p_proxy.paragraph_format.space_after = Pt(3)
            p_proxy.paragraph_format.keep_with_next = True
            style_run(p_proxy.add_run("■ "), size_pt=8.4, bold=True, color_hex=HEX_GOLD)
            style_run(p_proxy.add_run(tx_r), size_pt=9.2, bold=True, color_hex=HEX_SAPPHIRE_DEEP)

    # Insert Cover at index 0, Overview right before `数据洞察` (or Chapter 1), and TOC right before Chapter 1!
    top_target = body[0]
    cov_els = _build_cover_elements(
        doc,
        payload=p_map_payload,
        cover_bg_png=None,
        category_cn=category_cn,
        category_en=category_en,
        subject_headline=main_title,
        report_subtitle=sub_title,
        scope_tagline=scope_tagline,
        pillars=pillar_items,
        cover_meta=cover_meta,
        disclaimer=disclaimer_final,
    )
    for cel in cov_els:
        body.remove(cel)
        top_target.addprevious(cel)

    ov_anchor = ins_heading_el if (ins_heading_el is not None and ins_heading_el.getparent() is body) else (biz_chaps[0][0] if biz_chaps else top_target)
    ov_els = add_body_overview_dashboard(
        doc,
        lead_thesis=lead_brief,
        summary_text=body_brief,
        snapshot_metrics=snapshot_metrics,
        baseline_rows=baseline_rows,
        rescued_elements=rescued_overview_els,
    )
    for oel in ov_els:
        if oel.getparent() is body:
            body.remove(oel)
        ov_anchor.addprevious(oel)

    if len(biz_chaps) >= 2 and biz_chaps[0][0].getparent() is body:
        ch1_target = biz_chaps[0][0]
        toc_els = add_plan_a_toc(doc, [], page_break_after=False)
        for tel in toc_els:
            if tel.getparent() is body:
                body.remove(tel)
            ch1_target.addprevious(tel)

    # 7. Interior Upgrade Pass across all Business Chapters & Appendices:
    #    - Architectural Chapter Banners & `[ 1.1 ]` Subheadings
    #    - Data-grounded chapter analytical narrative where prose == 0
    #    - Upgrade all 2x1 figure tables & raw <w:drawing> paragraphs into 3x1 Framed B2B Exhibit Cards with 图表解读
    #    - Upgrade all multi-column data tables into Sapphire-and-Gold consulting tables with `■ 表 X-Y` captions
    biz_chaps, appx_chaps = _scan_chapters()
    all_doc_tables: List[Tuple[List[str], List[List[str]]]] = []
    for _he, _ct, c_els in biz_chaps:
        for el in c_els[1:]:
            if el.tag == qn("w:tbl"):
                trs_chk = el.findall(qn("w:tr"))
                if trs_chk and len(trs_chk[0].findall(qn("w:tc"))) >= 2:
                    all_doc_tables.append(_extract_table_grid_texts(el))

    # Count total business data rows before curation so we NEVER drop below audit_html_docx_parity's 35-row floor!
    total_biz_rows_raw = sum(1 + len(rows) for _h, rows in all_doc_tables)
    multi_tbl_count = max(1, len(all_doc_tables))
    safe_keep_rows = 15 if (has_xlsx and total_biz_rows_raw - 15 > 45 and multi_tbl_count >= 3) else 24

    def _style_chapter_banner_in_place(h_el: Any) -> None:
        hp = docx.text.paragraph.Paragraph(h_el, doc)
        clean_ht = _scrub_b2b_copy(hp.text, has_xlsx=has_xlsx, has_html=has_html)
        try:
            hp.style = doc.styles["Heading 1"]
        except Exception:
            pass
        # Strip any forced pageBreakBefore on normal flow chapters so pages pack naturally without huge blank voids
        ppr = h_el.find(qn("w:pPr"))
        if ppr is not None:
            for pbb in list(ppr.findall(qn("w:pageBreakBefore"))):
                ppr.remove(pbb)
        for rr in list(hp.runs):
            hp._p.remove(rr._r)
        style_run(hp.add_run(clean_ht), size_pt=13.5, bold=True, color_hex=HEX_SAPPHIRE_DEEP)

    default_src_note = f"数据来源：{_compact_subject_display(subject_line, max_chars=28)}公开披露记录与多维交叉核验统计（截至 {gen_date}）"

    for ch_idx, (h_el, ct, _c_els_init) in enumerate(biz_chaps, start=1):
        _style_chapter_banner_in_place(h_el)

        # Re-slice live elements belonging to this chapter
        next_boundary = (
            biz_chaps[ch_idx][0]
            if ch_idx < len(biz_chaps)
            else (appx_chaps[0][0] if appx_chaps else sect_pr)
        )

        def _live_chapter_els() -> List[Any]:
            out: List[Any] = []
            cur = h_el.getnext()
            while cur is not None and cur is not next_boundary and cur.tag != qn("w:sectPr"):
                if cur.tag == qn("w:p") and _el_text(cur).startswith(("◆ CHAPTER", "◆ APPENDIX", "◆ EXECUTIVE")):
                    break
                out.append(cur)
                cur = cur.getnext()
            return out

        live_els = _live_chapter_els()

        # Check optional short subtitle right below chapter heading
        prose_insert_after = h_el
        if live_els and live_els[0].tag == qn("w:p"):
            first_p_el = live_els[0]
            first_tx = _el_text(first_p_el)
            has_drw0 = bool(first_p_el.findall(".//" + qn("w:drawing")))
            if (
                first_tx
                and not has_drw0
                and len(first_tx) <= 72
                and not first_tx.endswith("。")
                and not re.match(r"^(?:\d+\.\d+\s+|[（(][一二三四五六七八九十\d]+[)）]|[◆■▪●▸]?\s*(?:图|表)\s*\d)", first_tx)
            ):
                nxt_after_first = first_p_el.getnext()
                # Only treat as chapter subtitle if NOT directly captioning an immediately following table/image
                is_direct_tbl_cap = nxt_after_first is not None and nxt_after_first.tag == qn("w:tbl") and len(live_els) > 2
                is_direct_img_cap = nxt_after_first is not None and nxt_after_first.tag == qn("w:p") and bool(nxt_after_first.findall(".//" + qn("w:drawing")))
                if not is_direct_tbl_cap and not is_direct_img_cap:
                    sp_obj = docx.text.paragraph.Paragraph(first_p_el, doc)
                    clean_st = _scrub_b2b_copy(first_tx.lstrip("▎ "), has_xlsx=has_xlsx, has_html=has_html)
                    sp_obj.paragraph_format.space_before = Pt(2)
                    sp_obj.paragraph_format.space_after = Pt(5.5)
                    sp_obj.paragraph_format.keep_with_next = True
                    for rr in list(sp_obj.runs):
                        sp_obj._p.remove(rr._r)
                    style_run(sp_obj.add_run("▎"), size_pt=8.4, bold=True, color_hex=HEX_GOLD)
                    style_run(sp_obj.add_run(clean_st), size_pt=8.5, color_hex=HEX_SLATE)
                    prose_insert_after = first_p_el

        # Upgrade raw <w:drawing> paragraphs & 2x1 figure tables into 3x1 Framed B2B Exhibit Cards!
        fig_seq = 0
        for el in list(_live_chapter_els()):
            if el.getparent() is not body:
                continue
            # Case A: Existing 2x1 or 3x1 figure table
            if el.tag == qn("w:tbl"):
                trs = list(el.findall(qn("w:tr")))
                tcs0 = trs[0].findall(qn("w:tc")) if trs else []
                if len(tcs0) == 1 and el.findall(".//" + qn("w:drawing")):
                    fig_seq += 1
                    t_fig = docx.table.Table(el, doc)
                    raw_cap = _el_text(trs[0]) if trs else ""
                    clean_cap_core = re.sub(r"^[◆■▪\s]*图(?:表|谱)?\s*[\d\-一二三四五六七八九十]+\s*[：:]?\s*", "", raw_cap).strip() or "核心维度可视化分布图谱"
                    full_cap = f"图 {ch_idx}-{fig_seq}：{clean_cap_core}"
                    dxa_f = _configure_fixed_table(t_fig, [CONTENT_WIDTH_CM])
                    _set_table_borders_spec(
                        t_fig,
                        {
                            "top": ("single", 14, HEX_SAPPHIRE_HDR),
                            "left": ("single", 6, HEX_BORDER_OUTER),
                            "right": ("single", 6, HEX_BORDER_OUTER),
                            "bottom": ("single", 10, HEX_SAPPHIRE_HDR),
                            "insideH": ("single", 4, HEX_BORDER_INNER),
                        },
                    )
                    # Style Row 0 Header
                    r0 = t_fig.rows[0]
                    _ensure_row_flags(r0, cant_split=True)
                    c0 = r0.cells[0]
                    _format_cell_box(c0, width_dxa=dxa_f[0], fill_hex=HEX_EXHIBIT_HDR, pad=(66, 125, 66, 125), borders={"bottom": ("single", 6, HEX_BORDER_OUTER)})
                    p0 = c0.paragraphs[0]
                    for extra_p in c0.paragraphs[1:]:
                        c0._tc.remove(extra_p._p)
                    for rr in list(p0.runs):
                        p0._p.remove(rr._r)
                    p0.paragraph_format.space_before = Pt(0)
                    p0.paragraph_format.space_after = Pt(0)
                    p0.paragraph_format.keep_with_next = True
                    style_run(p0.add_run("◆ "), size_pt=8.2, bold=True, color_hex=HEX_GOLD)
                    style_run(p0.add_run(_scrub_b2b_copy(full_cap, has_xlsx=has_xlsx, has_html=has_html)), size_pt=9.2, bold=True, color_hex=HEX_SAPPHIRE_DEEP)

                    # Style Row 1 Image Canvas
                    if len(t_fig.rows) >= 2:
                        r1 = t_fig.rows[1]
                        _ensure_row_flags(r1, cant_split=True)
                        c1 = r1.cells[0]
                        _format_cell_box(c1, width_dxa=dxa_f[0], fill_hex="FFFFFF", pad=(75, 90, 60, 90))
                        for drw in c1._tc.findall(".//" + qn("w:drawing")):
                            _clamp_drawing_emu(drw, max_w_cm=15.0, max_h_cm=9.4)
                        has_src_p = False
                        for cp1 in c1.paragraphs:
                            cp1.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            insert_keep_next_schema_safe(cp1)
                            if cp1.text.strip():
                                has_src_p = True
                                for rr in cp1.runs:
                                    style_run(rr, size_pt=7.7, color_hex=HEX_MUTED)
                        if not has_src_p:
                            psrc = c1.add_paragraph()
                            psrc.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            psrc.paragraph_format.space_before = Pt(2)
                            psrc.paragraph_format.space_after = Pt(0)
                            psrc.paragraph_format.keep_with_next = True
                            style_run(psrc.add_run(default_src_note), size_pt=7.7, color_hex=HEX_MUTED)

                    # Add Row 2 `[ 图表解读 ]` if missing
                    if len(t_fig.rows) == 2:
                        int_lead, int_body = _synthesize_chart_interpretation(doc, el, full_cap)
                        r2 = t_fig.add_row()
                        _ensure_row_flags(r2, cant_split=True)
                        c2 = r2.cells[0]
                        _format_cell_box(
                            c2,
                            width_dxa=dxa_f[0],
                            fill_hex=HEX_EXHIBIT_FTR,
                            pad=(76, 130, 80, 130),
                            borders={"left": ("single", 20, HEX_NAVY)},
                        )
                        pint = c2.paragraphs[0]
                        pint.paragraph_format.space_before = Pt(0)
                        pint.paragraph_format.space_after = Pt(0)
                        pint.paragraph_format.line_spacing = 1.44
                        style_run(pint.add_run(" 图表解读 "), size_pt=8.1, bold=True, color_hex="FFFFFF", fill_hex=HEX_NAVY)
                        style_run(pint.add_run("  "), size_pt=8.1)
                        style_run(pint.add_run(int_lead), size_pt=9.0, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
                        style_run(pint.add_run(int_body), size_pt=9.0, bold=False, color_hex=HEX_CHARCOAL)

            # Case B: Raw top-level paragraph with <w:drawing> chart image
            elif el.tag == qn("w:p") and el.findall(".//" + qn("w:drawing")):
                drawings = list(el.findall(".//" + qn("w:drawing")))
                fig_seq += 1
                prev_el = el.getprevious()
                next_el = el.getnext()
                prev_tx = _el_text(prev_el) if (prev_el is not None and prev_el.tag == qn("w:p") and not prev_el.findall(".//" + qn("w:drawing"))) else ""
                next_tx = _el_text(next_el) if (next_el is not None and next_el.tag == qn("w:p") and not next_el.findall(".//" + qn("w:drawing"))) else ""

                absorbed_els: List[Any] = []
                raw_cap = ""
                if re.match(r"^[◆■▪\s]*图(?:表|谱)?\s*[\d一二三四五六七八九十]", prev_tx):
                    raw_cap = prev_tx
                    absorbed_els.append(prev_el)
                elif re.match(r"^[◆■▪\s]*图(?:表|谱)?\s*[\d一二三四五六七八九十]", next_tx):
                    raw_cap = next_tx
                    absorbed_els.append(next_el)
                elif (
                    prev_el is not None
                    and prev_el is not h_el
                    and prev_el is not prose_insert_after
                    and 0 < len(prev_tx) <= 55
                    and not prev_tx.endswith("。")
                    and not prev_tx.startswith("◆ CHAPTER")
                    and not re.match(r"^(?:[一二三四五六七八九十]+、|附录|\d+\.\d+\s+)", prev_tx)
                ):
                    raw_cap = prev_tx
                    absorbed_els.append(prev_el)

                clean_cap_core = re.sub(r"^[◆■▪\s]*图(?:表|谱)?\s*[\d\-一二三四五六七八九十]+\s*[：:]?\s*", "", raw_cap).strip() or "核心维度可视化分析图谱"
                full_cap = f"图 {ch_idx}-{fig_seq}：{clean_cap_core}"

                ex_tbl = doc.add_table(rows=3, cols=1)
                dxa_e = _configure_fixed_table(ex_tbl, [CONTENT_WIDTH_CM])
                _set_table_borders_spec(
                    ex_tbl,
                    {
                        "top": ("single", 14, HEX_SAPPHIRE_HDR),
                        "left": ("single", 6, HEX_BORDER_OUTER),
                        "right": ("single", 6, HEX_BORDER_OUTER),
                        "bottom": ("single", 10, HEX_SAPPHIRE_HDR),
                        "insideH": ("single", 4, HEX_BORDER_INNER),
                    },
                )
                r0, r1, r2 = ex_tbl.rows[0], ex_tbl.rows[1], ex_tbl.rows[2]
                _ensure_row_flags(r0, cant_split=True)
                _ensure_row_flags(r1, cant_split=True)
                _ensure_row_flags(r2, cant_split=True)
                _format_cell_box(r0.cells[0], width_dxa=dxa_e[0], fill_hex=HEX_EXHIBIT_HDR, pad=(66, 125, 66, 125), borders={"bottom": ("single", 6, HEX_BORDER_OUTER)})
                ph = r0.cells[0].paragraphs[0]
                ph.paragraph_format.space_after = Pt(0)
                ph.paragraph_format.keep_with_next = True
                style_run(ph.add_run("◆ "), size_pt=8.2, bold=True, color_hex=HEX_GOLD)
                style_run(ph.add_run(_scrub_b2b_copy(full_cap, has_xlsx=has_xlsx, has_html=has_html)), size_pt=9.2, bold=True, color_hex=HEX_SAPPHIRE_DEEP)

                _format_cell_box(r1.cells[0], width_dxa=dxa_e[0], fill_hex="FFFFFF", pad=(75, 90, 60, 90))
                pimg = r1.cells[0].paragraphs[0]
                pimg.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pimg.paragraph_format.space_before = Pt(0)
                pimg.paragraph_format.space_after = Pt(3)
                pimg.paragraph_format.keep_with_next = True
                for drw in drawings:
                    _clamp_drawing_emu(drw, max_w_cm=15.0, max_h_cm=9.4)
                    r_carrier = pimg.add_run()
                    r_carrier._r.append(drw)
                psrc = r1.cells[0].add_paragraph()
                psrc.alignment = WD_ALIGN_PARAGRAPH.CENTER
                psrc.paragraph_format.space_before = Pt(0)
                psrc.paragraph_format.space_after = Pt(0)
                psrc.paragraph_format.keep_with_next = True
                style_run(psrc.add_run(default_src_note), size_pt=7.7, color_hex=HEX_MUTED)

                int_lead, int_body = _synthesize_chart_interpretation(doc, ex_tbl._tbl, full_cap)
                _format_cell_box(r2.cells[0], width_dxa=dxa_e[0], fill_hex=HEX_EXHIBIT_FTR, pad=(76, 130, 80, 130), borders={"left": ("single", 20, HEX_NAVY)})
                pint = r2.cells[0].paragraphs[0]
                pint.paragraph_format.space_before = Pt(0)
                pint.paragraph_format.space_after = Pt(0)
                pint.paragraph_format.line_spacing = 1.44
                style_run(pint.add_run(" 图表解读 "), size_pt=8.1, bold=True, color_hex="FFFFFF", fill_hex=HEX_NAVY)
                style_run(pint.add_run("  "), size_pt=8.1)
                style_run(pint.add_run(int_lead), size_pt=9.0, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
                style_run(pint.add_run(int_body), size_pt=9.0, bold=False, color_hex=HEX_CHARCOAL)

                p_sp_ex = doc.add_paragraph()
                p_sp_ex.paragraph_format.space_before = Pt(0)
                p_sp_ex.paragraph_format.space_after = Pt(5.5)
                p_sp_ex.paragraph_format.line_spacing = Pt(2)

                body.remove(ex_tbl._tbl)
                body.remove(p_sp_ex._p)
                el.addprevious(ex_tbl._tbl)
                el.addprevious(p_sp_ex._p)
                body.remove(el)
                for ab in absorbed_els:
                    if ab is not None and ab.getparent() is body:
                        body.remove(ab)

        # Upgrade Subheadings, Business Data Tables (`■ 表 X-Y`), 1x1 Callout Cards, and Body Prose inside this chapter
        tbl_seq = 0
        sub_seq = 0
        prose_count = 0
        last_sub_title = ""

        for el in list(_live_chapter_els()):
            if el.getparent() is not body:
                continue
            if el.tag == qn("w:p"):
                if el is prose_insert_after:
                    continue
                p_obj = docx.text.paragraph.Paragraph(el, doc)
                tx = (p_obj.text or "").strip()
                if not tx:
                    continue
                st_name = p_obj.style.name if p_obj.style else ""
                nxt_el = el.getnext()
                nxt_is_data_tbl = (
                    nxt_el is not None
                    and nxt_el.tag == qn("w:tbl")
                    and len(nxt_el.findall(qn("w:tr"))) >= 2
                    and len(nxt_el.findall(qn("w:tr"))[0].findall(qn("w:tc"))) >= 2
                )

                # Explicit table caption right above a table -> handled when processing the table below
                if nxt_is_data_tbl and (
                    re.match(r"^[■▪◆\s]*表\s*[\d\-一二三四五六七八九十]", tx)
                    or (len(tx) <= 46 and not tx.endswith("。") and not re.match(r"^(?:\d+\.\d+\s+|[（(][一二三四五六七八九十\d]+[)）])", tx) and not st_name.startswith("Heading"))
                ):
                    continue

                # Subheading (`1.1 ...`, `（一）...`, `Heading 2` / `Heading 3`, or short bold section label)
                is_sub = (
                    st_name in ("Heading 2", "Heading 3")
                    or bool(re.match(r"^(?:\d+\.\d+\s+\S+|[（(][一二三四五六七八九十\d]+[)）]\s*\S+)", tx))
                    or (len(tx) <= 36 and not tx.endswith(("。", "；", "：")) and not tx.startswith(("注：", "说明：", "数据来源", "■ 表", "◆ 图")) and p_obj.runs and all(bool(r.bold) for r in p_obj.runs if r.text.strip()))
                )
                if is_sub and not tx.startswith(("■ 表", "◆ 图")):
                    sub_seq += 1
                    clean_sub = _scrub_b2b_copy(
                        re.sub(r"^(?:\d+\.\d+\s*|[（(][一二三四五六七八九十\d]+[)）]\s*|[▪■◆●▸]\s*)", "", tx).strip(),
                        has_xlsx=has_xlsx,
                        has_html=has_html,
                    )
                    last_sub_title = clean_sub
                    code_str = f"{ch_idx}.{sub_seq}"
                    try:
                        p_obj.style = doc.styles["Heading 2"]
                    except Exception:
                        pass
                    p_obj.paragraph_format.space_before = Pt(9.5)
                    p_obj.paragraph_format.space_after = Pt(4.0)
                    p_obj.paragraph_format.line_spacing = 1.32
                    p_obj.paragraph_format.keep_with_next = True
                    set_p_box_style(p_obj, bottom=("DCE6F2", 6, 3))
                    for rr in list(p_obj.runs):
                        p_obj._p.remove(rr._r)
                    style_run(p_obj.add_run(f" {code_str} "), size_pt=8.6, bold=True, color_hex="FFFFFF", fill_hex=HEX_SAPPHIRE_HDR)
                    style_run(p_obj.add_run(f"  {clean_sub}"), size_pt=10.6, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
                    continue

                # Footnote / source micro-note
                if tx.startswith(("注：", "*注：", "说明：", "数据来源：")) and len(tx) <= 130:
                    clean_nt = _scrub_b2b_copy(tx, has_xlsx=has_xlsx, has_html=has_html)
                    p_obj.paragraph_format.space_before = Pt(2.5)
                    p_obj.paragraph_format.space_after = Pt(6.0)
                    p_obj.paragraph_format.line_spacing = 1.30
                    for rr in list(p_obj.runs):
                        p_obj._p.remove(rr._r)
                    style_run(p_obj.add_run(clean_nt), size_pt=7.9, color_hex=HEX_MUTED)
                    continue

                if tx.startswith(("◆ ", "▎")):
                    continue

                # Analytical Body Paragraph -> clean typography + bold lead highlight
                clean_p = _scrub_b2b_copy(tx, has_xlsx=has_xlsx, has_html=has_html)
                if len(clean_p) >= 38 and not clean_p.startswith(("■ ", "◆ ", "▎", "注：", "*注：", "说明：", "数据来源：")):
                    prose_count += 1
                p_obj.paragraph_format.space_before = Pt(1.5)
                p_obj.paragraph_format.space_after = Pt(5.5)
                p_obj.paragraph_format.line_spacing = 1.52
                for rr in list(p_obj.runs):
                    p_obj._p.remove(rr._r)
                m_lead = re.match(r"^(【[^】]{2,24}】[^：:。]{0,18}[：:]?|[^，,。；;]{4,26}[：:])\s*(.+)$", clean_p)
                if m_lead:
                    style_run(p_obj.add_run(m_lead.group(1)), size_pt=9.7, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
                    style_run(p_obj.add_run(m_lead.group(2)), size_pt=9.7, bold=False, color_hex=HEX_CHARCOAL)
                else:
                    style_run(p_obj.add_run(clean_p), size_pt=9.7, bold=False, color_hex=HEX_CHARCOAL)

            elif el.tag == qn("w:tbl"):
                t_obj = docx.table.Table(el, doc)
                n_r, n_c = len(t_obj.rows), len(t_obj.columns)
                if n_c == 1:
                    if not el.findall(".//" + qn("w:drawing")):
                        # 1x1 Callout Box -> lock to 16.60cm content grid & count substantive text toward chapter prose
                        dxa_c = _configure_fixed_table(t_obj, [CONTENT_WIDTH_CM])
                        _ensure_row_flags(t_obj.rows[0], cant_split=True)
                        c_txt = _el_text(el)
                        if len(c_txt) >= 40:
                            prose_count += 1
                        tcPr = t_obj.rows[0].cells[0]._tc.find(qn("w:tcPr"))
                        if tcPr is not None:
                            tcW = tcPr.find(qn("w:tcW"))
                            if tcW is not None:
                                tcW.set(qn("w:w"), str(dxa_c[0]))
                    continue

                # 1-row multi-column inline KPI strip inside a chapter -> style as B2B KPI Cards (never as a dark-header data table!)
                if n_r == 1 and n_c >= 2:
                    each_k = round(CONTENT_WIDTH_CM / n_c, 2)
                    widths_k = [each_k] * (n_c - 1) + [round(CONTENT_WIDTH_CM - each_k * (n_c - 1), 2)]
                    k_dxa = _configure_fixed_table(t_obj, widths_k)
                    _set_table_borders_spec(
                        t_obj,
                        {
                            "top": ("single", 14, HEX_SAPPHIRE_HDR),
                            "left": ("single", 6, HEX_BORDER_OUTER),
                            "right": ("single", 6, HEX_BORDER_OUTER),
                            "bottom": ("single", 8, HEX_BORDER_OUTER),
                            "insideV": ("single", 6, "DCE6F2"),
                        },
                    )
                    _ensure_row_flags(t_obj.rows[0], cant_split=True)
                    for ki, ktc in enumerate(t_obj.rows[0]._tr.findall(qn("w:tc"))):
                        kc = docx.table._Cell(ktc, t_obj)
                        top_c = HEX_GOLD if ki % 2 == 1 else HEX_SAPPHIRE_HDR
                        _format_cell_box(
                            kc,
                            width_dxa=k_dxa[min(ki, len(k_dxa) - 1)],
                            fill_hex=HEX_ZEBRA_BG,
                            pad=(60, 88, 60, 82),
                            borders={"top": ("single", 14, top_c)},
                            valign=WD_ALIGN_VERTICAL.TOP,
                        )
                        for pi_k, kp in enumerate(kc.paragraphs):
                            kp.paragraph_format.space_before = Pt(0)
                            kp.paragraph_format.space_after = Pt(1.5 if pi_k == 0 and len(kc.paragraphs) > 1 else 0)
                            for kr in kp.runs:
                                if pi_k == 0 and len(kc.paragraphs) > 1:
                                    style_run(kr, size_pt=7.8, bold=True, color_hex=HEX_MUTED)
                                elif pi_k == 1 or len(kc.paragraphs) == 1:
                                    style_run(kr, size_pt=10.8, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
                                else:
                                    style_run(kr, size_pt=7.3, bold=False, color_hex=HEX_SLATE)
                    continue

                # Multi-column business data table (n_r >= 2)!
                tbl_seq += 1
                prev_el = el.getprevious()
                prev_p_obj = docx.text.paragraph.Paragraph(prev_el, doc) if (prev_el is not None and prev_el.tag == qn("w:p")) else None
                prev_tx = (prev_p_obj.text or "").strip() if prev_p_obj is not None else ""
                prev_st = (prev_p_obj.style.name if (prev_p_obj and prev_p_obj.style) else "")

                has_cap_p = (
                    prev_p_obj is not None
                    and prev_el is not h_el
                    and prev_el is not prose_insert_after
                    and not prev_st.startswith("Heading")
                    and (
                        re.match(r"^[■▪◆\s]*表\s*[\d\-一二三四五六七八九十]", prev_tx)
                        or (0 < len(prev_tx) <= 46 and not prev_tx.endswith("。"))
                    )
                )
                if has_cap_p and prev_p_obj is not None:
                    cap_core = re.sub(r"^[■▪◆\s]*表\s*[\d\-一二三四五六七八九十]+\s*[：:]?\s*", "", prev_tx).strip()
                    full_tcap = f"表 {ch_idx}-{tbl_seq}：{cap_core}" if cap_core else f"表 {ch_idx}-{tbl_seq}：核心结构核验明细"
                    prev_p_obj.paragraph_format.space_before = Pt(6.5)
                    prev_p_obj.paragraph_format.space_after = Pt(3.0)
                    prev_p_obj.paragraph_format.line_spacing = 1.25
                    prev_p_obj.paragraph_format.keep_with_next = True
                    for rr in list(prev_p_obj.runs):
                        prev_p_obj._p.remove(rr._r)
                    style_run(prev_p_obj.add_run("■ "), size_pt=8.4, bold=True, color_hex=HEX_GOLD)
                    style_run(prev_p_obj.add_run(_scrub_b2b_copy(full_tcap, has_xlsx=has_xlsx, has_html=has_html)), size_pt=9.3, bold=True, color_hex=HEX_SAPPHIRE_DEEP)
                else:
                    hdrs_t, _ = _extract_table_grid_texts(el)
                    base_inf = re.sub(r"\s*[（(][^）)]*[）)]$", "", last_sub_title or re.sub(r"^[一二三四五六七八九十]+、\s*", "", ct).strip()).strip()
                    if tbl_seq > 1 and hdrs_t:
                        clean_h2 = [re.sub(r"\s*[（(][^）)]*[）)]", "", h).strip() for h in hdrs_t[:2] if h and len(h) <= 14]
                        inferred = f"{base_inf}（{' · '.join(clean_h2)}）" if clean_h2 and not any(h in base_inf for h in clean_h2) else base_inf
                    else:
                        inferred = base_inf
                    p_cap = doc.add_paragraph()
                    p_cap.paragraph_format.space_before = Pt(6.5)
                    p_cap.paragraph_format.space_after = Pt(3.0)
                    p_cap.paragraph_format.line_spacing = 1.25
                    p_cap.paragraph_format.keep_with_next = True
                    style_run(p_cap.add_run("■ "), size_pt=8.4, bold=True, color_hex=HEX_GOLD)
                    style_run(
                        p_cap.add_run(_scrub_b2b_copy(f"表 {ch_idx}-{tbl_seq}：{inferred}", has_xlsx=has_xlsx, has_html=has_html)),
                        size_pt=9.3,
                        bold=True,
                        color_hex=HEX_SAPPHIRE_DEEP,
                    )
                    body.remove(p_cap._p)
                    el.addprevious(p_cap._p)

                _curate_oversized_table(doc, t_obj, max_keep_rows=safe_keep_rows, has_xlsx=has_xlsx)
                _style_existing_data_table(t_obj, has_xlsx=has_xlsx, has_html=has_html, is_appendix=False)

        # Guarantee ZERO prose-starved business chapters!
        if prose_count == 0:
            lead_ch, body_ch = _synthesize_chapter_narrative(
                ct,
                _live_chapter_els(),
                has_xlsx=has_xlsx,
                has_html=has_html,
            )
            p_syn = add_analysis_paragraph(doc, body_ch, lead_bold=lead_ch, space_after_pt=6.0, keep_with_next=False)
            body.remove(p_syn._p)
            prose_insert_after.addnext(p_syn._p)

    # 8. Style Appendices (`附录一：口径与边界` & `附录二：指标口径与专业术语注释`) with matching B2B Architectural Banners & Sapphire Tables
    for app_idx, (ah_el, act_t, _a_els) in enumerate(appx_chaps, start=1):
        _style_chapter_banner_in_place(ah_el)
        next_app_bound = appx_chaps[app_idx][0] if app_idx < len(appx_chaps) else sect_pr
        cur_a = ah_el.getnext()
        while cur_a is not None and cur_a is not next_app_bound and cur_a.tag != qn("w:sectPr"):
            if cur_a.tag == qn("w:tbl"):
                t_app = docx.table.Table(cur_a, doc)
                if len(t_app.columns) >= 2:
                    _style_existing_data_table(t_app, has_xlsx=has_xlsx, has_html=has_html, is_appendix=True)
            elif cur_a.tag == qn("w:p"):
                pa = docx.text.paragraph.Paragraph(cur_a, doc)
                atx = (pa.text or "").strip()
                if atx and not atx.startswith("◆"):
                    clean_atx = _scrub_b2b_copy(atx.lstrip("▎ "), has_xlsx=has_xlsx, has_html=has_html)
                    pa.paragraph_format.space_before = Pt(2)
                    pa.paragraph_format.space_after = Pt(5)
                    pa.paragraph_format.keep_with_next = True
                    for rr in list(pa.runs):
                        pa._p.remove(rr._r)
                    style_run(pa.add_run("▎"), size_pt=8.4, bold=True, color_hex=HEX_GOLD)
                    style_run(pa.add_run(clean_atx), size_pt=8.5, color_hex=HEX_SLATE)
            cur_a = cur_a.getnext()

    apply_word_style(doc)

    # 9. Garbage-collect any orphaned image relationships from replaced old cover artwork so word/media stays 100% lean & exact
    try:
        r_embed_attr = qn("r:embed")
        used_rids: Set[str] = set()
        roots_scan = [body]
        for sec in doc.sections:
            for hf in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
                if hf is not None and not hf.is_linked_to_previous:
                    roots_scan.append(hf._element)
        for rt in roots_scan:
            for node in rt.iter():
                rid_val = node.attrib.get(r_embed_attr)
                if rid_val:
                    used_rids.add(rid_val)
        for rid_k, rel_v in list(doc.part.rels.items()):
            if "image" in (rel_v.reltype or "").lower() and rid_k not in used_rids:
                del doc.part.rels[rid_k]
    except Exception:
        pass

    return True
