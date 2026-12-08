#!/usr/bin/env python3
"""V2 Step 3 — Deliverable Quality Gate for `recruitment-skill`."""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import re

_VISIBLE_MCP_RE = re.compile(r"(?:\bMCP\b|[a-z]+(?:-[a-z]+)*-mcp-server)", re.I)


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
    r"|--max-pages|--deep-probe|--sweep-top|china-geo\.json|无外链\s*CDN|回归审查工具)",
    re.I,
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

from typing import Any, Dict, List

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

_VISIBLE_TIER_LEAK_RE = re.compile(r"(?:(?:穿透|核验|核查|投资|股东|关联|风控|传导|取证)\s*[（(]L[1-4][)）]|(?<![A-Za-z0-9/-])L[34](?![店层楼号铺室区座馆期门])(?=[\u4e00-\u9fff]{2}))")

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


def _check_cross_file_consistency(
    data: Dict[str, Any],
    *,
    md_text: str,
    html_text: str,
    errors: List[str],
    checks: Dict[str, Any],
) -> None:
    """Verify data.json metrics and dry_run flag match rendered Markdown & HTML deliverables."""
    ds = data.get("data_source") or {}
    is_dry = bool(ds.get("dry_run"))
    if not is_dry:
        if md_text and "样例演练" in md_text:
            errors.append("速报 Markdown 残留演练占位文本（样例演练），与实采 data.json 不一致")
        if html_text and "样例演练" in html_text:
            errors.append("HTML 报告残留演练占位文本（样例演练），与实采 data.json 不一致")

    metrics = [m for m in (data.get("metrics") or []) if isinstance(m, dict)]
    checked = 0
    mismatches: List[str] = []
    if md_text and metrics:
        for m in metrics:
            lbl = str(m.get("label") or "").strip()
            val = str(m.get("value") or "").strip()
            if not lbl or not val or val in ("-", "0", "0 条", "0 家"):
                continue
            checked += 1
            # Check raw value or comma-formatted/stripped number presence in md
            val_compact = val.replace(",", "")
            md_compact = md_text.replace(",", "")
            if val not in md_text and val_compact not in md_compact:
                mismatches.append(f"{lbl}={val}")
            if checked >= 3:
                break
    checks["cross_file_metrics_checked"] = checked
    if mismatches and checked > 0 and len(mismatches) == checked:
        errors.append(
            f"速报 Markdown 与 data.json 核心指标不一致（疑似未重新生成旧速报）：{'、'.join(mismatches)}"
        )


FORBIDDEN_LEGACY_FILES = ("report.html", "report.md")


