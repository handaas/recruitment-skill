#!/usr/bin/env python3
"""Self-contained Institutional Report Reading-Flow Engine (Expanded Bottom Appendix).

Enforces institutional business-report reading flow across HTML, A4 PDF, Brief Markdown, and Word (.docx):
  1. Top-down executive pyramid: Hero -> Evidence-First One-Sentence Data Insights -> Risk Dual-Track -> Core KPIs & Charts -> Business Analysis & Actions.
  2. Relocates `口径与边界` and `指标口径与专业术语注释` to the VERY BOTTOM as a compact, muted-gray
     directly expanded appendix (`<section class="v2-appendix-box" id="v2-appendix">`), while omitting
     `数据问题发现以及处理方式` from visible report appendices.
  3. Removes redundant top `.notice` compliance banners and renumbers visible business sections cleanly (`01`, `02`, `03`...).
  4. Reorders IM Brief Markdown (`.md`) and Word (`.docx`) chapters so only `口径与边界` and `指标口径与专业术语注释` appear as final appendices.
"""
from __future__ import annotations

import html as _html
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_INSIGHT_CARD_RE = re.compile(r'class="[^"]*\b(?:v2-ins-item|article-ins-item|pm-ins-item)\b[^"]*"', re.I)
INSIGHTS_INSUFFICIENT_NOTICE = "现有记录不足以支持进一步研判。可补充同口径明细后复核。"

_CN_NUMS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二", "十三", "十四", "十五"]

_APPENDIX_CSS = """
/* === Institutional Reading-Flow: Directly Expanded Compact Bottom Appendix === */
.v2-appendix-wrap{max-width:1280px;margin:20px auto 10px;padding:0 16px;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;}
.v2-appendix-box{background:var(--card,#f8fafc);border:1px solid var(--border,#dbe5f0);border-radius:10px;overflow:hidden;box-shadow:0 1px 4px rgba(15,23,42,.04);}
body.theme-dark .v2-appendix-box,body.dark .v2-appendix-box{background:#111c2d;border-color:#24344d;}
.v2-appx-head{padding:10px 16px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;background:#f8fafc;color:#475569;font-size:12px;}
body.theme-dark .v2-appx-head,body.dark .v2-appx-head{background:#132033;color:#94a3b8;}
.v2-appx-sum-left{display:flex;align-items:center;gap:9px;flex-wrap:wrap;}
.v2-appx-pill{display:inline-flex;align-items:center;padding:2px 9px;border-radius:999px;background:#e2e8f0;color:#334155;font-size:11px;font-weight:700;letter-spacing:.3px;}
body.theme-dark .v2-appx-pill,body.dark .v2-appx-pill{background:#1e293b;color:#cbd5e1;}
.v2-appx-sum-txt{font-size:12px;color:#475569;line-height:1.45;}
body.theme-dark .v2-appx-sum-txt,body.dark .v2-appx-sum-txt{color:#94a3b8;}
.v2-appx-body{padding:12px 16px 14px;border-top:1px solid var(--border,#e2e8f0);background:var(--card,#ffffff);display:flex;flex-direction:column;gap:14px;}
body.theme-dark .v2-appx-body,body.dark .v2-appx-body{background:#0f172a;border-top-color:#24344d;}
.v2-appx-sub{display:flex;flex-direction:column;gap:6px;}
.v2-appx-h{margin:0;font-size:12.5px;font-weight:800;color:#334155;display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
body.theme-dark .v2-appx-h,body.dark .v2-appx-h{color:#cbd5e1;}
.v2-appx-tag{font-size:10.5px;font-weight:700;padding:1px 7px;border-radius:4px;background:#f1f5f9;color:#64748b;border:1px solid #e2e8f0;}
body.theme-dark .v2-appx-tag,body.dark .v2-appx-tag{background:#1e293b;color:#94a3b8;border-color:#334155;}
.v2-appx-tbl{width:100%;border-collapse:collapse;font-size:11.5px;line-height:1.55;}
.v2-appx-tbl th,.v2-appx-tbl td{padding:6px 9px;border:1px solid var(--border,#e2e8f0);text-align:left;vertical-align:top;color:var(--ink,#334155);}
.v2-appx-tbl th{background:#f8fafc;color:#475569;font-weight:700;white-space:nowrap;}
body.theme-dark .v2-appx-tbl th,body.dark .v2-appx-tbl th{background:#162235;color:#cbd5e1;border-color:#24344d;}
body.theme-dark .v2-appx-tbl td,body.dark .v2-appx-tbl td{color:#cbd5e1;border-color:#24344d;}
.v2-appx-tbl td.kcol{width:140px;font-weight:700;color:#475569;background:#fafcff;white-space:nowrap;}
body.theme-dark .v2-appx-tbl td.kcol,body.dark .v2-appx-tbl td.kcol{background:#132033;color:#94a3b8;}
.v2-appx-attn-list{margin:0;padding:0;}
#metric-definitions table{table-layout:fixed;width:100%;min-width:0;}
#metric-definitions th:first-child{width:25%;}
#metric-definitions th:nth-child(2){width:21%;}
#metric-definitions td{white-space:normal;overflow-wrap:anywhere;line-height:1.55;}
#metric-definitions td:nth-child(2){font-weight:700;font-variant-numeric:tabular-nums;}
#metric-definitions tr{break-inside:avoid;}
@media(max-width:540px){#metric-definitions th,#metric-definitions td{padding:5px 4px;}}
.v2-appx-tbl .bv-attn-grid{display:flex !important;flex-direction:column !important;gap:4px !important;margin:0 !important;padding:0 !important;grid-template-columns:none !important;}
.v2-appx-tbl .bv-attn-item{display:block !important;padding:2px 0 2px 10px !important;margin:0 !important;border:none !important;border-left:2px solid #cbd5e1 !important;background:transparent !important;border-radius:0 !important;font-size:11.5px !important;line-height:1.55 !important;color:#475569 !important;box-shadow:none !important;}
body.theme-dark .v2-appx-tbl .bv-attn-item,body.dark .v2-appx-tbl .bv-attn-item{border-left-color:#334155 !important;color:#cbd5e1 !important;}
.v2-appx-gloss-tbl{width:100%;border-collapse:collapse;font-size:11px;line-height:1.5;}
.v2-appx-gloss-tbl td{padding:5px 8px;border:1px solid var(--border,#e2e8f0);vertical-align:top;color:#475569;}
.v2-appx-gloss-tbl td.gterm{width:170px;font-weight:700;color:#334155;background:#f8fafc;}
body.theme-dark .v2-appx-gloss-tbl td,body.dark .v2-appx-gloss-tbl td{border-color:#24344d;color:#94a3b8;}
body.theme-dark .v2-appx-gloss-tbl td.gterm,body.dark .v2-appx-gloss-tbl td.gterm{background:#132033;color:#cbd5e1;}
@media print {
  .v2-appendix-wrap{max-width:none;margin:10px 0 4px;padding:0;}
  .v2-appendix-box{border:1px solid #cbd5e1 !important;box-shadow:none !important;break-inside:auto;}
  .v2-appx-head{background:#f8fafc !important;padding:7px 10px !important;}
  .v2-appx-body{display:flex !important;padding:8px 10px !important;gap:9px !important;}
  .v2-appx-tbl,.v2-appx-gloss-tbl{font-size:9.5px !important;}
  .v2-appx-tbl th,.v2-appx-tbl td,.v2-appx-gloss-tbl td{padding:4px 6px !important;}
}
"""


def _esc(s: Any) -> str:
    return _html.escape(str(s if s is not None else ""), quote=True)


def _strip_tags(s: str) -> str:
    t = re.sub(r"<[^>]+>", " ", s or "")
    t = _html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def _script_style_ranges(doc: str) -> List[Tuple[int, int]]:
    """Return (start, end) spans of all <script> and <style> blocks so HTML structural edits never touch inline JS/CSS."""
    return [
        (m.start(), m.end())
        for m in re.finditer(r"<(script|style)\b[^>]*>[\s\S]*?</\1>", doc, flags=re.I)
    ]


def _in_ranges(pos: int, ranges: Sequence[Tuple[int, int]]) -> bool:
    for st, ed in ranges:
        if st <= pos < ed:
            return True
    return False


def _find_outside_scripts(doc: str, needle: str, *, last: bool = False) -> int:
    """Find first (or last) case-insensitive index of needle strictly outside <script>/<style> blocks."""
    ranges = _script_style_ranges(doc)
    low = doc.lower()
    nlow = needle.lower()
    found = -1
    idx = 0
    while True:
        pos = low.find(nlow, idx)
        if pos < 0:
            break
        if not _in_ranges(pos, ranges):
            if not last:
                return pos
            found = pos
        idx = pos + len(nlow)
    return found


def _find_balanced_sections(doc: str) -> List[Tuple[int, int, str]]:
    """Return list of (start, end, html_block) for all balanced <section ...>...</section> elements outside script/style."""
    out: List[Tuple[int, int, str]] = []
    ranges = _script_style_ranges(doc)
    tag_re = re.compile(r"<(/?)section\b[^>]*>", re.I)
    stack: List[int] = []
    for m in tag_re.finditer(doc):
        if _in_ranges(m.start(), ranges):
            continue
        if not m.group(1):
            stack.append(m.start())
        else:
            if stack:
                st = stack.pop()
                if not stack:
                    out.append((st, m.end(), doc[st:m.end()]))
    return out


def _section_heading_text(sec_html: str) -> str:
    for pat in (
        r'<h2[^>]*>(.*?)</h2>',
        r'<div[^>]*class="[^"]*(?:bv-sec-h2|sec-title|panel-title)[^"]*"[^>]*>(.*?)</div>',
    ):
        m = re.search(pat, sec_html[:900], re.I | re.S)
        if m:
            return _strip_tags(m.group(1))
    return ""


def _parse_caliber_from_html(sec_html: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"data_scope": "", "reference_basis": "", "attention_points": []}
    # Match .bv-cal-box blocks or table rows
    for m in re.finditer(r'<div[^>]*class="[^"]*bv-cal-box[^"]*"[^>]*>.*?<div[^>]*class="[^"]*bv-cal-k[^"]*"[^>]*>(.*?)</div>.*?<div[^>]*class="[^"]*bv-cal-v[^"]*"[^>]*>(.*?)</div>', sec_html, re.I | re.S):
        k = _strip_tags(m.group(1))
        v = m.group(2).strip()
        if "数据范围" in k and not out["data_scope"]:
            out["data_scope"] = v
        elif "参考依据" in k and not out["reference_basis"]:
            out["reference_basis"] = v
    # Extract attention points from .bv-attn-item
    for m in re.finditer(r'<div[^>]*class="[^"]*bv-attn-item[^"]*"[^>]*>(.*?)</div>', sec_html, re.I | re.S):
        inner = re.sub(r'<span[^>]*class="[^"]*bv-attn-num[^"]*"[^>]*>.*?</span>', '', m.group(1), flags=re.I | re.S)
        inner = re.sub(r'^\s*<span>(.*)</span>\s*$', r'\1', inner.strip(), flags=re.I | re.S)
        if _strip_tags(inner):
            out["attention_points"].append(inner.strip())
    # Fallback: table rows
    if not out["data_scope"]:
        for m in re.finditer(r'<tr[^>]*>\s*<t[hd][^>]*>(.*?)</t[hd]>\s*<td[^>]*>(.*?)</td>', sec_html, re.I | re.S):
            k = _strip_tags(m.group(1))
            v = m.group(2).strip()
            if "数据范围" in k and not out["data_scope"]:
                out["data_scope"] = v
            elif "参考依据" in k and not out["reference_basis"]:
                out["reference_basis"] = v
            elif "需要注意" in k and _strip_tags(v) and not out["attention_points"]:
                out["attention_points"].append(v)
    return out


def _parse_hygiene_from_html(sec_html: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"raw": None, "clean": None, "dedup": None, "anomaly": None, "summary": "", "issues": []}
    m_sub = re.search(r'<p[^>]*class="[^"]*bv-sec-sub[^"]*"[^>]*>(.*?)</p>', sec_html, re.I | re.S)
    if m_sub:
        out["summary"] = _strip_tags(m_sub.group(1))
    for m in re.finditer(r'<div[^>]*class="[^"]*bv-flbl[^"]*"[^>]*>(.*?)</div>\s*<div[^>]*class="[^"]*bv-fval[^"]*"[^>]*>(.*?)</div>', sec_html, re.I | re.S):
        lbl = _strip_tags(m.group(1))
        val = _strip_tags(m.group(2))
        if "原始" in lbl:
            out["raw"] = val
        elif "清洗有效" in lbl or "有效可用" in lbl:
            out["clean"] = val
        elif "去重" in lbl:
            out["dedup"] = val
        elif "异常" in lbl or "拦截" in lbl or "隔离" in lbl:
            out["anomaly"] = val
    # Issue cards
    for m in re.finditer(r'<div[^>]*class="[^"]*bv-issue[^"]*"[^>]*>(.*?)</div>\s*(?=<div[^>]*class="[^"]*bv-issue|</div>)', sec_html, re.I | re.S):
        blk = m.group(1)
        m_p = re.search(r'<div[^>]*class="[^"]*bv-issue-p[^"]*"[^>]*>(.*?)</div>', blk, re.I | re.S)
        m_m = re.search(r'<div[^>]*class="[^"]*bv-issue-m[^"]*"[^>]*>(.*?)</div>', blk, re.I | re.S)
        m_a = re.search(r'<div[^>]*class="[^"]*bv-issue-a[^"]*"[^>]*>(.*?)</div>', blk, re.I | re.S)
        if m_p:
            out["issues"].append({
                "problem": _strip_tags(m_p.group(1)),
                "impact": _strip_tags(m_m.group(1)) if m_m else "-",
                "action": _strip_tags(m_a.group(1)) if m_a else "-",
            })
    # Fallback: table rows inside hygiene section
    if not out["issues"]:
        for m in re.finditer(r'<tr[^>]*>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>(?:\s*<td[^>]*>(.*?)</td>)?', sec_html, re.I | re.S):
            p = _strip_tags(m.group(1))
            i = _strip_tags(m.group(2))
            a = _strip_tags(m.group(3) or "")
            if p and not p.startswith("原始采集"):
                out["issues"].append({"problem": p, "impact": i or "-", "action": a or "-"})
    return out


def _parse_glossary_from_html(sec_html: str) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    seen = set()
    for m in re.finditer(r'<div[^>]*class="[^"]*bv-gloss-term[^"]*"[^>]*>(.*?)</div>\s*<div[^>]*class="[^"]*bv-gloss-def[^"]*"[^>]*>(.*?)</div>', sec_html, re.I | re.S):
        t = _strip_tags(m.group(1))
        d = _strip_tags(m.group(2))
        if t and t not in seen:
            seen.add(t)
            items.append((t, d))
    if not items:
        for m in re.finditer(r'<tr[^>]*>\s*<t[hd][^>]*>(.*?)</t[hd]>\s*<td[^>]*>(.*?)</td>', sec_html, re.I | re.S):
            t = _strip_tags(m.group(1))
            d = _strip_tags(m.group(2))
            if t and t not in ("术语", "专业术语", "指标术语") and t not in seen:
                seen.add(t)
                items.append((t, d))
    return items


def _caliber_from_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    cal = payload.get("caliber") if isinstance(payload.get("caliber"), Mapping) else {}
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    ca = payload.get("core_analysis") if isinstance(payload.get("core_analysis"), Mapping) else {}
    cf = ca.get("caliber_formal") if isinstance(ca.get("caliber_formal"), Mapping) else {}
    if not cf and isinstance(ca.get("bidding_opportunities"), Mapping):
        cf = ca["bidding_opportunities"].get("caliber_formal") or {}
    scope = str(cf.get("data_scope") or cal.get("data_scope") or "").strip()
    ref = str(cf.get("reference_basis") or cal.get("reference_basis") or "工商登记、监管公示及公开行业大数据平台信息。").strip()
    pts: List[str] = []
    raw_pts = cf.get("attention_points") or cal.get("attention_points")
    if isinstance(raw_pts, list):
        pts = [str(x).strip() for x in raw_pts if str(x).strip() and str(x).strip() not in ("-", "无", "暂无")]
    if not pts:
        lim = str(cf.get("attention_text") or cal.get("limit") or "").strip()
        if lim and lim not in ("-", "无", "暂无"):
            pts = [seg.strip() for seg in re.split(r"[；;\n]+", lim) if seg.strip() and seg.strip() not in ("-", "无", "暂无")]
    return {
        "data_scope": _esc(scope) if scope else "",
        "reference_basis": _esc(ref) if ref else "",
        "attention_points": [_esc(p) for p in pts],
    }


def _hygiene_from_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    ca = payload.get("core_analysis") if isinstance(payload.get("core_analysis"), Mapping) else {}
    hyg = ds.get("data_hygiene") or ca.get("data_hygiene") or {}
    if not hyg and isinstance(ca.get("bidding_opportunities"), Mapping):
        hyg = ca["bidding_opportunities"].get("data_hygiene") or {}
    if not isinstance(hyg, Mapping):
        return {"raw": None, "clean": None, "dedup": None, "anomaly": None, "summary": "", "issues": []}
    raw_c = hyg.get("raw_count") if hyg.get("raw_count") is not None else hyg.get("raw_records")
    clean_c = hyg.get("clean_count") if hyg.get("clean_count") is not None else hyg.get("clean_records")
    dedup_c = hyg.get("dedup_removed") if hyg.get("dedup_removed") is not None else hyg.get("dedup_count")
    anom_c = hyg.get("anomaly_count") if hyg.get("anomaly_count") is not None else hyg.get("anomalies_removed")
    issues: List[Dict[str, str]] = []
    for key in ("findings_and_actions", "issues", "items"):
        arr = hyg.get(key)
        if isinstance(arr, list) and arr:
            for it in arr:
                if isinstance(it, Mapping):
                    issues.append({
                        "problem": str(it.get("problem") or it.get("finding") or it.get("issue") or it.get("title") or "-"),
                        "impact": str(it.get("impact") or it.get("detail") or it.get("count") or "-"),
                        "action": str(it.get("action") or it.get("handling") or it.get("resolution") or "-"),
                    })
                elif isinstance(it, str) and it.strip():
                    issues.append({"problem": it.strip(), "impact": "-", "action": "已自动核验处理"})
            break
    return {
        "raw": f"{raw_c} 条" if raw_c is not None else None,
        "clean": f"{clean_c} 条" if clean_c is not None else None,
        "dedup": f"{dedup_c} 条" if dedup_c is not None else None,
        "anomaly": f"{anom_c} 条" if anom_c is not None else None,
        "summary": str(hyg.get("summary_text") or hyg.get("summary") or ""),
        "issues": issues,
    }


def _renumber_business_sections(doc: str) -> str:
    """Sequentially renumber numeric business section badges (01, 02, 03...) strictly outside script/style."""
    ranges = _script_style_ranges(doc)
    counter = [0]

    def _repl(m: re.Match) -> str:
        if _in_ranges(m.start(), ranges):
            return m.group(0)
        prefix, num_str, suffix = m.group(1), m.group(2), m.group(3)
        counter[0] += 1
        return f"{prefix}{counter[0]:02d}{suffix}"

    return re.sub(
        r'(<span\b[^>]*class="[^"]*(?:bv-sec-num|sec-num)[^"]*"[^>]*>\s*)(\d{1,2})(\s*</span>)',
        _repl,
        doc,
        flags=re.I,
    )


def _inject_data_insights_html(doc: str, payload_map: Mapping[str, Any]) -> str:
    """Replace redundant `<section class="...exec-strip...">` directly with the one-sentence highlighted 「数据洞察」 panel."""
    if not doc or 'id="v2-data-insights"' in doc:
        return doc
    try:
        from data_insights_engine import (
            build_data_insights,
            get_insights_panel_css,
            insights_scope_note,
            render_data_insights_html,
        )
    except Exception:
        return doc

    items = build_data_insights(payload_map)
    panel_html = render_data_insights_html(items, scope_note=insights_scope_note(payload_map))
    if not panel_html:
        return doc

    # Inject CSS safely into </head>
    if "v2-insights-panel" not in doc:
        css = get_insights_panel_css()
        head_pos = _find_outside_scripts(doc, "</head>")
        if head_pos >= 0:
            doc = doc[:head_pos] + f"<style>{css}</style>\n" + doc[head_pos:]
        else:
            doc = f"<style>{css}</style>\n" + doc

    # Find balanced <section ... class="...exec-strip...">...</section> outside <script>/<style> and REPLACE it directly!
    replaced = False
    for st, ed, blk in _find_balanced_sections(doc):
        if re.search(r'\bexec-strip\b', blk[:260], flags=re.I):
            doc = doc[:st] + "\n" + panel_html + "\n" + doc[ed:]
            replaced = True
            break

    if not replaced:
        # Fallback: check for <div class="...exec-strip..."> or insert right after </header> / inside <main>
        ranges = _script_style_ranges(doc)
        m_div = re.search(r'<div\b[^>]*class="[^"]*\bexec-strip\b[^"]*"[^>]*>', doc, flags=re.I)
        if m_div and not _in_ranges(m_div.start(), ranges):
            # Find balanced closing </div>
            tag_re = re.compile(r"<(/?)div\b[^>]*>", re.I)
            depth = 0
            end_pos = -1
            for m in tag_re.finditer(doc, m_div.start()):
                if _in_ranges(m.start(), ranges):
                    continue
                if not m.group(1):
                    depth += 1
                else:
                    depth -= 1
                    if depth == 0:
                        end_pos = m.end()
                        break
            if end_pos > m_div.start():
                doc = doc[: m_div.start()] + "\n" + panel_html + "\n" + doc[end_pos:]
                replaced = True

    if not replaced:
        ranges = _script_style_ranges(doc)
        hdr_end = _find_outside_scripts(doc, "</header>")
        if hdr_end >= 0:
            ins_pos = hdr_end + len("</header>")
            doc = doc[:ins_pos] + "\n" + panel_html + "\n" + doc[ins_pos:]
            replaced = True
        else:
            m_main = re.search(r"<main\b[^>]*>", doc, flags=re.I)
            if m_main and not _in_ranges(m_main.start(), ranges):
                ins_pos = m_main.end()
                doc = doc[:ins_pos] + "\n" + panel_html + "\n" + doc[ins_pos:]
                replaced = True

    if not replaced:
        return doc

    # Update quicknav: replace any #v2-exec / #sec-exec link with #v2-data-insights, else prepend as FIRST link
    if re.search(r'<a[^>]*href="#(?:v2|sec)-exec"[^>]*>.*?</a>', doc, flags=re.I | re.S):
        doc = re.sub(
            r'<a([^>]*)href="#(?:v2|sec)-exec"([^>]*)>.*?</a>',
            r'<a\1href="#v2-data-insights"\2>数据洞察</a>',
            doc,
            count=1,
            flags=re.I | re.S,
        )
    elif 'href="#v2-data-insights"' not in doc:
        m_qn = re.search(r'(<(?:nav|div)[^>]*class="[^"]*(?:v2-quicknav|bv-qnav-in)[^"]*"[^>]*>)([\s\S]{0,120}?)(<a\b)', doc, flags=re.I)
        if m_qn and not _in_ranges(m_qn.start(), _script_style_ranges(doc)):
            cls_attr = ' class="bv-qlink"' if "bv-qlink" in doc[m_qn.start():m_qn.start()+400] else ""
            link_html = f'<a{cls_attr} href="#v2-data-insights">数据洞察</a>'
            doc = doc[: m_qn.start(3)] + link_html + doc[m_qn.start(3) :]

    return doc


