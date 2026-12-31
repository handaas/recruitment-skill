#!/usr/bin/env python3
"""Bespoke V2 multi-format deliverables for recruitment-skill scenarios (`compare`, `pulse`)
plus editable Word (.docx) executive report for all modes (`compare`, `pulse`, `enterprise`).

Generates synchronized outputs using recruitment-skill's own design tokens, offline
ECharts SVG pre-rendering (`static_charts.py`), Current vs Historical dual-track risk
rendering (`risk_time_split.py`), and batched Playwright 2x Retina chart rasterization:
  1. Flagship Dual-Mode HTML (Interactive Board + native @media print A4/PDF)
  2. Multi-sheet Excel Workbook (.xlsx)
  3. Editable Word Report (.docx) with styled cover, callouts & 2x Retina figures
  4. Executive IM Markdown Brief (.md)
"""
from __future__ import annotations

import html
import io
import json
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import risk_time_split
from recruitment_scenarios import get_scenario_meta, resolve_scenario_mode
from static_charts import embed_static_charts
from v2_visual_kit import (
    DOMAIN_GLOSSARY,
    V2_ENHANCE_CSS,
    get_domain_glossary,
    highlight_conclusion_html,
    highlight_conclusion_markdown,
    sanitize_scope_copy,
)


def _enabled_flags(payload: Mapping[str, Any]) -> Tuple[bool, bool]:
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    core = payload.get("core_analysis") if isinstance(payload.get("core_analysis"), Mapping) else {}
    rf = core.get("recruitment_forensics") if isinstance(core.get("recruitment_forensics"), Mapping) else {}
    ss_on = bool(en.get("social_security_enabled", rf.get("social_security_enabled", True)))
    deep_on = bool(en.get("deep_probe_enabled", rf.get("deep_probe_enabled", True)))
    return ss_on, deep_on


def _get_scenario_glossary(mode: str, payload: Mapping[str, Any]) -> List[Tuple[str, str]]:
    ss_on, deep_on = _enabled_flags(payload)
    if mode not in _SCENARIO_GLOSSARY:
        return get_domain_glossary(payload)
    out: List[Tuple[str, str]] = []
    for term, defn in _SCENARIO_GLOSSARY[mode]:
        if not ss_on and any(k in term for k in ("社保", "参保", "不公示")):
            continue
        if not deep_on and any(k in term for k in ("专利", "司法")):
            continue
        out.append((term, defn))
    return out

# --------------------------------------------------------------------------- #
# Scenario glossaries & styling palettes
# --------------------------------------------------------------------------- #

_SCENARIO_GLOSSARY: Dict[str, List[Tuple[str, str]]] = {
    "compare": [
        ("P25 / P50 / P75 / P90 薪酬分位", "基于多页去重清洗后的可解析人民币月薪样本计算的四分位与高薪分位线，反映企业核心与高端人才真实给薪竞争力，避免极端值干扰均值。"),
        ("平台全量均薪 vs 样本中位月薪", "平台全量均薪来自企业整体招聘统计口径（含全部基层/产线/校招历史记录），样本中位月薪来自本次多页清洗在招岗位，阅读时需分列对照。"),
        ("五大岗位族占比结构", "按词边界规则将岗位划分为研发与技术、生产与供应链、销售与市场、职能与运营、产品与设计，用于对比企业研发投入与扩产组织分工。"),
        ("五维竞争力雷达（相对得分）", "以参与对标企业中各维度最大值为 100 分进行相对归一化计算的对照视图，反映同行间相对强弱而非全行业绝对排名。"),
        ("母公司单主体年报参保人数", "工商年报参保人数仅对应母公司单一法人主体；大型制造与科技集团普遍由多地子公司承载员工，不宜直接与集团级在招规模相减。"),
        ("近期及历史司法记录", "当前有效、近12个月新增和更早的司法记录分别列示。"),
    ],
    "pulse": [
        ("经营脉搏先行指标", "招聘规模、岗位刷新周期与研发/产线岗位占比通常领先企业产能释放与营收兑现 3–9 个月，可作为经营景气度与扩张意愿的前置观测信号。"),
        ("岗位平均刷新周期", "在招岗位在公开招聘平台上的平均更新间隔（由原始秒数换算），刷新周期越短通常意味着招录推进越紧迫、组织补员活跃度越高。"),
        ("多年度年报参保曲线", "汇总连续多年度工商年报披露的母公司五险参保人数，用于观察主干法人主体的用工稳定性；个别年份为 0 或未公示时需结合集团架构审慎解读。"),
        ("年报「企业选择不公示」", "企业在工商年报中依法选择不公开社保缴费基数、实际缴费金额或欠缴信息时的原始公示状态，本报告如实保留该标注，不将其误判为社保欠缴。"),
        ("研发招聘 × 专利申请印证", "并列展示研发与技术岗位占比、历年公开专利申请和发明专利授权量。"),
        ("近期及历史司法记录", "严格分离近 12 个月新增动态与 12 个月前历史陈案；例如早年已结历史被执行记录与当前失信和限高分别列示，劳动争议结合案由核实。"),
    ],
}

_INTERACTIVE_JS = r"""
function filterTableRows(inputId, bodyId, selId, selCol, sel2Id, sel2Col){
  var q = (document.getElementById(inputId) ? document.getElementById(inputId).value : '').trim().toLowerCase();
  var sv = (selId && document.getElementById(selId)) ? document.getElementById(selId).value : '';
  var sv2 = (sel2Id && document.getElementById(sel2Id)) ? document.getElementById(sel2Id).value : '';
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var filtering = !!(q || sv || sv2);
  var shown = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    if(tr.classList.contains('empty-row')) return;
    var okQ = !q || tr.textContent.toLowerCase().indexOf(q) >= 0;
    var okS = true;
    if(sv && typeof selCol === 'number'){
      var td = tr.children[selCol];
      okS = td ? td.textContent.trim().indexOf(sv) >= 0 : false;
    }
    var okS2 = true;
    if(sv2 && typeof sel2Col === 'number'){
      var td2 = tr.children[sel2Col];
      okS2 = td2 ? td2.textContent.trim().indexOf(sv2) >= 0 : false;
    }
    var okFold = filtering || tr.getAttribute('data-expanded') === '1' || !tr.classList.contains('row-extra');
    var vis = okQ && okS && okS2 && okFold;
    tr.style.display = vis ? 'table-row' : 'none';
    if(vis) shown++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + shown + ' 条';
}

function toggleFoldRows(bodyId, btn){
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var nextOpen = btn.getAttribute('data-open') !== '1';
  btn.setAttribute('data-open', nextOpen ? '1' : '0');
  tbody.querySelectorAll('tr.row-extra').forEach(function(tr){
    tr.setAttribute('data-expanded', nextOpen ? '1' : '0');
    tr.style.display = nextOpen ? 'table-row' : 'none';
  });
  var tot = btn.getAttribute('data-total') || '';
  var lim = btn.getAttribute('data-limit') || '20';
  btn.textContent = nextOpen ? ('收起至前 ' + lim + ' 条') : ('展开全部 ' + tot + ' 条');
  var vis = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    if(!tr.classList.contains('empty-row') && window.getComputedStyle(tr).display !== 'none') vis++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + vis + ' 条';
}

function exportScenarioCsv(tableId, filename){
  var tbl = document.getElementById(tableId);
  if(!tbl) return;
  var rows = [];
  tbl.querySelectorAll('tr').forEach(function(tr){
    if(tr.classList.contains('empty-row')) return;
    if(tr.style.display === 'none' && !tr.classList.contains('row-extra')) return;
    var cols = [];
    tr.querySelectorAll('th,td').forEach(function(cell){
      var t = (cell.textContent || '').replace(/\s+/g, ' ').trim().replace(/"/g, '""');
      cols.push('"' + t + '"');
    });
    if(cols.length) rows.push(cols.join(','));
  });
  var blob = new Blob(['\uFEFF' + rows.join('\n')], {type: 'text/csv;charset=utf-8;'});
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 300);
}

(function(){
  if(typeof echarts === 'undefined' || typeof handaasChartOption !== 'function') return;
  var charts = [];
  document.querySelectorAll('.chart-frame').forEach(function(frame){
    var c = frame.querySelector('.chart-canvas');
    if(!c) return;
    try{
      var spec = JSON.parse(c.getAttribute('data-spec') || 'null');
      var opt = handaasChartOption(spec);
      if(!opt) return;
      var inst = echarts.init(c);
      inst.setOption(opt);
      frame.setAttribute('data-chart-state', 'ready');
      charts.push(inst);
    }catch(e){}
  });
  if(charts.length){
    window.addEventListener('resize', function(){
      charts.forEach(function(ch){ try{ ch.resize(); }catch(e){} });
    });
  }
})();
"""


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


def _fmt_kv(pairs: Sequence[Tuple[str, Any]], sep: str = "｜", fallback: str = "-") -> str:
    """Format label:value pairs while cleanly omitting missing ('-' / empty) items."""
    parts: List[str] = []
    for label, val in pairs:
        s = str(val if val is not None else "").strip()
        if s and s != "-":
            parts.append(f"{label}：{s}")
    return sep.join(parts) if parts else fallback


def _sec_head_html(num: str, title: str, sub: str = "", badge: str = "") -> str:
    badge_h = f'<span class="v2-badge">{_esc(badge)}</span>' if badge else ""
    sub_h = f'<p class="bv-sec-sub">{_esc(sanitize_scope_copy(sub))}</p>' if sub else ""
    return (
        '<div class="bv-sec-head"><div>'
        f'<div class="bv-sec-title-row"><span class="bv-sec-num">{_esc(num)}</span><h2 class="bv-sec-h2">{_esc(title)}</h2></div>'
        f'{sub_h}'
        f'</div>{badge_h}</div>'
    )


def _caliber_bento_html(cf: Mapping[str, Any]) -> str:
    pts = [str(x).strip() for x in (cf.get("attention_points") or []) if str(x).strip()]
    attn_cards = "".join(
        f'<div class="bv-attn-item"><span class="bv-attn-num">{i:02d}</span><span>{highlight_conclusion_html(pt)}</span></div>'
        for i, pt in enumerate(pts, start=1)
    )
    attn_block = (
        '<div class="bv-cal-attn"><div class="bv-cal-k">需要注意的点</div>'
        f'<div class="bv-attn-grid">{attn_cards}</div></div>'
        if attn_cards else ""
    )
    return (
        '<div class="bv-bento-caliber">'
        '<div class="bv-cal-top">'
        f'<div class="bv-cal-box"><div class="bv-cal-k">数据范围</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("data_scope") or "-")}</div></div>'
        f'<div class="bv-cal-box ref"><div class="bv-cal-k">参考依据</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("reference_basis") or "-")}</div></div>'
        '</div>'
        f'{attn_block}'
        '</div>'
    )


def _hygiene_block_html(hyg: Mapping[str, Any]) -> str:
    raw_c = int(hyg.get("raw_records") or 0)
    cln_c = int(hyg.get("clean_records") or 0)
    ded_c = int(hyg.get("dedup_removed") or 0)
    ano_c = int(hyg.get("anomaly_count") or 0)
    funnel = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard"><div class="bv-flbl">原始采集记录</div><div class="bv-fval">{raw_c} 条</div></div>'
        f'<div class="bv-fcard ok"><div class="bv-flbl">清洗有效可用</div><div class="bv-fval">{cln_c} 条</div></div>'
        f'<div class="bv-fcard info"><div class="bv-flbl">去重归并拦截</div><div class="bv-fval">{ded_c} 条</div></div>'
        f'<div class="bv-fcard warn"><div class="bv-flbl">校准/标记异常</div><div class="bv-fval">{ano_c} 处</div></div>'
        '</div>'
    ) if (raw_c or cln_c) else ""
    findings = [x for x in (hyg.get("findings_and_actions") or []) if isinstance(x, Mapping)]
    cards = "".join(
        '<article class="bv-issue-card">'
        f'<div class="bv-issue-head"><span class="bv-issue-title">{_esc(it.get("问题类型") or "数据核查")}</span><span class="bv-issue-badge">已核查处理</span></div>'
        f'<div class="bv-issue-find"><strong>发现情况：</strong>{highlight_conclusion_html(it.get("发现情况") or "-")}</div>'
        f'<div class="bv-issue-fix"><strong>处理方式：</strong>{highlight_conclusion_html(it.get("处理方式") or "-")}</div>'
        '</article>'
        for it in findings
    )
    return f'{funnel}<div class="bv-issue-grid">{cards}</div>'


def _glossary_html(glossary: Sequence[Tuple[str, str]]) -> str:
    items = "".join(
        f'<div class="bv-gloss-item"><div class="bv-gloss-term">{_esc(term)}</div><div class="bv-gloss-def">{_esc(defn)}</div></div>'
        for term, defn in glossary
    )
    return f'<div class="bv-gloss-grid">{items}</div>'


