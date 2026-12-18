"""Attach a scene-specific, offline opening to the finished interactive report."""
import base64
from functools import lru_cache
from html import escape, unescape
from io import BytesIO
from pathlib import Path
import re

from html_brief import brief
from word_design import DESIGNS, illustration, tint
from word_scenario import scenario_id

# Labels describe the next section rather than the generic rendering component.
SECTIONS = {
    3: "招投标记录", 4: "采购方与中标企业", 5: "租金与入驻企业", 6: "分省办公网点",
    7: "办公地址与园区", 8: "入驻企业名录", 9: "分区园区名单", 29: "展商与参展频次",
    30: "参展记录与重合展会", 34: "客户与供应商", 35: "共同客户与渠道",
    53: "技术分布与专利清单", 62: "岗位与薪酬对照", 63: "岗位及城市分布",
    64: "招聘变化与用工记录", 65: "品牌门店分布", 66: "城市与门店明细",
    67: "商圈与消费区间", 68: "供应商核查记录", 69: "行业与下游企业",
    70: "应用行业与共同买家", 71: "买家分布与验厂情况", 80: "项目与招标公告",
}
_TOP = re.compile(
    r'(?P<body><body[^>]*>)\s*<(?P<tag>header|div) class="topbar">.*?'
    r'<h1[^>]*>(?P<title>.*?)</h1>.*?(?P<controls><div class="actions">.*?</div>)\s*</(?P=tag)>',
    re.S,
)


@lru_cache(maxsize=4)
def _art(scene):
    """Reuse the illustration band from the scene's print artwork, without any text."""
    from PIL import Image
    layout = DESIGNS[scene].layout
    top = {"atlas": 111, "summit": 110, "journal": 288, "dossier": 449}.get(layout, 407)
    out = BytesIO()
    with Image.open(BytesIO(illustration(scene))) as page:
        y = round(top * page.height / 842)
        band = page.crop((0, y, page.width, y + 504))
        band.thumbnail((1200, 360), Image.Resampling.LANCZOS)
        band.save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode("ascii")


def _subject(title, scene):
    name = unescape(re.sub(r'<[^>]*>', '', title)).strip()
    name = re.split(r'\s*·\s+(?=[^·]*$)', name)[0]
    if scene == 9:
        name = name.removesuffix("·产业园筛选").replace(",", " · ")
    if scene == 29:
        name = name.replace("高活展商", "参展企业")
    if scene == 53:
        name = name.removeprefix("「").removesuffix("」")
    names = re.split(r'\s+vs\.?\s+', name, flags=re.I)
    if len(names) > 2:
        return "、".join(names[:-1]) + "与" + names[-1]
    return " 与 ".join(names)


def _navigation(match, scene):
    nav = re.sub(r'<span[^>]*>\s*板块直达：\s*</span>', '', match[0])
    for old, new in (
        ("专业分析看板", SECTIONS[scene]), ("附录备注（口径·术语）", "数据口径与术语"),
        ("招标/中标双画像", "招标与中标"), ("深度取证", "公告核查"),
        ("周期复购与潜在商机", "复购与拟建项目"), ("玩家与甲方", "中标企业与采购方"),
        ("景气与价格带", "采购走势与金额区间"), ("板块直达", "报告目录"),
    ):
        nav = nav.replace(old, new)
    return nav