_PRINT_PARITY_CSS = """
@media print {
  @page { size: A4 portrait; margin: 12mm 10mm; }
  html, body, [data-theme="dark"], .dark-mode {
    background: #FFFFFF !important;
    color: #0F172A !important;
    --bg: #FFFFFF !important;
    --card: #FFFFFF !important;
    --surface: #FFFFFF !important;
    --text: #0F172A !important;
    --muted: #475569 !important;
    --border: #CBD5E1 !important;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }
  * {
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }
  .actions, .filter-bar, .btn-mini, .fold-bar, .fold-tip,
  .ctrl-btn, .theme-popover, .ops-pager, .no-print,
  .v2-quicknav, .bv-qnav, .chart-pan-guide, button[onclick*="print"] {
    display: none !important;
  }
  tr.row-extra, .row-extra, tr[data-extra], .extra-row, .hidden-row, tr.is-collapsed {
    display: table-row !important;
    visibility: visible !important;
  }
  .table-wrap, .tbl-wrap, .table-scroll, .scroll-box, .ops-table-wrap, .table-container {
    max-height: none !important;
    height: auto !important;
    overflow: visible !important;
  }
  .chart-frame {
    height: auto !important;
    min-height: 0 !important;
    min-width: 0 !important;
    break-inside: avoid !important;
    page-break-inside: avoid !important;
  }
  .chart-frame .chart-canvas,
  .chart-frame .chart-live,
  .chart-frame .chart-static-compact {
    display: none !important;
  }
  .chart-frame .chart-static,
  .chart-frame .chart-static-wide {
    position: relative !important;
    display: block !important;
    opacity: 1 !important;
    visibility: visible !important;
    width: 100% !important;
    height: auto !important;
    overflow: visible !important;
  }
  .chart-frame .chart-static svg,
  .chart-frame .chart-static-wide svg {
    display: block !important;
    width: 100% !important;
    height: auto !important;
    max-width: 100% !important;
  }
  thead { display: table-header-group !important; }
  tr, .kpi-card, .v2-ins-item, .article-ins-item, .pm-ins-item,
  .chart-card, .v2-appendix-box, .v2-appx-sub {
    break-inside: avoid !important;
    page-break-inside: avoid !important;
  }
}
"""

_PRINT_PARITY_JS = """
(function () {
  if (typeof window === "undefined" || window.__v3PrintParityBound) return;
  window.__v3PrintParityBound = true;
  var savedRows = [];
  var savedTheme = null;
  window.addEventListener("beforeprint", function () {
    savedRows = [];
    var rows = document.querySelectorAll("tbody tr");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (r.classList.contains("row-extra") || (r.style && r.style.display === "none")) {
        savedRows.push({ el: r, disp: r.style.display, extra: r.classList.contains("row-extra") });
        r.style.display = "table-row";
      }
    }
    var rootEl = document.documentElement;
    if (rootEl && rootEl.getAttribute("data-theme") === "dark") {
      savedTheme = "dark";
      rootEl.setAttribute("data-theme", "light");
    } else if (document.body && document.body.getAttribute("data-theme") === "dark") {
      savedTheme = "body-dark";
      document.body.setAttribute("data-theme", "light");
    }
  });
  window.addEventListener("afterprint", function () {
    for (var i = 0; i < savedRows.length; i++) {
      savedRows[i].el.style.display = savedRows[i].disp;
    }
    savedRows = [];
    if (savedTheme === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
    } else if (savedTheme === "body-dark" && document.body) {
      document.body.setAttribute("data-theme", "dark");
    }
    savedTheme = null;
  });
})();
"""


def ensure_html_print_parity(html_doc: str) -> str:
    """Inject universal @media print CSS + beforeprint JS so Print-to-PDF matches 100% of expanded HTML content."""
    if not html_doc or 'id="v3-print-parity-css"' in html_doc:
        return html_doc
    doc = html_doc
    style_tag = f'<style id="v3-print-parity-css">{_PRINT_PARITY_CSS}</style>\n'
    head_pos = _find_outside_scripts(doc, "</head>")
    if head_pos >= 0:
        doc = doc[:head_pos] + style_tag + doc[head_pos:]
    else:
        doc = style_tag + doc

    script_tag = f'<script id="v3-print-parity-js">{_PRINT_PARITY_JS}</script>\n'
    body_end = doc.rfind("</body>")
    if body_end >= 0:
        doc = doc[:body_end] + script_tag + doc[body_end:]
    else:
        doc = doc + "\n" + script_tag
    return doc


def _metric_definitions(payload: Mapping[str, Any]) -> str:
    """Keep totals, samples and their measurement notes together in the appendix."""
    rows = []
    for item in payload.get("metrics") or []:
        if not isinstance(item, Mapping):
            continue
        label = str(item.get("label") or "").strip()
        raw = item.get("value")
        if not label or isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
            continue
        value = str(raw).strip()
        if not re.match(r"^[+−-]?[0-9]", value):
            continue
        hint = str(item.get("hint") or "").strip()
        if _V3_DOCX_LEAK_RE.search(label + value + hint) or re.search(r"(?i)mcp|--[a-z]|-skill", label + value + hint):
            continue
        hint = (hint.replace("上游 patentCount 总数", "公开专利总数")
                .replace("上游近三月字段返回同值", "近三个月与当前在招数相同")
                .replace("上游返回", "公开的").replace("上游原始评分", "原始披露评分")
                .replace("接口", "数据源").replace("**", ""))
        rows.append(f'<tr><td>{_esc(label)}</td><td>{_esc(value)}</td><td>{_esc(hint or "—")}</td></tr>')
    if not rows:
        return ""
    subject = payload.get("subject") or {}
    name = subject.get("enterprise") if isinstance(subject, Mapping) else None
    subtitle = f' <span class="v2-appx-tag">{_esc(name)}</span>' if name else ""
    return (
        '<div id="metric-definitions" class="v2-appx-sub">'
        f'<h3 class="v2-appx-h">指标与统计口径{subtitle}</h3>'
        '<table class="v2-appx-tbl"><thead><tr><th>指标</th><th>报告值</th><th>口径说明</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def apply_institutional_html_flow(
    html_doc: str,
    payload: Optional[Mapping[str, Any]] = None,
    *,
    fallback_glossary: Sequence[Tuple[str, str]] = (),
) -> str:
    """Relocate Caliber/Hygiene/Glossary to bottom Scheme-A appendix AND inject Evidence-First 「数据洞察」 above exec-strip."""
    if not html_doc:
        return html_doc
    payload_map = payload if isinstance(payload, Mapping) else {}
    if 'id="v2-appendix"' in html_doc:
        return ensure_html_print_parity(_inject_data_insights_html(html_doc, payload_map))

    sections = _find_balanced_sections(html_doc)

    cal_data: Dict[str, Any] = {"data_scope": "", "reference_basis": "", "attention_points": []}
    hyg_data: Dict[str, Any] = {"raw": None, "clean": None, "dedup": None, "anomaly": None, "summary": "", "issues": []}
    gloss_items: List[Tuple[str, str]] = []

    remove_spans: List[Tuple[int, int]] = []
    for st, ed, blk in sections:
        hd = _section_heading_text(blk)
        low_head = blk[:240].lower()
        is_cal = ('id="v2-caliber"' in low_head or 'id="sec-caliber"' in low_head or hd == "口径与边界" or hd.startswith("口径与边界"))
        is_hyg = ('id="v2-hygiene"' in low_head or 'id="sec-hygiene"' in low_head or 'id="v2-issues"' in low_head or 'id="sec-issues"' in low_head or "数据问题发现以及处理方式" in hd or hd == "数据清洗与问题处理")
        is_glo = ('id="v2-glossary"' in low_head or 'id="sec-glossary"' in low_head or "指标口径与专业术语注释" in hd or "专业术语注释" in hd or hd.endswith("术语注释") or hd.endswith("术语表"))
        if is_cal:
            parsed = _parse_caliber_from_html(blk)
            if parsed["data_scope"] and not cal_data["data_scope"]:
                cal_data["data_scope"] = parsed["data_scope"]
            if parsed["reference_basis"] and not cal_data["reference_basis"]:
                cal_data["reference_basis"] = parsed["reference_basis"]
            if parsed["attention_points"] and not cal_data["attention_points"]:
                cal_data["attention_points"] = parsed["attention_points"]
            remove_spans.append((st, ed))
        elif is_hyg:
            parsed = _parse_hygiene_from_html(blk)
            for k in ("raw", "clean", "dedup", "anomaly", "summary"):
                if parsed.get(k) and not hyg_data.get(k):
                    hyg_data[k] = parsed[k]
            if parsed["issues"] and not hyg_data["issues"]:
                hyg_data["issues"] = parsed["issues"]
            remove_spans.append((st, ed))
        elif is_glo:
            parsed_g = _parse_glossary_from_html(blk)
            if parsed_g and not gloss_items:
                gloss_items = parsed_g
            remove_spans.append((st, ed))

    # Fallback fill from payload if any piece wasn't in HTML
    p_cal = _caliber_from_payload(payload_map)
    if not cal_data["data_scope"]:
        cal_data["data_scope"] = p_cal["data_scope"] or "基于本次查询命中之公开结构化记录与统计聚合。"
    if not cal_data["reference_basis"]:
        cal_data["reference_basis"] = p_cal["reference_basis"] or "公开工商、监管公示及权威行业数据来源。"
    if not cal_data["attention_points"]:
        cal_data["attention_points"] = p_cal["attention_points"]

    p_hyg = _hygiene_from_payload(payload_map)
    for k in ("raw", "clean", "dedup", "anomaly", "summary"):
        if not hyg_data.get(k) and p_hyg.get(k):
            hyg_data[k] = p_hyg[k]
    if not hyg_data["issues"] and p_hyg["issues"]:
        hyg_data["issues"] = p_hyg["issues"]

    if not gloss_items and fallback_glossary:
        gloss_items = [(str(t), str(d)) for t, d in fallback_glossary]

    # Remove extracted methodology/glossary sections from original positions
    doc = html_doc
    for st, ed in sorted(remove_spans, reverse=True):
        doc = doc[:st] + doc[ed:]

    # Remove redundant top compliance/boundary/hygiene notice banners
    doc = re.sub(
        r'<div\s+class="notice"[^>]*>\s*<strong>[^<]*(?:合规与边界|边界声明|口径声明|方法论声明|数据问题发现以及处理方式|数据清洗与问题处理)[^<]*</strong>.*?</div>',
        "",
        doc,
        flags=re.I | re.S,
    )

    # Clean up empty .v2-shell-block wrappers left after removing bottom glossary
    doc = re.sub(r'<div\s+class="v2-shell-block"\s*>\s*</div>', "", doc, flags=re.I)

    # Clean up old quicknav links to caliber/hygiene/issues/glossary and point cleanly to #v2-appendix
    doc = re.sub(r'<a[^>]*href="#(?:v2|sec)-(?:caliber|hygiene|issues)"[^>]*>.*?</a>', "", doc, flags=re.I | re.S)
    if re.search(r'href="#(?:v2|sec)-glossary"', doc, re.I):
        doc = re.sub(
            r'<a([^>]*)href="#(?:v2|sec)-glossary"([^>]*)>.*?</a>',
            r'<a\1href="#v2-appendix"\2>附录备注（口径·术语）</a>',
            doc,
            count=1,
            flags=re.I | re.S,
        )
    elif 'class="v2-quicknav"' in doc and 'href="#v2-appendix"' not in doc:
        doc = re.sub(
            r'(<nav[^>]*class="[^"]*v2-quicknav[^"]*"[^>]*>.*?)(</nav>)',
            r'\1<a href="#v2-appendix">附录备注（口径·术语）</a>\2',
            doc,
            count=1,
            flags=re.I | re.S,
        )

    # Renumber remaining business sections cleanly 01, 02, 03...
    doc = _renumber_business_sections(doc)

    # Build Directly Expanded Compact Bottom Appendix (ONLY 口径与边界 + 指标口径与专业术语注释)
    cal_rows = [
        f'<tr><td class="kcol">数据范围</td><td>{cal_data["data_scope"]}</td></tr>',
        f'<tr><td class="kcol">参考依据</td><td>{cal_data["reference_basis"]}</td></tr>',
    ]
    if cal_data["attention_points"]:
        attn_divs = "".join(
            f'<div class="bv-attn-item">{pt}</div>' for pt in cal_data["attention_points"] if _strip_tags(pt)
        )
        if attn_divs:
            cal_rows.append(
                f'<tr><td class="kcol">需要注意的点</td><td><div class="v2-appx-attn-list bv-attn-grid">{attn_divs}</div></td></tr>'
            )

    cal_block = (
        '<div class="v2-appx-sub bv-bento-caliber" id="v2-caliber">'
        '<h3 class="v2-appx-h">附注一 · 口径与边界 <span class="v2-appx-tag">数据范围 · 参考依据</span></h3>'
        f'<table class="v2-appx-tbl"><tbody>{"".join(cal_rows)}</tbody></table>'
        '</div>'
    )

    metric_block = _metric_definitions(payload_map)
    gloss_block = ""
    if gloss_items:
        g_rows = "".join(
            f'<tr class="bv-gloss-item"><td class="gterm">{_esc(t)}</td><td>{_esc(d)}</td></tr>'
            for t, d in gloss_items
        )
        gloss_block = (
            '<div class="v2-appx-sub" id="v2-glossary">'
            '<h3 class="v2-appx-h">附注二 · 指标口径与专业术语注释 <span class="v2-appx-tag">术语释义</span></h3>'
            f'<table class="v2-appx-gloss-tbl"><tbody>{g_rows}</tbody></table>'
            '</div>'
        )

    # Header bar concise digest (ONLY 口径与边界 + 指标口径与专业术语注释)
    digest_bits = ["口径与边界"]
    if metric_block:
        digest_bits.append("指标与统计口径")
    if gloss_items:
        digest_bits.append(f"指标口径与专业术语注释（{len(gloss_items)} 项）")

    appendix_html = (
        '<div class="v2-appendix-wrap">'
        '<section class="v2-appendix-box" id="v2-appendix" aria-label="附录备注">'
        '<div class="v2-appx-head">'
        f'<span class="v2-appx-sum-left"><span class="v2-appx-pill">附录备注</span>'
        f'<span class="v2-appx-sum-txt">{" · ".join(digest_bits)}</span></span>'
        '</div>'
        f'<div class="v2-appx-body">{cal_block}{metric_block}{gloss_block}</div>'
        '</section>'
        '</div>'
    )

    # Inject CSS into </head> (first </head> is always before body scripts)
    if "v2-appendix-box" not in doc:
        head_pos = _find_outside_scripts(doc, "</head>")
        if head_pos >= 0:
            doc = doc[:head_pos] + f"<style>{_APPENDIX_CSS}</style>\n" + doc[head_pos:]
        else:
            doc = f"<style>{_APPENDIX_CSS}</style>\n" + doc

    # Insert appendix strictly OUTSIDE <script>/<style> right before footer / </main> / first body <script> / final </body>
    ins_pos = _find_outside_scripts(doc, '<footer class="v2-print-footer"')
    if ins_pos < 0:
        ins_pos = _find_outside_scripts(doc, "<footer", last=True)
    if ins_pos < 0:
        ins_pos = _find_outside_scripts(doc, "</main>", last=True)
    if ins_pos < 0:
        body_open = _find_outside_scripts(doc, "<body")
        m_sc = re.search(r"<script\b", doc[body_open if body_open >= 0 else 0:], flags=re.I)
        if m_sc:
            ins_pos = (body_open if body_open >= 0 else 0) + m_sc.start()
    if ins_pos < 0:
        ins_pos = doc.rfind("</body>")

    if ins_pos >= 0:
        doc = doc[:ins_pos] + appendix_html + "\n" + doc[ins_pos:]
    else:
        doc = doc + "\n" + appendix_html

    # Inject Evidence-First 「数据洞察」 panel strictly ABOVE <section class="exec-strip">
    doc = _inject_data_insights_html(doc, payload_map)
    # Inject universal @media print + beforeprint parity pack so browser Print-to-PDF matches expanded HTML
    doc = ensure_html_print_parity(doc)
    return doc


def _is_appendix_heading_text(raw_heading: str) -> Optional[str]:
    """Return appendix category ('caliber', 'hygiene', 'glossary', 'combined') if heading is pure appendix, else None."""
    # Strip markdown ## and leading Chinese/Arabic numbering
    t = re.sub(r"^#+\s*", "", raw_heading).strip()
    t = re.sub(r"^(?:第[一二三四五六七八九十百]+[章节]\s*|[一二三四五六七八九十]+、|\d{1,2}[\.、\s]+|附[录注][一二三四五\d]*[：:、.\s]*)", "", t).strip()
    if t.startswith("口径与边界") and "核心量化" not in t and "核心概览" not in t:
        if "数据问题" in t or "数据清洗" in t:
            return "combined"
        return "caliber"
    if t.startswith("数据问题发现") or t.startswith("数据清洗与"):
        return "hygiene"
    if t.startswith("指标口径与专业术语") or t.startswith("专业术语注释") or t.startswith("关键指标与术语") or t in ("术语注释", "术语表", "附录备注"):
        return "glossary"
    return None


_REDUNDANT_EXEC_HEADING_RE = re.compile(
    r"^(?:第[一二三四五六七八九十]+章\s*|[一二三四五六七八九十]+、\s*|\d{1,2}[\.、\s]+)?"
    r"(?:.*核心(?:决策|竞争|尽调|舆情|评审|审计|出海|政策|申报|准入|对比|合规审计)?研判"
    r"(?:摘要|结论|与竞争结构分析|与竞争格局|与申报策略|与优先行动|与处置建议)?|"
    r".*(?:核心研判|核心结论摘要|四维先行研判|先行研判|政策承接力核心研判|产业政策核心研判|"
    r"业态格局核心研判|合规审计核心研判|下游买家核心研判|竞争力核心研判|横向对标核心研判|"
    r"精准拓客核心研判|品类选品核心研判与竞争格局))$"
)

_MIXED_EXEC_HEADING_RE = re.compile(
    r"^(?:[一二三四五六七八九十]+、\s*)?"
    r"(?:精准拓客核心研判与买方四维图表|多企出海实力对照与核心研判|买方开发漏斗、直客提纯与核心研判|"
    r"核心决策研判摘要)$"
)


def _is_redundant_exec_heading(raw_heading: str) -> bool:
    t = re.sub(r"^#+\s*", "", raw_heading or "").strip()
    if not t or any(
        k in t
        for k in (
            "指标",
            "概览",
            "矩阵",
            "闸口",
            "风险时效",
            "选址优胜研判",
            "竞争扩张研判",
            "防线深度研判",
            "周期复购与潜在商机",
            "可行性研判",
            "战略研判",
        )
    ):
        return False
    return bool(_REDUNDANT_EXEC_HEADING_RE.match(t))


def _is_summary_card_table(tbl_el) -> bool:
    """Return True if a DOCX <w:tbl> is solely an executive summary callout card / verdict table (not a real data or KPI table)."""
    from docx.oxml.ns import qn

    if tbl_el.find(".//" + qn("w:drawing")) is not None:
        return False
    rows = list(tbl_el.findall(qn("w:tr")))
    if not rows:
        return False
    first_tcs = rows[0].findall(qn("w:tc"))
    ncols = len(first_tcs)
    nrows = len(rows)
    if nrows == 1 and ncols == 1:
        return True
    first_row_txt = " ".join("".join(t.text or "" for t in tc.iter(qn("w:t"))).strip() for tc in first_tcs)
    if any(k in first_row_txt for k in ("研判标签", "核心研判主题", "核心研判维度")):
        return True
    if nrows <= 3 and ncols == 2:
        cell_txts = [
            "".join(t.text or "" for t in tc.iter(qn("w:t"))).strip()
            for r in rows
            for tc in r.findall(qn("w:tc"))
        ]
        non_empty = [ct for ct in cell_txts if ct]
        if non_empty and all(ct.startswith(("【", "[", "核心研判")) for ct in non_empty):
            return True
    return False


