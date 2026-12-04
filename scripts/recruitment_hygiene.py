#!/usr/bin/env python3
"""First-step MCP data hygiene (dedup, salary outlier detection, date normalization) for recruitment-skill."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Mapping, Sequence, Tuple

_SENTINELS = {"", "-", "—", "--", "null", "none", "n/a", "暂无", "无", "未知"}


def norm_key(val: Any) -> str:
    if val in (None, ""):
        return ""
    s = str(val).strip().replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return "" if s.casefold() in _SENTINELS else s.casefold()


def clean_job_records(records: Sequence[Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    raw_count = 0
    dedup_removed = 0
    seen: set[Tuple[str, str, str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    anomalies: List[Dict[str, str]] = []
    now_year = dt.datetime.now().year

    for raw in records:
        if not isinstance(raw, Mapping):
            continue
        raw_count += 1
        row = dict(raw)
        title = str(row.get("职位名称") or row.get("jobTitle") or row.get("title") or "").strip()
        city = str(row.get("工作城市") or row.get("city") or row.get("workCity") or "").strip()
        pub = str(row.get("发布日期") or row.get("publishDate") or row.get("date") or "").strip()
        sal = str(row.get("薪资") or row.get("原始薪酬") or row.get("salary") or "").strip()

        sig = (norm_key(title), norm_key(city), norm_key(pub), norm_key(sal))
        if any(sig):
            if sig in seen:
                dedup_removed += 1
                continue
            seen.add(sig)

        if pub:
            m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", pub)
            if m:
                y = int(m.group(1))
                if y < 2000 or y > now_year + 2:
                    anomalies.append({"dataset": "招聘职位明细", "item": title[:30] or "-", "issue": f"发布年份异常({pub})"})

        # Check inverted or absurd monthly salary ranges (e.g. 50K-10K or > 500K/mo)
        sm = re.findall(r"(\d+(?:\.\d+)?)\s*([kK千万])?", sal)
        if len(sm) >= 2:
            vals = []
            for num_s, unit in sm[:2]:
                v = float(num_s)
                if unit in ("k", "K", "千"):
                    v *= 1000.0
                elif unit == "万":
                    v *= 10000.0
                vals.append(v)
            if vals[0] > vals[1] and vals[1] > 0:
                anomalies.append({"dataset": "招聘职位明细", "item": title[:30] or "-", "issue": f"薪资上下限倒挂({sal})"})
            elif max(vals) > 500_000:
                anomalies.append({"dataset": "招聘职位明细", "item": title[:30] or "-", "issue": f"极端异常高薪({sal})"})

        cleaned.append(row)

    parts = [f"核查招聘原始岗位 {raw_count} 条，清洗后有效 {len(cleaned)} 条"]
    if dedup_removed:
        parts.append(f"去重剔除 {dedup_removed} 条")
    if anomalies:
        parts.append(f"标注薪资/日期异常 {len(anomalies)} 处")
    return cleaned, {
        "raw_records": raw_count,
        "dedup_removed": dedup_removed,
        "clean_records": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:10],
        "summary_text": "；".join(parts) + "。",
    }
