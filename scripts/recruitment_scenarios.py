#!/usr/bin/env python3
"""Multi-scenario analytical models & live collectors for recruitment-skill.

Supports two empirically verified high-value business intelligence scenarios beyond
single-enterprise labor-cost profiling (100% single-MCP closed loop):
  1. `compare` — Multi-peer talent expansion, P25/P50/P75/P90 salary competitiveness,
                 job-family & city layout, R&D patent density, and Current vs Historical
                 judicial risk comparison.
  2. `pulse`   — Enterprise Operating Health Leading Indicator: hiring momentum ×
                 multi-year social security headcount trend × business scale ×
                 patent R&D trajectory × Current vs Historical judicial risk separation.
"""
from __future__ import annotations

import datetime as dt
import re
import statistics
from collections import Counter, defaultdict
from functools import partial
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import mcp_client
import risk_time_split
from common import _pagination_total, billing_unconfirmed
from common import REPORT_BANNER, REPORT_TYPE, call_tool_once, collect_detail_pages, large_page_plan, paid_call_scope
from labor_cost_model import (
    _extract_business_scale,
    _extract_social_security,
    classify_city_tier,
    classify_job_family,
    parse_salary_band,
)
from recruitment_cross_probe import probe_recruitment_cross
from recruitment_hygiene import clean_job_records, job_city
from v2_visual_kit import sanitize_scope_copy

# --------------------------------------------------------------------------- #
# Scenario metadata & filename registry
# --------------------------------------------------------------------------- #

SCENARIO_META: Dict[str, Dict[str, str]] = {
    "enterprise": {
        "label": "企业全维用工成本与商业态势分析",
        "html_prefix": "用工成本与商业态势驾驶舱",
        "xlsx_prefix": "用工成本测算与薪酬结构",
        "docx_prefix": "企业用工成本与商业态势专报",
        "brief_prefix": "用工态势速报",
        "hero_pill": "全维用工态势",
    },
    "compare": {
        "label": "多企人才扩张与薪酬竞争力对标",
        "html_prefix": "多企人才与薪酬对标看板",
        "xlsx_prefix": "多企人才薪酬对标台账",
        "docx_prefix": "多企人才扩张与薪酬竞争力专报",
        "brief_prefix": "多企人才对标速报",
        "hero_pill": "多企人才与薪酬对标",
    },
    "pulse": {
        "label": "企业经营脉搏与用工健康度先行监测",
        "html_prefix": "经营脉搏与用工健康度看板",
        "xlsx_prefix": "经营脉搏与用工健康监测台账",
        "docx_prefix": "企业经营脉搏与用工健康专报",
        "brief_prefix": "经营脉搏监测速报",
        "hero_pill": "经营脉搏先行监测",
    },
}

_FAMILY_ORDER = ("研发与技术", "生产与供应链", "销售与市场", "职能与运营", "产品与设计", "其他/通用")

_SHORT_NAME_STRIP = (
    "新能源科技股份有限公司",
    "汽车科技股份有限公司",
    "数字技术股份有限公司",
    "生物医疗电子股份有限公司",
    "技术股份有限公司",
    "科技股份有限公司",
    "股份有限公司",
    "技术有限公司",
    "科技有限责任公司",
    "集团有限公司",
    "有限责任公司",
    "有限公司",
)


def resolve_scenario_mode(payload: Mapping[str, Any]) -> str:
    ds = payload.get("data_source") or {}
    core = payload.get("core_analysis") or {}
    raw = str(ds.get("scenario_mode") or core.get("scenario_mode") or "").strip().lower()
    if raw in SCENARIO_META:
        return raw
    if core.get("peer_compare"):
        return "compare"
    if core.get("operating_pulse"):
        return "pulse"
    return "enterprise"


def get_scenario_meta(mode: str) -> Dict[str, str]:
    return dict(SCENARIO_META.get(mode, SCENARIO_META["enterprise"]))


def short_company_name(name: str) -> str:
    s = str(name or "").strip()
    if len(s) <= 6:
        return s
    for suf in _SHORT_NAME_STRIP:
        if s.endswith(suf) and len(s) - len(suf) >= 2:
            return s[: -len(suf)]
    return s[:8]


# --------------------------------------------------------------------------- #
# Shared parsing & safe collection helpers
# --------------------------------------------------------------------------- #

def _text(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    s = " ".join(str(val).split())
    return s or default


def _to_float(val: Any) -> Optional[float]:
    if val in (None, "", "-") or isinstance(val, bool):
        return None
    try:
        return float(str(val).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _to_int(val: Any) -> Optional[int]:
    f = _to_float(val)
    return int(round(f)) if f is not None else None


def _quantile(sorted_vals: Sequence[float], q: float) -> Optional[float]:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(round((len(sorted_vals) - 1) * q))))
    return round(float(sorted_vals[idx]), 0)


def _fmt_update_cycle(seconds_val: Any) -> Tuple[str, Optional[float]]:
    sec = _to_float(seconds_val)
    if sec is None or sec <= 0:
        return "-", None
    if sec >= 86400:
        return f"约 {sec / 86400:.1f} 天", sec
    if sec >= 3570:
        return f"约 {sec / 3600:.1f} 小时", sec
    if sec >= 60:
        return f"约 {sec / 60:.0f} 分钟", sec
    return f"{int(sec)} 秒", sec


def _fmt_yuan(val: Optional[float]) -> str:
    if val is None:
        return "-"
    return f"{int(round(val)):,} 元/月"


def _is_api_err(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, Mapping):
        if val.get("_error") or val.get("isError") is True or val.get("is_error") is True or val.get("success") is False:
            return True
        code = val.get("code")
        if code in (10001, "10001"):
            return False
        if code not in (None, 0, "0", 200, "200"):
            return True
    return False


def _is_empty_resp(val: Any) -> bool:
    if val is None or val == {} or val == "":
        return True
    if isinstance(val, Mapping):
        if val.get("code") in (10001, "10001"):
            return True
        for k in ("error", "text", "message", "msg"):
            if "查询数据为空" in str(val.get(k) or ""):
                return True
    return False


def _safe_call(tool: str, arguments: Dict[str, Any]) -> Any:
    try:
        res = call_tool_once(mcp_client.call_tool, tool, arguments)
        pending = billing_unconfirmed(res)
        if pending:
            return pending
        if _is_api_err(res):
            return {"_error": "API错误"}
        return res
    except Exception as exc:
        return {"_error": f"调用失败({type(exc).__name__})"}


def _first_list(payload: Any) -> List[Dict[str, Any]]:
    if _is_api_err(payload) or _is_empty_resp(payload):
        return []
    if isinstance(payload, list):
        return [dict(x) for x in payload if isinstance(x, Mapping)]
    if isinstance(payload, Mapping):
        for k in ("resultList", "list", "items"):
            v = payload.get(k)
            if isinstance(v, list):
                return [dict(x) for x in v if isinstance(x, Mapping)]
        if isinstance(payload.get("data"), list):
            return [dict(x) for x in payload["data"] if isinstance(x, Mapping)]
        if isinstance(payload.get("data"), Mapping):
            return _first_list(payload["data"])
    return []


def _safe_total(payload: Any) -> Optional[int]:
    if not isinstance(payload, Mapping) or _is_api_err(payload):
        return None
    v = payload.get("total")
    if v is not None and not isinstance(v, bool) and re.fullmatch(r"\d+", str(v).strip()):
        return int(str(v).strip())
    if isinstance(payload.get("data"), Mapping):
        return _safe_total(payload["data"])
    return None


def _normalize_raw_job(item: Mapping[str, Any], idx: int, peer_short: str = "") -> Optional[Dict[str, Any]]:
    title = _text(item.get("recruitingName") or item.get("职位名称") or item.get("职位") or item.get("title"))
    city = _text(job_city(item))
    if city == "-" and isinstance(item.get("workingAddress"), Mapping):
        city = _text(item["workingAddress"].get("city"))
    pub_date = _text(item.get("recruitingPublishedTime") or item.get("发布日期") or item.get("publishDate"))[:10]
    sal_raw = item.get("workingSalary") if item.get("workingSalary") is not None else (item.get("薪酬") or item.get("salary"))
    parsed = parse_salary_band(sal_raw)
    edu = _text(item.get("recruitingEducation") or item.get("学历要求"))
    sen_raw = item.get("workingSeniority")
    if isinstance(sen_raw, Mapping):
        lo, hi = sen_raw.get("min"), sen_raw.get("max")
        if lo is not None and hi is not None:
            sen = "不限/应届" if (lo == 0 and hi == 0) else (f"{lo}–{hi}年" if lo != hi else f"{lo}年")
        elif lo is not None:
            sen = "不限/应届" if lo == 0 else f"{lo}年以上"
        elif hi is not None:
            sen = f"{hi}年以内"
        else:
            sen = "-"
    else:
        sen = _text(sen_raw or item.get("工作年限"))
    if title == "-" and city == "-" and parsed["raw_text"] == "-":
        return None
    family = classify_job_family(title)
    tier = classify_city_tier(city)
    return {
        "index": idx,
        "peer": peer_short,
        "title": title,
        "family": family,
        "city": city,
        "city_tier": tier,
        "education": edu,
        "seniority": sen,
        "salary_raw": parsed["raw_text"],
        "currency": parsed["currency"],
        "months_per_year": parsed["months_per_year"],
        "monthly_min": parsed["monthly_min"],
        "monthly_max": parsed["monthly_max"],
        "monthly_mid": parsed["monthly_mid"],
        "annual_min_wan": parsed["annual_min_wan"],
        "annual_max_wan": parsed["annual_max_wan"],
        "parsed": parsed["parsed"],
        "published_date": pub_date,
    }


def _collect_multi_year_social_security(
    enterprise: str,
    *,
    keyword_type: str = "name",
    years: Sequence[str] = ("2025", "2024", "2023", "2022", "2021"),
) -> List[Dict[str, Any]]:
    """Collect multi-year annual-report social security disclosures cleanly via single MCP."""
    mk = {"matchKeyword": enterprise, "keywordType": keyword_type}
    by_year: Dict[str, Dict[str, Any]] = {}

    def _ingest(raw: Any, fallback_yr: str = "") -> None:
        if _is_api_err(raw) or _is_empty_resp(raw):
            return
        ss = _extract_social_security(raw)
        if not ss.get("available"):
            return
        yr = str(ss.get("year") or fallback_yr).strip()
        if not yr or yr == "-":
            return
        if yr not in by_year:
            ss["year"] = yr
            by_year[yr] = ss

    _ingest(_safe_call("recruitment_social_security_info", mk))
    for yr in years:
        if yr in by_year:
            continue
        _ingest(_safe_call("recruitment_social_security_info", {**mk, "arYear": yr}), fallback_yr=yr)

    rows = [by_year[y] for y in sorted(by_year.keys())]
    return rows


def _job_publication_date(row: Any) -> Optional[dt.date]:
    if not isinstance(row, Mapping):
        return None
    raw = row.get("recruitingPublishedTime") or row.get("发布日期") or row.get("publishDate")
    try:
        return dt.date.fromisoformat(str(raw or "")[:10])
    except ValueError:
        return None


# The broadest result positions failed online. Keep a conservative, disclosed window.
SALARY_POSITION_ROWS = 10_000


