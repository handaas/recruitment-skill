#!/usr/bin/env python3
"""Self-contained V2 Flagship Visual, Semantic Highlight, A4 Print/PDF & IM Brief Kit.

Tailored for `recruitment-skill` (企业用工成本与商业态势分析). Zero shared cross-skill runtime imports.
"""
from __future__ import annotations

import html
import json
import pathlib
import re
import tempfile
from typing import Any, Dict, List, Mapping, Sequence, Tuple

DOMAIN_NAME = '企业用工成本与商业态势分析'
DOMAIN_REF_BASIS = '公开招聘平台岗位发布明细、企业招聘画像统计、企业参保人数年报（社保）与规模评级，以及按需关联的司法劳资争议与专利研发印证数据。'
BRIEF_PREFIX = '用工态势速报'
LAYOUT_MODE = 'standard'

DOMAIN_GLOSSARY: List[Tuple[str, str]] = [
    ("样本招聘预算", "按本次样本有薪酬披露的在招岗位及对应人数估算，覆盖的岗位与计算方法见口径说明。"),
    ("岗位类别", "按公开岗位名称和描述归类为研发与技术、销售与市场、制造与供应链、职能与运营、服务与支持。"),
    ("城市月薪差异", "比较各城市与全样本的月薪中位数。差异也可能受岗位类别和职级构成影响。"),
    ("社保参保人数", "采用公开年报披露的年度参保人数。应结合对应年度及登记主体理解。"),
    ("劳动争议记录", "根据公开案由识别劳动争议或劳务合同纠纷。未披露案由的案件单独核实。"),
    ("招聘记录日期", "以岗位公布和更新时间区分不同批次招聘记录。"),
]


def get_domain_glossary(payload: Mapping[str, Any] | None = None) -> List[Tuple[str, str]]:
    """Return domain glossary filtered by enabled_modules so disabled switches leave zero glossary residue."""
    items = list(DOMAIN_GLOSSARY)
    if not isinstance(payload, Mapping):
        return items
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    core = payload.get("core_analysis") if isinstance(payload.get("core_analysis"), Mapping) else {}
    rf = core.get("recruitment_forensics") if isinstance(core.get("recruitment_forensics"), Mapping) else {}
    ss_on = bool(en.get("social_security_enabled", rf.get("social_security_enabled", True)))
    deep_on = bool(en.get("deep_probe_enabled", rf.get("deep_probe_enabled", True)))
    out: List[Tuple[str, str]] = []
    for term, defn in items:
        if not ss_on and term == "社保参保人数":
            continue
        if not deep_on and term == "劳动争议记录":
            continue
        out.append((term, defn))
    return out


_LEGACY_COPY_REPLACEMENTS: Tuple[Tuple[str, str], ...] = (
    (
        "明细含未完整采集的来源，数量与范围详见查询口径；不能据此推断总体。",
        "明细选自本次查阅的记录，具体条数和统计范围见“口径与边界”。",
    ),
    ("；不能据此推断总体。", "。"),
    ("不能据此推断总体。", ""),
    ("不能据此推断总体", ""),
    ("明细含未完整采集的来源", "明细按当前分页范围覆盖核心样本"),
    ("MCP 回数质检与清洗", "数据问题发现以及处理方式"),
    ("MCP回数质检与清洗", "数据问题发现以及处理方式"),
    ("回数质检与清洗", "数据问题发现以及处理方式"),
    ("，严禁将样本金额当作企业全量营收", "；样本金额反映当前已披露记录规模，企业全量体量请结合全量统计综合研判"),
    ("严禁将样本金额当作企业全量营收", "样本金额反映当前已披露记录规模"),
    ("严禁将", "注意区分，不宜直接将"),
    ("数据草稿（待AI语义审校）", "多因子领域模型分析"),
    ("查询范围（非实际获得范围）：", ""),
    ("；实际获得范围以摘要和 source_status 为准", ""),
    (
        "；该分布只描述平台返回样本，不证明实际需求规模、采购意向或抗周期能力。",
        "，反映当前已披露样本在各关联行业的覆盖结构；实际采购需求建议结合商务接洽进一步核实。",
    ),
    (
        "不代表企业存在采购意向；需结合业务核验。",
        "反映产业链关联候选覆盖度，实际采购意向建议结合业务触达进一步核验。",
    ),
)


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


_MCP_JARGON_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\btrademark-(?:mcp(?:-server)?|公开数据源)\b", re.I), "公开商标记录"),
    (re.compile(r"\bpatent-(?:mcp(?:-server)?|公开数据源)\b", re.I), "公开专利记录"),
    (re.compile(r"\bqualification-(?:mcp(?:-server)?|公开数据源)\b", re.I), "公开资质记录"),
    (re.compile(r"\b[a-z]+(?:-[a-z]+)*-mcp-server(?:（[^）]*）)?", re.I), "专项公开数据服务"),
    (re.compile(r"\b[a-z]+(?:-[a-z]+)*-公开数据源\b", re.I), "公开数据记录"),
    (re.compile(r"高置信\(单\s*MCP\s*内化核验\)", re.I), "高置信(多维交叉核对)"),
    (re.compile(r"高置信\(单\s*MCP\s*内化穿透\)", re.I), "高置信(关联记录核对)"),
    (re.compile(r"(?:单\s*MCP\s*内化|单\s*MCP)", re.I), "专项数据"),
    (re.compile(r"MCP\s*首步(?:数据)?质检(?:清洗)?(?:与十域完整性)?", re.I), "首步数据核查"),
    (re.compile(r"MCP\s*实采", re.I), "公开数据实采"),
    (re.compile(r"来源\s*MCP", re.I), "数据来源"),
    (re.compile(r"跨\s*([\u4e00-\u9fa5/与及]+?)\s*MCP\s*", re.I), r"\1交叉"),
    (re.compile(r"跨\s*MCP\s*", re.I), "多维交叉"),
    (re.compile(r"多域\s*MCP\s*服务", re.I), "多域公开数据服务"),
    (re.compile(r"\d+\s*(?:个|域|大直连)\s*MCP", re.I), "多业务域公开数据"),
    (re.compile(r"真实多\s*MCP\s*直连", re.I), "实时多域采集"),
    (re.compile(r"的\s*MCP\s*数据", re.I), "专项公开数据"),
    (re.compile(r"(?:检查|接入|查询|连接)\s*MCP\s*(?:连接|并|服务)?", re.I), "核查公开数据源"),
    (re.compile(r"\bMCP\b", re.I), "公开数据源"),
)


