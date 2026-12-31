#!/usr/bin/env python3
"""Deterministic labor-cost estimation & commercial-posture model for recruitment-skill."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Mapping, Optional, Sequence

# Ordered by specificity so functional/sales/manufacturing/design roles are NEVER swallowed by generic "工程师"/"技术"
_FAMILY_RULES = [
    ("职能与运营", (
        "hrbp", "财经bp", "财务bp", "人力资源", "人力", "招聘", "薪酬", "绩效", "培训", "组织发展",
        "财务", "财经", "会计", "出纳", "税务", "审计", "法务", "合规", "内控", "风控", "证券", "董秘",
        "行政", "总助", "秘书", "文员", "后勤", "客服", "客户支持", "翻译", "面点师", "厨师", "餐饮",
        "司机", "安保", "物业", "法务专员", "hr",
    )),
    ("销售与市场", (
        "伙伴销售", "大客户销售", "销售", "商务", "客户经理", "大客户", "渠道", "售前", "解决方案",
        "市场", "品牌", "公关", "营销", "推广", "增长", "外贸", "跨境", "出海", "招商", "客户成功",
        "商业化", "区域经理", "业务拓展", "bd", "ka",
    )),
    ("生产与供应链", (
        "供应链", "采购", "物流", "仓储", "关务", "生产", "制造", "工艺", "质量", "品控", "质检",
        "暖通", "机电", "装配", "车间", "厂长", "计划", "物控", "施工", "设备维修", "环安", "安全管理",
        "交付管理", "工程交付", "ehs", "pmc", "qc", "qa", "sqe", "ie", "me",
    )),
    ("产品与设计", (
        "产品经理", "产品总监", "产品规划", "产品策划", "产品运营", "cmf", "工业设计", "交互设计",
        "视觉设计", "平面设计", "美工", "设计总监", "设计师", "体验设计", "ui", "ux",
    )),
    ("研发与技术", (
        "算法", "研发", "开发", "架构", "软件", "硬件", "嵌入式", "芯片", "集成电路", "模拟ic", "数字ic",
        "前端", "后端", "全栈", "大数据", "数据开发", "数据分析", "数据科学", "大模型", "视觉算法", "机器人",
        "控制系统", "电气系统", "通信", "射频", "天线", "光学", "材料研发", "电池研发", "电芯", "研究工程师",
        "科学家", "测试开发", "软件测试", "自动化测试", "运维", "安全研发", "网络安全", "云计算", "技术专家",
        "工程师", "ai", "ic", "fpga", "soc", "asic", "cto", "sre", "devops", "c++", "java", "python",
    )),
]

_ASCII_WORD_CACHE: Dict[str, re.Pattern[str]] = {}


def _token_hit(text: str, tok: str) -> bool:
    if tok.isascii() and tok.replace("+", "").isalnum():
        pat = _ASCII_WORD_CACHE.get(tok)
        if pat is None:
            pat = re.compile(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", re.I)
            _ASCII_WORD_CACHE[tok] = pat
        return bool(pat.search(text))
    return tok in text

_TIER1 = {"北京", "上海", "广州", "深圳"}
_NEW_TIER1 = {"成都", "杭州", "重庆", "武汉", "苏州", "西安", "南京", "长沙", "天津", "郑州", "东莞", "青岛", "宁波", "合肥", "佛山"}
_TIER2 = {"无锡", "厦门", "福州", "济南", "沈阳", "大连", "哈尔滨", "长春", "昆明", "贵阳", "南宁", "海口", "石家庄", "太原", "南昌", "常州", "南通", "温州", "泉州", "嘉兴", "珠海", "惠州", "中山", "徐州", "绍兴", "金华", "台州"}

_FOREIGN_OR_NON_MONTHLY = re.compile(
    r"币种未注明|币种：|[≥≤]|以上|以下|起薪|日薪|时薪|周薪|/天|/日|/小时|/周|美元|港元|欧元|日元|韩元|加元|澳元|英镑|瑞郎|新元|台币|USD|HKD|EUR|JPY|KRW|CAD|AUD|GBP|CHF|SGD|TWD|\$",
    re.I,
)


def _num(val: Any) -> Optional[float]:
    try:
        if isinstance(val, bool) or val is None:
            return None
        return float(val)
    except (TypeError, ValueError):
        return None


def classify_job_family(title: str, keywords: Sequence[str] = ()) -> str:
    """Classify a single job row by its own title first (never polluted by company-wide keyword clouds)."""
    title_text = str(title or "").strip().casefold()
    if title_text and title_text != "-":
        for family, tokens in _FAMILY_RULES:
            if any(_token_hit(title_text, tok) for tok in tokens):
                return family
    if keywords:
        kw_text = " ".join(str(k) for k in keywords if k).casefold()
        for family, tokens in _FAMILY_RULES:
            if any(_token_hit(kw_text, tok) for tok in tokens):
                return family
    return "其他/通用"


def classify_city_tier(city: str) -> str:
    c = (city or "").strip().removesuffix("市")
    if not c or c == "-":
        return "城市未知"
    if any(c.startswith(t) for t in _TIER1):
        return "一线城市"
    if any(c.startswith(t) for t in _NEW_TIER1):
        return "新一线城市"
    if any(c.startswith(t) for t in _TIER2):
        return "二线城市"
    return "三线及其他"


def _extract_months(text: str) -> int:
    m = re.search(r"(\d{2})\s*薪", text)
    if m:
        val = int(m.group(1))
        if 12 <= val <= 24:
            return val
    return 12


def parse_salary_band(raw: Any) -> Dict[str, Any]:
    """Parse monthly CNY salary interval safely without fabricating missing currency/bounds."""
    if isinstance(raw, dict):
        currency = str(raw.get("coinType") or raw.get("currency") or "").strip()
        lo = _num(raw.get("min") if raw.get("min") is not None else raw.get("minSalary"))
        hi = _num(raw.get("max") if raw.get("max") is not None else raw.get("maxSalary"))
        if currency and currency.upper() in ("CNY", "RMB", "人民币", "¥") and lo is not None and hi is not None:
            lo_m = lo * 1000.0 if lo < 1000 else lo
            hi_m = hi * 1000.0 if hi < 1000 else hi
            if lo_m > hi_m:
                lo_m, hi_m = hi_m, lo_m
            mid_m = (lo_m + hi_m) / 2.0
            return {
                "raw_text": f"{lo_m:,.0f}-{hi_m:,.0f} 元/月",
                "currency": "人民币",
                "months_per_year": 12,
                "monthly_min": round(lo_m, 2),
                "monthly_max": round(hi_m, 2),
                "monthly_mid": round(mid_m, 2),
                "annual_min_wan": round(lo_m * 12 / 10000.0, 2),
                "annual_max_wan": round(hi_m * 12 / 10000.0, 2),
                "parsed": True,
            }
        raw_str = str(raw.get("origin") or raw)
        return {
            "raw_text": raw_str,
            "currency": currency or "未注明",
            "months_per_year": 12,
            "monthly_min": None,
            "monthly_max": None,
            "monthly_mid": None,
            "annual_min_wan": None,
            "annual_max_wan": None,
            "parsed": False,
        }

    text = str(raw or "").strip()
    if not text or text == "-" or _FOREIGN_OR_NON_MONTHLY.search(text):
        return {
            "raw_text": text or "-",
            "currency": "外币/非月薪/未注明" if text and text != "-" else "-",
            "months_per_year": 12,
            "monthly_min": None,
            "monthly_max": None,
            "monthly_mid": None,
            "annual_min_wan": None,
            "annual_max_wan": None,
            "parsed": False,
        }

    months = _extract_months(text)
    is_annual = bool(re.search(r"年薪|万年|/年", text))
    # Match e.g. "20K-35K", "15k-25k·14薪", "18000-30000元/月", "30万到50万年薪"
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*([kK千万])?\s*(?:[-~～至到]\s*(\d+(?:\.\d+)?)\s*([kK千万])?)?",
        text,
    )
    if not m:
        return {
            "raw_text": text,
            "currency": "人民币",
            "months_per_year": months,
            "monthly_min": None,
            "monthly_max": None,
            "monthly_mid": None,
            "annual_min_wan": None,
            "annual_max_wan": None,
            "parsed": False,
        }
    n1, u1, n2, u2 = m.groups()
    v1 = float(n1)
    v2 = float(n2) if n2 is not None else v1
    unit = (u2 or u1 or "").lower()
    if unit == "k" or unit == "千":
        v1 *= 1000.0
        v2 *= 1000.0
    elif unit == "万":
        v1 *= 10000.0
        v2 *= 10000.0
    elif v1 < 500 and v2 < 500:
        # e.g., "18-30" without explicit unit when already stripped? Treat as K only if K present elsewhere
        if re.search(r"[kK千]", text):
            v1 *= 1000.0
            v2 *= 1000.0
        elif "万" in text:
            v1 *= 10000.0
            v2 *= 10000.0
        else:
            return {
                "raw_text": text,
                "currency": "未注明单位",
                "months_per_year": months,
                "monthly_min": None,
                "monthly_max": None,
                "monthly_mid": None,
                "annual_min_wan": None,
                "annual_max_wan": None,
                "parsed": False,
            }
    if is_annual:
        lo_m, hi_m = v1 / 12.0, v2 / 12.0
    else:
        lo_m, hi_m = v1, v2
    if lo_m > hi_m:
        lo_m, hi_m = hi_m, lo_m
    mid_m = (lo_m + hi_m) / 2.0
    return {
        "raw_text": text,
        "currency": "人民币",
        "months_per_year": months,
        "monthly_min": round(lo_m, 2),
        "monthly_max": round(hi_m, 2),
        "monthly_mid": round(mid_m, 2),
        "annual_min_wan": round(lo_m * months / 10000.0, 2),
        "annual_max_wan": round(hi_m * months / 10000.0, 2),
        "parsed": True,
    }


def _parse_int_opt(val: Any) -> Optional[int]:
    if val in (None, "", "-") or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return int(val)
    s = str(val).strip().replace(",", "")
    if re.fullmatch(r"\d+", s):
        return int(s)
    return None


def _is_undisclosed_label(val: Any) -> bool:
    s = str(val or "").strip()
    return any(tok in s for tok in ("不公示", "未公示", "未披露", "未公开"))


def _extract_social_security(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, Mapping) or not raw or raw.get("_error"):
        return {"available": False, "note": "未查询或公开年报暂未披露社保信息", "arrears_flag": False, "arrears_display": "-"}
    # Accept either raw API dict or list inside data
    rec = raw.get("data") if isinstance(raw.get("data"), Mapping) else raw
    if not isinstance(rec, Mapping) or not any(
        rec.get(k) not in (None, "", "-")
        for k in ("year", "oldAgeInsuranceNum", "medicalInsuranceNum", "unemploymentInsuranceNum", "employmentInjuryInsuranceNum", "maternityInsuranceNum")
    ):
        return {"available": False, "note": "企业年报未披露或未选择公布社保参保数据", "arrears_flag": False, "arrears_display": "-"}

    arrears_keys = (
        "oldAgeInsuranceArrears", "medicalInsuranceArrears", "unemploymentInsuranceArrears",
        "employmentInjuryInsuranceArrears", "maternityInsuranceArrears",
    )
    arrears_vals = [str(rec.get(k) or "").strip() for k in arrears_keys if rec.get(k) not in (None, "", "-")]
    zero_tokens = {"0", "0.0", "0.00", "0元", "0万元", "0.00万元", "无", "无欠缴"}
    has_undisclosed_arrears = bool(arrears_vals) and all(_is_undisclosed_label(v) for v in arrears_vals)
    real_arrears = [
        v for v in arrears_vals
        if v not in zero_tokens and not _is_undisclosed_label(v)
    ]
    arrears_flag = bool(real_arrears)
    if arrears_flag:
        arrears_display = "存在欠缴（需核验）"
    elif has_undisclosed_arrears:
        arrears_display = "企业选择不公示"
    elif arrears_vals:
        arrears_display = "无欠缴"
    else:
        arrears_display = "-"

    old_age_int = _parse_int_opt(rec.get("oldAgeInsuranceNum"))
    base_raw = rec.get("oldAgeInsuranceBase")
    base_display = "企业选择不公示" if _is_undisclosed_label(base_raw) else (str(base_raw).strip() if base_raw not in (None, "") else "-")
    return {
        "available": True,
        "year": str(rec.get("year") or "-"),
        "old_age_num": rec.get("oldAgeInsuranceNum"),
        "old_age_num_int": old_age_int,
        "latest_count": old_age_int,
        "medical_num": rec.get("medicalInsuranceNum"),
        "unemployment_num": rec.get("unemploymentInsuranceNum"),
        "injury_num": rec.get("employmentInjuryInsuranceNum"),
        "maternity_num": rec.get("maternityInsuranceNum"),
        "old_age_base": base_display,
        "medical_base": "企业选择不公示" if _is_undisclosed_label(rec.get("medicalInsuranceBase")) else (rec.get("medicalInsuranceBase") or "-"),
        "arrears_flag": arrears_flag,
        "arrears_display": arrears_display,
        "base_undisclosed": _is_undisclosed_label(base_raw),
        "raw": dict(rec),
    }


def _extract_business_scale(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, Mapping) or not raw or raw.get("_error"):
        return {"available": False, "enterprise_scale": "-", "annual_turnover": "-"}
    rec = raw.get("data") if isinstance(raw.get("data"), Mapping) else raw
    scale = str(rec.get("enterpriseScale") or "-")
    turnover = str(rec.get("annualTurnover") or "-")
    return {
        "available": (scale != "-" or turnover != "-"),
        "enterprise_scale": scale,
        "annual_turnover": turnover,
    }


def build_labor_cost_model(
    report: Mapping[str, Any],
    *,
    social_security: Any = None,
    business_scale: Any = None,
    social_security_enabled: Optional[bool] = None,
    deep_probe_enabled: Optional[bool] = None,
) -> Dict[str, Any]:
    """Assemble structured labor-cost estimation & commercial-posture intelligence from report facts."""
    core = report.get("core_analysis") or {}
    ds_en = ((report.get("data_source") or {}).get("enabled_modules")) or {}
    ss_on = bool(ds_en.get("social_security_enabled", True)) if social_security_enabled is None else bool(social_security_enabled)
    deep_on = bool(ds_en.get("deep_probe_enabled", True)) if deep_probe_enabled is None else bool(deep_probe_enabled)
    existing = core.get("labor_cost_model") if isinstance(core.get("labor_cost_model"), Mapping) else {}
    if ss_on:
        ss_info = _extract_social_security(social_security if social_security is not None else existing.get("social_security_raw"))
        bs_info = _extract_business_scale(business_scale if business_scale is not None else existing.get("business_scale_raw"))
    else:
        ss_info = {"available": False, "note": "", "arrears_flag": False, "arrears_display": "-"}
        bs_info = {"available": False, "enterprise_scale": "-", "annual_turnover": "-"}

    raw_rows = core.get("job_records") or core.get("demand_details") or core.get("salary_records") or []
    pos_keywords = core.get("position_keywords") or []
    normalized: List[Dict[str, Any]] = []
    for idx, row in enumerate(raw_rows, 1):
        if not isinstance(row, Mapping):
            continue
        title = str(row.get("职位名称") or row.get("职位") or "-").strip()
        city = str(row.get("城市") or "-").strip()
        channel = str(row.get("渠道") or "-").strip()
        pub_date = str(row.get("发布日期") or "-").strip()
        salary_raw = row.get("薪酬") or "-"
        if title == "-" and city == "-" and salary_raw == "-":
            continue
        parsed = parse_salary_band(salary_raw)
        row_hint = [str(row.get("职能") or row.get("岗位类型") or "").strip()]
        family = classify_job_family(title, [x for x in row_hint if x and x != "-"])
        tier = classify_city_tier(city)
        normalized.append({
            "index": idx,
            "title": title,
            "family": family,
            "city": city,
            "city_tier": tier,
            "channel": channel,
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
        })

    total_sample = len(normalized)
    parsed_rows = [r for r in normalized if r["parsed"] and r["monthly_mid"] is not None]
    parsed_cnt = len(parsed_rows)

    fam_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    city_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in normalized:
        fam_groups[r["family"]].append(r)
        city_groups[r["city"]].append(r)

    family_breakdown: List[Dict[str, Any]] = []
    for fam, items in sorted(fam_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        p_items = [x for x in items if x["parsed"] and x["monthly_min"] is not None]
        avg_min = round(sum(x["monthly_min"] for x in p_items) / len(p_items), 2) if p_items else None
        avg_max = round(sum(x["monthly_max"] for x in p_items) / len(p_items), 2) if p_items else None
        avg_mid = round(sum(x["monthly_mid"] for x in p_items) / len(p_items), 2) if p_items else None
        month_min_wan = round(sum(x["monthly_min"] for x in p_items) / 10000.0, 2) if p_items else None
        month_max_wan = round(sum(x["monthly_max"] for x in p_items) / 10000.0, 2) if p_items else None
        ann_min_wan = round(sum(x["annual_min_wan"] for x in p_items), 2) if p_items else None
        ann_max_wan = round(sum(x["annual_max_wan"] for x in p_items), 2) if p_items else None
        share_pct = round(len(items) / total_sample * 100, 1) if total_sample else 0.0
        family_breakdown.append({
            "family": fam,
            "count": len(items),
            "parsed_count": len(p_items),
            "share_pct": share_pct,
            "avg_monthly_min": avg_min,
            "avg_monthly_max": avg_max,
            "avg_monthly_mid": avg_mid,
            "sample_monthly_budget_min_wan": month_min_wan,
            "sample_monthly_budget_max_wan": month_max_wan,
            "sample_annual_budget_min_wan": ann_min_wan,
            "sample_annual_budget_max_wan": ann_max_wan,
            "sample_titles": [x["title"] for x in items[:3]],
        })

    city_matrix: List[Dict[str, Any]] = []
    for city, items in sorted(city_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if city == "-":
            continue
        p_items = [x for x in items if x["parsed"] and x["monthly_mid"] is not None]
        avg_mid = round(sum(x["monthly_mid"] for x in p_items) / len(p_items), 2) if p_items else None
        month_mid_wan = round(sum(x["monthly_mid"] for x in p_items) / 10000.0, 2) if p_items else None
        top_fam = Counter(x["family"] for x in items).most_common(1)[0][0] if items else "-"
        city_matrix.append({
            "city": city,
            "tier": classify_city_tier(city),
            "count": len(items),
            "parsed_count": len(p_items),
            "share_pct": round(len(items) / total_sample * 100, 1) if total_sample else 0.0,
            "avg_monthly_mid": avg_mid,
            "sample_monthly_mid_wan": month_mid_wan,
            "top_family": top_fam,
        })

    # Commercial posture signals strictly grounded in observed data
    signals: List[Dict[str, Any]] = []
    if family_breakdown:
        top_f = family_breakdown[0]
        signals.append({
            "signal": f"核心用人倾斜：{top_f['family']}",
            "evidence": f"在招样本 {total_sample} 条中，{top_f['family']}占 {top_f['count']} 条（约 {top_f['share_pct']}%），代表岗位：{'、'.join(top_f['sample_titles'])}",
            "interpretation": "反映当前公开招聘样本的重点补员序列；受采集页数与岗位曝光口径限制，不代表在职全员编制比例。",
        })
    rd_items = fam_groups.get("研发与技术", [])
    sales_items = fam_groups.get("销售与市场", [])
    if rd_items:
        signals.append({
            "signal": "技术与产品研发投入信号",
            "evidence": f"公开样本命中 {len(rd_items)} 个研发与技术岗位（{'、'.join(x['title'] for x in rd_items[:3])}）",
            "interpretation": (
                "表明存在技术产品研发或工程交付人力需求，可结合专利/资质维度进一步交叉验证。"
                if deep_on
                else "表明存在技术产品研发或工程交付人力需求，可结合项目排期与业务推进节奏进一步核实。"
            ),
        })
    if sales_items:
        signals.append({
            "signal": "市场开拓与商业化扩编信号",
            "evidence": f"公开样本命中 {len(sales_items)} 个销售与市场岗位（{'、'.join(x['title'] for x in sales_items[:3])}）",
            "interpretation": "反映企业当前存在市场拓客或渠道推广人力配置需求。",
        })
    overseas_hits = [r for r in normalized if any(k in r["title"].lower() for k in ("出海", "海外", "外贸", "跨境", "英文", "日语", "全球"))]
    if overseas_hits:
        signals.append({
            "signal": "海外拓展 / 跨境业务人力线索",
            "evidence": f"在招岗位含涉外/出海关键词 {len(overseas_hits)} 条（{'、'.join(x['title'] for x in overseas_hits[:3])}）",
            "interpretation": "提示存在跨境或海外市场支持需求，建议结合海关或海外网店核实。",
        })
    city_dist = core.get("city_dist") or []
    profile_cities = len([c for c in city_dist if isinstance(c, Mapping) and c.get("城市")])
    if len(city_matrix) > 1 or profile_cities > 1:
        known_c = [c["city"] for c in city_matrix[:4]] or [str(c.get("城市")) for c in city_dist[:4] if isinstance(c, Mapping)]
        signals.append({
            "signal": "跨城多点用工布局",
            "evidence": f"样本覆盖 {len(city_matrix)} 个城市（画像分布 {profile_cities} 个城市），主要分布：{'、'.join(known_c)}",
            "interpretation": "可能存在总部研发+区域销售/制造基地分层布局特征；注意区分样本分布与画像城市汇总口径。",
        })
    if ss_on and ss_info.get("available"):
        signals.append({
            "signal": f"工商年报披露的参保情况（{ss_info['year']}年报）",
            "evidence": f"养老保险参保 {ss_info.get('old_age_num', '-')} 人、医疗保险 {ss_info.get('medical_num', '-')} 人",
            "interpretation": "年报社保反映历史上报参保底座，与当前在招岗位属于不同时点与口径，应分列对照。",
        })

    sample_mid_avg = round(sum(r["monthly_mid"] for r in parsed_rows) / parsed_cnt, 2) if parsed_cnt else None
    sample_month_min_wan = round(sum(r["monthly_min"] for r in parsed_rows) / 10000.0, 2) if parsed_cnt else None
    sample_month_max_wan = round(sum(r["monthly_max"] for r in parsed_rows) / 10000.0, 2) if parsed_cnt else None
    sample_annual_min_wan = round(sum(r["annual_min_wan"] for r in parsed_rows), 2) if parsed_cnt else None
    sample_annual_max_wan = round(sum(r["annual_max_wan"] for r in parsed_rows), 2) if parsed_cnt else None

    return {
        "methodology_note": (
            "本模型基于本次采集的公开在招岗位薪资区间测算显性新增/替换人力预算刻度（非企业全员实发工资总额）；"
            "未注明人民币/币种或按日/小时计薪岗位不纳入月薪汇总"
            + ("；年报社保与企业规模来源为独立公开登记口径。" if ss_on else "。")
        ),
        "summary_kpis": {
            "sample_positions": total_sample,
            "parsed_salary_positions": parsed_cnt,
            "sample_monthly_mid_avg": sample_mid_avg,
            "sample_monthly_budget_min_wan": sample_month_min_wan,
            "sample_monthly_budget_max_wan": sample_month_max_wan,
            "sample_annual_budget_min_wan": sample_annual_min_wan,
            "sample_annual_budget_max_wan": sample_annual_max_wan,
            "top_family": family_breakdown[0]["family"] if family_breakdown else "-",
            "sample_city_count": len(city_matrix),
            "social_security_old_age": ss_info.get("old_age_num") if (ss_on and ss_info.get("available")) else None,
            "enterprise_scale": bs_info.get("enterprise_scale") if ss_on else None,
        },
        "family_breakdown": family_breakdown,
        "city_matrix": city_matrix,
        "profile_city_dist": list(city_dist),
        "profile_salary_dist": list(core.get("salary_dist") or []),
        "commercial_posture_signals": signals,
        "social_security": ss_info,
        "business_scale": bs_info,
        "normalized_positions": normalized,
    }
