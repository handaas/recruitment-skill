#!/usr/bin/env python3
"""V3 Step 2 — Compile data.json (+ optional ai_insights.json) into mode-confirmed deliverables.

Enforces the exact V3 deliverable matrix for `recruitment-skill`:
  - `enterprise`: HTML看板 + Word专报 (.docx) + data.json
  - `compare`:    HTML看板 + Word专报 (.docx) + data.json
  - `pulse`:      HTML看板 + Word专报 (.docx) + data.json

Retires `.xlsx`, `.md` IM briefs, and standalone `.pdf` exports across all 3 modes
(`--pdf` is accepted as a harmless compatibility no-op CLI flag), purges all stale
retired files in `output_dir`, applies institutional reading-flow (`数据洞察` + bottom
directly expanded appendix), and executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Set

from common import json_dumps, print_json
from deliver_recruitment_scenarios import (
    build_recruitment_docx,
    render_compare_cockpit_html,
    render_pulse_cockpit_html,
)
from recruitment_scenarios import get_scenario_meta, resolve_scenario_mode
from v2_visual_kit import (
    enhance_flagship_html,
    sanitize_scope_copy,
)
from verify_gate import verify_directory


DELIVERABLE_MATRIX: Dict[str, Dict[str, bool]] = {
    "enterprise": {"emit_html": True, "emit_docx": True, "emit_xlsx": False, "emit_md": False, "emit_pdf": False},
    "compare": {"emit_html": True, "emit_docx": True, "emit_xlsx": False, "emit_md": False, "emit_pdf": False},
    "pulse": {"emit_html": True, "emit_docx": True, "emit_xlsx": False, "emit_md": False, "emit_pdf": False},
}


def get_deliverable_spec(mode: str) -> Dict[str, bool]:
    key = str(mode or "enterprise").strip().lower()
    return dict(DELIVERABLE_MATRIX.get(key, DELIVERABLE_MATRIX["enterprise"]))


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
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


_LEGACY_REPORT_COPY = (
    ('工商年报社保参保底座', '工商年报披露的参保情况'),
    ('样本置信度门禁', '样本充分程度'),
    ('当前信用底盘保持', '当前公开记录显示'),
    ('当期信用底盘保持', '当前公开记录显示'),
    ('风控洁净', '未发现当前失信或限高'),
    ('将样本研发/技术岗位占比与企业历年专利申请走势及发明授权存量交叉对照，检验高薪技术扩招是否具备持续的技术护城河支撑。', '并列展示研发与技术岗位占比、历年公开专利申请和发明专利授权量。'),
    ('技术护城河与持续创新投入', '公开研发岗位与发明专利情况'),
    ('与研发技术岗扩招交叉印证技术护城河投入持续性', '按年度列示公开专利申请记录，供对照研发岗位招聘变化'),
    ('与研发技术岗招聘密度交叉印证技术壁垒', '按公开记录统计发明专利授权件数'),
    ('与研发技术岗密度交叉印证技术壁垒', '按公开记录统计发明专利授权件数'),
    ('发明专利授权护城河领先', '发明专利授权数最高'),
    ('发明专利护城河', '发明专利授权量'),
    ('研发结构与专利护城河', '研发岗位与专利授权'),
    ('研发专利护城河', '研发岗位与专利'),
    ('综合在招体量与岗位刷新频次，头部企业在新能源与硬科技赛道仍维持高频补员节奏。', '各企业的在招人数及岗位更新时间见明细。'),
    ('三企均无失信/限高红线；历史陈案与近12月新增涉诉已分轨对比', '各企业均未查得当前失信或限高记录。近12个月新增涉诉与更早记录分别列示。'),
    ('司法风险严格按近12月与历史陈案双轨隔离，无当前失信与限高红线。', '当前和历史司法记录分别列示，失信及限高以已查记录为准。'),
    ('失信 / 限高红线', '当前失信与限高'),
    ('当期失信/限高红线分轨展示，确保用工与经营健康度研判客观准确', '当前失信和限高分别列示，劳动争议结合案由核实'),
    ('司法风险时效双轨剥离与年报未公示如实标注', '司法记录分类和年报未公示标注'),
    ('近12个月与12个月前历史双轨分列司法记录', '记录发生时间分列司法记录'),
    ('近12个月与历史双轨拆分', '当前有效、近12个月新增与历史记录分别列示'),
    ('司法与用工合规风险时效双轨', '司法记录与用工合规'),
    ('司法风险时效双轨', '近期及历史司法记录'),
    ('司法与用工合规时效双轨', '司法记录与用工合规'),
    ('专利与双轨风控', '专利与司法记录'),
    ('司法风险双轨', '司法记录'),
    ('司法双轨', '司法记录'),
    ('风险双轨', '司法记录时间范围'),
    ('时效双轨', '按时间归类'),
    ('历史双轨切分', '历史记录分别列示'),
    ('社保底座', '社保参保人数'),
    ('高风险关注（存在当前存续或近12月实质红线风险）', '已查得当前或近12个月的高风险记录'),
    ('（高危红线）', ''),
    ('当前风险 · 历史风险双轨', '当前与历史记录'),
    ('准入评审应以当期表现为准、避免历史陈案误杀', '准入评审应核对近期记录及实际履约资料'),
)
_REPORT_COPY_FIELDS = {
    "signal",
    'abstract', 'summary', 'executive_summary', 'tag', 'title',
    'subtitle', 'body', 'feature', 'interpretation', 'evidence',
    'topic', 'sentence', 'conclusion', 'label', 'hint',
    'note', 'verdict', 'risk_verdict', 'risk_dual_verdict', 'risk_flags',
    'scope_note', 'summary_text', 'limit', 'data_scope', 'methodology',
    'attention_points', 'attention_text', 'reference_basis', 'pillar', 'dimension',
    'match_type', 'finding', 'action', 'headline', 'summary_line',
    '处理方式', '问题类型', '发现情况',
}


def _scrub_user_copy(obj: Any, *, key: str = "") -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "scenario_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, str):
        if key in _REPORT_COPY_FIELDS:
            for old, new in _LEGACY_REPORT_COPY:
                obj = obj.replace(old, new)
        return sanitize_scope_copy(obj)
    if isinstance(obj, list):
        return [_scrub_user_copy(x, key=key) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub_user_copy(v, key=str(k)) for k, v in obj.items()}
    return obj


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    compare = (out.get("core_analysis") or {}).get("peer_compare") or {}
    radar = (compare.get("charts") or {}).get("radar") or {}
    for axis in radar.get("indicators") or []:
        if axis.get("name") == "发明专利护城河":
            axis["name"] = "发明专利授权量"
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


def _purge_stale_deliverables(out_dir: pathlib.Path, keep_paths: Set[pathlib.Path]) -> List[str]:
    """Remove any retired (.xlsx, .md, .pdf, .pptx, legacy report.html/md) or stale files in out_dir."""
    removed: List[str] = []
    deliverable_suffixes = {".html", ".docx", ".xlsx", ".md", ".pdf", ".pptx"}
    for child in sorted(out_dir.iterdir()):
        if not child.is_file():
            continue
        if child.suffix.lower() not in deliverable_suffixes:
            continue
        if child.resolve() in keep_paths:
            continue
        child.unlink(missing_ok=True)
        removed.append(child.name)
    return removed


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    # emit_pdf is accepted as a harmless no-op under V3 (standalone .pdf retired; Word .docx emitted instead).
    _ = emit_pdf

    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(payload, domain_slug="recruitment-skill", domain_label="企业招聘与人才薪酬")

    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    bundle = _clean_v2_bundle(payload)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, ai_insights)

    from report_evidence import enrich_report
    enrich_report(bundle, "recruitment")

    if bundle.get("data_insights_source") != "ai_override":
        from data_insights_engine import build_data_insights as _build_di
        bundle["data_insights"] = _build_di(bundle)

    scen_mode = resolve_scenario_mode(bundle)
    meta = get_scenario_meta(scen_mode)
    subj = bundle.get("subject") or {}
    safe_name = _safe_filename(
        str(subj.get("enterprise") or subj.get("keywords") or subj.get("matchKeyword") or subj.get("match_raw") or "企业分析")
    )

    deliverables: List[Dict[str, str]] = []
    emitted_paths: Set[pathlib.Path] = set()
    main_html_text: str = ""
    docx_path = (out_dir / f"{meta['docx_prefix']}_{safe_name}.docx").resolve()

    if scen_mode in ("compare", "pulse"):
        html_path = (out_dir / f"{meta['html_prefix']}_{safe_name}.html").resolve()
        raw_html = render_compare_cockpit_html(bundle) if scen_mode == "compare" else render_pulse_cockpit_html(bundle)
        main_html_text = enhance_flagship_html(raw_html, bundle)
        html_path.write_text(main_html_text, encoding="utf-8")

        build_recruitment_docx(bundle, docx_path, cockpit_html=main_html_text)
        deliverables.append({"kind": "cockpit_html", "title": f"{meta['html_prefix']}（交互+打印A4）", "path": str(html_path)})
        deliverables.append({"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)})
        emitted_paths.add(html_path)
        emitted_paths.add(docx_path)
    else:
        import compose_report as _domain_entry
        raw_deliverables = list(_domain_entry.generate_deliverables(bundle, out_dir) or [])
        for item in raw_deliverables:
            p = pathlib.Path(str(item.get("path") or ""))
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf != ".html":
                p.unlink(missing_ok=True)
                continue
            raw_html = p.read_text(encoding="utf-8")
            main_html_text = enhance_flagship_html(raw_html, bundle)
            p.write_text(main_html_text, encoding="utf-8")
            deliverables.append({"kind": "cockpit_html", "title": f"{meta['html_prefix']}（交互+打印A4）", "path": str(p.resolve())})
            emitted_paths.add(p.resolve())

        build_recruitment_docx(bundle, docx_path, cockpit_html=main_html_text)
        deliverables.append({"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)})
        emitted_paths.add(docx_path)

    from report_layout_flow import apply_institutional_docx_flow as _apply_docx_flow
    if docx_path.is_file():
        _apply_docx_flow(docx_path, bundle)

    data_path = (out_dir / "data.json").resolve()
    deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})
    emitted_paths.add(data_path)

    purged_files = _purge_stale_deliverables(out_dir, emitted_paths)

    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    from html_report_style import apply_html_style
    apply_html_style(deliverables, bundle)

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "scenario_mode": scen_mode,
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "purged_stale_files": purged_files,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into confirmed deliverables.")
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