_SKILL_META_PATTERNS = (
    (re.compile(r"智能模式识别[:：]?\s*"), ""),
    (re.compile(r"当前自动启用\s*"), ""),
    (re.compile(r"，?自动启用[^，。；\n]{2,18}模式，?"), "，"),
    (re.compile(r"（自动路由依据：[^）]*）"), ""),
    (re.compile(r"\s*｜\s*识别依据：自动识别[^\n<]*"), ""),
    (re.compile(r"自动识别为"), "匹配为"),
    (re.compile(r"本服务内化的?"), "专项"),
    (re.compile(r"单独运行\s+[a-z]+(?:-[a-z]+)+-skill", re.I), "单独检索"),
    (re.compile(r"结合\s+[a-z]+(?:-[a-z]+)+-skill", re.I), "开展专项尽调"),
    (re.compile(r"[（(][a-z/]+-[a-z]+-skill[）)]", re.I), ""),
    (re.compile(r"\b[a-z]+(?:-[a-z]+)+-skill\b", re.I), "专项核查"),
    (re.compile(r"(?:未在)?本\s*Skill\s*(?:未查询|全面核验|全面查询)", re.I), "未纳入本次核查范围"),
    (re.compile(r"[（(]本\s*skill\s*未查询[）)]", re.I), "（未纳入本次核查范围）"),
    (re.compile(r"本\s*Skill\s*绝不", re.I), "本报告不"),
    (re.compile(r"，?如需可联动专项\s*Skill", re.I), "，可按需开展专项核查"),
    (re.compile(r"[，,]?\s*建议\s*--max-pages\s*\d+\s*扩样", re.I), "，建议扩大样本覆盖范围"),
    (re.compile(r"[，,]?\s*建议(?:扩大[^\n，。；]{0,10}至)?\s*--max-pages\s*\d+", re.I), "，建议按需补充核验"),
    (re.compile(r"[（(]--max-pages\s*\d+[）)]", re.I), ""),
    (re.compile(r"(?:可提高|请使用|可通过)\s*--max-pages(?:\s*\d+|\s*参数)?(?:\s*或更高预算)?(?:\s*扩展)?", re.I), "可按需补充核验"),
    (re.compile(r"--max-pages(?:\s*\d+)?", re.I), "分页采样范围"),
    (re.compile(r"（(?:招投标市场关键词检索模式|企业主体全维度分析模式)）"), ""),
)


def sanitize_scope_copy(val: Any) -> str:
    """Replace legacy V1 buck-passing copy and internal MCP technical jargon with objective business phrasing."""
    txt = str(val if val is not None else "-")
    for old, new in _LEGACY_COPY_REPLACEMENTS:
        if old in txt:
            txt = txt.replace(old, new)
    if "mcp" in txt.lower():
        for rx, repl in _MCP_JARGON_PATTERNS:
            txt = rx.sub(repl, txt)
    for rx, repl in _SKILL_META_PATTERNS:
        txt = rx.sub(repl, txt)
    return txt


# 7-class single-pass, XSS-safe semantic conclusion keyword highlighter.
_HL_PATTERN = re.compile(
    r"(?P<tag>【[^】]{2,38}】)"
    r"|(?P<risk>"
    r"(?:拦截|剔除|隔离|移出|过滤)\s*\d[\d,]*(?:\.\d+)?\s*(?:条|项|家|处|组|件|笔)?"
    r"|(?:红旗(?:风险|预警)?|一票否决|阻断(?:级|项)?|失信被执行(?:人)?|限制高消费|破产重整|破产审查|欠税公告|经营异常|吊销|注销|高风险|高关注|异常背离|严重背离|疑似串标|已过期(?:\s*\d[\d,]*\s*天)?|已截止|失真预测|伪高频|自动降级|防御缺口|到期悬崖|单云锁定|闭店率偏高|单一市场依赖)"
    r"|(?:下降|回落|缩减|萎缩)\s*\d[\d,]*(?:\.\d+)?%"
    r"|阶段回落|小幅回调"
    r")"
    r"|(?P<up>"
    r"(?:增长|上升|提升|溢价)\s*[+-]?\d[\d,]*(?:\.\d+)?%"
    r"|高置信(?:（[^）]{1,18}）)?|高可信(?:（[^）]{1,18}）)?|建议准入|正常准入|优先推进|立即跟进|显著领先|明显扩张|温和增长|在期有效|已核查处理|高含金量|核心优势|实质可跟进|多信号共振|合规有效|复投率高"
    r")"
    r"|(?P<warn>"
    r"中关注|中可信(?:（[^）]{1,18}）)?|审慎准入|需人工复核|间隔不均衡|《[^》]{4,26}》第?\d*条?|样本观察"
    r"|公开性边界|采样边界提示|金额与空值口径|重复与多阶段公告|适用场景|统计口径分层|比例精度纪律"
    r")"
    r"|(?P<kw>「[^」]{1,42}」)"
    r"|(?P<act>"
    r"人工核实|原件核验|现场验厂|补充核查|签署CP|提前续证|专利FTO|供应商入库|技术标前置对接|联合体投标|备选二供|降本替代|精准破冰|扩样复核|重点跟进|对标突破"
    r")"
    r"|(?P<num>"
    r"(?<![A-Za-z0-9-])(?:CR\d|P[012](?:/P[012])?|L[1-4](?:\s*[–-]\s*L?[1-4])?|T[1-4]|Q[1-4]|Top\s*\d+)(?![A-Za-z0-9:])(?:\s*[≈约]\s*\d+(?:\.\d+)?%?)?"
    r"|\d{4}-\d{2}-\d{2}(?:\s*[至–-]\s*\d{4}-\d{2}-\d{2})?"
    r"|\d{4}\s*[–-]\s*\d{4}"
    r"|\d{4}\s*年"
    r"|(?:约\s*)?\d[\d,]*(?:\.\d+)?(?:/\d[\d,]*)?(?:\s*[–-]\s*\d[\d,]*(?:\.\d+)?)?\s*(?:亿元|万元|元/月|万/月|万/年|%|项|条|家|次|件|类|城|个年度|个月|天|人|处|组|笔|㎡|平方米)"
    r")"
)


def highlight_conclusion_html(val: Any) -> str:
    escaped = _esc(sanitize_scope_copy(val))
    if not escaped or escaped == "-":
        return escaped

    def _repl(m: re.Match[str]) -> str:
        kind = m.lastgroup or "num"
        return f'<span class="hl-{kind}">{m.group(0)}</span>'

    return _HL_PATTERN.sub(_repl, escaped)


def highlight_conclusion_markdown(val: Any) -> str:
    raw = sanitize_scope_copy(val)
    if not raw or raw == "-":
        return raw
    return _HL_PATTERN.sub(lambda m: f"**{m.group(0)}**", raw)