def _strip_md_hygiene_subblocks(body_lines: List[str]) -> List[str]:
    """Remove any nested `### 数据问题发现以及处理方式` / `### 数据清洗与...` sub-section from markdown body lines."""
    out: List[str] = []
    skipping = False
    for ln in body_lines:
        s = ln.strip()
        if s.startswith("### "):
            sub_k = _is_appendix_heading_text(s)
            if sub_k == "hygiene":
                skipping = True
                continue
            skipping = False
        if not skipping:
            out.append(ln)
    return out


def apply_institutional_md_flow(md_text: str, payload: Optional[Mapping[str, Any]] = None) -> str:
    """Reorder Brief Markdown (only 口径与边界 + 指标口径与专业术语注释 in bottom appendix), replace redundant exec summary with 「数据洞察」."""
    if not md_text:
        return md_text

    ins_md = ""
    if isinstance(payload, Mapping):
        try:
            from data_insights_engine import build_data_insights, render_data_insights_md
            items = build_data_insights(payload)
            ins_md = render_data_insights_md(items)
        except Exception:
            ins_md = ""

    lines = md_text.splitlines()
    preamble: List[str] = []
    sections: List[Tuple[str, List[str]]] = []
    cur_head: Optional[str] = None
    cur_body: List[str] = []

    for ln in lines:
        if ln.startswith("## "):
            if cur_head is not None:
                sections.append((cur_head, cur_body))
            cur_head = ln
            cur_body = []
        else:
            if cur_head is None:
                preamble.append(ln)
            else:
                cur_body.append(ln)
    if cur_head is not None:
        sections.append((cur_head, cur_body))

    if not sections:
        return (md_text.rstrip() + "\n\n" + ins_md) if (ins_md and "## 数据洞察" not in md_text) else md_text

    main_secs: List[Tuple[str, List[str]]] = []
    appx_secs: List[Tuple[str, str, List[str]]] = []
    already_has_appx_block = False

    for head, body in sections:
        if head.strip().startswith("## 数据洞察"):
            continue
        if head.strip().startswith("## 附录备注"):
            already_has_appx_block = True
            cleaned_head = "## 附录备注（口径与边界 · 指标口径与专业术语注释）"
            main_secs.append((cleaned_head, _strip_md_hygiene_subblocks(body)))
            continue
        kind = _is_appendix_heading_text(head)
        if kind == "hygiene":
            # Omit 数据问题发现以及处理方式 from visible report appendices
            continue
        if kind and not already_has_appx_block:
            appx_secs.append((kind, head, _strip_md_hygiene_subblocks(body)))
            continue
        # Drop pure-prose redundant executive verdict section when replacing with one-sentence 数据洞察
        body_joined = "\n".join(body)
        has_table = "| ---" in body_joined or "|---" in body_joined
        if ins_md and not has_table and _is_redundant_exec_heading(head):
            continue
        main_secs.append((head, _strip_md_hygiene_subblocks(body)))

    out_lines: List[str] = list(preamble)
    if out_lines and out_lines[-1].strip():
        out_lines.append("")

    if ins_md:
        out_lines.extend(ins_md.rstrip().splitlines())
        out_lines.append("")

    cn_idx = 0
    for head, body in main_secs:
        if head.strip().startswith("## 附录备注"):
            out_lines.append(head)
            out_lines.extend(body)
            if out_lines and out_lines[-1].strip():
                out_lines.append("")
            continue
        m_cn = re.match(r"^##\s+[一二三四五六七八九十]+、\s*(.+)$", head)
        m_ar = re.match(r"^##\s+\d{1,2}[\.、\s]+(.+)$", head)
        if m_cn and cn_idx < len(_CN_NUMS):
            head_new = f"## {_CN_NUMS[cn_idx]}、{m_cn.group(1).strip()}"
            cn_idx += 1
        elif m_ar:
            cn_idx += 1
            head_new = f"## {cn_idx}. {m_ar.group(1).strip()}"
        else:
            head_new = head
        out_lines.append(head_new)
        out_lines.extend(body)
        if out_lines and out_lines[-1].strip():
            out_lines.append("")

    if appx_secs:
        order_rank = {"caliber": 1, "combined": 2, "glossary": 3}
        appx_secs.sort(key=lambda x: order_rank.get(x[0], 9))
        has_gloss = any(k == "glossary" for k, _, _ in appx_secs)
        out_lines.append(
            "## 附录备注（口径与边界 · 指标口径与专业术语注释）"
            if has_gloss
            else "## 附录备注（口径与边界）"
        )
        out_lines.append("")
        for kind, head, body in appx_secs:
            clean_title = re.sub(
                r"^##\s*(?:第[一二三四五六七八九十]+[章节]\s*|[一二三四五六七八九十]+、|\d{1,2}[\.、\s]+|附录[一二三\d]*[：:、.\s]*)",
                "",
                head,
            ).strip()
            if kind == "combined":
                clean_title = "口径与边界"
            out_lines.append(f"### {clean_title}")
            out_lines.extend(body)
            if out_lines and out_lines[-1].strip():
                out_lines.append("")

    return "\n".join(out_lines).rstrip() + "\n"


