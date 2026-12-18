#!/usr/bin/env python3
"""Self-contained Current (近12个月/当前存续态) vs Historical (12个月前/已移出/已终结) risk dual-track splitter.

Every skill carries its own standalone copy to preserve full repo self-containment (no shared _common).
"""
from __future__ import annotations

import datetime as _dt
import html as _html
import re as _re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

_DATE_RE = _re.compile(r"(\d{4})[-/年.](\d{1,2})(?:[-/月.](\d{1,2}))?")
_CASE_YEAR_RE = _re.compile(r"[（(](\d{4})[)）]")


def _to_int(val: Any) -> int:
    if isinstance(val, bool):
        return 0
    if isinstance(val, (int, float)):
        return int(val)
    if isinstance(val, str):
        m = _re.search(r"-?\d+", val.replace(",", ""))
        if m:
            try:
                return int(m.group(0))
            except Exception:
                return 0
    return 0


def parse_date_str(val: Any) -> Optional[_dt.date]:
    if not val:
        return None
    s = str(val).strip()
    if not s or s in ("-", "null", "None", "9999-12-31"):
        return None
    m = _DATE_RE.search(s)
    if m:
        y = int(m.group(1))
        mo = max(1, min(12, int(m.group(2))))
        d = max(1, min(28, int(m.group(3)))) if m.group(3) else 15
        if 1970 <= y <= 2100:
            try:
                return _dt.date(y, mo, d)
            except ValueError:
                return _dt.date(y, mo, 1)
    # 4-digit year fallback
    if _re.fullmatch(r"(19|20)\d{2}", s):
        return _dt.date(int(s), 6, 15)
    return None


def parse_case_year(case_no: Any) -> Optional[int]:
    if not case_no:
        return None
    m = _CASE_YEAR_RE.search(str(case_no))
    if m:
        y = int(m.group(1))
        if 1990 <= y <= 2100:
            return y
    return None


def cutoff_date(months: int = 12, ref_date: Optional[_dt.date] = None) -> _dt.date:
    ref = ref_date or _dt.date.today()
    days = int(round(months * 30.4375))
    return ref - _dt.timedelta(days=days)


