#!/usr/bin/env python3
"""Single-MCP deep probe for recruitment-skill (litigation dual-track & R&D patent alignment).

Uses the skill's own `mcp_client` (SSE U+2028 safe, persistent session pool, 5 QPS per-product limiter)
and stays strictly within `OWN_ALLOWED_TOOLS` (single-MCP closed loop).
Gracefully degrades if `recruitment_court_hearings` errors upstream, automatically deriving
Current (近12月/当年) vs Historical (12月前) hearing/litigation/enforcement split from
`recruitment_litigation_risk_profile` via `risk_time_split.analyze_risk_bundle_dual(...)`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

import mcp_client
import risk_time_split

OWN_ENV_PREFIX = "RECRUITMENT"
OWN_SERVER_DIR = "recruitment-mcp-server"
SINGLE_MCP_ONLY = True
OWN_ALLOWED_TOOLS = frozenset([
    "recruitment_business_scale",
    "recruitment_court_hearings",
    "recruitment_demand_analysis",
    "recruitment_employer_profile",
    "recruitment_enterprise_search",
    "recruitment_job_search",
    "recruitment_litigation_risk_profile",
    "recruitment_patent_stats",
    "recruitment_salary",
    "recruitment_social_security_info",
    "recruitment_trend",
])
PRUNED_TOOLS = frozenset(["enterprise_risk_insight_score"])

_LABOR_KEYWORDS = ("劳动", "劳务", "人事", "竞业", "追索劳动报酬", "工伤", "社会保险")


def _as_dict(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    if isinstance(raw.get("result"), Mapping):
        raw = raw["result"]
    if isinstance(raw.get("data"), Mapping):
        return dict(raw["data"])
    return dict(raw)


def _is_err(raw: Any) -> bool:
    if not isinstance(raw, Mapping):
        return True
    if raw.get("_error") or raw.get("isError") is True or raw.get("is_error") is True or raw.get("success") is False:
        return True
    code = raw.get("code")
    if code not in (None, 0, "0", 200, "200", 10001, "10001"):
        return True
    return False


def _first_list(raw: Any) -> List[Dict[str, Any]]:
    if _is_err(raw):
        return []
    if isinstance(raw, list):
        return [dict(x) for x in raw if isinstance(x, Mapping)]
    d = _as_dict(raw)
    for k in ("resultList", "list", "items", "records"):
        v = d.get(k)
        if isinstance(v, list):
            return [dict(x) for x in v if isinstance(x, Mapping)]
    return []


def _to_int(val: Any) -> int:
    try:
        if isinstance(val, bool) or val is None:
            return 0
        return int(float(str(val).replace(",", "").strip()))
    except (TypeError, ValueError):
        return 0


def _safe_own_call(tool: str, arguments: Dict[str, Any], *, timeout: int = 45) -> Dict[str, Any]:
    if tool not in OWN_ALLOWED_TOOLS or tool in PRUNED_TOOLS:
        return {"_error": f"工具未启用或已剔除: {tool}"}
    try:
        res = mcp_client.call_tool(tool, arguments, timeout=timeout)
        if isinstance(res, Mapping):
            return dict(res)
        return {"data": res}
    except Exception as exc:
        return {"_error": f"调用失败({type(exc).__name__})"}


def extract_patent_metrics(raw_patent: Any) -> Dict[str, Any]:
    """Normalize `recruitment_patent_stats` into totals, type shares, and yearly trends."""
    if _is_err(raw_patent):
        return {
            "available": False,
            "patent_total": 0,
            "invention_grant_count": 0,
            "invention_app_count": 0,
            "utility_model_count": 0,
            "design_count": 0,
            "invention_grant_ratio_pct": 0.0,
            "yearly_trend": [],
        }
    ps = _as_dict(raw_patent)
    pts = ps.get("patentTypeStat") if isinstance(ps.get("patentTypeStat"), Mapping) else {}
    inv_grant = _to_int(ps.get("inventionLicPatentCount") or pts.get("inventionLicPatentCount"))
    inv_app = _to_int(pts.get("inventionAppPatentCount"))
    util_cnt = _to_int(pts.get("utilityModelPatentCount"))
    design_cnt = _to_int(pts.get("appearanceDesignPatentCount"))
    pat_total = _to_int(ps.get("patentCount") or ps.get("total"))
    if pat_total == 0:
        pat_total = inv_grant + inv_app + util_cnt + design_cnt
    if inv_grant == 0:
        for item in (ps.get("patentTypeStatList") or ps.get("typeStat") or []):
            if isinstance(item, Mapping) and "发明授权" in str(item.get("name") or item.get("type") or ""):
                inv_grant = _to_int(item.get("count") or item.get("value"))

    yearly: List[Dict[str, Any]] = []
    for row in (ps.get("patentTypeAppTimeStat") or []):
        if not isinstance(row, Mapping) or not row.get("year"):
            continue
        yr = str(row["year"]).strip()
        ia = _to_int(row.get("inventionAppPatentCount"))
        il = _to_int(row.get("inventionLicPatentCount"))
        um = _to_int(row.get("utilityModelPatentCount"))
        ad = _to_int(row.get("appearanceDesignPatentCount"))
        tot = ia + il + um + ad
        yearly.append({
            "year": yr,
            "total": tot,
            "invention_app": ia,
            "invention_grant": il,
            "utility_model": um,
            "design": ad,
        })
    yearly.sort(key=lambda r: r["year"])

    inv_ratio = round(inv_grant / pat_total * 100.0, 2) if pat_total > 0 else 0.0
    return {
        "available": bool(pat_total > 0 or yearly),
        "patent_total": pat_total,
        "invention_grant_count": inv_grant,
        "invention_app_count": inv_app,
        "utility_model_count": util_cnt,
        "design_count": design_cnt,
        "invention_grant_ratio_pct": inv_ratio,
        "yearly_trend": yearly,
    }


def probe_recruitment_cross(
    enterprise: str,
    *,
    keyword_type: str = "name",
    try_court_hearings: bool = True,
) -> Dict[str, Any]:
    """Run single-MCP litigation dual-track + patent R&D probe for an enterprise."""
    if not enterprise or enterprise == "-":
        return {"probed": False}

    mk_args = {"matchKeyword": enterprise, "keywordType": keyword_type}
    lit_raw = _safe_own_call("recruitment_litigation_risk_profile", mk_args)
    pat_raw = _safe_own_call("recruitment_patent_stats", mk_args)

    hearings_raw: Dict[str, Any] = {}
    hearings_list: List[Dict[str, Any]] = []
    hearings_degraded = False
    if try_court_hearings:
        hearings_raw = _safe_own_call(
            "recruitment_court_hearings",
            {**mk_args, "pageIndex": 1, "pageSize": 20},
        )
        if _is_err(hearings_raw):
            hearings_degraded = True
            hearings_list = []
        else:
            hearings_list = _first_list(hearings_raw)

    lp = {} if _is_err(lit_raw) else _as_dict(lit_raw)
    if isinstance(lp.get("profile"), Mapping):
        lp = dict(lp["profile"])

    # Run Current (近12月/当前存续) vs Historical (12月前/已结) dual-track splitter
    dual = risk_time_split.analyze_risk_bundle_dual(
        litigation_profile=lp if lp else None,
        court_hearings=hearings_list if hearings_list else None,
    )
    dims = dual.get("dimensions") or {}

    # Derive hearing counts: prefer explicit court_hearings if healthy, else litigation_risk_profile.caKaitingList
    kt_list = lp.get("caKaitingList") if isinstance(lp.get("caKaitingList"), list) else []
    kt_total = _to_int(lp.get("caKaitingTotal"))
    if hearings_list:
        labor_cases = [
            h for h in hearings_list
            if any(k in str(h.get("caseReason") or h.get("caseType") or h.get("title") or "") for k in _LABOR_KEYWORDS)
        ]
        hearing_samples = len(hearings_list)
        hearing_total = max(kt_total, _to_int(hearings_raw.get("total")), len(hearings_list))
        labor_dispute_samples: Optional[int] = len(labor_cases)
        case_reason_available = True
    else:
        hearing_samples = len(kt_list)
        hearing_total = max(kt_total, len(kt_list))
        # caKaitingList in litigation_risk_profile carries case numbers & dates, not caseReason labels
        has_reason_field = any(
            isinstance(x, Mapping) and x.get("caseReason")
            for x in kt_list
        )
        if has_reason_field:
            labor_cases = [
                h for h in kt_list
                if isinstance(h, Mapping) and any(k in str(h.get("caseReason") or "") for k in _LABOR_KEYWORDS)
            ]
            labor_dispute_samples = len(labor_cases)
            case_reason_available = True
        else:
            labor_dispute_samples = None
            case_reason_available = False

    enf_dim = dims.get("enforcement") or {}
    jd_dim = dims.get("judgments") or {}
    ch_dim = dims.get("court_hearings") or {}

    ca_list = lp.get("caList") if isinstance(lp.get("caList"), list) else []
    ca_sp = risk_time_split.split_records_by_recency(ca_list, ("caPublishDate", "publishDate")) if ca_list else {}
    ca_total = max(_to_int(lp.get("caTotal")), len(ca_list))

    pat_m = extract_patent_metrics(pat_raw)

    probed = bool(lp or hearings_list or pat_m["available"])
    return {
        "probed": probed,
        "risk_score": "-",
        "hearings_tool_degraded": hearings_degraded,
        "case_reason_available": case_reason_available,
        "labor_dispute_samples": labor_dispute_samples,
        "hearing_samples": hearing_samples,
        "hearing_total": hearing_total,
        "hearing_current_12m": int(ch_dim.get("current") or 0),
        "hearing_historical": int(ch_dim.get("historical") or 0),
        "executed_count": max(_to_int(lp.get("enforcementTotal") or lp.get("executedCount")), int(enf_dim.get("total") or 0)),
        "executed_current_12m": int(enf_dim.get("current") or 0),
        "executed_historical": int(enf_dim.get("historical") or 0),
        "executed_latest_current": str(enf_dim.get("latest_current") or ""),
        "executed_latest_historical": str(enf_dim.get("latest_historical") or ""),
        "judgment_total": max(_to_int(lp.get("jdTotal")), int(jd_dim.get("total") or 0)),
        "judgment_current_12m": int(jd_dim.get("current") or 0),
        "judgment_historical": int(jd_dim.get("historical") or 0),
        "judgment_latest_current": str(jd_dim.get("latest_current") or ""),
        "court_annc_total": ca_total,
        "court_annc_current_12m": int(ca_sp.get("current_count") or 0),
        "court_annc_historical": int(ca_sp.get("historical_count") or 0),
        "dishonest_count": _to_int(lp.get("edTotal") or lp.get("dishonestCount")),
        "limit_high_count": _to_int(lp.get("limitedTotal") or lp.get("limitHighCount")),
        "patent_total": pat_m["patent_total"],
        "invention_grant_count": pat_m["invention_grant_count"],
        "invention_app_count": pat_m["invention_app_count"],
        "utility_model_count": pat_m["utility_model_count"],
        "design_count": pat_m["design_count"],
        "invention_grant_ratio_pct": pat_m["invention_grant_ratio_pct"],
        "patent_yearly_trend": pat_m["yearly_trend"],
        "risk_dual_track": dual,
    }