def normalize_docx_typography(doc: Any, font_name: str = "微软雅黑") -> bool:
    """Eliminate WPS/Word/LibreOffice CJK glyph distortion & font mixing across the entire .docx package.

    Fixes all 5 OOXML layers:
      1. `styles.xml` `docDefaults`: strips `*Theme` attrs, locks `ascii/hAnsi/eastAsia/cs` to `font_name`,
         sets `w:hint="eastAsia"`, and changes poisonous `w:lang w:eastAsia="en-US"` -> `"zh-CN"`.
      2. All `<w:style>` entries in `styles.xml` (`Normal`, `Heading1..9`, `Header`, `Footer`, etc.).
      3. `word/theme/theme1.xml`: replaces empty `<a:ea>` and Japanese `ＭＳ 明朝`/`ＭＳ ゴシック`
         with `font_name` so even theme fallbacks stay uniform Simplified Chinese.
      4. `word/fontTable.xml`: registers `微软雅黑` with GB2312 charset (`86`) and `PingFang SC` altName
         for clean cross-platform Windows + macOS (Word / WPS / LibreOffice) rendering.
      5. Every `<w:r>` across body paragraphs, tables, headers, and footers: sets explicit `<w:rFonts>`
         (preserving intentional monospace ascii fonts while locking `eastAsia`), syncs `<w:szCs>` to `<w:sz>`
         and `<w:bCs>` to `<w:b>`, and sets `w:lang w:eastAsia="zh-CN"`.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    theme_attrs = (
        qn("w:asciiTheme"),
        qn("w:eastAsiaTheme"),
        qn("w:hAnsiTheme"),
        qn("w:cstheme"),
    )
    mono_names = ("menlo", "consolas", "courier new", "sf mono", "monaco", "dejavu sans mono")

    def _patch_rfonts(rpr_el, *, preserve_mono: bool = True) -> None:
        rf = rpr_el.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rstyle = rpr_el.find(qn("w:rStyle"))
            if rstyle is not None:
                rstyle.addnext(rf)
            else:
                rpr_el.insert(0, rf)
        for ta in theme_attrs:
            if ta in rf.attrib:
                del rf.attrib[ta]
        cur_ascii = (rf.attrib.get(qn("w:ascii")) or "").strip()
        keep_mono = preserve_mono and cur_ascii.lower() in mono_names
        rf.set(qn("w:ascii"), cur_ascii if keep_mono else font_name)
        rf.set(qn("w:hAnsi"), cur_ascii if keep_mono else font_name)
        rf.set(qn("w:eastAsia"), font_name)
        rf.set(qn("w:cs"), font_name)
        rf.set(qn("w:hint"), "eastAsia")

    def _patch_lang(rpr_el, *, force_create: bool = False) -> None:
        lg = rpr_el.find(qn("w:lang"))
        if lg is None:
            if not force_create:
                return
            lg = OxmlElement("w:lang")
            rpr_el.append(lg)
        lg.set(qn("w:val"), "en-US")
        lg.set(qn("w:eastAsia"), "zh-CN")
        if qn("w:bidi") not in lg.attrib:
            lg.set(qn("w:bidi"), "ar-SA")

    # 1. styles.xml: docDefaults + every style
    styles_el = getattr(getattr(doc, "styles", None), "element", None)
    if styles_el is not None:
        dd = styles_el.find(qn("w:docDefaults"))
        if dd is None:
            dd = OxmlElement("w:docDefaults")
            styles_el.insert(0, dd)
        rpr_def = dd.find(qn("w:rPrDefault"))
        if rpr_def is None:
            rpr_def = OxmlElement("w:rPrDefault")
            dd.insert(0, rpr_def)
        rpr = rpr_def.find(qn("w:rPr"))
        if rpr is None:
            rpr = OxmlElement("w:rPr")
            rpr_def.append(rpr)
        _patch_rfonts(rpr, preserve_mono=False)
        _patch_lang(rpr, force_create=True)

        for st in styles_el.findall(qn("w:style")):
            sid = st.attrib.get(qn("w:styleId")) or ""
            srpr = st.find(qn("w:rPr"))
            if sid in ("Normal", "Heading1", "Heading2", "Heading3", "Header", "Footer"):
                if srpr is None:
                    srpr = OxmlElement("w:rPr")
                    st.append(srpr)
                _patch_rfonts(srpr, preserve_mono=False)
                _patch_lang(srpr, force_create=True)
            elif srpr is not None:
                if srpr.find(qn("w:rFonts")) is not None:
                    _patch_rfonts(srpr, preserve_mono=True)
                _patch_lang(srpr, force_create=False)

    # 2. theme1.xml (replace Japanese MS Mincho/Gothic & empty <a:ea> with font_name, preserving all OOXML nsmap prefixes via lxml)
    try:
        from lxml import etree as _LET

        A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
        for rel in doc.part.rels.values():
            if "theme" in (rel.reltype or "").lower():
                tpart = rel.target_part
                blob = getattr(tpart, "_blob", None)
                if blob:
                    troot = _LET.fromstring(blob)
                    changed_theme = False
                    for tag_name in ("majorFont", "minorFont"):
                        for fn_el in troot.iter(f"{{{A_NS}}}{tag_name}"):
                            lat = fn_el.find(f"{{{A_NS}}}latin")
                            if lat is not None:
                                lat.set("typeface", font_name)
                                changed_theme = True
                            ea = fn_el.find(f"{{{A_NS}}}ea")
                            if ea is not None:
                                ea.set("typeface", font_name)
                                changed_theme = True
                            for f_el in fn_el.findall(f"{{{A_NS}}}font"):
                                if f_el.attrib.get("script") in ("Hans", "Hant", "Jpan", "Hang"):
                                    f_el.set("typeface", font_name)
                                    changed_theme = True
                    if changed_theme:
                        tpart._blob = _LET.tostring(troot, encoding="UTF-8", xml_declaration=True, standalone=True)
    except Exception:
        pass

    # 2b. fontTable.xml: register 微软雅黑 with canonical Simplified-Chinese swiss metrics (preserving mc:Ignorable w14 nsmap via lxml)
    try:
        from lxml import etree as _LET

        W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        for rel in doc.part.rels.values():
            if "fonttable" in (rel.reltype or "").lower():
                fpart = rel.target_part
                blob = getattr(fpart, "_blob", None)
                if blob:
                    froot = _LET.fromstring(blob)
                    alt_val = "Microsoft YaHei,PingFang SC,Heiti SC,Hiragino Sans GB,Noto Sans CJK SC,Noto Sans SC,Source Han Sans SC,WenQuanYi Micro Hei"
                    target_fe = None
                    for el in froot.findall(f"{{{W_NS}}}font"):
                        if el.attrib.get(f"{{{W_NS}}}name") == font_name:
                            target_fe = el
                            break
                    changed_ft = False
                    if target_fe is None:
                        target_fe = _LET.SubElement(froot, f"{{{W_NS}}}font", {f"{{{W_NS}}}name": font_name})
                        _LET.SubElement(target_fe, f"{{{W_NS}}}altName", {f"{{{W_NS}}}val": alt_val})
                        _LET.SubElement(target_fe, f"{{{W_NS}}}panose1", {f"{{{W_NS}}}val": "020B0503020204020204"})
                        _LET.SubElement(target_fe, f"{{{W_NS}}}charset", {f"{{{W_NS}}}val": "86"})
                        _LET.SubElement(target_fe, f"{{{W_NS}}}family", {f"{{{W_NS}}}val": "swiss"})
                        _LET.SubElement(target_fe, f"{{{W_NS}}}pitch", {f"{{{W_NS}}}val": "variable"})
                        _LET.SubElement(target_fe, f"{{{W_NS}}}sig", {
                            f"{{{W_NS}}}usb0": "80000287",
                            f"{{{W_NS}}}usb1": "2ACF3C50",
                            f"{{{W_NS}}}usb2": "00000016",
                            f"{{{W_NS}}}usb3": "00000000",
                            f"{{{W_NS}}}csb0": "0004001F",
                            f"{{{W_NS}}}csb1": "00000000",
                        })
                        changed_ft = True
                    else:
                        alt_el = target_fe.find(f"{{{W_NS}}}altName")
                        if alt_el is None:
                            alt_el = _LET.Element(f"{{{W_NS}}}altName", {f"{{{W_NS}}}val": alt_val})
                            target_fe.insert(0, alt_el)
                            changed_ft = True
                        elif alt_el.attrib.get(f"{{{W_NS}}}val") != alt_val:
                            alt_el.set(f"{{{W_NS}}}val", alt_val)
                            changed_ft = True
                    if changed_ft:
                        fpart._blob = _LET.tostring(froot, encoding="UTF-8", xml_declaration=True, standalone=True)
    except Exception:
        pass

    # 3. Every <w:r> and <w:rPr> in body + all section headers & footers (including pPr/rPr & empty runs!)
    roots_to_walk: List[Any] = [doc.element.body]
    try:
        for sec in doc.sections:
            for hf in (
                sec.header,
                sec.footer,
                sec.first_page_header,
                sec.first_page_footer,
                sec.even_page_header,
                sec.even_page_footer,
            ):
                if hf is not None and not hf.is_linked_to_previous:
                    roots_to_walk.append(hf._element)
    except Exception:
        pass

    for root_el in roots_to_walk:
        # Sweep any stray <w:rFonts> inside <w:pPr><w:rPr> or empty runs (e.g. PingFang SC remnants)
        for rpr_any in root_el.iter(qn("w:rPr")):
            if rpr_any.find(qn("w:rFonts")) is not None:
                _patch_rfonts(rpr_any, preserve_mono=True)
                _patch_lang(rpr_any, force_create=False)
        for r in root_el.iter(qn("w:r")):
            if r.find(qn("w:t")) is None and r.find(qn("w:fldChar")) is None and r.find(qn("w:instrText")) is None:
                continue
            rpr = r.find(qn("w:rPr"))
            if rpr is None:
                rpr = OxmlElement("w:rPr")
                r.insert(0, rpr)
            _patch_rfonts(rpr, preserve_mono=True)
            _patch_lang(rpr, force_create=False)
            sz_el = rpr.find(qn("w:sz"))
            if sz_el is not None:
                sz_val = sz_el.attrib.get(qn("w:val"))
                if sz_val:
                    szcs = rpr.find(qn("w:szCs"))
                    if szcs is None:
                        szcs = OxmlElement("w:szCs")
                        sz_el.addnext(szcs)
                    szcs.set(qn("w:val"), sz_val)
            b_el = rpr.find(qn("w:b"))
            if b_el is not None:
                bcs = rpr.find(qn("w:bCs"))
                if bcs is None:
                    bcs = OxmlElement("w:bCs")
                    b_el.addnext(bcs)
                b_val = b_el.attrib.get(qn("w:val"))
                if b_val is not None:
                    bcs.set(qn("w:val"), b_val)
                elif qn("w:val") in bcs.attrib:
                    del bcs.attrib[qn("w:val")]

    # 4. Canonicalize ECMA-376 OOXML property child-element ordering across tblPr, trPr, tcPr, pPr, and rPr
    w_prefix = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    schema_orders = {
        f"{w_prefix}tblPr": {
            name: idx
            for idx, name in enumerate((
                "tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize", "tblStyleColBandSize",
                "tblW", "jc", "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout", "tblCellMar",
                "tblLook", "tblCaption", "tblDescription", "tblPrChange",
            ))
        },
        f"{w_prefix}trPr": {
            name: idx
            for idx, name in enumerate((
                "cnfStyle", "divId", "gridBefore", "gridAfter", "wBefore", "wAfter", "cantSplit", "trHeight",
                "tblHeader", "tblCellSpacing", "jc", "hidden", "ins", "del", "trPrChange",
            ))
        },
        f"{w_prefix}tcPr": {
            name: idx
            for idx, name in enumerate((
                "cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd", "noWrap", "tcMar",
                "textDirection", "tcFitText", "vAlign", "hideMark", "headers", "cellIns", "cellDel", "cellMerge", "tcPrChange",
            ))
        },
        f"{w_prefix}pPr": {
            name: idx
            for idx, name in enumerate((
                "pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
                "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
                "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
                "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap",
                "jc", "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle",
                "rPr", "sectPr", "pPrChange",
            ))
        },
        f"{w_prefix}rPr": {
            name: idx
            for idx, name in enumerate((
                "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike",
                "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden",
                "color", "spacing", "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
                "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout",
                "specVanish", "oMath", "rPrChange",
            ))
        },
        f"{w_prefix}tblBorders": {
            name: idx
            for idx, name in enumerate(("top", "start", "left", "bottom", "end", "right", "insideH", "insideV"))
        },
        f"{w_prefix}tcBorders": {
            name: idx
            for idx, name in enumerate(("top", "start", "left", "bottom", "end", "right", "insideH", "insideV", "tl2br", "tr2bl"))
        },
        f"{w_prefix}pBdr": {
            name: idx
            for idx, name in enumerate(("top", "left", "bottom", "right", "between", "bar"))
        },
        f"{w_prefix}tcMar": {
            name: idx
            for idx, name in enumerate(("top", "start", "left", "bottom", "end", "right"))
        },
        f"{w_prefix}tblCellMar": {
            name: idx
            for idx, name in enumerate(("top", "start", "left", "bottom", "end", "right"))
        },
    }
    for root_el in roots_to_walk:
        for prop_tag, rank_map in schema_orders.items():
            for prop_el in root_el.iter(prop_tag):
                kids = list(prop_el)
                if len(kids) <= 1:
                    continue
                sorted_kids = sorted(
                    enumerate(kids),
                    key=lambda pair: (rank_map.get(pair[1].tag.split("}")[-1], 999), pair[0]),
                )
                if any(orig_i != new_i for new_i, (orig_i, _) in enumerate(sorted_kids)):
                    for _, ch_el in sorted_kids:
                        prop_el.remove(ch_el)
                        prop_el.append(ch_el)

    return True


_COVER_BG_PNG_CACHE: Optional[bytes] = None


def _render_executive_cover_bg_png_stdlib() -> bytes:
    """Zero-dependency pure-Python (struct + zlib) fallback rendering an 840x1188 full-bleed A4 hardcover PNG."""
    import struct
    import zlib

    W, H = 840, 1188
    horizon_y = 696
    gold = bytes((212, 175, 106))
    cobalt = bytes((26, 111, 209))
    gold_w = 216
    top_row = b"\x00" + gold * gold_w + cobalt * (W - gold_w)
    horiz_row = b"\x00" + gold * W
    spine_w = 26

    rows = []
    for y in range(H):
        if y < 22 or y >= H - 18:
            rows.append(top_row)
            continue
        if abs(y - horizon_y) <= 1:
            rows.append(horiz_row)
            continue
        if y < horizon_y:
            t = y / float(horizon_y)
            if t < 0.55:
                u = t / 0.55
                r, g, b = int(11 + 3 * u), int(37 + 10 * u), int(69 + 21 * u)
            else:
                u = (t - 0.55) / 0.45
                r, g, b = int(14 - 4 * u), int(47 - 15 * u), int(90 - 28 * u)
        else:
            u = (y - horizon_y) / float(H - horizon_y)
            r, g, b = int(7 - 2 * u), int(25 - 7 * u), int(49 - 12 * u)
        # Subtle spine depth gradient on left 26px
        left_px = bytearray()
        for x in range(spine_w):
            a = 0.31 * ((1.0 - x / float(spine_w)) ** 1.6)
            left_px.extend((int(r * (1.0 - a) + 2 * a), int(g * (1.0 - a) + 8 * a), int(b * (1.0 - a) + 20 * a)))
        rows.append(b"\x00" + bytes(left_px) + bytes((r, g, b)) * (W - spine_w))

    raw = b"".join(rows)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, level=6))
        + _chunk(b"IEND", b"")
    )


def render_executive_cover_bg_png() -> bytes:
    """Render crisp full-bleed deep-navy & gold A4 hardcover artwork (Pillow primary + pure-Python stdlib fallback)."""
    global _COVER_BG_PNG_CACHE
    if _COVER_BG_PNG_CACHE is not None:
        return _COVER_BG_PNG_CACHE
    try:
        import io
        from PIL import Image, ImageDraw
    except Exception:
        _COVER_BG_PNG_CACHE = _render_executive_cover_bg_png_stdlib()
        return _COVER_BG_PNG_CACHE

    W, H = 1680, 2376
    img = Image.new("RGBA", (W, H), (11, 37, 69, 255))
    draw = ImageDraw.Draw(img, "RGBA")

    # Upper hardcover stage vertical navy gradient (#0B2545 -> #0E2F5A -> #0A203E, y=0..1392 = 17.4cm)
    horizon_y = 1392
    for y in range(0, horizon_y):
        t = y / float(horizon_y)
        if t < 0.55:
            u = t / 0.55
            r = int(11 + (14 - 11) * u)
            g = int(37 + (47 - 37) * u)
            b = int(69 + (90 - 69) * u)
        else:
            u = (t - 0.55) / 0.45
            r = int(14 + (10 - 14) * u)
            g = int(47 + (32 - 47) * u)
            b = int(90 + (62 - 90) * u)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    # Lower darker colophon panel (y=1392..2376, i.e. 17.4..29.7cm): #071931 -> #051225
    for y in range(horizon_y, H):
        u = (y - horizon_y) / float(H - horizon_y)
        r = int(7 + (5 - 7) * u)
        g = int(25 + (18 - 25) * u)
        b = int(49 + (37 - 49) * u)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    # Architectural concentric rings, subtle diagonals & spine shadow via true RGBA alpha_composite (whisper-subtle!)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay, "RGBA")
    cx, cy = 1520, 380
    for rad, col, w in (
        (720, (56, 189, 248, 22), 3),
        (500, (212, 175, 106, 26), 3),
        (320, (147, 197, 253, 22), 2),
    ):
        odraw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=col, width=w)
    odraw.line([(1000, 0), (1680, 680)], fill=(147, 197, 253, 18), width=2)
    odraw.line([(1160, 0), (1680, 520)], fill=(212, 175, 106, 20), width=2)
    for x in range(52):
        alpha = int(80 * (1.0 - x / 52.0) ** 1.6)
        odraw.line([(x, 0), (x, H)], fill=(2, 8, 20, alpha))
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img, "RGBA")

    # Champagne-gold horizon rule separating upper title stage and lower colophon panel
    draw.rectangle([0, horizon_y - 2, W, horizon_y + 2], fill=(212, 175, 106, 255))

    # Top & bottom edge-to-edge dual-tone institutional ribbon (Gold 5.4cm + Cobalt 15.6cm)
    draw.rectangle([0, 0, 432, 44], fill=(212, 175, 106, 255))
    draw.rectangle([432, 0, W, 44], fill=(26, 111, 209, 255))
    draw.rectangle([0, H - 36, 432, H], fill=(212, 175, 106, 255))
    draw.rectangle([432, H - 36, W, H], fill=(26, 111, 209, 255))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    _COVER_BG_PNG_CACHE = buf.getvalue()
    return _COVER_BG_PNG_CACHE


def _attach_cover_bg_anchor(paragraph: Any, bg_png_bytes: bytes) -> None:
    """Attach behind-text full-bleed A4 (21.0x29.7cm) floating background anchored at page (0,0) with 0 flow height."""
    import io
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    from docx.shared import Cm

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
        '</wp:anchor>'
    )
    if extent is not None:
        extent.set("cx", "7560000")   # 21.0 cm exact in EMU
        extent.set("cy", "10692000")  # 29.7 cm exact in EMU
        anchor.append(extent)
    anchor.append(parse_xml(f'<wp:effectExtent {nsdecls("wp")} l="0" t="0" r="0" b="0"/>'))
    anchor.append(parse_xml(f'<wp:wrapNone {nsdecls("wp")}/>'))
    if doc_pr is not None:
        doc_pr.set("name", "ExecutiveBookCoverBg")
        anchor.append(doc_pr)
    if c_nv is not None:
        anchor.append(c_nv)
    if graphic is not None:
        anchor.append(graphic)
    drawing.remove(inline)
    drawing.append(anchor)


def ensure_docx_executive_cover(
    doc: Any,
    payload: Optional[Mapping[str, Any]] = None,
    *,
    extra_meta: Optional[Mapping[str, str]] = None,
) -> bool:
    """Ensure every Word deliverable has a dedicated full-bleed hardcover book-style A4 standalone Cover Page (Page 1).

    - If Page 1 already hosts a full-bleed A4 cover artwork (`wp:extent cy > 7,000,000`), preserves it untouched.
    - Otherwise extracts rich scenario metadata from any existing top banner & payload, strips only the old compact
      banner (preserving all real KPI summary tables cleanly on Page 2), suppresses header/footer on Page 1 via
      `different_first_page_header_footer = True`, and prepends a locked 1-page full-bleed A4 institutional cover.
    """
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_BREAK, WD_LINE_SPACING
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls, qn
    from docx.shared import Cm, Pt, RGBColor

    body = doc.element.body
    children = list(body)
    if not children:
        return False

    wp_ns = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
    # 1. Skip if a Plan-A native vector institutional cover or full-bleed A4 cover artwork already exists
    for bm in body.iter(qn("w:bookmarkStart")):
        if bm.attrib.get(qn("w:name")) == "_PLAN_A_INSTITUTIONAL_COVER":
            return False
    for ch in children[:8]:
        for ext in ch.iter(f"{wp_ns}extent"):
            if int(ext.attrib.get("cy", "0")) > 7000000:
                return False

    def _el_txt(el) -> str:
        return "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()

    def _is_dark_banner_tbl(tbl_el) -> bool:
        if tbl_el.tag != qn("w:tbl"):
            return False
        trs = tbl_el.findall(qn("w:tr"))
        if not trs or len(trs) > 2:
            return False
        if len(trs[0].findall(qn("w:tc"))) != 1:
            return False
        shds = [str(s.attrib.get(qn("w:fill"), "")).upper() for s in trs[0].iter(qn("w:shd"))]
        dark_fills = {"0B2545", "0F2744", "0B3768", "0F3A6E", "102A43", "0F172A", "1E3A5F", "071A33", "12355B", "163A63", "0C2D57"}
        return any(sf in dark_fills for sf in shds)

    def _is_yellow_notice_tbl(tbl_el) -> bool:
        if tbl_el.tag != qn("w:tbl"):
            return False
        trs = tbl_el.findall(qn("w:tr"))
        if len(trs) != 1 or len(trs[0].findall(qn("w:tc"))) != 1:
            return False
        shds = [str(s.attrib.get(qn("w:fill"), "")).upper() for s in trs[0].iter(qn("w:shd"))]
        txt = _el_txt(tbl_el)
        return any(sf in ("FEF3C7", "FFFBEB", "FFF7ED", "FEF9C3") for sf in shds) and ("合规与边界" in txt or "免责" in txt)

    # 2. Identify old prefix elements before 「数据洞察」 / 「一、」
    anchor_idx = -1
    ins_end_idx = -1
    for i, ch in enumerate(children):
        if ch.tag == qn("w:p"):
            t = _el_txt(ch)
            if t == "数据洞察":
                anchor_idx = i
                # Find end of 「数据洞察」 block (start of first chapter 「一、」 or 「附录」)
                for j in range(i + 1, len(children)):
                    if children[j].tag == qn("w:p"):
                        tj = _el_txt(children[j])
                        if re.match(r"^(?:[一二三四五六七八九十]+、|附录)", tj):
                            ins_end_idx = j
                            break
                break
            if re.match(r"^一、", t):
                anchor_idx = i
                break

    if anchor_idx < 0:
        return False

    old_prefix = children[:anchor_idx]
    banner_lines: List[str] = []
    drop_els: List[Any] = []
    kept_kpi_els: List[Any] = []
    saw_kpi_tbl = False

    for el in old_prefix:
        if _is_dark_banner_tbl(el):
            for p_el in el.iter(qn("w:p")):
                pt = _el_txt(p_el)
                if pt:
                    banner_lines.append(pt)
            drop_els.append(el)
        elif _is_yellow_notice_tbl(el):
            drop_els.append(el)
        elif el.tag == qn("w:tbl"):
            kept_kpi_els.append(el)
            saw_kpi_tbl = True
        elif el.tag == qn("w:p"):
            pt = _el_txt(el)
            has_img = bool(el.findall(".//" + qn("w:drawing")))
            has_br = any(b.attrib.get(qn("w:type")) == "page" for b in el.iter(qn("w:br")))
            if has_img:
                drop_els.append(el)
            elif not pt:
                drop_els.append(el)
            elif has_br and not pt:
                drop_els.append(el)
            elif re.match(r"^(?:核心.*(?:总览|一览|指标|维度)|表\s*1[：:])", pt):
                kept_kpi_els.append(el)
            elif not saw_kpi_tbl or pt.startswith(("报告生成日期", "生成日期", "数据模式", "【")):
                banner_lines.append(pt)
                drop_els.append(el)
            else:
                kept_kpi_els.append(el)
        else:
            drop_els.append(el)

    # 3. Extract rich, crisp cover metadata from banner_lines + payload + extra_meta
    p_map = payload if isinstance(payload, Mapping) else {}
    em = extra_meta if isinstance(extra_meta, Mapping) else {}
    subj_map = p_map.get("subject") if isinstance(p_map.get("subject"), Mapping) else {}
    ds_map = p_map.get("data_source") if isinstance(p_map.get("data_source"), Mapping) else {}

    def _clean_line(s: str) -> str:
        t = re.sub(r"\s+", " ", str(s or "")).strip()
        t = t.replace("［", "【").replace("］", "】")
        return t

    # Extract date YYYY-MM-DD (prefer generated_at -> explicit 生成日期/基准日/编制日期 -> latest date in banner)
    gen_date = str(em.get("gen_date") or "").strip()
    if not gen_date:
        m_ds = re.search(r"202\d-\d{2}-\d{2}", str(ds_map.get("generated_at") or ""))
        if m_ds:
            gen_date = m_ds.group(0)
    if not gen_date:
        blob_b = " ".join(banner_lines)
        m_exp = re.search(r"(?:生成日期|编制日期|分析基准日期|对标基准日|资料截至)[：:]\s*(202\d-\d{2}-\d{2})", blob_b)
        if m_exp:
            gen_date = m_exp.group(1)
        else:
            all_ds = re.findall(r"202\d-\d{2}-\d{2}", blob_b)
            gen_date = max(all_ds) if all_ds else "2026-12-09"

    # Parse banner_lines cleanly
    cover_tag = str(em.get("cover_tag") or "").strip()
    main_title = str(em.get("main_title") or "").strip()
    sub_title = str(em.get("sub_title") or "").strip()
    subject_line = str(em.get("subject_line") or "").strip()
    pillars_raw: List[str] = []

    meta_re = re.compile(r"^(?:生成日期|报告生成日期|分析基准日期|对标基准日|数据模式|数据来源|数据形态|编制日期|名单规模|拓展业务方向|覆盖区域|筛选池|策略口径|追踪区域|核验企业|全量政策|统一社会信用代码|核心定性)")
    for idx_l, raw_ln in enumerate(banner_lines):
        ln = _clean_line(raw_ln)
        if not ln:
            continue
        # Handle bracketed patent single-line metadata: 【企业专利布局与 FTO 初筛 · 专项决策报告】分析对象：...
        m_br = re.match(r"^【([^】]+)】(.*)$", ln)
        if m_br:
            if not cover_tag:
                cover_tag = m_br.group(1).strip()
            rest = m_br.group(2).strip()
            m_obj = re.search(r"(?:分析对象|核查主体|技术赛道|技术领域|对标主体)[：:]\s*([^｜|]+)", rest)
            if m_obj and not subject_line:
                subject_line = m_obj.group(1).strip()
            continue
        # Skip pure uppercase English eyebrow lines (we render our own crisp English eyebrow)
        if re.match(r"^[A-Z0-9\s·&\-_/|]+$", ln):
            continue
        if idx_l == 0 and any(k in ln for k in ("专项", "报告", "决策", "评审", "分析", "研报", "尽调", "对标", "画像", "拓客")):
            if not cover_tag:
                cover_tag = re.split(r"[｜|]", ln, maxsplit=1)[0].strip()
            continue
        if ln.startswith(("对标主体：", "参评企业：", "参评主体：", "分析对象：", "核验企业：", "拓展业务方向：")):
            val = re.split(r"[｜|]", ln, maxsplit=1)[0]
            if not subject_line:
                subject_line = re.sub(r"^[^：:]+[：:]\s*", "", val).strip()
            continue
        if ln.startswith("追踪区域："):
            # Keep both region + track ("追踪区域：广东省 ｜ 产业赛道：低空经济" -> "广东省 · 低空经济")
            parts_tr = [re.sub(r"^[^：:]+[：:]\s*", "", x).strip() for x in re.split(r"[｜|]", ln) if x.strip()]
            if parts_tr and not subject_line:
                subject_line = " · ".join(parts_tr[:2])
            continue
        if meta_re.search(ln):
            continue
        if not main_title:
            main_title = ln
        elif not sub_title and not ln.startswith("生成日期"):
            sub_title = ln
        elif len(pillars_raw) < 2 and len(ln) <= 75 and "生成日期" not in ln:
            pillars_raw.append(ln)

    # Fallback to payload fields
    payload_title = _clean_line(str(p_map.get("title") or ""))
    payload_subj = _clean_line(str(subj_map.get("enterprise") or subj_map.get("matchKeyword") or subj_map.get("match_raw") or ""))

    if not main_title:
        main_title = payload_subj or payload_title or "企业专项分析报告"
    if not sub_title and payload_title and payload_title != main_title:
        sub_title = payload_title

    # Smart split combined "Subject · Specialty Title" so main_title is bold hero subject & sub_title is clean specialty!
    if " · " in main_title and (not sub_title or sub_title == main_title or "×" in sub_title or len(sub_title) > 28):
        left_p, right_p = main_title.rsplit(" · ", 1)
        if len(left_p) >= 2 and len(right_p) >= 4 and any(k in right_p for k in ("专报", "报告", "对标", "审计", "分析", "追踪", "核查", "画像", "拓客", "筛选", "评估", "布局", "选品", "匹配")):
            if sub_title and sub_title != main_title:
                pillars_raw.insert(0, sub_title)
            main_title = left_p.strip()
            sub_title = right_p.strip()

    # If sub_title starts with main_title verbatim (e.g. "华为技术有限公司 商品大数据报告"), strip duplicate subject prefix!
    if sub_title and main_title and sub_title.startswith(main_title) and len(sub_title) > len(main_title) + 3:
        stripped_sub = sub_title[len(main_title):].lstrip(" ·：:-—")
        if len(stripped_sub) >= 4:
            sub_title = stripped_sub

    # If sub_title is a 3-pillar "A × B × C" line (like building-skill), promote it to pillars & derive clean specialty sub_title!
    if sub_title and sub_title.count("×") >= 2:
        pillars_raw.insert(0, sub_title)
        base_tag = re.sub(r"\s*·\s*专项.*$", "", cover_tag).strip()
        sub_title = (base_tag + "专报") if (base_tag and not base_tag.endswith(("专报", "报告"))) else (base_tag or "专项决策分析专报")

    if not sub_title:
        sub_title = re.sub(r"\s*·\s*专项.*$", "", cover_tag).strip() + "专报" if cover_tag else "商业数据深度研判专报"
    if not cover_tag:
        clean_tag_base = re.sub(r"大数据报告$", "深度洞察", sub_title).strip()
        cover_tag = f"{clean_tag_base[:16]} · 专项决策报告"
    elif main_title and cover_tag.startswith(main_title) and len(cover_tag) > len(main_title) + 4:
        cover_tag = cover_tag[len(main_title):].lstrip(" ·：:-—")
    if not subject_line:
        subject_line = payload_subj or main_title
    # Clean concise pillars (at most 3 items, <= 44 chars total so it stays on 1 crisp line)
    pillar_items: List[str] = []
    if em.get("pillars"):
        pillar_items = [x.strip() for x in str(em["pillars"]).split("|") if x.strip()]
    else:
        src_p = pillars_raw[0] if pillars_raw else ""
        if src_p and ("×" in src_p or "·" in src_p or "｜" in src_p):
            cand = [x.strip() for x in re.split(r"[×·｜|]", src_p) if x.strip() and "生成日期" not in x and "数据" not in x[:4]]
            for c in cand[:3]:
                if len(c) <= 18:
                    pillar_items.append(c)
        if not pillar_items:
            pillar_items = ["多维实采量化基线", "证据驱动数据洞察", "合规风控与行动建议"]

    pillars_line = "   ｜   ".join(pillar_items[:3])
    if len(pillars_line) > 46:
        pillars_line = "   ｜   ".join(x[:13] for x in pillar_items[:3])

    en_eyebrow = str(em.get("en_eyebrow") or "RESEARCH & DECISION REPORT  ·  ENTERPRISE INTELLIGENCE")
    data_mode_lbl = "真实公开多维数据实采与交叉核验"
    if ds_map.get("dry_run"):
        data_mode_lbl = "离线样例演练数据"

    colophon_rows = [
        ("分析对象", subject_line[:68]),
        ("报告专题", sub_title[:48]),
        ("数据形态", data_mode_lbl),
        ("报告日期", gen_date),
    ]

    # 4. Configure Section 0: A4 + suppress header & footer on Page 1 so cover stays spotless!
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.different_first_page_header_footer = True
    try:
        for fhf in (sec0.first_page_header, sec0.first_page_footer):
            if fhf is not None:
                for fp in fhf.paragraphs:
                    fp.text = ""
    except Exception:
        pass

    # 5. Remove old compact top banner elements (keeping real KPI tables!)
    for del_el in drop_els:
        try:
            body.remove(del_el)
        except ValueError:
            pass

    # 6. Build hardcover book-style A4 standalone Cover Page (Page 1)
    def _cov_run(p, text: str, *, size: float, bold: bool = False, color_hex: str = "FFFFFF"):
        r = p.add_run(text)
        r.bold = bold
        r.font.name = "微软雅黑"
        r.font.size = Pt(size)
        r.font.color.rgb = RGBColor.from_string(color_hex)
        return r

    cover_els: List[Any] = []
    left_pad = Cm(0.4)  # aligns nicely on ~2.4cm book axis inside 1.8-2.0cm page margin

    p_en = doc.add_paragraph()
    p_en.paragraph_format.left_indent = left_pad
    p_en.paragraph_format.space_before = Pt(4)
    p_en.paragraph_format.space_after = Pt(4)
    _attach_cover_bg_anchor(p_en, render_executive_cover_bg_png())
    _cov_run(p_en, en_eyebrow, size=8.6, color_hex="86A9D2")
    cover_els.append(p_en._element)

    p_cat = doc.add_paragraph()
    p_cat.paragraph_format.left_indent = left_pad
    p_cat.paragraph_format.space_before = Pt(0)
    p_cat.paragraph_format.space_after = Pt(0)
    _cov_run(p_cat, cover_tag[:34], size=11.5, bold=True, color_hex="E6C98A")
    cover_els.append(p_cat._element)

    # Compensate for varying section top_margin (1.5cm..2.54cm) so title stage & colophon land at exact page coordinates!
    top_m_cm = float(sec0.top_margin.cm) if getattr(sec0, "top_margin", None) else 2.0
    margin_comp_pt = max(0.0, (2.25 - top_m_cm) * 28.35)

    p_rule = doc.add_paragraph()
    p_rule.paragraph_format.left_indent = left_pad
    p_rule.paragraph_format.space_before = Pt(118 + margin_comp_pt * 0.45)
    p_rule.paragraph_format.space_after = Pt(14)
    _cov_run(p_rule, "━━━━━━━━", size=10.5, bold=True, color_hex="D4AF6A")
    cover_els.append(p_rule._element)

    title_sz = 26.5 if len(main_title) <= 14 else (22.0 if len(main_title) <= 22 else 18.5)
    p_main = doc.add_paragraph()
    p_main.paragraph_format.left_indent = left_pad
    p_main.paragraph_format.right_indent = Cm(0.4)
    p_main.paragraph_format.space_before = Pt(0)
    p_main.paragraph_format.space_after = Pt(12)
    p_main.paragraph_format.line_spacing = 1.22
    _cov_run(p_main, main_title[:48], size=title_sz, bold=True, color_hex="FFFFFF")
    cover_els.append(p_main._element)

    sub_sz = 15.5 if len(sub_title) <= 22 else 13.5
    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.left_indent = left_pad
    p_sub.paragraph_format.right_indent = Cm(0.4)
    p_sub.paragraph_format.space_before = Pt(0)
    p_sub.paragraph_format.space_after = Pt(16)
    p_sub.paragraph_format.line_spacing = 1.25
    _cov_run(p_sub, sub_title[:48], size=sub_sz, bold=True, color_hex="D6E7FA")
    cover_els.append(p_sub._element)

    p_pil = doc.add_paragraph()
    p_pil.paragraph_format.left_indent = left_pad
    p_pil.paragraph_format.space_before = Pt(0)
    p_pil.paragraph_format.space_after = Pt(0)
    _cov_run(p_pil, pillars_line, size=10.2, bold=True, color_hex="E6C98A")
    cover_els.append(p_pil._element)

    # Accurate visual CJK-weighted line count so colophon ALWAYS lands cleanly below horizon (y=17.4cm) with >=3.5cm bottom buffer
    def _visual_units(s: str) -> float:
        return sum(1.0 if ord(ch) > 127 else 0.54 for ch in s)

    cap_title = 15.0 if title_sz >= 26 else (18.5 if title_sz >= 21 else 22.0)
    est_title_lines = max(1, int((_visual_units(main_title[:48]) + cap_title - 0.01) // cap_title))
    cap_sub = 24.0 if sub_sz >= 15 else 27.5
    est_sub_lines = max(1, int((_visual_units(sub_title[:48]) + cap_sub - 0.01) // cap_sub))
    gap_pt = max(84, int(174 + margin_comp_pt * 0.55) - (est_title_lines - 1) * 32 - (est_sub_lines - 1) * 22)
    p_gap = doc.add_paragraph()
    p_gap.paragraph_format.space_before = Pt(gap_pt)
    p_gap.paragraph_format.space_after = Pt(0)
    p_gap.paragraph_format.line_spacing = Pt(1)
    p_gap.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    cover_els.append(p_gap._element)

    # Borderless dark-navy 2-column colophon table (3.0 + 13.2 = 16.2cm = 9185 dxa)
    ftbl = doc.add_table(rows=len(colophon_rows), cols=2)
    ftbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    ftbl.autofit = False
    tbl_pr = ftbl._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.insert(0, tbl_w)
    tbl_w.set(qn("w:w"), "9185")
    tbl_w.set(qn("w:type"), "dxa")
    if ftbl._tbl.tblGrid is not None:
        for gc, wd in zip(ftbl._tbl.tblGrid.findall(qn("w:gridCol")), (1701, 7484)):
            gc.set(qn("w:w"), str(wd))
    tbl_pr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '<w:top w:val="single" w:sz="4" w:space="0" w:color="1C385E"/>'
            '<w:left w:val="none"/>'
            '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="1C385E"/>'
            '<w:right w:val="none"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="1C385E"/>'
            '<w:insideV w:val="none"/>'
            '</w:tblBorders>'
        )
    )
    for idx_r, (lk, lv) in enumerate(colophon_rows):
        row = ftbl.rows[idx_r]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        c0, c1 = row.cells[0], row.cells[1]
        c0.width = Cm(3.0)
        c1.width = Cm(13.2)
        for cell, lm, rm in ((c0, 0, 60), (c1, 40, 0)):
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            tcPr = cell._tc.get_or_add_tcPr()
            mar = OxmlElement("w:tcMar")
            for ms, mv in (("top", "75"), ("bottom", "75"), ("left", str(lm)), ("right", str(rm))):
                me = OxmlElement(f"w:{ms}")
                me.set(qn("w:w"), mv)
                me.set(qn("w:type"), "dxa")
                mar.append(me)
            tcPr.append(mar)
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_before = Pt(0)
        p0.paragraph_format.space_after = Pt(0)
        _cov_run(p0, lk, size=9.4, bold=True, color_hex="8FB2D9")
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_before = Pt(0)
        p1.paragraph_format.space_after = Pt(0)
        _cov_run(p1, lv or "-", size=9.8 if idx_r == 0 else 9.4, bold=(idx_r == 0), color_hex="FFFFFF" if idx_r == 0 else "DCE8F6")
    cover_els.append(ftbl._element)

    p_foot = doc.add_paragraph()
    p_foot.paragraph_format.left_indent = left_pad
    p_foot.paragraph_format.space_before = Pt(12)
    p_foot.paragraph_format.space_after = Pt(0)
    _cov_run(p_foot, "本报告根据公开资料整理。各项记录的时间以原始公告或登记日期为准。", size=8.1, color_hex="6D8FB8")
    # Explicit inline Page Break locks Cover strictly to Page 1 and starts Page 2 cleanly at top margin!
    p_foot.add_run().add_break(WD_BREAK.PAGE)
    cover_els.append(p_foot._element)

    # Detach freshly appended cover elements and insert at index 0 of document body
    for ce in cover_els:
        body.remove(ce)

    first_remaining = body[0] if len(body) > 0 else None
    if first_remaining is not None:
        for ce in cover_els:
            first_remaining.addprevious(ce)
    else:
        for ce in cover_els:
            body.append(ce)

    # 7. Smart Page-2 placement of preserved KPI overview tables:
    #    - Compact 1-2 row KPI strip stays ABOVE 「数据洞察」 on Page 2 (mirrors flagship bidding/dd Page 2!)
    #    - Multi-row (>=3 rows) KPI matrix moves cleanly RIGHT BELOW 「数据洞察」 (before 「一、」) so Page 2 opens with 「数据洞察」!
    kpi_tbl_rows = sum(len(el.findall(qn("w:tr"))) for el in kept_kpi_els if el.tag == qn("w:tbl"))
    if kept_kpi_els and kpi_tbl_rows >= 3:
        # Locate Chapter 1 「一、」 anchor now in body
        ch1_anchor = None
        for el in list(body):
            if el.tag == qn("w:p") and re.match(r"^(?:一、|附录)", _el_txt(el)):
                ch1_anchor = el
                break
        if ch1_anchor is not None:
            for kel in kept_kpi_els:
                try:
                    body.remove(kel)
                except ValueError:
                    continue
                ch1_anchor.addprevious(kel)
            # Add a subtle spacer paragraph before Chapter 1
            p_sp = doc.add_paragraph()
            p_sp.paragraph_format.space_before = Pt(0)
            p_sp.paragraph_format.space_after = Pt(4)
            body.remove(p_sp._element)
            ch1_anchor.addprevious(p_sp._element)
    elif kept_kpi_els:
        # Compact KPI strip stays above 「数据洞察」; strip any accidental pageBreakBefore on 「数据洞察」
        for el in list(body):
            if el.tag == qn("w:p") and _el_txt(el) == "数据洞察":
                ppr = el.find(qn("w:pPr"))
                if ppr is not None:
                    pbb = ppr.find(qn("w:pageBreakBefore"))
                    if pbb is not None:
                        ppr.remove(pbb)
                break

    # Ensure 「数据洞察」 itself has no redundant pageBreakBefore (cover already ends with WD_BREAK.PAGE!)
    for el in list(body):
        if el.tag == qn("w:p") and _el_txt(el) == "数据洞察":
            ppr = el.find(qn("w:pPr"))
            if ppr is not None:
                pbb = ppr.find(qn("w:pageBreakBefore"))
                if pbb is not None:
                    ppr.remove(pbb)
            break

    return True


_DOCX_INSIGHT_TONES: Dict[str, Dict[str, str]] = {
    "positive": {
        "accent": "059669",
        "border": "C6EBD9",
        "bg": "F3FBF7",
        "divider": "DCEEE5",
        "badge_fg": "047857",
        "badge_bg": "DCFCE7",
        "idx_fg": "047857",
    },
    "risk": {
        "accent": "DC2626",
        "border": "F7CACA",
        "bg": "FFF6F6",
        "divider": "F5DCDC",
        "badge_fg": "B91C1C",
        "badge_bg": "FEE2E2",
        "idx_fg": "B91C1C",
    },
    "warn": {
        "accent": "D97706",
        "border": "F5DFB0",
        "bg": "FFFBF0",
        "divider": "EFE2C6",
        "badge_fg": "B45309",
        "badge_bg": "FEF3C7",
        "idx_fg": "B45309",
    },
    "opportunity": {
        "accent": "0284C7",
        "border": "C5E4F7",
        "bg": "F4FAFF",
        "divider": "DCECF7",
        "badge_fg": "0369A1",
        "badge_bg": "E0F2FE",
        "idx_fg": "0369A1",
    },
    "info": {
        "accent": "0F3A6E",
        "border": "D6E2EE",
        "bg": "F7F9FC",
        "divider": "E2E9F2",
        "badge_fg": "0F3A6E",
        "badge_bg": "E6EFF8",
        "idx_fg": "0F3A6E",
    },
}

_FALLBACK_INSIGHT_TOKEN_RE = re.compile(
    r"(?P<logic>(?:^|[，,；;])(?:基于|根据|依据|结合|对照|综合|可以看出|可以分析出|可以判断|由此可见|反映出|说明|可以得出))"
    r"|(?P<risk>高风险关注|高风险|高危|刚性红线|合规红线|风险红线|信用红线|红线|一票否决|即时威胁|直接威胁|实质性司法|失信被执行人|限制高消费|实锤共振|断证|过期未见续证|已过期|驳回风险极高|舆情承压|坏账隐患|净流出|空置|违约|严控|短板差距|量化短板|承压|泄密风险|误伤|历史陈案误伤|预警|履约复核)"
    r"|(?P<pos>绿灯通过|风控洁净|风险已实质出清|风险出清|实质出清|零新增|零失信|洁净通过|双重领先|双领先|双强|显著领先|明显占优|占优|占比最高|高客单大单占比最高|高度匹配|核心优势|显著相对优势|高适配|全类防御|合规稳健|低位可控|稳健|洁净|三轨共振|不误杀|客群纯度高|高度收敛|极高共识度|跨样本稳定性)"
    r"|(?P<opp>前置拟建|黄金窗口|核心阵地|正面竞争核心阵地|差异化|主战场|马太效应|放量扩张|增长动能|高胜率切入|核心切入|二供入库|突破口|冲刺|倒计时|排雷|优先攻坚|精准分层|增量空间|核心抓手|高壁垒切入|双轨同步布局|重点跟进|主力方向|窗口期|产业链协同|增量项目线索|两极分化|联动推进|主赛道|核心梯队|产业带|规模触达效应|属地化陌拜|高转化细分场景|冷启动筛选)"
    r"|(?P<num>(?:约\s*)?[+\-]?\d[\d,]*(?:\.\d+)?(?:/\d[\d,]*(?:\.\d+)?)?\s*(?:%|％|亿元|万元|元|次|条|家|件|项|个|省|城|区县|年|天|月|类|组|倍|分|岗|张|笔|处|场)|(?<=[聘资庭高请权量额数目])\s*\d[\d,]*(?:\.\d+)?|\d{4}-\d{2}-\d{2}|近\s*12\s*个月|12\s*个月前|45/45\s*类|ISO\d+|CR3|[AB]\s*级)"
    r"|(?P<ent>「[^」]{2,28}」)"
)


def _fallback_tokenize_insight(sentence: str) -> List[Tuple[str, str]]:
    tokens: List[Tuple[str, str]] = []
    pos = 0
    for m in _FALLBACK_INSIGHT_TOKEN_RE.finditer(sentence):
        if m.start() > pos:
            tokens.append(("plain", sentence[pos : m.start()]))
        kind = m.lastgroup or "plain"
        txt = m.group(0)
        if kind == "logic" and txt[0] in "，,；;":
            tokens.append(("plain", txt[0]))
            tokens.append(("logic", txt[1:]))
        else:
            tokens.append((kind, txt))
        pos = m.end()
    if pos < len(sentence):
        tokens.append(("plain", sentence[pos:]))
    return tokens


def _polish_insight_display_text(sentence: str) -> str:
    """Subtle editorial spacing normalization for crisp Word CJK/Latin typography."""
    s = str(sentence or "").strip()
    if not s:
        return s
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"([\u4e00-\u9fff])\s+([「『（(【])", r"\1\2", s)
    s = re.sub(r"([」』）)】])\s+([，,。；;：:、])", r"\1\2", s)
    # Clean CJK-to-acronym boundary (e.g. "根据DDRL" -> "根据 DDRL", "由此可见B2B" -> "由此可见 B2B")
    s = re.sub(
        r"(基于|根据|依据|结合|对照|综合|可以看出|可以分析出|可以判断|由此可见|反映出|说明|可以得出)([A-Z]{2,}[A-Za-z0-9]*)",
        r"\1 \2",
        s,
    )
    return s


def _refine_insight_tokens(tokens: Sequence[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Prevent false-alarm crimson highlight on zero-risk statements like '无红线' or '红线预警 0 家'."""
    tok_list = list(tokens)
    refined: List[Tuple[str, str]] = []
    for i, (kind, txt) in enumerate(tok_list):
        if kind == "risk" and txt in ("红线", "刚性红线", "合规红线", "风险红线", "信用红线", "司法暴露", "预警"):
            prev_txt = tok_list[i - 1][1] if i > 0 else ""
            next_txt = "".join(t for _, t in tok_list[i + 1 : i + 3])
            if re.search(r"(?:无|零|未见|未检出|不触及|未触及)$", prev_txt.strip()):
                kind = "plain"
            elif re.match(r"^(?:预警|风险|记录)?\s*0\s*(?:家|条|项|件|次|笔|类)?(?![.\d])", next_txt.strip()):
                kind = "plain"
        refined.append((kind, txt))
    return refined