def split_records_by_recency(
    records: Sequence[Mapping[str, Any]],
    date_keys: Sequence[str],
    *,
    remove_keys: Sequence[str] = (),
    status_keys: Sequence[str] = (),
    case_no_keys: Sequence[str] = (),
    months: int = 12,
    ref_date: Optional[_dt.date] = None,
) -> Dict[str, Any]:
    """Split a list of risk records into current (active/recent-12m), historical (>12m/removed), and undated."""
    ref = ref_date or _dt.date.today()
    cut = cutoff_date(months=months, ref_date=ref)
    current: List[Dict[str, Any]] = []
    historical: List[Dict[str, Any]] = []
    undated: List[Dict[str, Any]] = []
    latest_cur: Optional[_dt.date] = None
    latest_hist: Optional[_dt.date] = None
    active_by_status = 0
    removed_by_status = 0

    for item in records or []:
        if not isinstance(item, Mapping):
            continue
        rec = dict(item)
        # 1. Check removal / inactive status (e.g. business_anomalies.removeDate or 注销/失效/已移出)
        has_remove = any(str(rec.get(rk) or "").strip() not in ("", "-", "null", "None") for rk in remove_keys)
        status_text = " ".join(str(rec.get(sk) or "") for sk in status_keys)
        is_closed_status = any(w in status_text for w in ("已移出", "注销", "失效", "终止", "撤销", "已解除", "完结"))
        is_active_status = (not has_remove) and any(w in status_text for w in ("有效", "在列", "存续", "执行中", "进行中"))

        # 2. Extract best date
        d_found: Optional[_dt.date] = None
        for dk in date_keys:
            d_found = parse_date_str(rec.get(dk))
            if d_found:
                break
        used_case_year = False
        if d_found is None and case_no_keys:
            for ck in case_no_keys:
                yr = parse_case_year(rec.get(ck))
                if yr:
                    # Treat same year or ref.year - 1 (if ref month <= 6) conservatively as current year proxy
                    d_found = _dt.date(yr, 12, 31) if yr >= ref.year else _dt.date(yr, 6, 30)
                    used_case_year = True
                    break

        rec["_risk_date"] = d_found.isoformat() if d_found else ""
        rec["_risk_by_case_year"] = used_case_year

        # 3. Classify
        if remove_keys:
            # For anomalies / serious violations: no removeDate => CURRENTLY ACTIVE regardless of createDate!
            if not has_remove and not is_closed_status:
                rec["_risk_bucket"] = "current"
                current.append(rec)
                active_by_status += 1
                if d_found and (latest_cur is None or d_found > latest_cur):
                    latest_cur = d_found
            elif d_found and d_found >= cut:
                rec["_risk_bucket"] = "current"
                current.append(rec)
                if latest_cur is None or d_found > latest_cur:
                    latest_cur = d_found
            else:
                rec["_risk_bucket"] = "historical"
                historical.append(rec)
                removed_by_status += 1
                if d_found and (latest_hist is None or d_found > latest_hist):
                    latest_hist = d_found
            continue

        if is_closed_status and (d_found is None or d_found < cut):
            rec["_risk_bucket"] = "historical"
            historical.append(rec)
            removed_by_status += 1
            if d_found and (latest_hist is None or d_found > latest_hist):
                latest_hist = d_found
        elif is_active_status:
            rec["_risk_bucket"] = "current"
            current.append(rec)
            active_by_status += 1
            if d_found and (latest_cur is None or d_found > latest_cur):
                latest_cur = d_found
        elif d_found is not None:
            if d_found >= cut:
                rec["_risk_bucket"] = "current"
                current.append(rec)
                if latest_cur is None or d_found > latest_cur:
                    latest_cur = d_found
            else:
                rec["_risk_bucket"] = "historical"
                historical.append(rec)
                if latest_hist is None or d_found > latest_hist:
                    latest_hist = d_found
        else:
            rec["_risk_bucket"] = "undated"
            undated.append(rec)

    return {
        "cutoff_date": cut.isoformat(),
        "months": months,
        "total_input": len(current) + len(historical) + len(undated),
        "current_count": len(current),
        "historical_count": len(historical),
        "undated_count": len(undated),
        "active_by_status": active_by_status,
        "removed_by_status": removed_by_status,
        "latest_current_date": latest_cur.isoformat() if latest_cur else "",
        "latest_historical_date": latest_hist.isoformat() if latest_hist else "",
        "current": current,
        "historical": historical,
        "undated": undated,
    }


