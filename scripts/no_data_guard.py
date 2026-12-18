#!/usr/bin/env python3
"""Self-contained Zero-Hit / No-Data Early-Abort Guard (exit code 2).

When a live query yields 0 hits across the target domain (or an unknown entity
cannot be matched at all, or a 2-entity comparison loses one side completely),
immediately abort report generation BEFORE emitting empty HTML/PDF/Excel/Word/PPTX
deliverables and emit a clean, business-friendly JSON notice for the host agent.

CRITICAL EXCEPTION (Preserved Clean Zero-Risk Conclusions):
For risk/compliance verification skills & modes (e.g. enterprise-risk, due-diligence,
bidding --mode compliance, qualification --mode compliance, news --mode risk_verify),
if the target enterprise IS confirmed to exist (base profile / risk score / entity
verified) and all risk counts are 0, DO NOT abort — a clean 0-risk profile is a
high-value positive finding.
"""
from __future__ import annotations

import json
import math
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence

NO_DATA_EXIT_CODE = 2

_META_KEYS = frozenset({
    "subject", "caliber", "data_source", "quality_report", "data_hygiene",
    "pagination", "glossary", "schema_version", "report_type", "title",
    "abstract", "summary", "executive_summary", "generated_at", "mode",
    "scenario", "scenario_mode", "analysis_mode", "mode_label", "dry_run",
    "cutoff_date", "as_of", "months", "warnings", "errors", "notes",
    "attention_points", "attention_text", "reference_basis", "data_scope",
    "limit", "match_target", "match_type", "match_raw", "keyword",
    "keywords", "matchKeyword", "keywordType", "enterprise", "target",
    "target_name", "region", "address", "city", "province", "product",
    "pub_start", "pub_end", "unavailable_extended_endpoints",
    "relocation_status", "risk_dual_track", "verdict", "status",
})

_RISK_SAFE_SKILLS = frozenset({
    "enterprise-risk-skill",
    "due-diligence-skill",
})

_RISK_SAFE_MODES = frozenset({
    "compliance",
    "dual",
    "contagion",
    "risk_verify",
    "ma_compare",
    "due_diligence",
})

_EMPTY_SCALARS = frozenset({"", "-", "--", "—", "暂无", "无", "未知", "null", "None", "N/A", "n/a", "0", "0.0", "0%", "0.0%"})
_ZERO_METRIC_RE = re.compile(r"^(?:约\s*)?(?:¥|\$)?\s*0+(?:\.0+)?\s*(?:%|‰|家|条|次|件|个|项|场|人|元|万元|亿元|美元|天|年|省|城|类|页|份|款|笔|店)?(?:\s*/\s*0+)?$")
_DATE_ONLY_RE = re.compile(r"^\d{4}[-/年.]\d{1,2}(?:[-/月.]\d{1,2})?$")


def _is_dry_run_payload(payload: Mapping[str, Any], is_dry_run: bool = False) -> bool:
    if is_dry_run:
        return True
    if payload.get("dry_run") is True:
        return True
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    if ds.get("dry_run") is True:
        return True
    if str(ds.get("mode") or ds.get("source_mode") or "").lower() in ("dry_run", "dry-run", "sample", "fixture"):
        return True
    return False


def _extract_mode(payload: Mapping[str, Any]) -> str:
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    subj = payload.get("subject") if isinstance(payload.get("subject"), Mapping) else {}
    for v in (
        ds.get("scenario_mode"),
        ds.get("mode"),
        payload.get("scenario_mode"),
        payload.get("mode"),
        subj.get("analysis_mode"),
        subj.get("mode"),
        payload.get("report_type"),
    ):
        s = str(v or "").strip().lower()
        if s:
            return s
    return ""