def _hex_to_rgb(hex_str: str):
    from docx.shared import RGBColor

    h = hex_str.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _insert_p_bottom_border(p, *, color_hex: str, sz: int = 12, space: int = 4) -> None:
    """Attach an ECMA-376 schema-ordered <w:pBdr> bottom rule to a paragraph."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    ppr = p._p.get_or_add_pPr()
    for old in list(ppr.findall(qn("w:pBdr"))):
        ppr.remove(old)
    pbdr = OxmlElement("w:pBdr")
    bot = OxmlElement("w:bottom")
    bot.set(qn("w:val"), "single")
    bot.set(qn("w:sz"), str(sz))
    bot.set(qn("w:space"), str(space))
    bot.set(qn("w:color"), color_hex.lstrip("#"))
    pbdr.append(bot)
    # Schema order: pBdr precedes shd/tabs/spacing/ind/jc
    inserted = False
    for anchor_tag in ("w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc"):
        node = ppr.find(qn(anchor_tag))
        if node is not None:
            node.addprevious(pbdr)
            inserted = True
            break
    if not inserted:
        ppr.append(pbdr)


def _apply_run_shading(run, fill_hex: str) -> None:
    """Attach an ECMA-376 schema-ordered <w:shd> soft pill fill to a single run."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rpr = run._r.get_or_add_rPr()
    for old in list(rpr.findall(qn("w:shd"))):
        rpr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex.lstrip("#"))
    # Schema order: shd follows color/sz/szCs/highlight/u/bdr and precedes lang
    lang_node = rpr.find(qn("w:lang"))
    if lang_node is not None:
        lang_node.addprevious(shd)
    else:
        rpr.append(shd)


def render_docx_data_insights_section(
    doc: Any,
    items: Sequence[Mapping[str, Any]],
    *,
    tokenizer: Any = None,
    subtitle: Optional[str] = None,
    scope_note: str = "",
    compact: bool = False,
    content_width_cm: Optional[float] = None,
    heading_space_before_pt: Optional[float] = None,
) -> List[Any]:
    """Render unified executive-grade 「数据洞察」 2-tier left-accent cards in native OOXML.

    Structure per card (1x1 fixed-width cantSplit table, exact section width):
      - Para 1 (Card Meta Header + delicate hairline rule):
          `01` (tone bold) ` ｜ ` (muted) `Topic Headline` (10pt navy bold) + soft-tinted pill `【Tag】`
      - Para 2 (One-Sentence Evidence -> Conclusion Body):
          Crisp 9.2pt/1.40-leading prose with disciplined semantic colors (navy logic rails,
          cobalt metrics, emerald/crimson/ocean verdicts, calm unbolded slate entities).
    Returns all newly appended top-level XML elements so callers can optionally relocate them.
    """
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    valid_items = [x for x in (items or ()) if isinstance(x, Mapping) and str(x.get("sentence") or "").strip()]
    if tokenizer is None and valid_items:
        try:
            from data_insights_engine import tokenize_insight_sentence as _tok_fn

            tokenizer = _tok_fn
        except Exception:
            tokenizer = _fallback_tokenize_insight

    # Compute exact printable content width from document geometry (fits flush with tables/margins)
    if content_width_cm is None:
        try:
            sec = doc.sections[-1]
            cw = (sec.page_width - sec.left_margin - sec.right_margin) / 360000.0
            content_width_cm = max(14.5, min(18.2, round(cw, 2)))
        except Exception:
            content_width_cm = 17.0
    width_dxa = int(round(content_width_cm * 567))

    # Disciplined semantic palette: entities are refined unbolded dark-slate to avoid visual bloat
    body_color_map: Dict[str, Tuple[Any, bool]] = {
        "logic": (RGBColor(0x0F, 0x3A, 0x6E), True),
        "num": (RGBColor(0x1D, 0x4E, 0xD8), True),
        "ent": (RGBColor(0x1E, 0x3A, 0x5F), False),
        "pos": (RGBColor(0x04, 0x78, 0x57), True),
        "risk": (RGBColor(0xB9, 0x1C, 0x1C), True),
        "opp": (RGBColor(0x03, 0x69, 0xA1), True),
        "plain": (RGBColor(0x26, 0x34, 0x47), False),
    }

    def _set_run_font(run, *, size_pt: float, rgb: Any, bold: bool = False) -> None:
        run.bold = bold
        run.italic = False
        run.font.name = "微软雅黑"
        run.font.size = Pt(size_pt)
        run.font.color.rgb = rgb
        rpr = run._r.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(0, rf)
        rf.set(qn("w:ascii"), "微软雅黑")
        rf.set(qn("w:hAnsi"), "微软雅黑")
        rf.set(qn("w:eastAsia"), "微软雅黑")
        rf.set(qn("w:cs"), "微软雅黑")
        rf.set(qn("w:hint"), "eastAsia")

    created_els: List[Any] = []

    # 1. Section Heading with institutional navy bottom accent rule
    p_h = doc.add_paragraph()
    try:
        p_h.style = doc.styles["Heading 1"]
    except Exception:
        pass
    p_h.paragraph_format.space_before = Pt(
        heading_space_before_pt if heading_space_before_pt is not None else (5.0 if compact else 4.0)
    )
    p_h.paragraph_format.space_after = Pt(2.5 if compact else 3.5)
    p_h.paragraph_format.keep_with_next = True
    _insert_p_bottom_border(p_h, color_hex="0F3A6E", sz=10 if compact else 12, space=3)
    _set_run_font(
        p_h.add_run("数据洞察"),
        size_pt=12.0 if compact else 13.8,
        rgb=RGBColor(0x0F, 0x27, 0x44),
        bold=True,
    )
    created_els.append(p_h._element)

    # 2. Scope and evidence notes
    if valid_items:
        subtitles = [valid_items[0].get("scope_note") or subtitle or (
            f"以下 {len(valid_items)} 项发现来自本次查阅的公开记录，统计范围见各项说明。"
        )]
    else:
        subtitles = [INSIGHTS_INSUFFICIENT_NOTICE]
        if scope_note:
            subtitles.append(scope_note)
    for sub_txt in subtitles:
        p_sub = doc.add_paragraph()
        p_sub.paragraph_format.space_before = Pt(1.5)
        p_sub.paragraph_format.space_after = Pt(5.0 if compact else 7.0)
        p_sub.paragraph_format.line_spacing = 1.2
        p_sub.paragraph_format.keep_with_next = True
        _set_run_font(
            p_sub.add_run(sub_txt),
            size_pt=8.2 if compact else 8.6,
            rgb=RGBColor(0x64, 0x74, 0x8B),
            bold=False,
        )
        created_els.append(p_sub._element)

    # 3. 2-Tier Institutional Cards (Tone-Coded Left Accent + Subtle Tint + Header/Body Split)
    n_items = len(valid_items)
    for idx_pos, it in enumerate(valid_items, 1):
        tone = str(it.get("tone") or "info").strip().lower()
        if tone not in _DOCX_INSIGHT_TONES:
            tone = "info"
        pal = _DOCX_INSIGHT_TONES[tone]

        idx_str = str(it.get("index") or f"{idx_pos:02d}").strip()
        topic_str = str(it.get("topic") or "核心数据洞察").strip()
        tag_str = str(it.get("tag") or "核心洞察").strip()
        sent_str = _polish_insight_display_text(str(it.get("sentence") or ""))

        tbl = doc.add_table(rows=1, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False

        # Schema-ordered <w:tblPr>: tblW -> jc -> tblBorders -> tblLayout
        tblPr = tbl._tbl.tblPr
        for rm_tag in ("w:tblW", "w:tblBorders", "w:tblLayout", "w:tblCellMar"):
            for old in list(tblPr.findall(qn(rm_tag))):
                tblPr.remove(old)
        tblW = OxmlElement("w:tblW")
        tblW.set(qn("w:w"), str(width_dxa))
        tblW.set(qn("w:type"), "dxa")
        jc_node = tblPr.find(qn("w:jc"))
        if jc_node is not None:
            jc_node.addprevious(tblW)
        else:
            tblPr.insert(0, tblW)

        tblBdr = OxmlElement("w:tblBorders")
        for side, sz_val, col_val in (
            ("top", "4", pal["border"]),
            ("left", "24", pal["accent"]),
            ("bottom", "4", pal["border"]),
            ("right", "4", pal["border"]),
            ("insideH", "0", "auto"),
            ("insideV", "0", "auto"),
        ):
            be = OxmlElement(f"w:{side}")
            if sz_val == "0":
                be.set(qn("w:val"), "none")
            else:
                be.set(qn("w:val"), "single")
                be.set(qn("w:sz"), sz_val)
                be.set(qn("w:space"), "0")
                be.set(qn("w:color"), col_val)
            tblBdr.append(be)
        tblLook = tblPr.find(qn("w:tblLook"))
        if tblLook is not None:
            tblLook.addprevious(tblBdr)
        else:
            tblPr.append(tblBdr)

        tblLayout = OxmlElement("w:tblLayout")
        tblLayout.set(qn("w:type"), "fixed")
        if tblLook is not None:
            tblLook.addprevious(tblLayout)
        else:
            tblPr.append(tblLayout)

        # Explicit <w:tblGrid>
        old_grid = tbl._tbl.find(qn("w:tblGrid"))
        if old_grid is not None:
            tbl._tbl.remove(old_grid)
        new_grid = OxmlElement("w:tblGrid")
        gcol = OxmlElement("w:gridCol")
        gcol.set(qn("w:w"), str(width_dxa))
        new_grid.append(gcol)
        tblPr.addnext(new_grid)

        row = tbl.rows[0]
        trPr = row._tr.get_or_add_trPr()
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))

        cell = row.cells[0]
        tcPr = cell._tc.get_or_add_tcPr()
        for rm_tag in ("w:tcW", "w:shd", "w:tcMar"):
            for old in list(tcPr.findall(qn(rm_tag))):
                tcPr.remove(old)
        tcW = OxmlElement("w:tcW")
        tcW.set(qn("w:w"), str(width_dxa))
        tcW.set(qn("w:type"), "dxa")
        tcPr.insert(0, tcW)

        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), pal["bg"])
        tcPr.append(shd)

        tcMar = OxmlElement("w:tcMar")
        pad_tb = "68" if compact else "88"
        pad_l = "145" if compact else "165"
        pad_r = "130" if compact else "145"
        for mside, mval in (("top", pad_tb), ("left", pad_l), ("bottom", pad_tb), ("right", pad_r)):
            me = OxmlElement(f"w:{mside}")
            me.set(qn("w:w"), mval)
            me.set(qn("w:type"), "dxa")
            tcMar.append(me)
        tcPr.append(tcMar)

        # Tier 1 — Card Meta Header (Index | Bold Topic Headline + Soft-Tinted Tag Pill)
        p_hdr = cell.paragraphs[0]
        p_hdr.paragraph_format.space_before = Pt(0)
        p_hdr.paragraph_format.space_after = Pt(2.5 if compact else 3.5)
        p_hdr.paragraph_format.line_spacing = 1.18
        p_hdr.paragraph_format.keep_with_next = True
        _insert_p_bottom_border(p_hdr, color_hex=pal["divider"], sz=4, space=3)

        _set_run_font(
            p_hdr.add_run(idx_str),
            size_pt=9.0 if compact else 9.5,
            rgb=_hex_to_rgb(pal["idx_fg"]),
            bold=True,
        )
        _set_run_font(
            p_hdr.add_run("｜"),
            size_pt=8.4 if compact else 8.8,
            rgb=RGBColor(0x94, 0xA3, 0xB8),
            bold=False,
        )
        _set_run_font(
            p_hdr.add_run(topic_str),
            size_pt=9.3 if compact else 9.8,
            rgb=RGBColor(0x0F, 0x27, 0x44),
            bold=True,
        )
        _set_run_font(
            p_hdr.add_run("   "),
            size_pt=7.5,
            rgb=RGBColor(0x64, 0x74, 0x8B),
            bold=False,
        )
        r_tag = p_hdr.add_run(f"【{tag_str}】")
        _set_run_font(
            r_tag,
            size_pt=8.0 if compact else 8.4,
            rgb=_hex_to_rgb(pal["badge_fg"]),
            bold=True,
        )
        _apply_run_shading(r_tag, pal["badge_bg"])

        # Tier 2 — Clean One-Sentence Evidence -> Conclusion Body
        p_body = cell.add_paragraph()
        p_body.paragraph_format.space_before = Pt(2.5 if compact else 3.5)
        p_body.paragraph_format.space_after = Pt(0)
        p_body.paragraph_format.line_spacing = 1.34 if compact else 1.40

        raw_tokens = list(tokenizer(sent_str))
        for kind, tok_txt in _refine_insight_tokens(raw_tokens):
            if not tok_txt:
                continue
            rgb, is_bold = body_color_map.get(kind, (RGBColor(0x26, 0x34, 0x47), False))
            _set_run_font(
                p_body.add_run(tok_txt),
                size_pt=8.8 if compact else 9.2,
                rgb=rgb,
                bold=is_bold,
            )

        created_els.append(tbl._element)

        # Precision compact gutter between cards (avoids bloated default blank lines)
        p_sp = doc.add_paragraph()
        p_sp.paragraph_format.space_before = Pt(0)
        p_sp.paragraph_format.space_after = Pt((3.0 if compact else 4.5) if idx_pos < n_items else (5.0 if compact else 6.0))
        p_sp.paragraph_format.line_spacing = Pt(1.5)
        r_sp = p_sp.add_run("")
        _set_run_font(r_sp, size_pt=2.0, rgb=RGBColor(0xFF, 0xFF, 0xFF), bold=False)
        created_els.append(p_sp._element)

    return created_els


