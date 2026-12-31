#!/usr/bin/env python3
"""Generate the 5-Sheet labor-cost & commercial-posture Excel workbook for recruitment-skill."""
from __future__ import annotations

import math
import pathlib
import unicodedata
from typing import Any, Mapping

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from labor_cost_model import build_labor_cost_model

_NAVY_FILL = PatternFill("solid", fgColor="FF0B3768")
_SUB_FILL = PatternFill("solid", fgColor="FFE8F1FA")
_WHITE_FILL = PatternFill("solid", fgColor="FFFFFFFF")
_ZEBRA_FILL = PatternFill("solid", fgColor="FFF8FBFF")
_ACCENT_FILL = PatternFill("solid", fgColor="FFDCFCE7")
_WARN_FILL = PatternFill("solid", fgColor="FFFEF3C7")

_HEADER_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFFFF")
_TITLE_FONT = Font(name="PingFang SC", size=13, bold=True, color="FF0B3768")
_SEC_FONT = Font(name="PingFang SC", size=11, bold=True, color="FF0B3768")
_BODY_FONT = Font(name="PingFang SC", size=10, color="FF1E293B")
_BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF0F172A")
_MUTED_FONT = Font(name="PingFang SC", size=9, color="FF64748B")

_THIN = Side(style="thin", color="FFCBD5E1")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _vw(text: str) -> float:
    return sum(2.05 if unicodedata.east_asian_width(ch) in ("W", "F") else 1.0 for ch in text)


def _lines(text: str, width: float) -> int:
    if not text:
        return 1
    usable = max(8.0, width - 2.5)
    return max(1, sum(max(1, math.ceil((_vw(ln) * 1.08) / usable)) for ln in str(text).split("\n")))


def _style_grid(ws, hrow: int, srow: int, erow: int, widths: dict[int, float],
                *, wrap_cols: set[int] | None = None, center_cols: set[int] | None = None,
                total_row: int | None = None) -> None:
    wrap_cols = wrap_cols or set()
    center_cols = center_cols or set()
    ws.row_dimensions[hrow].height = 28
    for c, w in widths.items():
        ws.column_dimensions[get_column_letter(c)].width = w
        hc = ws.cell(row=hrow, column=c)
        hc.fill = _NAVY_FILL
        hc.font = _HEADER_FONT
        hc.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        hc.border = _BORDER
    for r in range(srow, erow + 1):
        is_total = (total_row is not None and r == total_row)
        zebra = (r - srow) % 2 == 1
        max_ln = 1
        for c, w in widths.items():
            cell = ws.cell(row=r, column=c)
            cell.fill = _SUB_FILL if is_total else (_ZEBRA_FILL if zebra else _WHITE_FILL)
            cell.font = _BOLD_FONT if is_total or c == 1 else _BODY_FONT
            horiz = "center" if c in center_cols else ("right" if isinstance(cell.value, (int, float)) else "left")
            cell.alignment = Alignment(horizontal=horiz, vertical="top" if c in wrap_cols else "center", wrap_text=(c in wrap_cols))
            cell.border = _BORDER
            if c in wrap_cols and cell.value is not None:
                max_ln = max(max_ln, _lines(str(cell.value), w))
        ws.row_dimensions[r].height = max(22, min(120, max_ln * 15 + 8))