def _chart_card_html(title: str, subtitle: str, spec: Mapping[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    sub = f'<div class="chart-sub">{_esc(subtitle)}</div>' if subtitle else ""
    return (
        '<div class="chart-card">'
        f'<div class="panel-title"><span>{_esc(title)}</span><span class="badge">ECharts</span></div>'
        f'{sub}'
        f'<div class="chart-canvas" data-chart="{_esc(spec.get("type", "bar"))}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _exec_strip_html(cards: Sequence[Mapping[str, Any]], gen_date: str, tag_label: str) -> str:
    parts: List[str] = []
    for c in cards[:4]:
        tone = str(c.get("tone") or "navy")
        cls = f"exec-card tone-{tone}" if tone in ("accent", "warn", "ok", "risk") else "exec-card"
        parts.append(
            f'<div class="{cls}">'
            f'<div class="exec-head"><span class="exec-tag">{_esc(c.get("tag", "核心结论"))}</span>'
            f'<strong class="exec-title">{_esc(c.get("title", ""))}</strong></div>'
            f'<div class="exec-body">{highlight_conclusion_html(c.get("body", ""))}</div>'
            '</div>'
        )
    return (
        '<section class="exec-strip" id="sec-exec">'
        '<div class="exec-strip-head">'
        f'<span class="exec-strip-pill">{_esc(tag_label)}</span>'
        f'<span class="exec-strip-meta">数据生成日期：{_esc(gen_date)} ｜ 多维结构化交叉核验</span>'
        '</div>'
        f'<div class="exec-grid">{"".join(parts)}</div>'
        '</section>'
    )


def _scenario_html_shell(
    *,
    title: str,
    subject_name: str,
    hero_sub: str,
    hero_pill: str,
    nav_links: Sequence[Tuple[str, str]],
    body_html: str,
    gen_date: str,
) -> str:
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""
    nav_html = (
        '<nav class="v2-quicknav" aria-label="板块快速导航"><div class="v2-quicknav-in">'
        '<span style="font-size:11.5px;font-weight:700;color:var(--muted);">板块直达：</span>'
        + "".join(f'<a class="v2-qlink" href="{h}">{_esc(l)}</a>' for h, l in nav_links)
        + '</div></nav>'
    )
    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(subject_name)} · {_esc(title)}</title>
<style>
:root {{
  --bg:#f4f7fb; --card:#ffffff; --ink:#0f172a; --muted:#64748b;
  --navy:#0f3a6e; --accent:#0284c7; --border:#dbe5f0; --badge:#e8f2fc; --badge-fg:#0b4f94;
}}
body.theme-dark {{
  --bg:#09111f; --card:#101c30; --ink:#e2e8f0; --muted:#94a3b8;
  --navy:#1d4ed8; --accent:#38bdf8; --border:#1e304d; --badge:#172b4d; --badge-fg:#93c5fd;
}}
*{{box-sizing:border-box;}}
html{{scroll-behavior:smooth;}}
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;background:var(--bg);color:var(--ink);line-height:1.55;}}
.topbar{{background:linear-gradient(120deg,#082040,#0f4c81 62%,#0284c7);color:#fff;padding:20px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px;}}
.topbar-title-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}}
.topbar h1{{margin:0;font-size:21px;letter-spacing:.2px;}}
.hero-pill{{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.32);color:#fff;padding:2px 10px;border-radius:999px;font-size:11px;font-weight:700;}}
.sub{{font-size:12px;opacity:.9;margin-top:5px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn:hover{{background:rgba(255,255,255,.24);}}
.btn-primary{{background:#ffffff;color:#0b2952;border-color:#ffffff;font-weight:700;}}
.btn-mini{{border:1px solid var(--border);background:var(--bg);color:var(--ink);padding:4px 10px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn-mini:hover{{background:var(--navy);color:#fff;border-color:var(--navy);}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 44px;display:flex;flex-direction:column;gap:16px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:13px 15px;}}
.kpi .label{{font-size:12px;color:var(--muted);font-weight:600;}}
.kpi .val{{font-size:20px;font-weight:800;color:var(--navy);margin:4px 0;font-variant-numeric:tabular-nums;}}
body.theme-dark .kpi .val{{color:var(--accent);}}
.kpi .hint{{font-size:11.5px;color:var(--muted);line-height:1.45;}}
.chart-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;}}
@media (max-width:920px){{.chart-grid{{grid-template-columns:1fr;}}}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:11px;padding:16px 18px;scroll-margin-top:56px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14.5px;margin-bottom:8px;border-bottom:2px solid var(--border);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center;gap:8px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-sub{{font-size:11.5px;color:var(--muted);margin:-2px 0 8px;}}
.chart-canvas{{width:100%;height:305px;}}
.card-head-row{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar input[type="search"],.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:12.5px;}}
.filter-bar input[type="search"]{{min-width:240px;}}
.cnt-pill{{font-size:11.5px;color:var(--muted);margin-left:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;font-weight:600;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
tbody tr:nth-child(even){{background:rgba(148,163,184,.05);}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.pill-ok{{display:inline-block;padding:2px 8px;border-radius:999px;background:#dcfce7;color:#166534;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-warn{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fef3c7;color:#92400e;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-risk{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fee2e2;color:#b91c1c;font-size:11px;font-weight:700;white-space:nowrap;}}
.row-extra{{display:none;}}tr.row-extra[data-expanded="1"],tr.row-extra[data-open="1"]{{display:table-row;}}
.num-col{{text-align:right;font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap;}}
.pillar-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:10px;}}
@media (max-width:860px){{.pillar-grid{{grid-template-columns:1fr;}}}}
.pillar-card{{background:var(--bg);border:1px solid var(--border);border-left:4px solid var(--navy);border-radius:9px;padding:12px 14px;}}
.pillar-card.tone-ok{{border-left-color:#16a34a;}} .pillar-card.tone-warn{{border-left-color:#d97706;}} .pillar-card.tone-accent{{border-left-color:#0284c7;}}
{V2_ENHANCE_CSS}
@media print{{
  .actions,.filter-bar,.btn-mini,.v2-quicknav{{display:none !important;}}
  .chart-grid{{grid-template-columns:repeat(2,minmax(0,1fr)) !important;gap:10px !important;}}
  .chart-frame{{height:245px !important;}}
  .row-extra{{display:table-row !important;}}
}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <div class="topbar-title-row">
      <h1>{_esc(subject_name)} · {_esc(title)}</h1>
      <span class="hero-pill">{_esc(hero_pill)}</span>
    </div>
    <div class="sub">{_esc(hero_sub)}</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">切换显示主题</button>
    <button class="btn btn-primary" onclick="window.print()">打印 / 导出 PDF</button>
  </div>
</header>
{nav_html}
<main class="wrap">
{body_html}
<footer class="v2-print-footer">{_esc(subject_name)} · {_esc(title)} · 生成时间 {_esc(gen_date)}</footer>
</main>
<script>{vendor_js}</script>
<script>{_INTERACTIVE_JS}</script>
</body>
</html>"""
    if 'class="chart-canvas"' in doc:
        return embed_static_charts(doc, vendor_path)
    return doc


# --------------------------------------------------------------------------- #
# 1. HTML Renderers (`compare` & `pulse`)
# --------------------------------------------------------------------------- #

def render_compare_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    ss_on, deep_on = _enabled_flags(payload)
    m = core.get("peer_compare") or {}
    peers: List[Dict[str, Any]] = list(m.get("peers") or [])
    ledger: List[Dict[str, Any]] = list(m.get("recent_ledger") or [])
    kpis = m.get("kpis") or {}
    charts = m.get("charts") or {}
    dual = (payload.get("risk_dual_track") or m.get("risk_dual_track") or {}) if deep_on else {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    sname = str(m.get("subject_name") or (payload.get("subject") or {}).get("enterprise") or "多企人才对标")

    sec = 0

    def _sh(title: str, sub: str = "", badge: str = "") -> str:
        nonlocal sec
        sec += 1
        return _sec_head_html(f"{sec:02d}", title, sub, badge)

    blocks: List[str] = []
    blocks.append(_exec_strip_html(m.get("executive_highlights") or [], gen_date, "多企人才与薪酬核心研判"))

    # 01 Caliber
    cal_sub = "明确对标主体范围、全量招聘统计与多页清洗样本分层口径" + ("及年报社保边界" if ss_on else "")
    blocks.append(
        '<section class="card" id="sec-caliber">'
        + _sh("口径与边界", cal_sub, "数据范围 · 参考依据 · 注意事项")
        + _caliber_bento_html(m.get("caliber_formal") or {})
        + '</section>'
    )

    # 02 Hygiene
    blocks.append(
        '<section class="card" id="sec-hygiene">'
        + _sh("数据问题发现以及处理方式", str((m.get("data_hygiene") or {}).get("summary_text") or ""), "透明披露 · 统一口径")
        + _hygiene_block_html(m.get("data_hygiene") or {})
        + '</section>'
    )

    # 03 KPI Strip + Peer Matrix + 4 Charts
    kpi_cards = [
        f'<div class="kpi"><div class="label">参与对标企业 / 合计在招</div><div class="val">{kpis.get("peer_count", len(peers))} 家 · {int(kpis.get("combined_current_hiring") or 0):,} 人</div><div class="hint">近三月发布岗位合计 {int(kpis.get("combined_last3m_jobs") or 0):,} 岗</div></div>',
        f'<div class="kpi"><div class="label">中位薪酬竞争力领先</div><div class="val">{_esc(kpis.get("pay_leader_name", "-"))} · {_esc(kpis.get("pay_leader_p50", "-"))}</div><div class="hint">基于多页清洗可解析人民币月薪中位数</div></div>',
        f'<div class="kpi"><div class="label">在招体量领先主体</div><div class="val">{_esc(kpis.get("vol_leader_name", "-"))} · {int(kpis.get("vol_leader_count") or 0):,} 人</div><div class="hint">累计清洗有效岗位样本 {int(kpis.get("combined_sample_jobs") or 0)} 条</div></div>',
    ]
    if deep_on:
        kpi_cards.append(f'<div class="kpi"><div class="label">发明专利授权数最高</div><div class="val">{_esc(kpis.get("pat_leader_name", "-"))} · {int(kpis.get("pat_leader_inv") or 0):,} 件</div><div class="hint">按公开记录统计发明专利授权件数</div></div>')
    kpi_html = '<div class="kpi-grid">' + "".join(kpi_cards) + '</div>'
    peer_tr = "".join(
        f'<tr><td><strong>{_esc(p["enterprise"])}</strong>'
        + (f'<div style="font-size:11px;color:var(--muted);">{_esc(_fmt_kv([("规模", p.get("enterprise_scale")), ("营收", p.get("annual_turnover"))], sep=" ｜ ", fallback=""))}</div>' if (ss_on and _fmt_kv([("规模", p.get("enterprise_scale")), ("营收", p.get("annual_turnover"))], sep=" ｜ ", fallback="")) else "")
        + '</td>'
        f'<td class="num-col">{p["current_count"]:,}<div style="font-size:11px;color:var(--muted);">近3月：{p["last3m_jobs"]:,} 岗</div></td>'
        f'<td style="white-space:nowrap;"><span class="badge">{_esc(p["update_cycle_display"])}</span></td>'
        f'<td class="num-col">{_esc(p["p50_display"])}<div style="font-size:11px;color:var(--muted);">P25–P75：{_esc(p["p25_display"])}–{_esc(p["p75_display"])}</div></td>'
        f'<td class="num-col">{_esc(p["p90_display"])}<div style="font-size:11px;color:var(--muted);">全量均薪：{_esc(p["platform_avg_salary_display"])}</div></td>'
        f'<td class="num-col">研发 {p["rd_share_pct"]}%<div style="font-size:11px;color:var(--muted);">制造 {p["mfg_share_pct"]}% ｜ 销售 {p["sales_share_pct"]}%</div></td>'
        + (f'<td>{_esc(p["social_security_display"])}<div style="font-size:11px;color:var(--muted);">欠缴：{_esc(p["social_security_arrears_display"])}</div></td>' if ss_on else "")
        + f'<td>{_esc(p["top_cities_display"])}</td></tr>'
        for p in peers
    ) or f'<tr class="empty-row"><td colspan="{8 if ss_on else 7}" style="color:var(--muted);">暂无对标企业数据。</td></tr>'

    radar_title = "多维组织与人才竞争力五维雷达图" if deep_on else "多维组织与人才竞争力四维雷达图"
    charts_html = (
        '<div class="chart-grid" style="margin-top:14px;">'
        + _chart_card_html("多企薪酬竞争力分位对比（元/月）", "多页清洗样本 P25 / 中位(P50) / P75 / P90 对照平台全量均薪", charts.get("salary_band_bar") or {})
        + _chart_card_html("五大岗位族招聘结构占比对比（%）", "量化对比研发技术、生产供应链、销售市场与职能配置侧重", charts.get("family_share_bar") or {})
        + _chart_card_html("核心招聘城市布局热度 TOP 10（样本岗数）", "识别三企共同争抢的一线/新一线核心人才池与各自大本营", charts.get("city_bar") or {})
        + _chart_card_html(radar_title, "以对标组最高值为 100 分相对归一化（相对位置参考）", charts.get("radar") or {})
        + '</div>'
    )
    peer_th = (
        '<tr><th>对标企业与规模</th><th>当前在招人数</th><th>刷新周期</th><th>样本中位月薪(P50)</th><th>P90高薪线 / 全量均薪</th><th>岗位族结构</th><th>母公司年报社保</th><th>主力招聘城市(样本)</th></tr>'
        if ss_on else
        '<tr><th>对标企业</th><th>当前在招人数</th><th>刷新周期</th><th>样本中位月薪(P50)</th><th>P90高薪线 / 全量均薪</th><th>岗位族结构</th><th>主力招聘城市(样本)</th></tr>'
    )
    blocks.append(
        '<section class="card" id="sec-matrix">'
        + _sh("多企用工扩张、薪酬分位与四维可视化对标", "覆盖全量在招体量、刷新活跃度、四分位薪酬竞争力、岗位族结构与城市布局", "横向对标 · 离线 SVG")
        + kpi_html
        + '<div class="card-head-row" style="margin-top:14px;"><div class="panel-title" style="margin:0;border:0;padding:0;"><span>多企人才与薪酬核心指标对照表</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'cmpPeerTable\',\'多企人才薪酬对照_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + f'<table id="cmpPeerTable"><thead>{peer_th}</thead>'
        + f'<tbody>{peer_tr}</tbody></table>'
        + charts_html
        + '</section>'
    )

    # 04 R&D Patent Density + Dual-Track Litigation Risk Comparison (only when deep_probe enabled)
    if deep_on:
        pat_tr = "".join(
            f'<tr><td><strong>{_esc(p["short_name"])}</strong></td>'
            f'<td class="num-col">{p["rd_share_pct"]}%</td>'
            f'<td class="num-col">{p["patent_total"]:,} 件</td>'
            f'<td class="num-col">{p["invention_grant_count"]:,} 件</td>'
            f'<td class="num-col">约 {p["invention_grant_ratio_pct"]:.2f}%</td>'
            f'<td class="num-col">{p["invention_app_count"]:,} 件</td>'
            f'<td class="num-col">{p["utility_model_count"]:,} 件</td>'
            f'<td>{_esc("、".join(p.get("position_keywords") or []) or "-")}</td></tr>'
            for p in peers
        ) or '<tr class="empty-row"><td colspan="8" style="color:var(--muted);">暂无专利与研发密度数据。</td></tr>'

        risk_tr = "".join(
            f'<tr><td><strong>{_esc(p["short_name"])}</strong></td>'
            f'<td class="num-col"><span class="{"pill-risk" if (p["dishonest_count"] or p["limit_high_count"]) else "pill-ok"}">失信 {p["dishonest_count"]} / 限高 {p["limit_high_count"]}</span></td>'
            f'<td class="num-col"><span class="{"pill-warn" if p["enforcement_current_12m"] else "pill-ok"}">{p["enforcement_current_12m"]} 条</span></td>'
            f'<td class="num-col">{p["enforcement_historical"]} 条<div style="font-size:11px;color:var(--muted);">累计 {p["enforcement_total"]} ｜ 最新 {_esc(p["enforcement_latest_historical"] or "-")}</div></td>'
            f'<td class="num-col">{p["judgment_current_12m"]} / {p["judgment_historical"]} 份<div style="font-size:11px;color:var(--muted);">累计 {p["judgment_total"]:,} 份</div></td>'
            f'<td class="num-col">{p["hearing_current_12m"]} / {p["hearing_historical"]} 条<div style="font-size:11px;color:var(--muted);">累计 {p["hearing_total"]:,} 条</div></td>'
            f'<td><span class="{"pill-warn" if p["enforcement_current_12m"] else "pill-ok"}">{_esc(p["risk_verdict"])}</span></td></tr>'
            for p in peers
        ) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">暂无司法风险对比数据。</td></tr>'

        dual_card_html = risk_time_split.render_risk_dual_track_html(dual) if dual else ""
        blocks.append(
            '<section class="card" id="sec-rd-risk">'
            + _sh("研发招聘、专利与司法记录", "将研发招聘密度与专利存量交叉核验，并严格分离近12月新增涉诉与历史陈案", "研发密度 · 司法记录时间范围")
            + '<div class="card-head-row"><div class="panel-title" style="margin:0;border:0;padding:0;"><span>研发招聘密度 × 公开专利存量对照</span></div>'
            + f'<button class="btn-mini" onclick="exportScenarioCsv(\'cmpPatTable\',\'研发专利密度对照_{_esc(sname)}.csv\')">导出 CSV</button></div>'
            + '<table id="cmpPatTable"><thead><tr><th>主体</th><th>研发岗占比</th><th>专利总量</th><th>发明授权</th><th>发明授权占比(推算)</th><th>发明申请</th><th>实用新型</th><th>招聘高频岗位词</th></tr></thead>'
            + f'<tbody>{pat_tr}</tbody></table>'
            + '<div class="card-head-row" style="margin-top:18px;"><div class="panel-title" style="margin:0;border:0;padding:0;"><span>司法与履约风险按时间归类对比（当前存续/近12月 vs 12月前历史）</span></div>'
            + f'<button class="btn-mini" onclick="exportScenarioCsv(\'cmpRiskTable\',\'多企司法记录对照_{_esc(sname)}.csv\')">导出 CSV</button></div>'
            + '<table id="cmpRiskTable"><thead><tr><th>主体</th><th>当前失信与限高</th><th>近12月新增被执行</th><th>12月前历史被执行</th><th>裁判文书(近12月/历史)</th><th>开庭公告(近12月/历史)</th><th>时效分层结论</th></tr></thead>'
            + f'<tbody>{risk_tr}</tbody></table>'
            + dual_card_html
            + '</section>'
        )

    # 05 Filterable Cross-Peer Job Ledger
    led_limit = 20
    led_parts: List[str] = []
    fams_all = sorted({r["family"] for r in ledger if r.get("family")})
    for idx, r in enumerate(ledger):
        ec = ' class="row-extra"' if idx >= led_limit else ""
        mid_s = f"{int(round(r['monthly_mid'])):,} 元" if isinstance(r.get("monthly_mid"), (int, float)) else "-"
        req_sub = _fmt_kv([("学历", r.get("education")), ("年限", r.get("seniority"))], sep=" ｜ ", fallback="")
        req_div = f'<div style="font-size:11px;color:var(--muted);">{_esc(req_sub)}</div>' if req_sub else ""
        led_parts.append(
            f'<tr{ec}><td><span class="badge">{_esc(r.get("peer"))}</span></td>'
            f'<td><strong>{_esc(r.get("title"))}</strong>{req_div}</td>'
            f'<td><span class="badge">{_esc(r.get("family"))}</span></td>'
            f'<td>{_esc(r.get("city"))}<div style="font-size:11px;color:var(--muted);">{_esc(r.get("city_tier"))}</div></td>'
            f'<td>{_esc(r.get("salary_raw"))}</td>'
            f'<td class="num-col">{mid_s}</td>'
            f'<td style="white-space:nowrap;">{_esc(r.get("published_date"))}</td></tr>'
        )
    led_tr = "".join(led_parts) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">暂无在招岗位明细记录。</td></tr>'
    peer_opts = "".join(f'<option value="{_esc(p["short_name"])}">仅看 {_esc(p["short_name"])}</option>' for p in peers)
    fam_opts = "".join(f'<option value="{_esc(f)}">仅看 {_esc(f)}</option>' for f in fams_all)
    led_btn = (
        f'<button class="btn-mini" data-open="0" data-total="{len(ledger)}" data-limit="{led_limit}" '
        f'onclick="toggleFoldRows(\'cmpLedBody\',this)">展开全部 {len(ledger)} 条</button>'
        if len(ledger) > led_limit else ""
    )
    blocks.append(
        '<section class="card" id="sec-ledger">'
        + _sh("多企在招岗位薪酬横向明细台账", "支持按企业主体、岗位族、城市及岗位关键词实时检索与 CSV 导出", f"展示 {len(ledger)} 条代表岗位")
        + '<div class="card-head-row"><div></div>'
        + f'<div style="display:flex;gap:6px;">{led_btn}<button class="btn-mini" onclick="exportScenarioCsv(\'cmpLedTable\',\'多企在招岗位明细_{_esc(sname)}.csv\')">导出 CSV</button></div></div>'
        + '<div class="filter-bar">'
        + '<input id="cmpFilter" type="search" placeholder="筛选岗位名称、城市或学历..." oninput="filterTableRows(\'cmpFilter\',\'cmpLedBody\',\'cmpPeerSel\',0,\'cmpFamSel\',2)">'
        + f'<select id="cmpPeerSel" onchange="filterTableRows(\'cmpFilter\',\'cmpLedBody\',\'cmpPeerSel\',0,\'cmpFamSel\',2)"><option value="">全部企业</option>{peer_opts}</select>'
        + f'<select id="cmpFamSel" onchange="filterTableRows(\'cmpFilter\',\'cmpLedBody\',\'cmpPeerSel\',0,\'cmpFamSel\',2)"><option value="">全部岗位族</option>{fam_opts}</select>'
        + f'<span class="cnt-pill" id="cmpLedBody_cnt">当前显示 {min(len(ledger), led_limit)} 条</span></div>'
        + '<table id="cmpLedTable"><thead><tr><th>企业</th><th>岗位名称与要求</th><th>岗位族</th><th>工作城市</th><th>标明薪资</th><th>月薪中枢</th><th>发布日期</th></tr></thead>'
        + f'<tbody id="cmpLedBody">{led_tr}</tbody></table>'
        + '</section>'
    )

    # 06 Glossary
    blocks.append(
        '<section class="card" id="sec-glossary">'
        + _sh("指标口径与专业术语注释", "便于 HR、业务负责人与投研团队对齐统计边界", "术语注释")
        + _glossary_html(_get_scenario_glossary("compare", payload))
        + '</section>'
    )

    nav_links = [
        ("#sec-exec", "核心研判"),
        ("#sec-caliber", "口径与边界"),
        ("#sec-hygiene", "数据清洗"),
        ("#sec-matrix", "薪酬与图表"),
    ]
    if deep_on:
        nav_links.append(("#sec-rd-risk", "专利与司法记录"))
    nav_links.extend([
        ("#sec-ledger", "岗位明细"),
        ("#sec-glossary", "术语注释"),
    ])
    return _scenario_html_shell(
        title="多企人才与薪酬对标看板",
        subject_name=sname,
        hero_sub=f"生成时间：{gen_date} ｜ 数据模式：{'样例演练' if ds.get('dry_run') else '真实采集'} ｜ 对标主体：{'、'.join(m.get('full_names') or [])}",
        hero_pill="多企人才与薪酬对标",
        nav_links=nav_links,
        body_html="\n".join(blocks),
        gen_date=gen_date,
    )


def render_pulse_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    ss_on, deep_on = _enabled_flags(payload)
    m = core.get("operating_pulse") or {}
    ps = m.get("peer_summary") or {}
    ent = str(m.get("enterprise") or (payload.get("subject") or {}).get("enterprise") or "目标企业")
    sname = str(m.get("short_name") or ent)
    pillars = list(m.get("pillars") or [])
    fam_table = list(m.get("family_table") or [])
    city_table = list(m.get("city_table") or [])
    ss_rows = list(m.get("social_security_rows") or []) if ss_on else []
    positions = list(m.get("positions") or [])
    charts = m.get("charts") or {}
    dual = (payload.get("risk_dual_track") or m.get("risk_dual_track") or {}) if deep_on else {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"

    sec = 0

    def _sh(title: str, sub: str = "", badge: str = "") -> str:
        nonlocal sec
        sec += 1
        return _sec_head_html(f"{sec:02d}", title, sub, badge)

    blocks: List[str] = []
    exec_tag = "企业经营脉搏四维先行研判" if (ss_on and deep_on) else "企业经营脉搏先行研判"
    blocks.append(_exec_strip_html(m.get("executive_highlights") or [], gen_date, exec_tag))

    # 01 Caliber
    cal_bits = ["先导招聘指标"]
    if ss_on:
        cal_bits.append("母公司年报社保公示口径")
    if deep_on:
        cal_bits.append("司法记录边界")
    blocks.append(
        '<section class="card" id="sec-caliber">'
        + _sh("口径与边界", "明确" + "、".join(cal_bits), "数据范围 · 参考依据 · 注意事项")
        + _caliber_bento_html(m.get("caliber_formal") or {})
        + '</section>'
    )

    # 02 Hygiene
    blocks.append(
        '<section class="card" id="sec-hygiene">'
        + _sh("数据问题发现以及处理方式", str((m.get("data_hygiene") or {}).get("summary_text") or ""), "透明披露 · 防误判处理")
        + _hygiene_block_html(m.get("data_hygiene") or {})
        + '</section>'
    )

    # 03 Pulse Overview + Offline Charts
    sal_hint = _fmt_kv([("P75", ps.get("p75_display")), ("P90", ps.get("p90_display")), ("全量均薪", ps.get("platform_avg_salary_display"))], sep=" ｜ ", fallback="-")
    ss_hint = _fmt_kv([("企业规模", ps.get("enterprise_scale")), ("欠缴披露", ps.get("social_security_arrears_display"))], sep=" ｜ ", fallback="-")
    kpi_cards = [
        f'<div class="kpi"><div class="label">招聘热度评级 / 在招规模</div><div class="val">{int(ps.get("current_count") or 0):,} 人</div><div class="hint">{_esc(m.get("hiring_temperature", "-"))} ｜ 近3月 {int(ps.get("last3m_jobs") or 0):,} 岗 ｜ 刷新 {_esc(ps.get("update_cycle_display", "-"))}</div></div>',
        f'<div class="kpi"><div class="label">清洗样本中位月薪 / P75–P90</div><div class="val">{_esc(ps.get("p50_display", "-"))}</div><div class="hint">{_esc(sal_hint)}</div></div>',
    ]
    if ss_on:
        kpi_cards.append(f'<div class="kpi"><div class="label">母公司最新年报参保 / 规模</div><div class="val">{_esc(ps.get("social_security_display", "-"))}</div><div class="hint">{_esc(ss_hint)}</div></div>')
    if deep_on:
        kpi_cards.append(f'<div class="kpi"><div class="label">近12月新增被执行 / 专利存量</div><div class="val">{int(ps.get("enforcement_current_12m") or 0)} 条 / {int(ps.get("patent_total") or 0):,} 件</div><div class="hint">历史被执行 {int(ps.get("enforcement_historical") or 0)} 条（最新 {_esc(ps.get("enforcement_latest_historical") or "-")}）｜ 失信/限高 0 条</div></div>')
    else:
        kpi_cards.append(f'<div class="kpi"><div class="label">清洗有效在招样本 / 覆盖城市</div><div class="val">{int(ps.get("sample_count") or 0)} 条 / {int(ps.get("sample_city_count") or 0)} 城</div><div class="hint">研发与技术岗约占 {ps.get("rd_share_pct", 0)}% ｜ 涉外岗位 {int(m.get("overseas_count") or 0)} 条</div></div>')
    kpi_html = '<div class="kpi-grid">' + "".join(kpi_cards) + '</div>'

    chart_cards: List[str] = []
    if charts.get("family_bar"):
        chart_cards.append(_chart_card_html("五大岗位族招聘重心分布（清洗样本岗数）", "量化拆解研发技术、生产制造/供应链、销售与职能扩张重心", charts["family_bar"]))
    if ss_on and charts.get("social_security_line"):
        chart_cards.append(_chart_card_html("多年度母公司年报养老参保人数走势", "透明展示母公司单主体公开参保演变（未公示/填报0值年度已标注）", charts["social_security_line"]))
    if deep_on and charts.get("patent_trend_line"):
        chart_cards.append(_chart_card_html("历年公开专利申请与发明创新走势", "按年度列示公开专利申请记录，供对照研发岗位招聘变化", charts["patent_trend_line"]))
    if deep_on and charts.get("risk_dual_bar"):
        chart_cards.append(_chart_card_html("司法与涉诉风险按时间归类对比（条）", "分别列示近12个月新增与更早的司法记录", charts["risk_dual_bar"]))
    if charts.get("city_bar"):
        chart_cards.append(_chart_card_html("主力招聘基地城市分布 TOP 8（样本岗数）", "识别核心研发中心与制造交付基地招聘布局", charts["city_bar"]))
    if charts.get("salary_quantile_bar"):
        chart_cards.append(_chart_card_html("在招岗位月薪分位梯度（元/月）", "基于清洗有效样本统计 P25 / 中位(P50) / P75 / P90 薪酬线", charts["salary_quantile_bar"]))
    charts_html = '<div class="chart-grid" style="margin-top:14px;">' + "".join(chart_cards) + '</div>'

    pulse_dims = ["招聘"]
    pulse_sub_bits = ["在招岗位"]
    if ss_on:
        pulse_dims.append("参保")
        pulse_sub_bits.append("历年参保人数")
    if deep_on:
        pulse_dims.extend(["专利", "司法记录"])
        pulse_sub_bits.extend(["专利记录", "司法记录"])
    pulse_title = "、".join(pulse_dims[:-1]) + "与" + pulse_dims[-1] if len(pulse_dims) >= 2 else "招聘扩张与岗位结构"
    pulse_sub = "、".join(pulse_sub_bits) if len(pulse_sub_bits) >= 2 else "在招岗位、薪酬分位与核心城市布局"
    blocks.append(
        '<section class="card" id="sec-pulse">'
        + _sh(pulse_title, pulse_sub, "招聘及相关记录")
        + kpi_html
        + charts_html
        + '</section>'
    )

    # 04 Multi-Year Social Security & Family/City Layout
    ss_tr = "".join(
        f'<tr><td><strong>{_esc(r["year"])} 年报</strong></td>'
        f'<td class="num-col">{_esc(r["old_age"])}</td>'
        f'<td class="num-col">{_esc(r["medical"])}</td>'
        f'<td class="num-col">{_esc(r["unemployment"])}</td>'
        f'<td class="num-col">{_esc(r["injury"])}</td>'
        f'<td class="num-col">{_esc(r["maternity"])}</td>'
        f'<td><span class="badge">{_esc(r["base_display"])}</span></td>'
        f'<td><span class="badge">{_esc(r["arrears_display"])}</span></td>'
        f'<td style="font-size:11.5px;color:var(--muted);">{_esc(r["note"])}</td></tr>'
        for r in ss_rows
    ) or '<tr class="empty-row"><td colspan="9" style="color:var(--muted);">公开年报暂未返回多年度社保记录。</td></tr>'

    fam_tr = "".join(
        f'<tr><td><strong>{_esc(r["family"])}</strong></td>'
        f'<td class="num-col">{r["count"]}</td>'
        f'<td class="num-col">{r["share_pct"]}%</td>'
        f'<td class="num-col">{_esc(r["median_display"])}</td>'
        f'<td class="num-col">{_esc(r["p75_display"])}</td>'
        f'<td>{_esc(r["sample_titles"])}</td></tr>'
        for r in fam_table
    ) or '<tr class="empty-row"><td colspan="6" style="color:var(--muted);">暂无岗位族分布记录。</td></tr>'

    city_tr = "".join(
        f'<tr><td><strong>{_esc(r["city"])}</strong></td>'
        f'<td><span class="badge">{_esc(r["tier"])}</span></td>'
        f'<td class="num-col">{r["count"]}</td>'
        f'<td class="num-col">{r["share_pct"]}%</td>'
        f'<td class="num-col">{_esc(r["median_display"])}</td>'
        f'<td class="num-col">{_esc(r["premium_vs_company"])}</td>'
        f'<td>{_esc(r["top_family"])}</td></tr>'
        for r in city_table
    ) or '<tr class="empty-row"><td colspan="7" style="color:var(--muted);">暂无城市基地分布记录。</td></tr>'

    edu_chips = "".join(f'<span class="badge" style="margin:2px 4px 2px 0;">{_esc(x["label"])} ({x["count"]}岗)</span>' for x in (m.get("education_top") or []))
    sen_chips = "".join(f'<span class="badge" style="margin:2px 4px 2px 0;">{_esc(x["label"])} ({x["count"]}岗)</span>' for x in (m.get("seniority_top") or []))
    req_strip = (
        '<div style="margin-top:12px;padding:10px 12px;background:var(--bg);border:1px solid var(--border);border-radius:8px;font-size:12px;display:flex;flex-wrap:wrap;gap:14px;">'
        f'<div><strong>学历要求分布：</strong>{edu_chips or "-"}</div>'
        f'<div><strong>工作年限分布：</strong>{sen_chips or "-"}</div>'
        f'<div><strong>涉外/出海岗位线索：</strong><span class="pill-ok">{int(m.get("overseas_count") or 0)} 条</span></div>'
        '</div>'
    )
    ss_section_part = (
        '<div class="card-head-row"><div class="panel-title" style="margin:0;border:0;padding:0;"><span>多年度工商年报社保参保明细（母公司单主体口径）</span></div>'
        f'<button class="btn-mini" onclick="exportScenarioCsv(\'pulseSsTable\',\'多年社保参保人数_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        '<table id="pulseSsTable"><thead><tr><th>年报年度</th><th>养老(人)</th><th>医疗(人)</th><th>失业(人)</th><th>工伤(人)</th><th>生育(人)</th><th>缴费基数披露</th><th>欠缴信息披露</th><th>口径说明</th></tr></thead>'
        f'<tbody>{ss_tr}</tbody></table>'
    ) if ss_on else ""
    blocks.append(
        '<section class="card" id="sec-structure">'
        + _sh(
            "多年度社保参保人数、岗位族结构与基地布局" if ss_on else "岗位族结构与招聘基地布局",
            "参保人数取自母公司年报，城市分布按研发与制造岗位的工作地点统计" if ss_on else "按清洗有效在招样本拆解五大岗位族薪酬中位数与主力城市基地梯度",
            "社保参保人数 · 基地分工" if ss_on else "岗位结构 · 基地分工",
        )
        + ss_section_part
        + f'<div class="card-head-row" style="margin-top:{"16px" if ss_on else "0"};"><div class="panel-title" style="margin:0;border:0;padding:0;"><span>五大岗位族结构与薪酬中位数拆解</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'pulseFamTable\',\'岗位族结构_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + '<table id="pulseFamTable"><thead><tr><th>岗位族</th><th>样本岗数</th><th>占比</th><th>中位月薪(P50)</th><th>P75高薪线</th><th>代表岗位</th></tr></thead>'
        + f'<tbody>{fam_tr}</tbody></table>'
        + '<div class="card-head-row" style="margin-top:16px;"><div class="panel-title" style="margin:0;border:0;padding:0;"><span>主力招聘基地城市分布 TOP 12</span></div>'
        + f'<button class="btn-mini" onclick="exportScenarioCsv(\'pulseCityTable\',\'城市基地分布_{_esc(sname)}.csv\')">导出 CSV</button></div>'
        + '<table id="pulseCityTable"><thead><tr><th>城市</th><th>能级</th><th>样本岗数</th><th>占比</th><th>中位月薪</th><th>较全司中位溢价</th><th>主力岗位族</th></tr></thead>'
        + f'<tbody>{city_tr}</tbody></table>'
        + req_strip
        + '</section>'
    )

    # 05 Judicial Risk Dual Track Section (only when deep_probe enabled)
    if deep_on:
        dual_html = risk_time_split.render_risk_dual_track_html(dual) if dual else ""
        blocks.append(
            '<section class="card" id="sec-risk">'
            + _sh("司法记录与用工合规研判", "严格区分当前存续/近12个月新增涉诉与12个月前历史陈案，避免历史被执行记录误伤当期信用判断", "当前风险 · 历史司法记录时间范围")
            + (dual_html or '<div style="color:var(--muted);font-size:12.5px;">公开司法维度未检出当前或历史异常记录。</div>')
            + '</section>'
        )

    # 06 Filterable Job Ledger
    p_limit = 20
    p_parts: List[str] = []
    fams_all = sorted({r["family"] for r in positions if r.get("family")})
    tiers_all = sorted({r["city_tier"] for r in positions if r.get("city_tier")})
    for idx, r in enumerate(positions):
        ec = ' class="row-extra"' if idx >= p_limit else ""
        mid_s = f"{int(round(r['monthly_mid'])):,} 元" if isinstance(r.get("monthly_mid"), (int, float)) else "-"
        req_sub = _fmt_kv([("学历", r.get("education")), ("年限", r.get("seniority"))], sep=" ｜ ", fallback="")
        req_div = f'<div style="font-size:11px;color:var(--muted);">{_esc(req_sub)}</div>' if req_sub else ""
        p_parts.append(
            f'<tr{ec}><td>{idx + 1}</td>'
            f'<td><strong>{_esc(r.get("title"))}</strong>{req_div}</td>'
            f'<td><span class="badge">{_esc(r.get("family"))}</span></td>'
            f'<td>{_esc(r.get("city"))}</td>'
            f'<td>{_esc(r.get("city_tier"))}</td>'
            f'<td>{_esc(r.get("salary_raw"))}</td>'
            f'<td class="num-col">{mid_s}</td>'
            f'<td style="white-space:nowrap;">{_esc(r.get("published_date"))}</td></tr>'
        )
    p_tr = "".join(p_parts) or '<tr class="empty-row"><td colspan="8" style="color:var(--muted);">暂无在招岗位明细记录。</td></tr>'
    fam_opts = "".join(f'<option value="{_esc(f)}">仅看 {_esc(f)}</option>' for f in fams_all)
    tier_opts = "".join(f'<option value="{_esc(t)}">仅看 {_esc(t)}</option>' for t in tiers_all)
    p_btn = (
        f'<button class="btn-mini" data-open="0" data-total="{len(positions)}" data-limit="{p_limit}" '
        f'onclick="toggleFoldRows(\'pulseLedBody\',this)">展开全部 {len(positions)} 条</button>'
        if len(positions) > p_limit else ""
    )
    blocks.append(
        '<section class="card" id="sec-ledger">'
        + _sh("在招岗位清洗样本明细台账", "支持按岗位族、城市能级与关键词实时过滤与导出 CSV", f"展示 {len(positions)} 条清洗样本")
        + '<div class="card-head-row"><div></div>'
        + f'<div style="display:flex;gap:6px;">{p_btn}<button class="btn-mini" onclick="exportScenarioCsv(\'pulseLedTable\',\'经营脉搏岗位明细_{_esc(sname)}.csv\')">导出 CSV</button></div></div>'
        + '<div class="filter-bar">'
        + '<input id="pulseFilter" type="search" placeholder="筛选岗位名称、城市、学历..." oninput="filterTableRows(\'pulseFilter\',\'pulseLedBody\',\'pulseFamSel\',2,\'pulseTierSel\',4)">'
        + f'<select id="pulseFamSel" onchange="filterTableRows(\'pulseFilter\',\'pulseLedBody\',\'pulseFamSel\',2,\'pulseTierSel\',4)"><option value="">全部岗位族</option>{fam_opts}</select>'
        + f'<select id="pulseTierSel" onchange="filterTableRows(\'pulseFilter\',\'pulseLedBody\',\'pulseFamSel\',2,\'pulseTierSel\',4)"><option value="">全部城市能级</option>{tier_opts}</select>'
        + f'<span class="cnt-pill" id="pulseLedBody_cnt">当前显示 {min(len(positions), p_limit)} 条</span></div>'
        + '<table id="pulseLedTable"><thead><tr><th>#</th><th>职位名称与门槛</th><th>岗位族</th><th>城市</th><th>能级</th><th>标明薪资</th><th>月薪中枢</th><th>发布日期</th></tr></thead>'
        + f'<tbody id="pulseLedBody">{p_tr}</tbody></table>'
        + '</section>'
    )

    # 07 Glossary
    blocks.append(
        '<section class="card" id="sec-glossary">'
        + _sh("指标口径与专业术语注释", "便于管理层、投研与风控团队准确解读先导指标边界", "术语注释")
        + _glossary_html(_get_scenario_glossary("pulse", payload))
        + '</section>'
    )

    nav_links = [
        ("#sec-exec", "四维研判" if (ss_on and deep_on) else "核心研判"),
        ("#sec-caliber", "口径与边界"),
        ("#sec-hygiene", "数据清洗"),
        ("#sec-pulse", "脉搏与图表"),
        ("#sec-structure", "社保与基地" if ss_on else "岗位与基地"),
    ]
    if deep_on:
        nav_links.append(("#sec-risk", "司法记录"))
    nav_links.extend([
        ("#sec-ledger", "岗位台账"),
        ("#sec-glossary", "术语注释"),
    ])
    hero_bits = [
        f"生成时间：{gen_date}",
        f"数据模式：{'样例演练' if ds.get('dry_run') else '真实采集'}",
    ]
    if ss_on:
        hero_bits.append(f"经营规模：{ps.get('enterprise_scale', '-')}")
    hero_bits.append(f"招聘热度：{m.get('hiring_temperature', '-')}")
    return _scenario_html_shell(
        title="经营脉搏与用工健康度看板",
        subject_name=ent,
        hero_sub=" ｜ ".join(hero_bits),
        hero_pill="经营脉搏先行监测",
        nav_links=nav_links,
        body_html="\n".join(blocks),
        gen_date=gen_date,
    )


# --------------------------------------------------------------------------- #
# 2. Excel Workbook Renderers (`compare` & `pulse`)
# --------------------------------------------------------------------------- #

_X_NAVY = PatternFill("solid", fgColor="FF0B3768")
_X_SUB = PatternFill("solid", fgColor="FFE8F1FA")
_X_ZEBRA = PatternFill("solid", fgColor="FFF8FBFF")
_X_WHITE = PatternFill("solid", fgColor="FFFFFFFF")
_X_HDR_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFFFF")
_X_TITLE_FONT = Font(name="PingFang SC", size=13, bold=True, color="FF0B3768")
_X_SEC_FONT = Font(name="PingFang SC", size=11, bold=True, color="FF0B3768")
_X_BODY_FONT = Font(name="PingFang SC", size=10, color="FF1E293B")
_X_BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF0F172A")
_X_THIN = Side(style="thin", color="FFCBD5E1")
_X_BORDER = Border(left=_X_THIN, right=_X_THIN, top=_X_THIN, bottom=_X_THIN)


def _x_header(ws, row: int, headers: Sequence[str], *, fill=_X_NAVY) -> None:
    ws.row_dimensions[row].height = 26
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=c, value=h)
        cell.fill = fill
        cell.font = _X_HDR_FONT if fill == _X_NAVY else _X_BOLD_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _X_BORDER


def _x_rows(ws, start_row: int, rows: Sequence[Sequence[Any]], *, num_cols: Optional[set[int]] = None, wrap_cols: Optional[set[int]] = None) -> int:
    num_cols = num_cols or set()
    wrap_cols = wrap_cols or set()
    r = start_row
    for idx, vals in enumerate(rows):
        fill = _X_ZEBRA if idx % 2 == 1 else _X_WHITE
        max_len = 0
        for c, v in enumerate(vals, start=1):
            val = sanitize_scope_copy(v) if isinstance(v, str) else v
            cell = ws.cell(row=r, column=c, value=val)
            cell.fill = fill
            cell.font = _X_BOLD_FONT if c == 1 else _X_BODY_FONT
            horiz = "right" if c in num_cols else "left"
            cell.alignment = Alignment(horizontal=horiz, vertical="center", wrap_text=(c in wrap_cols))
            cell.border = _X_BORDER
            if c in wrap_cols and isinstance(val, str):
                max_len = max(max_len, len(val))
        ws.row_dimensions[r].height = max(22, min(95, 22 + (max_len // 34) * 14))
        r += 1
    return r


def _x_widths(ws, widths: Mapping[int, float]) -> None:
    for c, w in widths.items():
        ws.column_dimensions[get_column_letter(c)].width = w


def _append_caliber_sheet(wb: Workbook, *, subject_name: str, cf: Mapping[str, Any], hyg: Mapping[str, Any], glossary: Sequence[Tuple[str, str]]) -> None:
    ws = wb.create_sheet("数据口径与术语注释")
    ws["A1"] = f"{subject_name} · 数据口径、清洗处理与专业术语注释"
    ws["A1"].font = _X_TITLE_FONT
    ws.merge_cells("A1:C1")
    ws.row_dimensions[1].height = 28
    _x_header(ws, 3, ["口径项目", "详细说明"])
    cur = _x_rows(ws, 4, [
        ["数据范围", cf.get("data_scope") or "-"],
        ["参考依据", cf.get("reference_basis") or "-"],
        ["需要注意的点", cf.get("attention_text") or "-"],
    ], wrap_cols={2})
    cur += 1
    ws.cell(row=cur, column=1, value="数据问题发现以及处理方式").font = _X_SEC_FONT
    cur += 1
    _x_header(ws, cur, ["问题类型", "发现情况", "处理方式"], fill=_X_SUB)
    fa = [[x.get("问题类型", "-"), x.get("发现情况", "-"), x.get("处理方式", "-")] for x in (hyg.get("findings_and_actions") or [])] or [["核查通过", hyg.get("summary_text", "-"), "已清洗入账"]]
    cur = _x_rows(ws, cur + 1, fa, wrap_cols={2, 3})
    cur += 1
    ws.cell(row=cur, column=1, value="指标口径与专业术语注释").font = _X_SEC_FONT
    cur += 1
    _x_header(ws, cur, ["专业术语 / 指标", "口径定义与解读提示"])
    _x_rows(ws, cur + 1, [[t, d] for t, d in glossary], wrap_cols={2})
    _x_widths(ws, {1: 28, 2: 56, 3: 52})


def build_compare_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    m = core.get("peer_compare") or {}
    peers = list(m.get("peers") or [])
    ledger = list(m.get("recent_ledger") or [])
    sname = str(m.get("subject_name") or "多企人才对标")

    wb = Workbook()
    # Sheet 1: 多企人才对标总览
    ws1 = wb.active
    ws1.title = "多企人才对标总览"
    ws1["A1"] = f"{sname} · 多企人才扩张与薪酬竞争力总览"
    ws1["A1"].font = _X_TITLE_FONT
    ws1.merge_cells("A1:I1")
    ws1.row_dimensions[1].height = 28
    _x_header(ws1, 3, ["对标企业", "当前在招人数", "近三月岗位数", "刷新周期", "样本P25", "样本中位(P50)", "样本P75", "样本P90", "平台全量均薪"])
    cur = _x_rows(
        ws1, 4,
        [[p["enterprise"], p["current_count"], p["last3m_jobs"], p["update_cycle_display"], p["p25_display"], p["p50_display"], p["p75_display"], p["p90_display"], p["platform_avg_salary_display"]] for p in peers],
        num_cols={2, 3},
    )
    cur += 1
    ws1.cell(row=cur, column=1, value="核心竞争研判摘要").font = _X_SEC_FONT
    cur += 1
    _x_header(ws1, cur, ["研判维度", "结论标题", "核心依据与行动建议"], fill=_X_SUB)
    _x_rows(ws1, cur + 1, [[c.get("tag", "-"), c.get("title", "-"), c.get("body", "-")] for c in (m.get("executive_highlights") or [])], wrap_cols={3})
    _x_widths(ws1, {1: 30, 2: 24, 3: 56, 4: 14, 5: 16, 6: 16, 7: 16, 8: 16, 9: 16})

    # Sheet 2: 岗位族与核心城市布局
    ws2 = wb.create_sheet("岗位族与城市布局")
    ws2["A1"] = "五大岗位族招聘结构占比对比（%）"
    ws2["A1"].font = _X_TITLE_FONT
    fams = list(m.get("family_categories") or [])
    _x_header(ws2, 3, ["岗位族"] + [f"{p['short_name']}(%)" for p in peers])
    cur2 = _x_rows(ws2, 4, [[f] + [p["family_shares"].get(f, 0.0) for p in peers] for f in fams], num_cols=set(range(2, 2 + len(peers))))
    cur2 += 1
    ws2.cell(row=cur2, column=1, value="重点招聘城市样本岗位数对比 TOP 10").font = _X_SEC_FONT
    cur2 += 1
    _x_header(ws2, cur2, ["城市"] + [p["short_name"] for p in peers], fill=_X_SUB)
    _x_rows(ws2, cur2 + 1, [[c] + [p["city_counts"].get(c, 0) for p in peers] for c in (m.get("top10_cities") or [])], num_cols=set(range(2, 2 + len(peers))))
    _x_widths(ws2, {1: 22, 2: 18, 3: 18, 4: 18, 5: 18})

    # Sheet 3: 研发专利与社保规模底座 (switch-aware)
    ss_on, deep_on = _enabled_flags(payload)
    if deep_on or ss_on:
        ws3_title = "研发专利与社保参保人数" if (deep_on and ss_on) else ("研发专利密度对照" if deep_on else "社保参保人数与经营规模")
        ws3 = wb.create_sheet(ws3_title)
        ws3["A1"] = "研发岗位密度、公开专利存量与母公司社保规模锚点" if (deep_on and ss_on) else ("研发岗位密度与公开专利存量对照" if deep_on else "母公司社保参保与企业经营规模")
        ws3["A1"].font = _X_TITLE_FONT
        if deep_on and ss_on:
            _x_header(ws3, 3, ["对标企业", "研发岗占比(%)", "专利总量", "发明授权", "发明授权占比(%)", "企业规模", "年营业额区间", "母公司最新社保", "社保欠缴披露"])
            _x_rows(
                ws3, 4,
                [[p["enterprise"], p["rd_share_pct"], p["patent_total"], p["invention_grant_count"], p["invention_grant_ratio_pct"], p["enterprise_scale"], p["annual_turnover"], p["social_security_display"], p["social_security_arrears_display"]] for p in peers],
                num_cols={2, 3, 4, 5},
            )
            _x_widths(ws3, {1: 30, 2: 15, 3: 14, 4: 14, 5: 16, 6: 16, 7: 16, 8: 22, 9: 18})
        elif deep_on:
            _x_header(ws3, 3, ["对标企业", "研发岗占比(%)", "专利总量", "发明授权", "发明授权占比(%)"])
            _x_rows(
                ws3, 4,
                [[p["enterprise"], p["rd_share_pct"], p["patent_total"], p["invention_grant_count"], p["invention_grant_ratio_pct"]] for p in peers],
                num_cols={2, 3, 4, 5},
            )
            _x_widths(ws3, {1: 30, 2: 15, 3: 14, 4: 14, 5: 16})
        else:
            _x_header(ws3, 3, ["对标企业", "企业规模", "年营业额区间", "母公司最新社保", "社保欠缴披露"])
            _x_rows(
                ws3, 4,
                [[p["enterprise"], p["enterprise_scale"], p["annual_turnover"], p["social_security_display"], p["social_security_arrears_display"]] for p in peers],
            )
            _x_widths(ws3, {1: 30, 2: 16, 3: 16, 4: 22, 5: 18})

    # Sheet 4: 司法风险时效分层对比 (only when deep_on)
    if deep_on:
        ws4 = wb.create_sheet("近期及历史司法记录对比")
        ws4["A1"] = "司法与履约风险时效分层对比（当前存续/近12月新增 vs 12月前历史已结）"
        ws4["A1"].font = _X_TITLE_FONT
        _x_header(ws4, 3, ["对标企业", "失信被执行", "限制高消费", "近12月被执行", "历史被执行(样本/累计)", "近12月裁判", "历史裁判", "当年/近期开庭", "历史开庭", "时效结论"])
        _x_rows(
            ws4, 4,
            [[p["enterprise"], p["dishonest_count"], p["limit_high_count"], p["enforcement_current_12m"], f"{p['enforcement_historical']} / {p['enforcement_total']}", p["judgment_current_12m"], p["judgment_historical"], p["hearing_current_12m"], p["hearing_historical"], p["risk_verdict"]] for p in peers],
            num_cols={2, 3, 4, 6, 7, 8, 9},
            wrap_cols={10},
        )
        _x_widths(ws4, {1: 30, 2: 12, 3: 12, 4: 14, 5: 20, 6: 12, 7: 12, 8: 14, 9: 12, 10: 36})

    # Sheet 5: 在招岗位对标明细
    ws5 = wb.create_sheet("在招岗位对标明细")
    _x_header(ws5, 1, ["企业", "职位名称", "岗位族", "城市", "城市能级", "学历", "年限", "标明薪资", "月薪中枢(元)", "发布日期"])
    _x_rows(
        ws5, 2,
        [[r.get("peer", "-"), r.get("title", "-"), r.get("family", "-"), r.get("city", "-"), r.get("city_tier", "-"), r.get("education", "-"), r.get("seniority", "-"), r.get("salary_raw", "-"), r.get("monthly_mid") if r.get("monthly_mid") is not None else "-", r.get("published_date", "-")] for r in ledger],
        num_cols={9},
        wrap_cols={2},
    )
    _x_widths(ws5, {1: 14, 2: 34, 3: 15, 4: 12, 5: 13, 6: 10, 7: 12, 8: 20, 9: 14, 10: 14})
    ws5.freeze_panes = "B2"

    # Sheet 6: 口径与术语
    _append_caliber_sheet(wb, subject_name=sname, cf=m.get("caliber_formal") or {}, hyg=m.get("data_hygiene") or {}, glossary=_get_scenario_glossary("compare", payload))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


def build_pulse_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    m = core.get("operating_pulse") or {}
    ps = m.get("peer_summary") or {}
    ent = str(m.get("enterprise") or "目标企业")
    dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}

    wb = Workbook()
    # Sheet 1: 经营脉搏总览
    ws1 = wb.active
    ws1.title = "经营脉搏四维总览"
    ws1["A1"] = f"{ent} · 企业经营脉搏与用工健康度先行监测总览"
    ws1["A1"].font = _X_TITLE_FONT
    ws1.merge_cells("A1:D1")
    ws1.row_dimensions[1].height = 28
    _x_header(ws1, 3, ["监测支柱", "状态研判", "核心量化刻度", "交叉验证与边界说明"])
    cur = _x_rows(ws1, 4, [[pl["pillar"], pl["status"], pl["metric"], pl["detail"]] for pl in (m.get("pillars") or [])], wrap_cols={4})
    cur += 1
    ws1.cell(row=cur, column=1, value="核心指标速查").font = _X_SEC_FONT
    cur += 1
    _x_header(ws1, cur, ["指标名称", "监测值", "口径说明"], fill=_X_SUB)
    _x_rows(ws1, cur + 1, [[x.get("label", "-"), x.get("value", "-"), x.get("hint", "-")] for x in (payload.get("metrics") or [])], wrap_cols={3})
    _x_widths(ws1, {1: 26, 2: 24, 3: 32, 4: 58})

    # Sheet 2: 岗位族与薪酬分位
    ws2 = wb.create_sheet("岗位族与薪酬分位")
    ws2["A1"] = f"{ent} · 五大岗位族结构与薪酬分位"
    ws2["A1"].font = _X_TITLE_FONT
    _x_header(ws2, 3, ["岗位族", "样本岗数", "占比(%)", "中位月薪(P50)", "P75高薪线", "代表岗位"])
    _x_rows(
        ws2, 4,
        [[r["family"], r["count"], r["share_pct"], r["median_display"], r["p75_display"], r["sample_titles"]] for r in (m.get("family_table") or [])],
        num_cols={2, 3},
        wrap_cols={6},
    )
    _x_widths(ws2, {1: 18, 2: 12, 3: 12, 4: 18, 5: 18, 6: 46})

    # Sheet 3: 城市基地与门槛
    ws3 = wb.create_sheet("城市基地与人才门槛")
    ws3["A1"] = f"{ent} · 主力招聘基地城市梯度 TOP 12"
    ws3["A1"].font = _X_TITLE_FONT
    _x_header(ws3, 3, ["城市", "城市能级", "样本岗数", "占比(%)", "中位月薪", "较全司中位溢价", "主力岗位族"])
    _x_rows(
        ws3, 4,
        [[r["city"], r["tier"], r["count"], r["share_pct"], r["median_display"], r["premium_vs_company"], r["top_family"]] for r in (m.get("city_table") or [])],
        num_cols={3, 4},
    )
    _x_widths(ws3, {1: 16, 2: 14, 3: 12, 4: 12, 5: 18, 6: 18, 7: 18})

    ss_on, deep_on = _enabled_flags(payload)
    # Sheet 4: 多年社保与专利趋势 (switch-aware)
    if ss_on or deep_on:
        ws4_name = "多年社保与专利趋势" if (ss_on and deep_on) else ("多年度年报社保走势" if ss_on else "历年专利申请趋势")
        ws4 = wb.create_sheet(ws4_name)
        cur4 = 1
        if ss_on:
            ws4["A1"] = f"{ent} · 多年度母公司年报社保参保明细（诚实披露未公示项）"
            ws4["A1"].font = _X_TITLE_FONT
            _x_header(ws4, 3, ["年度", "养老(人)", "医疗(人)", "失业(人)", "工伤(人)", "生育(人)", "缴费基数披露", "欠缴信息披露", "备注"])
            cur4 = _x_rows(
                ws4, 4,
                [[r["year"], r["old_age"], r["medical"], r["unemployment"], r["injury"], r["maternity"], r["base_display"], r["arrears_display"], r["note"]] for r in (m.get("social_security_rows") or [])] or [["-", "-", "-", "-", "-", "-", "-", "-", "暂无公开多年度社保记录"]],
                wrap_cols={9},
            )
            cur4 += 1
        if deep_on:
            ws4.cell(row=cur4, column=1, value="历年专利申请与研发投入趋势").font = _X_SEC_FONT
            cur4 += 1
            _x_header(ws4, cur4, ["年度", "申请总量", "发明申请", "发明授权", "实用新型", "外观设计"], fill=_X_SUB)
            _x_rows(
                ws4, cur4 + 1,
                [[r["year"], r["total"], r["invention_app"], r["invention_grant"], r["utility_model"], r["design"]] for r in (m.get("patent_trend_rows") or [])],
                num_cols={2, 3, 4, 5, 6},
            )
        _x_widths(ws4, {1: 12, 2: 14, 3: 14, 4: 14, 5: 14, 6: 14, 7: 18, 8: 18, 9: 42})

    # Sheet 5: 近期及历史司法记录 (only when deep_on)
    if deep_on:
        ws5 = wb.create_sheet("近期及历史司法记录")
        ws5["A1"] = f"{ent} · 司法与用工合规风险时效分层（切分点：{dual.get('cutoff_date', '-')}）"
        ws5["A1"].font = _X_TITLE_FONT
        _x_header(ws5, 3, ["时效分层", "风险类别", "条目数", "客观描述与最新日期"])
        d_rows: List[List[Any]] = []
        for it in (dual.get("current_items") or []):
            d_rows.append(["当前存续 / 近12个月新增", it.get("category", "-"), it.get("count", 0), it.get("label", "-")])
        for it in (dual.get("historical_items") or []):
            d_rows.append(["历史已结 / 12个月前", it.get("category", "-"), it.get("count", 0), it.get("label", "-")])
        if not d_rows:
            d_rows.append(["当前及历史清洁", "综合司法维度", 0, "未检出异常或涉诉记录"])
        _x_rows(ws5, 4, d_rows, num_cols={3}, wrap_cols={4})
        _x_widths(ws5, {1: 24, 2: 24, 3: 12, 4: 60})

    # Sheet 6: 在招岗位明细 + 口径页
    ws6 = wb.create_sheet("在招岗位清洗样本明细")
    _x_header(ws6, 1, ["序号", "职位名称", "岗位族", "城市", "城市能级", "学历", "年限", "标明薪资", "月薪中枢(元)", "发布日期"])
    _x_rows(
        ws6, 2,
        [[i, r.get("title", "-"), r.get("family", "-"), r.get("city", "-"), r.get("city_tier", "-"), r.get("education", "-"), r.get("seniority", "-"), r.get("salary_raw", "-"), r.get("monthly_mid") if r.get("monthly_mid") is not None else "-", r.get("published_date", "-")] for i, r in enumerate(m.get("positions") or [], start=1)],
        num_cols={1, 9},
        wrap_cols={2},
    )
    _x_widths(ws6, {1: 8, 2: 34, 3: 15, 4: 12, 5: 13, 6: 10, 7: 12, 8: 20, 9: 14, 10: 14})
    ws6.freeze_panes = "B2"

    _append_caliber_sheet(wb, subject_name=ent, cf=m.get("caliber_formal") or {}, hyg=m.get("data_hygiene") or {}, glossary=_get_scenario_glossary("pulse", payload))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 3. Editable Word (.docx) Renderer (all 3 modes: compare, pulse, enterprise)
# --------------------------------------------------------------------------- #

_D_NAVY = "0B3768"
_D_ACCENT = "0369A1"
_D_INK = "0F172A"
_D_SLATE = "334155"
_D_MUTED = "64748B"
_D_LIGHT = "E8F1FA"
_D_ZEBRA = "F8FBFF"
_D_PANEL = "F8FAFC"
_D_TONE: Dict[str, Tuple[str, str]] = {
    "navy": (_D_NAVY, _D_LIGHT),
    "accent": (_D_ACCENT, _D_LIGHT),
    "warn": ("B45309", "FEF3C7"),
    "risk": ("B91C1C", "FEE2E2"),
    "ok": ("047857", "ECFDF5"),
}


def _d_clean(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    txt = sanitize_scope_copy(val).replace("［", "【").replace("］", "】")
    return re.sub(r"\s+", " ", txt).strip() or default


def _d_shd(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(old)
    tc_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'))


def _d_margins(cell, *, top: int = 70, bottom: int = 70, left: int = 100, right: int = 100) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(old)
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _d_table_borders(table, border_color: str = "CBD5E1") -> None:
    tbl_pr = table._tbl.tblPr
    for old in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(old)
    tbl_pr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{_D_NAVY}"/>'
        '<w:left w:val="none"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{_D_NAVY}"/>'
        '<w:right w:val="none"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        '</w:tblBorders>'
    ))


def _d_run(run, *, size: float = 9.0, bold: bool = False, color: str = _D_INK) -> None:
    run.font.name = "PingFang SC"
    r_pr = run._r.get_or_add_rPr()
    rf = r_pr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        r_pr.insert(0, rf)
    rf.set(qn("w:ascii"), "PingFang SC")
    rf.set(qn("w:hAnsi"), "PingFang SC")
    rf.set(qn("w:eastAsia"), "PingFang SC")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def _d_sec_head(doc: docx.Document, title: str, sub: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(11)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _d_run(p.add_run(_d_clean(title, "")), size=11.5, bold=True, color=_D_NAVY)
    p._p.get_or_add_pPr().append(parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="3" w:color="{_D_NAVY}"/></w:pBdr>'
    ))
    if sub:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(4)
        sp.paragraph_format.keep_with_next = True
        _d_run(sp.add_run(_d_clean(sub, "")), size=8.5, color=_D_MUTED)


def _d_sub_head(doc: docx.Document, title: str, sub: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    _d_run(p.add_run(_d_clean(title, "")), size=10.0, bold=True, color=_D_NAVY)
    if sub:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(3)
        sp.paragraph_format.keep_with_next = True
        _d_run(sp.add_run(_d_clean(sub, "")), size=8.2, color=_D_MUTED)


def _d_callout(doc: docx.Document, title: str, body: str, *, tone: str = "navy") -> None:
    bd, bg = _D_TONE.get(tone, _D_TONE["navy"])
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl._tbl.tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none"/><w:bottom w:val="none"/><w:right w:val="none"/>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{bd}"/>'
        '</w:tblBorders>'
    ))
    row = tbl.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    cell = row.cells[0]
    cell.width = Cm(17.0)
    _d_shd(cell, bg)
    _d_margins(cell, top=75, bottom=75, left=130, right=115)
    p0 = cell.paragraphs[0]
    p0.paragraph_format.space_after = Pt(2)
    _d_run(p0.add_run(_d_clean(title, "")), size=9.5, bold=True, color=bd)
    p1 = cell.add_paragraph()
    p1.paragraph_format.space_after = Pt(0)
    _d_run(p1.add_run(_d_clean(body, "")), size=8.8, color=_D_SLATE)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(3)


def _d_table(doc: docx.Document, headers: Sequence[str], rows: Sequence[Sequence[Any]], col_widths_cm: Sequence[float]) -> None:
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _d_table_borders(tbl)
    hdr_row = tbl.rows[0]
    hdr_row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    hdr_row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for c_idx, h in enumerate(headers):
        cell = hdr_row.cells[c_idx]
        cell.width = Cm(col_widths_cm[c_idx])
        _d_shd(cell, _D_NAVY)
        _d_margins(cell, top=65, bottom=65, left=80, right=80)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        _d_run(p.add_run(_d_clean(h, "")), size=8.6, bold=True, color="FFFFFF")
    for r_idx, rvals in enumerate(rows):
        row = tbl.rows[r_idx + 1]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        bg = _D_ZEBRA if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, v in enumerate(rvals):
            cell = row.cells[c_idx]
            cell.width = Cm(col_widths_cm[c_idx])
            _d_shd(cell, bg)
            _d_margins(cell, top=55, bottom=55, left=80, right=80)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            _d_run(p.add_run(_d_clean(v, "-")), size=8.3, bold=(c_idx == 0), color=_D_INK if c_idx == 0 else _D_SLATE)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def _extract_echarts_svgs(cockpit_html: str) -> List[Tuple[str, str, str]]:
    """Extract (cid, title, svg_str) pairs from embedded static chart frames."""
    out: List[Tuple[str, str, str]] = []
    # Match chart-card or panel-card containing panel-title + chart-static svg
    pat = re.compile(
        r'<div class="(?:chart-card|panel-card)">\s*'
        r'<div class="panel-title">(.*?)</div>.*?'
        r'<div class="chart-static">(<svg[\s\S]*?</svg>)</div>',
        re.S,
    )
    for idx, m in enumerate(pat.finditer(cockpit_html), start=1):
        raw_t = re.sub(r"<[^>]+>", " ", m.group(1))
        title = re.sub(r"\s*ECharts\s*$", "", " ".join(raw_t.split())).strip() or f"可视化图表 {idx}"
        out.append((f"chart_{idx}", title, m.group(2)))
    return out


from chart_evidence import bind_chart_sources, launch_chart_browser


@bind_chart_sources
def _rasterize_svgs_batched(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    """Batch-rasterize (key, svg, width_px) into 2x Retina PNGs via one headless Chrome pass."""
    if not items:
        return {}
    blocks = [
        f'<div class="sw" id="s_{i}" style="display:inline-block;background:#ffffff;padding:8px;width:{int(w)}px;box-sizing:border-box;">{svg}</div>'
        for i, (_k, svg, w) in enumerate(items)
    ]
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:12px;background:#ffffff;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;}"
        ".sw svg{display:block;width:100%;height:auto;}"
        "</style></head><body>" + "".join(blocks) + "</body></html>"
    )
    png_map: Dict[str, bytes] = {}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = launch_chart_browser(p)
            try:
                ctx = browser.new_context(viewport={"width": 1080, "height": 1400}, device_scale_factor=2)
                page = ctx.new_page()
                page.set_content(doc_html, wait_until="load")
                for i, (key, _, _) in enumerate(items):
                    raw_b = page.locator(f"#s_{i}").screenshot(type="png")
                    if raw_b:
                        png_map[key] = raw_b
            finally:
                browser.close()
    except Exception:
        return {}
    return png_map


def _d_add_figure(doc: docx.Document, title: str, png_bytes: bytes) -> None:
    tbl = doc.add_table(rows=2, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _d_table_borders(tbl, border_color="CBD5E1")
    r0, r1 = tbl.rows[0], tbl.rows[1]
    r0._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    r1._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    c0, c1 = r0.cells[0], r1.cells[0]
    c0.width = Cm(17.0)
    c1.width = Cm(17.0)
    _d_shd(c0, _D_PANEL)
    _d_margins(c0, top=55, bottom=55, left=100, right=100)
    p0 = c0.paragraphs[0]
    p0.paragraph_format.space_after = Pt(0)
    p0.paragraph_format.keep_with_next = True
    _d_run(p0.add_run(_d_clean(title, "可视化图表")), size=9.0, bold=True, color=_D_NAVY)
    _d_shd(c1, "FFFFFF")
    _d_margins(c1, top=65, bottom=65, left=60, right=60)
    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p1.paragraph_format.space_after = Pt(0)
    p1.add_run().add_picture(io.BytesIO(png_bytes), width=Cm(15.6))
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def _d_cover_banner(doc: docx.Document, *, subject_name: str, report_title: str, subtitle: str, gen_date: str, is_dry: bool) -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    c = tbl.rows[0].cells[0]
    c.width = Cm(17.0)
    _d_shd(c, "0B2545")
    _d_margins(c, top=220, bottom=220, left=220, right=200)
    p_tag = c.paragraphs[0]
    p_tag.paragraph_format.space_after = Pt(6)
    _d_run(p_tag.add_run(f"企业用工与商业态势专项决策报告 ｜ {'样例演练' if is_dry else '真实公开数据'}"), size=8.5, bold=True, color="E2C17A")
    p_t = c.add_paragraph()
    p_t.paragraph_format.space_after = Pt(6)
    _d_run(p_t.add_run(_d_clean(f"{subject_name} · {report_title}")), size=16.5, bold=True, color="FFFFFF")
    p_s = c.add_paragraph()
    p_s.paragraph_format.space_after = Pt(6)
    _d_run(p_s.add_run(_d_clean(subtitle)), size=9.2, color="CBD5E1")
    p_m = c.add_paragraph()
    p_m.paragraph_format.space_after = Pt(0)
    _d_run(p_m.add_run(f"生成日期：{gen_date} ｜ 结构化交叉核验与离线图表版"), size=8.2, color="93C5FD")
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(6)


def build_recruitment_docx(payload: Mapping[str, Any], output_path: pathlib.Path, *, cockpit_html: str) -> pathlib.Path:
    """Build editable executive Word (.docx) for `compare`, `pulse`, or `enterprise` modes."""
    mode = resolve_scenario_mode(payload)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    meta = get_scenario_meta(mode)
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    is_dry = bool(ds.get("dry_run"))

    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.8)
    sec0.left_margin = Cm(2.0)
    sec0.right_margin = Cm(2.0)

    svgs = _extract_echarts_svgs(cockpit_html)
    png_map = _rasterize_svgs_batched([(cid, svg, 900) for cid, _t, svg in svgs])
    ss_on, deep_on = _enabled_flags(payload)
    _cn = ("一", "二", "三", "四", "五", "六", "七", "八")
    ch_idx = 0

    def _next_ch(title: str) -> str:
        nonlocal ch_idx
        lbl = _cn[ch_idx] if ch_idx < len(_cn) else str(ch_idx + 1)
        ch_idx += 1
        return f"{lbl}、{title}"

    if mode == "compare":
        m = core.get("peer_compare") or {}
        sname = str(m.get("subject_name") or "多企人才对标")
        peers = list(m.get("peers") or [])
        ledger = list(m.get("recent_ledger") or [])
        kpis = m.get("kpis") or {}
        cf = m.get("caliber_formal") or {}
        _d_cover_banner(doc, subject_name=sname, report_title=meta["docx_prefix"], subtitle=f"对标主体：{'、'.join(m.get('full_names') or [])}", gen_date=gen_date, is_dry=is_dry)

        # Ch1: 多企核心指标横向对照与四维可视化图谱
        ch1_sub = "覆盖全量在招体量、刷新周期、四分位薪酬竞争力、岗位族结构" + ("、年报社保" if ss_on else "") + "及四维可视化对标"
        _d_sec_head(doc, _next_ch("多企核心指标横向对照与四维可视化图谱"), ch1_sub)
        _d_sub_head(doc, "1.1 对标组关键量化指标概览")
        cmp_kpi_rows = [
            ["参与对标企业 / 合计在招", f"{kpis.get('peer_count', len(peers))} 家 · {int(kpis.get('combined_current_hiring') or 0):,} 人", f"近三月发布岗位合计 {int(kpis.get('combined_last3m_jobs') or 0):,} 岗"],
            ["中位薪酬竞争力领先", f"{kpis.get('pay_leader_name', '-')} · {kpis.get('pay_leader_p50', '-')}", "基于多页可解析人民币月薪样本中位数(P50)"],
            ["在招体量领先主体", f"{kpis.get('vol_leader_name', '-')} · {int(kpis.get('vol_leader_count') or 0):,} 人", f"累计入样有效在招岗位 {int(kpis.get('combined_sample_jobs') or 0):,} 条"],
        ]
        if deep_on:
            cmp_kpi_rows.append(["发明专利授权数最高", f"{kpis.get('pat_leader_name', '-')} · {int(kpis.get('pat_leader_inv') or 0):,} 件", "按公开记录统计发明专利授权件数"])
        _d_table(doc, ["核心量化维度", "对标组实测结果", "补充口径说明"], cmp_kpi_rows, [4.2, 5.2, 7.6])
        _d_sub_head(doc, "1.2 多企人才扩张与薪酬竞争力对照总表")
        if ss_on:
            _d_table(
                doc,
                ["企业与规模", "当前在招 / 近3月", "刷新周期", "中位(P50) / P25–P75", "P90 / 全量均薪", "岗位族结构", "母公司年报社保", "主力招聘城市"],
                [
                    [
                        f"{p.get('short_name') or p.get('enterprise', '-')}（{p.get('enterprise_scale', '-')}）",
                        f"{int(p.get('current_count') or 0):,} 人 / {int(p.get('last3m_jobs') or 0):,} 岗",
                        p.get("update_cycle_display", "-"),
                        f"{p.get('p50_display', '-')}（{p.get('p25_display', '-')}–{p.get('p75_display', '-')}）",
                        f"{p.get('p90_display', '-')} / {p.get('platform_avg_salary_display', '-')}",
                        f"研发 {p.get('rd_share_pct', 0)}%｜制造 {p.get('mfg_share_pct', 0)}%｜销售 {p.get('sales_share_pct', 0)}%",
                        f"{p.get('social_security_display', '-')}（欠缴：{p.get('social_security_arrears_display', '-')}）",
                        p.get("top_cities_display", "-"),
                    ]
                    for p in peers
                ],
                [2.3, 2.0, 1.4, 2.6, 2.3, 2.2, 2.1, 2.1],
            )
        else:
            _d_table(
                doc,
                ["对标企业", "当前在招 / 近3月", "刷新周期", "中位(P50) / P25–P75", "P90 / 全量均薪", "岗位族结构", "主力招聘城市"],
                [
                    [
                        f"{p.get('short_name') or p.get('enterprise', '-')}",
                        f"{int(p.get('current_count') or 0):,} 人 / {int(p.get('last3m_jobs') or 0):,} 岗",
                        p.get("update_cycle_display", "-"),
                        f"{p.get('p50_display', '-')}（{p.get('p25_display', '-')}–{p.get('p75_display', '-')}）",
                        f"{p.get('p90_display', '-')} / {p.get('platform_avg_salary_display', '-')}",
                        f"研发 {p.get('rd_share_pct', 0)}%｜制造 {p.get('mfg_share_pct', 0)}%｜销售 {p.get('sales_share_pct', 0)}%",
                        p.get("top_cities_display", "-"),
                    ]
                    for p in peers
                ],
                [2.4, 2.2, 1.5, 2.9, 2.6, 2.8, 2.6],
            )
        for idx, (cid, ctitle, _svg) in enumerate(svgs, start=1):
            if png_map.get(cid):
                _d_add_figure(doc, f"图 {idx}：{ctitle}", png_map[cid])

        # Ch2: 研发岗位、专利与招聘城市分布 (or 招聘城市分布 when deep_on=False)
        top_cities = list(m.get("top10_cities") or [])
        if deep_on:
            _d_sec_head(doc, _next_ch("研发岗位、专利与招聘城市分布"), "并列展示研发技术岗位占比、公开专利存量和主要招聘城市")
            _d_sub_head(doc, f"{ch_idx}.1 研发招聘密度与公开专利存量对照")
            _d_table(
                doc,
                ["主体", "研发岗占比", "专利总量", "发明授权", "发明授权占比(推算)", "发明申请", "实用新型", "招聘高频岗位词"],
                [
                    [
                        p.get("short_name", "-"),
                        f"{p.get('rd_share_pct', 0)}%",
                        f"{int(p.get('patent_total') or 0):,} 件",
                        f"{int(p.get('invention_grant_count') or 0):,} 件",
                        f"约 {float(p.get('invention_grant_ratio_pct') or 0):.2f}%",
                        f"{int(p.get('invention_app_count') or 0):,} 件",
                        f"{int(p.get('utility_model_count') or 0):,} 件",
                        "、".join(p.get("position_keywords") or []) or "-",
                    ]
                    for p in peers
                ],
                [1.8, 1.5, 1.8, 1.8, 2.1, 1.8, 1.7, 4.5],
            )
            if top_cities and peers:
                _d_sub_head(doc, f"{ch_idx}.2 核心招聘城市布局对照矩阵（TOP {len(top_cities)} 热门城市样本岗数）")
                city_headers = ["核心招聘城市"] + [str(p.get("short_name") or "-") for p in peers] + ["合计样本岗数"]
                city_rows: List[List[Any]] = []
                for cname in top_cities:
                    counts = [int((p.get("city_counts") or {}).get(cname) or 0) for p in peers]
                    city_rows.append([cname] + [f"{c} 岗" if c > 0 else "0" for c in counts] + [f"{sum(counts)} 岗"])
                n_p = len(peers)
                p_w = round(10.8 / max(1, n_p), 2)
                city_widths = [3.6] + [p_w] * n_p + [round(17.0 - 3.6 - p_w * n_p, 2)]
                _d_table(doc, city_headers, city_rows, city_widths)
        elif top_cities and peers:
            _d_sec_head(doc, _next_ch("核心招聘城市布局对照矩阵"), f"展示 TOP {len(top_cities)} 热门城市跨企招聘样本分布")
            city_headers = ["核心招聘城市"] + [str(p.get("short_name") or "-") for p in peers] + ["合计样本岗数"]
            city_rows = []
            for cname in top_cities:
                counts = [int((p.get("city_counts") or {}).get(cname) or 0) for p in peers]
                city_rows.append([cname] + [f"{c} 岗" if c > 0 else "0" for c in counts] + [f"{sum(counts)} 岗"])
            n_p = len(peers)
            p_w = round(10.8 / max(1, n_p), 2)
            city_widths = [3.6] + [p_w] * n_p + [round(17.0 - 3.6 - p_w * n_p, 2)]
            _d_table(doc, city_headers, city_rows, city_widths)

        # Ch3: 司法记录与用工合规对照 (only when deep_on)
        if deep_on:
            _d_sec_head(doc, _next_ch("司法记录与用工合规对照"), "严格分离当前存续/近12个月新增涉诉与12个月前历史陈案，避免陈旧记录误判当前状态")
            _d_sub_head(doc, f"{ch_idx}.1 多企司法与履约风险按时间归类总表")
            _d_table(
                doc,
                ["主体", "当前失信与限高", "近12月新增被执行", "12月前历史被执行", "裁判文书(近12月/历史)", "开庭公告(近12月/历史)", "时效分层结论"],
                [
                    [
                        p.get("short_name", "-"),
                        f"失信 {int(p.get('dishonest_count') or 0)} / 限高 {int(p.get('limit_high_count') or 0)}",
                        f"{int(p.get('enforcement_current_12m') or 0)} 条",
                        f"{int(p.get('enforcement_historical') or 0)} 条（累计 {int(p.get('enforcement_total') or 0)}｜最新 {p.get('enforcement_latest_historical') or '-'}）",
                        f"{int(p.get('judgment_current_12m') or 0)} / {int(p.get('judgment_historical') or 0)} 份（累计 {int(p.get('judgment_total') or 0):,}）",
                        f"{int(p.get('hearing_current_12m') or 0)} / {int(p.get('hearing_historical') or 0)} 条（累计 {int(p.get('hearing_total') or 0):,}）",
                        p.get("risk_verdict", "-"),
                    ]
                    for p in peers
                ],
                [1.6, 2.1, 1.8, 3.0, 2.7, 2.7, 3.1],
            )
            dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}
            d_rows = [["当前/近12月", it.get("category"), it.get("label")] for it in (dual.get("current_items") or [])] + [
                ["12月前历史", it.get("category"), it.get("label")] for it in (dual.get("historical_items") or [])
            ]
            if d_rows:
                _d_sub_head(doc, f"{ch_idx}.2 司法与履约风险时效明细追踪")
                _d_table(doc, ["时效分层", "主体与类别", "客观描述"], d_rows, [2.6, 3.8, 10.6])

        # Ch4: 多企代表性在招核心岗位薪酬横向明细
        if ledger:
            show_n = min(40, len(ledger))
            scope_lbl = f"前 {show_n} / 共 {len(ledger)} 岗" if len(ledger) > show_n else f"全量 {len(ledger)} 岗"
            _d_sec_head(doc, _next_ch(f"多企代表性在招核心岗位薪酬横向明细（{scope_lbl}）"), "按薪酬竞争力与发布时效展示跨企代表性在招岗位明细，完整岗位检索请以配套看板为准")
            led_rows = []
            for r in ledger[:show_n]:
                mid_s = f"{int(round(r['monthly_mid'])):,} 元" if isinstance(r.get("monthly_mid"), (int, float)) else "-"
                req_parts = [x for x in (f"学历:{r.get('education')}" if r.get("education") not in (None, "", "-") else "", f"年限:{r.get('seniority')}" if r.get("seniority") not in (None, "", "-") else "") if x]
                title_cell = f"{r.get('title', '-')}" + (f"（{'｜'.join(req_parts)}）" if req_parts else "")
                city_cell = f"{r.get('city', '-')}" + (f"（{r.get('city_tier')}）" if r.get("city_tier") not in (None, "", "-") else "")
                led_rows.append([
                    r.get("peer", "-"),
                    title_cell,
                    r.get("family", "-"),
                    city_cell,
                    r.get("salary_raw", "-"),
                    mid_s,
                    r.get("published_date", "-"),
                ])
            _d_table(
                doc,
                ["企业", "岗位名称与要求", "岗位族", "工作城市", "标明薪资", "月薪中枢", "发布日期"],
                led_rows,
                [1.6, 4.4, 2.1, 2.3, 2.7, 1.9, 2.0],
            )

        _d_sec_head(doc, "附录一：口径与边界", "数据范围、参考依据与阅读提示")
        _d_table(doc, ["口径项", "详细说明"], [["数据范围", cf.get("data_scope")], ["参考依据", cf.get("reference_basis")], ["需要注意的点", cf.get("attention_text")]], [3.2, 13.8])

        _d_sec_head(doc, "附录二：指标口径与专业术语注释")
        _d_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in _get_scenario_glossary("compare", payload)], [4.2, 12.8])

    elif mode == "pulse":
        m = core.get("operating_pulse") or {}
        ps = m.get("peer_summary") or {}
        ent = str(m.get("enterprise") or "目标企业")
        cf = m.get("caliber_formal") or {}
        cov_sub = f"招聘热度评级：{m.get('hiring_temperature', '-')} ｜ {'四维先行指标交叉核验' if (ss_on and deep_on) else '招聘先行指标监测'}"
        _d_cover_banner(doc, subject_name=ent, report_title=meta["docx_prefix"], subtitle=cov_sub, gen_date=gen_date, is_dry=is_dry)

        # Ch1: 招聘、参保、专利与司法记录 (dynamic title/rows)
        pulse_dims = ["招聘"]
        pulse_sub_bits = ["在招岗位"]
        if ss_on:
            pulse_dims.append("参保")
            pulse_sub_bits.append("历年参保人数")
        if deep_on:
            pulse_dims.extend(["专利", "司法记录"])
            pulse_sub_bits.extend(["专利记录", "司法记录"])
        ch1_title = "、".join(pulse_dims[:-1]) + "与" + pulse_dims[-1] if len(pulse_dims) >= 2 else "招聘扩张与薪酬分位态势"
        ch1_sub = "、".join(pulse_sub_bits) if len(pulse_sub_bits) >= 2 else "在招岗位、薪酬分位与核心城市布局"
        _d_sec_head(doc, _next_ch(ch1_title), ch1_sub)
        _d_sub_head(doc, "1.1 经营脉搏核心量化指标汇总")
        edu_txt = "、".join(f"{x.get('label')}({x.get('count')}岗)" for x in (m.get("education_top") or [])[:4]) or "-"
        sen_txt = "、".join(f"{x.get('label')}({x.get('count')}岗)" for x in (m.get("seniority_top") or [])[:4]) or "-"
        pulse_kpi_rows = [
            ["招聘热度评级 / 在招规模", f"{int(ps.get('current_count') or 0):,} 人（{m.get('hiring_temperature', '-')}）", f"近3月发布 {int(ps.get('last3m_jobs') or 0):,} 岗｜刷新周期 {ps.get('update_cycle_display', '-')}"],
            ["样本中位月薪 / 高薪分位", f"{ps.get('p50_display', '-')}", _fmt_kv([("P75", ps.get("p75_display")), ("P90", ps.get("p90_display")), ("全量均薪", ps.get("platform_avg_salary_display"))], sep="｜")],
        ]
        if ss_on:
            pulse_kpi_rows.append(["母公司最新年报社保 / 规模", f"{ps.get('social_security_display', '-')}", _fmt_kv([("企业规模", ps.get("enterprise_scale")), ("欠缴披露", ps.get("social_security_arrears_display"))], sep="｜")])
        if deep_on:
            pulse_kpi_rows.extend([
                ["专利存量 / 研发招聘密度", f"{int(ps.get('patent_total') or 0):,} 件（发明授权 {int(ps.get('invention_grant_count') or 0):,} 件）", f"样本研发技术岗占比 {ps.get('rd_share_pct', 0)}%｜交叉印证持续研发投入"],
                ["近期及历史司法记录概览", f"近12月新增被执行 {int(ps.get('enforcement_current_12m') or 0)} 条 / 失信限高 {int(ps.get('dishonest_count') or 0)}/{int(ps.get('limit_high_count') or 0)}", f"历史被执行 {int(ps.get('enforcement_historical') or 0)} 条（最新 {ps.get('enforcement_latest_historical') or '-'}）｜{ps.get('risk_verdict', '-')}"],
            ])
        pulse_kpi_rows.append(["招聘门槛与出海线索", f"涉外/出海岗位线索 {int(m.get('overseas_count') or 0)} 条", _fmt_kv([("主力学历", edu_txt), ("主力年限", sen_txt)], sep="｜")])
        _d_table(doc, ["核心监测维度", "当前观测结果", "口径与交叉印证说明"], pulse_kpi_rows, [4.0, 4.8, 8.2])
        for idx, (cid, ctitle, _svg) in enumerate(svgs, start=1):
            if png_map.get(cid):
                _d_add_figure(doc, f"图 {idx}：{ctitle}", png_map[cid])

        # Ch2: 多年度社保参保人数、岗位族薪酬结构与全国核心基地城市招聘布局
        ch2_t = "多年度社保参保人数、岗位族薪酬结构与核心基地城市布局" if ss_on else "岗位族薪酬结构与核心基地城市布局"
        ch2_s = "透明呈现母公司单主体年报社保演变，并下钻五大岗位族与全国核心基地城市梯度" if ss_on else "下钻五大岗位族薪酬中位数与全国核心基地城市梯度"
        _d_sec_head(doc, _next_ch(ch2_t), ch2_s)
        sub_n = 0
        ss_rows = list(m.get("social_security_rows") or []) if ss_on else []
        if ss_on and ss_rows:
            sub_n += 1
            _d_sub_head(doc, f"{ch_idx}.{sub_n} 多年度工商年报社保参保明细（母公司单主体口径）")
            _d_table(
                doc,
                ["年度", "养老(人)", "医疗(人)", "失业(人)", "工伤(人)", "生育(人)", "缴费基数 / 欠缴披露", "口径说明"],
                [
                    [
                        f"{r.get('year', '-')}年报",
                        r.get("old_age", "-"),
                        r.get("medical", "-"),
                        r.get("unemployment", "-"),
                        r.get("injury", "-"),
                        r.get("maternity", "-"),
                        _fmt_kv([("基数", r.get("base_display")), ("欠缴", r.get("arrears_display"))], sep="｜", fallback="未披露"),
                        r.get("note", "-"),
                    ]
                    for r in ss_rows
                ],
                [1.5, 1.5, 1.5, 1.5, 1.5, 1.5, 3.6, 4.4],
            )
        fam_rows = list(m.get("family_table") or [])
        if fam_rows:
            sub_n += 1
            _d_sub_head(doc, f"{ch_idx}.{sub_n} 五大岗位族招聘结构与薪酬中位数拆解")
            _d_table(
                doc,
                ["岗位族", "样本岗数", "占比", "中位月薪(P50)", "P75高薪线", "代表岗位"],
                [[r["family"], str(r["count"]), f"{r['share_pct']}%", r["median_display"], r["p75_display"], r["sample_titles"]] for r in fam_rows],
                [2.4, 1.6, 1.4, 2.4, 2.4, 6.8],
            )
        city_rows = list(m.get("city_table") or [])
        if city_rows:
            sub_n += 1
            _d_sub_head(doc, f"{ch_idx}.{sub_n} 全国核心基地城市招聘布局排行表（全 {len(city_rows)} 城）")
            _d_table(
                doc,
                ["城市", "能级", "样本岗数", "占比", "中位月薪", "较全司中位溢价", "主力岗位族"],
                [
                    [
                        r.get("city", "-"),
                        r.get("tier", "-"),
                        str(r.get("count", 0)),
                        f"{r.get('share_pct', 0)}%",
                        r.get("median_display", "-"),
                        r.get("premium_vs_company", "-"),
                        r.get("top_family", "-"),
                    ]
                    for r in city_rows
                ],
                [2.4, 2.2, 1.8, 1.5, 2.8, 2.6, 3.7],
            )

        # Ch3: 司法记录与用工合规研判 (only when deep_on)
        if deep_on:
            dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}
            _d_sec_head(doc, _next_ch("司法记录与用工合规研判"), f"切分点：{dual.get('cutoff_date', '-')} ｜ 严格区分当前存续/近12月新增动态与12月前历史记录")
            d_rows = [["当前存续/近12月", it.get("category"), it.get("label")] for it in (dual.get("current_items") or [])] + [
                ["历史已结/12月前", it.get("category"), it.get("label")] for it in (dual.get("historical_items") or [])
            ]
            if d_rows:
                _d_table(doc, ["时效分层", "风险类别", "客观描述与最新日期"], d_rows, [2.8, 3.6, 10.6])
            else:
                p_empty = doc.add_paragraph()
                _d_run(p_empty.add_run("公开司法与用工合规维度暂未检出当前存续或历史异常记录。"), size=8.8, color=_D_MUTED)

        # Ch4: 在招代表岗位清洗样本明细
        positions = list(m.get("positions") or [])
        if positions:
            show_n = min(40, len(positions))
            scope_lbl = f"前 {show_n} / 共 {len(positions)} 岗" if len(positions) > show_n else f"全量 {len(positions)} 岗"
            _d_sec_head(doc, _next_ch(f"在招代表岗位清洗样本明细（{scope_lbl}）"), "展示高关注度代表性在招岗位明细与薪酬中枢，全量岗位筛选与检索请以配套看板为准")
            pos_rows = []
            for idx, r in enumerate(positions[:show_n], start=1):
                mid_s = f"{int(round(r['monthly_mid'])):,} 元" if isinstance(r.get("monthly_mid"), (int, float)) else "-"
                req_parts = [x for x in (f"学历:{r.get('education')}" if r.get("education") not in (None, "", "-") else "", f"年限:{r.get('seniority')}" if r.get("seniority") not in (None, "", "-") else "") if x]
                title_cell = f"{r.get('title', '-')}" + (f"（{'｜'.join(req_parts)}）" if req_parts else "")
                pos_rows.append([
                    str(idx),
                    title_cell,
                    r.get("family", "-"),
                    r.get("city", "-"),
                    r.get("city_tier", "-"),
                    r.get("salary_raw", "-"),
                    mid_s,
                    r.get("published_date", "-"),
                ])
            _d_table(
                doc,
                ["#", "职位名称与门槛", "岗位族", "城市", "能级", "标明薪资", "月薪中枢", "发布日期"],
                pos_rows,
                [0.8, 4.5, 2.0, 1.7, 1.8, 2.5, 1.8, 1.9],
            )

        _d_sec_head(doc, "附录一：口径与边界", "数据范围、参考依据与阅读提示")
        _d_table(doc, ["口径项", "详细说明"], [["数据范围", cf.get("data_scope")], ["参考依据", cf.get("reference_basis")], ["需要注意的点", cf.get("attention_text")]], [3.2, 13.8])

        _d_sec_head(doc, "附录二：指标口径与专业术语注释")
        _d_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in _get_scenario_glossary("pulse", payload)], [4.2, 12.8])

    else:  # standard enterprise mode
        subj = payload.get("subject") or {}
        ent = str(subj.get("enterprise") or subj.get("match_raw") or "目标企业")
        from v2_visual_kit import _extract_caliber
        cal = _extract_caliber(payload)
        model = core.get("labor_cost_model") or {}
        forensics = core.get("recruitment_forensics") or {}
        ent_sub_fallback = "用工成本结构、城市薪酬梯度与司法按时间归类分析" if deep_on else "用工成本结构、岗位族配置与城市薪酬梯度分析"
        _d_cover_banner(doc, subject_name=ent, report_title=meta["docx_prefix"], subtitle=__import__("docx_report_kit")._fit_complete_clauses(str(payload.get("summary") or ent_sub_fallback), max_chars=220, end_period=True), gen_date=gen_date, is_dry=is_dry)

        # Ch1: 核心量化指标、岗位族成本模型与四维可视化图谱
        _d_sec_head(doc, _next_ch("核心量化指标、岗位族成本模型与四维可视化图谱"), "汇集核心量化指标、五大岗位族薪酬与月度预算模型及四维可视化分析图谱")
        kpi_metrics = [x for x in (payload.get("metrics") or []) if isinstance(x, Mapping)]
        if kpi_metrics:
            _d_sub_head(doc, "1.1 核心用工与薪酬量化指标总览")
            _d_table(
                doc,
                ["核心指标", "当前值", "业务口径说明"],
                [[str(m_it.get("label") or "-"), str(m_it.get("value") or "-"), str(m_it.get("hint") or "-")] for m_it in kpi_metrics[:8]],
                [3.8, 3.2, 10.0],
            )
        fam_rows = list(model.get("family_breakdown") or [])
        if fam_rows:
            _d_sub_head(doc, "1.2 岗位族样本薪酬与月度显性预算模型")
            _d_table(
                doc,
                ["岗位族", "样本岗数", "占比", "月薪中枢均值(元)", "月预算区间(万)", "代表岗位"],
                [[r["family"], str(r["count"]), f"{r['share_pct']}%", f"{int(round(r['avg_monthly_mid'])):,}" if r.get("avg_monthly_mid") else "-", f"{r.get('sample_monthly_budget_min_wan', 0)}–{r.get('sample_monthly_budget_max_wan', 0)}", "、".join(r.get("sample_titles") or [])] for r in fam_rows],
                [2.4, 1.5, 1.5, 2.6, 2.8, 6.2],
            )
        for idx, (cid, ctitle, _svg) in enumerate(svgs, start=1):
            if png_map.get(cid):
                _d_add_figure(doc, f"图 {idx}：{ctitle}", png_map[cid])

        # Ch2: 多维交叉核对信号总表与城市薪酬溢价梯度 (or 城市薪酬溢价梯度与商业态势信号 when deep_on=False)
        ch2_ent_t = "多维交叉核对信号总表与城市薪酬溢价梯度" if deep_on else "核心招聘城市薪酬溢价梯度与用工结构信号"
        ch2_ent_s = "交叉核对专利存量、劳资司法与商业用工姿态信号，并拆解核心招聘城市薪酬溢价梯度" if deep_on else "拆解核心招聘城市薪酬溢价梯度与商业用工结构信号"
        _d_sec_head(doc, _next_ch(ch2_ent_t), ch2_ent_s)
        sub_e = 0
        l4_checks = list(forensics.get("l4_cross_checks") or []) if deep_on else []
        if deep_on and l4_checks:
            sub_e += 1
            _d_sub_head(doc, f"{ch_idx}.{sub_e} 多维交叉核对信号总表")
            _d_table(
                doc,
                ["多维交叉核对维度", "关注级", "客观信号", "核验提示"],
                [[x.get("dimension", "-"), x.get("severity", "-"), x.get("signal", "-"), x.get("note", "-")] for x in l4_checks],
                [3.0, 1.8, 6.4, 5.8],
            )
        city_bench = list(forensics.get("city_salary_benchmark") or [])
        city_matrix = list(model.get("city_matrix") or [])
        if city_matrix or city_bench:
            sub_e += 1
            _d_sub_head(doc, f"{ch_idx}.{sub_e} 核心招聘城市均值/中位薪酬溢价梯度（TOP 12）")
            bench_map = {str(b.get("city") or ""): b for b in city_bench if b.get("city")}
            c_rows: List[List[Any]] = []
            if city_matrix:
                for cm in city_matrix[:12]:
                    cname = str(cm.get("city") or "-")
                    bm = bench_map.get(cname) or {}
                    avg_s = f"{int(round(cm['avg_monthly_mid'])):,} 元" if isinstance(cm.get("avg_monthly_mid"), (int, float)) else "-"
                    c_rows.append([
                        cname,
                        cm.get("tier", "-"),
                        str(cm.get("count", 0)),
                        f"{cm.get('share_pct', 0)}%",
                        avg_s,
                        bm.get("median_pay", "-"),
                        bm.get("premium_vs_company", "-"),
                        f"{cm.get('top_family', '-')}（{bm.get('positioning')}）" if bm.get("positioning") else cm.get("top_family", "-"),
                    ])
            else:
                for bm in city_bench[:12]:
                    c_rows.append([
                        bm.get("city", "-"),
                        "-",
                        str(bm.get("sample_count", 0)),
                        "-",
                        "-",
                        bm.get("median_pay", "-"),
                        bm.get("premium_vs_company", "-"),
                        bm.get("positioning", "-"),
                    ])
            _d_table(
                doc,
                ["城市", "能级", "样本岗数", "占比", "均值月薪", "中位月薪(P50)", "较全司溢价", "主力岗位族 / 定位"],
                c_rows,
                [2.0, 1.8, 1.4, 1.3, 2.2, 2.3, 2.0, 4.0],
            )
        posture_sigs = list(model.get("commercial_posture_signals") or [])
        if posture_sigs:
            sub_e += 1
            _d_sub_head(doc, f"{ch_idx}.{sub_e} 商业态势与用工结构观测信号")
            _d_table(
                doc,
                ["态势信号", "客观证据", "业务解读"],
                [[s.get("signal", "-"), s.get("evidence", "-"), s.get("interpretation", "-")] for s in posture_sigs[:6]],
                [3.4, 6.8, 6.8],
            )

        # Ch3: 司法与用工合规风险时效分层 (only when deep_on)
        if deep_on:
            dual = payload.get("risk_dual_track") or {}
            d_rows = [["当前存续/近12月", it.get("category"), it.get("label")] for it in (dual.get("current_items") or [])] + [
                ["历史已结/12月前", it.get("category"), it.get("label")] for it in (dual.get("historical_items") or [])
            ]
            _d_sec_head(doc, _next_ch("司法与用工合规风险时效分层（当前存续/近12月 vs 历史已结）"), f"切分点：{dual.get('cutoff_date', '-')} ｜ {dual.get('verdict', '-')}")
            if d_rows:
                _d_table(doc, ["时效分层", "风险类别", "客观描述与最新日期"], d_rows, [2.8, 3.6, 10.6])
            else:
                p_empty = doc.add_paragraph()
                _d_run(p_empty.add_run("公开司法与用工合规维度暂未检出当前存续或历史异常记录。"), size=8.8, color=_D_MUTED)

        # Ch4: 在招代表核心岗位与薪酬明细台账
        positions = list(model.get("normalized_positions") or [])
        if positions:
            show_n = min(40, len(positions))
            scope_lbl = f"前 {show_n} / 共 {len(positions)} 岗" if len(positions) > show_n else f"全量 {len(positions)} 岗"
            _d_sec_head(doc, _next_ch(f"在招代表核心岗位与薪酬明细台账（{scope_lbl}）"), "展示代表性在招岗位明细与月薪中枢，完整岗位下钻与筛选请以配套看板为准")
            pos_rows = []
            for idx, r in enumerate(positions[:show_n], start=1):
                mid_s = f"{int(round(r['monthly_mid'])):,} 元" if isinstance(r.get("monthly_mid"), (int, float)) else "-"
                pos_rows.append([
                    str(r.get("index") or idx),
                    r.get("title", "-"),
                    r.get("family", "-"),
                    r.get("city", "-"),
                    r.get("city_tier", "-"),
                    r.get("salary_raw", "-"),
                    mid_s,
                    r.get("published_date", "-"),
                ])
            _d_table(
                doc,
                ["#", "职位名称", "岗位族", "城市", "城市能级", "原始薪酬", "月薪中枢", "发布日期"],
                pos_rows,
                [0.9, 4.3, 2.2, 1.8, 1.8, 2.2, 1.9, 1.9],
            )

        _d_sec_head(doc, "附录一：口径与边界")
        _d_table(doc, ["口径项", "详细说明"], [["数据范围", cal.get("data_scope")], ["参考依据", cal.get("reference_basis")], ["需要注意的点", cal.get("attention_text")]], [3.2, 13.8])
        _d_sec_head(doc, "附录二：指标口径与专业术语注释")
        _d_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in get_domain_glossary(payload)], [4.2, 12.8])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 4. Executive IM Brief Markdown Renderer (`compare` & `pulse`)
# --------------------------------------------------------------------------- #

def render_scenario_brief_markdown(payload: Mapping[str, Any]) -> str:
    mode = resolve_scenario_mode(payload)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    metrics = [x for x in (payload.get("metrics") or []) if isinstance(x, Mapping)]

    if mode == "compare":
        m = core.get("peer_compare") or {}
        sname = str(m.get("subject_name") or "多企人才对标")
        cf = m.get("caliber_formal") or {}
        hyg = m.get("data_hygiene") or {}
        peers = list(m.get("peers") or [])
        dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}

        lines = [f"# 多企人才对标速报 · {sname}", "", "## 一、核心竞争研判", ""]
        for c in (m.get("executive_highlights") or [])[:4]:
            lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")
        lines.extend([
            "", "## 二、口径与边界", "",
            f"- **数据范围**：{sanitize_scope_copy(cf.get('data_scope', '-'))}",
            f"- **参考依据**：{sanitize_scope_copy(cf.get('reference_basis', '-'))}",
            f"- **需要注意的点**：{sanitize_scope_copy(cf.get('attention_text', '-'))}",
            "", "## 三、核心量化指标与多企对照", "",
            "| 核心指标 | 数值 | 口径说明 |", "| --- | --- | --- |",
        ])
        for mt in metrics[:6]:
            lines.append(f"| **{mt.get('label', '-')}** | `{mt.get('value', '-')}` | {sanitize_scope_copy(mt.get('hint', '-'))} |")
        lines.extend([
            "", "| 对标企业 | 当前在招人数 | 刷新周期 | P25 / 中位(P50) / P75 / P90 | 研发 / 制造占比 | 发明授权 | 近12月/历史被执行 |",
            "| --- | ---: | --- | --- | --- | ---: | --- |",
        ])
        for p in peers:
            lines.append(
                f"| **{p['short_name']}** | `{p['current_count']:,} 人` | {p['update_cycle_display']} | {p['p25_display']} / `{p['p50_display']}` / {p['p75_display']} / {p['p90_display']} | 研发 {p['rd_share_pct']}% / 制造 {p['mfg_share_pct']}% | `{p['invention_grant_count']:,} 件` | 近12月 `{p['enforcement_current_12m']}` / 历史 `{p['enforcement_historical']}` |"
            )
        lines.extend(["", "## 四、近期及历史司法记录摘要", ""])
        if dual:
            lines.append(f"- **综合结论**：{dual.get('verdict', '-')}（切分点：`{dual.get('cutoff_date', '-')}`）")
            cur_s = "；".join(f"{x.get('category')}：{x.get('label')}" for x in (dual.get("current_items") or [])[:6])
            hist_s = "；".join(f"{x.get('category')}：{x.get('label')}" for x in (dual.get("historical_items") or [])[:6])
            if cur_s:
                lines.append(f"- **当前存续 / 近12个月新增**：{cur_s}")
            if hist_s:
                lines.append(f"- **历史已结 / 12个月前**：{hist_s}")
        lines.extend(["", "## 五、数据问题发现以及处理方式", "", f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}"])
        for fa in (hyg.get("findings_and_actions") or []):
            lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
        lines.extend(["", "## 六、指标口径与专业术语注释", ""])
        for t, d in _get_scenario_glossary("compare", payload):
            lines.append(f"- **{t}**：{d}")
        lines.extend(["", "---", f"注：完整交互式对比看板、离线图表与可编辑台账请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成时间：{gen_date}）。"])
        return "\n".join(lines).rstrip() + "\n"

    # pulse mode
    m = core.get("operating_pulse") or {}
    ent = str(m.get("enterprise") or "目标企业")
    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or {}
    dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}
    ss_rows = list(m.get("social_security_rows") or [])

    lines = [f"# 经营脉搏监测速报 · {ent}", "", "## 一、经营脉搏四维核心研判", ""]
    for c in (m.get("executive_highlights") or [])[:4]:
        lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")
    lines.extend([
        "", "## 二、口径与边界", "",
        f"- **数据范围**：{sanitize_scope_copy(cf.get('data_scope', '-'))}",
        f"- **参考依据**：{sanitize_scope_copy(cf.get('reference_basis', '-'))}",
        f"- **需要注意的点**：{sanitize_scope_copy(cf.get('attention_text', '-'))}",
        "", "## 三、核心量化监测指标", "",
        "| 指标 | 监测值 | 口径说明 |", "| --- | --- | --- |",
    ])
    for mt in metrics[:6]:
        lines.append(f"| **{mt.get('label', '-')}** | `{mt.get('value', '-')}` | {sanitize_scope_copy(mt.get('hint', '-'))} |")

    if ss_rows:
        lines.extend(["", "### 多年度母公司年报社保参保走势", "", "| 年度 | 养老参保(人) | 缴费基数披露 | 欠缴信息披露 | 口径说明 |", "| --- | ---: | --- | --- | --- |"])
        for r in ss_rows:
            lines.append(f"| {r['year']} 年报 | `{r['old_age']}` | {r['base_display']} | {r['arrears_display']} | {r['note']} |")

    lines.extend(["", "## 四、司法风险时效分层（当前存续/近12月 vs 历史已结）", ""])
    if dual:
        lines.append(f"- **综合结论**：{dual.get('verdict', '-')}（切分点：`{dual.get('cutoff_date', '-')}`）")
        cur_s = "；".join(str(x.get("label") or "") for x in (dual.get("current_items") or [])[:6])
        hist_s = "；".join(str(x.get("label") or "") for x in (dual.get("historical_items") or [])[:6])
        lines.append(f"- **当前存续 / 近12个月新增**：{cur_s or '未检出当前在列或近12个月新增实质风险'}")
        if hist_s:
            lines.append(f"- **历史已结 / 12个月前**：{hist_s}")

    lines.extend(["", "## 五、数据问题发现以及处理方式", "", f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}"])
    for fa in (hyg.get("findings_and_actions") or []):
        lines.append(f"- **{fa.get('问题类型', '-')}**：{fa.get('发现情况', '-')} → 处理方式：{fa.get('处理方式', '-')}")
    lines.extend(["", "## 六、指标口径与专业术语注释", ""])
    for t, d in _get_scenario_glossary("pulse", payload):
        lines.append(f"- **{t}**：{d}")
    lines.extend(["", "---", f"注：完整交互式经营脉搏看板、离线图表与可编辑台账请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成时间：{gen_date}）。"])
    return "\n".join(lines).rstrip() + "\n"