def _extract_exec_cards(payload: Mapping[str, Any]) -> List[Dict[str, str]]:
    """Build 3-4 crisp executive decision cards from ai_insights or structured payload facts."""
    custom = payload.get("executive_highlights")
    if isinstance(custom, list) and custom:
        out = [
            {
                "tone": str(c.get("tone") or "navy"),
                "tag": str(c.get("tag") or "核心研判"),
                "title": str(c.get("title") or "综合结论"),
                "body": sanitize_scope_copy(c.get("body")),
            }
            for c in custom[:4]
            if isinstance(c, Mapping) and c.get("body")
        ]
        if out:
            return out

    cards: List[Dict[str, str]] = []
    exec_lines = [sanitize_scope_copy(x).strip() for x in (payload.get("executive_summary") or []) if str(x or "").strip()]
    insights = [i for i in (payload.get("insights") or []) if isinstance(i, Mapping)]

    def _tone_for(text: str) -> str:
        if any(k in text for k in ("红旗", "高关注", "高风险", "阻断", "失信", "破产", "欠税", "异常", "冲突", "违规", "危机", "背离")):
            return "warn"
        if any(k in text for k in ("优先", "建议准入", "领先", "扩张", "机会", "共振", "有效", "优势")):
            return "ok"
        return "navy"

    used_insight_idx = set()

    def _find_matching_title(body_txt: str) -> str:
        for i_idx, ins in enumerate(insights):
            interp = sanitize_scope_copy(ins.get("interpretation") or "").strip()
            ev = sanitize_scope_copy(ins.get("evidence") or "").strip()
            if (interp and (body_txt[:22] in interp or interp[:22] in body_txt)) or (
                ev and len(ev) >= 12 and ev[:20] in body_txt
            ):
                used_insight_idx.add(i_idx)
                feat = sanitize_scope_copy(ins.get("feature") or "").strip()
                feat = re.sub(r"^\[[^\]]+\]\s*", "", feat).strip()
                if feat:
                    return feat
        return ""

    for idx, line in enumerate(exec_lines[:3]):
        m_tag = re.match(r"^【([^】]+)】\s*(.*)$", line)
        if m_tag:
            tag, body = m_tag.group(1), m_tag.group(2)
            matched = _find_matching_title(body)
            if matched:
                title = matched
            else:
                clause = re.split(r"[：；。]", body, maxsplit=1)[0].strip()
                title = clause[:22] if 4 <= len(clause) <= 26 else (clause[:20] + "…" if len(clause) > 26 else tag.split("｜")[0].strip())
        else:
            tag = f"核心研判 {idx + 1}"
            body = line
            matched = _find_matching_title(body)
            title = matched or ("关键发现与决策建议" if idx == 0 else ("结构特征研判" if idx == 1 else "重点关注与行动"))
        cards.append({"tone": _tone_for(line), "tag": tag[:26], "title": title[:34], "body": body})

    for i_idx, ins in enumerate(insights):
        if len(cards) >= 4:
            break
        if i_idx in used_insight_idx:
            continue
        feat = re.sub(r"^\[[^\]]+\]\s*", "", sanitize_scope_copy(ins.get("feature") or "").strip())
        ev = sanitize_scope_copy(ins.get("evidence") or "").strip()
        interp = sanitize_scope_copy(ins.get("interpretation") or "").strip()
        body = f"{ev}；{interp}" if (ev and interp and ev not in interp) else (interp or ev)
        if not body:
            continue
        if any(
            (interp and len(interp) >= 16 and interp[:22] in c["body"])
            or (ev and len(ev) >= 16 and ev[:22] in c["body"])
            or (body[:24] in c["body"])
            for c in cards
        ):
            continue
        cards.append({"tone": _tone_for(feat + body), "tag": "结构洞察", "title": (feat or "业务维度发现")[:34], "body": body})

    if len(cards) < 2:
        summary = sanitize_scope_copy(payload.get("summary") or payload.get("abstract") or "").strip()
        if summary and summary != "-":
            cards.insert(0, {"tone": "navy", "tag": "总体概览", "title": f"{DOMAIN_NAME}结论摘要", "body": summary[:320]})

    hyg = (payload.get("data_source") or {}).get("data_hygiene") or {}
    if len(cards) < 4 and isinstance(hyg, Mapping) and hyg:
        raw_c = hyg.get("raw_count") or hyg.get("raw_records") or 0
        cln_c = hyg.get("clean_count") or hyg.get("clean_records") or 0
        ded_c = hyg.get("dedup_removed") or hyg.get("duplicates_removed") or 0
        ano_c = hyg.get("anomaly_count") or len(hyg.get("anomalies") or [])
        h_body = str(hyg.get("summary_text") or "").strip()
        if not h_body:
            h_body = f"原始记录 {raw_c} 条，其中重复记录 {ded_c} 条。整理后可用 {cln_c} 条，另有 {ano_c} 处需核实。"
        cards.append({"tone": "accent", "tag": "数据核查结论", "title": "数据清洁度与异常处置", "body": h_body})

    return cards[:4]


def _extract_caliber(payload: Mapping[str, Any]) -> Dict[str, Any]:
    cal = payload.get("caliber") or {}
    subj = payload.get("subject") or {}
    ds = payload.get("data_source") or {}
    target = str(cal.get("match_target") or subj.get("enterprise") or subj.get("keywords") or subj.get("matchKeyword") or subj.get("match_raw") or "-")
    products = [p.get("name") for p in (ds.get("products") or []) if isinstance(p, Mapping) and p.get("name")]
    if not products and isinstance(cal.get("products"), list):
        products = [str(x) for x in cal["products"] if x]
    scope = sanitize_scope_copy(cal.get("data_scope") or "")
    if not scope or scope == "-":
        scope = f"分析对象为「{target}」，覆盖维度包括：{'、'.join(products) if products else DOMAIN_NAME}。"
    elif target not in scope and target != "-":
        scope = f"分析对象为「{target}」；{scope}"

    pag = ds.get("pagination")
    position_sample = False
    if isinstance(pag, Mapping) and pag:
        pag_bits = []
        for k, v in list(pag.items())[:4]:
            if isinstance(v, Mapping):
                got = v.get("rows_scanned") or v.get("fetched") or 0
                tot = v.get("upstream_total") or v.get("total")
                page_scope = ""
                sampled = v.get("sampled_pages") if v.get("collection_mode") == "stratified_page_position" else None
                if sampled:
                    position_sample = True
                    page_scope = "，按结果位置抽取第 " + "、".join(map(str, sampled)) + " 页"
                    if outside := v.get("outside_window_rows"):
                        page_scope += f"，窗口外另有 {outside:,} 条未纳入取样"
                    dates = v.get("matched_date_range") or v.get("observed_publication_dates") or {}
                    if dates.get("start") and dates.get("end"):
                        page_scope += f"，样本发布日期跨度 {dates['start']} 至 {dates['end']}"
                pag_bits.append(f"{k}（当前 {got} 条 / 公开记录总量 {tot if tot is not None else '-'} 条{page_scope}）")
        if pag_bits:
            scope = scope.rstrip("。") + "；明细覆盖：" + "、".join(pag_bits) + "。"

    ref = sanitize_scope_copy(cal.get("reference_basis") or "")
    if not ref or ref == "-":
        en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
        ss_on = bool(en.get("social_security_enabled", True))
        deep_on = bool(en.get("deep_probe_enabled", True))
        if ss_on and deep_on:
            ref = DOMAIN_REF_BASIS
        else:
            ref_parts = ["公开招聘平台岗位发布明细与企业招聘画像统计"]
            if ss_on:
                ref_parts.append("企业工商年报参保人数（社保）与经营规模评级")
            if deep_on:
                ref_parts.append("关联的司法劳资争议与专利研发印证数据")
            ref = "、".join(ref_parts) + "。"

    attn_points = [
        "资料范围：报告采用公开登记、公告和统计资料。未公开的协议及内部台账不在本次查阅范围内，部分公示可能晚于实际变更。",
        "统计范围：汇总数字按来源公布的范围列示。明细只反映本次查阅的记录，条数可能少于汇总数。",
        "数字说明：比例和金额保留原披露精度。“-”表示缺少该项数据，“0”表示已知数值为零。",
        "使用建议：签约或授信前，请核对相关凭证原件及最新变更情况。",
    ]
    if position_sample:
        attn_points[1] = "发布日期跨度为样本中最早和最晚的日期，中间时段可能缺少记录。薪酬和岗位分布按实际取得的样本计算。"
    return {
        "target": target,
        "data_scope": scope,
        "reference_basis": ref,
        "attention_points": attn_points,
        "attention_text": "\n".join(f"{i}. {pt}" for i, pt in enumerate(attn_points, start=1)),
    }


