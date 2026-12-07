#!/usr/bin/env python3
"""L3 + L4 Deep Workforce & Strategy Forensics for recruitment-skill."""
from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any, Dict, List, Mapping, Optional


def _pct_quantile(sorted_vals: List[float], q: float) -> Optional[float]:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(round((len(sorted_vals) - 1) * q))))
    return round(sorted_vals[idx], 0)


def build_recruitment_forensics(
    model: Mapping[str, Any],
    *,
    probe_result: Optional[Mapping[str, Any]] = None,
    deep_probe_enabled: bool = True,
    dry_run: bool = False,
) -> Dict[str, Any]:
    positions = list(model.get("normalized_positions") or [])
    fam_rows = list(model.get("family_breakdown") or [])
    cities = list(model.get("city_matrix") or [])
    ss_info = model.get("social_security") if isinstance(model.get("social_security"), Mapping) else {}

    total_pos = len(positions)
    mids = sorted([float(p["monthly_mid"]) for p in positions if isinstance(p.get("monthly_mid"), (int, float))])
    median_pay = round(statistics.median(mids), 0) if mids else None
    p25_pay = _pct_quantile(mids, 0.25)
    p75_pay = _pct_quantile(mids, 0.75)
    p90_pay = _pct_quantile(mids, 0.90) if len(mids) >= 5 else (round(max(mids), 0) if mids else None)

    rd_cnt = sum(int(f.get("count") or 0) for f in fam_rows if any(k in str(f.get("family") or "") for k in ("研发", "技术", "算法", "工程", "IT", "软件")))
    sales_cnt = sum(int(f.get("count") or 0) for f in fam_rows if any(k in str(f.get("family") or "") for k in ("销售", "市场", "商务", "营销")))
    mfg_cnt = sum(int(f.get("count") or 0) for f in fam_rows if any(k in str(f.get("family") or "") for k in ("生产", "供应链")))
    design_cnt = sum(int(f.get("count") or 0) for f in fam_rows if any(k in str(f.get("family") or "") for k in ("产品", "设计")))
    func_cnt = sum(int(f.get("count") or 0) for f in fam_rows if any(k in str(f.get("family") or "") for k in ("职能", "运营")))
    ops_cnt = max(0, total_pos - rd_cnt - sales_cnt)
    rd_pct = f"{(rd_cnt / total_pos * 100):.1f}%" if total_pos else "-"
    sales_pct = f"{(sales_cnt / total_pos * 100):.1f}%" if total_pos else "-"

    posture = "研发技术驱动型扩招" if total_pos >= 5 and rd_cnt / total_pos >= 0.45 else (
        "商业化/销售扩张型" if total_pos >= 5 and sales_cnt / total_pos >= 0.35 else (
            "制造/供应链扩产型" if total_pos >= 5 and mfg_cnt / total_pos >= 0.35 else "综合均衡配置"
        )
    ) if total_pos else "样本不足"

    # L3-A: City-level salary benchmark (median / P75 / premium vs company median)
    by_city: Dict[str, List[float]] = defaultdict(list)
    by_city_all: Dict[str, int] = defaultdict(int)
    for p in positions:
        c = str(p.get("city") or "-").strip()
        if not c or c == "-":
            continue
        by_city_all[c] += 1
        if isinstance(p.get("monthly_mid"), (int, float)):
            by_city[c].append(float(p["monthly_mid"]))
    city_salary_benchmark: List[Dict[str, Any]] = []
    for c, cnt in sorted(by_city_all.items(), key=lambda kv: (-kv[1], kv[0]))[:10]:
        vals = sorted(by_city.get(c) or [])
        c_med = round(statistics.median(vals), 0) if vals else None
        c_p75 = _pct_quantile(vals, 0.75)
        prem = f"{((c_med - median_pay) / median_pay * 100):+.1f}%" if (c_med is not None and median_pay and median_pay > 0) else "-"
        role_hint = "核心高薪研发中心" if (c_med and median_pay and c_med >= median_pay * 1.15) else (
            "成本洼地/交付基地" if (c_med and median_pay and c_med <= median_pay * 0.85) else "基准薪酬城市"
        )
        city_salary_benchmark.append({
            "city": c,
            "sample_count": cnt,
            "parsed_count": len(vals),
            "median_pay": f"{int(c_med):,} 元/月" if c_med is not None else "-",
            "p75_pay": f"{int(c_p75):,} 元/月" if c_p75 is not None else "-",
            "premium_vs_company": prem,
            "positioning": role_hint if c_med is not None else "缺薪资样本",
        })

    # L3-B: Family salary premium benchmark
    family_salary_benchmark: List[Dict[str, Any]] = []
    for f in fam_rows:
        fm = f.get("avg_monthly_mid")
        prem = f"{((float(fm) - median_pay) / median_pay * 100):+.1f}%" if (isinstance(fm, (int, float)) and median_pay and median_pay > 0) else "-"
        family_salary_benchmark.append({
            "family": f.get("family", "-"),
            "count": int(f.get("count") or 0),
            "share_pct": f"{f.get('share_pct', 0)}%",
            "avg_mid_pay": f"{int(round(float(fm))):,} 元/月" if isinstance(fm, (int, float)) else "-",
            "premium_vs_company": prem,
        })

    # L3-C: Sample-size confidence gate & social-security sanity check
    sample_confidence = (
        f"中置信（已解析 {len(mids)}/{total_pos} 岗）"
        if len(mids) >= 30
        else f"低置信·样本观察（仅解析 {len(mids)}/{total_pos} 岗，建议 --max-pages 5 扩样）"
    )
    ss_latest = ss_info.get("latest_count")
    hiring_velocity_note = (
        f"最近社保参保人数 {ss_latest} 人，对照在招样本 {total_pos} 岗（需结合历史全量在招数判断净扩编幅度）"
        if isinstance(ss_latest, (int, float)) and ss_latest > 0
        else f"社保参保基数未披露，当前基于 {total_pos} 条在招样本观察组织结构"
    )

    top_city_share = f"{cities[0]['city']}（{cities[0]['share_pct']}%）" if cities else "-"

    l4_cross: List[Dict[str, str]] = []
    if deep_probe_enabled:
        if dry_run and not probe_result:
            probe_result = {
                "probed": True,
                "risk_score": "85",
                "labor_dispute_samples": 1,
                "hearing_samples": 12,
                "executed_count": 0,
                "patent_total": 180,
                "invention_grant_count": 48,
            }
        pr = dict(probe_result or {})
        if pr.get("probed"):
            ld = int(pr.get("labor_dispute_samples") or 0)
            hr_n = int(pr.get("hearing_samples") or 0)
            ex = int(pr.get("executed_count") or 0)
            ld_ratio = (ld / hr_n) if hr_n > 0 else 0.0
            # Causal alignment: labor dispute severity depends ONLY on labor disputes, NOT generic civil executions
            if ld >= 3 or (hr_n >= 5 and ld_ratio >= 0.20):
                labor_sev = "高关注"
            elif ld >= 1:
                labor_sev = "中关注"
            else:
                labor_sev = "提示参考"
            ex_note = f"（另检出一般民事被执行 {ex} 条，非劳资专项，仅作主体综合信用参考）" if ex > 0 else ""
            l4_cross.append({
                "dimension": "劳资争议与用工合规校验",
                "signal": f"近样本开庭 {hr_n} 条中含劳动/劳务争议 {ld} 条（占比 {ld_ratio * 100:.1f}%）{ex_note}",
                "severity": labor_sev,
                "note": "仅依据劳动/劳务/竞业类案由定级劳资风险，注意区分，不宜直接将一般商事被执行直接归因为劳资摩擦。",
            })
            l4_cross.append({
                "dimension": "研发招聘热度 vs 专利存量匹配",
                "signal": f"样本研发/技术岗占比 {rd_pct}（{rd_cnt}/{total_pos} 岗）｜公开专利总量 {pr.get('patent_total', 0)} 件（发明授权 {pr.get('invention_grant_count', 0)} 件）",
                "severity": "提示参考",
                "note": "结合准确分类后的研发岗位占比与发明授权积累交叉研判技术护城河投入。",
            })

    return {
        "deep_probe_enabled": bool(deep_probe_enabled),
        "dry_run": bool(dry_run),
        "methodology": "L3 精准岗位族拆分、薪酬分位（P25/中位/P75/P90）、城市薪酬溢价对标与社保口径核验" + (" + L4 因果对齐的劳资争议与专利匹配校验。" if deep_probe_enabled else "。"),
        "sample_confidence": sample_confidence,
        "hiring_velocity_note": hiring_velocity_note,
        "city_salary_benchmark": city_salary_benchmark,
        "family_salary_benchmark": family_salary_benchmark,
        "summary_kpis": {
            "rd_share_pct": rd_pct,
            "sales_share_pct": sales_pct,
            "mfg_count": mfg_cnt,
            "design_count": design_cnt,
            "func_count": func_cnt,
            "ops_count": ops_cnt,
            "hiring_posture": posture,
            "p25_monthly_pay": f"{int(p25_pay):,} 元/月" if p25_pay is not None else "-",
            "median_monthly_pay": f"{int(median_pay):,} 元/月" if median_pay is not None else "-",
            "p75_monthly_pay": f"{int(p75_pay):,} 元/月" if p75_pay is not None else "-",
            "p90_monthly_pay": f"{int(p90_pay):,} 元/月" if p90_pay is not None else "-",
            "top_city_focus": top_city_share,
            "l4_checks": len(l4_cross),
        },
        "l4_cross_checks": l4_cross,
    }
