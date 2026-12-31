#!/usr/bin/env python3
"""V3 Step 3 — Deliverable Quality Gate for `recruitment-skill`.

Enforces the exact V3 deliverable matrix across all 3 scenarios (`enterprise`, `compare`, `pulse`):
  - REQUIRED: HTML看板 (`*.html`) + Word专报 (`*.docx`) + `data.json`
  - FORBIDDEN (retired): `.xlsx`, `.md`, `.pdf`, legacy `report.html` / `report.md`
"""
from __future__ import annotations

import argparse
from html import unescape
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Mapping

from report_layout_flow import has_ordered_insight_copy

_VISIBLE_MCP_RE = re.compile(r"(?:\bMCP\b|[a-z]+(?:-[a-z]+)*-mcp-server)", re.I)


def _detect_scenario_mode(data: Mapping[str, Any]) -> str:
    ds = data.get("data_source") if isinstance(data.get("data_source"), Mapping) else {}
    core = data.get("core_analysis") if isinstance(data.get("core_analysis"), Mapping) else {}
    raw = str(ds.get("scenario_mode") or core.get("scenario_mode") or "").strip().lower()
    if raw in ("compare", "pulse", "enterprise"):
        return raw
    if core.get("peer_compare"):
        return "compare"
    if core.get("operating_pulse"):
        return "pulse"
    return "enterprise"


def _find_visible_mcp_leaks(text: str) -> List[str]:
    if not text or "mcp" not in text.lower():
        return []
    hits: List[str] = []
    for m in _VISIBLE_MCP_RE.finditer(text):
        s = max(0, m.start() - 10)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


_VISIBLE_SKILL_META_RE = re.compile(
    r"(?:智能模式识别|当前自动启用|自动路由依据|识别依据：自动识别"
    r"|\b[a-z]+(?:-[a-z]+)+-skill\b|本\s*Skill|专项\s*Skill"
    r"|--max-pages|--deep-probe|--sweep-top|china-geo\.json|无外链\s*CDN|回归审查工具"
    r"|公开接口(?:返回|不返回|不覆盖|原始)|接口返回|上游接口|未调用[^\n，。；]{0,16}接口|扩展接口|静态接口记录|登记接口返回|名录接口|趋势接口|明细接口|经营规模接口)",
    re.I,
)

_DRY_BODY_BADGE_RE = re.compile(
    r"(?:【样例(?:演练)?[^】]*】|[（(]样例(?:演练|数据|注销)?[）)]|[（(]离线样例[^）)]*[）)]|\[样例\]|样例演练[:：])"
)

_DISABLED_SS_PHRASES = (
    "社保参保", "养老参保", "年报参保", "社保信息", "企业选择不公示",
    "社保欠缴", "年报社保", "缴费基数披露", "社保口径核验", "多年度工商年报社保",
)

_DISABLED_DEEP_PHRASES = (
    "劳动争议记录", "劳资争议", "司法涉诉", "失信被执行", "限制高消费",
    "近12月新增被执行", "开庭公告", "裁判文书", "发明专利授权", "公开专利总量",
    "专利研发关联", "专利申请与发明创新",
)