def _extract_target_label(payload: Mapping[str, Any]) -> str:
    subj = payload.get("subject") if isinstance(payload.get("subject"), Mapping) else {}
    for k in ("enterprise", "target_name", "match_raw", "keywords", "matchKeyword", "product", "brand", "building", "track", "cohort_name", "topic"):
        v = subj.get(k)
        if isinstance(v, list):
            joined = "、".join(str(x).strip() for x in v if str(x).strip())
            if joined:
                return joined
        elif v not in (None, "", "-"):
            return str(v).strip()
    for k in ("target", "enterprise", "keywords", "title"):
        v = payload.get(k)
        if v not in (None, "", "-"):
            return str(v).strip()[:60]
    return "目标对象"


def _has_verified_entity_for_risk(payload: Mapping[str, Any]) -> bool:
    """Return True if an enterprise subject was positively confirmed to exist (base info / risk score / entity match)."""
    subj = payload.get("subject") if isinstance(payload.get("subject"), Mapping) else {}
    if subj.get("resolved") is False or payload.get("resolved") is False:
        return False

    def _scan_verified(obj: Any, depth: int = 0) -> bool:
        if depth > 4:
            return False
        if isinstance(obj, Mapping):
            rs = obj.get("risk_score") if "risk_score" in obj else obj.get("score")
            rl = str(obj.get("risk_level") or obj.get("riskLevel") or "").strip()
            if rs not in (None, "", "-") and rl in ("低风险", "中风险", "高风险", "极高风险", "安全", "正常", "高危"):
                return True
            if rl in ("低风险", "中风险", "高风险", "极高风险"):
                return True
            for bk in ("socialCreditCode", "creditCode", "scCode", "regCapital", "legalRepresentative", "operStatus", "foundTime", "unifiedSocialCreditCode", "注册资本", "统一社会信用代码", "法定代表人", "登记状态"):
                val = obj.get(bk)
                if val not in (None, "", "-", "未知", "暂无"):
                    return True
            for k, v in obj.items():
                if k in ("caliber", "glossary", "data_hygiene", "pagination", "candidate_sample"):
                    continue
                if isinstance(v, (Mapping, list)) and _scan_verified(v, depth + 1):
                    return True
        elif isinstance(obj, list):
            for it in obj[:5]:
                if isinstance(it, Mapping) and _scan_verified(it, depth + 1):
                    return True
        return False

    return _scan_verified(payload)


def _as_count(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _is_positive_metric_val(val: Any) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return val != 0 and (not isinstance(val, float) or math.isfinite(val))
    if not isinstance(val, str):
        return False
    s = val.strip()
    return (
        (len(s) >= 2 or s.isdecimal())
        and s not in _EMPTY_SCALARS
        and not _ZERO_METRIC_RE.match(s)
        and not _DATE_ONLY_RE.match(s)
        and not any(word in s for word in (
            "未查", "未响应", "未采集", "尚未查询", "未获取", "无数据", "暂无", "未命中",
            "待确认", "待核实", "未开通", "查询失败", "接口错误", "未知",
        ))
    )


def _has_substantive_records(obj: Any, depth: int = 0) -> bool:
    """Return True if payload contains at least 1 real domain record or positive domain statistic."""
    if depth > 5 or obj is None:
        return False
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, Mapping):
                meaningful = 0
                for k, v in item.items():
                    if k in _META_KEYS or str(k).startswith("_"):
                        continue
                    if isinstance(v, (Mapping, list)):
                        meaningful += _has_substantive_records(v, depth + 1)
                    elif _is_positive_metric_val(v):
                        meaningful += 1
                if meaningful >= 1:
                    return True
            elif isinstance(item, str) and _is_positive_metric_val(item):
                return True
        return False
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if k in _META_KEYS or str(k).startswith("_"):
                continue
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                if v > 0 and k not in ("pageIndex", "pageSize", "max_pages", "total_sections", "empty_sections", "months"):
                    return True
            elif isinstance(v, list):
                if _has_substantive_records(v, depth + 1):
                    return True
            elif isinstance(v, Mapping):
                if _has_substantive_records(v, depth + 1):
                    return True
    return False