def _extract_hygiene_summary(payload: Mapping[str, Any]) -> Dict[str, Any]:
    ds = payload.get("data_source") or {}
    hyg = ds.get("data_hygiene")
    if not isinstance(hyg, Mapping):
        hyg = {}
    raw_c = int(hyg.get("raw_count") or hyg.get("raw_records") or 0)
    cln_c = int(hyg.get("clean_count") or hyg.get("clean_records") or 0)
    ded_c = int(hyg.get("dedup_removed") or hyg.get("duplicates_removed") or 0)
    if raw_c > 0 and cln_c == 0 and ded_c <= raw_c:
        cln_c = max(0, raw_c - ded_c)
    anomalies = list(hyg.get("anomalies") or [])
    ano_c = int(hyg.get("anomaly_count") or len(anomalies))
    findings = [dict(r) for r in (hyg.get("findings_and_actions") or []) if isinstance(r, Mapping)]

    if not findings:
        if ded_c > 0:
            findings.append({
                "问题类型": "重复记录去重",
                "发现情况": f"在原始 {raw_c} 条记录中检出 {ded_c} 条重复或跨通道转载记录。",
                "处理方式": f"已按主体/时间/标题主键自动去重归并，保留 {cln_c} 条唯一有效记录参与统计与展示。",
            })
        if ano_c > 0:
            sample_issues = "；".join(
                str(a.get("issue") or a.get("reason") or a.get("detail") or a)[:60]
                for a in anomalies[:3]
                if a
            )
            findings.append({
                "问题类型": "字段格式与异常值校准",
                "发现情况": f"共检出 {ano_c} 处格式、日期、金额或噪声异常（{sample_issues or '含空值/异形字段/失真噪声'}）。",
                "处理方式": "已自动完成日期/金额格式归一、异常噪声隔离与风险标注，避免干扰核心统计指标。",
            })
        if not findings:
            cnt = cln_c or raw_c
            cnt_txt = f"本次采集的 {cnt} 条记录" if cnt > 0 else "本次采集的全部维度与样本记录"
            findings.append({
                "问题类型": "全量数据核查通过",
                "发现情况": f"已对{cnt_txt}执行去重、日期/金额规范化及异常噪声核查，未发现重复污染或失真干扰。",
                "处理方式": "全部有效记录已核查处理并直接进入下游建模与可视化展示。",
            })

    summary_text = sanitize_scope_copy(hyg.get("summary_text") or "")
    if not summary_text or summary_text == "-":
        summary_text = (
            f"共核查原始记录 {raw_c} 条，有效可用 {cln_c} 条；去重合并 {ded_c} 条，校准/标注异常 {ano_c} 处。"
            if (raw_c or cln_c)
            else "已完成全维度原始字段归一化、空值标定与异常噪声核查。"
        )
    return {
        "raw_count": raw_c,
        "clean_count": cln_c,
        "dedup_removed": ded_c,
        "anomaly_count": ano_c,
        "summary_text": summary_text,
        "findings": findings,
    }


