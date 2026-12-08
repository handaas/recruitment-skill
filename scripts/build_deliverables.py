#!/usr/bin/env python3
"""V2 Step 2 — Compile data.json (+ optional ai_insights.json) into full flagship deliverables.

Zero legacy report.html / report.md duplication, zero draft yellow banner.
Produces:
  1. Single Flagship Dual-Mode HTML (Interactive Board + Native A4 Print/PDF)
  2. Domain-Native Office Deliverables (.xlsx / .docx / .pptx)
  3. IM Decision Brief (.md)
  4. Clean structured data.json
  5. Optional Publication-Grade A4 PDF (`--pdf`)
Automatically executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional

from common import json_dumps, print_json
from v2_visual_kit import (
    BRIEF_PREFIX,
    cockpit_html_to_pdf,
    enhance_flagship_html,
    render_domain_brief_md,
    sanitize_scope_copy,
)
from verify_gate import verify_directory


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    ds = out.setdefault("data_source", {})
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]
    if isinstance(insights.get("executive_summary"), list) and insights["executive_summary"]:
        out["executive_summary"] = [str(x) for x in insights["executive_summary"] if str(x).strip()]
    if isinstance(insights.get("insights"), list) and insights["insights"]:
        out["insights"] = [dict(x) for x in insights["insights"] if isinstance(x, Mapping)]
    if insights.get("summary"):
        out["summary"] = str(insights["summary"])
    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


def _scrub_user_copy(obj: Any, *, key: str = "") -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, str):
        return sanitize_scope_copy(obj)
    if isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub_user_copy(v, key=str(k)) for k, v in obj.items()}
    return obj


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    out["schema_version"] = "v2"
    ds = out.setdefault("data_source", {})
    ds.pop("semantic_review", None)
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    if isinstance(out.get("executive_summary"), list):
        out["executive_summary"] = [sanitize_scope_copy(x) for x in out["executive_summary"]]
    if isinstance(out.get("caliber"), dict) and out["caliber"].get("limit"):
        out["caliber"]["limit"] = sanitize_scope_copy(out["caliber"]["limit"])
    return out


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    for legacy_name in ("report.html", "report.md"):
        leg = out_dir / legacy_name
        if leg.is_file():
            leg.unlink()

    bundle = _clean_v2_bundle(payload)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, ai_insights)

    import compose_report as _domain_entry
    deliverables = list(_domain_entry.generate_deliverables(bundle, out_dir) or [])
    # Enhance generated domain HTML into V2 Flagship Dual-Mode HTML
    for item in deliverables:
        p = pathlib.Path(str(item.get("path") or ""))
        if p.is_file() and p.suffix.lower() == ".html":
            raw_html = p.read_text(encoding="utf-8")
            p.write_text(enhance_flagship_html(raw_html, bundle), encoding="utf-8")
        elif p.is_file() and p.suffix.lower() == ".md":
            raw_md = p.read_text(encoding="utf-8")
            p.write_text(sanitize_scope_copy(raw_md), encoding="utf-8")

    # Ensure the IM Decision Brief Markdown is always freshly rendered from the current bundle
    domain_md = [
        pathlib.Path(str(item.get("path") or ""))
        for item in deliverables
        if str(item.get("path") or "").lower().endswith(".md") and pathlib.Path(str(item.get("path") or "")).is_file()
    ]
    if not domain_md:
        for old_md in out_dir.glob("*.md"):
            if old_md.is_file():
                old_md.unlink()
        subj = bundle.get("subject") or {}
        safe_name = _safe_filename(str(subj.get("enterprise") or subj.get("keywords") or subj.get("matchKeyword") or subj.get("match_raw") or "企业分析"))
        brief_path = out_dir / f"{BRIEF_PREFIX}_{safe_name}.md"
        brief_path.write_text(render_domain_brief_md(bundle), encoding="utf-8")
        deliverables.append({"kind": "brief_md", "title": f"{BRIEF_PREFIX}（摘要速报）", "path": str(brief_path)})
    else:
        bp0 = domain_md[0]
        for old_md in out_dir.glob("*.md"):
            if old_md.is_file() and old_md.resolve() != bp0.resolve():
                old_md.unlink()
        btxt = sanitize_scope_copy(bp0.read_text(encoding="utf-8"))
        if "口径与边界" not in btxt or "术语注释" not in btxt:
            btxt = btxt.rstrip() + "\n\n" + render_domain_brief_md(bundle)
        bp0.write_text(btxt, encoding="utf-8")

    # Optional A4 PDF directly from the Single Flagship HTML
    if emit_pdf:
        html_files = sorted(p for p in out_dir.glob("*.html") if p.name != "report.html")
        if html_files:
            main_html = html_files[0]
            pdf_path = main_html.with_suffix(".pdf")
            cockpit_html_to_pdf(main_html.read_text(encoding="utf-8"), pdf_path)
            deliverables.append({"kind": "pdf", "title": "A4 PDF 报告", "path": str(pdf_path)})

    data_path = out_dir / "data.json"
    if not any(d.get("kind") == "data_json" for d in deliverables):
        deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})
    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="V2 Step 2: Compile data.json (+ optional ai_insights.json) into flagship deliverables.")
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help="Also export publication-grade A4 PDF from the Flagship HTML")
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