def analyze_risk_bundle_dual(
    *,
    litigation_profile: Optional[Mapping[str, Any]] = None,
    penalties: Optional[Any] = None,
    anomalies: Optional[Any] = None,
    serious_violations: Optional[Any] = None,
    consumption_restrictions: Optional[Any] = None,
    tax_arrears: Optional[Any] = None,
    court_hearings: Optional[Any] = None,
    court_announcements: Optional[Any] = None,
    bankruptcy: Optional[Any] = None,
    chattel_mortgage: Optional[Any] = None,
    ip_pledge: Optional[Any] = None,
    months: int = 12,
    ref_date: Optional[_dt.date] = None,
) -> Dict[str, Any]:
    """Produce a unified Current (近12月/当前存续) vs Historical (12月前/已移出) risk summary across all 9 risk types."""
    ref = ref_date or _dt.date.today()
    cut = cutoff_date(months=months, ref_date=ref)

    def _as_list(obj: Any, sub_keys: Sequence[str]) -> Tuple[List[Mapping[str, Any]], int]:
        if isinstance(obj, list):
            return [x for x in obj if isinstance(x, Mapping)], len(obj)
        if isinstance(obj, Mapping):
            inner = obj.get("data") if isinstance(obj.get("data"), Mapping) else obj
            tot = 0
            for tk in ("total", "totalCount", "count", "punishmentCount", "anomalyCount", "brCount", "pledgePatentCount"):
                if inner.get(tk) not in (None, ""):
                    tot = max(tot, _to_int(inner.get(tk)))
            for sk in sub_keys:
                v = inner.get(sk)
                if isinstance(v, list):
                    return [x for x in v if isinstance(x, Mapping)], max(tot, len(v))
        return [], 0

    current_items: List[Dict[str, Any]] = []
    historical_items: List[Dict[str, Any]] = []
    dim_breakdown: Dict[str, Dict[str, Any]] = {}

    # 1. Litigation risk profile
    if isinstance(litigation_profile, Mapping) and litigation_profile:
        lp = litigation_profile.get("data") if isinstance(litigation_profile.get("data"), Mapping) else litigation_profile
        # Current severe standing flags
        ed_tot = _to_int(lp.get("edTotal") or lp.get("dishonestCount"))
        lim_tot = _to_int(lp.get("limitedTotal") or lp.get("limitHighCount"))
        enf_tot = _to_int(lp.get("enforcementTotal") or lp.get("zhixingCount"))
        if ed_tot > 0:
            current_items.append({"category": "失信被执行人", "count": ed_tot, "label": f"当前失信被执行人 {ed_tot} 条（高危红线）", "severity": "high"})
        if lim_tot > 0:
            current_items.append({"category": "限制高消费", "count": lim_tot, "label": f"当前限制高消费 {lim_tot} 条（高危红线）", "severity": "high"})

        # Enforcement list dated split
        enf_list = lp.get("enforcementList") if isinstance(lp.get("enforcementList"), list) else []
        if enf_list or enf_tot:
            sp = split_records_by_recency(enf_list, ("efCaseCreateTime", "caseCreateTime", "publishDate"), case_no_keys=("efCaseNumberDetail", "caseNumber"), months=months, ref_date=ref)
            dim_breakdown["enforcement"] = {"total": max(enf_tot, len(enf_list)), "current": sp["current_count"], "historical": sp["historical_count"], "latest_current": sp["latest_current_date"], "latest_historical": sp["latest_historical_date"]}
            if sp["current_count"] > 0:
                current_items.append({"category": "被执行人（近12月）", "count": sp["current_count"], "latest_date": sp["latest_current_date"], "label": f"近12月新增被执行 {sp['current_count']} 条（最新 {sp['latest_current_date']}；样本总披露 {max(enf_tot, len(enf_list))} 条）", "severity": "high"})
            elif enf_tot > 0 and not enf_list:
                current_items.append({"category": "被执行人", "count": enf_tot, "label": f"被执行人记录 {enf_tot} 条（未返立案日，按存续风险关注）", "severity": "medium"})
            if sp["historical_count"] > 0:
                historical_items.append({"category": "历史被执行人", "count": sp["historical_count"], "latest_date": sp["latest_historical_date"], "label": f"12个月前历史被执行 {sp['historical_count']} 条（历史最新 {sp['latest_historical_date']}）"})

        # Judgment list (jdList)
        jd_list = lp.get("jdList") if isinstance(lp.get("jdList"), list) else []
        jd_tot = _to_int(lp.get("jdTotal"))
        if jd_list or jd_tot:
            sp = split_records_by_recency(jd_list, ("jdPublishDate", "publishDate"), case_no_keys=("jdCaseNumber",), months=months, ref_date=ref)
            dim_breakdown["judgments"] = {"total": max(jd_tot, len(jd_list)), "current": sp["current_count"], "historical": sp["historical_count"], "latest_current": sp["latest_current_date"], "latest_historical": sp["latest_historical_date"]}
            if sp["current_count"] > 0:
                current_items.append({"category": "裁判文书（近12月）", "count": sp["current_count"], "latest_date": sp["latest_current_date"], "label": f"近12月新增裁判文书 {sp['current_count']} 份（最新 {sp['latest_current_date']}）", "severity": "medium"})
            if sp["historical_count"] > 0 or (jd_tot > sp["current_count"] and sp["historical_count"] == 0 and jd_tot > 0):
                h_cnt = sp["historical_count"] if sp["historical_count"] > 0 else max(0, jd_tot - sp["current_count"])
                if h_cnt > 0:
                    historical_items.append({"category": "历史裁判文书", "count": h_cnt, "latest_date": sp["latest_historical_date"], "label": f"12个月前历史裁判文书 {h_cnt} 份" + (f"（历史最新 {sp['latest_historical_date']}）" if sp["latest_historical_date"] else "")})

        # Court announcements in profile (caList)
        ca_list = lp.get("caList") if isinstance(lp.get("caList"), list) else []
        if ca_list and not court_announcements:
            sp = split_records_by_recency(ca_list, ("caPublishDate", "publishDate"), months=months, ref_date=ref)
            if sp["current_count"] > 0:
                current_items.append({"category": "法院公告（近12月）", "count": sp["current_count"], "latest_date": sp["latest_current_date"], "label": f"近12月新增法院公告 {sp['current_count']} 条（最新 {sp['latest_current_date']}）", "severity": "medium"})
            if sp["historical_count"] > 0:
                historical_items.append({"category": "历史法院公告", "count": sp["historical_count"], "latest_date": sp["latest_historical_date"], "label": f"12个月前历史法院公告 {sp['historical_count']} 条"})

        # Kaiting inside profile when court_hearings not passed
        kt_list = lp.get("caKaitingList") if isinstance(lp.get("caKaitingList"), list) else []
        kt_tot = _to_int(lp.get("caKaitingTotal"))
        if kt_list and not court_hearings:
            sp = split_records_by_recency(kt_list, ("caPublishDate", "hearingDate", "publishDate"), case_no_keys=("caRelatedCaseNumber", "relatedCaseNumber"), months=months, ref_date=ref)
            dim_breakdown["court_hearings"] = {"total": max(kt_tot, len(kt_list)), "current": sp["current_count"], "historical": sp["historical_count"], "by_case_year": True}
            if sp["current_count"] > 0:
                current_items.append({"category": "开庭公告（当年/近期）", "count": sp["current_count"], "label": f"近期/当年案号开庭公告 {sp['current_count']} 条（累计总披露 {max(kt_tot, len(kt_list))} 条）", "severity": "medium"})
            if sp["historical_count"] > 0:
                historical_items.append({"category": "历史开庭公告", "count": sp["historical_count"], "label": f"历史年份开庭公告 {sp['historical_count']} 条（按案号年份归类）"})

    # 2. Penalties
    pen_list, pen_tot = _as_list(penalties, ("punishmentList", "resultList", "list"))
    if pen_list:
        sp = split_records_by_recency(pen_list, ("punishDecisionDate", "decisionDate", "publishDate"), months=months, ref_date=ref)
        dim_breakdown["penalties"] = {"total": max(pen_tot, len(pen_list)), "current": sp["current_count"], "historical": sp["historical_count"], "latest_current": sp["latest_current_date"], "latest_historical": sp["latest_historical_date"]}
        if sp["current_count"] > 0:
            current_items.append({"category": "行政处罚（近12月）", "count": sp["current_count"], "latest_date": sp["latest_current_date"], "label": f"近12月新增行政处罚 {sp['current_count']} 次（最新 {sp['latest_current_date']}）", "severity": "high"})
        if sp["historical_count"] > 0:
            historical_items.append({"category": "历史行政处罚", "count": sp["historical_count"], "latest_date": sp["latest_historical_date"], "label": f"12个月前历史行政处罚 {sp['historical_count']} 次（历史最新 {sp['latest_historical_date']}）"})

    # 3. Business anomalies (active if removeDate is empty!)
    anom_list, anom_tot = _as_list(anomalies, ("anomalyList", "resultList", "list"))
    if anom_list:
        sp = split_records_by_recency(anom_list, ("createDate", "putDate"), remove_keys=("removeDate",), status_keys=("removeReason",), months=months, ref_date=ref)
        dim_breakdown["anomalies"] = {"total": max(anom_tot, len(anom_list)), "current": sp["current_count"], "historical": sp["historical_count"], "active_in_list": sp["active_by_status"], "removed": sp["removed_by_status"]}
        if sp["current_count"] > 0:
            current_items.append({"category": "经营异常（当前在列/近12月）", "count": sp["current_count"], "label": f"当前仍在列或近12月经营异常 {sp['current_count']} 条（未移出 {sp['active_by_status']} 条）", "severity": "high"})
        if sp["historical_count"] > 0:
            historical_items.append({"category": "历史经营异常（已移出）", "count": sp["historical_count"], "latest_date": sp["latest_historical_date"], "label": f"历史已移出经营异常 {sp['historical_count']} 条"})

    # 4. Serious violations
    sv_list, sv_tot = _as_list(serious_violations, ("violationList", "resultList", "list"))
    if sv_list:
        sp = split_records_by_recency(sv_list, ("putDate", "createDate"), remove_keys=("removeDate",), months=months, ref_date=ref)
        dim_breakdown["serious_violations"] = {"total": max(sv_tot, len(sv_list)), "current": sp["current_count"], "historical": sp["historical_count"]}
        if sp["current_count"] > 0:
            current_items.append({"category": "严重违法失信（当前在列）", "count": sp["current_count"], "label": f"当前仍在列严重违法 {sp['current_count']} 条（一票否决级）", "severity": "high"})
        if sp["historical_count"] > 0:
            historical_items.append({"category": "历史严重违法（已移出）", "count": sp["historical_count"], "label": f"历史已移出严重违法 {sp['historical_count']} 条"})

    # 5. Consumption restrictions
    cr_list, cr_tot = _as_list(consumption_restrictions, ("resultList", "list"))
    if cr_list:
        sp = split_records_by_recency(cr_list, ("efLimitedPersonCasePublishTime", "efCaseCreateTime", "publishDate"), months=months, ref_date=ref)
        dim_breakdown["consumption_restrictions"] = {"total": max(cr_tot, len(cr_list)), "current": sp["current_count"], "historical": sp["historical_count"], "latest_current": sp["latest_current_date"]}
        if sp["current_count"] > 0:
            current_items.append({"category": "限制高消费（近12月）", "count": sp["current_count"], "latest_date": sp["latest_current_date"], "label": f"近12月限高令 {sp['current_count']} 条（最新 {sp['latest_current_date']}；全量 {max(cr_tot, len(cr_list))} 条）", "severity": "high"})
        if sp["historical_count"] > 0:
            historical_items.append({"category": "历史限制高消费", "count": sp["historical_count"], "latest_date": sp["latest_historical_date"], "label": f"12个月前历史限高样本 {sp['historical_count']} 条"})

    # 6. Tax arrears
    tx_list, tx_tot = _as_list(tax_arrears, ("resultList", "list"))
    if tx_list:
        sp = split_records_by_recency(tx_list, ("publishDate", "createDate"), months=months, ref_date=ref)
        dim_breakdown["tax_arrears"] = {"total": max(tx_tot, len(tx_list)), "current": sp["current_count"], "historical": sp["historical_count"], "latest_current": sp["latest_current_date"]}
        if sp["current_count"] > 0:
            current_items.append({"category": "欠税公告（近12月）", "count": sp["current_count"], "latest_date": sp["latest_current_date"], "label": f"近12月欠税公告 {sp['current_count']} 条（最新 {sp['latest_current_date']}）", "severity": "high"})
        if sp["historical_count"] > 0:
            historical_items.append({"category": "历史欠税公告", "count": sp["historical_count"], "latest_date": sp["latest_historical_date"], "label": f"12个月前历史欠税公告 {sp['historical_count']} 条"})

    # 7. Court hearings (explicit list)
    ch_list, ch_tot = _as_list(court_hearings, ("resultList", "list"))
    if ch_list:
        sp = split_records_by_recency(ch_list, ("hearingDate", "publishDate", "openTime"), case_no_keys=("relatedCaseNumber", "caseNumber"), months=months, ref_date=ref)
        dim_breakdown["court_hearings"] = {"total": max(ch_tot, len(ch_list)), "current": sp["current_count"], "historical": sp["historical_count"], "by_case_year": True}
        if sp["current_count"] > 0:
            current_items.append({"category": "开庭公告（近12月/当年案号）", "count": sp["current_count"], "label": f"近12月/当年案号开庭 {sp['current_count']} 条（样本 {len(ch_list)} 条 / 累计 {max(ch_tot, len(ch_list))} 条）", "severity": "medium"})
        if sp["historical_count"] > 0:
            historical_items.append({"category": "历史开庭公告", "count": sp["historical_count"], "label": f"历史年份开庭样本 {sp['historical_count']} 条"})

    # 8. Court announcements (explicit list)
    ca_exp, ca_tot = _as_list(court_announcements, ("resultList", "list"))
    if ca_exp:
        sp = split_records_by_recency(ca_exp, ("publishDate", "caPublishDate"), months=months, ref_date=ref)
        dim_breakdown["court_announcements"] = {"total": max(ca_tot, len(ca_exp)), "current": sp["current_count"], "historical": sp["historical_count"], "latest_current": sp["latest_current_date"]}
        if sp["current_count"] > 0:
            current_items.append({"category": "法院公告（近12月）", "count": sp["current_count"], "latest_date": sp["latest_current_date"], "label": f"近12月法院公告 {sp['current_count']} 条（最新 {sp['latest_current_date']}；累计 {max(ca_tot, len(ca_exp))} 条）", "severity": "medium"})
        if sp["historical_count"] > 0:
            historical_items.append({"category": "历史法院公告", "count": sp["historical_count"], "latest_date": sp["latest_historical_date"], "label": f"12个月前历史法院公告样本 {sp['historical_count']} 条"})

    # 9. Bankruptcy / Mortgage / IP Pledge
    bk_list, bk_tot = _as_list(bankruptcy, ("brDetailList", "resultList", "list"))
    if bk_list:
        sp = split_records_by_recency(bk_list, ("brPublishDate", "publishDate"), months=months, ref_date=ref)
        dim_breakdown["bankruptcy"] = {"total": max(bk_tot, len(bk_list)), "current": sp["current_count"], "historical": sp["historical_count"]}
        if sp["current_count"] > 0:
            current_items.append({"category": "破产重整（近12月）", "count": sp["current_count"], "label": f"近12月破产重整记录 {sp['current_count']} 条", "severity": "high"})
        if sp["historical_count"] > 0:
            historical_items.append({"category": "历史破产重整", "count": sp["historical_count"], "latest_date": sp["latest_historical_date"], "label": f"历史破产重整记录 {sp['historical_count']} 条（最新 {sp['latest_historical_date']}）"})

    for key, src, label_cn, dkeys, skeys in (
        ("chattel_mortgage", chattel_mortgage, "动产抵押", ("regDate", "mortgageRegDate", "publishDate"), ("status", "regStatus")),
        ("ip_pledge", ip_pledge, "知识产权质押", ("pledgeRegDate", "regDate", "publishDate"), ("calPatentLegalStatus", "status")),
    ):
        ml, mt = _as_list(src, ("pledgePatentList", "mortgageList", "resultList", "list"))
        if ml:
            sp = split_records_by_recency(ml, dkeys, status_keys=skeys, months=months, ref_date=ref)
            dim_breakdown[key] = {"total": max(mt, len(ml)), "current": sp["current_count"], "historical": sp["historical_count"]}
            if sp["current_count"] > 0:
                current_items.append({"category": f"{label_cn}（有效/近12月）", "count": sp["current_count"], "label": f"有效或近12月{label_cn} {sp['current_count']} 条", "severity": "medium"})
            if sp["historical_count"] > 0:
                historical_items.append({"category": f"历史{label_cn}", "count": sp["historical_count"], "label": f"历史/已注销{label_cn} {sp['historical_count']} 条"})

    has_high = any(it.get("severity") == "high" for it in current_items)
    if has_high:
        verdict = "高风险关注（存在当前存续或近12月实质红线风险）"
    elif current_items:
        verdict = "中度关注（存在近12月一般涉诉/公告动态，需核验进展）"
    elif historical_items:
        verdict = "当前清洁 · 仅存历史记录（近12月无新增实质风险，历史风险已过窗口或已移出）"
    else:
        verdict = "低风险清洁（当前及历史公开维度均未见异常或涉诉记录）"

    return {
        "cutoff_date": cut.isoformat(),
        "months": months,
        "verdict": verdict,
        "current_count": len(current_items),
        "historical_count": len(historical_items),
        "current_items": current_items,
        "historical_items": historical_items,
        "dimensions": dim_breakdown,
    }