def compose(doc, payload):
    scene = scenario_id(payload)
    if scene not in SECTIONS or 'id="report-opening"' in doc:
        return doc
    top = _TOP.search(doc)
    if not top:
        raise ValueError("未找到报告标题与操作栏，请检查网页结构")
    design = DESIGNS[scene]
    subject = escape(_subject(top["title"], scene))
    story, facts = brief(payload, scene)
    source = payload.get("data_source") or {}
    stamp = str(source.get("generated_at") or "")[:10]
    date = f'<time>{escape(stamp)}</time>' if re.fullmatch(r'\d{4}-\d{2}-\d{2}', stamp) else ''
    sample = '<span>样例演练</span>' if source.get("dry_run") else ''
    metrics = ''.join(
        f'<div><dt>{escape(key)}</dt><dd class="{"long" if len(value) > 13 else "short"}">{escape(value)}</dd></div>'
        for key, value in facts
    )
    body = top["body"]
    if scene in {5, 7, 8, 9}:
        # The location reports provide a light mode on top of a dark default.
        body = body.replace('<body>', '<body class="theme-light">')
    header = (
        f'<header id="report-opening" data-scene="{scene}" data-layout="{design.layout}">'
        '<div class="opening-inner"><div class="opening-line">'
        f'<div class="opening-label"><strong>{design.label}</strong>{date}{sample}</div>{top["controls"]}</div>'
        f'<div class="opening-story"><div class="opening-copy"><h1>{subject}</h1>'
        + (f'<p>{escape(story)}</p>' if story else '')
        + f'</div><img alt="" width="1200" height="360" src="data:image/png;base64,{_art(scene)}"></div>'
        + (f'<dl>{metrics}</dl>' if metrics else '')
        + '</div></header>'
    )
    head = re.sub(r'<title>.*?</title>', lambda _: f'<title>{subject} · {design.label}</title>',
                  doc[:top.start()], count=1, flags=re.S)
    palette = (f'body{{--pub-ink:#{design.ink};--pub-accent:#{design.accent};'
               f'--pub-rule:#{tint(design.accent, .21)};--pub-wash:#{tint(design.accent, .055)};}}')
    head = head.replace('</head>', '<style>' + palette + CSS + '</style></head>', 1)
    content = re.sub(r'<nav class="(?:v2|bv)-quicknav".*?</nav>', lambda m: _navigation(m, scene),
                     doc[top.end():], count=1, flags=re.S)
    # The appendix is generated from the original metric names and scope notes.
    if scene in (4, 30):
        old_labels = {
            4: (("中标玩家", "中标企业"), ("竞争玩家格局", "中标企业分布"), ("标杆玩家", "重点企业")),
            30: (("同届重合交锋展会", "同届共同参展的展会"), ("差异化阵地与区域下沉", "参展地区差异")),
        }
        def appendix(match):
            section = match[0]
            for before, after in old_labels[scene]:
                section = section.replace(before, after)
            return section
        content = re.sub(r'<section class="v2-appendix-box" id="v2-appendix".*?</section>',
                         appendix, content, count=1, flags=re.S)
    return head + body + header + content


def apply_html_style(deliverables, bundle):
    for item in deliverables:
        path = Path(item["path"])
        if path.suffix.lower() == ".html" and path.is_file() and not path.is_symlink():
            doc = path.read_text(encoding="utf-8")
            result = compose(doc, bundle)
            if doc != result:
                path.write_text(result, encoding="utf-8")