def apply_institutional_docx_flow(docx_path: pathlib.Path, payload: Optional[Mapping[str, Any]] = None) -> bool:
    """Move pure Caliber/Hygiene/Glossary chapters to bottom Appendix AND replace redundant prose exec summary with colored one-sentence 「数据洞察」."""
    try:
        import docx
        from docx.oxml.ns import qn
        from docx.shared import Pt, RGBColor
    except Exception:
        return False

    p = pathlib.Path(docx_path)
    if not p.is_file():
        return False

    doc = docx.Document(str(p))
    body = doc.element.body
    children = list(body)
    if not children:
        return False

    sect_pr = children[-1] if children[-1].tag == qn("w:sectPr") else None
    content_els = children[:-1] if sect_pr is not None else children

    def _p_text(el) -> str:
        if el.tag != qn("w:p"):
            return ""
        return "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()

    def _is_major_chapter_p(el) -> bool:
        if el.tag != qn("w:p"):
            return False
        if el.style in ("报告目录条目", "TOC1"):
            return False
        txt = _p_text(el)
        if not txt or len(txt) > 60:
            return False
        if re.match(r"^(?:[一二三四五六七八九十]+、|第[一二三四五六七八九十]+章\s*|附录[一二三四\d]*[：:、\s])", txt):
            if txt.endswith("。") and len(txt) > 28:
                return False
            return True
        if _is_appendix_heading_text(txt) is not None:
            return True
        if _is_redundant_exec_heading(txt):
            return True
        return False

    def _replace_heading_text(p_el, new_text: str) -> None:
        t_nodes = list(p_el.iter(qn("w:t")))
        if not t_nodes:
            return
        t_nodes[0].text = new_text
        for extra in t_nodes[1:]:
            extra.text = ""

    items: List[Dict[str, str]] = []
    tokenizer = None
    scope_note = ""
    if isinstance(payload, Mapping):
        try:
            from data_insights_engine import build_data_insights, insights_scope_note, tokenize_insight_sentence
            tokenizer = tokenize_insight_sentence
            scope_note = insights_scope_note(payload)
            items = build_data_insights(payload)
        except Exception:
            items = []

    prefix_els = []
    chapters: List[Tuple[Any, List[Any]]] = []
    cur_h = None
    cur_els: List[Any] = []
    for el in content_els:
        if _is_major_chapter_p(el):
            if cur_h is not None:
                chapters.append((cur_h, cur_els))
            cur_h = el
            cur_els = [el]
        else:
            if cur_h is None:
                prefix_els.append(el)
            else:
                cur_els.append(el)
    if cur_h is not None:
        chapters.append((cur_h, cur_els))

    modified = False
    main_chaps: List[Tuple[Any, List[Any]]] = []
    appx_chaps: List[Tuple[str, Any, List[Any]]] = []
    dropped_exec = False
    dropped_hyg = False

    def _strip_docx_hygiene_from_els(h_el, els: List[Any]) -> List[Any]:
        """Strip hygiene subheadings, tables, and table rows from a combined口径与边界 chapter."""
        cleaned: List[Any] = [h_el]
        for el in els[1:]:
            if el.tag == qn("w:p"):
                pt = _p_text(el)
                if "数据问题发现以及处理方式" in pt or "数据清洗与问题处理" in pt or pt.startswith("数据清洗：") or pt.startswith("清洗核查："):
                    continue
                if "及原始记录清洗结果" in pt:
                    _replace_heading_text(el, pt.replace("及原始记录清洗结果", "").replace("、使用边界", "及使用边界"))
                cleaned.append(el)
            elif el.tag == qn("w:tbl"):
                rows = list(el.findall(qn("w:tr")))
                if rows:
                    hdr_txt = "".join(t.text or "" for t in rows[0].iter(qn("w:t")))
                    if "发现的问题" in hdr_txt or "数据问题发现" in hdr_txt or "处理方式" in hdr_txt and "口径" not in hdr_txt:
                        continue
                    for r in rows[1:]:
                        tcs = r.findall(qn("w:tc"))
                        c0 = "".join(t.text or "" for t in tcs[0].iter(qn("w:t"))).strip() if tcs else ""
                        row_all = "".join(t.text or "" for t in r.iter(qn("w:t")))
                        if (
                            "数据问题发现" in c0
                            or "数据清洗" in c0
                            or "清洗摘要" in c0
                            or "净化处理" in c0
                            or "数据问题发现以及处理方式" in row_all
                        ):
                            el.remove(r)
                    if len(el.findall(qn("w:tr"))) <= 1:
                        continue
                cleaned.append(el)
            else:
                cleaned.append(el)
        return cleaned

    for h_el, els in chapters:
        txt = _p_text(h_el)
        kind = _is_appendix_heading_text(txt)
        if kind == "hygiene":
            # Omit 数据问题发现以及处理方式 from visible Word report appendices
            dropped_hyg = True
            continue
        if kind == "combined":
            els = _strip_docx_hygiene_from_els(h_el, els)
            dropped_hyg = True
            appx_chaps.append((kind, h_el, els))
            continue
        if kind:
            appx_chaps.append((kind, h_el, els))
            continue
        # Remove redundant executive summary chapters (prose OR summary-card-only tables; preserve real data tables & chart images!)
        has_img = any(x.find(".//" + qn("w:drawing")) is not None for x in els)
        real_data_tbls = [x for x in els[1:] if x.tag == qn("w:tbl") and not _is_summary_card_table(x)]
        card_tbls = [x for x in els[1:] if x.tag == qn("w:tbl") and _is_summary_card_table(x)]
        if isinstance(payload, Mapping) and (_is_redundant_exec_heading(txt) or _MIXED_EXEC_HEADING_RE.match(txt)):
            if not has_img and not real_data_tbls:
                dropped_exec = True
                continue
            if card_tbls:
                # Strip only the redundant summary-card tables and clean the mixed chapter title
                card_set = set(card_tbls)
                els_clean = [h_el]
                for el in els[1:]:
                    if el in card_set:
                        continue
                    if el.tag == qn("w:p"):
                        pt = _p_text(el)
                        if not pt and els_clean and els_clean[-1] is h_el:
                            continue
                        if "数据清洗" in pt or "多维研判结论" in pt:
                            continue
                    els_clean.append(el)
                new_t = txt
                new_t = new_t.replace("精准拓客核心研判与买方四维图表", "买方四维可视化分析图谱")
                new_t = new_t.replace("多企出海实力对照与核心研判", "多企出海实力对照与可视化图谱")
                new_t = new_t.replace("买方开发漏斗、直客提纯与核心研判", "买方数量及直接采购商筛选")
                new_t = new_t.replace("核心决策研判摘要", "主要指标")
                if new_t != txt:
                    _replace_heading_text(h_el, new_t)
                els = els_clean
                dropped_exec = True
        main_chaps.append((h_el, els))

    # Synthesize styled 附录：口径与边界 if DOCX completely lacked a caliber chapter
    added_caliber = False
    if isinstance(payload, Mapping) and not any(k in ("caliber", "combined") for k, _, _ in appx_chaps):
        from docx.oxml import OxmlElement
        from docx.shared import Cm

        p_cal = _caliber_from_payload(payload)
        scope_txt = _strip_tags(p_cal.get("data_scope") or "") or "基于本次查询命中之公开结构化记录与统计聚合。"
        ref_txt = _strip_tags(p_cal.get("reference_basis") or "") or "公开工商、监管公示及权威行业数据来源。"
        attn_txts = [_strip_tags(x) for x in (p_cal.get("attention_points") or []) if _strip_tags(x)]
        cal_rows_data = [("数据范围", scope_txt), ("参考依据", ref_txt)]
        if attn_txts:
            numbered_attn = [
                pt if re.match(r"^\d+\.\s*", pt) else f"{idx_pt}. {pt}"
                for idx_pt, pt in enumerate(attn_txts, 1)
            ]
            cal_rows_data.append(("需要注意的点", "\n".join(numbered_attn)))
        p_ch = doc.add_paragraph()
        try:
            p_ch.style = doc.styles["Heading 1"]
        except Exception:
            pass
        p_ch.paragraph_format.space_before = Pt(12)
        p_ch.paragraph_format.space_after = Pt(6)
        p_ch.paragraph_format.keep_with_next = True
        r_ch = p_ch.add_run("附录一：口径与边界")
        r_ch.bold = True
        r_ch.font.size = Pt(13)
        r_ch.font.color.rgb = RGBColor(0x0F, 0x3A, 0x6E)
        tbl_c = doc.add_table(rows=1 + len(cal_rows_data), cols=2)
        tbl_c.autofit = False
        # Clean institutional table borders
        tblPr = tbl_c._tbl.tblPr
        bdr = OxmlElement("w:tblBorders")
        for side, col, sz in (("top", "0F3A6E", "8"), ("bottom", "0F3A6E", "8"), ("insideH", "CBD5E1", "4"), ("left", "none", "0"), ("right", "none", "0"), ("insideV", "E2E8F0", "4")):
            be = OxmlElement(f"w:{side}")
            if col == "none":
                be.set(qn("w:val"), "none")
            else:
                be.set(qn("w:val"), "single")
                be.set(qn("w:sz"), sz)
                be.set(qn("w:color"), col)
            bdr.append(be)
        tblPr.append(bdr)
        col_ws = (Cm(3.6), Cm(13.4))
        for ri, row_vals in enumerate([("口径项", "详细说明")] + cal_rows_data):
            tr = tbl_c.rows[ri]._tr
            if ri == 0:
                trPr = tr.get_or_add_trPr()
                trPr.append(OxmlElement("w:tblHeader"))
            for ci, val in enumerate(row_vals):
                cell = tbl_c.cell(ri, ci)
                cell.width = col_ws[ci]
                tcPr = cell._tc.get_or_add_tcPr()
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:color"), "auto")
                shd.set(qn("w:fill"), "0F3A6E" if ri == 0 else ("F8FAFC" if ri % 2 == 1 else "FFFFFF"))
                tcPr.append(shd)
                mar = OxmlElement("w:tcMar")
                for mside, mval in (("top", "80"), ("bottom", "80"), ("left", "120"), ("right", "120")):
                    me = OxmlElement(f"w:{mside}")
                    me.set(qn("w:w"), mval)
                    me.set(qn("w:type"), "dxa")
                    mar.append(me)
                tcPr.append(mar)
                cp = cell.paragraphs[0]
                cp.paragraph_format.space_before = Pt(1)
                cp.paragraph_format.space_after = Pt(1)
                cp.paragraph_format.line_spacing = 1.25
                cr = cp.add_run(val)
                cr.bold = (ri == 0 or ci == 0)
                cr.font.size = Pt(9.5)
                cr.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF) if ri == 0 else (RGBColor(0x0F, 0x27, 0x44) if ci == 0 else RGBColor(0x33, 0x41, 0x55))
        syn_els = [p_ch._element, tbl_c._element]
        for se in syn_els:
            body.remove(se)
        appx_chaps.insert(0, ("caliber", p_ch._element, syn_els))
        added_caliber = True

    if appx_chaps or dropped_exec or dropped_hyg or added_caliber:
        order_rank = {"caliber": 1, "combined": 2, "glossary": 3}
        appx_chaps.sort(key=lambda x: order_rank.get(x[0], 9))

        cn_idx = 0
        for h_el, _ in main_chaps:
            txt = _p_text(h_el)
            m_cn = re.match(r"^[一二三四五六七八九十]+、\s*(.+)$", txt)
            if m_cn and cn_idx < len(_CN_NUMS):
                _replace_heading_text(h_el, f"{_CN_NUMS[cn_idx]}、{m_cn.group(1).strip()}")
                cn_idx += 1

        for idx_a, (kind, h_el, els) in enumerate(appx_chaps):
            txt = _p_text(h_el)
            if kind == "combined":
                clean_t = "口径与边界与专业术语注释" if "术语" in txt else "口径与边界"
            else:
                clean_t = re.sub(
                    r"^(?:第[一二三四五六七八九十]+章\s*|[一二三四五六七八九十]+、|附录[一二三四\d]*[：:、\s]*)",
                    "",
                    txt,
                ).strip()
            lbl = f"附录{_CN_NUMS[idx_a]}：{clean_t}" if idx_a < len(_CN_NUMS) else f"附录：{clean_t}"
            _replace_heading_text(h_el, lbl)

        for el in content_els:
            body.remove(el)
        new_order = list(prefix_els)
        for _, els in main_chaps:
            new_order.extend(els)
        for _, _, els in appx_chaps:
            new_order.extend(els)
        for el in new_order:
            if sect_pr is not None:
                sect_pr.addprevious(el)
            else:
                body.append(el)
        modified = True

    # Inject unified executive-grade 2-tier 「数据洞察」 cards right BEFORE Chapter 1
    already_has_ins = any((para.text or "").strip().startswith("数据洞察") for para in doc.paragraphs[:30])
    if isinstance(payload, Mapping) and not already_has_ins:
        anchor_el = main_chaps[0][0] if main_chaps else None
        new_els = render_docx_data_insights_section(doc, items, tokenizer=tokenizer, scope_note=scope_note)
        p_h_el = new_els[0] if new_els else None

        if anchor_el is not None and new_els:
            # Distinguish full-page executive covers from compact top header banners so we NEVER leave an 80%-blank Page 1!
            anchor_ppr = anchor_el.find(qn("w:pPr"))
            anchor_pbb = anchor_ppr.find(qn("w:pageBreakBefore")) if anchor_ppr is not None else None
            wp_ns = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
            prefix_has_full_cover_img = any(
                int(ext.attrib.get("cy", "0")) > 5000000
                for pe in prefix_els[:6]
                for ext in pe.iter(f"{wp_ns}extent")
            ) if prefix_els else False
            prefix_tbl_rows = sum(
                len(pe.findall(qn("w:tr"))) for pe in prefix_els if pe.tag == qn("w:tbl")
            )
            is_substantial_cover = prefix_has_full_cover_img or (prefix_tbl_rows >= 5)

            prefix_has_break = any(
                any(b.attrib.get(qn("w:type")) == "page" for b in pe.iter(qn("w:br")))
                or pe.find(".//" + qn("w:sectPr")) is not None
                for pe in prefix_els[-3:]
            ) if prefix_els else False

            if is_substantial_cover:
                if anchor_pbb is not None and p_h_el is not None:
                    anchor_ppr.remove(anchor_pbb)
                    hppr = p_h_el.find(qn("w:pPr"))
                    if hppr is None:
                        hppr = OxmlElement("w:pPr")
                        p_h_el.insert(0, hppr)
                    if hppr.find(qn("w:pageBreakBefore")) is None:
                        hppr.append(OxmlElement("w:pageBreakBefore"))
                elif not prefix_has_break:
                    from docx.enum.text import WD_BREAK
                    p_brk = doc.add_paragraph()
                    p_brk.add_run().add_break(WD_BREAK.PAGE)
                    new_els.insert(0, p_brk._element)
            else:
                # Compact top banner / 1-row KPI strip: remove any redundant trailing page-break so Page 1 flows naturally!
                if anchor_pbb is not None:
                    anchor_ppr.remove(anchor_pbb)
                for pe in list(prefix_els[-3:]):
                    if pe.tag == qn("w:p") and not _p_text(pe) and pe.find(".//" + qn("w:drawing")) is None:
                        if any(b.attrib.get(qn("w:type")) == "page" for b in pe.iter(qn("w:br"))):
                            try:
                                body.remove(pe)
                            except ValueError:
                                pass

            for nel in new_els:
                body.remove(nel)
                anchor_el.addprevious(nel)
        modified = True

    # Split cramped single-paragraph 「需要注意的点」 ("1. ... 2. ... 3. ...") into crisp sub-paragraphs before B2B table styling
    for tbl in doc.tables:
        for row in tbl.rows:
            if len(row.cells) < 2:
                continue
            c0_txt = (row.cells[0].text or "").strip()
            if c0_txt != "需要注意的点":
                continue
            val_cell = row.cells[1]
            raw_lines: List[str] = []
            for cp in val_cell.paragraphs:
                ptxt = (cp.text or "").strip()
                if not ptxt:
                    continue
                for seg in ptxt.splitlines():
                    seg = seg.strip()
                    if not seg:
                        continue
                    parts = re.split(r"(?<=[。！？；;])\s*(?=[2-9]\.\s*)|\s+(?=[2-9]\.\s+[^0-9])", seg)
                    for sp in parts:
                        sp = sp.strip()
                        if sp:
                            raw_lines.append(sp)
            if len(raw_lines) >= 2 and (len(val_cell.paragraphs) < len(raw_lines) or any("\n" in (p0.text or "") for p0 in val_cell.paragraphs)):
                base_sz = Pt(8.6)
                base_rgb = RGBColor(0x1E, 0x29, 0x3B)
                tc = val_cell._tc
                for old_p in list(tc.findall(qn("w:p"))):
                    tc.remove(old_p)
                for idx_ln, ln_txt in enumerate(raw_lines):
                    np = val_cell.add_paragraph()
                    np.paragraph_format.space_before = Pt(1.0 if idx_ln == 0 else 2.0)
                    np.paragraph_format.space_after = Pt(2.5 if idx_ln < len(raw_lines) - 1 else 1.0)
                    np.paragraph_format.line_spacing = 1.26
                    nr = np.add_run(ln_txt)
                    nr.font.name = "微软雅黑"
                    nr.font.size = base_sz
                    nr.font.color.rgb = base_rgb

    # Apply the final print layout after assembling the report content.
    from docx_report_kit import upgrade_docx_to_b2b_flagship

    upgrade_docx_to_b2b_flagship(doc, payload, docx_path=p)

    # Global post-pass text hygiene across all paragraphs & tables (unify ［］→【】, remove buck-passing/jargon/第-名)
    for t_node in doc.element.body.iter(qn("w:t")):
        tx = t_node.text or ""
        if not tx:
            continue
        tx2 = tx.replace("［", "【").replace("］", "】")
        tx2 = tx2.replace("第-名", "入围上榜")
        tx2 = tx2.replace("接口原始精度", "原始披露精度")
        # Older snapshots store pagination codes in the appendix. Keep all reported counts.
        if "上游 total=" in tx2 or "停止原因 " in tx2:
            tx2 = tx2.replace("上游 total=未返回有效总量", "来源未披露有效总量")
            tx2 = tx2.replace("上游 total=", "来源记录总量为 ").replace("实际请求 ", "本次查阅 ")
            tx2 = tx2.replace("停止原因 max_pages", "已达本次采样页数上限")
            tx2 = tx2.replace("停止原因 total_exhausted", "已核对至末页")
            tx2 = re.sub(r"停止原因 missing_total\b", "总量未披露，覆盖比例不详", tx2)
        tx2 = tx2.replace("；如需扩展明细深度，可按需扩大分页采样范围", "")
        tx2 = tx2.replace("如需扩展明细深度，可按需扩大分页采样范围", "")
        tx2 = tx2.replace("如需分析更长年度复展趋势可扩大分页采样范围", "如需延伸更长年度复展追踪可按专题定向核查")
        tx2 = re.sub(r"(?:^|[，,；;｜|]\s*)(?:基数|产线数|主营产品数)[：:]\s*-(?=\s*(?:[，,；;｜|。]|$))", "", tx2)
        if tx2 != tx:
            t_node.text = tx2

    # Keep compact appendix tables intact. Long tables repeat their header on later pages.
    from docx.oxml import OxmlElement as _OxmlEl

    body_els_final = list(doc.element.body)
    for idx_b, el in enumerate(body_els_final):
        if el.tag != qn("w:p"):
            continue
        htxt = _p_text(el)
        if not (htxt.startswith("附录一") or htxt.startswith("附录二")):
            continue
        for k_off in range(0, 3):
            if idx_b + k_off >= len(body_els_final):
                break
            nxt = body_els_final[idx_b + k_off]
            if nxt.tag == qn("w:p"):
                nxt.get_or_add_pPr().keepNext_val = True
            elif nxt.tag == qn("w:tbl"):
                trs = list(nxt.findall(qn("w:tr")))
                compact = len(trs) <= 8 and sum(len(t.text or "") for t in nxt.iter(qn("w:t"))) <= 600
                for ri, tr in enumerate(trs):
                    trPr = tr.find(qn("w:trPr"))
                    if trPr is None:
                        trPr = _OxmlEl("w:trPr")
                        tr.insert(0, trPr)
                    if trPr.find(qn("w:cantSplit")) is None:
                        tbl_hdr_n = trPr.find(qn("w:tblHeader"))
                        if tbl_hdr_n is not None:
                            tbl_hdr_n.addprevious(_OxmlEl("w:cantSplit"))
                        else:
                            trPr.append(_OxmlEl("w:cantSplit"))
                    if ri == 0 and trPr.find(qn("w:tblHeader")) is None:
                        trPr.append(_OxmlEl("w:tblHeader"))
                    if ri < len(trs) - 1 and (compact or ri < 2):
                        for tp in tr.iter(qn("w:p")):
                            tp.get_or_add_pPr().keepNext_val = True
                break

    # Always normalize OOXML typography across docDefaults, styles, theme, fontTable, body, tables, headers & footers
    normalize_docx_typography(doc, font_name="微软雅黑")
    doc.save(str(p))
    return True