def _peer_has_data(peer: Mapping[str, Any], is_risk_safe: bool) -> bool:
    if is_risk_safe and _has_verified_entity_for_risk(peer):
        return True
    peer_id_keys = frozenset({
        "name", "short", "short_name", "enterprise", "brand", "keyword", "material",
        "building", "park", "region", "city", "label", "id", "entity_id", "nameId",
        "index", "rank", "color", "status", "verdict", "grade", "tier", "gate",
    })
    for k, v in peer.items():
        if k in _META_KEYS or k in peer_id_keys or str(k).startswith("_"):
            continue
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)) and _is_positive_metric_val(v):
            return True
        if isinstance(v, str) and re.search(r"\d", v) and _is_positive_metric_val(v):
            return True
        if isinstance(v, list) and _has_substantive_records(v, 1):
            return True
        if isinstance(v, Mapping) and _has_substantive_records(v, 1):
            return True
    return False


def _find_compare_peers(payload: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    mode = _extract_mode(payload)
    if not any(tok in mode for tok in ("compare", "brands", "peers", "ma_compare")):
        return []
    ca = payload.get("core_analysis") if isinstance(payload.get("core_analysis"), Mapping) else {}
    for container in (payload, ca):
        if not isinstance(container, Mapping):
            continue
        for key in ("peers", "compare_peers", "entities", "brands", "competitors", "targets", "materials", "buildings"):
            val = container.get(key)
            if isinstance(val, list) and len(val) >= 2 and all(isinstance(x, Mapping) for x in val):
                if all(any(x.get(nk) for nk in ("name", "enterprise", "short", "short_name", "brand", "material", "building", "keyword", "target")) for x in val):
                    return val
    return []


def _default_suggestions() -> List[str]:
    return [
        "核对企业工商登记全称，避免使用简称、错别字或历史曾用名",
        "若目标为集团控股母公司，可改查其核心业务运营子公司或开启子公司穿透",
        "若为行业、产品、展会或区域检索，请适当放宽关键词、地区或时间窗口后重试",
    ]


def _evaluate_no_data(
    payload: Mapping[str, Any],
    *,
    domain_slug: str = "",
    domain_label: str = "",
    is_dry_run: bool = False,
) -> Dict[str, Any]:
    """Evaluate whether a collected payload is unanalyzable (0 hits) and should abort before report generation."""
    if not isinstance(payload, Mapping) or not payload:
        return {
            "abort": True,
            "status": "no_data",
            "target": "目标对象",
            "domain": domain_label or "当前业务维度",
            "reason": "未获取到任何有效分析数据，已终止生成分析报告。",
            "suggestions": _default_suggestions(),
        }

    if _is_dry_run_payload(payload, is_dry_run=is_dry_run):
        return {"abort": False, "status": "ok"}

    target = _extract_target_label(payload)
    domain = domain_label or "当前业务维度"
    mode = _extract_mode(payload)
    is_risk_safe = (domain_slug in _RISK_SAFE_SKILLS) or any(rm in mode for rm in _RISK_SAFE_MODES)

    # 1. Contract platform: prospect-mining-skill
    if domain_slug == "prospect-mining-skill" or ("core_prospects" in payload and "ledger_stats" in payload):
        core_p = payload.get("core_prospects")
        if core_p is None and isinstance(payload.get("core_analysis"), Mapping):
            core_p = payload["core_analysis"].get("core_prospects")
        ls = payload.get("ledger_stats") if isinstance(payload.get("ledger_stats"), Mapping) else {}
        if not ls and isinstance(payload.get("core_analysis"), Mapping):
            ls = payload["core_analysis"].get("ledger_stats") or {}
        uniq = int(ls.get("unique_fetched") or 0) if isinstance(ls, Mapping) else 0
        core_len = len(core_p) if isinstance(core_p, list) else -1
        if core_len == 0 and uniq == 0:
            return {
                "abort": True,
                "status": "no_data",
                "target": target,
                "domain": domain,
                "reason": f"当前筛选条件下全库命中潜在客户 0 家，无法生成「{target}」的潜客挖掘报告，已终止报告生成。",
                "suggestions": [
                    "适当放宽行业、地域、成立年限或注册资本等筛选条件",
                    "减少同时叠加的强约束条件数量，先用宏观条件确认客群基数",
                    "尝试补充主营产品、资质证书或上下游相近关键词扩大召回面",
                ],
            }
        return {"abort": False, "status": "ok"}

    # 2. Contract platform: customer-cohort-profile-skill
    if domain_slug == "customer-cohort-profile-skill":
        ca = payload.get("core_analysis") if isinstance(payload.get("core_analysis"), Mapping) else {}
        profiles = ca.get("profiles")
        if isinstance(profiles, list) and len(profiles) == 0:
            return {
                "abort": True,
                "status": "no_data",
                "target": target,
                "domain": domain,
                "reason": "客户名单中未能匹配到任何有效公开企业主体数据，无法生成存量客群画像报告，已终止报告生成。",
                "suggestions": [
                    "核对上传名单中的企业名称列或统一社会信用代码列是否完整准确",
                    "剔除个人姓名、简称、境外未登记机构或明显测试占位行后重试",
                    "确认名单编码与表头列映射正确，再重新发起画像分析",
                ],
            }
        return {"abort": False, "status": "ok"}

    # 3. Check explicit quality_report
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    qr = ds.get("quality_report") if isinstance(ds.get("quality_report"), Mapping) else {}
    qr_total = _as_count(qr.get("total_sections"))
    qr_pop = _as_count(qr.get("populated_sections"))
    pagination = ds.get("pagination")
    scopes = pagination.values() if isinstance(pagination, Mapping) else ()
    incomplete_coverage = any(
        isinstance(scope, Mapping)
        and scope.get("source_exhausted") is False
        and scope.get("stop_reason")
        for scope in scopes
    )
    unavailable_reason = f"「{target}」的公开数据查询未完成，暂无法确认有效记录或生成报告。"
    retry_suggestions = ["先重新查询未完成的数据范围，再判断是否需要放宽筛选条件。"]

    # 4. Risk / compliance clean-zero protection
    if is_risk_safe:
        if _has_verified_entity_for_risk(payload):
            peers = _find_compare_peers(payload)
            if peers:
                empty_peers = [
                    str(p.get("enterprise") or p.get("name") or p.get("short") or "未知主体")
                    for p in peers if not _peer_has_data(p, is_risk_safe=True)
                ]
                if (len(peers) == 2 and empty_peers) or (len(peers) >= 3 and len(peers) - len(empty_peers) < 2):
                    return {
                        "abort": True,
                        "status": "no_data",
                        "target": target,
                        "domain": domain,
                        "reason": f"对比主体中「{'、'.join(empty_peers)}」未能匹配到公开主体及风控数据，无法开展有效对比分析，已终止报告生成。",
                        "suggestions": _default_suggestions(),
                    }
            return {"abort": False, "status": "ok"}
        subj = payload.get("subject")
        explicitly_unresolved = isinstance(subj, Mapping) and subj.get("resolved") is False
        if explicitly_unresolved or (qr_total > 0 and qr_pop == 0) or not _has_substantive_records(payload.get("core_analysis")):
            return {
                "abort": True,
                "status": "no_data",
                "target": target,
                "domain": domain,
                "reason": unavailable_reason if incomplete_coverage else f"未在公开工商及风险数据中匹配到「{target}」，无法确认分析主体，已终止生成报告。",
                "suggestions": retry_suggestions if incomplete_coverage else _default_suggestions(),
            }
        return {"abort": False, "status": "ok"}

    # 5. Multi-entity compare check (non-risk)
    peers = _find_compare_peers(payload)
    if peers:
        empty_peers = [
            str(p.get("enterprise") or p.get("name") or p.get("short") or p.get("brand") or p.get("material") or p.get("building") or "未知主体")
            for p in peers if not _peer_has_data(p, is_risk_safe=False)
        ]
        if (len(peers) == 2 and empty_peers) or (len(peers) >= 3 and len(peers) - len(empty_peers) < 2):
            return {
                "abort": True,
                "status": "no_data",
                "target": target,
                "domain": domain,
                "reason": f"对比对象中「{'、'.join(empty_peers)}」在{domain}维度无公开数据，无法开展有效横向对比，已终止报告生成。",
                "suggestions": _default_suggestions(),
            }

    # 6. General 0-hit check
    if qr_total > 0 and qr_pop == 0:
        return {
            "abort": True,
            "status": "no_data",
            "target": target,
            "domain": domain,
            "reason": unavailable_reason if incomplete_coverage else f"未查询到「{target}」在{domain}维度的任何公开数据（有效覆盖板块 0/{qr_total}），无法生成有效分析报告，已终止报告生成。",
            "suggestions": retry_suggestions if incomplete_coverage else _default_suggestions(),
        }

    metrics = payload.get("metrics") if isinstance(payload.get("metrics"), list) else []
    has_pos_metric = any(
        isinstance(m, Mapping) and _is_positive_metric_val(m.get("value"))
        for m in metrics
    )
    has_rep = _has_substantive_records(payload.get("representative_records"))
    has_core = _has_substantive_records(payload.get("core_analysis"))
    if not has_pos_metric and not has_rep and not has_core:
        return {
            "abort": True,
            "status": "no_data",
            "target": target,
            "domain": domain,
            "reason": unavailable_reason if incomplete_coverage else f"未查询到「{target}」在{domain}维度的有效公开记录与统计指标，无法生成分析报告，已终止报告生成。",
            "suggestions": retry_suggestions if incomplete_coverage else _default_suggestions(),
        }

    return {"abort": False, "status": "ok"}


def evaluate_no_data(
    payload: Mapping[str, Any],
    *,
    domain_slug: str = "",
    domain_label: str = "",
    is_dry_run: bool = False,
) -> Dict[str, Any]:
    verdict = _evaluate_no_data(
        payload, domain_slug=domain_slug, domain_label=domain_label, is_dry_run=is_dry_run,
    )
    if not verdict["abort"] or not isinstance(payload, Mapping):
        return verdict
    data_source = payload.get("data_source")
    if not isinstance(data_source, Mapping):
        return verdict
    pagination = data_source.get("pagination")
    pending = data_source.get("billing_status") == "unconfirmed"
    if isinstance(pagination, Mapping):
        pending = pending or any(
            isinstance(scope, Mapping) and scope.get("stop_reason") == "billing_unconfirmed"
            for scope in pagination.values()
        )
    if pending:
        verdict.update(
            status="billing_unconfirmed",
            reason="本次查询计费状态待确认，未重发。已有数据不足以生成报告。",
            suggestions=["等待计费状态确认后，再决定是否补查相关范围。"],
        )
    return verdict


def abort_if_no_data(
    payload: Mapping[str, Any],
    *,
    domain_slug: str = "",
    domain_label: str = "",
    is_dry_run: bool = False,
    cleanup_paths: Sequence[Optional[pathlib.Path]] = (),
) -> None:
    """Abort cleanly with exit code 2 and business-friendly JSON if payload has no analyzable data."""
    verdict = evaluate_no_data(
        payload,
        domain_slug=domain_slug,
        domain_label=domain_label,
        is_dry_run=is_dry_run,
    )
    if not verdict.get("abort"):
        return

    for p in cleanup_paths:
        if p is None:
            continue
        try:
            pp = pathlib.Path(p)
            if pp.is_file():
                pp.unlink()
        except Exception:
            pass

    out = {
        "ok": False,
        "status": verdict.get("status") or "no_data",
        "aborted": True,
        "target": verdict.get("target") or "目标对象",
        "domain": verdict.get("domain") or domain_label or "当前业务维度",
        "reason": verdict.get("reason") or "未查询到有效公开数据，已终止报告生成。",
        "suggestions": verdict.get("suggestions") or _default_suggestions(),
    }
    sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    status_label = "计费状态待确认" if out["status"] == "billing_unconfirmed" else "无数据终止"
    sys.stderr.write(f"[{status_label}] {out['reason']}\n")
    sys.exit(NO_DATA_EXIT_CODE)