def build_labor_cost_workbook(report: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    """Build the 5-Sheet Excel workbook from a report payload."""
    core = report.get("core_analysis") or {}
    model = core.get("labor_cost_model") if isinstance(core.get("labor_cost_model"), Mapping) else build_labor_cost_model(report)
    subject = report.get("subject") or {}
    enterprise = subject.get("enterprise") or subject.get("match_raw") or "目标企业"
    kpis = model.get("summary_kpis") or {}

    wb = openpyxl.Workbook()

    # Sheet 1: 用工成本与商业态势总览
    ws1 = wb.active
    ws1.title = "用工成本与商业态势总览"
    ws1.views.sheetView[0].showGridLines = True
    ws1["A1"] = f"{enterprise} — 用工成本测算与商业态势总览"
    ws1["A1"].font = _TITLE_FONT
    ws1["A2"] = str(model.get("methodology_note") or "")
    ws1["A2"].font = _MUTED_FONT
    ws1["A2"].alignment = Alignment(wrap_text=True)
    ws1.merge_cells("A1:E1")
    ws1.merge_cells("A2:E2")
    ws1.row_dimensions[2].height = 32

    ws1["A4"] = "一、核心用工成本与口径指标"
    ws1["A4"].font = _SEC_FONT
    for idx, h in enumerate(["核心指标", "测算/返回数值", "单位/口径", "说明与证据边界"], 1):
        ws1.cell(row=5, column=idx, value=h)
    month_budget_str = (
        f"约 {kpis.get('sample_monthly_budget_min_wan')}–{kpis.get('sample_monthly_budget_max_wan')}"
        if kpis.get("sample_monthly_budget_min_wan") is not None else "暂无可解析人民币样本"
    )
    annual_budget_str = (
        f"约 {kpis.get('sample_annual_budget_min_wan')}–{kpis.get('sample_annual_budget_max_wan')}"
        if kpis.get("sample_annual_budget_min_wan") is not None else "暂无可解析人民币样本"
    )
    ds_en = ((report.get("data_source") or {}).get("enabled_modules")) or {}
    ss_on = bool(ds_en.get("social_security_enabled", True))
    deep_on = bool(ds_en.get("deep_probe_enabled", True))
    kpi_rows = [
        ("本次纳入测算岗位样本数", kpis.get("sample_positions", 0), "条", "本次累计取得并分析的公开在招岗位样本总数"),
        ("可解析人民币月薪岗位数", kpis.get("parsed_salary_positions", 0), "条", "排除外币、未注明币种及日/时薪口径后的有效样本"),
        ("样本岗位月薪中枢均值", kpis.get("sample_monthly_mid_avg") if kpis.get("sample_monthly_mid_avg") is not None else "-", "元/月", "按可解析岗位月薪上下限均值推算"),
        ("样本月度显性用工预算区间", month_budget_str, "万元/月", "仅反映本次采集在招岗位样本月薪加总刻度，非全员实发工资"),
        ("样本年化显性用工预算区间", annual_budget_str, "万元/年", "按显式发薪月数（默认12薪）估算的年度显性人力成本区间"),
        ("主力招聘岗位序列", kpis.get("top_family", "-"), "分类", "按岗位名称语义归类的最大占比岗位族"),
        ("样本覆盖城市数", kpis.get("sample_city_count", 0), "个", "本次有城市记录的样本覆盖城市数量"),
    ]
    if ss_on:
        kpi_rows.extend([
            ("企业人员规模（官方口径）", kpis.get("enterprise_scale", "-"), "人", "公开工商/经营规模披露区间，未披露时为-"),
            ("年报养老参保人数（官方口径）", kpis.get("social_security_old_age") if kpis.get("social_security_old_age") is not None else "未查询/未披露", "人", "来自工商年报独立口径，不可与在招岗位直接相减"),
        ])
    for off, krow in enumerate(kpi_rows, start=6):
        for c, v in enumerate(krow, 1):
            ws1.cell(row=off, column=c, value=v)
    _style_grid(ws1, 5, 6, 5 + len(kpi_rows), {1: 28, 2: 24, 3: 14, 4: 58}, wrap_cols={4}, center_cols={2, 3})

    sig_start = 5 + len(kpi_rows) + 2
    ws1.cell(row=sig_start, column=1, value="二、商业态势与扩张信号解码（严格基于证据）").font = _SEC_FONT
    h_sig = sig_start + 1
    for c, h in enumerate(["商业态势信号", "事实依据（样本与计数）", "商业解读与待核验边界"], 1):
        ws1.cell(row=h_sig, column=c, value=h)
    signals = model.get("commercial_posture_signals") or [
        {"signal": "暂无明显商业扩张/结构信号", "evidence": "当前样本不足或未包含有效职位文本", "interpretation": "建议扩大采集页数或补充官网/工商维度交叉分析。"}
    ]
    for idx, sig in enumerate(signals, start=h_sig + 1):
        ws1.cell(row=idx, column=1, value=sig.get("signal", "-"))
        ws1.cell(row=idx, column=2, value=sig.get("evidence", "-"))
        ws1.cell(row=idx, column=3, value=sig.get("interpretation", "-"))
    _style_grid(ws1, h_sig, h_sig + 1, h_sig + len(signals), {1: 28, 2: 46, 3: 50}, wrap_cols={1, 2, 3})
    ws1.freeze_panes = "A6"

    # Sheet 2: 岗位族成本拆解模型
    ws2 = wb.create_sheet("岗位族成本拆解模型")
    ws2.views.sheetView[0].showGridLines = True
    ws2["A1"] = f"{enterprise} — 分岗位族显性用工成本测算模型"
    ws2["A1"].font = _TITLE_FONT
    ws2.merge_cells("A1:J1")
    f_headers = [
        "岗位族", "样本岗位数", "可解析薪资数", "样本占比(%)", "月薪下限均值(元)",
        "月薪上限均值(元)", "月薪中枢均值(元)", "样本月预算下限(万)", "样本月预算上限(万)", "代表岗位名称",
    ]
    for c, h in enumerate(f_headers, 1):
        ws2.cell(row=2, column=c, value=h)
    fam_rows = model.get("family_breakdown") or []
    r_idx = 3
    for item in fam_rows:
        ws2.cell(row=r_idx, column=1, value=item["family"])
        ws2.cell(row=r_idx, column=2, value=item["count"])
        ws2.cell(row=r_idx, column=3, value=item["parsed_count"])
        ws2.cell(row=r_idx, column=4, value=item["share_pct"])
        ws2.cell(row=r_idx, column=5, value=item["avg_monthly_min"] if item["avg_monthly_min"] is not None else "-")
        ws2.cell(row=r_idx, column=6, value=item["avg_monthly_max"] if item["avg_monthly_max"] is not None else "-")
        ws2.cell(row=r_idx, column=7, value=item["avg_monthly_mid"] if item["avg_monthly_mid"] is not None else "-")
        ws2.cell(row=r_idx, column=8, value=item["sample_monthly_budget_min_wan"] if item["sample_monthly_budget_min_wan"] is not None else 0.0)
        ws2.cell(row=r_idx, column=9, value=item["sample_monthly_budget_max_wan"] if item["sample_monthly_budget_max_wan"] is not None else 0.0)
        ws2.cell(row=r_idx, column=10, value="、".join(item.get("sample_titles") or []))
        r_idx += 1
    if fam_rows:
        end_data = r_idx - 1
        ws2.cell(row=r_idx, column=1, value="合计 / 汇总公式")
        ws2.cell(row=r_idx, column=2, value=f"=SUM(B3:B{end_data})")
        ws2.cell(row=r_idx, column=3, value=f"=SUM(C3:C{end_data})")
        ws2.cell(row=r_idx, column=4, value=f"=SUM(D3:D{end_data})")
        ws2.cell(row=r_idx, column=5, value="-")
        ws2.cell(row=r_idx, column=6, value="-")
        ws2.cell(row=r_idx, column=7, value="-")
        ws2.cell(row=r_idx, column=8, value=f"=SUM(H3:H{end_data})")
        ws2.cell(row=r_idx, column=9, value=f"=SUM(I3:I{end_data})")
        ws2.cell(row=r_idx, column=10, value="显式 Excel SUM 合计")
        total_r = r_idx
    else:
        ws2.cell(row=3, column=1, value="暂无样本岗位明细")
        total_r = None
        r_idx = 3
    _style_grid(
        ws2, 2, 3, total_r or r_idx,
        {1: 18, 2: 13, 3: 13, 4: 13, 5: 17, 6: 17, 7: 17, 8: 18, 9: 18, 10: 36},
        wrap_cols={10}, center_cols={1, 2, 3, 4}, total_row=total_r,
    )
    ws2.freeze_panes = "B3"

    # Sheet 3: 城市用工梯度矩阵
    ws3 = wb.create_sheet("城市用工梯度矩阵")
    ws3.views.sheetView[0].showGridLines = True
    ws3["A1"] = f"{enterprise} — 城市用工梯度与薪酬分布矩阵"
    ws3["A1"].font = _TITLE_FONT
    ws3.merge_cells("A1:G1")
    for c, h in enumerate(["城市", "城市能级", "样本岗位数", "样本占比(%)", "样本月薪中枢(元/月)", "样本月预算中枢(万/月)", "主力岗位族"], 1):
        ws3.cell(row=2, column=c, value=h)
    crows = model.get("city_matrix") or []
    cr = 3
    for item in crows:
        ws3.cell(row=cr, column=1, value=item["city"])
        ws3.cell(row=cr, column=2, value=item["tier"])
        ws3.cell(row=cr, column=3, value=item["count"])
        ws3.cell(row=cr, column=4, value=item["share_pct"])
        ws3.cell(row=cr, column=5, value=item["avg_monthly_mid"] if item["avg_monthly_mid"] is not None else "-")
        ws3.cell(row=cr, column=6, value=item["sample_monthly_mid_wan"] if item["sample_monthly_mid_wan"] is not None else "-")
        ws3.cell(row=cr, column=7, value=item["top_family"])
        cr += 1
    if not crows:
        ws3.cell(row=3, column=1, value="样本缺少城市明细")
        cr = 4
    _style_grid(ws3, 2, 3, cr - 1, {1: 16, 2: 14, 3: 13, 4: 13, 5: 20, 6: 22, 7: 18}, center_cols={1, 2, 3, 4, 7})
    ws3.freeze_panes = "B3"

    # Sheet 4: 社保与经营规模底座（关闭 --no-social-security 时直接隐藏）
    if ss_on:
        ws4 = wb.create_sheet("社保与经营规模底座")
        ws4.views.sheetView[0].showGridLines = True
        ws4["A1"] = f"{enterprise} — 官方社保参保与企业经营规模底座"
        ws4["A1"].font = _TITLE_FONT
        ws4.merge_cells("A1:C1")
        for c, h in enumerate(["官方底座字段", "返回原值", "口径说明"], 1):
            ws4.cell(row=2, column=c, value=h)
        ss = model.get("social_security") or {}
        bs = model.get("business_scale") or {}
        base_rows = [
            ("企业人员规模区间", bs.get("enterprise_scale", "-"), "来自公开企业经营规模披露，反映整体规模分档"),
            ("企业年营业额区间", bs.get("annual_turnover", "-"), "来自公开企业经营规模披露"),
            ("工商年报社保年份", ss.get("year", "-") if ss.get("available") else "-", str(ss.get("note") or "工商年报公开申报年度")),
            ("城镇职工基本养老保险人数", ss.get("old_age_num") if ss.get("available") and ss.get("old_age_num") is not None else "-", "年报参保人数，独立于招聘岗位数"),
            ("职工基本医疗保险人数", ss.get("medical_num") if ss.get("available") and ss.get("medical_num") is not None else "-", "年报参保人数"),
            ("失业保险人数", ss.get("unemployment_num") if ss.get("available") and ss.get("unemployment_num") is not None else "-", "年报参保人数"),
            ("工伤保险人数", ss.get("injury_num") if ss.get("available") and ss.get("injury_num") is not None else "-", "年报参保人数"),
            ("生育保险人数", ss.get("maternity_num") if ss.get("available") and ss.get("maternity_num") is not None else "-", "年报参保人数"),
            ("是否存在公开社保欠缴提示", ss.get("arrears_display") or ("存在欠缴（需核验）" if ss.get("arrears_flag") else ("无欠缴" if ss.get("available") else "-")), "依据年报欠缴字段原值判断；若为「企业选择不公示」按未公示如实列示"),
        ]
        for idx, brow in enumerate(base_rows, start=3):
            for c, v in enumerate(brow, 1):
                ws4.cell(row=idx, column=c, value=v)
        _style_grid(ws4, 2, 3, 2 + len(base_rows), {1: 28, 2: 24, 3: 52}, wrap_cols={3}, center_cols={2})

    # Sheet 5: 组织姿态与劳资研发深度核验（关闭 --no-deep-probe 时彻底隐藏 L4 子表）
    from recruitment_forensics import build_recruitment_forensics
    forensics = (report.get("core_analysis") or {}).get("recruitment_forensics") or build_recruitment_forensics(
        model, deep_probe_enabled=deep_on, social_security_enabled=ss_on, dry_run=bool((report.get("data_source") or {}).get("dry_run"))
    )
    deep_on = bool(forensics.get("deep_probe_enabled", deep_on))
    fkpis = forensics.get("summary_kpis") or {}
    ws_f = wb.create_sheet("组织结构与合规核对" if deep_on else "组织岗位结构与薪资分位")
    ws_f.views.sheetView[0].showGridLines = True
    ws_f["A1"] = f"{enterprise} — 招聘岗位结构与薪资分位" + ("及劳资/专利关联核对" if deep_on else "")
    ws_f["A1"].font = _TITLE_FONT
    ws_f.merge_cells("A1:D1")
    for c, h in enumerate(["核心结构指标", "观测值", "对比指标", "观测值"], 1):
        ws_f.cell(row=3, column=c, value=h)
    f_rows = [
        ("研发/技术岗占比", fkpis.get("rd_share_pct", "-"), "商业化/销售岗占比", fkpis.get("sales_share_pct", "-")),
        ("招聘岗位结构", fkpis.get("hiring_posture", "-"), "主力招聘城市占比", fkpis.get("top_city_focus", "-")),
        ("样本月薪中位数 / P25-P75", f"{fkpis.get('median_monthly_pay', '-')} ({fkpis.get('p25_monthly_pay', '-')}~{fkpis.get('p75_monthly_pay', '-')})", "样本月薪P90高薪线", fkpis.get("p90_monthly_pay", "-")),
        ("样本充分程度", forensics.get("sample_confidence", "-"), "社保与招聘体量对照" if ss_on else "样本结构观察说明", forensics.get("hiring_velocity_note", "-")),
    ]
    for idx, frow in enumerate(f_rows, start=4):
        for c, v in enumerate(frow, 1):
            ws_f.cell(row=idx, column=c, value=v)
    _style_grid(ws_f, 3, 4, 3 + len(f_rows), {1: 24, 2: 34, 3: 24, 4: 40}, wrap_cols={2, 4}, center_cols={2, 4})
    next_r = 4 + len(f_rows) + 2
    city_bm = list(forensics.get("city_salary_benchmark") or [])
    if city_bm:
        ws_f.cell(row=next_r - 1, column=1, value="二、分城市薪酬对标与相对溢价（对比企业整体中位月薪）").font = _SEC_FONT
        for c, h in enumerate(["城市", "样本岗数", "中位月薪", "P75高薪线", "较全司中位溢价", "城市职能定位"], 1):
            ws_f.cell(row=next_r, column=c, value=h)
        for idx, cb in enumerate(city_bm, start=next_r + 1):
            for c, v in enumerate([cb["city"], cb["sample_count"], cb["median_pay"], cb["p75_pay"], cb["premium_vs_company"], cb["positioning"]], 1):
                ws_f.cell(row=idx, column=c, value=v)
        _style_grid(ws_f, next_r, next_r + 1, next_r + len(city_bm), {1: 16, 2: 12, 3: 18, 4: 18, 5: 18, 6: 22}, center_cols={1, 2, 3, 4, 5, 6})
        next_r = next_r + len(city_bm) + 3
    if deep_on and forensics.get("l4_cross_checks"):
        lr = next_r
        for c, h in enumerate(["关联核对维度", "关注级", "客观交叉信号", "研判备注"], 1):
            ws_f.cell(row=lr, column=c, value=h)
        for idx, chk in enumerate(forensics["l4_cross_checks"], start=lr + 1):
            for c, v in enumerate([chk["dimension"], chk["severity"], chk["signal"], chk["note"]], 1):
                ws_f.cell(row=idx, column=c, value=v)
        _style_grid(ws_f, lr, lr + 1, lr + len(forensics["l4_cross_checks"]), {1: 26, 2: 14, 3: 44, 4: 44}, wrap_cols={3, 4}, center_cols={2})
        next_r = lr + len(forensics["l4_cross_checks"]) + 3

    dual = report.get("risk_dual_track") if (deep_on and isinstance(report.get("risk_dual_track"), Mapping)) else {}
    if dual and (dual.get("current_items") or dual.get("historical_items")):
        dr = next_r
        ws_f.cell(row=dr - 1, column=1, value=f"风险时效分层（切分点：{dual.get('cutoff_date', '-')} ｜ {dual.get('verdict', '-')}）").font = _SEC_FONT
        for c, h in enumerate(["时效分层", "风险类别", "条目数", "客观描述与最新日期"], 1):
            ws_f.cell(row=dr, column=c, value=h)
        d_rows = []
        for it in (dual.get("current_items") or []):
            d_rows.append(("当前存续 / 近12个月新增", it.get("category", "-"), it.get("count", 0), it.get("label", "-")))
        for it in (dual.get("historical_items") or []):
            d_rows.append(("历史已结 / 12个月前", it.get("category", "-"), it.get("count", 0), it.get("label", "-")))
        for idx, drow in enumerate(d_rows, start=dr + 1):
            for c, v in enumerate(drow, 1):
                ws_f.cell(row=idx, column=c, value=v)
        _style_grid(ws_f, dr, dr + 1, dr + len(d_rows), {1: 24, 2: 22, 3: 12, 4: 54}, wrap_cols={4}, center_cols={1, 3})

    # Sheet 5: 在招岗位薪酬原始明细
    ws5 = wb.create_sheet("在招岗位薪酬原始明细")
    ws5.views.sheetView[0].showGridLines = True
    ws5["A1"] = f"{enterprise} — 在招岗位薪酬原始明细与规范化拆解"
    ws5["A1"].font = _TITLE_FONT
    ws5.merge_cells("A1:M1")
    d_headers = [
        "序号", "职位名称", "岗位族", "城市", "城市能级", "招聘渠道", "原始薪酬文本",
        "币种", "发薪月数", "估算月薪下限(元)", "估算月薪上限(元)", "估算月薪中枢(元)", "发布日期",
    ]
    for c, h in enumerate(d_headers, 1):
        ws5.cell(row=2, column=c, value=h)
    positions = model.get("normalized_positions") or []
    pr = 3
    for pos in positions:
        vals = [
            pos["index"], pos["title"], pos["family"], pos["city"], pos["city_tier"],
            pos["channel"], pos["salary_raw"], pos["currency"], pos["months_per_year"],
            pos["monthly_min"] if pos["monthly_min"] is not None else "-",
            pos["monthly_max"] if pos["monthly_max"] is not None else "-",
            pos["monthly_mid"] if pos["monthly_mid"] is not None else "-",
            pos["published_date"],
        ]
        for c, v in enumerate(vals, 1):
            ws5.cell(row=pr, column=c, value=v)
        pr += 1
    if not positions:
        ws5.cell(row=3, column=2, value="当前采集未含岗位明细记录")
        pr = 4
    _style_grid(
        ws5, 2, 3, pr - 1,
        {1: 8, 2: 28, 3: 15, 4: 12, 5: 13, 6: 14, 7: 20, 8: 12, 9: 10, 10: 16, 11: 16, 12: 16, 13: 14},
        wrap_cols={2, 7}, center_cols={1, 3, 4, 5, 8, 9, 13},
    )
    ws5.freeze_panes = "C3"
    ws5.auto_filter.ref = f"A2:M{pr - 1}"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path