CSS = """
body{--pub-paper:#fff;--pub-sub:#526070;--pub-edge:clamp(18px,4vw,68px);--pub-width:1360px;
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
body.theme-dark{
  --pub-paper:#122031;--pub-wash:#192c3c;--pub-rule:#344b5b;--pub-ink:#f3f7fa;--pub-accent:#90d9dc;--pub-sub:#b8cad6}
#report-opening{color:var(--pub-ink);background:var(--pub-paper);border-top:4px solid var(--pub-accent)}
.opening-inner,body .wrap,body .v2-quicknav-in,body .bv-quicknav-inner{
  box-sizing:border-box;width:100%;max-width:var(--pub-width);margin:0 auto;padding-inline:var(--pub-edge)}
.opening-line,.opening-label,#report-opening .actions{display:flex;align-items:center;flex-wrap:wrap;gap:12px}
.opening-line{min-height:65px;padding:12px 0;justify-content:space-between;border-bottom:1px solid var(--pub-rule)}
.opening-label{color:var(--pub-sub);font-size:13px;gap:20px;font-variant-numeric:tabular-nums}
.opening-label strong{font-size:16px;letter-spacing:.1em;color:var(--pub-accent)}
#report-opening .actions{gap:6px}
#report-opening button{font:inherit;font-size:13px;line-height:1.55;background:transparent;border:0;color:var(--pub-ink);
  border-radius:4px;padding:6px 10px;cursor:pointer;box-shadow:none}
#report-opening button:last-child{background:var(--pub-wash);color:var(--pub-accent);font-weight:600}
#report-opening button:hover,#report-opening button:focus-visible{background:var(--pub-rule);color:var(--pub-ink)}
.opening-story{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);align-items:center;gap:5%;padding:34px 0 28px}
.opening-story img{display:block;width:100%;height:auto;mix-blend-mode:multiply}
body.theme-dark .opening-story img{filter:invert(1) hue-rotate(180deg) brightness(1.48);mix-blend-mode:screen}
#report-opening h1{font-family:"Songti SC","STSong","Noto Serif CJK SC",serif;font-weight:700;margin:0;
  font-size:clamp(28px,2.9vw,43px);letter-spacing:.012em;line-height:1.34;color:inherit;text-wrap:balance;overflow-wrap:anywhere}
#report-opening p{margin:15px 0 0;font-size:16px;line-height:1.85;max-width:47em;color:var(--pub-sub);overflow-wrap:anywhere}
#report-opening dl{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);margin:0;
  border-top:1px solid var(--pub-rule);padding:20px 0 23px;gap:4%}
#report-opening dt{font-size:13px;color:var(--pub-sub);line-height:1.5}
#report-opening dd{margin:4px 0 0;font-size:clamp(20px,2.1vw,32px);font-weight:600;line-height:1.35;
  color:var(--pub-accent);font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
#report-opening dd.long{font-size:clamp(17px,1.5vw,23px)}
#report-opening:is([data-layout=journal],[data-layout=folio]){background:linear-gradient(105deg,var(--pub-paper) 43%,var(--pub-wash))}
#report-opening[data-layout=dossier] .opening-line{border-bottom:2px solid var(--pub-ink)}
#report-opening[data-layout=dossier] .opening-story{border-left:4px solid var(--pub-accent);padding-left:3%;margin:24px 0;padding-block:12px}
#report-opening:is([data-layout=balance],[data-layout=summit]) .opening-story{grid-template-columns:1.65fr 1fr}
#report-opening[data-layout=balance] dl{background:var(--pub-wash);padding-inline:3%;border:0}
@media(min-width:960px){
  #report-opening[data-layout=atlas] .opening-story{grid-template-columns:1fr 1.22fr}
  #report-opening[data-layout=atlas] .opening-story img{grid-area:1/1}
  #report-opening[data-layout=index] .opening-inner{display:grid;grid-template-columns:1fr minmax(240px,25%);column-gap:5%}
  #report-opening[data-layout=index] .opening-line{grid-column:1/-1}
  #report-opening[data-layout=index] .opening-story{display:block}
  #report-opening[data-layout=index] img{width:min(85%,490px);margin-top:16px}
  #report-opening[data-layout=index] dl{grid-auto-flow:row;align-content:center;border-top:0;border-left:1px solid var(--pub-rule);
    padding-left:12%;margin-block:26px;gap:20px}
}
body :is(.v2-quicknav,.bv-quicknav){position:sticky;top:0;background:var(--pub-paper);box-shadow:none;
  border-block:1px solid var(--pub-rule);backdrop-filter:none;z-index:30}
body :is(.v2-quicknav-in,.bv-quicknav-inner){display:flex;gap:26px;padding-block:0;overflow:auto;flex-wrap:nowrap}
body nav :is(.v2-qlink,.bv-qlink){color:var(--pub-ink);font-size:14px;line-height:1.5;font-weight:600;
  border:0;border-bottom:2px solid transparent;border-radius:0;background:none;white-space:nowrap;padding:13px 0;text-decoration:none}
body nav :is(.v2-qlink,.bv-qlink):is(:hover,:focus-visible,.active){background:none;color:var(--pub-accent);border-color:currentColor}
body .wrap{padding-top:22px}
body .wrap>*,body .wrap :is(.panel,.chart-frame,.v2-ins-body){min-width:0}
body .wrap [id]{scroll-margin-top:70px}
#v2-data-insights{background:var(--pub-paper);padding:24px 30px;border:0;box-shadow:none;border-radius:2px;break-inside:auto}
#v2-data-insights .v2-ins-head{margin-bottom:18px;padding:0;border:0}
#v2-data-insights .v2-ins-title{font-size:21px;letter-spacing:.04em;color:var(--pub-ink)}
#v2-data-insights .v2-ins-sub{margin-top:6px;color:var(--pub-sub);line-height:1.7}
#v2-data-insights .v2-ins-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 4%}
#v2-data-insights .v2-ins-item{background:transparent;border:0;border-top:1px solid var(--pub-rule);padding:17px 0;
  box-shadow:none;grid-template-columns:28px minmax(0,1fr);border-radius:0;break-inside:avoid}
#v2-data-insights .v2-ins-num{background:transparent;color:var(--pub-accent);font:600 17px/1.2 Georgia,serif;margin:0}
#v2-data-insights .v2-ins-topic{font-size:15px;color:var(--pub-ink)}
#v2-data-insights .v2-ins-sent{font-size:14px;line-height:1.85;color:var(--pub-ink);overflow-wrap:anywhere}
#v2-data-insights .v2-ins-tag{background:transparent;font-size:12px;color:var(--pub-sub);font-weight:400}
@media(max-width:820px){
  .opening-line{align-items:flex-start;gap:8px;padding:13px 0}
  #report-opening .actions{gap:3px;margin-left:-6px}
  #report-opening button{font-size:12px;padding:6px}
  #report-opening .opening-inner .opening-story{display:flex;flex-direction:column;gap:16px;align-items:stretch;padding-block:20px}
  .opening-story img{width:min(100%,390px);align-self:center}
  #report-opening p{font-size:15px;margin-top:10px}
  #report-opening dl{display:flex;flex-wrap:wrap;gap:14px 18px;padding-block:16px}
  #report-opening dl>div{flex:1 0 100px;min-width:0}
  #report-opening dt{font-size:12px}
  #report-opening dd{font-size:19px}
  #report-opening dd.long{font-size:16px;text-wrap:balance}
  #report-opening dl>div:has(dd.long){flex-basis:100%;order:1}
  #report-opening dl>div:has(dd.short){min-width:92px}
  body :is(.v2-quicknav-in,.bv-quicknav-inner){gap:18px}
  body nav :is(.v2-qlink,.bv-qlink){font-size:13px}
  #v2-data-insights{padding:18px 16px}
  #v2-data-insights .v2-ins-list{grid-template-columns:minmax(0,1fr)}
  #v2-data-insights .v2-ins-item{grid-template-columns:22px minmax(0,1fr)}
  body .wrap :is(.panel,.chart-frame,.table-wrap,.tbl-wrap){max-width:100%;overflow-x:auto}
}
@media print{
  body,body.theme-dark{
    --pub-ink:#182b3c;--pub-accent:#274d60;--pub-paper:white;--pub-rule:#c6cfd6;--pub-sub:#354556;--pub-edge:0px}
  #report-opening .actions,body :is(.v2-quicknav,.bv-quicknav){display:none!important}
  #report-opening{break-inside:avoid;display:block;background:white!important}
  #report-opening .opening-line{min-height:0;padding-block:8px}
  #report-opening .opening-inner .opening-story{display:grid;grid-template-columns:1.9fr 1fr;align-items:center;padding:14px 0}
  #report-opening .opening-story img{filter:none;mix-blend-mode:normal}
  #report-opening h1{font-size:19pt}
  #report-opening p,#report-opening dt,#v2-data-insights .v2-ins-sent{font-size:10pt}
  #report-opening dd,#report-opening dd.long{font-size:13pt}
  #v2-data-insights{padding:10px 0}
  #v2-data-insights .v2-ins-list{display:block}
  #v2-data-insights .v2-ins-item{padding:9px 0}
}
"""