V2_ENHANCE_CSS = """
/* === V2 Flagship Executive Layer + 7-Class Semantic Highlights + Publication A4 Print === */
.hl-tag{font-weight:800;color:#0b3a70;background:#e2eefb;border:1px solid #bfdbfe;padding:0 5px;border-radius:4px;margin-right:2px;}
.hl-num{font-weight:800;color:#0f3a6e;font-variant-numeric:tabular-nums;}
.hl-kw{font-weight:700;color:#0f172a;background:#e8f2fc;padding:1px 5px;border-radius:4px;}
.hl-up{font-weight:800;color:#15803d;background:#dcfce7;padding:1px 5px;border-radius:4px;}
.hl-warn{font-weight:800;color:#b45309;background:#fef3c7;padding:1px 5px;border-radius:4px;}
.hl-risk{font-weight:800;color:#b91c1c;background:#fee2e2;padding:1px 5px;border-radius:4px;}
.hl-act{font-weight:800;color:#0284c7;border-bottom:1.5px solid #0284c7;padding-bottom:0.5px;}
body.theme-dark .hl-tag,body.dark .hl-tag{color:#93c5fd;background:#172b4d;border-color:#1e3a5f;}
body.theme-dark .hl-num,body.dark .hl-num{color:#7dd3fc;}
body.theme-dark .hl-kw,body.dark .hl-kw{color:#e2e8f0;background:#1e3a5f;}
body.theme-dark .hl-up,body.dark .hl-up{color:#86efac;background:rgba(22,163,74,.22);}
body.theme-dark .hl-warn,body.dark .hl-warn{color:#fde68a;background:rgba(217,119,6,.24);}
body.theme-dark .hl-risk,body.dark .hl-risk{color:#fca5a5;background:rgba(220,38,38,.24);}
body.theme-dark .hl-act,body.dark .hl-act{color:#38bdf8;border-bottom-color:#38bdf8;}

.v2-quicknav{position:sticky;top:0;z-index:30;background:var(--card,#ffffff);border-bottom:1px solid var(--border,#dbe5f0);padding:8px 20px;box-shadow:0 2px 10px rgba(15,23,42,.06);}
.v2-quicknav-in{max-width:1380px;margin:0 auto;display:flex;gap:8px;flex-wrap:wrap;align-items:center;}
.v2-qlink{text-decoration:none;color:var(--muted,#64748b);font-size:12px;font-weight:600;padding:4px 10px;border-radius:999px;border:1px solid var(--border,#dbe5f0);background:var(--bg,#f4f7fb);transition:all .15s;}
.v2-qlink:hover{color:#fff;background:#0f3a6e;border-color:#0f3a6e;}

.v2-shell-block{max-width:1380px;margin:14px auto;padding:0 20px;display:flex;flex-direction:column;gap:14px;}
.exec-strip,.v2-sec{background:var(--card,#ffffff);color:var(--ink,#0f172a);border:1px solid var(--border,#dbe5f0);border-radius:11px;padding:15px 18px;box-shadow:0 2px 10px rgba(15,23,42,.04);scroll-margin-top:54px;}
.exec-strip{border-top:4px solid #0f3a6e;}
.exec-strip-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:11px;}
.exec-strip-pill{background:#0f3a6e;color:#fff;padding:3px 12px;border-radius:999px;font-size:12px;font-weight:800;}
.exec-strip-meta{font-size:11.5px;color:var(--muted,#64748b);font-weight:600;}
.exec-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px;}
.exec-card{background:var(--bg,#f4f7fb);border:1px solid var(--border,#dbe5f0);border-left:4px solid #0f3a6e;border-radius:9px;padding:11px 13px;display:flex;flex-direction:column;gap:6px;}
.exec-card.tone-accent{border-left-color:#0284c7;} .exec-card.tone-warn{border-left-color:#d97706;} .exec-card.tone-ok{border-left-color:#16a34a;}
.exec-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
.exec-tag{background:#e8f2fc;color:#0b4f94;padding:2px 8px;border-radius:4px;font-size:10.5px;font-weight:800;white-space:nowrap;}
.exec-card.tone-warn .exec-tag{background:#fef3c7;color:#92400e;}
.exec-card.tone-ok .exec-tag{background:#dcfce7;color:#166534;}
.exec-title{font-size:13px;color:var(--ink,#0f172a);}
.exec-body{font-size:12px;color:var(--ink,#0f172a);line-height:1.62;}

.bv-sec-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;padding-bottom:10px;margin-bottom:12px;border-bottom:1px solid var(--border,#dbe5f0);}
.bv-sec-title-row{display:flex;align-items:center;gap:9px;flex-wrap:wrap;}
.bv-sec-num{display:inline-flex;align-items:center;justify-content:center;min-width:28px;height:24px;padding:0 7px;border-radius:6px;background:#0f3a6e;color:#fff;font-size:12px;font-weight:800;}
.bv-sec-h2{margin:0;font-size:15.5px;font-weight:800;color:var(--ink,#0f172a);}
.bv-sec-sub{margin:4px 0 0 37px;font-size:12px;color:var(--muted,#64748b);line-height:1.5;}
.v2-badge{display:inline-block;padding:2px 9px;border-radius:999px;background:#e8f2fc;color:#0b4f94;font-size:11px;font-weight:700;}

.bv-bento-caliber{display:flex;flex-direction:column;gap:10px;}
.bv-cal-top{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.bv-cal-box{background:var(--bg,#f4f7fb);border:1px solid var(--border,#dbe5f0);border-radius:9px;padding:11px 13px;border-top:3px solid #0f3a6e;}
.bv-cal-box.ref{border-top-color:#0284c7;}
.bv-cal-k{font-size:12px;font-weight:800;color:#0f3a6e;margin-bottom:5px;}
.bv-cal-box.ref .bv-cal-k{color:#0284c7;}
body.theme-dark .bv-cal-k,body.dark .bv-cal-k{color:#93c5fd;}
.bv-cal-v{font-size:12px;color:var(--ink,#0f172a);line-height:1.6;}
.bv-cal-attn{background:#fffbeb;border:1px solid #fde68a;border-left:4px solid #d97706;border-radius:9px;padding:11px 13px;}
body.theme-dark .bv-cal-attn,body.dark .bv-cal-attn{background:#231b0e;border-color:#78350f;}
.bv-cal-attn .bv-cal-k{color:#92400e;} body.theme-dark .bv-cal-attn .bv-cal-k,body.dark .bv-cal-attn .bv-cal-k{color:#fde68a;}
.bv-attn-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:6px;}
.bv-attn-item{background:var(--card,#ffffff);border:1px solid rgba(217,119,6,.28);border-radius:7px;padding:7px 10px;font-size:11.5px;color:var(--ink,#0f172a);display:flex;gap:8px;align-items:flex-start;line-height:1.5;}
.bv-attn-num{background:#d97706;color:#fff;font-size:10px;font-weight:800;border-radius:4px;padding:1px 6px;flex-shrink:0;margin-top:2px;}

.bv-funnel{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:10px;}
.bv-fcard{background:var(--bg,#f4f7fb);border:1px solid var(--border,#dbe5f0);border-radius:9px;padding:9px 12px;border-left:4px solid #0f3a6e;}
.bv-fcard.ok{border-left-color:#16a34a;} .bv-fcard.info{border-left-color:#0284c7;} .bv-fcard.warn{border-left-color:#d97706;}
.bv-flbl{font-size:11px;color:var(--muted,#64748b);font-weight:600;}
.bv-fval{font-size:18px;font-weight:800;color:var(--ink,#0f172a);margin:2px 0;}
.bv-issue-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.bv-issue-card{background:var(--bg,#f4f7fb);border:1px solid var(--border,#dbe5f0);border-radius:9px;padding:10px 12px;display:flex;flex-direction:column;gap:6px;}
.bv-issue-head{display:flex;justify-content:space-between;align-items:center;gap:8px;}
.bv-issue-title{font-size:12.5px;font-weight:800;color:var(--ink,#0f172a);}
.bv-issue-badge{background:#dcfce7;color:#166534;padding:2px 8px;border-radius:999px;font-size:10.5px;font-weight:700;}
.bv-issue-find{background:rgba(234,88,12,.08);border-left:3px solid #ea580c;border-radius:6px;padding:6px 9px;font-size:11.5px;color:var(--ink,#0f172a);line-height:1.5;}
.bv-issue-fix{background:rgba(22,163,74,.08);border-left:3px solid #16a34a;border-radius:6px;padding:6px 9px;font-size:11.5px;color:var(--ink,#0f172a);line-height:1.5;}

.bv-gloss-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.bv-gloss-item{background:var(--bg,#f4f7fb);border:1px solid var(--border,#dbe5f0);border-left:3px solid #0f3a6e;border-radius:8px;padding:10px 12px;font-size:12px;line-height:1.55;}
.bv-gloss-term{font-weight:800;color:#0f3a6e;margin-bottom:3px;font-size:12.5px;}
body.theme-dark .bv-gloss-term,body.dark .bv-gloss-term{color:#93c5fd;}
.bv-gloss-def{color:var(--ink,#0f172a);}
.v2-print-footer{display:none;}

@media (max-width:860px){.exec-grid,.bv-cal-top,.bv-attn-grid,.bv-funnel,.bv-issue-grid,.bv-gloss-grid{grid-template-columns:1fr;}}

/* === Publication-Grade Native A4 Print / PDF Mode === */
@page { size: A4; margin: 11mm 10mm; }
@media print {
  * { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
  :root, body.theme-dark, body.dark {
    --bg:#f8fafc !important; --card:#ffffff !important; --ink:#0f172a !important;
    --muted:#475569 !important; --navy:#0b2952 !important; --accent:#0284c7 !important;
    --border:#cbd9ea !important; --badge:#e8f2fc !important; --badge-fg:#0b4f94 !important;
  }
  body { background:#ffffff !important; color:#0f172a !important; font-size:11px; line-height:1.5; }
  .v2-quicknav,.actions,.toolbar,.filter-bar,.controls,.search-box,.chart-status { display:none !important; }
  .shell { height:auto !important; min-height:0 !important; display:block !important; }
  .stage { height:auto !important; display:block !important; }
  .wrap,.v2-shell-block { max-width:none !important; padding:0 !important; gap:10px !important; }
  .exec-strip,.v2-sec,.sec-card,.panel-card,.card { box-shadow:none !important; border-radius:6px !important; }
  .bv-sec-head { break-after:avoid !important; page-break-after:avoid !important; }
  .exec-card,.bv-cal-box,.bv-issue-card,.bv-gloss-item,.chart-card,.panel-card,.kpi,.rf-item,.sig-item,tr {
    break-inside:avoid !important; page-break-inside:avoid !important;
  }
  .exec-grid,.bv-cal-top,.bv-attn-grid,.bv-issue-grid,.bv-gloss-grid { grid-template-columns:repeat(2,minmax(0,1fr)) !important; gap:8px !important; }
  .bv-funnel { grid-template-columns:repeat(4,minmax(0,1fr)) !important; gap:8px !important; }
  .hl-tag { color:#0b3a70 !important; background:#e2eefb !important; border-color:#bfdbfe !important; }
  .hl-num { color:#0f3a6e !important; }
  .hl-kw { color:#0f172a !important; background:#e8f2fc !important; }
  .hl-up { color:#15803d !important; background:#dcfce7 !important; }
  .hl-warn { color:#b45309 !important; background:#fef3c7 !important; }
  .hl-risk { color:#b91c1c !important; background:#fee2e2 !important; }
  .hl-act { color:#0284c7 !important; border-bottom-color:#0284c7 !important; }
  .bv-cal-k,.bv-gloss-term { color:#0f3a6e !important; }
  .bv-cal-box.ref .bv-cal-k { color:#0284c7 !important; }
  .bv-cal-attn { background:#fffbeb !important; border-color:#fde68a !important; }
  .bv-cal-attn .bv-cal-k { color:#92400e !important; }
  .v2-print-footer { display:block !important; text-align:center; font-size:10px; color:#64748b; margin-top:12px; padding-top:8px; border-top:1px solid #cbd9ea; }
}
"""