# --------------------------------------------------------------------------- #
# Universal V3 Hard-Gate Auditors (30-Point Word Gate + HTML JS Syntax Gate)
# --------------------------------------------------------------------------- #

_V3_DOCX_REDUNDANT_RE = re.compile(
    r"(核心.{0,8}研判|核心结论摘要|执行摘要与报告导览|执行摘要|核心决策摘要|决策研判摘要|竞争研判摘要|审计研判摘要|研判摘要|四维先行研判)"
)
_V3_DOCX_LEAK_RE = re.compile(
    r"(?i)(\bmcp\b|-mcp-server|\b[a-z0-9-]+-skill\b|本\s*skill|专项\s*skill|"
    r"不能据此推断|不能推出|不能推定|只用于核验线索|不能视为两次独立信号|扩大分页采样范围|"
    r"接口原始精度|明细含未完整采集的来源|数据问题发现以及处理方式|数据清洗|待清洗噪声|"
    r"自动路由依据|智能模式识别|--max-pages|待AI语义审校|数据草稿)"
)
_V3_DOCX_GARBAGE_RE = re.compile(
    r"(style\s*=|text-align:|font-size:|display:\s*none|</?(?:p|div|span|br|table|td|tr|strong|font)\b|"
    r"&(?:nbsp|lt|gt|amp|quot);|\bNaN\b|\bundefined\b|\{\s*['\"]\w+['\"]\s*:)"
)
_V3_DOCX_RAW_KV_RE = re.compile(r"\b[a-z]+[A-Z][A-Za-z0-9_]*\s*[:=]\s*\S+")
_V3_DOCX_RETIRED_RE = re.compile(
    r"(可筛选看板|交互看板|交互式看板|HTML\s*看板|Excel\s*拓展台账|配套\s*Excel|导出.*Excel|\.xlsx|\.pdf|IM\s*速报)",
    re.I,
)
_V3_DOCX_CONF_TAG_RE = re.compile(r"(?:样本观察\s*[（(]|(?:高|中|低)置信\s*[（(])")
_V3_DOCX_TRUNC_DATE_RE = re.compile(r"202\d-\d{2}-\d(?!\d)")
_V3_DOCX_BOILERPLATE = (
    "可以看出主体已展现出跨区域或跨实体的产业链协同",
    "不宜局限于单一节点",
    "可以看出存在明确风险敞口，实务推进前须",
    "当前阶段的优先落脚点在于",
    "当前核心落脚点在于",
)
_V3_XLSX_LEAK_RE = re.compile(
    r"(?i)(数据问题发现以及处理方式|数据清洗|清洗说明|扩大分页采样范围|接口原始精度|"
    r"\bmcp\b|-mcp-server|\b[a-z0-9-]+-skill\b|本\s*skill|专项\s*skill|--max-pages|\.pdf\b|im\s*速报)"
)
_V3_XLSX_MD_BOLD_RE = re.compile(r"(?<!\*)\*\*([^\s*][^*\n]{1,60}?[^\s*])\*\*(?!\*)")
_V3_MONO_FONTS = {"menlo", "consolas", "courier new", "sf mono", "monaco", "dejavu sans mono"}