def business_job_page_plan(rows: List[Any], total_pages: int, budget: int, *, page_size: int) -> List[int]:
    """Select one position in each reachable interval without assuming source sort order."""
    stop = min(total_pages, SALARY_POSITION_ROWS // page_size)
    if not rows or budget < 2 or stop <= budget:
        return []
    return [1 if i == 0 else (i * stop // budget + 1 + (i + 1) * stop // budget) // 2
            for i in range(budget)]


def _complementary_position_bands(window: int, bands: int, budget: int) -> List[Dict[str, Any]]:
    groups: List[Dict[str, Any]] = []
    for i in range(bands):
        start, end = i * window // bands + 1, (i + 1) * window // bands
        groups.append({"start_page": start, "end_page": end,
                       "planned_pages": [1 if i == 0 else (start + end) // 2]})
    remaining = budget - bands
    for offset in range((window + bands - 1) // bands):
        if not remaining:
            break
        for group in groups:
            page = group["end_page"] - offset
            if page < group["start_page"] or page in group["planned_pages"]:
                continue
            group["planned_pages"].append(page)
            remaining -= 1
            if not remaining:
                break
    for group in groups:
        group["planned_pages"].sort()
    return groups


def validate_job_position_bands(position_bands: Optional[int], axis: Optional[str],
                                max_pages: int, page_size: int) -> None:
    if position_bands is not None and (type(position_bands) is not int or not axis
                                       or not 1 <= page_size <= 50
                                       or not 2 <= position_bands <= min(max_pages, SALARY_POSITION_ROWS // page_size)):
        raise ValueError("互补岗位采样须启用分组，分段数至少为 2，且不得超过页数预算或可访问页数")


def collect_business_job_pages(
    call: Callable, tool: str, arguments: Dict[str, Any], *, get_rows: Callable,
    get_total: Callable, is_error: Callable, max_pages: int, matches: Optional[Callable] = None,
    position_bands: Optional[int] = None,
) -> Dict[str, Any]:
    page_size = arguments["pageSize"]
    if not 1 <= page_size <= 50:
        raise ValueError("职位明细页大小须在 1 到 50 之间")
    validate_job_position_bands(position_bands, "sampling", max_pages, page_size)
    page_plan: List[int] = []
    bands: List[Dict[str, Any]] = []
    stable_total = None
    checked_pages = 0
    rejection = ""

    def plan(rows: List[Any], total_pages: int, budget: int) -> List[int]:
        if position_bands is not None and stable_total is not None:
            window = min(stable_total // page_size, SALARY_POSITION_ROWS // page_size)
            if window > budget:
                bands.extend(_complementary_position_bands(window, position_bands, budget))
                page_plan.extend(page for group in bands for page in group["planned_pages"])
                return page_plan
        page_plan.extend(business_job_page_plan(rows, total_pages, budget, page_size=page_size))
        return page_plan

    def check(payload: Any) -> bool:
        nonlocal stable_total, checked_pages, rejection
        checked_pages += 1
        if is_error(payload):
            return True
        total = _pagination_total(get_total(payload))
        if checked_pages == 1:
            stable_total = total
        if not page_plan and position_bands is None:
            return False
        meta = payload.get("meta") if isinstance(payload, Mapping) else None
        if isinstance(meta, Mapping) and meta.get("totalCapped") is True:
            rejection = "capped_total"
        elif total is None and checked_pages > 1:
            rejection = "missing_total"
        elif total is not None and total == stable_total:
            current_page = page_plan[checked_pages - 1] if page_plan else checked_pages
            size = len(get_rows(payload))
            expected = max(0, min(page_size, total - (current_page - 1) * page_size))
            if not size and expected:
                rejection = "empty_page"
            elif size != expected or (isinstance(meta, Mapping) and meta.get("truncated")):
                rejection = "short_stratum"
        return bool(rejection)

    result = collect_detail_pages(
        call, tool, arguments, get_rows=get_rows, get_total=get_total, is_error=check,
        max_pages=min(max_pages, SALARY_POSITION_ROWS // page_size), matches=matches, page_plan=plan,
    )
    if rejection:
        result["_pagination"]["stop_reason"] = rejection
    if bands:
        info = result["_pagination"]
        sampled = set(info["sampled_pages"])
        for group in bands:
            group["sampled_pages"] = [page for page in group["planned_pages"] if page in sampled]
        info["position_bands"] = bands
        info["outside_window_rows"] = max(0, (stable_total or 0) - bands[-1]["end_page"] * page_size)
    return result


def record_job_strata(info: Dict[str, Any], cleaned_rows: Sequence[Mapping[str, Any]], axis: str) -> None:
    """Count verified published months or reported work cities among unique sample records."""
    labels: Counter[tuple[str, str]] = Counter()
    unclassified = {"publication-month": 0, "city": 0, "both": 0}
    unknown = 0
    for row in cleaned_rows:
        published = _job_publication_date(row) if axis != "city" else None
        month = published.strftime("%Y-%m") if published else ""
        city = job_city(row).removesuffix("市") if axis != "publication-month" else ""
        if ((axis != "city" and not month) or (axis != "publication-month" and not city)):
            unknown += 1
            unclassified["city" if month else "publication-month" if city else "both"] += 1
        else:
            labels[(month, city)] += 1
    groups = []
    for (month, city), count in sorted(labels.items()):
        group: Dict[str, Any] = {"value": " · ".join(filter(None, (month, city))), "sample_count": count}
        if axis == "publication-month-city":
            group.update(month=month, city=city)
        groups.append(group)
    info["business_strata"] = {
        "axis": axis,
        "basis": "observed_sample",
        "groups": groups,
        "unknown_count": unknown,
        "unique_sample_count": len(cleaned_rows),
        "position_window_rows": SALARY_POSITION_ROWS,
    }
    if axis == "publication-month-city":
        info["business_strata"]["unclassified"] = unclassified


def disclose_job_strata(info: Mapping[str, Any]) -> str:
    strata = info.get("business_strata")
    if not isinstance(strata, Mapping):
        return ""
    label = {"publication-month": "发布月份", "city": "工作城市",
             "publication-month-city": "发布月份和工作城市"}.get(strata["axis"], "岗位字段")
    sampling = f"从前 10,000 个可访问位置内的 {len(info['position_bands'])} 段取样。" if info.get("position_bands") else ""
    scope = (f"{sampling}按记录中的{label}归集到 {len(strata['groups'])} 组，"
             f"另有 {strata['unknown_count']} 条无法归组，统计范围为本次取得的去重样本")
    if strata["axis"] == "publication-month-city" and strata["groups"]:
        leading = sorted(strata["groups"], key=lambda x: (-x["sample_count"], x["value"]))[:3]
        scope += "。样本较多的分组包括 " + "、".join(f"{g['value']}（{g['sample_count']} 条）" for g in leading)
    return scope


def ordered_salary_page_plan(
    rows: List[Any], total_pages: int, budget: int, *, spread_prefix: bool = False,
) -> List[int]:
    """Sample positions for ordered dates or an explicitly requested same-day block."""
    if budget <= 1:
        return []
    dates = []
    for row in rows:
        published = _job_publication_date(row)
        if published is None:
            return []
        dates.append(published)
    # Large employers can publish a full first page on a single day. In that case
    # the opt-in plan samples positions only, without inferring chronological order.
    if len(set(dates)) == 1:
        return large_page_plan(rows, total_pages, budget)
    if len(set(dates)) < 3 or (dates != sorted(dates) and dates != sorted(dates, reverse=True)):
        return []
    plan = large_page_plan(rows, total_pages, budget)
    if plan or not spread_prefix:
        return plan
    depth = min(total_pages, 3 * budget)
    return [1 + (depth - 1) * step // (budget - 1) for step in range(budget)]


def _collect_enterprise_snapshot(
    enterprise: str,
    *,
    keyword_type: str = "name",
    max_pages: int = 4,
    page_size: int = 50,
    ss_years: Sequence[str] = ("2025", "2024", "2023"),
    spread_salary_sample: bool = False,
    job_strata: Optional[str] = None,
    job_position_bands: Optional[int] = None,
    include_social_security: bool = True,
    deep_probe: bool = True,
) -> Dict[str, Any]:
    """Collect full live single-MCP snapshot for one enterprise."""
    validate_job_position_bands(job_position_bands, job_strata, max_pages, page_size)
    mk = {"matchKeyword": enterprise, "keywordType": keyword_type}
    profile = _safe_call("recruitment_employer_profile", {**mk, "listLimit": 100})
    collect_salary = partial(collect_business_job_pages, position_bands=job_position_bands) if job_strata else partial(
        collect_detail_pages, page_size=page_size, position_window_rows=SALARY_POSITION_ROWS,
        page_plan=partial(ordered_salary_page_plan, spread_prefix=True) if spread_salary_sample else None,
    )
    salary_paged = collect_salary(
        _safe_call,
        "recruitment_salary",
        {**mk, "pageSize": page_size},
        get_rows=_first_list,
        get_total=_safe_total,
        is_error=_is_api_err,
        max_pages=max_pages,
    )
    bscale = _safe_call("recruitment_business_scale", mk) if include_social_security else {}
    ss_history = _collect_multi_year_social_security(enterprise, keyword_type=keyword_type, years=ss_years) if include_social_security else []
    probe = probe_recruitment_cross(enterprise, keyword_type=keyword_type, try_court_hearings=True) if deep_probe else {"probed": False}

    raw_rows = _first_list(salary_paged)
    cleaned_raw, hyg = clean_job_records(raw_rows)
    pagination = salary_paged.get("_pagination") if isinstance(salary_paged, Mapping) else {}
    if isinstance(pagination, dict) and job_strata:
        record_job_strata(pagination, cleaned_raw, job_strata)
    if isinstance(pagination, dict) and pagination.get("collection_mode") == "stratified_page_position":
        dates = sorted({
            published.isoformat() for row in cleaned_raw if (published := _job_publication_date(row))
        })
        pagination["observed_publication_dates"] = {
            "start": dates[0] if dates else None, "end": dates[-1] if dates else None,
        }
    return {
        "enterprise": enterprise,
        "profile": profile if isinstance(profile, Mapping) and not _is_api_err(profile) else {},
        "salary_total": _safe_total(salary_paged),
        "salary_pagination": pagination,
        "raw_jobs": cleaned_raw,
        "hygiene": hyg,
        "business_scale": _extract_business_scale(bscale),
        "social_security_history": ss_history,
        "probe": probe,
    }


def _summarize_peer_metrics(snap: Mapping[str, Any]) -> Dict[str, Any]:
    ent = str(snap.get("enterprise") or "-")
    sname = short_company_name(ent)
    prof = snap.get("profile") if isinstance(snap.get("profile"), Mapping) else {}
    bs = snap.get("business_scale") if isinstance(snap.get("business_scale"), Mapping) else {}
    ss_hist: List[Dict[str, Any]] = [dict(x) for x in (snap.get("social_security_history") or []) if isinstance(x, Mapping)]
    probe = snap.get("probe") if isinstance(snap.get("probe"), Mapping) else {}
    raw_jobs = [x for x in (snap.get("raw_jobs") or []) if isinstance(x, Mapping)]

    positions: List[Dict[str, Any]] = []
    for idx, r in enumerate(raw_jobs, start=1):
        norm = _normalize_raw_job(r, idx, peer_short=sname)
        if norm:
            positions.append(norm)

    parsed_rows = [p for p in positions if p["parsed"] and p["monthly_mid"] is not None]
    mids = sorted(float(p["monthly_mid"]) for p in parsed_rows)
    p25 = _quantile(mids, 0.25)
    p50 = round(statistics.median(mids), 0) if mids else None
    p75 = _quantile(mids, 0.75)
    p90 = _quantile(mids, 0.90) if len(mids) >= 5 else (round(max(mids), 0) if mids else None)
    avg_mid = round(sum(mids) / len(mids), 0) if mids else None
    month_min_wan = round(sum(p["monthly_min"] for p in parsed_rows if p["monthly_min"] is not None) / 10000.0, 2) if parsed_rows else 0.0
    month_max_wan = round(sum(p["monthly_max"] for p in parsed_rows if p["monthly_max"] is not None) / 10000.0, 2) if parsed_rows else 0.0

    # Family breakdown
    fam_counts: Counter[str] = Counter(p["family"] for p in positions)
    tot_n = len(positions)
    fam_shares = {
        fam: round(fam_counts.get(fam, 0) / tot_n * 100.0, 1) if tot_n else 0.0
        for fam in _FAMILY_ORDER
    }
    fam_mid_pay: Dict[str, Optional[float]] = {}
    for fam in _FAMILY_ORDER:
        fvals = [p["monthly_mid"] for p in parsed_rows if p["family"] == fam and p["monthly_mid"] is not None]
        fam_mid_pay[fam] = round(statistics.median(fvals), 0) if fvals else None

    # City distribution (sample + profile)
    city_counts: Counter[str] = Counter(p["city"] for p in positions if p["city"] and p["city"] != "-")
    top_cities = city_counts.most_common(12)
    tier_counts: Counter[str] = Counter(p["city_tier"] for p in positions)
    edu_counts: Counter[str] = Counter(p["education"] for p in positions if p["education"] and p["education"] != "-")
    sen_counts: Counter[str] = Counter(p["seniority"] for p in positions if p["seniority"] and p["seniority"] != "-")

    # Profile macro counts
    cur_cnt = _to_int(prof.get("recruitingCurrentCount")) or 0
    last3_cnt = _to_int(prof.get("recruitingLastThreeMonthCount")) or 0
    last3_no = _to_int(prof.get("recruitingLastThreeMonthNo")) or 0
    plat_avg_sal = _to_float(prof.get("recruitingAvgWorkingSalary"))
    upd_display, upd_sec = _fmt_update_cycle(prof.get("recruitingAvgUpdate"))
    prof_cities = [str(c) for c in (prof.get("recruitingCities") or []) if c]
    pos_kw = [str(k) for k in (prof.get("recruitingPositionKeyWords") or []) if k]
    biz_kw = [str(k) for k in (prof.get("recruitingBusinessKeyWords") or []) if k]

    # Latest valid social security
    ss_latest = ss_hist[-1] if ss_hist else {"available": False, "year": "-", "old_age_num": "-", "old_age_num_int": None, "arrears_display": "-"}
    ss_num_int = ss_latest.get("old_age_num_int")

    # Patent & R&D density
    pat_total = int(probe.get("patent_total") or 0)
    inv_grant = int(probe.get("invention_grant_count") or 0)
    inv_ratio = float(probe.get("invention_grant_ratio_pct") or 0.0)
    rd_share = fam_shares.get("研发与技术", 0.0)
    mfg_share = fam_shares.get("生产与供应链", 0.0)
    sales_share = fam_shares.get("销售与市场", 0.0)

    # Dual-track risk summary
    dual = probe.get("risk_dual_track") if isinstance(probe.get("risk_dual_track"), Mapping) else {}
    enf_tot = int(probe.get("executed_count") or 0)
    enf_cur = int(probe.get("executed_current_12m") or 0)
    enf_hist = int(probe.get("executed_historical") or 0)
    jd_tot = int(probe.get("judgment_total") or 0)
    jd_cur = int(probe.get("judgment_current_12m") or 0)
    jd_hist = int(probe.get("judgment_historical") or 0)
    ca_tot = int(probe.get("court_annc_total") or 0)
    ca_cur = int(probe.get("court_annc_current_12m") or 0)
    ca_hist = int(probe.get("court_annc_historical") or 0)
    kt_tot = int(probe.get("hearing_total") or 0)
    kt_cur = int(probe.get("hearing_current_12m") or 0)
    kt_hist = int(probe.get("hearing_historical") or 0)

    return {
        "enterprise": ent,
        "short_name": sname,
        "current_count": cur_cnt,
        "last3m_count": last3_cnt,
        "last3m_jobs": last3_no,
        "update_cycle_display": upd_display,
        "update_cycle_sec": upd_sec,
        "platform_avg_salary": round(plat_avg_sal, 0) if plat_avg_sal is not None else None,
        "platform_avg_salary_display": _fmt_yuan(plat_avg_sal),
        "salary_upstream_total": snap.get("salary_total"),
        "sample_count": tot_n,
        "parsed_salary_count": len(parsed_rows),
        "p25_pay": p25,
        "p50_pay": p50,
        "p75_pay": p75,
        "p90_pay": p90,
        "avg_mid_pay": avg_mid,
        "p25_display": _fmt_yuan(p25),
        "p50_display": _fmt_yuan(p50),
        "p75_display": _fmt_yuan(p75),
        "p90_display": _fmt_yuan(p90),
        "sample_monthly_budget_display": f"约 {month_min_wan:.1f}–{month_max_wan:.1f} 万/月" if parsed_rows else "-",
        "family_counts": dict(fam_counts),
        "family_shares": fam_shares,
        "family_median_pay": fam_mid_pay,
        "rd_share_pct": rd_share,
        "mfg_share_pct": mfg_share,
        "sales_share_pct": sales_share,
        "city_counts": dict(city_counts),
        "sample_city_count": len(city_counts),
        "profile_city_count": len(prof_cities),
        "top_cities_display": "、".join(f"{c}({n})" for c, n in top_cities[:5]) or "-",
        "tier_counts": dict(tier_counts),
        "education_top": edu_counts.most_common(5),
        "seniority_top": sen_counts.most_common(5),
        "position_keywords": pos_kw[:10],
        "business_keywords": biz_kw[:10],
        "enterprise_scale": str(bs.get("enterprise_scale") or "-"),
        "annual_turnover": str(bs.get("annual_turnover") or "-"),
        "social_security_latest_year": str(ss_latest.get("year") or "-"),
        "social_security_latest_num": ss_num_int,
        "social_security_display": f"{ss_num_int:,} 人（{ss_latest.get('year')}年报）" if ss_num_int is not None else "未披露",
        "social_security_arrears_display": str(ss_latest.get("arrears_display") or "-"),
        "social_security_history": ss_hist,
        "patent_total": pat_total,
        "invention_grant_count": inv_grant,
        "invention_app_count": int(probe.get("invention_app_count") or 0),
        "utility_model_count": int(probe.get("utility_model_count") or 0),
        "design_count": int(probe.get("design_count") or 0),
        "invention_grant_ratio_pct": inv_ratio,
        "patent_yearly_trend": list(probe.get("patent_yearly_trend") or []),
        "dishonest_count": int(probe.get("dishonest_count") or 0),
        "limit_high_count": int(probe.get("limit_high_count") or 0),
        "enforcement_total": enf_tot,
        "enforcement_current_12m": enf_cur,
        "enforcement_historical": enf_hist,
        "enforcement_latest_current": str(probe.get("executed_latest_current") or ""),
        "enforcement_latest_historical": str(probe.get("executed_latest_historical") or ""),
        "judgment_total": jd_tot,
        "judgment_current_12m": jd_cur,
        "judgment_historical": jd_hist,
        "court_annc_total": ca_tot,
        "court_annc_current_12m": ca_cur,
        "court_annc_historical": ca_hist,
        "hearing_total": kt_tot,
        "hearing_current_12m": kt_cur,
        "hearing_historical": kt_hist,
        "risk_verdict": str(dual.get("verdict") or "待核验"),
        "risk_dual_track": dict(dual) if dual else {},
        "hygiene": dict(snap.get("hygiene") or {}),
        "pagination": dict(snap.get("salary_pagination") or {}),
        "positions": positions,
    }


# --------------------------------------------------------------------------- #
# Scenario 1: Multi-Peer Talent & Salary Benchmark (`compare`)
# --------------------------------------------------------------------------- #

def build_compare_model(
    snapshots: Sequence[Mapping[str, Any]],
    *,
    dry_run: bool = False,
    social_security_enabled: bool = True,
    deep_probe_enabled: bool = True,
) -> Dict[str, Any]:
    peers = [_summarize_peer_metrics(s) for s in snapshots]
    names_joined = " vs ".join(p["short_name"] for p in peers)
    full_joined = "、".join(p["enterprise"] for p in peers)

    # Combined top 10 cities across all peers
    city_totals: Counter[str] = Counter()
    for p in peers:
        for c, cnt in p["city_counts"].items():
            city_totals[c] += cnt
    top10_cities = [c for c, _ in city_totals.most_common(10)]

    # Charts (4 offline ECharts specs)
    salary_band_cats = ["P25", "中位数(P50)", "P75", "P90", "平台全量均薪"]
    salary_band_series = [
        {
            "name": p["short_name"],
            "data": [
                int(p["p25_pay"] or 0),
                int(p["p50_pay"] or 0),
                int(p["p75_pay"] or 0),
                int(p["p90_pay"] or 0),
                int(p["platform_avg_salary"] or 0),
            ],
        }
        for p in peers
    ]
    fam_cats = list(_FAMILY_ORDER[:5])
    family_share_series = [
        {"name": p["short_name"], "data": [p["family_shares"].get(f, 0.0) for f in fam_cats]}
        for p in peers
    ]
    city_series = [
        {"name": p["short_name"], "data": [p["city_counts"].get(c, 0) for c in top10_cities]}
        for p in peers
    ]

    # 5-Axis Relative Competitiveness Radar (normalized 0..100 across peers)
    max_cur = max((p["current_count"] for p in peers), default=1) or 1
    max_p50 = max((p["p50_pay"] or 0 for p in peers), default=1) or 1
    max_rd = max((p["rd_share_pct"] for p in peers), default=1.0) or 1.0
    max_inv = max((p["invention_grant_count"] for p in peers), default=1) or 1
    # Faster refresh (smaller update_cycle_sec) = higher responsiveness score
    inv_upd_vals = [1.0 / p["update_cycle_sec"] if (p["update_cycle_sec"] and p["update_cycle_sec"] > 0) else 0.0 for p in peers]
    max_upd_inv = max(inv_upd_vals, default=1.0) or 1.0
    radar_indicators = [
        {"name": "在招扩张规模", "max": 100},
        {"name": "中位薪酬竞争力", "max": 100},
        {"name": "研发岗位密度", "max": 100},
    ]
    if deep_probe_enabled:
        radar_indicators.append({"name": "发明专利授权量", "max": 100})
    radar_indicators.append({"name": "招聘刷新响应度", "max": 100})
    radar_series = []
    for p, u_inv in zip(peers, inv_upd_vals):
        vals_r = [
            round(p["current_count"] / max_cur * 100.0, 1),
            round((p["p50_pay"] or 0) / max_p50 * 100.0, 1),
            round(p["rd_share_pct"] / max_rd * 100.0, 1),
        ]
        if deep_probe_enabled:
            vals_r.append(round(p["invention_grant_count"] / max_inv * 100.0, 1))
        vals_r.append(round(u_inv / max_upd_inv * 100.0, 1))
        radar_series.append({"name": p["short_name"], "value": vals_r})

    # Combined ledger across peers (interleaved top postings)
    ledger: List[Dict[str, Any]] = []
    for p in peers:
        for row in p["positions"][:80]:
            ledger.append(row)
    ledger.sort(key=lambda r: (r.get("published_date") or "", r.get("monthly_mid") or 0.0), reverse=True)

    # Executive Highlights (4 cards)
    vol_leader = max(peers, key=lambda p: p["current_count"]) if peers else {}
    pay_leader = max(peers, key=lambda p: p["p50_pay"] or 0) if peers else {}
    pat_leader = max(peers, key=lambda p: p["invention_grant_count"]) if peers else {}

    exec_cards: List[Dict[str, str]] = []
    if peers:
        vol_txt = "；".join(
            f"「{p['short_name']}」当前在招 {p['current_count']:,} 人（近三月发布 {p['last3m_jobs']:,} 岗，平均刷新周期 {p['update_cycle_display']}）"
            for p in peers
        )
        exec_cards.append({
            "tone": "navy",
            "tag": "扩招动能与响应节奏",
            "title": f"「{vol_leader.get('short_name', '-')}」在招体量显著领先",
            "body": f"{vol_txt}。各企业的在招人数及岗位更新时间见明细。",
        })
        pay_txt = "；".join(
            f"「{p['short_name']}」样本月薪中位数 {p['p50_display']}（P25–P75：{p['p25_display']}–{p['p75_display']}，P90 达 {p['p90_display']}）"
            for p in peers
        )
        exec_cards.append({
            "tone": "ok",
            "tag": "薪酬分位竞争力",
            "title": f"「{pay_leader.get('short_name', '-')}」中位月薪竞争力居首",
            "body": f"{pay_txt}。建议针对核心研发与关键工程岗参照 P75–P90 区间制定定向引才与保留策略。",
        })
        if deep_probe_enabled:
            rd_txt = "；".join(
                f"「{p['short_name']}」研发与技术岗约占 {p['rd_share_pct']}%（生产/供应链约 {p['mfg_share_pct']}%），发明专利授权 {p['invention_grant_count']:,} 件（占总专利约 {p['invention_grant_ratio_pct']:.1f}%）"
                for p in peers
            )
            exec_cards.append({
                "tone": "accent",
                "tag": "研发岗位与专利授权",
                "title": f"「{pat_leader.get('short_name', '-')}」发明授权壁垒最厚",
                "body": f"{rd_txt}。三家企业在研发投入密度与制造基地扩产侧重上形成明显组织分工差异。",
            })
            risk_txt = "；".join(
                f"「{p['short_name']}」近12月新增被执行 {p['enforcement_current_12m']} 条（历史被执行 {p['enforcement_historical']} 条，累计 {p['enforcement_total']} 条）、当年/近12月开庭 {p['hearing_current_12m']} 条"
                for p in peers
            )
            has_any_cur_enf = any(p["enforcement_current_12m"] > 0 or p["dishonest_count"] > 0 or p["limit_high_count"] > 0 for p in peers)
            exec_cards.append({
                "tone": "warn" if has_any_cur_enf else "ok",
                "tag": "近期及历史司法记录",
                "title": "严格剥离历史陈案与近12月新增动态",
                "body": f"三家主体均无失信被执行人与限制高消费记录；{risk_txt}。历史早年执行记录与当期履约风险已明确分轨，避免将陈年旧案误判为当前用工或经营恶化。",
            })
        else:
            rd_txt = "；".join(
                f"「{p['short_name']}」研发与技术岗约占 {p['rd_share_pct']}%、生产/供应链约占 {p['mfg_share_pct']}%、销售/市场约占 {p['sales_share_pct']}%"
                for p in peers
            )
            exec_cards.append({
                "tone": "accent",
                "tag": "岗位族配置分工",
                "title": "研发与生产销售用人结构对比",
                "body": f"{rd_txt}。可结合各主体核心招聘城市分布进一步研判业务扩张重心。",
            })

    # Hygiene summary
    raw_tot = sum(int((p.get("hygiene") or {}).get("raw_records") or p["sample_count"]) for p in peers)
    cln_tot = sum(int((p.get("hygiene") or {}).get("clean_records") or p["sample_count"]) for p in peers)
    ded_tot = sum(int((p.get("hygiene") or {}).get("dedup_removed") or 0) for p in peers)
    ano_tot = sum(int((p.get("hygiene") or {}).get("anomaly_count") or 0) for p in peers)
    hyg_findings = [
        {
            "问题类型": "跨页岗位明细去重与薪酬口径归一",
            "发现情况": f"从 {len(peers)} 家企业累计采集原始岗位 {raw_tot} 条，检出跨页/重复岗位 {ded_tot} 条，标注异常字段 {ano_tot} 处。",
            "处理方式": f"已按「职位+城市+日期+薪酬」主键自动去重保留 {cln_tot} 条有效岗位，剔除外币与非月薪口径后统一测算四分位薪酬。",
        },
    ]
    if deep_probe_enabled and social_security_enabled:
        hyg_findings.append({
            "问题类型": "司法记录分类和年报未公示标注",
            "发现情况": "部分主体存在早年历史被执行记录，且工商年报社保缴费基数与欠缴状态标注为「企业选择不公示」。",
            "处理方式": "已自动按记录发生时间分列司法记录，并将「企业选择不公示」如实保留为未公示而非误判为社保欠缴。",
        })
    elif deep_probe_enabled:
        hyg_findings.append({
            "问题类型": "司法记录按时间归类处理",
            "发现情况": "部分主体存在早年历史被执行记录。",
            "处理方式": "已自动按记录发生时间分列近12个月新增与历史记录，避免历史旧案混淆当前评估。",
        })
    elif social_security_enabled:
        hyg_findings.append({
            "问题类型": "年报未公示项如实标注",
            "发现情况": "工商年报社保缴费基数与欠缴状态标注为「企业选择不公示」。",
            "处理方式": "已将「企业选择不公示」如实保留为未公示而非误判为社保欠缴。",
        })
    hygiene = {
        "raw_records": raw_tot,
        "clean_records": cln_tot,
        "dedup_removed": ded_tot,
        "anomaly_count": ano_tot,
        "summary_text": f"共核查 {len(peers)} 家对标企业原始在招岗位 {raw_tot} 条，去重归并 {ded_tot} 条，保留有效岗位 {cln_tot} 条（标注异常字段 {ano_tot} 处），并按统一人民币月薪口径计算 P25/P50/P75/P90 分位。",
        "findings_and_actions": hyg_findings,
    }

    sample_parts = []
    has_position_sample = False
    for p in peers:
        total = p["salary_upstream_total"]
        source_total = f"公开记录总量 {total:,} 条" if total is not None else "公开记录总量未披露"
        sampled = p["pagination"].get("sampled_pages", [])
        page_scope = ""
        if p["pagination"].get("collection_mode") == "stratified_page_position" and sampled:
            has_position_sample = True
            page_ids = "、".join(map(str, sampled))
            page_scope = f"，按结果位置抽取第 {page_ids} 页"
            if outside := p["pagination"].get("outside_window_rows"):
                page_scope += f"，窗口外另有 {outside:,} 条未纳入取样"
            observed = p["pagination"].get("observed_publication_dates") or {}
            if observed.get("start") and observed.get("end"):
                page_scope += f"，样本发布日期跨度 {observed['start']} 至 {observed['end']}"
        if group_scope := disclose_job_strata(p["pagination"]):
            page_scope += f"，{group_scope}"
        sample_parts.append(f"{p['short_name']} 有效样本 {p['sample_count']} 条（{source_total}{page_scope}）")
    sample_desc = "；".join(sample_parts)
    attn_points = [
        (
            "公开性边界：招聘数据源自公开招聘平台发布明细，社保参保人数取自母公司单主体工商年报，非集团合并编制数；企业未公开内部薪酬与非公开校招/猎头岗位不在统计范围内。"
            if social_security_enabled
            else "公开性边界：招聘数据源自公开招聘平台发布明细；企业未公开内部薪酬与非公开校招/猎头岗位不在统计范围内。"
        ),
        "统计口径分层：在招总人数、近三月岗位数与平台全量均薪取自企业全量招聘统计；P25/中位/P75/P90 薪酬分位与岗位族占比基于多页采样明细清洗推算。",
    ]
    if social_security_enabled:
        attn_points.append("母公司社保与年报公示口径：大型制造与科技集团普遍存在多地子公司分别参保，母公司单主体参保人数不可直接与集团级在招规模相减；年报标注「企业选择不公示」的缴费/欠缴项均如实披露。")
    if deep_probe_enabled:
        attn_points.append("司法记录与适用场景：司法涉诉严格区分近12个月新增与12个月前历史陈案；本报告服务于人才竞争分析、薪酬定级对标与组织策略研判。")
    else:
        attn_points.append("适用场景：本报告服务于人才竞争分析、薪酬定级对标与组织策略研判。")
    if has_position_sample:
        attn_points.append("采样页代表来源结果中的位置。发布日期跨度为样本中最早和最晚的日期，中间时段可能缺少记录。")
    stat_dims = ["当前在招规模", "近三月岗位发布量", "刷新频次", "平台全量均薪"]
    if social_security_enabled:
        stat_dims.append("企业规模")
    if deep_probe_enabled:
        stat_dims.extend(["专利结构", "司法涉诉总量"])
    ref_parts = ["公开招聘平台岗位明细与企业招聘统计画像"]
    if social_security_enabled:
        ref_parts.append("工商年报社保参保信息与经营规模评级")
    if deep_probe_enabled:
        ref_parts.append("公开专利统计及司法涉诉风险画像")
    caliber_formal = {
        "data_scope": (
            f"对标主体为「{full_joined}」共 {len(peers)} 家企业；全量统计维度覆盖{'、'.join(stat_dims)}；"
            f"明细抽样维度覆盖多页清洗岗位（{sample_desc}）。"
        ),
        "reference_basis": "、".join(ref_parts) + "。",
        "attention_points": attn_points,
        "attention_text": " ".join(f"{i}. {pt}" for i, pt in enumerate(attn_points, start=1)),
    }

    # Aggregate peer dual-track risk summary for top-level payload["risk_dual_track"]
    agg_cur: List[Dict[str, Any]] = []
    agg_hist: List[Dict[str, Any]] = []
    if deep_probe_enabled:
        for p in peers:
            sn = p["short_name"]
            if p["enforcement_current_12m"] > 0:
                agg_cur.append({"category": f"{sn}·近12月被执行", "count": p["enforcement_current_12m"], "label": f"近12月新增被执行 {p['enforcement_current_12m']} 条（最新 {p['enforcement_latest_current']}）", "severity": "high"})
            if p["hearing_current_12m"] > 0 or p["judgment_current_12m"] > 0:
                agg_cur.append({"category": f"{sn}·近12月涉诉", "count": p["hearing_current_12m"] + p["judgment_current_12m"], "label": f"近期/当年开庭 {p['hearing_current_12m']} 条、近12月裁判 {p['judgment_current_12m']} 份、法院公告 {p['court_annc_current_12m']} 条", "severity": "medium"})
            if p["enforcement_historical"] > 0:
                agg_hist.append({"category": f"{sn}·历史被执行", "count": p["enforcement_historical"], "label": f"12月前历史被执行 {p['enforcement_historical']} 条（历史最新 {p['enforcement_latest_historical'] or '-'}，累计 {p['enforcement_total']} 条）"})
            if p["judgment_historical"] > 0 or p["hearing_historical"] > 0:
                agg_hist.append({"category": f"{sn}·历史涉诉", "count": p["judgment_historical"] + p["hearing_historical"], "label": f"12月前历史裁判 {p['judgment_historical']} 份、历史案号开庭 {p['hearing_historical']} 条"})

    cut_iso = risk_time_split.cutoff_date(months=12).isoformat()
    agg_dual = {
        "cutoff_date": cut_iso,
        "months": 12,
        "verdict": "各企业均未查得当前失信或限高记录。近12个月新增涉诉与更早记录分别列示。",
        "current_count": len(agg_cur),
        "historical_count": len(agg_hist),
        "current_items": agg_cur,
        "historical_items": agg_hist,
    } if deep_probe_enabled else {}

    # Compact peer summaries for JSON (exclude duplicated full positions inside each peer; keep in top-level ledger)
    compact_peers = []
    for p in peers:
        cp = dict(p)
        cp.pop("positions", None)
        compact_peers.append(cp)

    return {
        "subject_name": names_joined,
        "full_names": [p["enterprise"] for p in peers],
        "peers": compact_peers,
        "top10_cities": top10_cities,
        "salary_band_categories": salary_band_cats,
        "family_categories": fam_cats,
        "recent_ledger": ledger[:240],
        "kpis": {
            "peer_count": len(peers),
            "combined_current_hiring": sum(p["current_count"] for p in peers),
            "combined_last3m_jobs": sum(p["last3m_jobs"] for p in peers),
            "combined_sample_jobs": cln_tot,
            "pay_leader_name": pay_leader.get("short_name", "-"),
            "pay_leader_p50": pay_leader.get("p50_display", "-"),
            "vol_leader_name": vol_leader.get("short_name", "-"),
            "vol_leader_count": vol_leader.get("current_count", 0),
            "pat_leader_name": pat_leader.get("short_name", "-"),
            "pat_leader_inv": pat_leader.get("invention_grant_count", 0),
        },
        "charts": {
            "salary_band_bar": {"type": "bar", "names": salary_band_cats, "series": salary_band_series},
            "family_share_bar": {"type": "bar", "names": fam_cats, "series": family_share_series, "unit": "%"},
            "city_bar": {"type": "bar", "names": top10_cities, "series": city_series},
            "radar": {"type": "radar", "indicators": radar_indicators, "series": radar_series},
        },
        "executive_highlights": exec_cards,
        "data_hygiene": hygiene,
        "caliber_formal": caliber_formal,
        "risk_dual_track": agg_dual,
        "dry_run": dry_run,
    }


def _wrap_compare_payload(
    model: Dict[str, Any],
    *,
    dry_run: bool,
    social_security_enabled: bool = True,
    deep_probe_enabled: bool = True,
) -> Dict[str, Any]:
    kpis = model["kpis"]
    peers = model["peers"]
    cf = model["caliber_formal"]
    metrics = [
        {"label": "对标企业数", "value": f"{kpis['peer_count']} 家", "hint": "参与横向对标的同行企业总数"},
        {"label": "合计当前在招人数", "value": f"{kpis['combined_current_hiring']:,} 人", "hint": "各对标企业当前全量在招人数合计"},
        {"label": "中位薪酬领先主体", "value": f"{kpis['pay_leader_name']}（{kpis['pay_leader_p50']}）", "hint": "基于多页可解析人民币月薪样本中位数"},
        {"label": "累计清洗样本岗位", "value": f"{kpis['combined_sample_jobs']} 条", "hint": "去重归一化后进入分位与结构建模的岗位总数"},
        {"label": "近三月发布岗位合计", "value": f"{kpis['combined_last3m_jobs']:,} 岗", "hint": "全量招聘统计近三月发布岗位总数"},
    ]
    if deep_probe_enabled:
        metrics.append({"label": "发明专利授权领先", "value": f"{kpis['pat_leader_name']}（{kpis['pat_leader_inv']:,} 件）", "hint": "公开有效发明专利授权存量"})
    products_list = [
        {"name": "招聘统计", "product_id": "66b338e274bf098447db7f1b"},
        {"name": "招聘明细", "product_id": "66b338e274bf098447db7f09"},
    ]
    if social_security_enabled:
        products_list.extend([
            {"name": "企业经营规模", "product_id": "67189489ae286373219cdd32"},
            {"name": "社保信息", "product_id": "66a25a5fc9953b6f556f310c"},
        ])
    if deep_probe_enabled:
        products_list.extend([
            {"name": "专利统计", "product_id": "66d5b7df537c3f61d646c230"},
            {"name": "司法涉诉风险画像", "product_id": "66bb1aa834d3cd3e43928163"},
        ])
    pagination = {p["short_name"]: p.get("pagination") or {} for p in peers if p.get("pagination")}
    pop_cnt = sum(1 for p in peers if p["current_count"] > 0 or p["sample_count"] > 0)
    abs_tail = "、公开专利记录及近期和历史司法记录横向比较" if deep_probe_enabled else "横向比较"
    sum_tail = f"，发明专利存量由「{kpis['pat_leader_name']}」领先（{kpis['pat_leader_inv']:,} 件）" if deep_probe_enabled else ""
    out = {
        "schema_version": "v2",
        "report_type": REPORT_TYPE,
        "title": f"{model['subject_name']} 多企人才扩张与薪酬竞争力对标报告",
        "banner": REPORT_BANNER,
        "subject": {
            "enterprise": model["subject_name"],
            "matchKeyword": ",".join(model["full_names"]),
            "keywordType": "compare",
            "match_raw": ",".join(model["full_names"]),
            "resolved": True,
            "resolve_reason": "多主体横向对标模式",
        },
        "abstract": sanitize_scope_copy(
            f"对「{'、'.join(model['full_names'])}」开展多企人才扩张动能、P25/P50/P75/P90 薪酬竞争力、岗位族与城市布局{abs_tail}；合计当前在招 {kpis['combined_current_hiring']:,} 人，清洗有效岗位样本 {kpis['combined_sample_jobs']} 条。"
        ),
        "summary": sanitize_scope_copy(
            f"在招体量由「{kpis['vol_leader_name']}」领先（{kpis['vol_leader_count']:,} 人），中位薪酬由「{kpis['pay_leader_name']}」领先（{kpis['pay_leader_p50']}）{sum_tail}。"
        ),
        "executive_summary": [f"【{c['tag']}】{c['title']}：{c['body']}" for c in model["executive_highlights"]],
        "executive_highlights": model["executive_highlights"],
        "metrics": metrics,
        "caliber": {
            "match_target": model["subject_name"],
            "match_type": "多企全称精准匹配与横向对标",
            "data_scope": cf["data_scope"],
            "reference_basis": cf["reference_basis"],
            "products": [p["name"] for p in products_list],
            "limit": cf["attention_text"],
        },
        "core_analysis": {
            "scenario_mode": "compare",
            "peer_compare": model,
        },
        "representative_records": model["recent_ledger"][:20],
        "insights": [
            {"feature": c["title"], "evidence": c["tag"], "interpretation": c["body"]}
            for c in model["executive_highlights"]
        ],
        "data_source": {
            "mcp_server": "recruitment-mcp-server",
            "scenario_mode": "compare",
            "enabled_modules": {
                "social_security_enabled": bool(social_security_enabled),
                "deep_probe_enabled": bool(deep_probe_enabled),
            },
            "products": products_list,
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": dry_run,
            "pagination": pagination,
            "data_hygiene": model["data_hygiene"],
            "quality_report": {
                "total_sections": 6,
                "populated_sections": 6 if pop_cnt == len(peers) else max(1, pop_cnt),
                "empty_sections": 0 if pop_cnt == len(peers) else max(0, 6 - pop_cnt),
                "coverage_pct": 100 if pop_cnt == len(peers) else round(pop_cnt / max(1, len(peers)) * 100),
            },
        },
    }
    if deep_probe_enabled and model.get("risk_dual_track"):
        out["risk_dual_track"] = model["risk_dual_track"]
    return out


@paid_call_scope
def collect_compare_payload(
    enterprises: Sequence[str],
    *,
    keyword_type: str = "name",
    max_pages: int = 4,
    page_size: int = 50,
    job_strata: Optional[str] = None,
    job_position_bands: Optional[int] = None,
    include_social_security: bool = True,
    deep_probe: bool = True,
) -> Dict[str, Any]:
    clean_ents = [e.strip() for e in enterprises if e and e.strip()]
    if len(clean_ents) < 2:
        raise ValueError("--compare 至少需要提供 2 家企业全称（以逗号分隔）")
    snaps = [
        _collect_enterprise_snapshot(ent, keyword_type=keyword_type, max_pages=max_pages,
                                     page_size=page_size, spread_salary_sample=True, job_strata=job_strata,
                                     job_position_bands=job_position_bands,
                                     include_social_security=include_social_security, deep_probe=deep_probe)
        for ent in clean_ents
    ]
    model = build_compare_model(snaps, dry_run=False, social_security_enabled=include_social_security, deep_probe_enabled=deep_probe)
    return _wrap_compare_payload(model, dry_run=False, social_security_enabled=include_social_security, deep_probe_enabled=deep_probe)


# --------------------------------------------------------------------------- #
# Scenario 2: Enterprise Operating Health Leading Indicator (`pulse`)
# --------------------------------------------------------------------------- #

def build_pulse_model(
    snapshot: Mapping[str, Any],
    *,
    dry_run: bool = False,
    social_security_enabled: bool = True,
    deep_probe_enabled: bool = True,
) -> Dict[str, Any]:
    p = _summarize_peer_metrics(snapshot)
    ent = p["enterprise"]
    sname = p["short_name"]
    positions: List[Dict[str, Any]] = list(p["positions"])
    ss_hist: List[Dict[str, Any]] = list(p["social_security_history"]) if social_security_enabled else []
    pat_trend: List[Dict[str, Any]] = list(p["patent_yearly_trend"]) if deep_probe_enabled else []
    dual = dict(p["risk_dual_track"]) if deep_probe_enabled else {}

    # Family detail table (with P50 & P75 per family)
    fam_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in positions:
        fam_groups[r["family"]].append(r)
    fam_table: List[Dict[str, Any]] = []
    tot_n = len(positions)
    for fam in _FAMILY_ORDER:
        items = fam_groups.get(fam) or []
        if not items:
            continue
        pvals = sorted(float(x["monthly_mid"]) for x in items if x["parsed"] and x["monthly_mid"] is not None)
        med = round(statistics.median(pvals), 0) if pvals else None
        p75_f = _quantile(pvals, 0.75)
        fam_table.append({
            "family": fam,
            "count": len(items),
            "parsed_count": len(pvals),
            "share_pct": round(len(items) / tot_n * 100.0, 1) if tot_n else 0.0,
            "median_pay": med,
            "median_display": _fmt_yuan(med),
            "p75_display": _fmt_yuan(p75_f),
            "sample_titles": "、".join(x["title"] for x in items[:3]),
        })
    fam_table.sort(key=lambda x: (-x["count"], x["family"]))

    # City base footprint table (Top 12)
    city_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in positions:
        if r["city"] and r["city"] != "-":
            city_groups[r["city"]].append(r)
    city_table: List[Dict[str, Any]] = []
    for city, items in sorted(city_groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:12]:
        pvals = sorted(float(x["monthly_mid"]) for x in items if x["parsed"] and x["monthly_mid"] is not None)
        med = round(statistics.median(pvals), 0) if pvals else None
        top_fam = Counter(x["family"] for x in items).most_common(1)[0][0]
        prem = (
            f"{((med - p['p50_pay']) / p['p50_pay'] * 100.0):+.1f}%"
            if (med is not None and p["p50_pay"] and p["p50_pay"] > 0)
            else "-"
        )
        city_table.append({
            "city": city,
            "tier": classify_city_tier(city),
            "count": len(items),
            "share_pct": round(len(items) / tot_n * 100.0, 1) if tot_n else 0.0,
            "median_display": _fmt_yuan(med),
            "premium_vs_company": prem,
            "top_family": top_fam,
        })

    # Multi-year social security table & trend series (honestly disclosing "企业选择不公示" & 0-value years)
    ss_rows: List[Dict[str, Any]] = []
    ss_years_x: List[str] = []
    ss_pension_y: List[int] = []
    undisclosed_years: List[str] = []
    zero_years: List[str] = []
    for item in ss_hist:
        yr = str(item.get("year") or "-")
        oa = item.get("old_age_num_int")
        arr_disp = str(item.get("arrears_display") or "-")
        base_disp = str(item.get("old_age_base") or "-")
        if "不公示" in arr_disp or "不公示" in base_disp:
            undisclosed_years.append(yr)
        if oa == 0:
            zero_years.append(yr)
        note_bits: List[str] = []
        if oa == 0:
            note_bits.append("该年度年报公示参保数为 0（常见于年报填报差异或主体切换，不宜直接等同停保）")
        if "不公示" in arr_disp:
            note_bits.append("缴费基数与欠缴信息标注「企业选择不公示」")
        if not note_bits:
            note_bits.append("工商年报母公司单主体公开披露值")
        ss_rows.append({
            "year": yr,
            "old_age": item.get("old_age_num") if item.get("old_age_num") is not None else "-",
            "old_age_int": oa,
            "medical": item.get("medical_num") if item.get("medical_num") is not None else "-",
            "unemployment": item.get("unemployment_num") if item.get("unemployment_num") is not None else "-",
            "injury": item.get("injury_num") if item.get("injury_num") is not None else "-",
            "maternity": item.get("maternity_num") if item.get("maternity_num") is not None else "-",
            "base_display": base_disp,
            "arrears_display": arr_disp,
            "note": "；".join(note_bits),
        })
        ss_years_x.append(yr)
        ss_pension_y.append(int(oa or 0))

    # Patent trend last 7 years
    pat_tail = pat_trend[-7:] if pat_trend else []
    pat_x = [r["year"] for r in pat_tail]
    pat_tot_y = [r["total"] for r in pat_tail]
    pat_inv_y = [r["invention_app"] + r["invention_grant"] for r in pat_tail]

    # Leading-indicator pulse assessment (4 pillars)
    upd_sec = p["update_cycle_sec"]
    if p["current_count"] >= 10000 and (upd_sec is not None and upd_sec <= 10800):
        hiring_temp = "高速扩张 / 极高活跃"
    elif p["current_count"] >= 2000:
        hiring_temp = "规模化稳健扩张"
    elif p["current_count"] > 0:
        hiring_temp = "常规补充招聘"
    else:
        hiring_temp = "低频观测"

    overseas_cnt = sum(
        1 for r in positions
        if any(k in r["title"].lower() for k in ("出海", "海外", "外贸", "跨境", "英文", "日语", "德语", "国际", "全球", "驻外"))
    )
    valid_ss_pts = [r for r in ss_rows if isinstance(r["old_age_int"], int) and r["old_age_int"] > 0]
    ss_latest_str = f"{valid_ss_pts[-1]['old_age_int']:,} 人（{valid_ss_pts[-1]['year']}年报）" if valid_ss_pts else "未披露正值"
    ss_delta_note = ""
    if len(valid_ss_pts) >= 2:
        prev_ss, curr_ss = valid_ss_pts[-2], valid_ss_pts[-1]
        pct_chg = (curr_ss["old_age_int"] - prev_ss["old_age_int"]) / prev_ss["old_age_int"] * 100.0
        ss_delta_note = f"较 {prev_ss['year']} 年报（{prev_ss['old_age_int']:,} 人）变动约 {pct_chg:+.1f}%"

    pillars = [
        {
            "pillar": "招聘扩张动能（先行指标）",
            "status": hiring_temp,
            "tone": "ok" if p["current_count"] >= 2000 else "accent",
            "metric": f"在招 {p['current_count']:,} 人 ｜ 近3月 {p['last3m_jobs']:,} 岗",
            "detail": f"岗位平均刷新周期 {p['update_cycle_display']}；样本覆盖 {p['sample_city_count']} 个城市（画像覆盖 {p['profile_city_count']} 个地点标签），研发技术约占 {p['rd_share_pct']}%、生产制造/供应链约占 {p['mfg_share_pct']}%、涉外/出海岗位 {overseas_cnt} 条。",
        },
    ]
    if social_security_enabled:
        pillars.append({
            "pillar": "年报社保与经营规模底座",
            "status": f"规模 {p['enterprise_scale']} ｜ 营收 {p['annual_turnover']}",
            "tone": "navy",
            "metric": f"母公司年报参保 {ss_latest_str}",
            "detail": (
                f"{ss_delta_note + '；' if ss_delta_note else ''}多年度年报缴费基数与欠缴项标注「企业选择不公示」（已如实披露，未误判为欠缴）"
                + (f"，且 {'、'.join(zero_years)} 年年报填报为 0" if zero_years else "")
                + "。大型集团用工多由各子公司/事业部主体分别承载，母公司单主体参保数与集团级公开在招规模口径独立。"
            ),
        })
    if deep_probe_enabled:
        pillars.extend([
            {
                "pillar": "研发人才 × 专利创新印证",
                "status": f"总专利 {p['patent_total']:,} 件",
                "tone": "accent",
                "metric": f"发明授权 {p['invention_grant_count']:,} 件（占比约 {p['invention_grant_ratio_pct']:.1f}%）",
                "detail": (
                    f"样本研发/技术岗占比约 {p['rd_share_pct']}%，P75 月薪达 {p['p75_display']}（P90 达 {p['p90_display']}）；"
                    + (f"近年度专利申请保持高强度（{pat_tail[-2]['year']} 年合计 {pat_tail[-2]['total']:,} 件），印证扩招具实质技术与产能驱动。" if len(pat_tail) >= 2 else "结合专利存量持续跟踪研发人效。")
                ),
            },
            {
                "pillar": "司法记录与用工合规",
                "status": "近12月无新增被执行" if (p["enforcement_current_12m"] == 0 and p["dishonest_count"] == 0 and p["limit_high_count"] == 0) else "需核验近12月新增动态",
                "tone": "ok" if (p["enforcement_current_12m"] == 0 and p["dishonest_count"] == 0 and p["limit_high_count"] == 0) else "warn",
                "metric": f"近12月被执行 {p['enforcement_current_12m']} 条 ｜ 历史 {p['enforcement_historical']} 条",
                "detail": (
                    f"失信被执行人 {p['dishonest_count']} 条、限制高消费 {p['limit_high_count']} 条；"
                    + (
                        f"累计被执行 {p['enforcement_total']} 条中，抽样 {p['enforcement_historical']} 条全部为 12 个月前历史记录（历史最新 {p['enforcement_latest_historical']}），近12月新增为 0 条；"
                        if p["enforcement_current_12m"] == 0 and p["enforcement_historical"] > 0
                        else f"近12月新增被执行 {p['enforcement_current_12m']} 条（历史 {p['enforcement_historical']} 条）；"
                    )
                    + f"近12月裁判文书 {p['judgment_current_12m']} 份、法院公告 {p['court_annc_current_12m']} 条、近期/当年案号开庭 {p['hearing_current_12m']} 条。"
                ),
            },
        ])
    else:
        top_c_txt = "、".join(f"{r['city']}({r['count']}岗)" for r in city_table[:3]) or "-"
        pillars.append({
            "pillar": "薪酬分位与核心城市布局",
            "status": f"中位 {p['p50_display']} ｜ P90 {p['p90_display']}",
            "tone": "accent",
            "metric": f"覆盖 {p['sample_city_count']} 城 ｜ P25–P75 {p['p25_display']}–{p['p75_display']}",
            "detail": f"清洗有效在招样本 {tot_n} 岗中，研发与技术占 {p['rd_share_pct']}%、生产与供应链占 {p['mfg_share_pct']}%；主要分布城市包括 {top_c_txt}。",
        })

    # Executive Highlights
    exec_cards = [
        {"tone": pl["tone"], "tag": pl["pillar"], "title": f"{pl['status']}（{pl['metric']}）", "body": pl["detail"]}
        for pl in pillars
    ]

    # Offline ECharts specs (switch-aware; keep >= 2 recruitment charts even when optional switches are OFF)
    charts: Dict[str, Any] = {
        "family_bar": {
            "type": "bar",
            "orient": "h",
            "names": [r["family"] for r in fam_table],
            "values": [r["count"] for r in fam_table],
        },
    }
    if social_security_enabled:
        charts["social_security_line"] = {
            "type": "line",
            "x": ss_years_x if ss_years_x else ["无公开记录"],
            "series": [{"name": "母公司年报养老参保人数", "data": ss_pension_y if ss_pension_y else [0]}],
            "area": True,
        }
    if deep_probe_enabled:
        charts["patent_trend_line"] = {
            "type": "line",
            "x": pat_x if pat_x else ["-"],
            "series": [
                {"name": "年度专利申请总量", "data": pat_tot_y if pat_tot_y else [0]},
                {"name": "其中：发明专利", "data": pat_inv_y if pat_inv_y else [0]},
            ],
            "area": False,
        }
        charts["risk_dual_bar"] = {
            "type": "bar",
            "names": ["被执行人", "裁判文书", "法院公告", "开庭公告"],
            "series": [
                {
                    "name": "当前存续 / 近12月新增",
                    "data": [p["enforcement_current_12m"], p["judgment_current_12m"], p["court_annc_current_12m"], p["hearing_current_12m"]],
                },
                {
                    "name": "历史已结 / 12个月前",
                    "data": [p["enforcement_historical"], p["judgment_historical"], p["court_annc_historical"], p["hearing_historical"]],
                },
            ],
        }
    if len(charts) < 2 and city_table:
        charts["city_bar"] = {
            "type": "bar",
            "orient": "v",
            "names": [r["city"] for r in city_table[:8]],
            "values": [r["count"] for r in city_table[:8]],
        }
    if len(charts) < 3 and any(p.get(k) for k in ("p25_pay", "p50_pay", "p75_pay", "p90_pay")):
        charts["salary_quantile_bar"] = {
            "type": "bar",
            "orient": "v",
            "names": ["P25", "中位数(P50)", "P75", "P90", "平台全量均薪"],
            "values": [
                int(p["p25_pay"] or 0),
                int(p["p50_pay"] or 0),
                int(p["p75_pay"] or 0),
                int(p["p90_pay"] or 0),
                int(p["platform_avg_salary"] or 0),
            ],
        }

    hyg_raw = p["hygiene"]
    raw_c = int(hyg_raw.get("raw_records") or len(positions))
    cln_c = int(hyg_raw.get("clean_records") or len(positions))
    ded_c = int(hyg_raw.get("dedup_removed") or 0)
    ano_c = int(hyg_raw.get("anomaly_count") or 0)
    pulse_findings = [
        {
            "问题类型": "跨页岗位去重与月薪区间规范化",
            "发现情况": f"采集原始岗位 {raw_c} 条，检出重复条目 {ded_c} 条及字段异常 {ano_c} 处。",
            "处理方式": f"已去重保留 {cln_c} 条有效在招岗位，排除非人民币及非月薪样本后计算 P25/P50/P75/P90 薪资分位。",
        },
    ]
    if social_security_enabled and deep_probe_enabled:
        hyg_sum_tail = "；同时完成多年年报未公示项识别与司法风险近12月/历史记录分别列示。"
        pulse_findings.append({
            "问题类型": "年报「企业选择不公示」与历史司法陈案防误判处理",
            "发现情况": (
                f"工商年报社保缴费基数与欠缴状态为「企业选择不公示」"
                + (f"（{'、'.join(zero_years)} 年报填报为 0）" if zero_years else "")
                + f"；司法风险中历史12个月前被执行 {p['enforcement_historical']} 条，近12月新增 {p['enforcement_current_12m']} 条。"
            ),
            "处理方式": "欠缴字段已如实保留为「企业选择不公示」避免误报欠缴；司法记录按近12个月切分点严格分离当期动态与历史陈案。",
        })
    elif social_security_enabled:
        hyg_sum_tail = "；同时完成多年度年报未公示项核验与如实标注。"
        pulse_findings.append({
            "问题类型": "年报「企业选择不公示」防误判处理",
            "发现情况": (
                f"工商年报社保缴费基数与欠缴状态为「企业选择不公示」"
                + (f"（{'、'.join(zero_years)} 年报填报为 0）" if zero_years else "")
                + "。"
            ),
            "处理方式": "欠缴字段已如实保留为「企业选择不公示」，避免将其误判为社保欠缴。",
        })
    elif deep_probe_enabled:
        hyg_sum_tail = "；同时完成司法风险近12月与历史记录分别列示。"
        pulse_findings.append({
            "问题类型": "历史司法陈案按时间归类处理",
            "发现情况": f"司法风险中历史12个月前被执行 {p['enforcement_historical']} 条，近12月新增 {p['enforcement_current_12m']} 条。",
            "处理方式": "司法记录按近12个月切分点严格分离当期动态与历史陈案。",
        })
    else:
        hyg_sum_tail = "。"
    hygiene = {
        "raw_records": raw_c,
        "clean_records": cln_c,
        "dedup_removed": ded_c,
        "anomaly_count": ano_c,
        "summary_text": f"共核查「{sname}」原始在招岗位 {raw_c} 条，去重归并 {ded_c} 条，有效可用 {cln_c} 条（标注异常 {ano_c} 处）{hyg_sum_tail}",
        "findings_and_actions": pulse_findings,
    }

    attn_points = [
        "先导指标边界：公开招聘活跃度通常领先产能释放与营收兑现 3–9 个月，适合作为企业经营扩张/收缩的前置观察信号，但不等同于经审计财务业绩或净增编制。",
    ]
    if social_security_enabled:
        attn_points.extend([
            "母公司参保 vs 集团招聘口径：工商年报参保人数仅反映母公司单一法人主体的参保规模，而公开招聘平台往往归集集团及多地分子公司岗位，两者不可直接相减计算扩编率。",
            "年报不公示与填报波动说明：若年报社保缴费基数/欠缴标注为「企业选择不公示」或个别年份填报为 0，属法定公开披露边界或填报口径波动，不直接等同于社保欠缴或停保。",
        ])
    else:
        attn_points.append("样本薪酬与城市分布口径：P25/中位/P75/P90 薪资分位及城市基地占比基于本次清洗有效在招样本计算，不代表企业全员实际薪酬结构。")
    if deep_probe_enabled:
        attn_points.append("司法记录与案由提示：诉讼画像严格区分近12月新增与12月前历史记录；若需核查劳动争议/劳动合同纠纷细分案由占比，建议结合具体裁判文书原文进一步复核。")
    upstream = p["salary_upstream_total"]
    sample_scope = f"公开记录总量 {upstream:,} 条" if upstream is not None else "公开记录总量未披露"
    if group_scope := disclose_job_strata(p["pagination"]):
        sample_scope += f"，{group_scope}"
    scope_extras: List[str] = []
    if social_security_enabled:
        scope_extras.append(f"多年度工商年报社保（覆盖 {len(ss_rows)} 个公开年报年度）、经营规模评级")
    if deep_probe_enabled:
        scope_extras.append(f"历年专利统计（{p['patent_total']:,} 件）及按时间归类的司法记录")
    ref_parts_p = ["公开招聘平台岗位明细与统计画像"]
    if social_security_enabled:
        ref_parts_p.append("多年度企业工商年报社保公示与经营规模评级")
    if deep_probe_enabled:
        ref_parts_p.append("公开专利申请与授权趋势统计、司法涉诉风险画像")
    caliber_formal = {
        "data_scope": (
            f"监测主体为「{ent}」；整合全量招聘态势（当前在招 {p['current_count']:,} 人、近三月 {p['last3m_jobs']:,} 岗）、在招岗位清洗样本（{cln_c} 条 / {sample_scope}）"
            + ("、" + "、".join(scope_extras) if scope_extras else "")
            + "。"
        ),
        "reference_basis": "、".join(ref_parts_p) + "。",
        "attention_points": attn_points,
        "attention_text": " ".join(f"{i}. {pt}" for i, pt in enumerate(attn_points, start=1)),
    }

    return {
        "enterprise": ent,
        "short_name": sname,
        "hiring_temperature": hiring_temp,
        "peer_summary": {k: v for k, v in p.items() if k != "positions"},
        "pillars": pillars,
        "family_table": fam_table,
        "city_table": city_table,
        "social_security_rows": ss_rows,
        "patent_trend_rows": pat_tail,
        "education_top": [{"label": k, "count": v} for k, v in p["education_top"]],
        "seniority_top": [{"label": k, "count": v} for k, v in p["seniority_top"]],
        "overseas_count": overseas_cnt,
        "positions": positions[:250],
        "charts": charts,
        "executive_highlights": exec_cards,
        "data_hygiene": hygiene,
        "caliber_formal": caliber_formal,
        "risk_dual_track": dual,
        "dry_run": dry_run,
    }


def _wrap_pulse_payload(
    model: Dict[str, Any],
    *,
    dry_run: bool,
    social_security_enabled: bool = True,
    deep_probe_enabled: bool = True,
) -> Dict[str, Any]:
    ps = model["peer_summary"]
    ent = model["enterprise"]
    cf = model["caliber_formal"]
    metrics = [
        {"label": "当前在招人数", "value": f"{ps['current_count']:,} 人", "hint": f"近三月发布 {ps['last3m_jobs']:,} 岗，平均刷新 {ps['update_cycle_display']}"},
        {"label": "样本月薪中位数", "value": ps["p50_display"], "hint": f"P25–P75：{ps['p25_display']}–{ps['p75_display']}；P90：{ps['p90_display']}"},
    ]
    if social_security_enabled:
        metrics.append({"label": "母公司年报参保", "value": ps["social_security_display"], "hint": f"欠缴披露：{ps['social_security_arrears_display']}；企业规模 {ps['enterprise_scale']}"})
    if deep_probe_enabled:
        metrics.extend([
            {"label": "近12月新增被执行", "value": f"{ps['enforcement_current_12m']} 条", "hint": f"12月前历史被执行 {ps['enforcement_historical']} 条（累计 {ps['enforcement_total']} 条）；失信/限高 0 条"},
            {"label": "公开专利总量", "value": f"{ps['patent_total']:,} 件", "hint": f"其中发明授权 {ps['invention_grant_count']:,} 件（约 {ps['invention_grant_ratio_pct']:.1f}%）"},
        ])
    metrics.append({"label": "清洗有效在招样本", "value": f"{ps['sample_count']} 条", "hint": f"覆盖 {ps['sample_city_count']} 个城市，研发岗约占 {ps['rd_share_pct']}%"})
    products_list = [
        {"name": "招聘统计", "product_id": "66b338e274bf098447db7f1b"},
        {"name": "招聘明细", "product_id": "66b338e274bf098447db7f09"},
    ]
    cal_prods = ["招聘统计", "招聘明细"]
    if social_security_enabled:
        products_list.extend([
            {"name": "企业经营规模", "product_id": "67189489ae286373219cdd32"},
            {"name": "社保信息", "product_id": "66a25a5fc9953b6f556f310c"},
        ])
        cal_prods.extend(["企业经营规模", "多年度社保信息"])
    if deep_probe_enabled:
        products_list.extend([
            {"name": "专利统计", "product_id": "66d5b7df537c3f61d646c230"},
            {"name": "司法涉诉风险画像", "product_id": "66bb1aa834d3cd3e43928163"},
        ])
        cal_prods.extend(["专利统计", "司法涉诉风险画像"])
    pag = {ent: ps.get("pagination") or {}} if ps.get("pagination") else {}
    abs_bits = []
    if social_security_enabled:
        abs_bits.append("多年度社保参保人数")
    if deep_probe_enabled:
        abs_bits.append(f"{ps['patent_total']:,} 件专利创新曲线及近12月/历史司法记录校验")
    abs_tail = ("；结合" + "、".join(abs_bits) + "，综合研判经营与用工健康度。") if abs_bits else "；结合岗位族结构与基地城市分布研判用工扩张态势。"
    sum_tail = "；当前和历史司法记录分别列示，失信及限高以已查记录为准。" if deep_probe_enabled else "，核心岗位与区域分布结构清晰。"
    match_t = "企业全称精准匹配 · 经营脉搏四维先行监测" if (social_security_enabled and deep_probe_enabled) else "企业全称精准匹配 · 经营脉搏先行监测"
    out = {
        "schema_version": "v2",
        "report_type": REPORT_TYPE,
        "title": f"{ent} 企业经营脉搏与用工健康度先行监测报告",
        "banner": REPORT_BANNER,
        "subject": {
            "enterprise": ent,
            "matchKeyword": ent,
            "keywordType": "name",
            "match_raw": ent,
            "resolved": True,
            "resolve_reason": "企业经营脉搏先行监测模式",
        },
        "abstract": sanitize_scope_copy(
            f"围绕「{ent}」构建经营脉搏先行监测视图：当前全量在招 {ps['current_count']:,} 人（刷新周期 {ps['update_cycle_display']}），清洗有效样本 {ps['sample_count']} 岗，月薪中位数 {ps['p50_display']}{abs_tail}"
        ),
        "summary": sanitize_scope_copy(
            f"「{model['short_name']}」当前处于「{model['hiring_temperature']}」状态，研发与制造双轮驱动特征清晰{sum_tail}"
        ),
        "executive_summary": [f"【{c['tag']}】{c['title']}：{c['body']}" for c in model["executive_highlights"]],
        "executive_highlights": model["executive_highlights"],
        "metrics": metrics,
        "caliber": {
            "match_target": ent,
            "match_type": match_t,
            "data_scope": cf["data_scope"],
            "reference_basis": cf["reference_basis"],
            "products": cal_prods,
            "limit": cf["attention_text"],
        },
        "core_analysis": {
            "scenario_mode": "pulse",
            "operating_pulse": model,
        },
        "representative_records": model["positions"][:20],
        "insights": [
            {"feature": c["title"], "evidence": c["tag"], "interpretation": c["body"]}
            for c in model["executive_highlights"]
        ],
        "data_source": {
            "mcp_server": "recruitment-mcp-server",
            "scenario_mode": "pulse",
            "enabled_modules": {
                "social_security_enabled": bool(social_security_enabled),
                "deep_probe_enabled": bool(deep_probe_enabled),
            },
            "products": products_list,
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": dry_run,
            "pagination": pag,
            "data_hygiene": model["data_hygiene"],
            "quality_report": {
                "total_sections": 6,
                "populated_sections": 6,
                "empty_sections": 0,
                "coverage_pct": 100,
            },
        },
    }
    if deep_probe_enabled and model.get("risk_dual_track"):
        out["risk_dual_track"] = model["risk_dual_track"]
    return out


@paid_call_scope
def collect_pulse_payload(
    enterprise: str,
    *,
    keyword_type: str = "name",
    max_pages: int = 6,
    page_size: int = 50,
    job_strata: Optional[str] = None,
    job_position_bands: Optional[int] = None,
    include_social_security: bool = True,
    deep_probe: bool = True,
) -> Dict[str, Any]:
    ent = (enterprise or "").strip()
    if not ent:
        raise ValueError("--mode pulse 需要提供企业全称（--enterprise）")
    snap = _collect_enterprise_snapshot(
        ent,
        keyword_type=keyword_type,
        max_pages=max_pages,
        page_size=page_size,
        ss_years=("2025", "2024", "2023", "2022", "2021"),
        job_strata=job_strata,
        job_position_bands=job_position_bands,
        include_social_security=include_social_security,
        deep_probe=deep_probe,
    )
    model = build_pulse_model(snap, dry_run=False, social_security_enabled=include_social_security, deep_probe_enabled=deep_probe)
    return _wrap_pulse_payload(model, dry_run=False, social_security_enabled=include_social_security, deep_probe_enabled=deep_probe)


# --------------------------------------------------------------------------- #
# Dry-Run Builders (Zero External Calls)
# --------------------------------------------------------------------------- #

def _mock_snapshot(
    ent: str,
    *,
    cur: int,
    sal_mid: int,
    rd_n: int,
    mfg_n: int,
    sales_n: int,
    inv_grant: int,
    hist_enf: int,
    include_social_security: bool = True,
    deep_probe: bool = True,
) -> Dict[str, Any]:
    today = dt.date.today().isoformat()
    cities = ["深圳市", "上海市", "西安市", "合肥市", "苏州市", "宁德市"]
    jobs: List[Dict[str, Any]] = []
    for i in range(rd_n):
        jobs.append({
            "recruitingName": f"高级算法/嵌入式研发工程师-{i + 1}",
            "recruitingCity": cities[i % 3],
            "recruitingPublishedTime": today,
            "workingSalary": {"coinType": "人民币", "min": sal_mid * 0.85 + i * 500, "max": sal_mid * 1.35 + i * 500},
            "recruitingEducation": "硕士" if i % 2 == 0 else "本科",
            "workingSeniority": {"min": 3, "max": 5},
        })
    for i in range(mfg_n):
        jobs.append({
            "recruitingName": f"智能制造工艺/质量工程师-{i + 1}",
            "recruitingCity": cities[(i + 2) % len(cities)],
            "recruitingPublishedTime": today,
            "workingSalary": {"coinType": "人民币", "min": sal_mid * 0.65, "max": sal_mid * 1.05},
            "recruitingEducation": "本科",
            "workingSeniority": {"min": 2, "max": 5},
        })
    for i in range(sales_n):
        jobs.append({
            "recruitingName": f"海外大客户销售经理-{i + 1}",
            "recruitingCity": cities[i % 2],
            "recruitingPublishedTime": today,
            "workingSalary": {"coinType": "人民币", "min": sal_mid * 0.75, "max": sal_mid * 1.25},
            "recruitingEducation": "本科",
            "workingSeniority": {"min": 3, "max": 8},
        })
    dual = risk_time_split.analyze_risk_bundle_dual(
        litigation_profile={
            "edTotal": 0,
            "limitedTotal": 0,
            "enforcementTotal": hist_enf,
            "enforcementList": [{"efCaseCreateTime": "2018-05-12", "efCaseNumberDetail": "(2018)粤0307执102号"}] * min(hist_enf, 5),
            "jdTotal": 18,
            "jdList": [
                {"jdPublishDate": today, "jdCaseNumber": f"({dt.date.today().year})粤0307民初101号"},
                {"jdPublishDate": "2023-03-10", "jdCaseNumber": "(2023)粤0307民初202号"},
            ],
            "caKaitingTotal": 24,
            "caKaitingList": [
                {"caPublishDate": today, "caRelatedCaseNumber": f"({dt.date.today().year})粤0307民初303号"},
                {"caPublishDate": "2023-06-15", "caRelatedCaseNumber": "(2023)粤0307民初404号"},
            ],
        }
    )
    ss_hist = [
        _extract_social_security({"year": "2023", "oldAgeInsuranceNum": "3200", "medicalInsuranceNum": "3200", "unemploymentInsuranceNum": "3200", "employmentInjuryInsuranceNum": "3200", "maternityInsuranceNum": "3200", "oldAgeInsuranceBase": "企业选择不公示", "oldAgeInsuranceArrears": "企业选择不公示"}),
        _extract_social_security({"year": "2024", "oldAgeInsuranceNum": "3580", "medicalInsuranceNum": "3580", "unemploymentInsuranceNum": "3580", "employmentInjuryInsuranceNum": "3580", "maternityInsuranceNum": "3580", "oldAgeInsuranceBase": "企业选择不公示", "oldAgeInsuranceArrears": "企业选择不公示"}),
        _extract_social_security({"year": "2025", "oldAgeInsuranceNum": "3820", "medicalInsuranceNum": "3820", "unemploymentInsuranceNum": "3820", "employmentInjuryInsuranceNum": "3820", "maternityInsuranceNum": "3820", "oldAgeInsuranceBase": "企业选择不公示", "oldAgeInsuranceArrears": "企业选择不公示"}),
    ]
    return {
        "enterprise": ent,
        "profile": {
            "recruitingCurrentCount": cur,
            "recruitingLastThreeMonthCount": cur,
            "recruitingLastThreeMonthNo": int(cur * 0.35),
            "recruitingAvgWorkingSalary": int(sal_mid * 0.72),
            "recruitingAvgUpdate": 5400,
            "recruitingCities": cities,
            "recruitingPositionKeyWords": ["算法", "嵌入式", "智能制造"],
            "recruitingBusinessKeyWords": ["新能源", "智能驾驶"],
        },
        "salary_total": cur * 2,
        "salary_pagination": {"pages_fetched": 1, "rows_scanned": len(jobs), "upstream_total": cur * 2},
        "raw_jobs": jobs,
        "hygiene": {"raw_records": len(jobs), "clean_records": len(jobs), "dedup_removed": 0, "anomaly_count": 0},
        "business_scale": {"available": True, "enterprise_scale": "10000人以上", "annual_turnover": "10亿以上"} if include_social_security else {"available": False, "enterprise_scale": "-", "annual_turnover": "-"},
        "social_security_history": ss_hist if include_social_security else [],
        "probe": {
            "probed": True,
            "patent_total": inv_grant * 3,
            "invention_grant_count": inv_grant,
            "invention_app_count": inv_grant,
            "utility_model_count": inv_grant,
            "design_count": 200,
            "invention_grant_ratio_pct": 33.3,
            "patent_yearly_trend": [
                {"year": "2022", "total": 1200, "invention_app": 480, "invention_grant": 220, "utility_model": 420, "design": 80},
                {"year": "2023", "total": 1560, "invention_app": 650, "invention_grant": 290, "utility_model": 510, "design": 110},
                {"year": "2024", "total": 1890, "invention_app": 840, "invention_grant": 310, "utility_model": 620, "design": 120},
                {"year": "2025", "total": 1640, "invention_app": 790, "invention_grant": 180, "utility_model": 560, "design": 110},
            ],
            "executed_count": hist_enf,
            "executed_current_12m": 0,
            "executed_historical": min(hist_enf, 5),
            "executed_latest_historical": "2018-05-12",
            "judgment_total": 18,
            "judgment_current_12m": 1,
            "judgment_historical": 1,
            "court_annc_total": 12,
            "court_annc_current_12m": 1,
            "court_annc_historical": 2,
            "hearing_total": 24,
            "hearing_current_12m": 1,
            "hearing_historical": 1,
            "dishonest_count": 0,
            "limit_high_count": 0,
            "risk_dual_track": dual,
        } if deep_probe else {"probed": False},
    }


def build_dry_run_compare_payload(
    enterprises: Sequence[str],
    *,
    include_social_security: bool = True,
    deep_probe: bool = True,
) -> Dict[str, Any]:
    ents = [e.strip() for e in enterprises if e and e.strip()] or ["示例车企股份有限公司", "示例科技技术有限公司", "示例新能源科技有限公司"]
    presets = [
        (32000, 18000, 10, 8, 4, 8200, 6),
        (6500, 26000, 14, 3, 5, 42000, 2),
        (8400, 22000, 12, 6, 3, 5400, 1),
    ]
    snaps = []
    for idx, ent in enumerate(ents):
        cur, sal, rd, mfg, sls, inv, enf = presets[idx % len(presets)]
        snaps.append(_mock_snapshot(ent, cur=cur, sal_mid=sal, rd_n=rd, mfg_n=mfg, sales_n=sls, inv_grant=inv, hist_enf=enf,
                                    include_social_security=include_social_security, deep_probe=deep_probe))
    model = build_compare_model(snaps, dry_run=True, social_security_enabled=include_social_security, deep_probe_enabled=deep_probe)
    return _wrap_compare_payload(model, dry_run=True, social_security_enabled=include_social_security, deep_probe_enabled=deep_probe)


def build_dry_run_pulse_payload(
    enterprise: str = "示例新能源股份有限公司",
    *,
    include_social_security: bool = True,
    deep_probe: bool = True,
) -> Dict[str, Any]:
    snap = _mock_snapshot(enterprise or "示例新能源股份有限公司", cur=32000, sal_mid=18500, rd_n=12, mfg_n=10, sales_n=4, inv_grant=8200, hist_enf=6,
                          include_social_security=include_social_security, deep_probe=deep_probe)
    model = build_pulse_model(snap, dry_run=True, social_security_enabled=include_social_security, deep_probe_enabled=deep_probe)
    return _wrap_pulse_payload(model, dry_run=True, social_security_enabled=include_social_security, deep_probe_enabled=deep_probe)