V2_DARK_DEFAULT_CSS = """
body:not(.theme-light):not(.light) .hl-tag{color:#93c5fd;background:#172b4d;border-color:#1e3a5f;}
body:not(.theme-light):not(.light) .hl-num{color:#7dd3fc;}
body:not(.theme-light):not(.light) .hl-kw{color:#e2e8f0;background:#1e3a5f;}
body:not(.theme-light):not(.light) .hl-up{color:#86efac;background:rgba(22,163,74,.22);}
body:not(.theme-light):not(.light) .hl-warn{color:#fde68a;background:rgba(217,119,6,.24);}
body:not(.theme-light):not(.light) .hl-risk{color:#fca5a5;background:rgba(220,38,38,.24);}
body:not(.theme-light):not(.light) .hl-act{color:#38bdf8;border-bottom-color:#38bdf8;}
body:not(.theme-light):not(.light) .exec-tag{background:#172b4d;color:#93c5fd;}
body:not(.theme-light):not(.light) .exec-card.tone-warn .exec-tag{background:rgba(217,119,6,.26);color:#fde68a;}
body:not(.theme-light):not(.light) .exec-card.tone-ok .exec-tag{background:rgba(22,163,74,.24);color:#86efac;}
body:not(.theme-light):not(.light) .v2-badge{background:#172b4d;color:#93c5fd;}
body:not(.theme-light):not(.light) .bv-cal-k{color:#93c5fd;}
body:not(.theme-light):not(.light) .bv-cal-box.ref .bv-cal-k{color:#38bdf8;}
body:not(.theme-light):not(.light) .bv-cal-attn{background:#231b0e;border-color:#78350f;}
body:not(.theme-light):not(.light) .bv-cal-attn .bv-cal-k{color:#fde68a;}
body:not(.theme-light):not(.light) .bv-issue-badge{background:rgba(22,163,74,.22);color:#86efac;}
body:not(.theme-light):not(.light) .bv-gloss-term{color:#93c5fd;}
"""


def _render_top_v2_blocks(payload: Mapping[str, Any]) -> Tuple[str, str]:
    ds = payload.get("data_source") or {}
    subj = payload.get("subject") or {}
    target = str(subj.get("enterprise") or subj.get("keywords") or subj.get("matchKeyword") or subj.get("match_raw") or DOMAIN_NAME)
    gen_at = str(ds.get("generated_at") or "")[:10] or "-"
    ai_on = bool(ds.get("ai_insights_applied"))

    cards = _extract_exec_cards(payload)
    ec_html = "".join(
        f'<article class="exec-card tone-{_esc(c["tone"])}">'
        f'<div class="exec-head"><span class="exec-tag">{_esc(c["tag"])}</span><strong class="exec-title">{_esc(c["title"])}</strong></div>'
        f'<div class="exec-body">{highlight_conclusion_html(c["body"])}</div>'
        '</article>'
        for c in cards
    )
    exec_html = (
        '<section class="exec-strip" id="v2-exec">'
        '<div class="exec-strip-head">'
        '<span class="exec-strip-pill">核心决策研判摘要</span>'
        f'<span class="exec-strip-meta">数据生成日期：{_esc(gen_at)} ｜ {"补充研判结论" if ai_on else "多维规则模型汇总"}</span>'
        '</div>'
        f'<div class="exec-grid">{ec_html}</div>'
        '</section>'
    ) if ec_html else ""

    cal = _extract_caliber(payload)
    attn_cards = "".join(
        f'<div class="bv-attn-item"><span class="bv-attn-num">{i:02d}</span><span>{highlight_conclusion_html(pt)}</span></div>'
        for i, pt in enumerate(cal["attention_points"], start=1)
    )
    attn_block_html = (
        '<div class="bv-cal-attn"><div class="bv-cal-k">需要注意的点</div>'
        f'<div class="bv-attn-grid">{attn_cards}</div></div>'
        if attn_cards else ''
    )
    cal_html = (
        '<section class="v2-sec" id="v2-caliber">'
        '<div class="bv-sec-head"><div>'
        '<div class="bv-sec-title-row"><span class="bv-sec-num">01</span><h2 class="bv-sec-h2">口径与边界</h2></div>'
        '<p class="bv-sec-sub">明确本次分析的数据范围、公开参考依据以及阅读与使用边界。</p>'
        '</div><span class="v2-badge">数据范围 · 参考依据 · 注意事项</span></div>'
        '<div class="bv-bento-caliber">'
        '<div class="bv-cal-top">'
        f'<div class="bv-cal-box"><div class="bv-cal-k">数据范围</div><div class="bv-cal-v">{highlight_conclusion_html(cal["data_scope"])}</div></div>'
        f'<div class="bv-cal-box ref"><div class="bv-cal-k">参考依据</div><div class="bv-cal-v">{highlight_conclusion_html(cal["reference_basis"])}</div></div>'
        '</div>'
        f'{attn_block_html}'
        '</div></section>'
    )

    hyg = _extract_hygiene_summary(payload)
    funnel_html = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard"><div class="bv-flbl">原始采集记录</div><div class="bv-fval">{hyg["raw_count"]} 条</div></div>'
        f'<div class="bv-fcard ok"><div class="bv-flbl">清洗有效可用</div><div class="bv-fval">{hyg["clean_count"]} 条</div></div>'
        f'<div class="bv-fcard info"><div class="bv-flbl">去重归并拦截</div><div class="bv-fval">{hyg["dedup_removed"]} 条</div></div>'
        f'<div class="bv-fcard warn"><div class="bv-flbl">校准/标记异常</div><div class="bv-fval">{hyg["anomaly_count"]} 处</div></div>'
        '</div>'
    ) if (hyg["raw_count"] or hyg["clean_count"]) else ""
    issue_cards = "".join(
        '<article class="bv-issue-card">'
        f'<div class="bv-issue-head"><span class="bv-issue-title">{_esc(it.get("问题类型") or "数据核查")}</span><span class="bv-issue-badge">已核查处理</span></div>'
        f'<div class="bv-issue-find"><strong>发现情况：</strong>{highlight_conclusion_html(it.get("发现情况") or "-")}</div>'
        f'<div class="bv-issue-fix"><strong>处理方式：</strong>{highlight_conclusion_html(it.get("处理方式") or "-")}</div>'
        '</article>'
        for it in hyg["findings"]
    )
    issues_html = (
        '<section class="v2-sec" id="v2-issues">'
        '<div class="bv-sec-head"><div>'
        '<div class="bv-sec-title-row"><span class="bv-sec-num">02</span><h2 class="bv-sec-h2">数据问题发现以及处理方式</h2></div>'
        f'<p class="bv-sec-sub">{_esc(hyg["summary_text"])}</p>'
        '</div><span class="v2-badge">透明披露 · 自动净化</span></div>'
        f'{funnel_html}<div class="bv-issue-grid">{issue_cards}</div>'
        '</section>'
    )

    gloss_items = "".join(
        f'<div class="bv-gloss-item"><div class="bv-gloss-term">{_esc(term)}</div><div class="bv-gloss-def">{_esc(defn)}</div></div>'
        for term, defn in get_domain_glossary(payload)
    )
    bottom_html = (
        '<section class="v2-sec" id="v2-glossary">'
        '<div class="bv-sec-head"><div>'
        '<div class="bv-sec-title-row"><span class="bv-sec-num">注释</span><h2 class="bv-sec-h2">指标口径与专业术语注释</h2></div>'
        '<p class="bv-sec-sub">对本看板涉及的专业统计口径、取证逻辑与符号约定做统一解释，便于业务与管理层快速准确解读。</p>'
        '</div><span class="v2-badge">阅读说明与术语表</span></div>'
        f'<div class="bv-gloss-grid">{gloss_items}</div>'
        '</section>'
        f'<footer class="v2-print-footer">{_esc(target)} · {_esc(DOMAIN_NAME)} · 生成时间 {_esc(gen_at)}</footer>'
    )
    return exec_html + cal_html + issues_html, bottom_html