def audit_docx_quality(
    docx_path: pathlib.Path,
    *,
    has_xlsx: bool = False,
    has_html: bool = False,
    expected_insights: Optional[int] = None,
    expected_scope_note: str = "",
    payload: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Run the V3 institutional Word (.docx) quality hard-gate.

    Verifies standalone full-bleed A4 cover, suppressed Page-1 header/footer, 100% 微软雅黑 + zh-CN typography,
    colored one-sentence 「数据洞察」, zero redundant executive summaries, sequential Chinese chapters,
    bottom 2-part styled appendices, zero leaks/HTML/KV/None/rare brackets, and zero retired-format references.
    """
    import zipfile
    import xml.etree.ElementTree as _ET
    import docx as _docx
    from docx.oxml.ns import qn as _qn

    p = pathlib.Path(docx_path)
    errs: List[str] = []
    checks: Dict[str, Any] = {}
    if not p.is_file():
        return {"ok": False, "errors": [f"Word 交付物不存在：{p.name}"], "checks": checks}

    W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    WP_NS = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"

    # 1. OOXML package typography, dynamic page-number footer & media checks
    bad_fonts: List[str] = []
    bad_lang = False
    has_page_field = False
    media_cnt = 0
    with zipfile.ZipFile(p) as zf:
        media_cnt = sum(1 for n in zf.namelist() if n.startswith("word/media/"))
        for xn in zf.namelist():
            if xn in ("word/document.xml", "word/header1.xml", "word/footer1.xml", "word/header2.xml", "word/footer2.xml", "word/footer3.xml"):
                root = _ET.fromstring(zf.read(xn))
                if xn.startswith("word/footer"):
                    for instr in root.iter(f"{W_NS}instrText"):
                        if "PAGE" in (instr.text or ""):
                            has_page_field = True
                for rf in root.iter(f"{W_NS}rFonts"):
                    for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
                        v = rf.attrib.get(f"{W_NS}{attr}")
                        if v and v != "微软雅黑" and v.lower() not in _V3_MONO_FONTS:
                            if len(bad_fonts) < 5:
                                bad_fonts.append(f"{xn}:{attr}={v}")
            elif xn == "word/styles.xml":
                sroot = _ET.fromstring(zf.read(xn))
                dd = sroot.find(f"{W_NS}docDefaults")
                if dd is not None:
                    lg = dd.find(f".//{W_NS}lang")
                    if lg is None or lg.attrib.get(f"{W_NS}eastAsia") != "zh-CN":
                        bad_lang = True

    checks["v3_docx_media_count"] = media_cnt
    checks["v3_docx_font_ok"] = (not bad_fonts) and (not bad_lang)
    checks["v3_docx_page_number_footer_ok"] = has_page_field
    if media_cnt == 0:
        errs.append("Word 交付物缺少嵌入式高清图表或封面底图（media=0）")
    if bad_fonts:
        errs.append(f"Word 存在非「微软雅黑」字体回退节点：{', '.join(bad_fonts)}")
    if bad_lang:
        errs.append("Word styles.xml docDefaults 缺少 w:lang eastAsia=zh-CN 声明")
    if not has_page_field:
        errs.append("Word 正文页脚缺少动态页码域（PAGE / NUMPAGES）")

    # 2. Structural & content checks
    doc = _docx.Document(str(p))
    from word_report_style import cover_elements, has_visible_borders

    checks["v3_docx_borderless"] = not has_visible_borders(doc)
    if not checks["v3_docx_borderless"]:
        errs.append("Word 正文、表格或页眉页脚仍有可见边框")
    body = doc.element.body
    p_map = {x._element: x for x in doc.paragraphs}
    t_map = {x._element: x for x in doc.tables}

    blocks: List[Tuple[Any, ...]] = []
    for ch in body:
        tag = ch.tag.split("}")[-1]
        if tag == "p":
            po = p_map.get(ch)
            txt = (po.text or "").strip() if po else ""
            st = po.style.name if (po and po.style) else ""
            colors = sorted({str(r.font.color.rgb) for r in po.runs if r.text.strip() and r.font.color and r.font.color.rgb}) if po else []
            blocks.append(("p", txt, st, colors, ch))
        elif tag == "tbl":
            to = t_map[ch]
            r0 = [c.text.strip().replace("\n", " ")[:30] for c in to.rows[0].cells] if to.rows else []
            allt = "\n".join(c.text.strip() for r in to.rows for c in r.cells)
            blocks.append(("tbl", len(to.rows), len(to.columns), r0, allt, to, ch))

    # 2a. Standalone A4 cover (Plan-A native vector cover OR full-bleed artwork) + Page-1 header/footer suppressed
    cover = cover_elements(body)
    editable = (
        bool(cover)
        and all(el in p_map and el.find(".//" + _qn("w:txbxContent")) is None for el in cover)
        and sum(bool(p_map[el].text.strip()) for el in cover) >= 2
    )
    checks["v3_docx_editable_cover"] = editable
    if payload is not None:
        from word_report_style import scenario_style_errors
        from word_scenario import scenario_id

        number = scenario_id(payload)
        style_errors = scenario_style_errors(doc, cover, number)
        checks["v3_docx_scenario_id"] = number
        checks["v3_docx_scene_style"] = editable and not style_errors
        errs.extend(style_errors)
        if not editable and not style_errors:
            errs.append("Word 场景封面须使用可编辑文字")
    has_plan_a_vector_cover = any(
        bm.attrib.get(_qn("w:name")) == "_PLAN_A_INSTITUTIONAL_COVER"
        for bm in body.iter(_qn("w:bookmarkStart"))
    )
    has_a4_cover = has_plan_a_vector_cover or any(
        int(ext.attrib.get("cy", "0")) > 7000000
        for b in blocks[:8]
        if b[0] == "p"
        for ext in b[4].iter(f"{WP_NS}extent")
    )
    sec0 = doc.sections[0]
    sec0_hf_empty = (
        not any(pp.text.strip() for pp in sec0.header.paragraphs)
        and not any(pp.text.strip() for pp in sec0.footer.paragraphs)
    )
    cover_hf_ok = bool(sec0.different_first_page_header_footer) or (len(doc.sections) >= 2 and sec0_hf_empty)
    checks["v3_docx_cover_ok"] = has_a4_cover and cover_hf_ok and (not has_plan_a_vector_cover or editable)
    if has_plan_a_vector_cover and not editable:
        errs.append("Word 封面须使用可编辑段落并独立分页，不能用表格或文本框排版")
    if not has_a4_cover:
        errs.append("Word 缺少独立全幅 A4 精装封面页（wp:extent cy <= 7,000,000）")
    if not cover_hf_ok:
        errs.append("Word 封面页未隐藏页眉页脚（different_first_page_header_footer 未开启）")

    # 2b. Headings, Data Insights, Chapters, Appendices
    headings: List[Tuple[int, str]] = []
    ins_idx = app1_idx = app2_idx = -1
    for i, b in enumerate(blocks):
        if b[0] == "p" and b[1]:
            txt, st = b[1], b[2]
            is_h = (
                st.startswith("Heading")
                or txt in ("数据洞察", "附录一：口径与边界", "附录二：指标口径与专业术语注释", "执行摘要与报告导览", "报告总览与导览")
                or (len(txt) <= 50 and bool(re.match(r"^(?:[一二三四五六七八九十]+、|附录[一二])", txt)) and not txt.endswith("。"))
            )
            if is_h:
                headings.append((i, txt))
            if txt == "数据洞察" and ins_idx == -1:
                ins_idx = i
            if txt.startswith("附录一") and "口径" in txt:
                app1_idx = i
            if txt.startswith("附录二") and ("术语" in txt or "指标" in txt):
                app2_idx = i

    if ins_idx == -1:
        errs.append("Word 缺少顶部「数据洞察」板块")
    if app1_idx == -1 or app2_idx == -1:
        errs.append("Word 文末缺少完整的双附录（「附录一：口径与边界」与「附录二：指标口径与专业术语注释」）")
    else:
        after_app1 = [h[1] for h in headings if h[0] > app1_idx and not h[1].startswith("附录")]
        if after_app1:
            errs.append(f"Word 附录未置于文末（其后仍存在章节：{after_app1[:2]}）")

    # Redundant executive summaries & chapter numbering sequence
    for _, htxt in headings:
        if _V3_DOCX_REDUNDANT_RE.search(htxt) and htxt != "数据洞察":
            errs.append(f"Word 仍残留与「数据洞察」重复的摘要章节：{htxt}")
            break
    for b in blocks:
        if b[0] == "tbl":
            hdr = " ".join(b[3])
            if any(k in hdr for k in ("核心研判", "核心竞争研判", "核心决策研判", "核心结论摘要", "研判标签", "KEY TAKEAWAY")):
                errs.append(f"Word 仍残留重复的核心研判摘要表格：{hdr[:40]}")
                break

    ch_nums = [m.group(1) for _, htxt in headings for m in [re.match(r"^([一二三四五六七八九十]+)、", htxt)] if m]
    if ch_nums and ch_nums != list(_CN_NUMS[: len(ch_nums)]):
        errs.append(f"Word 中文章节编号不连续或存在重复：{ch_nums}")

    # 2b-extra. B2B Enterprise Flagship Structure Checks: TOC, Chapter Narrative Prose, Framed Chart Exhibits & 图表解读
    has_toc = any(b[0] == "p" and b[1] in ("报告章节目录", "目录") for b in blocks[: max(12, app1_idx if app1_idx != -1 else len(blocks))])
    checks["v3_docx_toc_ok"] = has_toc or len(ch_nums) < 2
    if len(ch_nums) >= 2 and not has_toc:
        errs.append("Word 缺少「报告章节目录」（B2B 报告须在正文前提供结构化章节导览目录）")

    # Verify every business chapter has >= 1 analytical narrative paragraph (no bare-table data dumps!)
    biz_h_indices = [idx_h for idx_h, htxt in headings if re.match(r"^[一二三四五六七八九十]+、", htxt)]
    zero_prose_chaps: List[str] = []
    for pos_c, start_bi in enumerate(biz_h_indices):
        end_bi = biz_h_indices[pos_c + 1] if pos_c + 1 < len(biz_h_indices) else (app1_idx if app1_idx != -1 else len(blocks))
        chap_prose = 0
        for sb in blocks[start_bi + 1 : end_bi]:
            if sb[0] == "p":
                stx = sb[1]
                if (
                    len(stx) >= 38
                    and not stx.startswith(("■ ", "◆ ", "▎", "注：", "*注：", "说明：", "数据来源："))
                    and not re.match(r"^(?:表|图)\s*[\d\-一二三四五六七八九十]", stx)
                ):
                    chap_prose += 1
            elif sb[0] == "tbl" and sb[2] == 1 and not sb[6].findall(".//" + _qn("w:drawing")):
                if len(sb[4].strip()) >= 40:
                    chap_prose += 1
        if chap_prose == 0:
            zero_prose_chaps.append(blocks[start_bi][1][:26])
    checks["v3_docx_zero_prose_chapters"] = len(zero_prose_chaps)
    if zero_prose_chaps:
        errs.append(f"Word 存在缺少分析论述正文的裸表章节：{zero_prose_chaps[:3]}")

    # Keep each chart together with the corresponding interpretation.
    naked_body_charts = sum(
        1
        for bi_idx, b in enumerate(blocks)
        if bi_idx >= 3 and b[0] == "p" and bool(b[4].findall(".//" + f"{WP_NS}inline"))
    )
    inline_chart_total = len(doc.inline_shapes)
    from chart_evidence import figure_evidence
    figures = [b for b in blocks if b[0] == "tbl" and b[6].findall(".//" + f"{WP_NS}inline")]
    missing = 0
    mismatched = 0
    for figure in figures:
        footer = "".join(c.text for c in figure[5].rows[-1].cells)
        if "图表解读" not in footer or not footer.split("图表解读", 1)[-1].strip():
            missing += 1
        expected = "".join(figure_evidence(doc, figure[6]))
        if expected and expected not in footer:
            mismatched += 1
    checks["v3_docx_framed_charts_ok"] = not (naked_body_charts or missing or mismatched or (inline_chart_total and not figures))
    checks["v3_docx_chart_mismatches"] = mismatched
    if naked_body_charts > 0:
        errs.append(f"Word 存在 {naked_body_charts} 张图片未与图表解读放在同一组")
    if missing or (inline_chart_total and not figures):
        errs.append("Word 有图表缺少独立解读")
    if mismatched:
        errs.append(f"Word 有 {mismatched} 张图的解读与本图源数据不一致")

    # 2c. Data Insights bullet & executive card quality
    if ins_idx != -1:
        bullets: List[str] = []
        body_sentences: List[str] = []
        has_sparse_notice = False
        has_scope_note = False
        card_count = 0
        flat_para_count = 0
        b_colors: set = set()
        for b in blocks[ins_idx + 1 :]:
            if b[0] == "p":
                t = b[1]
                if re.match(r"^(?:[一二三四五六七八九十]+、|附录|报告章节目录|目录)", t):
                    break
                if t == INSIGHTS_INSUFFICIENT_NOTICE:
                    has_sparse_notice = True
                if t == expected_scope_note:
                    has_scope_note = True
                if re.match(r"^0?\d\s*[｜|]", t):
                    flat_para_count += 1
                    bullets.append(t)
                    body_sentences.append(t)
                    b_colors.update(b[3])
            elif b[0] == "tbl":
                has_ins_card = False
                for row in b[5].rows:
                    for cell in row.cells:
                        ps = [pp.text.strip() for pp in cell.paragraphs if pp.text.strip()]
                        if ps and re.match(r"^0?\d\s*[｜|]", ps[0]):
                            has_ins_card = True
                            if len(ps) > 2:
                                errs.append("Word「数据洞察」每条发现应在同一段内写明事实与判断")
                            elif len(ps) == 2:
                                body_sentences.append(ps[1])
                            else:
                                body_sentences.append(ps[0])
                            bullets.append(" ".join(ps))
                            for pp in cell.paragraphs:
                                for r in pp.runs:
                                    if r.text.strip() and r.font.color and r.font.color.rgb:
                                        b_colors.add(str(r.font.color.rgb))
                if has_ins_card:
                    card_count += 1
        checks["v3_docx_insight_bullets"] = len(bullets)
        checks["v3_docx_insight_cards"] = card_count
        checks["v3_docx_insight_colors"] = len(b_colors)
        if expected_insights is not None and len(bullets) != expected_insights:
            errs.append(f"Word「数据洞察」有 {len(bullets)} 条，与数据包的 {expected_insights} 条不一致")
        if not bullets:
            if not has_sparse_notice:
                errs.append("Word「数据洞察」缺少条目或证据不足说明")
            if expected_scope_note and not has_scope_note:
                errs.append("Word「数据洞察」缺少数据质量说明")
        elif has_sparse_notice:
            errs.append("Word「数据洞察」同时展示研判条目和证据不足说明")
        elif flat_para_count > 0:
            errs.append(f"Word「数据洞察」仍存在 {flat_para_count} 条内容未按标题和正文分组排版")
        elif len(b_colors) < min(3, len(bullets) + 1):
            errs.append(f"Word「数据洞察」缺少多色语义关键词高亮（仅检出 {len(b_colors)} 色）")
        for idx_bt, bt in enumerate(bullets):
            sent_check = body_sentences[idx_bt] if idx_bt < len(body_sentences) else bt
            if re.search(r"(失信被执行人\s*0\s*条|失信\s*0|限制高消费\s*0\s*条|限高\s*0)", bt) and ("刚性司法或信用敞口" in bt or "直接威胁" in bt):
                errs.append(f"Word「数据洞察」出现零风险却判定高危的事实矛盾：{bt[:60]}")
                break
            if any(label in bt for label in ("【风控洁净】", "【本次未发现异常】")) and re.search(r"(?:司法(?:风险|红线)|红线|风险)预警\s*[1-9]\d*\s*[家条项笔次个]", bt):
                errs.append(f"Word「数据洞察」标签与证据矛盾（检出风险预警却标注未发现异常）：{bt[:60]}")
                break
            if ("【风险警示】" in bt or "【当期红线】" in bt) and "无新增被执行" in bt and re.search(r"失信(?:被执行人)?\s*0", bt) and re.search(r"(?:限制高消费|限高)\s*0", bt):
                errs.append(f"Word「数据洞察」标签与证据矛盾（无新增被执行且失信/限高为 0 却标注红线警示）：{bt[:60]}")
                break
            if sent_check.count("｜") >= 4:
                errs.append(f"Word「数据洞察」含原始多竖线拼接明细，未转为连贯语句：{sent_check[:60]}")
                break
            if any(bp in bt for bp in _V3_DOCX_BOILERPLATE):
                errs.append(f"Word「数据洞察」出现空泛套话模板：{bt[:60]}")
                break
            if _V3_DOCX_CONF_TAG_RE.search(bt):
                errs.append(f"Word「数据洞察」泄露内部置信/样本观察标签：{bt[:60]}")
                break
            if _V3_DOCX_TRUNC_DATE_RE.search(bt):
                errs.append(f"Word「数据洞察」出现截断日期残片：{bt[:60]}")
                break

    # 2d. Full-text hygiene (leaks, rare brackets, raw HTML/CSS, raw KV, None, retired refs, empty 需要注意的点)
    all_texts = [b[1] for b in blocks if b[0] == "p" and b[1]] + [b[4] for b in blocks if b[0] == "tbl" and b[4]]
    for sec in doc.sections:
        for hf in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
            if hf:
                all_texts.extend(pp.text.strip() for pp in hf.paragraphs if pp.text.strip())
    full_text = "\n".join(all_texts)

    m_leak = _V3_DOCX_LEAK_RE.search(full_text)
    if m_leak:
        errs.append(f"Word 命中禁用/工程/甩锅/清洗词「{m_leak.group(0)}」")
    if "［" in full_text or "］" in full_text:
        errs.append("Word 残留生僻全角括号「［］」，应统一为「【】」")
    if "第-名" in full_text:
        errs.append("Word 残留未清洗空位次占位符「第-名」")
    if re.search(r"\*\*[^\s*][^*\n]{1,60}?[^\s*]\*\*", full_text):
        errs.append("Word 残留未解析 Markdown 粗体符号「**」")
    m_garb = _V3_DOCX_GARBAGE_RE.search(full_text)
    if m_garb:
        errs.append(f"Word 泄露原始 HTML/CSS/JSON 残片「{m_garb.group(0)}」")
    for m_kv in _V3_DOCX_RAW_KV_RE.finditer(full_text):
        tok = m_kv.group(0)
        if not tok.startswith(("http:", "https:", "ISO:", "UTF:", "GB:", "ICP:", "SHA:", "API:")):
            errs.append(f"Word 泄露未中文格式化的原始英文字段「{tok[:40]}」")
            break
    if re.search(r"(?<!\w)None(?!\w)", full_text):
        errs.append("Word 泄露原始 Python 空值字面量「None」")
    for m_ret in _V3_DOCX_RETIRED_RE.finditer(full_text):
        tok = m_ret.group(0)
        if ("Excel" in tok or ".xlsx" in tok) and has_xlsx:
            continue
        if ("看板" in tok or "HTML" in tok) and has_html:
            continue
        errs.append(f"Word 残留已退场交付物引用「{tok}」")
        break
    for t in doc.tables:
        for row in t.rows:
            cells = [c.text.strip() for c in row.cells]
            if len(cells) >= 2 and cells[0] == "需要注意的点":
                if not cells[1] or cells[1] in ("-", "无", "暂无", "—"):
                    errs.append("Word 附录存在空的「需要注意的点」占位行")
                    break
                if len(row.cells[1].paragraphs) == 1 and re.search(r"1\.\s+.+\s+2\.\s+", cells[1]):
                    errs.append("Word 附录「需要注意的点」未分行拆段（挤在单一长段落中）")
                    break

    # 2e. Anti-Truncation & Balanced-Bracket Hard Gate (Cover, Header/Footer, Overview, TOC, Exhibits, Action Matrix & Tables)
    def _unclosed_pair(s: str) -> str:
        for _o, _c in (("（", "）"), ("(", ")"), ("「", "」"), ("【", "】"), ("《", "》")):
            if s.count(_o) > s.count(_c):
                return f"{_o}{_c}"
        return ""

    trunc_errs: List[str] = []
    if cover:
        cov_ps = [p_map[el].text.strip() for el in cover if el in p_map and p_map[el].text.strip()]
        for cp in cov_ps:
            if "…" in cp or "..." in cp:
                trunc_errs.append(f"封面文本存在省略号截断：{cp[:48]}")
            if _unclosed_pair(cp):
                trunc_errs.append(f"封面文本存在未闭合括号（{_unclosed_pair(cp)}）：{cp[:48]}")
            if cp.startswith("◆ ") and any(mk in cp for mk in ("生成日期", "报告日期", "数据模式", "适用场景")):
                trunc_errs.append(f"封面维度标签混入元信息字段：{cp[:56]}")
            if cp.rstrip("。") in ("核心量化指标一览", "核心业务指标总览", "核心指标总览"):
                trunc_errs.append(f"封面误抓取章节小标题：{cp}")
            if re.search(r"(?:202\d-\d{2}-\d$|[、，：；]$)", cp):
                trunc_errs.append(f"封面文本存在异常截断结尾：{cp[-48:]}")
    # Check Headers & Footers
    for sec in doc.sections:
        for hf in (sec.header, sec.footer):
            if hf:
                for ht in hf.tables:
                    for hr in ht.rows:
                        for hc in hr.cells:
                            htx = hc.text.strip()
                            if htx and ("…" in htx or "..." in htx or _unclosed_pair(htx) or htx.endswith(("·", "｜", "、", "，", "：", "/"))):
                                trunc_errs.append(f"页眉/页脚存在截断或未闭合括号：{htx[:48]}")
    # Check Overview Briefing, Baseline, TOC, Exhibit Takeaway & Action Matrix + All Table Cells for unclosed brackets & dangling cuts
    for tt in doc.tables:
        r0_chk = " | ".join(c.text.strip().replace("\n", " ") for c in tt.rows[0].cells) if tt.rows else ""
        is_struct_panel = (
            "研究导读" in r0_chk
            or r0_chk.startswith("交付体例")
            or "章节编号" in r0_chk
            or "推进阶段与优先级" in r0_chk or "核验事项" in r0_chk
            or (len(tt.columns) == 1 and len(tt.rows) == 3 and "图表解读" in tt.rows[2].cells[0].text)
        )
        for rr in tt.rows:
            for cc in rr.cells:
                ctx = cc.text.strip()
                if not ctx:
                    continue
                if is_struct_panel and ("…" in ctx or "..." in ctx):
                    trunc_errs.append(f"核心总览/目录/解读/行动板块存在省略号截断：{ctx[:48]}")
                ub = _unclosed_pair(ctx)
                if ub:
                    trunc_errs.append(f"表格存在未闭合括号（{ub}）：{ctx[:52]}")
                if len(ctx) > 12 and re.search(r"(?:202\d-\d{2}-\d$|[、，：；]$)", ctx):
                    trunc_errs.append(f"表格单元格存在截断残尾：{ctx[-48:]}")
            if len(trunc_errs) >= 4:
                break
        if len(trunc_errs) >= 4:
            break
    for pp in doc.paragraphs:
        ptx = (pp.text or "").strip()
        if ptx and _unclosed_pair(ptx):
            trunc_errs.append(f"正文段落存在未闭合括号（{_unclosed_pair(ptx)}）：{ptx[:52]}")
            if len(trunc_errs) >= 5:
                break

    checks["v3_docx_no_truncation_ok"] = len(trunc_errs) == 0
    for te in trunc_errs[:3]:
        errs.append(f"Word {te}")

    checks["v3_docx_hard_gate_ok"] = len(errs) == 0
    return {"ok": len(errs) == 0, "errors": errs, "checks": checks}


def audit_xlsx_quality(xlsx_path: pathlib.Path) -> Dict[str, Any]:
    """Validate Excel (.xlsx) workbooks against V3 hygiene rules (no retired cleaning sections, leaks, or raw Markdown)."""
    p = pathlib.Path(xlsx_path)
    errs: List[str] = []
    checks: Dict[str, Any] = {}
    if not p.is_file():
        return {"ok": True, "errors": errs, "checks": checks}
    try:
        import openpyxl
    except Exception:
        return {"ok": True, "errors": errs, "checks": checks}

    wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
    try:
        for sn in wb.sheetnames:
            m_sn = _V3_XLSX_LEAK_RE.search(sn)
            if m_sn:
                errs.append(f"Excel 工作表名命中禁用/已退场词「{m_sn.group(0)}」：{p.name}::{sn}")
            ws = wb[sn]
            for ri, row in enumerate(ws.iter_rows(values_only=True), 1):
                for ci, val in enumerate(row, 1):
                    if not isinstance(val, str) or not val:
                        continue
                    m_lk = _V3_XLSX_LEAK_RE.search(val)
                    if m_lk:
                        errs.append(f"Excel 命中禁用/已退场词「{m_lk.group(0)}」：{p.name}::{sn}!R{ri}C{ci}")
                        break
                    m_md = _V3_XLSX_MD_BOLD_RE.search(val)
                    if m_md:
                        errs.append(f"Excel 泄露未清洗 Markdown 粗体「{m_md.group(0)[:32]}」：{p.name}::{sn}!R{ri}C{ci}")
                        break
                if len(errs) >= 6:
                    break
            if len(errs) >= 6:
                break
    finally:
        wb.close()

    checks["v3_xlsx_hard_gate_ok"] = len(errs) == 0
    return {"ok": len(errs) == 0, "errors": errs, "checks": checks}


def audit_html_js_syntax(html_path: pathlib.Path) -> Dict[str, Any]:
    """Validate all inline <script> blocks in a rendered HTML dashboard using `node --check` when available."""
    import shutil
    import subprocess
    import tempfile

    p = pathlib.Path(html_path)
    if not p.is_file():
        return {"ok": True, "checked_blocks": 0, "errors": []}
    node_bin = shutil.which("node")
    if not node_bin:
        return {"ok": True, "checked_blocks": 0, "errors": []}
    html_text = p.read_text(encoding="utf-8", errors="ignore")
    scripts = [
        m.group(2)
        for m in re.finditer(r"<script([^>]*)>(.*?)</script>", html_text, flags=re.I | re.S)
        if not re.search(r"\bsrc\s*=", m.group(1), re.I)
        and not (
            re.search(r'\btype\s*=\s*["\']?([^"\'\s>]+)', m.group(1), re.I)
            and not re.search(
                r'\btype\s*=\s*["\']?(?:text/javascript|application/javascript|module)\b',
                m.group(1),
                re.I,
            )
        )
    ]
    errs: List[str] = []
    checked = 0
    for idx, js_body in enumerate(scripts, 1):
        code = js_body.strip()
        if not code or len(code) < 12 or "echarts" in code[:120].lower() and len(code) > 200000:
            continue
        checked += 1
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=True) as tf:
            tf.write(code)
            tf.flush()
            proc = subprocess.run([node_bin, "--check", tf.name], capture_output=True, text=True)
            if proc.returncode != 0:
                msg = (proc.stderr or proc.stdout).strip().splitlines()[:2]
                errs.append(f"HTML 内联脚本 #{idx} JS 语法错误：{' '.join(msg)[:140]}")
                break
    return {"ok": len(errs) == 0, "checked_blocks": checked, "errors": errs}


def audit_html_docx_parity(
    html_path: pathlib.Path,
    docx_path: pathlib.Path,
    *,
    docx_checks: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Verify structural & content parity between paired HTML dashboard/report and Word (.docx) deliverables."""
    import zipfile
    import docx as _docx

    hp = pathlib.Path(html_path)
    dp = pathlib.Path(docx_path)
    errs: List[str] = []
    checks: Dict[str, Any] = {}
    if not hp.is_file() or not dp.is_file():
        return {"ok": True, "errors": errs, "checks": checks}

    html_raw = hp.read_text(encoding="utf-8", errors="ignore")
    # 1. Chart 1:1 parity (count distinct chart-frame wrappers in HTML, else substantial SVGs)
    html_frames = len(re.findall(r'class="[^"]*\bchart-frame\b[^"]*"', html_raw, re.I))
    if html_frames > 0:
        html_charts = html_frames
    else:
        html_charts = sum(1 for m in re.finditer(r"<svg\b[\s\S]*?</svg>", html_raw, re.I) if len(m.group(0)) > 1500)
    with zipfile.ZipFile(dp) as zf:
        word_media = sum(1 for n in zf.namelist() if n.startswith("word/media/"))
    word_charts = max(0, word_media - 1)  # exclude full-bleed cover background PNG
    checks["v3_parity_html_charts"] = html_charts
    checks["v3_parity_word_charts"] = word_charts
    checks["v3_parity_charts_ok"] = word_charts >= html_charts
    if word_charts < html_charts:
        errs.append(f"Word 与 HTML 图表数量不一致：HTML 含 {html_charts} 张图表，Word 仅嵌入 {word_charts} 张（缺失 {html_charts - word_charts} 张）")

    # 2. Data Insights 1:1 parity
    html_ins = len(_INSIGHT_CARD_RE.findall(html_raw))
    word_ins = int((docx_checks or {}).get("v3_docx_insight_bullets") or 0)
    if word_ins == 0:
        doc_obj = _docx.Document(str(dp))
        seen_w = set()
        for pp in doc_obj.paragraphs:
            tx = " ".join((pp.text or "").split())
            if re.match(r"^0?\d\s*[｜|]", tx):
                seen_w.add(tx[:30])
        for tt in doc_obj.tables:
            for rr in tt.rows:
                for cc in rr.cells:
                    tx = " ".join((cc.text or "").split())
                    if re.match(r"^0?\d\s*[｜|]", tx) and len(tx) > 20:
                        seen_w.add(tx[:30])
        word_ins = len(seen_w)
    checks["v3_parity_html_insights"] = html_ins
    checks["v3_parity_word_insights"] = word_ins
    checks["v3_parity_insights_ok"] = (html_ins == 0) or (word_ins == html_ins)
    if html_ins > 0 and word_ins != html_ins:
        errs.append(f"Word 与 HTML「数据洞察」条数不一致：HTML {html_ins} 条 vs Word {word_ins} 条")

    # 3. Structural chapter & detail table parity (prevent stripped 2-chapter Word stubs)
    # Strip #v2-appendix before counting HTML business tables & large detail tables
    appx_pos = html_raw.find('id="v2-appendix"')
    html_biz = html_raw[:appx_pos] if appx_pos > 0 else html_raw
    html_biz_no_script = re.sub(r"<script\b[\s\S]*?</script>", "", html_biz, flags=re.I)
    html_tbl_matches = re.findall(r"<table\b[\s\S]*?</table>", html_biz_no_script, flags=re.I)
    html_biz_tables = len(html_tbl_matches)
    html_max_tbl_rows = max((len(re.findall(r"<tr\b", tb, re.I)) for tb in html_tbl_matches), default=0)

    doc_obj = _docx.Document(str(dp))
    cn_chapters = []
    for pp in doc_obj.paragraphs:
        tx = " ".join((pp.text or "").split())
        if len(tx) <= 55 and re.match(r"^[一二三四五六七八九十]+、", tx) and not tx.endswith("。"):
            cn_chapters.append(tx)
    word_biz_tables = 0
    word_biz_rows = 0
    for tt in doc_obj.tables:
        if len(tt.columns) <= 1:
            continue
        r_cnt = len(tt.rows)
        first_txt = " ".join(c.text.strip() for c in tt.rows[0].cells) if tt.rows else ""
        if any(
            k in first_txt
            for k in (
                "分析对象",
                "分析主体",
                "研究对象",
                "口径项",
                "口径维度",
                "专业术语",
                "章节编号",
                "交付体例",
            )
        ):
            continue
        if re.match(r"^0?\d\s*[｜|]", first_txt):
            continue
        word_biz_tables += 1
        word_biz_rows += r_cnt

    checks["v3_parity_html_biz_tables"] = html_biz_tables
    checks["v3_parity_word_chapters"] = len(cn_chapters)
    checks["v3_parity_word_biz_tables"] = word_biz_tables
    checks["v3_parity_word_biz_rows"] = word_biz_rows

    struct_ok = True
    if html_biz_tables >= 3 and len(cn_chapters) < 3:
        struct_ok = False
        errs.append(f"Word 正文章节过少（仅 {len(cn_chapters)} 章），与 HTML 展示的 {html_biz_tables} 组核心数据表结构差异较大（须 ≥3 章完整承接）")
    if html_max_tbl_rows >= 40 and word_biz_rows < 35:
        struct_ok = False
        errs.append(f"Word 业务明细与结构化表格数据行严重缩水（仅 {word_biz_rows} 行，而 HTML 单表最高达 {html_max_tbl_rows} 行），请补充核心分析表与代表性明细清单")
    checks["v3_parity_structure_ok"] = struct_ok
    checks["v3_html_docx_parity_ok"] = len(errs) == 0
    return {"ok": len(errs) == 0, "errors": errs, "checks": checks}


def enforce_v3_directory_quality(
    out_dir: pathlib.Path,
    checks: Dict[str, Any],
    errors: List[str],
    *,
    files_map: Optional[Mapping[str, Any]] = None,
) -> None:
    """Universal V3 quality gate hook invoked by every Skill's verify_gate.py before returning."""
    d = pathlib.Path(out_dir)
    if not d.is_dir():
        return
    docs = sorted(d.glob("*.docx"))
    htmls = sorted(d.glob("*.html"))
    xlsxs = sorted(d.glob("*.xlsx"))
    has_xlsx = bool(xlsxs) or bool((files_map or {}).get("xlsx"))
    has_html = bool(htmls) or bool((files_map or {}).get("flagship_html") or (files_map or {}).get("html"))

    import json

    expected_insights = None
    expected_scope_note = ""
    payload = None
    source = d / "data.json"
    if not source.is_file() and (d / "report.json").is_file():
        source = d / "report.json"
    try:
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
        if isinstance(payload, dict) and source.name == "data.json":
            from data_insights_engine import build_data_insights, insights_scope_note

            expected_scope_note = insights_scope_note(payload)
            items = payload.get("data_insights")
            if isinstance(items, list):
                # Some builders retain host-supplied candidates before validating their evidence.
                if payload.get("data_insights_source") == "ai_override" and any(
                    not isinstance(item, dict) or not item.get("sentence") for item in items
                ):
                    items = build_data_insights(payload)
                expected_insights = len(items)
    except (OSError, UnicodeError, ValueError):
        pass

    if docs and not isinstance(payload, dict):
        errors.append("缺少有效的报告数据，无法核对 Word 场景样式")
        payload = {}
    last_docx_checks: Dict[str, Any] = {}
    for dp in docs:
        res = audit_docx_quality(
            dp, has_xlsx=has_xlsx, has_html=has_html, expected_insights=expected_insights,
            expected_scope_note=expected_scope_note, payload=payload,
        )
        last_docx_checks = res.get("checks") or {}
        checks.update(last_docx_checks)
        for e in res.get("errors") or []:
            if e not in errors:
                errors.append(e)
    for hp in htmls:
        jres = audit_html_js_syntax(hp)
        checks["v3_html_js_ok"] = jres["ok"]
        checks["v3_html_js_blocks_checked"] = jres["checked_blocks"]
        for e in jres.get("errors") or []:
            if e not in errors:
                errors.append(e)
        # Verify HTML @media print parity pack is embedded so Print-to-PDF matches expanded HTML
        h_raw = hp.read_text(encoding="utf-8", errors="ignore")
        vis = re.sub(r"<(?:style|script)\b[^>]*>[\s\S]*?</(?:style|script)>", "", h_raw, flags=re.I)
        match = re.search(r'<section\b[^>]*\bid="v2-data-insights"[^>]*>.*?</section>', vis, re.I | re.S)
        section = match.group() if match else ""
        if section or expected_insights is not None:
            count = len(_INSIGHT_CARD_RE.findall(section))
            has_sparse_notice = INSIGHTS_INSUFFICIENT_NOTICE in section
            if expected_insights is not None and count != expected_insights:
                errors.append(f"HTML「数据洞察」有 {count} 条，与数据包的 {expected_insights} 条不一致")
            if not count:
                if not has_sparse_notice:
                    errors.append("HTML「数据洞察」缺少条目或证据不足说明")
                if expected_scope_note and f'<p class="v2-ins-sub">{_html.escape(expected_scope_note)}</p>' not in section:
                    errors.append("HTML「数据洞察」缺少数据质量说明")
            if count and has_sparse_notice:
                errors.append("HTML「数据洞察」同时展示研判条目和证据不足说明")
        has_print_pack = ('id="v3-print-parity-css"' in h_raw) or ("display: table-row !important" in h_raw and "@media print" in h_raw)
        checks["v3_html_print_parity_ok"] = has_print_pack
        if not has_print_pack:
            msg = f"HTML 缺少 @media print 完整展开与矢量图表打印样式（打印/导出 PDF 会遗漏折叠行或图表）：{hp.name}"
            if msg not in errors:
                errors.append(msg)
    for xp in xlsxs:
        xres = audit_xlsx_quality(xp)
        checks.update(xres.get("checks") or {})
        for e in xres.get("errors") or []:
            if e not in errors:
                errors.append(e)
    if htmls and docs:
        primary_html = next((x for x in htmls if x.name != "report.html"), htmls[0])
        pres = audit_html_docx_parity(primary_html, docs[0], docx_checks=last_docx_checks)
        checks.update(pres.get("checks") or {})
        for e in pres.get("errors") or []:
            if e not in errors:
                errors.append(e)


def has_ordered_insight_copy(text: str, data: Mapping[str, Any]) -> bool:
    """Match a report insight against its published fact and interpretation."""
    from html import unescape
    from data_insights_engine import _compose_one_sentence, build_data_insights

    def compact(value: str) -> str:
        return re.sub(r"\s+", "", unescape(value))

    observed = compact(text)
    items = data.get("data_insights") or build_data_insights(data)
    for item in items:
        if not isinstance(item, Mapping):
            continue
        evidence = str(item.get("evidence") or "").strip("。！？，、；：,.!?:; ")
        conclusion = str(item.get("conclusion") or "").strip("。！？，、；：,.!?:; ")
        if not evidence or not conclusion or compact(evidence) == compact(conclusion):
            continue
        expected = compact(_compose_one_sentence(evidence, conclusion, 0))
        if expected in observed:
            return True
        # Older reports used a lead-in before each part of the same insight.
        archived = compact(str(item.get("sentence") or ""))
        if archived and archived in observed:
            start = archived.find(compact(evidence))
            if start >= 0 and archived.find(compact(conclusion), start + len(compact(evidence))) >= 0:
                return True
    return False
