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
    ('趋势接口仅提供', '招聘趋势统计仅提供'),
    ('趋势接口仍仅为', '招聘趋势统计仍仅为'),
    ('明细接口未返回', '职位明细来源未返回'),
    ('企业经营规模接口', '公开企业经营规模披露'),
    ('工商/经营规模接口', '公开工商/经营规模披露'),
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


def _apply_module_switches(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Prune disabled modules cleanly during offline recompile based on data_source.enabled_modules."""
    ds = bundle.get("data_source") if isinstance(bundle.get("data_source"), dict) else {}
    en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), dict) else {}
    ss_on = bool(en.get("social_security_enabled", True))
    deep_on = bool(en.get("deep_probe_enabled", True))
    if ss_on and deep_on:
        return bundle

    mode = resolve_scenario_mode(bundle)
    core = bundle.get("core_analysis") if isinstance(bundle.get("core_analysis"), dict) else {}
    cal = bundle.get("caliber") if isinstance(bundle.get("caliber"), dict) else {}

    def _drop_prods(items: List[Any], banned: Set[str]) -> List[Any]:
        out = []
        for it in items:
            name = it.get("name") if isinstance(it, Mapping) else str(it)
            if any(b in str(name or "") for b in banned):
                continue
            out.append(it)
        return out

    banned_prods: Set[str] = set()
    if not ss_on:
        banned_prods.update({"社保", "企业经营规模"})
    if not deep_on:
        banned_prods.update({"专利", "司法"})
    if banned_prods:
        if isinstance(ds.get("products"), list):
            ds["products"] = _drop_prods(ds["products"], banned_prods)
        if isinstance(cal.get("products"), list):
            cal["products"] = _drop_prods(cal["products"], banned_prods)

    if not deep_on:
        bundle.pop("risk_dual_track", None)

    if mode == "enterprise":
        from labor_cost_model import build_labor_cost_model
        from recruitment_conclusions import synthesize_recruitment_conclusions
        from recruitment_forensics import build_recruitment_forensics

        if not ss_on and isinstance(core.get("labor_cost_model"), dict):
            core["labor_cost_model"].pop("social_security_raw", None)
            core["labor_cost_model"].pop("business_scale_raw", None)
        model = build_labor_cost_model(bundle, social_security_enabled=ss_on, deep_probe_enabled=deep_on)
        core["labor_cost_model"] = model
        prev_rf = core.get("recruitment_forensics") if isinstance(core.get("recruitment_forensics"), Mapping) else {}
        prev_l4 = list(prev_rf.get("l4_cross_checks") or []) if deep_on else []
        rf = build_recruitment_forensics(
            model,
            deep_probe_enabled=deep_on,
            social_security_enabled=ss_on,
            dry_run=bool(ds.get("dry_run")) and not prev_l4,
        )
        if deep_on and prev_l4:
            rf["l4_cross_checks"] = prev_l4
            rf.setdefault("summary_kpis", {})["l4_checks"] = len(prev_l4)
        core["recruitment_forensics"] = rf

        def _blocked_txt(txt: str) -> bool:
            if not ss_on and any(k in txt for k in ("社保", "参保", "年报")):
                return True
            if not deep_on and any(k in txt for k in ("司法", "被执行", "失信", "限高", "开庭", "裁判", "劳资争议", "劳动争议", "专利")):
                return True
            return False

        if isinstance(bundle.get("executive_summary"), list):
            bundle["executive_summary"] = [x for x in bundle["executive_summary"] if not _blocked_txt(str(x))]
        if isinstance(bundle.get("insights"), list):
            bundle["insights"] = [
                x for x in bundle["insights"]
                if not _blocked_txt(" ".join(str(x.get(k) or "") for k in ("feature", "evidence", "interpretation")))
            ]
        bundle = synthesize_recruitment_conclusions(bundle)
        if isinstance(bundle.get("data_insights"), list) and bundle.get("data_insights_source") != "ai_override":
            bundle.pop("data_insights", None)
        if isinstance(cal, dict) and cal.get("reference_basis") and _blocked_txt(str(cal["reference_basis"])):
            cal.pop("reference_basis", None)
        return bundle

    if mode == "pulse" and isinstance(core.get("operating_pulse"), dict):
        m = core["operating_pulse"]
        ps = m.get("peer_summary") if isinstance(m.get("peer_summary"), dict) else {}
        charts = m.get("charts") if isinstance(m.get("charts"), dict) else {}
        if not ss_on:
            m["social_security_rows"] = []
            charts.pop("social_security_line", None)
            ps["enterprise_scale"] = "-"
            ps["annual_turnover"] = "-"
            ps["social_security_display"] = "未披露"
            ps["social_security_history"] = []
            bundle["metrics"] = [x for x in (bundle.get("metrics") or []) if "参保" not in str(x.get("label") or "")]
        if not deep_on:
            m["patent_trend_rows"] = []
            m["risk_dual_track"] = {}
            charts.pop("patent_trend_line", None)
            charts.pop("risk_dual_bar", None)
            ps["risk_dual_track"] = {}
            bundle["metrics"] = [
                x for x in (bundle.get("metrics") or [])
                if not any(k in str(x.get("label") or "") for k in ("被执行", "专利"))
            ]
        if len(charts) < 2 and m.get("city_table"):
            charts["city_bar"] = {
                "type": "bar", "orient": "v",
                "names": [r["city"] for r in m["city_table"][:8]],
                "values": [r["count"] for r in m["city_table"][:8]],
            }
        if len(charts) < 3 and any(ps.get(k) for k in ("p25_pay", "p50_pay", "p75_pay", "p90_pay")):
            charts["salary_quantile_bar"] = {
                "type": "bar", "orient": "v",
                "names": ["P25", "中位数(P50)", "P75", "P90", "平台全量均薪"],
                "values": [int(ps.get(k) or 0) for k in ("p25_pay", "p50_pay", "p75_pay", "p90_pay", "platform_avg_salary")],
            }
        def _drop_pulse_item(text: str) -> bool:
            if not ss_on and any(k in text for k in ("社保", "参保", "不公示", "经营规模")):
                return True
            if not deep_on and any(k in text for k in ("专利", "司法", "被执行", "失信", "限高", "开庭", "裁判")):
                return True
            return False
        m["pillars"] = [pl for pl in (m.get("pillars") or []) if not _drop_pulse_item(str(pl.get("pillar") or ""))]
        if not m["pillars"]:
            m["pillars"] = [{
                "pillar": "招聘扩张动能（先行指标）", "status": str(m.get("hiring_temperature") or "-"), "tone": "accent",
                "metric": f"在招 {int(ps.get('current_count') or 0):,} 人", "detail": f"清洗有效在招样本 {int(ps.get('sample_count') or 0)} 条，月薪中位数 {ps.get('p50_display', '-')}。",
            }]
        m["executive_highlights"] = [
            {"tone": pl.get("tone", "navy"), "tag": pl["pillar"], "title": f"{pl['status']}（{pl['metric']}）", "body": pl["detail"]}
            for pl in m["pillars"]
        ]
        bundle["executive_highlights"] = list(m["executive_highlights"])
        bundle["executive_summary"] = [f"【{c['tag']}】{c['title']}：{c['body']}" for c in m["executive_highlights"]]
        bundle["insights"] = [{"feature": c["title"], "evidence": c["tag"], "interpretation": c["body"]} for c in m["executive_highlights"]]
        cf = m.get("caliber_formal") if isinstance(m.get("caliber_formal"), dict) else {}
        if cf:
            pts = [pt for pt in (cf.get("attention_points") or []) if not _drop_pulse_item(str(pt))]
            if not pts:
                pts = ["先导指标边界：公开招聘活跃度反映当前公开招聘态势，不等同于经审计财务业绩或净增编制。"]
            cf["attention_points"] = pts
            cf["attention_text"] = " ".join(f"{i}. {pt}" for i, pt in enumerate(pts, start=1))
            ent = str(m.get("enterprise") or "目标企业")
            cf["data_scope"] = f"监测主体为「{ent}」；整合全量招聘态势与在招岗位清洗样本（{int(ps.get('sample_count') or 0)} 条）" + ("、多年度工商年报社保与经营规模评级" if ss_on else "") + ("、历年专利统计与按时间归类的司法记录" if deep_on else "") + "。"
            ref_p = ["公开招聘平台岗位明细与统计画像"]
            if ss_on:
                ref_p.append("多年度企业工商年报社保公示与经营规模评级")
            if deep_on:
                ref_p.append("公开专利申请与授权趋势统计、司法涉诉风险画像")
            cf["reference_basis"] = "、".join(ref_p) + "。"
            cal["data_scope"] = cf["data_scope"]
            cal["reference_basis"] = cf["reference_basis"]
            cal["limit"] = cf["attention_text"]
        hyg = m.get("data_hygiene") if isinstance(m.get("data_hygiene"), dict) else {}
        if hyg:
            hyg["findings_and_actions"] = [
                f for f in (hyg.get("findings_and_actions") or [])
                if not _drop_pulse_item(" ".join(str(f.get(k) or "") for k in ("问题类型", "发现情况", "处理方式")))
            ]
            hyg["summary_text"] = f"共核查原始在招岗位 {int(hyg.get('raw_records') or 0)} 条，去重归并 {int(hyg.get('dedup_removed') or 0)} 条，有效可用 {int(hyg.get('clean_records') or 0)} 条。"
            ds["data_hygiene"] = hyg
        bundle["abstract"] = sanitize_scope_copy(f"围绕「{m.get('enterprise', '目标企业')}」构建经营脉搏先行监测视图：当前全量在招 {int(ps.get('current_count') or 0):,} 人，清洗有效样本 {int(ps.get('sample_count') or 0)} 岗，月薪中位数 {ps.get('p50_display', '-')}。")
        bundle["summary"] = sanitize_scope_copy(f"「{m.get('short_name', '目标企业')}」当前处于「{m.get('hiring_temperature', '-')}」状态。")
        if bundle.get("data_insights_source") != "ai_override":
            bundle.pop("data_insights", None)
        return bundle

    if mode == "compare" and isinstance(core.get("peer_compare"), dict):
        m = core["peer_compare"]
        def _drop_cmp_item(text: str) -> bool:
            if not ss_on and any(k in text for k in ("社保", "参保", "不公示", "企业规模")):
                return True
            if not deep_on and any(k in text for k in ("专利", "司法", "被执行", "失信", "限高", "开庭", "裁判")):
                return True
            return False
        if not deep_on:
            m["risk_dual_track"] = {}
            bundle["metrics"] = [x for x in (bundle.get("metrics") or []) if "专利" not in str(x.get("label") or "")]
            radar = (m.get("charts") or {}).get("radar") or {}
            inds = list(radar.get("indicators") or [])
            drop_i = [i for i, a in enumerate(inds) if "专利" in str(a.get("name") or "")]
            if drop_i:
                radar["indicators"] = [a for i, a in enumerate(inds) if i not in drop_i]
                for s in (radar.get("series") or []):
                    if isinstance(s.get("value"), list):
                        s["value"] = [v for i, v in enumerate(s["value"]) if i not in drop_i]
        m["executive_highlights"] = [
            c for c in (m.get("executive_highlights") or [])
            if not _drop_cmp_item(" ".join(str(c.get(k) or "") for k in ("tag", "title", "body")))
        ]
        bundle["executive_highlights"] = list(m["executive_highlights"])
        bundle["executive_summary"] = [f"【{c['tag']}】{c['title']}：{c['body']}" for c in m["executive_highlights"]]
        bundle["insights"] = [{"feature": c["title"], "evidence": c["tag"], "interpretation": c["body"]} for c in m["executive_highlights"]]
        cf = m.get("caliber_formal") if isinstance(m.get("caliber_formal"), dict) else {}
        if cf:
            pts = [pt for pt in (cf.get("attention_points") or []) if not _drop_cmp_item(str(pt))]
            if not pts:
                pts = ["公开性边界：招聘数据源自公开招聘平台发布明细；薪酬分位基于多页清洗样本计算。"]
            cf["attention_points"] = pts
            cf["attention_text"] = " ".join(f"{i}. {pt}" for i, pt in enumerate(pts, start=1))
            ref_p = ["公开招聘平台岗位明细与企业招聘统计画像"]
            if ss_on:
                ref_p.append("工商年报社保参保信息与经营规模评级")
            if deep_on:
                ref_p.append("公开专利统计及司法涉诉风险画像")
            cf["reference_basis"] = "、".join(ref_p) + "。"
            cf["data_scope"] = f"对标主体为「{'、'.join(m.get('full_names') or [])}」共 {len(m.get('peers') or [])} 家企业；覆盖在招体量、刷新周期、薪酬分位、岗位族与城市分布。"
            cal["data_scope"] = cf["data_scope"]
            cal["reference_basis"] = cf["reference_basis"]
            cal["limit"] = cf["attention_text"]
        hyg = m.get("data_hygiene") if isinstance(m.get("data_hygiene"), dict) else {}
        if hyg:
            hyg["findings_and_actions"] = [
                f for f in (hyg.get("findings_and_actions") or [])
                if not _drop_cmp_item(" ".join(str(f.get(k) or "") for k in ("问题类型", "发现情况", "处理方式")))
            ]
            ds["data_hygiene"] = hyg
        if not deep_on:
            bundle["abstract"] = sanitize_scope_copy(f"对「{'、'.join(m.get('full_names') or [])}」开展多企人才扩张动能、P25/P50/P75/P90 薪酬竞争力、岗位族与城市布局横向比较。")
            kpis = m.get("kpis") or {}
            bundle["summary"] = sanitize_scope_copy(f"在招体量由「{kpis.get('vol_leader_name', '-')}」领先，中位薪酬由「{kpis.get('pay_leader_name', '-')}」领先（{kpis.get('pay_leader_p50', '-')}）。")
        if bundle.get("data_insights_source") != "ai_override":
            bundle.pop("data_insights", None)
    return bundle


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
    bundle = _apply_module_switches(bundle)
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