def _find_visible_skill_meta_leaks(text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for m in _VISIBLE_SKILL_META_RE.finditer(text):
        s = max(0, m.start() - 10)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


def _strip_html_for_text(html_txt: str) -> str:
    cleaned = re.sub(r"<script\b[^>]*>.*?</script>", " ", html_txt, flags=re.S | re.I)
    cleaned = re.sub(r"<style\b[^>]*>.*?</style>", " ", cleaned, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", cleaned)


FORBIDDEN_PHRASES = (
    "MCP 回数质检与清洗",
    "回数质检与清洗",
    "MCP回数质检与清洗",
    "不能据此推断总体",
    "明细含未完整采集的来源",
    "数据草稿（待AI语义审校）",
    "严禁将样本金额",
    "V2 旗舰",
    "旗舰出版级",
    "出版级",
    "作战驾驶舱",
    "按需模块直隐",
    "未选即直隐",
    "零空壳",
    "严禁甩锅",
    "草稿黄条",
    "宿主 AI",
    "跨源核验",
    "跨源穿透",
    "上游开放标记",
    "-公开数据源",
    "AI 潜在机会",
    "AI 机会排雷",
    "多因子智能研判",
    "客户心智占位",
    "商业落地抓手",
)

_VISIBLE_TIER_LEAK_RE = re.compile(
    r"(?:(?:穿透|核验|核查|投资|股东|关联|风控|传导|取证)\s*[（(]L[1-4][)）]|(?<![A-Za-z0-9/-])L[34](?![店层楼号铺室区座馆期门])(?=[\u4e00-\u9fff]{2}))"
)


def _find_visible_tier_leaks(text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for m in _VISIBLE_TIER_LEAK_RE.finditer(text):
        s = max(0, m.start() - 8)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


def _check_inline_js_syntax(html_txt: str) -> List[str]:
    node_bin = shutil.which("node")
    if not node_bin:
        return []
    errs: List[str] = []
    scripts = re.findall(r"<script\b[^>]*>([\s\S]*?)</script>", html_txt, flags=re.I)
    for idx, sc in enumerate(scripts):
        if not sc.strip() or len(sc) > 200_000:
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(sc)
            tpath = pathlib.Path(tf.name)
        try:
            proc = subprocess.run([node_bin, "--check", str(tpath)], capture_output=True, text=True, timeout=10)
            if proc.returncode != 0:
                errs.append(f"inline script #{idx}: {(proc.stderr or proc.stdout).strip()[:200]}")
        finally:
            tpath.unlink(missing_ok=True)
    return errs


def _iter_strings(obj: Any) -> List[str]:
    out: List[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for x in obj:
            out.extend(_iter_strings(x))
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_iter_strings(v))
    return out


def _mask_raw_records(text: str, data: Mapping[str, Any]) -> str:
    if not text or not data:
        return text
    core = data.get("core_analysis") if isinstance(data.get("core_analysis"), Mapping) else {}
    tokens: set[str] = set()
    for arr_key in ("job_records", "salary_records", "demand_details"):
        for row in (core.get(arr_key) or []):
            if isinstance(row, Mapping):
                for k in ("职位名称", "职位", "title"):
                    v = str(row.get(k) or "").strip()
                    if len(v) >= 3:
                        tokens.add(v)
    lc = core.get("labor_cost_model") if isinstance(core.get("labor_cost_model"), Mapping) else {}
    for row in (lc.get("normalized_positions") or []):
        if isinstance(row, Mapping):
            v = str(row.get("title") or "").strip()
            if len(v) >= 3:
                tokens.add(v)
    pulse = core.get("operating_pulse") if isinstance(core.get("operating_pulse"), Mapping) else {}
    for row in (pulse.get("positions") or []):
        if isinstance(row, Mapping):
            v = str(row.get("title") or "").strip()
            if len(v) >= 3:
                tokens.add(v)
    cmp_m = core.get("peer_compare") if isinstance(core.get("peer_compare"), Mapping) else {}
    for row in (cmp_m.get("recent_ledger") or []):
        if isinstance(row, Mapping):
            v = str(row.get("title") or "").strip()
            if len(v) >= 3:
                tokens.add(v)
    masked = text
    for t in sorted(tokens, key=len, reverse=True):
        if t in masked:
            masked = masked.replace(t, " ")
    return masked


def _check_module_switch_and_sample_hygiene(
    data: Mapping[str, Any],
    *,
    html_text: str,
    docx_text: str,
    errors: List[str],
    checks: Dict[str, Any],
) -> None:
    switch_errs: List[str] = []
    sample_errs: List[str] = []
    ds = data.get("data_source") if isinstance(data.get("data_source"), Mapping) else {}
    en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    core = data.get("core_analysis") if isinstance(data.get("core_analysis"), Mapping) else {}
    rf = core.get("recruitment_forensics") if isinstance(core.get("recruitment_forensics"), Mapping) else {}
    lc = core.get("labor_cost_model") if isinstance(core.get("labor_cost_model"), Mapping) else {}
    pulse = core.get("operating_pulse") if isinstance(core.get("operating_pulse"), Mapping) else {}

    # 1. Dry-run body badge separation (even when dry_run=True!)
    for s in _iter_strings(core):
        if _DRY_BODY_BADGE_RE.search(s):
            sample_errs.append(f"data.json core_analysis 残留样例徽章：{s[:48]}")
            break
    for s in _iter_strings(ds.get("data_hygiene") or {}):
        if _DRY_BODY_BADGE_RE.search(s):
            sample_errs.append(f"data.json data_hygiene 残留样例徽章：{s[:48]}")
            break
    for label, txt in (("HTML 看板", html_text), ("Word 专报", docx_text)):
        if txt:
            hits = []
            for m in _DRY_BODY_BADGE_RE.finditer(txt):
                frag = " ".join(txt[max(0, m.start() - 8):min(len(txt), m.end() + 10)].split())
                if frag not in hits:
                    hits.append(frag)
                if len(hits) >= 4:
                    break
            if hits:
                sample_errs.append(f"{label} 正文/表格残留伪业务样例徽章：{'；'.join(hits)}")

    # 2. Disabled-module zero-residue enforcement
    ss_on = bool(en.get("social_security_enabled", rf.get("social_security_enabled", True)))
    deep_on = bool(en.get("deep_probe_enabled", rf.get("deep_probe_enabled", True)))
    checks["social_security_enabled"] = ss_on
    checks["deep_probe_enabled"] = deep_on

    if not ss_on:
        ss_obj = lc.get("social_security") if isinstance(lc.get("social_security"), Mapping) else {}
        if ss_obj.get("available"):
            switch_errs.append("data.json 已关闭社保探测但 labor_cost_model.social_security.available 为 True")
        if pulse.get("social_security_rows"):
            switch_errs.append("data.json 已关闭社保探测但 operating_pulse.social_security_rows 非空")
        prods = [p.get("name") if isinstance(p, Mapping) else str(p) for p in (ds.get("products") or [])]
        if any("社保" in str(p or "") for p in prods):
            switch_errs.append("data.json 已关闭社保探测但 data_source.products 仍含社保产品")

    if not deep_on:
        if rf.get("l4_cross_checks"):
            switch_errs.append("data.json 已关闭 deep_probe 但 recruitment_forensics.l4_cross_checks 非空")
        rdt = data.get("risk_dual_track") if isinstance(data.get("risk_dual_track"), Mapping) else {}
        if rdt.get("current_items") or rdt.get("historical_items"):
            switch_errs.append("data.json 已关闭 deep_probe 但 risk_dual_track 非空")

    for label, raw_txt in (("HTML 看板", html_text), ("Word 专报", docx_text)):
        if not raw_txt:
            continue
        masked_txt = _mask_raw_records(raw_txt, data)
        if not ss_on:
            hits = [p for p in _DISABLED_SS_PHRASES if p in masked_txt]
            if hits:
                switch_errs.append(f"{label} 已关闭社保探测但残留社保文案：{'、'.join(hits[:5])}")
        if not deep_on:
            hits = [p for p in _DISABLED_DEEP_PHRASES if p in masked_txt]
            if hits:
                switch_errs.append(f"{label} 已关闭 deep_probe 但残留司法/专利文案：{'、'.join(hits[:5])}")

    checks["module_switch_hygiene_ok"] = len(switch_errs) == 0
    checks["sample_fact_separation_ok"] = len(sample_errs) == 0
    for err in switch_errs + sample_errs:
        if err not in errors:
            errors.append(err)


def _check_cross_file_consistency(
    data: Dict[str, Any],
    *,
    html_text: str,
    docx_text: str,
    errors: List[str],
    checks: Dict[str, Any],
) -> None:
    """Verify data.json metrics and dry_run flag match rendered HTML and Word deliverables."""
    ds = data.get("data_source") or {}
    is_dry = bool(ds.get("dry_run"))
    if not is_dry:
        if html_text and "样例演练" in html_text:
            errors.append("HTML 看板残留演练占位文本（样例演练），与实采 data.json 不一致")
        if docx_text and "样例演练" in docx_text:
            errors.append("Word 专报残留演练占位文本（样例演练），与实采 data.json 不一致")

    metrics = [m for m in (data.get("metrics") or []) if isinstance(m, dict)]
    checked = 0
    mismatches: List[str] = []
    combined_compact = (html_text + "\n" + docx_text).replace(",", "")
    if combined_compact.strip() and metrics:
        for m in metrics:
            lbl = str(m.get("label") or "").strip()
            val = str(m.get("value") or "").strip()
            if not lbl or not val or val in ("-", "0", "0 条", "0 家"):
                continue
            checked += 1
            val_compact = val.replace(",", "")
            if val not in html_text and val not in docx_text and val_compact not in combined_compact:
                mismatches.append(f"{lbl}={val}")
            if checked >= 3:
                break
    checks["cross_file_metrics_checked"] = checked
    if mismatches and checked > 0 and len(mismatches) == checked:
        errors.append(
            f"交付物与 data.json 核心指标不一致（疑似未重新编译）：{'、'.join(mismatches)}"
        )


FORBIDDEN_LEGACY_FILES = ("report.html", "report.md")


def _verify_data_insights_gate(out_dir: pathlib.Path, errors: list, checks: dict, data: dict) -> None:
    """Enforce one-sentence highlighted 「数据洞察」 replacing redundant exec-strip across HTML and DOCX."""
    html_files = sorted(p for p in out_dir.glob("*.html") if p.is_file() and not p.name.startswith("_") and p.name != "report.html")
    if html_files:
        raw = html_files[0].read_text(encoding="utf-8", errors="replace")
        vis = re.sub(r"<(?:style|script)\b[^>]*>[\s\S]*?</(?:style|script)>", "", raw, flags=re.I)
        p_di = vis.find('id="v2-data-insights"')
        has_old_exec = bool(re.search(r'<(?:section|div)\b[^>]*class="[^"]*\bexec-strip\b[^"]*"', vis, flags=re.I))
        items = re.findall(
            r'<div\s+class="v2-ins-item\s+tone-[^"]*"[^>]*>[\s\S]*?(?=<div\s+class="v2-ins-item\s+tone-|</div>\s*</section>)',
            vis,
            flags=re.I,
        )
        checks["data_insights_html_count"] = len(items)
        checks["redundant_exec_strip_removed"] = not has_old_exec
        if p_di < 0:
            errors.append("HTML 看板缺少「数据洞察」板块（#v2-data-insights）")
        if has_old_exec:
            errors.append("HTML 看板仍保留重复的旧 exec-strip 核心研判摘要条（应由「数据洞察」直接替代）")
        if not items:
            from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE
            if INSIGHTS_INSUFFICIENT_NOTICE not in vis:
                errors.append("HTML 看板「数据洞察」缺少条目或证据不足说明")
        bad_logic = 0
        from data_insights_engine import highlight_insight_sentence_html

        low_hl = 0
        for it_html in items:
            m_s = re.search(r'<p\s+class="v2-ins-sent"[^>]*>([\s\S]*?)</p>', it_html, flags=re.I)
            if not m_s:
                bad_logic += 1
                continue
            inner = m_s.group(1)
            plain = re.sub(r"<[^>]+>", "", inner).strip()
            highlighted = highlight_insight_sentence_html(unescape(plain))
            minimum_highlights = min(2, highlighted.count('class="hl-'))
            if inner.count('class="hl-') < minimum_highlights:
                low_hl += 1
            if not has_ordered_insight_copy(plain, data):
                bad_logic += 1
        if bad_logic:
            errors.append(f"HTML 看板「数据洞察」有 {bad_logic} 条未按事实、判断的顺序展示数据包中的内容")
        if low_hl:
            errors.append(f"HTML 看板「数据洞察」有 {low_hl} 条核心关键词色彩高亮不足")

    docx_files = sorted(p for p in out_dir.glob("*.docx") if p.is_file() and not p.name.startswith("~$"))
    if docx_files:
        try:
            import docx as _dx
            d = _dx.Document(str(docx_files[0]))
            joined = "\n".join(
                [p.text for p in d.paragraphs if p.text]
                + [c.text for t in d.tables for r in t.rows for c in r.cells if c.text]
            )
            from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE

            has_dx_di = "数据洞察" in joined and (
                has_ordered_insight_copy(joined, data)
                or INSIGHTS_INSUFFICIENT_NOTICE in joined
            )
            checks["data_insights_docx_ok"] = has_dx_di
            if not has_dx_di:
                errors.append("Word 专报缺少「数据洞察」先事实后判断的条目")
        except Exception as exc:
            errors.append(f"Word 专报数据洞察校验失败：{exc}")


def verify_directory(out_dir: pathlib.Path, *, require_ai_insights: bool = False) -> Dict[str, Any]:
    out_dir = out_dir.expanduser().resolve()
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}

    for leg in FORBIDDEN_LEGACY_FILES:
        if (out_dir / leg).is_file():
            errors.append(f"存在已废除的历史模板文件：{leg}")

    data_json = out_dir / "data.json"
    html_files = sorted(p for p in out_dir.glob("*.html") if p.is_file() and p.name != "report.html")
    md_files = sorted(p for p in out_dir.glob("*.md") if p.is_file())
    xlsx_files = sorted(p for p in out_dir.glob("*.xlsx") if p.is_file() and not p.name.startswith("~$"))
    docx_files = sorted(p for p in out_dir.glob("*.docx") if p.is_file() and not p.name.startswith("~$"))
    pptx_files = sorted(p for p in out_dir.glob("*.pptx") if p.is_file() and not p.name.startswith("~$"))
    pdf_files = sorted(p for p in out_dir.glob("*.pdf") if p.is_file())

    files_found = {
        "data_json": str(data_json) if data_json.is_file() else None,
        "flagship_html": str(html_files[0]) if html_files else None,
        "docx": str(docx_files[0]) if docx_files else None,
        "xlsx": str(xlsx_files[0]) if xlsx_files else None,
        "brief_md": str(md_files[0]) if md_files else None,
        "pptx": str(pptx_files[0]) if pptx_files else None,
        "pdf": str(pdf_files[0]) if pdf_files else None,
    }

    data: Dict[str, Any] = {}
    mode = "enterprise"
    if data_json.is_file():
        data = json.loads(data_json.read_text(encoding="utf-8"))
        mode = _detect_scenario_mode(data)
        ds = data.get("data_source") or {}
        checks["scenario_mode"] = mode
        checks["schema_version"] = data.get("schema_version") or "v2"
        checks["ai_insights_applied"] = bool(ds.get("ai_insights_applied"))
        if require_ai_insights and not checks["ai_insights_applied"]:
            errors.append("未检测到补充研判注入（ai_insights_applied=false）")
    else:
        errors.append("缺少 V3 必需交付物：data_json")

    # Enforce exact V3 deliverable matrix: HTML + Word + data.json across all 3 modes; ZERO xlsx/md/pdf
    for req_k in ("flagship_html", "docx"):
        if not files_found[req_k]:
            errors.append(f"缺少 V3 必需交付物（模式 {mode}）：{req_k}")
    if xlsx_files:
        errors.append(f"存在已下线的 Excel 台账文件（recruitment-skill V3 规范不再输出 .xlsx）：{[p.name for p in xlsx_files]}")
    if md_files:
        errors.append(f"存在已下线的 Markdown 速报文件（V3 规范不再输出 .md）：{[p.name for p in md_files]}")
    if pdf_files:
        errors.append(f"存在已下线的独立 PDF 文件（V3 规范不再输出 .pdf）：{[p.name for p in pdf_files]}")

    if data and isinstance(data.get("deliverables"), list):
        for item in data["deliverables"]:
            if not isinstance(item, Mapping):
                continue
            p_str = str(item.get("path") or "")
            p_obj = pathlib.Path(p_str)
            if p_obj.suffix.lower() in (".xlsx", ".md", ".pdf"):
                errors.append(f"data.json deliverables 残留已下线格式条目：{p_obj.name}")
            elif p_str:
                local_file = out_dir / p_obj.name
                if (
                    p_obj not in (pathlib.Path(p_obj.name), local_file)
                    or local_file.is_symlink()
                    or not local_file.is_file()
                ):
                    errors.append(f"data.json deliverables 引用须指向交付目录内的普通文件：{p_obj.name}")

    vis_html = ""
    if html_files:
        txt = html_files[0].read_text(encoding="utf-8")
        checks["html_svg_count"] = txt.count("<svg")
        checks["html_highlight_count"] = txt.count('class="hl-')
        if checks["html_svg_count"] < 1:
            errors.append("HTML 看板未检测到离线内嵌静态 SVG 图表")
        if checks["html_highlight_count"] < 3:
            errors.append(f"HTML 看板结论性关键词语义高亮不足（{checks['html_highlight_count']}）")
        for marker, label in (
            ("v2-data-insights", "数据洞察板块"),
            ("bv-bento-caliber", "正式口径与边界组件"),
            ('id="v2-appendix"', "默认直接展开的底部附录"),
            ("v2-appendix-box", "底部附录容器"),
            ("bv-gloss-item", "专业术语注释"),
            ("@media print", "原生 A4 打印样式"),
        ):
            if marker not in txt:
                errors.append(f"HTML 看板缺少 {label}（{marker}）")
        for bad in FORBIDDEN_PHRASES:
            if bad in txt:
                errors.append(f"HTML 看板残留禁用旧文案：{bad}")
        empty_tbodies = re.findall(r"<tbody\b[^>]*>\s*</tbody>", txt, flags=re.I | re.S)
        checks["html_empty_tbody_count"] = len(empty_tbodies)
        if empty_tbodies:
            errors.append(f"HTML 看板存在 {len(empty_tbodies)} 个空 <tbody> 表格壳")
        if re.search(r'<div[^>]*class="[^"]*bv-attn-grid[^"]*"[^>]*>\s*</div>', txt, flags=re.I):
            errors.append("HTML 看板存在空的「需要注意的点」容器")

        vis_html = _strip_html_for_text(txt)
        if "数据问题发现以及处理方式" in vis_html or "数据清洗与问题处理" in vis_html:
            errors.append("HTML 看板可见正文残留「数据问题发现以及处理方式」板块")
        mcp_leaks = _find_visible_mcp_leaks(vis_html)
        if mcp_leaks:
            errors.append(f"HTML 看板可见正文残留底层术语 MCP：{'；'.join(mcp_leaks)}")
        meta_leaks = _find_visible_skill_meta_leaks(vis_html)
        if meta_leaks:
            errors.append(f"HTML 看板可见正文残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
        tier_leaks = _find_visible_tier_leaks(vis_html)
        if tier_leaks:
            errors.append(f"HTML 看板可见正文残留内部层级标签：{'；'.join(tier_leaks)}")

        js_errs = _check_inline_js_syntax(txt)
        checks["html_js_syntax_ok"] = len(js_errs) == 0
        if js_errs:
            errors.append(f"HTML 看板内联脚本存在 JS 语法错误：{'；'.join(js_errs)}")

    docx_joined = ""
    if docx_files:
        try:
            import docx
            d = docx.Document(str(docx_files[0]))
            checks["docx_paragraphs"] = len(d.paragraphs)
            checks["docx_tables"] = len(d.tables)
            blips = len(d.element.body.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}blip"))
            img_count = max(len(d.inline_shapes), blips)
            checks["docx_images"] = img_count
            if img_count < 1:
                errors.append(f"Word 专报未嵌入可视化图表图片（docx_images={img_count}，须 ≥1）")
            if len(d.tables) < 4:
                errors.append(f"Word 专报结构化表格不足（docx_tables={len(d.tables)}，须 ≥4）")
            d_parts = [p.text for p in d.paragraphs if p.text]
            for tb in d.tables:
                for row in tb.rows:
                    for c in row.cells:
                        if c.text:
                            d_parts.append(c.text)
            docx_joined = "\n".join(d_parts)
            for req_marker, req_label in (
                ("数据洞察", "数据洞察"),
                ("口径与边界", "口径与边界"),
                ("术语注释", "指标口径与专业术语注释"),
            ):
                if req_marker not in docx_joined:
                    errors.append(f"Word 专报缺少必需板块：{req_label}")
            if "数据问题发现以及处理方式" in docx_joined or "数据清洗与问题处理" in docx_joined:
                errors.append("Word 专报残留「数据问题发现以及处理方式」章节")
            if "**" in docx_joined:
                errors.append("Word 专报残留原始 Markdown `**` 加粗符号")
            mcp_leaks = _find_visible_mcp_leaks(docx_joined)
            if mcp_leaks:
                errors.append(f"Word 专报残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(docx_joined)
            if meta_leaks:
                errors.append(f"Word 专报残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(docx_joined)
            if tier_leaks:
                errors.append(f"Word 专报残留内部层级标签：{'；'.join(tier_leaks)}")
            for bad in FORBIDDEN_PHRASES:
                if bad in docx_joined:
                    errors.append(f"Word 专报残留禁用文案：{bad}")
        except Exception as exc:
            errors.append(f"Word DOCX 校验失败：{exc}")

    if data:
        _check_cross_file_consistency(
            data,
            html_text=vis_html,
            docx_text=docx_joined,
            errors=errors,
            checks=checks,
        )
        _check_module_switch_and_sample_hygiene(
            data,
            html_text=vis_html,
            docx_text=docx_joined,
            errors=errors,
            checks=checks,
        )

    _verify_data_insights_gate(out_dir, errors, checks, data=data)
    # Universal V3 30-point Word (.docx) + HTML JS hard-gate (cover, font, insights, appendices, zero leaks)
    _vg_scripts_dir = str(pathlib.Path(__file__).resolve().parent)
    if _vg_scripts_dir not in sys.path:
        sys.path.insert(0, _vg_scripts_dir)
    from report_layout_flow import enforce_v3_directory_quality
    enforce_v3_directory_quality(out_dir, checks, errors, files_map=files_found)

    return {
        "ok": len(errors) == 0,
        "dir": str(out_dir),
        "mode": mode,
        "files": files_found,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dir_pos", nargs="?", help="V3 deliverable output directory (positional)")
    parser.add_argument("--dir", dest="dir_opt", help="V3 deliverable output directory")
    parser.add_argument("--require-ai-insights", action="store_true")
    args = parser.parse_args()
    target_dir = args.dir_opt or args.dir_pos
    if not target_dir:
        parser.error("请提供输出目录（位置参数或 --dir）")
    res = verify_directory(pathlib.Path(target_dir), require_ai_insights=args.require_ai_insights)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
