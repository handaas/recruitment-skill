#!/usr/bin/env python3
"""Generate the offline interactive labor-cost & commercial-posture cockpit HTML for recruitment-skill."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from labor_cost_model import build_labor_cost_model
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _chart_box(chart_type: str, spec: Dict[str, Any], title: str) -> str:
    encoded = html.escape(json.dumps(spec, ensure_ascii=False, separators=(",", ":")), quote=True)
    return (
        f'<div class="panel-card">'
        f'<div class="panel-title">{_esc(title)}</div>'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{encoded}"></div>'
        f'</div>'
    )


def _labor_bar(rows, *, city):
    """Select one unit per plot. Missing salaries must never become job counts."""
    key = "avg_monthly_mid" if city else "sample_monthly_budget_max_wan"
    observed = [r for r in rows if isinstance(r.get(key), (float, int))]
    items = observed or rows
    if city:
        items = items[:8]
    if observed:
        title, unit = ("样本城市平均月薪中枢 (元/月)", "元/月") if city else ("岗位族样本月度预算上限 (万元/月)", "万元/月")
        values = [r[key] for r in items]
    else:
        title, unit = ("招聘城市分布 (岗位数)" if city else "岗位族分布 (岗位数)"), "个"
        values = [r.get("岗位数") if r.get("岗位数") is not None else r.get("count") for r in items]
    names = [(r.get("city") or r.get("城市") or "-") if city else r["family"] for r in items]
    return {"type": "bar", "orient": "v" if city else "h", "names": names, "values": values, "unit": unit}, title


def render_labor_cockpit_html(report: Mapping[str, Any], vendor_path: pathlib.Path | str) -> str:
    """Render standalone offline cockpit HTML with embedded static SVG charts + JS interactive filters."""
    core = report.get("core_analysis") or {}
    model = core.get("labor_cost_model") if isinstance(core.get("labor_cost_model"), Mapping) else build_labor_cost_model(report)
    subject = report.get("subject") or {}
    enterprise = str(subject.get("enterprise") or subject.get("match_raw") or "目标企业")
    kpis = model.get("summary_kpis") or {}
    fam_rows = model.get("family_breakdown") or []
    city_rows = model.get("city_matrix") or []
    profile_cities = model.get("profile_city_dist") or []
    profile_salaries = model.get("profile_salary_dist") or []
    positions = model.get("normalized_positions") or []
    signals = model.get("commercial_posture_signals") or []
    ss = model.get("social_security") or {}
    bs = model.get("business_scale") or {}

    # 4 charts rendered statically via Node + local ECharts bundle
    chart_blocks: List[str] = []
    if fam_rows:
        chart_blocks.append(_chart_box("bar", *_labor_bar(fam_rows, city=False)))
        chart_blocks.append(_chart_box("pie", {
            "type": "pie", "donut": True, "unit": "个",
            "data": [{"name": r["family"], "value": r["count"]} for r in fam_rows],
        }, "在招样本岗位族构成"))
    if city_rows or profile_cities:
        chart_blocks.append(_chart_box("bar", *_labor_bar(city_rows or profile_cities, city=True)))
    if profile_salaries:
        chart_blocks.append(_chart_box("bar", {
            "type": "bar", "orient": "v",
            "names": [str(r.get("薪酬区间") or "-") for r in profile_salaries],
            "values": [r.get("岗位数") for r in profile_salaries], "unit": "个",
        }, "在招岗位薪酬区间分布"))
    if not chart_blocks:
        qr = (report.get("data_source") or {}).get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        chart_blocks.append(_chart_box("gauge", {
            "type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 节）",
        }, "招聘维度证据覆盖度（未抓到在招岗位不推断停招）"))

    families_opt = sorted({r["family"] for r in positions})
    tiers_opt = sorted({r["city_tier"] for r in positions})
    cities_opt = sorted({r["city"] for r in positions if r["city"] and r["city"] != "-"})

    month_budget = (
        f"{kpis['sample_monthly_budget_min_wan']}–{kpis['sample_monthly_budget_max_wan']} 万/月"
        if kpis.get("sample_monthly_budget_min_wan") is not None else "暂无可解析样本"
    )
    annual_budget = (
        f"{kpis['sample_annual_budget_min_wan']}–{kpis['sample_annual_budget_max_wan']} 万/年"
        if kpis.get("sample_annual_budget_min_wan") is not None else "暂无可解析样本"
    )
    mid_avg = f"{kpis['sample_monthly_mid_avg']:,.0f} 元/月" if kpis.get("sample_monthly_mid_avg") is not None else "-"
    ss_val = f"{ss.get('old_age_num')} 人 ({ss.get('year')}年报)" if ss.get("available") and ss.get("old_age_num") is not None else "未查询/未披露"

    positions_json = json.dumps(positions, ensure_ascii=False).replace("</", "<\\/")
    vendor = pathlib.Path(vendor_path).resolve()
    vendor_js = vendor.read_text(encoding="utf-8") if vendor.is_file() else ""

    rows_html = ""
    # Build safe rows properly
    row_parts: List[str] = []
    for p in positions:
        mid_td = f"{p['monthly_mid']:,.0f} 元" if p.get("monthly_mid") is not None else "-"
        row_parts.append(
            f"<tr><td>{p['index']}</td><td><strong>{_esc(p['title'])}</strong></td>"
            f"<td><span class='badge'>{_esc(p['family'])}</span></td>"
            f"<td>{_esc(p['city'])}</td><td>{_esc(p['city_tier'])}</td>"
            f"<td>{_esc(p['salary_raw'])}</td><td>{mid_td}</td><td>{_esc(p['published_date'])}</td></tr>"
        )
    rows_html = "\n".join(row_parts) or "<tr><td colspan='8'>当前样本不含职位明细</td></tr>"

    sig_html = "\n".join(
        f"<div class='sig-item'><div class='sig-head'>{_esc(s['signal'])}</div>"
        f"<div class='sig-ev'>{_esc(s['evidence'])}</div>"
        f"<div class='sig-in'>{_esc(s['interpretation'])}</div></div>"
        for s in signals
    )

    from recruitment_forensics import build_recruitment_forensics
    ds_en = ((report.get("data_source") or {}).get("enabled_modules")) or {}
    ss_on = bool(ds_en.get("social_security_enabled", True))
    deep_on = bool(ds_en.get("deep_probe_enabled", True))
    forensics = (report.get("core_analysis") or {}).get("recruitment_forensics") or build_recruitment_forensics(
        model, deep_probe_enabled=deep_on, social_security_enabled=ss_on, dry_run=bool((report.get("data_source") or {}).get("dry_run"))
    )
    deep_on = bool(forensics.get("deep_probe_enabled", deep_on))
    fkpis = forensics.get("summary_kpis") or {}
    sub_parts = []
    if ss_on:
        sub_parts.append(f"经营规模：{_esc(bs.get('enterprise_scale', '-'))}")
        sub_parts.append(f"年报养老参保：{_esc(ss_val)}")
    sub_parts.append(f"数据状态：{'样例演练' if report.get('data_source', {}).get('dry_run') else '真实采集'}")
    sub_line_html = " | ".join(sub_parts)
    hyg_html = ""
    l4_tbl_html = ""
    if deep_on and forensics.get("l4_cross_checks"):
        l4_rows = "".join(
            f'<tr><td><strong>{_esc(x["dimension"])}</strong></td><td><span class="badge">{_esc(x["severity"])}</span></td><td>{_esc(x["signal"])}</td><td>{_esc(x["note"])}</td></tr>'
            for x in forensics["l4_cross_checks"]
        )
        l4_tbl_html = f'<table style="margin-top:10px;"><thead><tr><th>核查事项</th><th>关注级</th><th>公开记录</th><th>核验提示</th></tr></thead><tbody>{l4_rows}</tbody></table>'
    forensic_html = (
        '<section class="table-card" style="margin-bottom:16px;">'
        f'<div class="panel-title">{"组织岗位结构与劳资/专利关联核对" if deep_on else "组织岗位结构与薪酬分位分析"}</div>'
        '<div class="kpi-grid">'
        f'<div class="kpi"><div class="label">研发 / 销售岗位占比</div><div class="val">{_esc(fkpis.get("rd_share_pct", "-"))} / {_esc(fkpis.get("sales_share_pct", "-"))}</div><div class="hint">姿态：{_esc(fkpis.get("hiring_posture", "-"))}</div></div>'
        f'<div class="kpi"><div class="label">样本月薪中位数 / P90</div><div class="val">{_esc(fkpis.get("median_monthly_pay", "-"))}</div><div class="hint">P90 高薪线：{_esc(fkpis.get("p90_monthly_pay", "-"))}</div></div>'
        f'<div class="kpi"><div class="label">主力招聘城市占比</div><div class="val">{_esc(fkpis.get("top_city_focus", "-"))}</div><div class="hint">基于去重清洗后岗位样本</div></div>'
        '</div>'
        f'{l4_tbl_html}'
        '</section>'
    )

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(enterprise)} — 用工成本与商业态势驾驶舱</title>
<style>
:root {{
  --bg:#f1f5f9; --card:#ffffff; --text:#0f172a; --muted:#475569; --border:#cbd5e1;
  --accent:#0b5ca8; --accent2:#0284c7; --navy:#0b3768; --badge:#e0f2fe; --badge-fg:#0369a1;
}}
body.theme-dark {{
  --bg:#0b1220; --card:#111c33; --text:#e2e8f0; --muted:#94a3b8; --border:#233554;
  --accent:#38bdf8; --accent2:#0ea5e9; --navy:#0f274a; --badge:#1e3a5f; --badge-fg:#7dd3fc;
}}
*{{box-sizing:border-box;}}
body{{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{position:sticky;top:0;z-index:20;background:var(--navy);color:#fff;padding:12px 24px;display:flex;align-items:center;justify-content:space-between;gap:12px;box-shadow:0 2px 10px rgba(0,0,0,.18);}}
.topbar h1{{margin:0;font-size:17px;font-weight:700;}}
.topbar .sub{{font-size:12px;opacity:.82;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.12);color:#fff;padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.btn:hover{{background:rgba(255,255,255,.22);}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 40px;}}
.notice{{background:var(--card);border-left:4px solid var(--accent);border-radius:8px;padding:10px 14px;font-size:12px;color:var(--muted);margin-bottom:16px;border:1px solid var(--border);border-left-width:4px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin-bottom:16px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px 16px;}}
.kpi .label{{font-size:12px;color:var(--muted);}}
.kpi .val{{font-size:20px;font-weight:700;color:var(--accent);margin:4px 0;}}
.kpi .hint{{font-size:11px;color:var(--muted);}}
.filter-bar{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 16px;display:flex;flex-wrap:wrap;gap:10px;align-items:end;margin-bottom:16px;}}
.fgroup{{display:flex;flex-direction:column;gap:4px;min-width:140px;}}
.fgroup label{{font-size:11px;color:var(--muted);font-weight:600;}}
.fgroup select,.fgroup input{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--bg);color:var(--text);font-size:12px;}}
.charts-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:14px;margin-bottom:16px;}}
.panel-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.panel-title{{font-size:14px;font-weight:700;margin-bottom:8px;color:var(--text);}}
.sig-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;margin-bottom:16px;}}
.sig-item{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 14px;}}
.sig-head{{font-weight:700;font-size:13px;color:var(--accent);margin-bottom:4px;}}
.sig-ev{{font-size:12px;margin-bottom:4px;}}
.sig-in{{font-size:11px;color:var(--muted);}}
.table-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;overflow-x:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;}}
@media screen and (max-width:540px){{
  .charts-grid,.sig-grid{{grid-template-columns:minmax(0,1fr);}}
  .topbar{{position:static;flex-wrap:wrap;}}
}}
@media print{{.filter-bar,.actions{{display:none !important;}}}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <h1>{_esc(enterprise)} · 用工成本与商业态势驾驶舱</h1>
    <div class="sub">{sub_line_html}</div>
  </div>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换显示主题</button>
    <button class="btn" id="btnReset" type="button">重置筛选</button>
    <button class="btn" id="btnCsv" type="button">导出筛选 CSV</button>
    <button class="btn" onclick="window.print()" type="button">打印 / 存PDF</button>
  </div>
</header>
<main class="wrap">
  <div class="notice"><strong>口径说明：</strong>{_esc(model.get('methodology_note'))}</div>
  {hyg_html}
  <section class="kpi-grid">
    <div class="kpi"><div class="label">当前筛选岗位样本</div><div class="val" id="kpiCount">{kpis.get('sample_positions', 0)} 条</div><div class="hint">可解析人民币月薪 {kpis.get('parsed_salary_positions', 0)} 条</div></div>
    <div class="kpi"><div class="label">样本月薪中枢均值</div><div class="val" id="kpiMid">{_esc(mid_avg)}</div><div class="hint">按月薪区间中值计算</div></div>
    <div class="kpi"><div class="label">样本月度显性预算区间</div><div class="val" id="kpiMonth">{_esc(month_budget)}</div><div class="hint">仅限本次筛选在招样本</div></div>
    <div class="kpi"><div class="label">样本年化显性预算区间</div><div class="val" id="kpiAnnual">{_esc(annual_budget)}</div><div class="hint">按显式发薪月数估算</div></div>
  </section>
  <section class="filter-bar">
    <div class="fgroup"><label>岗位族</label><select id="fFamily"><option value="">全部岗位族</option>{"".join(f"<option value='{_esc(x)}'>{_esc(x)}</option>" for x in families_opt)}</select></div>
    <div class="fgroup"><label>城市能级</label><select id="fTier"><option value="">全部能级</option>{"".join(f"<option value='{_esc(x)}'>{_esc(x)}</option>" for x in tiers_opt)}</select></div>
    <div class="fgroup"><label>城市</label><select id="fCity"><option value="">全部城市</option>{"".join(f"<option value='{_esc(x)}'>{_esc(x)}</option>" for x in cities_opt)}</select></div>
    <div class="fgroup"><label>最低月薪中枢(元)</label><input id="fMinPay" type="number" min="0" step="1000" placeholder="如 15000"></div>
    <div class="fgroup" style="flex:1;min-width:180px;"><label>岗位关键词</label><input id="fKw" type="text" placeholder="搜索岗位名称或渠道..."></div>
  </section>
  <section class="charts-grid">{"".join(chart_blocks)}</section>
  {forensic_html}
  <section class="sig-grid">{sig_html}</section>
  <section class="table-card">
    <div class="panel-title">在招岗位明细（<span id="tblCount">{len(positions)}</span> 条）</div>
    <table>
      <thead><tr><th>#</th><th>职位名称</th><th>岗位族</th><th>城市</th><th>城市能级</th><th>原始薪酬</th><th>月薪中枢</th><th>发布日期</th></tr></thead>
      <tbody id="tblBody">{rows_html}</tbody>
    </table>
  </section>
</main>
<script>
const ALL_POSITIONS = {positions_json};
(function(){{
  const elFam=document.getElementById('fFamily'), elTier=document.getElementById('fTier'),
        elCity=document.getElementById('fCity'), elPay=document.getElementById('fMinPay'),
        elKw=document.getElementById('fKw'), tbody=document.getElementById('tblBody');
  let filtered = ALL_POSITIONS.slice();
  function esc(s){{return String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));}}
  function render(){{
    const fam=elFam.value, tier=elTier.value, city=elCity.value,
          minPay=parseFloat(elPay.value||'0')||0, kw=elKw.value.trim().toLowerCase();
    filtered = ALL_POSITIONS.filter(p=>{{
      if(fam && p.family!==fam) return false;
      if(tier && p.city_tier!==tier) return false;
      if(city && p.city!==city) return false;
      if(minPay>0 && (p.monthly_mid===null || p.monthly_mid<minPay)) return false;
      if(kw && !(p.title+' '+p.channel+' '+p.family).toLowerCase().includes(kw)) return false;
      return true;
    }});
    const parsed=filtered.filter(p=>p.parsed && p.monthly_mid!==null);
    document.getElementById('kpiCount').textContent=filtered.length+' 条';
    document.getElementById('tblCount').textContent=filtered.length;
    if(parsed.length){{
      const mid=parsed.reduce((a,b)=>a+b.monthly_mid,0)/parsed.length;
      const mMin=parsed.reduce((a,b)=>a+b.monthly_min,0)/10000;
      const mMax=parsed.reduce((a,b)=>a+b.monthly_max,0)/10000;
      const aMin=parsed.reduce((a,b)=>a+(b.annual_min_wan||0),0);
      const aMax=parsed.reduce((a,b)=>a+(b.annual_max_wan||0),0);
      document.getElementById('kpiMid').textContent=Math.round(mid).toLocaleString()+' 元/月';
      document.getElementById('kpiMonth').textContent=mMin.toFixed(2)+'–'+mMax.toFixed(2)+' 万/月';
      document.getElementById('kpiAnnual').textContent=aMin.toFixed(2)+'–'+aMax.toFixed(2)+' 万/年';
    }} else {{
      document.getElementById('kpiMid').textContent='-';
      document.getElementById('kpiMonth').textContent='暂无可解析样本';
      document.getElementById('kpiAnnual').textContent='暂无可解析样本';
    }}
    tbody.innerHTML = filtered.length ? filtered.map(p=>`<tr><td>${{p.index}}</td><td><strong>${{esc(p.title)}}</strong></td><td><span class="badge">${{esc(p.family)}}</span></td><td>${{esc(p.city)}}</td><td>${{esc(p.city_tier)}}</td><td>${{esc(p.salary_raw)}}</td><td>${{p.monthly_mid!==null?Math.round(p.monthly_mid).toLocaleString()+' 元':'-'}}</td><td>${{esc(p.published_date)}}</td></tr>`).join('') : "<tr><td colspan='8'>无匹配筛选条件的岗位</td></tr>";
  }}
  [elFam,elTier,elCity,elPay,elKw].forEach(el=>el.addEventListener('input',render));
  document.getElementById('btnReset').onclick=()=>{{elFam.value='';elTier.value='';elCity.value='';elPay.value='';elKw.value='';render();}};
  document.getElementById('btnTheme').onclick=()=>document.body.classList.toggle('theme-dark');
  document.getElementById('btnCsv').onclick=()=>{{
    const head=['序号','职位名称','岗位族','城市','城市能级','招聘渠道','原始薪酬','月薪中枢(元)','发布日期'];
    const lines=[head.join(',')].concat(filtered.map(p=>[p.index,p.title,p.family,p.city,p.city_tier,p.channel,p.salary_raw,p.monthly_mid??'-',p.published_date].map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')));
    const blob=new Blob(['\\uFEFF'+lines.join('\\n')],{{type:'text/csv;charset=utf-8;'}});
    const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='用工成本筛选明细.csv'; a.click();
  }};
}})();
</script>
<script>{vendor_js}</script>
<script>
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function') return;
  document.querySelectorAll('.chart-frame').forEach(function(f){{
    var c=f.querySelector('.chart-canvas'); if(!c) return;
    try{{
      var spec=JSON.parse(c.getAttribute('data-spec')||'null');
      var opt=handaasChartOption(spec); if(!opt) return;
      var inst=echarts.init(c); inst.setOption(opt); f.setAttribute('data-chart-state','ready');
    }}catch(e){{}}
  }});
}})();
</script>
</body>
</html>"""
    return embed_static_charts(doc, vendor_path)