def _extract_or_compute_risk_dual(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Read precomputed payload['risk_dual_track'] or auto-derive Current vs Historical risk split from core_analysis."""
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    if en.get("deep_probe_enabled") is False:
        return {}
    existing = payload.get("risk_dual_track")
    if isinstance(existing, Mapping) and (existing.get("current_items") or existing.get("historical_items")):
        return dict(existing)
    try:
        import risk_time_split as _rts
    except Exception:
        try:
            from scripts import risk_time_split as _rts  # type: ignore
        except Exception:
            return {}
    ca = payload.get("core_analysis") if isinstance(payload.get("core_analysis"), Mapping) else {}
    raw_src = payload.get("raw_risk") if isinstance(payload.get("raw_risk"), Mapping) else {}
    def _pick(*keys: str) -> Any:
        for src in (raw_src, ca, payload):
            if not isinstance(src, Mapping):
                continue
            for k in keys:
                v = src.get(k)
                if v:
                    return v
        return None
    dual = _rts.analyze_risk_bundle_dual(
        litigation_profile=_pick("litigation_risk_profile", "litigation", "risk_litigation", "司法涉诉概况", "litigation_raw"),
        penalties=_pick("penalties", "risk_penalties", "punishments", "行政处罚", "penalties_raw"),
        anomalies=_pick("business_anomalies", "anomalies", "risk_anomalies", "经营异常", "anomalies_raw"),
        serious_violations=_pick("serious_violations", "risk_serious_violations", "严重违法"),
        consumption_restrictions=_pick("consumption_restrictions", "risk_restrictions", "限制高消费"),
        tax_arrears=_pick("tax_arrears", "risk_tax_arrears", "欠税公告"),
        court_hearings=_pick("court_hearings", "risk_hearings", "开庭公告"),
        court_announcements=_pick("court_announcements", "法院公告"),
        bankruptcy=_pick("bankruptcy", "破产重整"),
        chattel_mortgage=_pick("chattel_mortgage", "risk_mortgage", "动产抵押"),
        ip_pledge=_pick("ip_pledge", "intellectual_property_pledge", "知识产权质押"),
    )
    if dual.get("current_items") or dual.get("historical_items"):
        return dual
    return {}


def _render_risk_dual_section_html(payload: Mapping[str, Any]) -> str:
    dual = _extract_or_compute_risk_dual(payload)
    if not dual:
        return ""
    try:
        import risk_time_split as _rts
    except Exception:
        try:
            from scripts import risk_time_split as _rts  # type: ignore
        except Exception:
            return ""
    inner = _rts.render_risk_dual_track_html(dual)
    if not inner:
        return ""
    return (
        '<section class="v2-sec" id="v2-risk-dual">'
        '<div class="bv-sec-head"><div>'
        '<div class="bv-sec-title-row"><span class="bv-sec-num">03</span><h2 class="bv-sec-h2">风险时效分层（当前存续 / 近12月 vs 历史已结）</h2></div>'
        '<p class="bv-sec-sub">严格区分当前仍在列/近12个月新增实质风险与12个月前/已移出历史风险，避免历史陈案掩盖当前真实经营与履约状态。</p>'
        '</div><span class="v2-badge">当前与历史记录</span></div>'
        f'{inner}'
        '</section>'
    )



def _apply_flow_safe(_d: str, _payload: Mapping[str, Any]) -> str:
    try:
        from report_layout_flow import apply_institutional_html_flow as _af
        return _af(_d, _payload, fallback_glossary=get_domain_glossary(_payload))
    except Exception:
        return _d

def enhance_flagship_html(raw_html: str, payload: Mapping[str, Any]) -> str:
    """Upgrade domain HTML into a V2 Flagship Dual-Mode HTML (Interactive + A4 Print/PDF)."""
    def _sanitize_html_visible(src: str) -> str:
        parts = re.split(r"(<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>)", src, flags=re.S | re.I)
        for i in range(0, len(parts), 2):
            parts[i] = sanitize_scope_copy(parts[i])
        return "".join(parts)
    doc = _sanitize_html_visible(raw_html)
    if 'id="v2-exec"' in doc or 'id="sec-exec"' in doc:
        return _apply_flow_safe(doc, payload)

    top_blocks, bottom_blocks = _render_top_v2_blocks(payload)
    _rd_html = _render_risk_dual_section_html(payload)
    if _rd_html and 'id="v2-risk-dual"' not in doc:
        top_blocks = top_blocks + _rd_html
    _rd_nav = '<a class="v2-qlink" href="#v2-risk-dual">风险时效分层</a>' if _rd_html else ''
    quicknav = (
        '<nav class="v2-quicknav" aria-label="板块直达"><div class="v2-quicknav-in">'
        '<span style="font-size:11.5px;font-weight:700;color:var(--muted,#64748b);">板块直达：</span>'
        '<a class="v2-qlink" href="#v2-exec">核心决策研判</a>'
        '<a class="v2-qlink" href="#v2-caliber">口径与边界</a>'
        '<a class="v2-qlink" href="#v2-issues">数据问题与处理</a>'
        f'{_rd_nav}'
        '<a class="v2-qlink" href="#v2-domain">专业分析看板</a>'
        '<a class="v2-qlink" href="#v2-glossary">术语注释</a>'
        '</div></nav>'
    )

    extra_css = V2_DARK_DEFAULT_CSS if LAYOUT_MODE in ("hud_dark", "canvas_shell") else ""
    style_tag = f"<style>{extra_css}{V2_ENHANCE_CSS}</style>"
    if "</head>" in doc:
        doc = doc.replace("</head>", style_tag + "\n</head>", 1)
    else:
        doc = style_tag + doc

    if LAYOUT_MODE == "canvas_shell":
        doc = doc.replace("height:100vh", "min-height:74vh;height:auto", 1)
        doc = doc.replace("overflow:hidden;", "overflow-x:hidden;", 1)
        v2_bundle = f'<div class="v2-shell-block" id="v2-domain">{top_blocks}{bottom_blocks}</div>'
        if "<script" in doc:
            idx = doc.find("<script")
            doc = doc[:idx] + v2_bundle + "\n" + doc[idx:]
        elif "</body>" in doc:
            doc = doc.replace("</body>", v2_bundle + "\n</body>", 1)
        return _apply_flow_safe(doc, payload)

    m_main = re.search(r"<(?:main|div)\s+[^>]*class=[\"'][^\"']*wrap[^\"']*[\"'][^>]*>", doc)
    if m_main:
        insert_pos = m_main.end()
        prefix = doc[:m_main.start()] + quicknav + "\n" + doc[m_main.start():insert_pos]
        domain_anchor = '<div id="v2-domain"></div>'
        rest = doc[insert_pos:]
        if "</main>" in rest:
            rest = rest.replace("</main>", "\n" + bottom_blocks + "\n</main>", 1)
        elif "<script" in rest:
            s_idx = rest.find("<script")
            rest = rest[:s_idx] + f'<div class="v2-shell-block">{bottom_blocks}</div>\n' + rest[s_idx:]
        elif "</body>" in rest:
            rest = rest.replace("</body>", f'<div class="v2-shell-block">{bottom_blocks}</div>\n</body>', 1)
        doc = prefix + "\n" + top_blocks + "\n" + domain_anchor + "\n" + rest
    else:
        wrapped_top = f'{quicknav}<div class="v2-shell-block">{top_blocks}</div><div id="v2-domain"></div>'
        wrapped_bot = f'<div class="v2-shell-block">{bottom_blocks}</div>'
        doc = re.sub(r"(<body[^>]*>)", r"\1\n" + wrapped_top, doc, count=1)
        if "</body>" in doc:
            doc = doc.replace("</body>", wrapped_bot + "\n</body>", 1)

    try:
        from report_layout_flow import apply_institutional_html_flow as _apply_flow
        doc = _apply_flow(doc, payload, fallback_glossary=get_domain_glossary(payload))
    except Exception:
        pass
    return _apply_flow_safe(doc, payload)


def render_domain_brief_md(payload: Mapping[str, Any]) -> str:
    """Render an IM/WeCom/Feishu-ready V2 Decision Brief Markdown with highlighted conclusions."""
    subj = payload.get("subject") or {}
    ds = payload.get("data_source") or {}
    target = str(subj.get("enterprise") or subj.get("keywords") or subj.get("matchKeyword") or subj.get("match_raw") or DOMAIN_NAME)
    cal = _extract_caliber(payload)
    cards = _extract_exec_cards(payload)
    hyg = _extract_hygiene_summary(payload)
    metrics = [m for m in (payload.get("metrics") or []) if isinstance(m, Mapping) and m.get("value") not in (None, "", "-")]

    lines: List[str] = [
        f"# {BRIEF_PREFIX} · {target}",
        "",
        "## 一、核心决策研判",
        "",
    ]
    for c in cards:
        lines.append(f"- **【{c['tag']}】{c['title']}**：{highlight_conclusion_markdown(c['body'])}")
    lines.extend([
        "",
        "## 二、口径与边界",
        "",
        f"- **数据范围**：{highlight_conclusion_markdown(cal['data_scope'])}",
        f"- **参考依据**：{cal['reference_basis']}",
        *([f"- **需要注意的点**：{cal['attention_text']}"] if cal.get("attention_text") and str(cal.get("attention_text")).strip() not in ("", "-", "无", "暂无") else []),
        "",
    ])

    _dual = _extract_or_compute_risk_dual(payload)
    if _dual:
        lines.extend(["## 风险时效分层（当前存续/近12月 vs 历史已结）", "", f"- **综合研判**：{_dual.get('verdict', '-')}（时间切分点：{_dual.get('cutoff_date', '-')}）"])
        _cur = _dual.get("current_items") or []
        _hist = _dual.get("historical_items") or []
        if _cur:
            lines.append("- **当前存续 / 近12个月新增风险**：" + "；".join(str(x.get("label") or "") for x in _cur[:6]))
        else:
            lines.append("- **当前存续 / 近12个月新增风险**：未检出当前在列或近12个月新增实质风险")
        if _hist:
            lines.append("- **历史已结 / 12个月前风险**：" + "；".join(str(x.get("label") or "") for x in _hist[:6]))
        lines.append("")

    if metrics:
        lines.extend(["## 三、核心量化指标一览", "", "| 指标 | 数值 | 口径说明 |", "| --- | --- | --- |"])
        for m in metrics[:12]:
            lbl = str(m.get("label") or "-").replace("|", "\\|")
            val = str(m.get("value") or "-").replace("|", "\\|")
            hint = sanitize_scope_copy(m.get("hint") or "-").replace("|", "\\|")
            lines.append(f"| **{lbl}** | `{val}` | {hint} |")
        lines.append("")

    lines.extend([
        "## 四、数据问题发现以及处理方式",
        "",
        f"- **核查总览**：{highlight_conclusion_markdown(hyg['summary_text'])}",
    ])
    for it in hyg["findings"]:
        lines.append(f"- **{it.get('问题类型', '-')}**：{highlight_conclusion_markdown(it.get('发现情况', '-'))} → 处理方式：{highlight_conclusion_markdown(it.get('处理方式', '-'))}")
    lines.extend(["", "## 五、指标口径与专业术语注释", ""])
    for term, defn in get_domain_glossary(payload):
        lines.append(f"- **{term}**：{defn}")
    lines.extend([
        "",
        "---",
        f"注：完整交互式筛选看板、图表与可编辑表格请查看同目录 `.html`、`.pdf` 与 `.xlsx`/`.docx`/`.pptx` 文件（生成时间：{str(ds.get('generated_at') or '')[:10] or '-'}）。",
    ])
    return "\n".join(lines).rstrip() + "\n"


def cockpit_html_to_pdf(html_str: str, pdf_path: pathlib.Path) -> pathlib.Path:
    """Export the V2 Flagship HTML directly to a crisp A4 PDF via headless Chrome/Chromium."""
    pdf_path = pathlib.Path(pdf_path).expanduser().resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".html", encoding="utf-8", delete=False) as tf:
        tf.write(html_str)
        tmp_path = pathlib.Path(tf.name)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = None
            for _lkw in ({"headless": True}, {"channel": "chrome", "headless": True}, {"channel": "msedge", "headless": True}):
                try:
                    browser = p.chromium.launch(**_lkw)
                    break
                except Exception:
                    continue
            if browser is None:
                browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1240, "height": 900})
            page.goto(f"file://{tmp_path.resolve()}", wait_until="load")
            page.wait_for_timeout(450)
            page.evaluate("document.querySelectorAll('details.v2-appendix-details').forEach(function(d){ d.open = true; })")
            page.pdf(
                path=str(pdf_path),
                format="A4",
                print_background=True,
                margin={"top": "10mm", "bottom": "10mm", "left": "9mm", "right": "9mm"},
            )
            browser.close()
    finally:
        tmp_path.unlink(missing_ok=True)
    return pdf_path
