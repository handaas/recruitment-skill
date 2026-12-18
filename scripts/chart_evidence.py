"""Carry the same observation from the plotted values to SVG, PNG and Word.

The only metadata is the visible chart reading. No workbook, raw request or
machine path is embedded. No process-global cache or caption matching is needed.
"""
from __future__ import annotations

import html
import re
import struct
import zlib
from decimal import Decimal, InvalidOperation
from functools import wraps


def _label(value):
    return " ".join(str(value).split()) if value is not None else ""


def _points(names, values, unit=""):
    for name, value in zip(names, values):
        if isinstance(value, dict):
            value = value.get("value")
        title, raw = _label(name), _label(value)
        if isinstance(value, float) and value.is_integer():
            raw = str(int(value))
        if not title or not raw or title in {"-", "—"}:
            continue
        try:
            number = Decimal(raw.removesuffix("%").replace(",", ""))
        except InvalidOperation:
            continue
        if number.is_finite():
            yield title, number, raw if raw.endswith(unit) else raw + unit


def _compare(points):
    """Compare within a series only. Missing points never enter a ranking."""
    ranked = sorted(points, key=lambda p: p[1], reverse=True)
    if not ranked:
        return ""
    name, high, val = ranked[0]
    if len(ranked) == 1:
        return f"{name}为 {val}，只有一个有效观测值。"
    if high == ranked[-1][1]:
        names = "、".join(p[0] for p in ranked[:2])
        scope = f"等 {len(ranked)} 项" if len(ranked) > 2 else "两项"
        return f"{names}{scope}数值相同，均为 {val}。"
    tied = [p[0] for p in ranked if p[1] == high]
    if len(tied) > 1:
        count = f"等 {len(tied)} 项" if len(tied) > 2 else ""
        return f"{'、'.join(tied[:2])}{count}并列最高，均为 {val}。"
    return f"{name}最高，为 {val}，{ranked[1][0]}为 {ranked[1][2]}。"


def _series(spec, series):
    kind = spec["type"]
    names = spec.get("x" if kind == "line" else "names") or []
    values = series.get("data") or []
    if kind == "radar":
        names = [i.get("name") for i in spec.get("indicators") or []]
        values = series.get("value") or []
    points = list(_points(names, values, series.get("unit") or spec.get("unit") or ""))
    if not points:
        return ""
    title = _label(series.get("name"))
    prefix = f"{title}中，" if title else ""
    if kind == "radar":
        return prefix + "，".join(f"{k}为 {v}" for k, _, v in points[:3]) + "。"
    if kind == "line" and len(points) >= 2:
        start, first, a = points[0]
        end, last, b = points[-1]
        if first == last:
            return prefix + f"{end}与{start}持平，均为 {b}。"
        direction = "高于" if last > first else "低于"
        return prefix + f"{end}为 {b}，{direction}{start}的 {a}。"
    if kind == "bar" and len(spec.get("series") or []) > 1:
        return prefix + "，".join(f"{k}为 {v}" for k, _, v in points[:2]) + "。"
    return prefix + _compare(points)


def interpret(spec):
    """Describe only the plotted subset and the supplied units, without extrapolation."""
    kind = spec.get("type")
    unit = spec.get("unit") or ""
    # Compare businesses within each metric, not unrelated axes (jobs vs. investments).
    groups = spec.get("series") or []
    if kind == "bar" and len(groups) > 1 and all(s.get("name") for s in groups):
        facts = []
        for index, category in enumerate(spec.get("names") or []):
            values = [(s.get("data") or [])[index] if len(s.get("data") or []) > index else None for s in groups]
            points = list(_points([s["name"] for s in groups], values, unit))
            if len(points) > 1:
                facts.append(f"{category}方面，" + _compare(points))
        if facts:
            return facts[0], "".join(facts[1:2])
    if kind in {"line", "bar", "radar", "dot"}:
        series = spec.get("series") or [{"data": spec.get("values")}]
        readings = [s for s in (_series(spec, row) for row in series) if s]
        if readings:
            return readings[0], "".join(readings[1:2])
    if kind in {"pie", "heatmap"}:
        cells = spec.get("data" if kind == "pie" else "cells") or []
        names = [c.get("name") if kind == "pie" else f"{c['row']}与{c['column']}交叉项" for c in cells]
        result = _compare(_points(names, [c.get("value") for c in cells], unit))
        if result:
            return result, ""
    if kind == "gauge" and spec.get("value") is not None:
        return f"当前读数为 {spec['value']}{unit}，量表上限为 {spec.get('max') or 100}{unit}。", _label(spec.get("level"))
    if kind == "composition":
        facts = []
        for group in (spec.get("groups") or [])[:2]:
            reading = _compare(_points(spec["categories"], group["counts"], "家"))
            if reading:
                facts.append(f"{group['name']}有 {group['known']} 家规模已知，{reading}")
        if facts:
            return facts[0], "".join(facts[1:])
    if kind == "scatter" and spec.get("points"):
        p = spec["points"][0]
        return (f"以{p.get('name') or p.get('label')}为例，"
                f"{spec.get('x_label') or '横轴读数'}为 {p['x']}，"
                f"{spec.get('y_label') or '纵轴读数'}为 {p['y']}。"), ""
    if kind == "china_map" and spec.get("beacons"):
        locations = [_label(b.get("name")) for b in spec["beacons"] if b.get("name")]
        if locations:
            return f"图中标注了 {len(locations)} 个位置，包括{'、'.join(locations[:3])}。", ""
    return "", ""