def render_risk_dual_track_html(dual: Mapping[str, Any]) -> str:
    """Render a clean dual-column Current vs Historical risk card (omits empty blocks automatically)."""
    if not isinstance(dual, Mapping):
        return ""
    cur = dual.get("current_items") or []
    hist = dual.get("historical_items") or []
    if not cur and not hist:
        return ""
    verdict = _html.escape(str(dual.get("verdict") or ""))
    cut = _html.escape(str(dual.get("cutoff_date") or ""))

    def _li(items: Sequence[Mapping[str, Any]], empty_msg: str) -> str:
        if not items:
            return f'<li style="color:#64748b;list-style:none;">{_html.escape(empty_msg)}</li>'
        return "".join(
            f'<li style="margin-bottom:5px;line-height:1.55;"><strong>{_html.escape(str(x.get("category") or ""))}：</strong>{_html.escape(str(x.get("label") or ""))}</li>'
            for x in items
        )

    return (
        '<div class="risk-dual-track" style="margin:14px 0;padding:14px 16px;border-radius:10px;border:1px solid #dbe5f0;background:#f8fafc;">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">'
        f'<strong style="font-size:14px;color:#0f172a;">当前存续、近12个月新增及历史已结风险事项</strong>'
        f'<span style="font-size:12px;padding:2px 10px;border-radius:999px;background:#e0f2fe;color:#0369a1;font-weight:700;">窗口切分点：{cut} ｜ {verdict}</span>'
        '</div>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;">'
        '<div style="background:#fff5f5;border:1px solid #fecaca;border-left:4px solid #dc2626;border-radius:8px;padding:10px 12px;">'
        f'<div style="font-size:12.5px;font-weight:800;color:#b91c1c;margin-bottom:6px;">当前存续 / 近12个月新增风险（{len(cur)} 项 · 优先核验）</div>'
        f'<ul style="margin:0;padding-left:16px;font-size:12px;color:#1e293b;">{_li(cur, "当前存续及近12个月内未检出新增实质风险")}</ul>'
        '</div>'
        '<div style="background:#f1f5f9;border:1px solid #cbd5e1;border-left:4px solid #475569;border-radius:8px;padding:10px 12px;">'
        f'<div style="font-size:12.5px;font-weight:800;color:#334155;margin-bottom:6px;">历史已结 / 12个月前风险（{len(hist)} 项 · 背景参考）</div>'
        f'<ul style="margin:0;padding-left:16px;font-size:12px;color:#334155;">{_li(hist, "未检出12个月前历史风险记录")}</ul>'
        '</div>'
        '</div></div>'
    )