def verify_directory(out_dir: pathlib.Path, *, require_ai_insights: bool = False) -> Dict[str, Any]:
    out_dir = out_dir.expanduser().resolve()
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}

    for leg in FORBIDDEN_LEGACY_FILES:
        if (out_dir / leg).is_file():
            errors.append(f"存在已废除的 V1 历史模板文件：{leg}")

    data_json = out_dir / "data.json"
    html_files = sorted(p for p in out_dir.glob("*.html") if p.name != "report.html")
    md_files = sorted(p for p in out_dir.glob("*.md") if p.name != "report.md")
    xlsx_files = sorted(out_dir.glob("*.xlsx"))
    docx_files = sorted(out_dir.glob("*.docx"))
    pptx_files = sorted(out_dir.glob("*.pptx"))
    pdf_files = sorted(out_dir.glob("*.pdf"))

    files_found = {
        "data_json": str(data_json) if data_json.is_file() else None,
        "flagship_html": str(html_files[0]) if html_files else None,
        "brief_md": str(md_files[0]) if md_files else None,
        "xlsx": str(xlsx_files[0]) if xlsx_files else None,
        "docx": str(docx_files[0]) if docx_files else None,
        "pptx": str(pptx_files[0]) if pptx_files else None,
        "pdf": str(pdf_files[0]) if pdf_files else None,
    }
    for req_k in ("data_json", "flagship_html", "brief_md", "xlsx"):
        if not files_found[req_k]:
            errors.append(f"缺少 V2 必需交付物：{req_k}")

    data: Dict[str, Any] = {}
    if data_json.is_file():
        data = json.loads(data_json.read_text(encoding="utf-8"))
        ds = data.get("data_source") or {}
        checks["schema_version"] = data.get("schema_version") or "v2"
        checks["ai_insights_applied"] = bool(ds.get("ai_insights_applied"))
        if require_ai_insights and not checks["ai_insights_applied"]:
            errors.append("未检测到宿主 AI 深度研判注入（ai_insights_applied=false）")

    if html_files:
        txt = html_files[0].read_text(encoding="utf-8")
        checks["html_svg_count"] = txt.count("<svg")
        checks["html_highlight_count"] = txt.count('class="hl-')
        if checks["html_svg_count"] < 1:
            errors.append("旗舰 HTML 未检测到离线内嵌静态 SVG 图表")
        if checks["html_highlight_count"] < 3:
            errors.append(f"旗舰 HTML 结论性关键词语义高亮不足（{checks['html_highlight_count']}）")
        for marker, label in (
            ("exec-strip", "核心决策研判摘要条"),
            ("bv-bento-caliber", "正式三段 Bento 口径组件"),
            ("数据问题发现以及处理方式", "数据问题发现以及处理方式板块"),
            ("bv-gloss-item", "专业术语注释"),
            ("@media print", "原生 A4 打印/PDF 排版样式"),
        ):
            if marker not in txt:
                errors.append(f"旗舰 HTML 缺少 {label}（{marker}）")
        for bad in FORBIDDEN_PHRASES:
            if bad in txt:
                errors.append(f"旗舰 HTML 残留禁用旧文案：{bad}")
        vis_html = _strip_html_for_text(txt)
        mcp_leaks = _find_visible_mcp_leaks(vis_html)
        if mcp_leaks:
            errors.append(f"旗舰 HTML 可见正文残留底层术语 MCP：{'；'.join(mcp_leaks)}")
        meta_leaks = _find_visible_skill_meta_leaks(vis_html)
        if meta_leaks:
            errors.append(f"旗舰 HTML 可见正文残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
        tier_leaks = _find_visible_tier_leaks(vis_html)
        if tier_leaks:
            errors.append(f"HTML 可见正文残留内部层级标签：{'；'.join(tier_leaks)}")

    if md_files:
        mtxt = md_files[0].read_text(encoding="utf-8")
        for req in ("口径与边界", "数据范围", "参考依据", "需要注意的点"):
            if req not in mtxt:
                errors.append(f"IM 速报缺少正式口径项：{req}")
        for bad in FORBIDDEN_PHRASES:
            if bad in mtxt:
                errors.append(f"IM 速报残留禁用旧文案：{bad}")
        mcp_leaks = _find_visible_mcp_leaks(mtxt)
        if mcp_leaks:
            errors.append(f"IM 速报残留底层术语 MCP：{'；'.join(mcp_leaks)}")
        meta_leaks = _find_visible_skill_meta_leaks(mtxt)
        if meta_leaks:
            errors.append(f"IM 速报残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
        tier_leaks = _find_visible_tier_leaks(mtxt)
        if tier_leaks:
            errors.append(f"文字速报残留内部层级标签：{'；'.join(tier_leaks)}")

    if data:
        _check_cross_file_consistency(
            data,
            md_text=md_files[0].read_text(encoding="utf-8") if md_files else "",
            html_text=_strip_html_for_text(html_files[0].read_text(encoding="utf-8")) if html_files else "",
            errors=errors,
            checks=checks,
        )

    if xlsx_files:
        try:
            import openpyxl
            wb = openpyxl.load_workbook(xlsx_files[0])
            checks["excel_sheets"] = len(wb.sheetnames)
            checks["excel_sheetnames"] = list(wb.sheetnames)
            if len(wb.sheetnames) < 2:
                errors.append("Excel 工作表数量过少")
            x_parts = list(wb.sheetnames)
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    for cell in row:
                        if isinstance(cell, str):
                            x_parts.append(cell)
            x_joined = "\n".join(x_parts)
            mcp_leaks = _find_visible_mcp_leaks(x_joined)
            if mcp_leaks:
                errors.append(f"Excel 台账残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(x_joined)
            if meta_leaks:
                errors.append(f"Excel 台账残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(x_joined)
            if tier_leaks:
                errors.append(f"Excel 台账残留内部层级标签：{'；'.join(tier_leaks)}")
            for bad in FORBIDDEN_PHRASES:
                if bad in x_joined:
                    errors.append(f"Excel 台账残留禁用文案：{bad}")
        except Exception as exc:
            errors.append(f"Excel 打开校验失败：{exc}")

    if docx_files:
        try:
            import docx
            d = docx.Document(docx_files[0])
            checks["docx_paragraphs"] = len(d.paragraphs)
            checks["docx_tables"] = len(d.tables)
            d_parts = [p.text for p in d.paragraphs if p.text]
            for tb in d.tables:
                for row in tb.rows:
                    for c in row.cells:
                        if c.text:
                            d_parts.append(c.text)
            d_joined = "\n".join(d_parts)
            mcp_leaks = _find_visible_mcp_leaks(d_joined)
            if mcp_leaks:
                errors.append(f"Word 文档残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(d_joined)
            if meta_leaks:
                errors.append(f"Word 文档残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(d_joined)
            if tier_leaks:
                errors.append(f"Word 文档残留内部层级标签：{'；'.join(tier_leaks)}")
            for bad in FORBIDDEN_PHRASES:
                if bad in d_joined:
                    errors.append(f"Word 文档残留禁用文案：{bad}")
        except Exception as exc:
            errors.append(f"Word DOCX 校验失败：{exc}")

    if pptx_files:
        try:
            from pptx import Presentation
            prs = Presentation(pptx_files[0])
            checks["pptx_slides"] = len(prs.slides)
            p_parts: List[str] = []
            for sl in prs.slides:
                for sh in sl.shapes:
                    if sh.has_text_frame and sh.text_frame.text:
                        p_parts.append(sh.text_frame.text)
                    if sh.has_table:
                        for row in sh.table.rows:
                            for c in row.cells:
                                if c.text:
                                    p_parts.append(c.text)
            p_joined = "\n".join(p_parts)
            mcp_leaks = _find_visible_mcp_leaks(p_joined)
            if mcp_leaks:
                errors.append(f"PPTX 演示文稿残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(p_joined)
            if meta_leaks:
                errors.append(f"PPTX 演示文稿残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(p_joined)
            if tier_leaks:
                errors.append(f"PPTX 演示文稿残留内部层级标签：{'；'.join(tier_leaks)}")
            for bad in FORBIDDEN_PHRASES:
                if bad in p_joined:
                    errors.append(f"PPTX 演示文稿残留禁用文案：{bad}")
        except Exception as exc:
            errors.append(f"PPTX 校验失败：{exc}")

    return {
        "ok": len(errors) == 0,
        "dir": str(out_dir),
        "files": files_found,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True, help="V2 deliverable output directory")
    parser.add_argument("--require-ai-insights", action="store_true")
    args = parser.parse_args()
    res = verify_directory(pathlib.Path(args.dir), require_ai_insights=args.require_ai_insights)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