def describe_svg(svg, spec):
    return describe_reading(svg, "".join(interpret(spec)))


def describe_reading(svg, reading):
    """Describe a custom plot using only the records drawn by its renderer."""
    if not reading:
        return svg
    return svg.replace("</svg>", f'<desc class="chart-evidence">{html.escape(reading)}</desc></svg>', 1)


_MARKER = b"iTXtChartEvidence\x00\x00\x00\x00\x00"


def _attach(png, svg):
    match = re.search(r'<desc class="chart-evidence">([^<]+)</desc>', svg)
    if not match or not png.startswith(b"\x89PNG\r\n\x1a\n") or png[-8:-4] != b"IEND":
        return png
    chunk = _MARKER + html.unescape(match[1]).encode("utf-8")
    record = struct.pack(">I", len(chunk) - 4) + chunk + struct.pack(">I", zlib.crc32(chunk))
    return png[:-12] + record + png[-12:]


def launch_chart_browser(playwright, executable_paths=()):
    """Use software rasterization for reproducible static Word figures on every browser fallback."""
    options = [{}, {"channel": "chrome"}, {"channel": "msedge"}]
    options.extend({"executable_path": path} for path in executable_paths)
    for index, browser in enumerate(options):
        try:
            return playwright.chromium.launch(headless=True, args=["--disable-gpu-rasterization"], **browser)
        except Exception:
            if index == len(options) - 1:
                raise


def bind_chart_sources(render):
    """Keep the renderer key even if a chart is skipped or the output is reordered."""
    @wraps(render)
    def bound(items, *args, **kwargs):
        images = render(items, *args, **kwargs)
        sources = [next((v for v in row if isinstance(v, str) and "<svg" in v), "") for row in items]
        if isinstance(images, dict):
            keyed = {row[0]: svg for row, svg in zip(items, sources)}
            for k, image in images.items():
                svg = sources[k] if isinstance(k, int) and 0 <= k < len(sources) else keyed.get(k, "")
                images[k] = _attach(image, svg)
            return images
        # A caption is not a unique key. Ordered list renderers must preserve alignment.
        if len(images) != len(items) or any(k != item[0] for (k, _), item in zip(images, items)):
            raise ValueError("图表与源数据的顺序不一致")
        return [(k, _attach(png, svg)) for (k, png), svg in zip(images, sources)]
    return bound


def figure_evidence(doc, element):
    """Resolve the exact image relationship in Word. Validate the PNG record before use."""
    from docx.oxml.ns import qn
    for image in element.iter(qn("a:blip")):
        part = doc.part.related_parts.get(image.get(qn("r:embed")))
        if part is None:
            continue
        png = part.blob
        offset = png.rfind(_MARKER)
        if offset < 4:
            continue
        end = offset + 4 + struct.unpack(">I", png[offset - 4:offset])[0]
        if end + 4 > len(png) or zlib.crc32(png[offset:end]) != struct.unpack(">I", png[end:end + 4])[0]:
            raise ValueError("图表解读记录损坏")
        reading = png[offset + len(_MARKER):end].decode("utf-8")
        lead, stop, body = reading.partition("。")
        return lead + stop, body
    return "", ""
