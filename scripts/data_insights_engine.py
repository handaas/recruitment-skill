#!/usr/bin/env python3
"""Self-contained Evidence-First Data Insights Engine (先讲依据，再说结论).

Synthesizes structured, auditable, domain-grounded `data_insights` directly from real report payloads:
  - Every insight strictly separates `evidence` (concrete quantitative figures, dates, ratios, named entities,
    and current-vs-historical facts) FIRST, followed by `conclusion` (a sharp, natural, non-generic business
    thesis directly derived from that evidence) SECOND.
  - Supports host-AI override via `payload["data_insights"]` (from `ai_insights.json`), validates every item
    against strict anti-duplication, anti-boilerplate, and zero-tech-leakage rules, and falls back to deep
    domain modeling across `insights`, `executive_highlights`, `risk_dual_track`, `metrics`, and `core_analysis`.
"""
from __future__ import annotations

import html as _html
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from report_layout_flow import INSIGHTS_INSUFFICIENT_NOTICE

_FORBIDDEN_TECH_RE = re.compile(
    r"(?:\bMCP\b|跨\s*MCP|单\s*MCP|[a-z0-9_-]+-mcp-server|[a-z0-9_-]+-skill|--max-pages|"
    r"不能据此推断|不能推出|不能推定|只用于核验线索|不能视为两次独立信号|扩大分页采样范围|"
    r"明细含未完整采集的来源|待\s*AI\s*语义审校|智能模式识别|"
    r"当前自动启用.{0,12}模式|自动路由依据|本\s*Skill|专项\s*Skill|待清洗噪声)",
    re.I,
)

_METHODOLOGY_EVIDENCE_RE = re.compile(
    r"^(?:覆盖\s*\d+\s*大直连|严格区分(?:当前存续|近\s*12)|均严格区分|通过.{0,32}(?:多维关联核查|交叉核查)|"
    r"联动工商规模与公开招采记录筛选|已去重整理\s*\d+\s*家.{0,24}明细|"
    r"对标样本池[:：]|多维交叉核验|基于公开|按近\s*12\s*个月窗口|综合注册资本分档|交叉核验外部|"
    r"逐标穿透|逐项穿透|共聚类\s*\d+\s*个.+防止将|严格同口径)",
    re.I,
)

_GENERIC_FLUFF_RE = re.compile(
    r"^(?:整体表现良好|总体情况正常|建议持续关注|建议进一步核实|暂无明显异常|数据已汇总展示)[。！!]?$"
)

_POSITIVE_PASS_RE = re.compile(
    r"(?:零失信|零新增|新增被执行\s*0|当前/近12月风险\s*0|红线\s*0\s*[项条]|0\s*[项条]红线|"
    r"利益冲突命中\s*0|利益冲突\s*0|利益冲突初审通过|绿灯通过|风控洁净|风险已实质出清|"
    r"当期信用底盘保持洁净|失信与限高均为零|当前均无失信|近\s*12\s*个?月无新增被执行|"
    r"未检出利益冲突|未发现外部隐蔽|铁三角\s*0\s*组|0\s*组铁三角|"
    r"(?:当前|整体|主体|三方|各方|全部\s*\d+\s*家)(?:均)?无(?:当前)?(?:失信|限高|红线)|"
    r"无红线(?!招投标|高活|高潜|客户|租户|企业|且))",
    re.I,
)

_POSITIVE_RISK_WARNING_RE = re.compile(
    r"(?:(?:司法(?:风险|红线)|红线|风险)预警\s*[1-9]\d*\s*[家条项笔次个]|"
    r"(?:检出|发现|存在|涉)[^，。；;]{0,14}(?:司法风险预警|司法红线预警|红线预警|高危红线|失信被执行|限制高消费|破产重整)[^，。；;]{0,8}[1-9]\d*\s*[家条项笔次个]|"
    r"(?:当前|现存|近\s*12\s*个?月)(?:新增)?(?:被执行(?:人)?|失信(?:被执行人?)?|限制高消费|限高|破产(?:重整)?|红线)\s*[:：]?\s*[1-9]\d*\s*[条项笔家件次个]|"
    r"一票否决|红灯一票否决|实锤共振|高危红线|高风险关注)",
    re.I,
)


def _is_clean_pass(text: str) -> bool:
    if not text:
        return False
    if _POSITIVE_RISK_WARNING_RE.search(text):
        return False
    return bool(_POSITIVE_PASS_RE.search(text))


def _sanitize_pipe_and_empty_kv(s: str) -> str:
    """Remove empty key-value placeholders ('基数：-｜', '产线数：- ｜') and normalize dense pipe dumps."""
    if not s:
        return s
    # Strip empty KV placeholders whose value is bare '-'
    out = re.sub(
        r"(?:^|[，,；;｜|]\s*)[^，,；;｜|：:\s]{1,14}[：:]\s*-(?=\s*(?:[，,；;｜|。]|$))",
        "",
        s,
    )
    out = re.sub(r"^[｜|；;，,、\s]+", "", out)
    # Normalize dense pipe-separated KV dumps (>=2 pipes) into natural Chinese punctuation
    if out.count("｜") + out.count("|") >= 2:
        out = re.sub(r"\s*[｜|]\s*", "，", out)
        out = re.sub(r"[，,]{2,}", "，", out)
    out = re.sub(r"[；;][，,]", "；", out)
    out = re.sub(r"[，,][；;]", "；", out)
    return out.strip()


def _clean_text(text: Any) -> str:
    s = str(text if text is not None else "").strip()
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s)
    # Strip internal leading tags like 【高关注｜...】 or [P0红线] anywhere at start
    s = re.sub(r"^(?:[【\[][^】\]]{1,28}[】\]]\s*)+", "", s).strip()
    # Strip leading short methodology preamble like "严格区分近12月与历史陈案："
    s = re.sub(r"^严格区分[^：:]{2,24}[：:]\s*", "", s).strip()
    s = re.sub(r"\s*[（(]?(?:高|中|低)置信[（(][^）)]*[）)][）)]?\.?。?", "", s)
    s = re.sub(r"\s*[（(]?样本观察[（(][^）)]*[）)][）)]?\.?。?", "", s)
    s = re.sub(r"（严格同口径对比[^）]*）", "", s)
    s = re.sub(r"至可筛选看板与\s*Excel\s*拓展台账", "并沉淀为结构化候选名录", s, flags=re.I)
    s = re.sub(r"直接导出配套\s*Excel[^，。；;]*", "依托本报告结构化清单", s, flags=re.I)
    s = re.sub(r"结合\s*PPTX\s*汇报与交互看板", "建立常态化竞品监测机制并", s, flags=re.I)
    s = re.sub(r"如需分析更长年度[^，。；;]*扩大分页采样范围", "", s)
    s = re.sub(r"[（(]202\d-\d{2}-\d(?!\d)[）)]?", "", s)
    s = re.sub(r"［([^］]+)］", r"【\1】", s)
    s = re.sub(r"\bMCP\b", "公开数据通道", s, flags=re.I)
    s = re.sub(r"[a-z]+(?:-[a-z]+)*-mcp-server", "权威数据服务", s, flags=re.I)
    s = _sanitize_pipe_and_empty_kv(s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[：:；;，,。.、｜|\s]+", "", s).strip()
    return s


def _strip_bracket_prefix(title: str) -> Tuple[str, str]:
    raw = str(title or "").strip()
    tag = ""
    m = re.match(r"^[【\[]([^】\]]{1,18})[】\]]\s*(.+)$", raw)
    if m:
        tag = m.group(1).split("｜")[0].strip()
        raw = m.group(2).strip()
    tag = re.sub(r"^(?:P[0-3]|L[1-4])\s*", "", tag).strip()
    return _clean_text(raw), tag


def _quote_safe(text: str) -> str:
    """Wrap text in 「...」 only if it does not already contain 「...」."""
    t = text.strip()
    if "「" in t or "」" in t:
        return t
    return f"「{t}」"


def _has_digits(s: str) -> bool:
    return bool(re.search(r"\d", s or ""))


def _has_concrete_anchor(s: str) -> bool:
    if not s or len(s) < 16:
        return False
    if _has_digits(s):
        return True
    if re.search(r"「[^」]{2,}」|《[^》]{2,}》", s) and len(s) >= 22:
        return True
    return False


def _is_weak_evidence(ev: str) -> bool:
    if not ev or len(ev) < 18:
        return True
    if _METHODOLOGY_EVIDENCE_RE.search(ev):
        return True
    if not _has_digits(ev) and len(ev) < 28:
        return True
    return False


def _bigram_overlap(a: str, b: str) -> float:
    ca = re.sub(r"[\s，,。；;：:「」『』（）()【】\[\]\"'、·\-—]+", "", a or "")
    cb = re.sub(r"[\s，,。；;：:「」『』（）()【】\[\]\"'、·\-—]+", "", b or "")
    if len(ca) < 4 or len(cb) < 4:
        return 0.0
    ba = {ca[i : i + 2] for i in range(len(ca) - 1)}
    bb = {cb[i : i + 2] for i in range(len(cb) - 1)}
    return len(ba & bb) / max(1, min(len(ba), len(bb)))


def _split_clauses_smart(text: str) -> List[str]:
    out: List[str] = []
    buf: List[str] = []
    depth = 0
    in_quote = 0
    for ch in text:
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        elif ch in "「『《":
            in_quote += 1
        elif ch in "」』》":
            in_quote = max(0, in_quote - 1)
        buf.append(ch)
        if depth == 0 and in_quote == 0 and ch in "。；;":
            seg = "".join(buf).strip()
            if seg:
                out.append(seg)
            buf = []
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def _ensure_period(s: str) -> str:
    t = s.strip().rstrip("；;，,：:、")
    if t and t[-1] not in "。！？!?":
        t += "。"
    return t


_TAG_ALIASES = {
    "风控洁净": "本次未发现异常",
    "风险出清": "近期记录核查",
    "优势印证": "相对优势",
    "结构洞察": "样本观察",
    "重点关注": "需核查",
    "核心机会": "业务线索",
    "实锤共振": "多来源风险记录",
    "双轨可控": "风险记录待核",
    "双轨门禁": "近期及历史风险",
    "当期红线": "近期风险待核",
    "红线": "当前高风险",
    "准入闸口结论": "准入建议",
    "红黄绿准入总览": "准入分类",
    "黄灯审慎核查": "补充核查",
    "P0 阻断红线": "不建议准入",
    "阻断红线": "不建议准入",
    "风控实锤时效分层": "近期及历史风险",
    "实锤核验总判定": "风险核查结果",
}


def _infer_tone_and_tag(topic: str, evidence: str, conclusion: str, raw_tag: str = "") -> Tuple[str, str]:
    blob = f"{raw_tag} {topic} {conclusion}"
    co_for_risk = _strip_zero_risk_mentions(
        re.sub(r"(?:严守|防范|规避|不触及|未触及)[^，。；;]{0,14}红线", "", conclusion)
    )
    topic_for_risk = _strip_zero_risk_mentions(topic)
    risk_blob = f"{raw_tag} {topic_for_risk} {co_for_risk}"
    ev_co = f"{evidence} {conclusion}"
    has_pos_warn = bool(_POSITIVE_RISK_WARNING_RE.search(ev_co))
    if _is_clean_pass(evidence) and not has_pos_warn and not any(k in co_for_risk for k in ("高危", "红线风险", "即时威胁", "实锤共振", "严控")):
        tone = "positive"
        default_tag = "本次未发现异常"
    elif has_pos_warn and any(k in f"{topic} {evidence}" for k in ("司法风险预警", "司法红线预警", "红线预警")):
        tone = "warn"
        default_tag = "需核查"
    elif any(k in risk_blob for k in ("高危", "红线", "失信", "限高", "破产", "实锤共振", "一票否决", "违约", "高风险")):
        tone = "risk"
        default_tag = "风险警示"
    elif any(
        k in re.sub(r"负面(?:标签|舆情|声量)?占比(?:均)?(?:处于较低|仅约|偏低|处于低位)", "", blob)
        for k in ("预警", "断证", "逾期", "过期", "临期", "短板", "承压", "负面", "冲突", "空置", "净流出", "下滑", "异议", "撤三", "驳回")
    ):
        tone = "warn"
        default_tag = "需核查"
    elif any(k in blob for k in ("商机", "机会", "窗口", "切入", "倒计时", "拓客", "拟建", "高优", "增长", "放量", "冲刺", "突破口", "切入点")):
        tone = "opportunity"
        default_tag = "业务线索"
    elif any(k in blob for k in ("领先", "优势", "双强", "绿灯", "护城河", "高适配", "共振", "稳健", "密集", "活跃", "全类防御")):
        tone = "positive"
        default_tag = "相对优势"
    else:
        tone = "info"
        default_tag = "样本观察"

    tag = _TAG_ALIASES.get(raw_tag.strip(), raw_tag.strip())
    if not tag or len(tag) > 8 or tag in ("核心发现", "提示参考", "中关注", "高关注", "低关注", "核心量化研判"):
        tag = default_tag
    if tag == "本次未发现异常" and (has_pos_warn or not _is_clean_pass(evidence)):
        tag = default_tag if default_tag != "本次未发现异常" else "需核查"
        if tone == "positive":
            tone = "warn"
    return tone, tag


def _classify_clause(clause: str) -> str:
    c = clause.strip()
    if re.match(r"^(?:建议|推荐|请务必|后续应|下一步建议|优先核对|逐项核查)", c):
        return "action"
    if _METHODOLOGY_EVIDENCE_RE.search(c):
        return "meta"
    if re.match(r"^另有\s*\d+\s*[家条项个].*(?:代理机构|单列区分|已隔离|通道方|贸易与代理)", c):
        return "meta"
    digits = len(re.findall(r"\d+(?:\.\d+)?", c))
    # Clauses that are primarily quantitative inventories ("总览 X 项...检出 Y 项...剩余 Z 天") belong in evidence!
    if digits >= 3 and not re.search(r"(?:表明|说明|意味着|不误杀|构成.{0,8}威胁|核心阵地|优先推荐|风控洁净|放量节奏上占优)", c):
        return "fact"
    has_thesis_kw = bool(
        re.search(
            r"(?:表明|说明|印证|凸显|反映|构成|意味着|确立|占据|领先|占优|短板|承压|"
            r"核心阵地|护城河|高危|红线|绿灯|黄灯|洁净|共振|高度匹配|差异化|集中度|"
            r"主导|壁垒|风险出清|不误杀|前置期|动能|需求释放|竞争格局|扩张态势|"
            r"优先推进|优先关注|正面交锋|重合|分化|显著更高|显著低于|驳回风险|空置|净流出)",
            c,
        )
    )
    if digits >= 2 and not has_thesis_kw:
        return "fact"
    if digits == 0 and has_thesis_kw:
        return "thesis"
    if digits >= 1 and has_thesis_kw:
        return "mixed"
    return "fact" if digits >= 1 else "thesis"


def _normalize_action_sentence(action_clause: str, _title: str, _evidence: str) -> str:
    """Keep the supplied follow-up without adding a separate risk judgment."""
    c = action_clause.strip()
    c = re.sub(r"^(?:后续建议|下一步建议|建议建议)", "建议", c)
    return _ensure_period(c) if c else ""


def _strip_zero_risk_mentions(text: str) -> str:
    """Remove explicit zero-count & negated risk phrases before checking for active redlines."""
    s = re.sub(
        r"(?:当前|现存|近\s*12\s*个?月)?(?:无新增被执行(?:人)?|"
        r"(?:失信被执行人?|失信|限制高消费|限高|新增?被执行(?:人)?|被执行(?:人)?|破产(?:重整)?|红线|高危红线|经营异常|行政处罚|动产抵押)\s*[:：]?(?:为|共|累计)?\s*0\s*[条项笔家件次个]?)",
        "",
        text or "",
    )
    s = re.sub(r"0\s*[条项笔家件次个]?\s*(?:失信|限高|红线|新增?被执行|被执行|破产)", "", s)
    s = re.sub(
        r"(?:无|零|均无|未检出|未发现|不存在|未触及|不触及|严守|防范|规避)(?:当前|现存|近\s*12\s*个?月)?[^，。；、）)]{0,22}(?:红线|失信|限高|破产|被执行|抵押|处罚|违法|违约)",
        "",
        s,
    )
    s = re.sub(r"(?:失信与限高|失信、限高)均为零", "", s)
    return s


def _synthesize_domain_thesis(topic: str, title: str, evidence: str) -> str:
    """Add a follow-up only when the observation provides a specific reason for it."""
    combo = f"{topic} {title} {evidence}"
    active = _strip_zero_risk_mentions(evidence)
    if _is_clean_pass(evidence):
        if "铁三角" in combo or "多次中标" in combo:
            return "如需核查重复中标，按项目编号核对招标单位、代理机构及中标人。"
        if "历史" in combo:
            return "评估当前履约风险时，逐案确认历史案件的结案日期及履行状态。"
        return "签约或授信前，以最新的登记或履行记录复核。"

    if _POSITIVE_RISK_WARNING_RE.search(evidence) or any(
        key in active for key in ("失信被执行人", "限制高消费", "新增被执行", "破产")
    ):
        return "签约或授信前逐案核实执行标的、履行状态以及本次交易是否涉及同一主体。"

    if "商标" in combo or any(key in combo for key in ("续展", "驳回复审", "撤三")):
        if any(key in combo for key in ("驳回复审", "无效宣告", "异议", "在审争议")):
            return "按商标注册号核对审查进度、答辩期限及核心类别的使用证据。"
        if any(key in combo for key in ("届满", "续展", "宽展", "临期")):
            return "先核对已届满商标的宽展期限及缴费回执，再按产品使用情况安排续展。"
        if any(key in combo for key in ("45/45", "全类防御", "共同覆盖 45")):
            return "类别覆盖情况可用于筛选比对范围，具体冲突需核对核定商品与服务及权利状态。"

    if "专利" in combo:
        if any(key in combo for key in ("缴费", "年费", "续费", "宽限期")):
            return "先核对各专利的年费状态和宽限期，再按产品对专利的依赖程度安排续缴。"
        if any(key in combo for key in ("有效", "布局", "技术分类", "授权", "申请")):
            return "比较技术布局时，按同一技术分类核对权利要求、保护地域与当前法律状态。"

    if any(key in combo for key in ("托管席位", "港股通", "公募基金", "股权穿透", "实控人")):
        return "按登记时间核对实际控制人与共同股东，区分公众托管席位和实际持股。"
    if any(key in combo for key in ("终端直客", "货代", "物流通道")):
        return "联系前先确认收货人是最终买家还是物流代理，再分别安排跟进。"
    if any(key in combo for key in ("排污许可", "生产许可", "安全生产", "GMP", "强制性认证")):
        return "验厂前把证书许可范围、有效期和登记地址与拟投产的车间逐项核对。"
    if any(key in combo for key in ("展商", "参展", "旗舰展", "关联展")):
        return "邀约前核实最近一次参展的产品与展区，并确认采购或销售联系人。"
    if any(key in combo for key in ("复购", "平均合作", "高频客户")):
        return "按买方和产品核对最近两次采购的间隔，再区分持续采购与单次集中采购。"
    if any(key in combo for key in ("获批立项", "科技项目", "在报", "申报", "重复资助")):
        return "按申报截止日期核对适用地区、申报资格和同一事项的重复资助条款。"
    if any(key in combo for key in ("可触达", "获客线索", "有邮箱", "联系方式")):
        return "逐项确认联系方式是否有效，并核对联系人的公司和采购职责。"

    if any(key in combo for key in ("客单价", "价格带", "四分位", "P25")):
        if any(key in combo for key in ("门店", "商圈")):
            return "比选门店时，按同一商圈和店型核对已披露客单价，并补查客流与租金。"
        if any(key in combo for key in ("商品", "SKU", "零售", "产品")):
            return "比较商品报价时，按同一型号、配置及促销条件核对实际成交价。"
    if any(key in combo for key in ("标段", "中标", "招标")):
        return "比较项目规模时，按项目编号及标包复核，并区分公告金额与最终成交额。"
    if any(key in combo for key in ("负面占比", "公开声量", "正面声量", "总舆情", "报道")):
        return "按事件与首发时间合并转载，再核对后续公示、澄清或处置结果。"
    if any(key in combo for key in ("异地办公", "办公活跃覆盖", "办公网点")):
        return "安排走访前按地址合并重复网点，并向企业核实在用地点和业务分工。"
    if any(key in combo for key in ("续证", "临期", "到期日", "证书有效期", "资质有效期")):
        return "按证书编号核对发证机关和有效期，向持证企业查验新证或续办回执。"
    if any(key in combo for key in ("下游", "供应链", "重合买家", "外贸", "海关", "出口")):
        if "展示上限" in evidence:
            return "下游比较限于已返回的样本，筛选潜在买家时可按产品用途和地区分别核对。"
        return "联系买家前先核实采购品类、最近订单时间及是否具备同类产品的交付条件。"
    if any(key in combo for key in ("股权", "对外投资", "并表", "子公司")):
        return "逐户核实登记主体、控制关系及签约授权，区分母公司与被投资企业的责任。"

    return ""


def _disentangle_item(
    raw_topic: str,
    raw_ev: str,
    raw_interp: str,
    *,
    raw_tag: str = "",
) -> Optional[Dict[str, str]]:
    title_clean, prefix_tag = _strip_bracket_prefix(raw_topic)
    tag_hint = raw_tag or prefix_tag
    ev_clean = _clean_text(raw_ev)
    interp_clean = _clean_text(raw_interp)

    if ev_clean and interp_clean and (ev_clean == interp_clean or _bigram_overlap(ev_clean, interp_clean) > 0.85):
        ev_clean = ""

    ev_parts: List[str] = []
    thesis_parts: List[str] = []
    action_parts: List[str] = []

    if ev_clean and not _is_weak_evidence(ev_clean):
        ev_parts.append(ev_clean.rstrip("。；;"))

    clauses = _split_clauses_smart(interp_clean)
    for idx, cl in enumerate(clauses):
        cl_s = _clean_text(cl)
        if not cl_s:
            continue
        # Strip generic section-label prefix like "研发储备方面：" ONLY (never strip an entity name like "迈瑞：高风险")
        if idx == 0 and "：" in cl_s[:28]:
            head, tail = cl_s.split("：", 1)
            if (
                len(head) <= 20
                and "（" not in head
                and "(" not in head
                and not _has_digits(head)
                and _has_digits(tail)
                and re.search(r"(?:方面|口径|核查|统计|显示|焦点|发现|情况|格局|分布|结构|对照)$", head.strip())
            ):
                if not title_clean or len(title_clean) < 4:
                    title_clean = head.strip()
                cl_s = tail.strip()
        # First check for an inline trailing ", 建议..." / ", 呈现..." / ", 表明..." / ", 说明..." seam inside a factual sentence!
        m_inline = re.search(
            r"[，,]\s*(?=(?:建议|表明|说明|印证|凸显|构成|意味着|呈现|形成|属于|风控洁净|优先推荐|已形成|适合作为))",
            cl_s,
        )
        if m_inline and m_inline.start() >= 14 and _has_concrete_anchor(cl_s[: m_inline.start()]):
            left_fact = cl_s[: m_inline.start()].strip().rstrip("，,；;")
            right_judge = cl_s[m_inline.end() :].strip().rstrip("。；;")
            if not _METHODOLOGY_EVIDENCE_RE.search(left_fact):
                ev_parts.append(left_fact)
            if right_judge.startswith("建议"):
                action_parts.append(right_judge)
            elif len(right_judge) >= 10:
                thesis_parts.append(right_judge)
            continue

        kind = _classify_clause(cl_s)
        if kind == "meta":
            continue
        elif kind == "action":
            action_parts.append(cl_s)
        elif kind == "fact":
            ev_parts.append(cl_s.rstrip("。；;"))
        elif kind == "thesis":
            thesis_parts.append(cl_s.rstrip("。；;"))
        else:
            if not ev_parts or not _has_concrete_anchor("；".join(ev_parts)):
                ev_parts.append(cl_s.rstrip("。；;"))
            else:
                thesis_parts.append(cl_s.rstrip("。；;"))

    dedup_ev: List[str] = []
    for p in ev_parts:
        p2 = p.strip().rstrip("。；;，,")
        if not p2 or _METHODOLOGY_EVIDENCE_RE.search(p2) and len(re.findall(r"\d+", p2)) <= 1:
            continue
        if any(_bigram_overlap(p2, prev) > 0.72 for prev in dedup_ev):
            continue
        dedup_ev.append(p2)
    evidence = _ensure_period("；".join(dedup_ev[:3])) if dedup_ev else ""

    if not _has_concrete_anchor(evidence):
        joined = _clean_text(f"{raw_ev}；{raw_interp}")
        if not _has_concrete_anchor(joined):
            return None
        j_clauses = _split_clauses_smart(joined)
        j_kept: List[str] = []
        j_len = 0
        for jc in j_clauses:
            if j_len + len(jc) > 240 and j_kept:
                break
            j_kept.append(jc.rstrip("。；;"))
            j_len += len(jc)
        evidence = _ensure_period("；".join(j_kept) if j_kept else joined)

    if len(evidence) > 250:
        cut_clauses = _split_clauses_smart(evidence)
        kept: List[str] = []
        total_len = 0
        for cc in cut_clauses:
            if total_len + len(cc) > 240 and kept:
                break
            kept.append(cc.rstrip("。；;"))
            total_len += len(cc)
        evidence = _ensure_period("；".join(kept))

    topic = title_clean or (tag_hint or "核心业务发现")
    short_topic = topic
    # Auto-repair any truncated quoted entity name in topic if its complete form appears in evidence
    for m_q in re.finditer(r"「([^」]{6,})」", short_topic):
        q_part = m_q.group(1)
        m_full = re.search(r"「(" + re.escape(q_part) + r"[^」]{1,24})」", evidence)
        if m_full:
            short_topic = short_topic.replace(f"「{q_part}」", f"「{m_full.group(1)}」", 1)
    if len(short_topic) > 48:
        cand_t = re.split(r"[：:（(·，；;]|(?<!\d),(?!\d)", short_topic, maxsplit=1)[0].strip()
        if cand_t and len(cand_t) >= 8 and cand_t.count("「") == cand_t.count("」"):
            short_topic = cand_t

    dedup_th: List[str] = []
    for t_seg in thesis_parts:
        t2 = t_seg.strip().rstrip("。；;，,")
        if len(t2) < 8:
            continue
        if _bigram_overlap(t2, evidence) > 0.60:
            continue
        if any(_bigram_overlap(t2, prev) > 0.70 for prev in dedup_th):
            continue
        dedup_th.append(t2)

    conclusion = ""
    if dedup_th:
        conclusion = _ensure_period("；".join(dedup_th[:2]))
        if action_parts and len(conclusion) < 55:
            act_t = _normalize_action_sentence(action_parts[0], title_clean, evidence)
            if act_t and _bigram_overlap(act_t, conclusion) < 0.50 and _bigram_overlap(act_t, evidence) < 0.55:
                conclusion = conclusion.rstrip("。") + "；" + act_t
    elif action_parts:
        conclusion = _normalize_action_sentence(action_parts[0], title_clean, evidence)
    else:
        conclusion = _synthesize_domain_thesis(short_topic, title_clean, evidence)

    if (
        len(conclusion) < 16
        or _GENERIC_FLUFF_RE.match(conclusion)
        or _bigram_overlap(evidence, conclusion) >= 0.62
        or evidence.rstrip("。") in conclusion
        or conclusion.rstrip("。") in evidence
    ):
        conclusion = _synthesize_domain_thesis(short_topic, title_clean, evidence)

    if len(conclusion) > 220:
        c_clauses = _split_clauses_smart(conclusion)
        conclusion = _ensure_period("；".join(x.rstrip("。；;") for x in c_clauses[:2]))

    tone, tag = _infer_tone_and_tag(short_topic, evidence, conclusion, tag_hint)
    return {
        "topic": short_topic,
        "tag": tag,
        "tone": tone,
        "evidence": evidence,
        "conclusion": conclusion,
    }


def _extract_bidding_domain_insights(payload: Mapping[str, Any]) -> List[Dict[str, str]]:
    ca = payload.get("core_analysis")
    if not isinstance(ca, Mapping):
        ca = {}
    bo = ca.get("bidding_opportunities") if isinstance(ca.get("bidding_opportunities"), Mapping) else {}
    if not bo:
        return []
    out: List[Dict[str, str]] = []
    subj = str(bo.get("subject_name") or (payload.get("subject") or {}).get("enterprise") or "目标主体")
    kpis = bo.get("kpis") if isinstance(bo.get("kpis"), Mapping) else {}
    dp = bo.get("dual_profiles") if isinstance(bo.get("dual_profiles"), Mapping) else {}
    ai_opp = bo.get("ai_opportunity_analysis") if isinstance(bo.get("ai_opportunity_analysis"), Mapping) else {}
    forensics = bo.get("forensics") if isinstance(bo.get("forensics"), Mapping) else {}
    f_kpis = forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {}

    notice_c = kpis.get("notice_count")
    vis_wan = kpis.get("visible_amount_wan")
    buyer_c = kpis.get("buyer_count")
    region_c = kpis.get("region_count")
    role_type = str(dp.get("dual_role_type") or "").strip()
    win_prof = dp.get("win_profile") if isinstance(dp.get("win_profile"), Mapping) else {}
    tender_prof = dp.get("tender_profile") if isinstance(dp.get("tender_profile"), Mapping) else {}
    win_total = win_prof.get("total_count") or win_prof.get("count")
    tender_total = tender_prof.get("total_count") or tender_prof.get("count")
    if notice_c is not None:
        ev_bits = [f"围绕「{subj}」清洗归集有效标讯 {notice_c} 条、覆盖 {region_c or 0} 个区域与 {buyer_c or 0} 家关联甲方"]
        if isinstance(vis_wan, (int, float)) and vis_wan > 0:
            amt_disp = f"{vis_wan / 10000:.2f} 亿元" if vis_wan >= 10000 else f"{vis_wan:,.2f} 万元"
            ev_bits.append(f"已披露金额合计约 {amt_disp}")
        if win_total is not None or tender_total is not None:
            ev_bits.append(f"全量统计中标侧 {win_total or 0} 次、招标侧 {tender_total or 0} 次")
        ev = _ensure_period("，".join(ev_bits))
        if role_type:
            conc = _ensure_period(
                f"「{subj}」具备清晰的「{role_type}」特征，既对外承接大型工程/项目又对内释放分包与物资采购需求，商务拓展可按“业主侧切入”与“供应链配套”双轨同步布局"
            )
        else:
            conc = _ensure_period(
                f"「{subj}」招采活跃度与资金体量处于高位，区域与甲方覆盖面广，属于具备持续项目转化价值的高权重招采主体"
            )
        out.append({"topic": "招中标双侧体量与主体角色", "tag": "规模画像", "tone": "positive", "evidence": ev, "conclusion": conc})

    planned_c = int(kpis.get("planned_count") or 0)
    active_pur = int(kpis.get("active_purchase_count") or 0)
    exp_pur = int(kpis.get("expired_purchase_count") or 0)
    valid_pot = int(kpis.get("valid_potential_count") or 0)
    dist_pot = int(kpis.get("distorted_potential_count") or 0)
    prio_list = ai_opp.get("priority_opportunities") if isinstance(ai_opp.get("priority_opportunities"), list) else []
    if planned_c > 0 or exp_pur > 0 or valid_pot > 0 or dist_pot > 0:
        ev = _ensure_period(
            f"前置信号监测捕获拟建审批项目 {planned_c} 项、在期直采 {active_pur} 条、有效周期复购 {valid_pot} 家；"
            f"同步自动排雷拦截已过期直采 {exp_pur} 条与失真周期预测 {dist_pot} 条"
        )
        if planned_c > 0 and active_pur == 0:
            p0_hint = ""
            if prio_list and isinstance(prio_list[0], Mapping):
                p0_txt = str(prio_list[0].get("机会主题") or "").strip()
                if p0_txt:
                    p0_hint = f"（如{p0_txt}）"
            conc = _ensure_period(
                f"短期在期直采窗口稀缺但前置拟建储备充足{p0_hint}，真实高壁垒商机集中在招标前 3–9 个月的拟建技术规格书切入阶段，且排雷机制已避免团队把销售资源消耗在失效线索上"
            )
            tone, tag = "opportunity", "前置窗口"
        elif valid_pot > 0 or active_pur > 0:
            conc = _ensure_period(
                "在期直采与可信复购窗口同步打开，已剔除失真与过期干扰项，销售团队可直接围绕有效线索池按优先级启动商务触达"
            )
            tone, tag = "opportunity", "可转化商机"
        else:
            conc = _ensure_period(
                "当前公开渠道缺乏即时在期直采需求，强排雷结果提示短期不宜盲目扫单，而应转向中长期项目储备与核心采购品目绑定"
            )
            tone, tag = "info", "商机排雷"
        out.append({"topic": "前置商机窗口与失效线索排雷", "tag": tag, "tone": tone, "evidence": ev, "conclusion": conc})

    sub_dist = bo.get("subject_distribution") if isinstance(bo.get("subject_distribution"), list) else []
    reg_dist = bo.get("region_distribution") if isinstance(bo.get("region_distribution"), list) else []
    if sub_dist:
        top_subs = [
            f"「{x.get('name') or x.get('label') or x.get('subject')}」({x.get('count') or x.get('value')}条)"
            for x in sub_dist[:4]
            if isinstance(x, Mapping) and (x.get("name") or x.get("label") or x.get("subject"))
        ]
        if top_subs:
            reg_str = ""
            if reg_dist:
                top_regs = [
                    f"{r.get('name') or r.get('province') or r.get('label')}({r.get('count') or r.get('value')}条)"
                    for r in reg_dist[:3]
                    if isinstance(r, Mapping) and (r.get("name") or r.get("province") or r.get("label"))
                ]
                if top_regs:
                    reg_str = f"；区域分布集中于 {'、'.join(top_regs)}"
            ev = _ensure_period(f"标讯品目拆解显示高频核心标的为 {'、'.join(top_subs)}{reg_str}")
            conc = _ensure_period(
                "需求高度聚焦于上述核心专业分包与主采品目，供应商围绕高频标的匹配资质与区域交付能力，可显著提升入围与中标转化效率"
            )
            out.append({"topic": "核心采购品目与区域主战场", "tag": "需求聚焦", "tone": "info", "evidence": ev, "conclusion": conc})

    probed = int(f_kpis.get("probed_entities") or 0)
    if probed > 0:
        ext_col = int(f_kpis.get("external_collusion_clues") or 0)
        grp_bid = int(f_kpis.get("group_affiliate_bids") or 0)
        bw_links = int(f_kpis.get("buyer_winner_links") or 0)
        tri = int(f_kpis.get("triangle_bindings") or 0)
        rep = int(f_kpis.get("repeat_winner_pairs") or 0)
        ev = _ensure_period(
            f"深度穿透 {probed} 家核心招中标主体，检出招中标股权/高管关联 {bw_links} 条、同集团关联单位同标 {grp_bid} 条、"
            f"外部疑点提示 {ext_col} 条、高频铁三角共现 {tri} 组、同甲方多次中标配对 {rep} 组"
        )
        if bw_links > 0 or ext_col > 0 or tri > 0:
            conc = _ensure_period(
                "招采网络存在可核验的关联同标或外部疑点线索，合规审计须对照《招标投标法实施条例》第 34 条逐项排查是否涉及同一标段关联投标或利益输送"
            )
            tone, tag = "warn", "合规核查"
        else:
            conc = _ensure_period(
                f"穿透样本未发现外部隐蔽关联或铁三角围标异常，同集团关联记录（{grp_bid} 条）属集团内部正常协同范畴，整体招采合规底盘较为清晰"
            )
            tone, tag = "positive", "合规稳健"
        out.append({"topic": "关联同标与招采合规穿透", "tag": tag, "tone": tone, "evidence": ev, "conclusion": conc})

    return out


def _extract_risk_dual_track_insight(payload: Mapping[str, Any]) -> Optional[Dict[str, str]]:
    ca = payload.get("core_analysis")
    if not isinstance(ca, Mapping):
        ca = {}
    rdt = payload.get("risk_dual_track") or ca.get("risk_dual_track")
    if not isinstance(rdt, Mapping):
        return None
    def items_for(*keys: str) -> List[Any]:
        return next((rdt[key] for key in keys if isinstance(rdt.get(key), list) and rdt[key]), [])

    def count_for(*keys: str) -> Optional[int]:
        for key in keys:
            value = str(rdt.get(key)).strip()
            if re.fullmatch(r"[0-9]+", value):
                return int(value)
        return None

    cur_items = items_for("current_items", "active_items", "current_risks")
    hist_items = items_for("historical_items", "history_items", "historical_risks")
    cutoff = rdt.get("cutoff_date") or rdt.get("window_start")
    cur_cnt = count_for("current_count")
    hist_cnt = count_for("historical_count")
    cur_recs = count_for("current_record_count", "current_total_records")
    hist_recs = count_for("historical_record_count", "historical_total_records")

    if not (cur_cnt or hist_cnt or cur_recs or hist_recs or cur_items or hist_items):
        if cur_cnt != 0 or hist_cnt != 0 or not rdt.get("summary"):
            return None

    def _fmt_sample(items: Any) -> str:
        if not isinstance(items, list) or not items:
            return ""
        parts = []
        for x in items[:3]:
            if isinstance(x, Mapping):
                lbl = str(x.get("label") or x.get("category") or x.get("title") or x.get("name") or "").strip()
                cnt = x.get("count") or x.get("recent_count") or x.get("total")
                if lbl and cnt is not None and str(cnt) not in lbl:
                    parts.append(f"{lbl} {cnt} 条")
                elif lbl:
                    parts.append(lbl)
            elif isinstance(x, str) and x.strip():
                parts.append(x.strip())
        return "（" + "、".join(parts) + "）" if parts else ""

    def describe(label: str, count: Optional[int], records: Optional[int], items: List[Any]) -> str:
        parts = [f"{count} 类"] if count is not None else []
        if records is not None:
            parts.append(f"{records} 条明细")
        details = _fmt_sample(items)
        if not parts and not details:
            return ""
        amount = " " + "、".join(parts) if parts else ""
        return f"{label}{amount}{details}"

    cur_detail = describe("当前存续或近 12 个月新增的风险事项", cur_cnt, cur_recs, cur_items)
    hist_detail = describe("历史风险记录", hist_cnt, hist_recs, hist_items)
    ev = _ensure_period(
        (f"近 12 个月核查起点为 {cutoff}。" if cutoff else "")
        + "，".join(filter(None, (cur_detail, hist_detail)))
    )

    active = _strip_zero_risk_mentions(_fmt_sample(cur_items))
    if not cur_detail:
        conc = "本次未披露近期记录，评估合作前应补查在办案件和执行状态。"
        tone, tag = "info", "近期记录待补"
    elif cur_cnt == 0 and not cur_recs and not cur_items:
        conc = "本次统计的近期类别为零，授信前可再核对最新执行记录和历史案件状态。"
        tone, tag = "info", "近期记录核查"
    elif any(key in active for key in ("失信", "限高", "限制高消费", "破产", "被执行", "严重违法")):
        conc = "签约或授信前按案号复核相关记录及履行状态，再评估是否需要担保。"
        tone, tag = "warn", "近期风险待核"
    else:
        conc = "先按案号区分在办与历史事项，再核对涉案金额、履行状态与本次合作的关联。"
        tone, tag = "warn", "风险记录待核"

    return {
        "topic": "当前与历史风险记录",
        "tag": tag,
        "tone": tone,
        "evidence": ev,
        "conclusion": conc,
    }


def _extract_metrics_enrichment(payload: Mapping[str, Any], existing: Sequence[Dict[str, str]]) -> List[Dict[str, str]]:
    """Synthesize domain-aware concrete insights from metrics & core_analysis when < 4 items."""
    out: List[Dict[str, str]] = []
    metrics = payload.get("metrics")
    if not isinstance(metrics, list):
        metrics = []
    ca = payload.get("core_analysis")
    if not isinstance(ca, Mapping):
        ca = {}
    existing_blob = " ".join(f"{x['topic']} {x['evidence']}" for x in existing)
    metric_values = {
        str(metric.get("label") or "").strip(): metric.get("value")
        for metric in metrics if isinstance(metric, Mapping)
    }

    def _read_count(label: str) -> Optional[int]:
        # An unavailable bucket changes the denominator. Only explicit counts are comparable.
        value = metric_values.get(label)
        match = re.fullmatch(r"([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)\s*条?", str(value).strip())
        return int(match.group(1).replace(",", "")) if match else None

    # 1. News sentiment structure
    if "正面舆情" not in existing_blob:
        pos_n, neg_n, neu_n = (_read_count(label) for label in ("正面舆情", "负面舆情", "中性舆情"))
        if pos_n is not None and neg_n is not None and neu_n is not None:
            tot = pos_n + neg_n + neu_n
            if tot > 0:
                neg_pct = neg_n / tot * 100.0
                pos_pct = pos_n / tot * 100.0
                ev = _ensure_period(
                    f"公开舆情总量统计显示，正面舆情 {pos_n} 条（约占 {pos_pct:.1f}%）、负面舆情 {neg_n} 条（约占 {neg_pct:.1f}%）、中性舆情 {neu_n} 条，合计有效舆情 {tot} 条"
                )
                if neg_pct >= 28:
                    conc = _ensure_period(
                        "负面报道占比较高，优先合并同一事件的转载，再核实涉及的主体、事实和处置进展"
                    )
                    tone, tag = "risk", "舆情承压"
                elif neg_pct >= 12:
                    conc = _ensure_period(
                        "核查争议时，按事件归并负面报道，并对照企业公告和处理进展"
                    )
                    tone, tag = "warn", "局部争议"
                else:
                    conc = _ensure_period(
                        "样本以正面和中性报道为主。仍应逐项核对负面报道中影响合作的事项"
                    )
                    tone, tag = "positive", "声誉稳健"
                out.append({"topic": "舆论声量规模与正负情感结构", "tag": tag, "tone": tone, "evidence": ev, "conclusion": conc})

    # 2. News related co-occurring entities
    rel_ents = ca.get("related_enterprises")
    if isinstance(rel_ents, list) and rel_ents and "共现" not in existing_blob:
        names = [
            f"「{x.get('name') or x.get('enterprise')}」({x.get('count') or x.get('freq')}次)"
            for x in rel_ents[:4]
            if isinstance(x, Mapping) and (x.get("name") or x.get("enterprise"))
        ]
        if names:
            ev = _ensure_period(f"舆情共现关联实体统计识别出 {len(rel_ents)} 家高频关联方，居前主体包括 {'、'.join(names)}")
            conc = _ensure_period(
                "同篇报道只能说明企业被同时提及。核实合作关系时，应查对双方的合同公告或项目记录"
            )
            out.append({"topic": "同篇报道提及的企业", "tag": "关联待核", "tone": "warn", "evidence": ev, "conclusion": conc})

    # 3. Supply / Customs / Exhibition structured distributions
    for dist_key, topic_lbl, item_unit, thesis_text in (
        (
            "buyer_country_dist",
            "海外买家地区分布",
            "家",
            "按地区筛选买家后，核对产品认证、采购记录和到货条件",
        ),
        (
            "industry_dist",
            "下游应用行业分布",
            "项",
            "优先核实所列行业的具体应用工况、技术规格与采购认证要求",
        ),
    ):
        arr = ca.get(dist_key)
        if isinstance(arr, list) and len(arr) >= 2 and topic_lbl[:4] not in existing_blob:
            top3 = [
                f"「{x.get('name') or x.get('country') or x.get('industry') or x.get('label')}」({x.get('count') or x.get('value')}{item_unit})"
                for x in arr[:3]
                if isinstance(x, Mapping) and (x.get("name") or x.get("country") or x.get("industry") or x.get("label"))
            ]
            if top3:
                ev = _ensure_period(f"细分分布统计覆盖 {len(arr)} 个维度类别，位居前列的是 {'、'.join(top3)}")
                out.append({"topic": topic_lbl, "tag": "样本分布", "tone": "opportunity", "evidence": ev, "conclusion": _ensure_period(thesis_text)})

    return out


def _is_valid_insight(item: Mapping[str, Any]) -> bool:
    ev = _clean_text(item.get("evidence"))
    conc = _clean_text(item.get("conclusion"))
    if len(ev) < 16 or len(conc) < 16:
        return False
    if not _has_concrete_anchor(ev):
        return False
    if _GENERIC_FLUFF_RE.match(conc):
        return False
    if _bigram_overlap(ev, conc) >= 0.62:
        return False
    if ev.rstrip("。") in conc or conc.rstrip("。") in ev:
        return False
    if _FORBIDDEN_TECH_RE.search(ev) or _FORBIDDEN_TECH_RE.search(conc):
        return False
    return True


_CO_LEAD_STRIP_RE = re.compile(
    r"^(?:综合来看|总体而言|总体来看|由此可见|由此判断|可以看出|可以分析出|可以判断|可以得出)[，,：:]?\s*"
)


def _compose_one_sentence(evidence: str, conclusion: str, _idx_zero: int, *, topic: str = "") -> str:
    """Write the observed fact and its interpretation as one readable paragraph."""
    ev = evidence.strip("。；;，,：: ")
    co = _CO_LEAD_STRIP_RE.sub("", conclusion.strip("。；;，,：: "))
    co = re.sub(r"^实务推进(?:前须|上应)", "推进前应", co)
    if ev and co.startswith(("表明", "说明", "反映出", "意味着", "属于", "呈现")):
        return f"{ev}，{co}。"
    return "".join(_ensure_period(part) for part in (ev, co) if part)


# Single-pass semantic highlight tokenizer (ZERO nested spans!)
_TOKEN_RE = re.compile(
    r"(?P<logic>(?:^|[，,；;])(?:基于|根据|依据|结合|对照|综合|可以看出|可以分析出|可以判断|由此可见|反映出|说明|可以得出))"
    r"|(?P<risk>高风险关注|高风险|高危|刚性红线|合规红线|风险红线|信用红线|红线|一票否决|即时威胁|直接威胁|实质性司法|失信被执行人|限制高消费|实锤共振|断证|过期未见续证|已过期|驳回风险极高|舆情承压|坏账隐患|净流出|空置|违约|严控|短板差距|量化短板|承压|撤销/无效宣告|驳回复审|司法暴露|人工核验门禁|不能评价为健康扩张|不能相除推算)"
    r"|(?P<pos>绿灯通过|风控洁净|风险已实质出清|风险出清|实质出清|零新增|零失信|洁净通过|双重领先|双领先|双强|显著领先|明显占优|占优|占比最高|高客单大单占比最高|高度匹配|核心优势|显著相对优势|高适配|全类防御|合规稳健|低位可控|稳健|洁净|三轨共振|不误杀|客群纯度高|主力\s*OEM/ODM\s*候选)"
    r"|(?P<opp>前置拟建|黄金窗口|核心阵地|正面竞争核心阵地|差异化|主战场|马太效应|放量扩张|增长动能|高胜率切入|核心切入|二供入库|突破口|冲刺|倒计时|排雷|优先攻坚|精准分层|增量空间|核心抓手|高壁垒切入|双轨同步布局|重点跟进|主力方向|窗口期|产业链协同|增量项目线索|两极分化|联动推进)"
    r"|(?P<num>(?:约\s*)?[+\-]?\d[\d,]*(?:\.\d+)?\s*(?:%|％|亿元|万元|元|次|条|家|件|项|个|省|城|区县|年|天|月|类|组|倍|分|岗|张|笔|处|场)|(?<=[聘资庭高请权量额数目])\s*\d[\d,]*(?:\.\d+)?|\d{4}-\d{2}-\d{2}|近\s*12\s*个月|12\s*个月前|45/45\s*类|ISO\d+|CR3)"
    r"|(?P<ent>「[^」]{2,28}」)"
)


def tokenize_insight_sentence(sentence: str) -> List[Tuple[str, str]]:
    """Split an insight paragraph into non-overlapping (kind, text) segments for HTML/Word/PPTX/MD highlighting."""
    tokens: List[Tuple[str, str]] = []
    pos = 0
    for m in _TOKEN_RE.finditer(sentence):
        if m.start() > pos:
            tokens.append(("plain", sentence[pos : m.start()]))
        kind = m.lastgroup or "plain"
        txt = m.group(0)
        if kind == "logic" and txt[0] in "，,；;":
            tokens.append(("plain", txt[0]))
            tokens.append(("logic", txt[1:]))
        else:
            tokens.append((kind, txt))
        pos = m.end()
    if pos < len(sentence):
        tokens.append(("plain", sentence[pos:]))
    return tokens


def highlight_insight_sentence_html(sentence: str) -> str:
    """Render an insight paragraph with rich, non-overlapping semantic color highlights in HTML."""
    cls_map = {
        "logic": "hl-logic",
        "risk": "hl-risk",
        "pos": "hl-pos",
        "opp": "hl-opp",
        "num": "hl-num",
        "ent": "hl-ent",
    }
    parts: List[str] = []
    for kind, txt in tokenize_insight_sentence(sentence):
        esc = _html.escape(txt, quote=True)
        cls = cls_map.get(kind)
        if cls:
            parts.append(f'<span class="{cls}">{esc}</span>')
        else:
            parts.append(esc)
    return "".join(parts)


def highlight_insight_sentence_md(sentence: str) -> str:
    """Render an insight paragraph with clean bold emphasis on logic cues, metrics, and key verdicts for Markdown."""
    parts: List[str] = []
    for kind, txt in tokenize_insight_sentence(sentence):
        if kind in ("logic", "risk", "pos", "opp", "num"):
            parts.append(f"**{txt}**")
        else:
            parts.append(txt)
    return "".join(parts)


def build_data_insights(
    payload: Mapping[str, Any],
    *,
    min_items: int = 3,
    max_items: int = 6,
) -> List[Dict[str, str]]:
    """Build up to max_items distinct evidence-first insights supported by the payload."""
    if not isinstance(payload, Mapping):
        return []

    final_items: List[Dict[str, str]] = []
    cand: Optional[Dict[str, str]]

    def _add_if_unique(cand: Optional[Dict[str, str]]) -> None:
        if not cand or len(final_items) >= max_items:
            return
        if not _is_valid_insight(cand):
            return
        for ex in final_items:
            if _bigram_overlap(cand["evidence"], ex["evidence"]) > 0.62:
                return
            if _bigram_overlap(cand["conclusion"], ex["conclusion"]) > 0.65:
                return
            if cand["topic"] == ex["topic"] and _bigram_overlap(cand["evidence"], ex["evidence"]) > 0.42:
                return
        final_items.append(cand)

    # Priority 0: Explicit host-AI override `data_insights` (only when tagged ai_override or explicit user override)
    raw_di = payload.get("data_insights")
    is_ai_di = bool(
        payload.get("data_insights_source") == "ai_override"
        or (isinstance(payload.get("data_source"), Mapping) and payload["data_source"].get("ai_insights_applied"))
    )
    if is_ai_di and isinstance(raw_di, list) and raw_di:
        for row in raw_di:
            if not isinstance(row, Mapping):
                continue
            ev = _ensure_period(_clean_text(row.get("evidence")))
            conc = _ensure_period(_clean_text(row.get("conclusion")))
            topic = _clean_text(row.get("topic") or row.get("title") or "核心数据洞察")
            tone, tag = _infer_tone_and_tag(topic, ev, conc, str(row.get("tag") or ""))
            _add_if_unique({"topic": topic, "tag": tag, "tone": row.get("tone") or tone, "evidence": ev, "conclusion": conc})

    # These pairs have already been checked against structured source fields.
    for row in payload.get("decision_evidence") or ():
        if len(final_items) >= max_items:
            break
        if isinstance(row, Mapping) and all(row.get(k) for k in ("topic", "evidence", "conclusion")):
            final_items.append(dict(row))

    # Priority 1: Bidding-skill deep domain extractor (when bidding_opportunities present and insights empty)
    if len(final_items) < max_items and not (payload.get("insights") or []):
        for cand in _extract_bidding_domain_insights(payload):
            _add_if_unique(cand)

    # Priority 2A: `payload["executive_highlights"]` (structured dicts with tag/title/body)
    eh_list = payload.get("executive_highlights")
    if isinstance(eh_list, list) and eh_list and len(final_items) < max_items:
        for row in eh_list:
            if isinstance(row, Mapping):
                cand = _disentangle_item(
                    str(row.get("title") or row.get("feature") or row.get("tag") or ""),
                    str(row.get("evidence") or ""),
                    str(row.get("body") or row.get("detail") or row.get("interpretation") or ""),
                    raw_tag=str(row.get("tag") or ""),
                )
                _add_if_unique(cand)

    # Priority 2B: `payload["insights"]` (universal V2 schema: feature / evidence / interpretation)
    ins_list = payload.get("insights")
    if isinstance(ins_list, list) and ins_list and len(final_items) < max_items:
        for row in ins_list:
            if isinstance(row, Mapping):
                cand = _disentangle_item(
                    str(row.get("feature") or row.get("title") or ""),
                    str(row.get("evidence") or ""),
                    str(row.get("interpretation") or row.get("detail") or row.get("conclusion") or ""),
                    raw_tag=str(row.get("tag") or ""),
                )
                _add_if_unique(cand)

    # Priority 3: Risk Dual-Track insight
    if len(final_items) < max_items:
        has_rdt_already = any(
            (
                "时效" in x["topic"]
                or "双轨" in x["topic"]
                or "近12月" in x["evidence"]
                or "近 12 个月" in x["evidence"]
                or "12个月窗口切分" in x["evidence"]
                or "12 个月窗口切分" in x["evidence"]
            )
            and ("历史" in x["evidence"] or "历史" in x["conclusion"])
            for x in final_items
        )
        if not has_rdt_already:
            _add_if_unique(_extract_risk_dual_track_insight(payload))

    # Priority 4: Add related domain evidence when available. A small result set is valid.
    enrichment_limit = min(max_items, max(min_items, 4))
    if len(final_items) < enrichment_limit:
        for cand in _extract_metrics_enrichment(payload, final_items):
            _add_if_unique(cand)
            if len(final_items) >= enrichment_limit:
                break

    for i, it in enumerate(final_items, 1):
        it["index"] = f"{i:02d}"
        tag = str(it.get("tag") or "核查重点")
        it["tag"] = _TAG_ALIASES.get(tag, tag)
        it["sentence"] = _compose_one_sentence(it["evidence"], it["conclusion"], i - 1, topic=it.get("topic", ""))

    if final_items and (scope_note := insights_scope_note(payload)):
        final_items[0]["scope_note"] = scope_note
    return final_items


_INSIGHTS_PANEL_CSS = """
/* === Institutional Data Insights Panel (Evidence and interpretation with semantic highlights) === */
.v2-insights-panel{max-width:1280px;margin:14px auto 12px;padding:16px 20px 15px;background:var(--card,#ffffff);border:1px solid var(--border,#dbe5f0);border-top:3px solid #0f3a6e;border-radius:12px;box-shadow:0 4px 16px rgba(15,58,110,.06);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;}
body.theme-dark .v2-insights-panel,body.dark .v2-insights-panel{background:#111c2d;border-color:#24344d;border-top-color:#38bdf8;box-shadow:0 4px 18px rgba(0,0,0,.28);}
.v2-ins-head{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap;padding-bottom:10px;margin-bottom:10px;border-bottom:1px solid var(--border,#e2e8f0);}
body.theme-dark .v2-ins-head,body.dark .v2-ins-head{border-bottom-color:#24344d;}
.v2-ins-head-left{display:flex;flex-direction:column;gap:3px;}
.v2-ins-kicker{display:inline-flex;align-items:center;gap:6px;font-size:10.5px;font-weight:800;letter-spacing:.8px;text-transform:uppercase;color:#b45309;}
body.theme-dark .v2-ins-kicker,body.dark .v2-ins-kicker{color:#fbbf24;}
.v2-ins-title{margin:0;font-size:17px;font-weight:800;color:#0f2744;letter-spacing:-.2px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
body.theme-dark .v2-ins-title,body.dark .v2-ins-title{color:#f1f5f9;}
.v2-ins-sub{margin:0;font-size:12px;color:#64748b;line-height:1.45;}
body.theme-dark .v2-ins-sub,body.dark .v2-ins-sub{color:#94a3b8;}
.v2-ins-badge{display:inline-flex;align-items:center;padding:3px 10px;border-radius:999px;background:#eef4fb;color:#0f3a6e;border:1px solid #cbd9ec;font-size:11.5px;font-weight:700;white-space:nowrap;}
body.theme-dark .v2-ins-badge,body.dark .v2-ins-badge{background:#172a45;color:#93c5fd;border-color:#29466e;}
.v2-ins-list{display:flex;flex-direction:column;gap:8px;}
.v2-ins-item{display:grid;grid-template-columns:30px 1fr;gap:10px;align-items:start;padding:10px 13px;border-radius:9px;background:#f8fafc;border:1px solid #e2e8f0;border-left:3.5px solid #0f3a6e;}
body.theme-dark .v2-ins-item,body.dark .v2-ins-item{background:#132033;border-color:#24344d;border-left-color:#38bdf8;}
.v2-ins-item.tone-positive{border-left-color:#059669;}
.v2-ins-item.tone-risk{border-left-color:#dc2626;background:#fff8f8;}
body.theme-dark .v2-ins-item.tone-risk,body.dark .v2-ins-item.tone-risk{background:#23141c;border-left-color:#f87171;}
.v2-ins-item.tone-warn{border-left-color:#d97706;background:#fffdf5;}
body.theme-dark .v2-ins-item.tone-warn,body.dark .v2-ins-item.tone-warn{background:#211c12;border-left-color:#fbbf24;}
.v2-ins-item.tone-opportunity{border-left-color:#0284c7;}
.v2-ins-num{display:inline-flex;align-items:center;justify-content:center;width:26px;height:22px;margin-top:2px;border-radius:6px;background:#0f3a6e;color:#ffffff;font-size:11px;font-weight:800;font-variant-numeric:tabular-nums;}
.v2-ins-item.tone-risk .v2-ins-num{background:#b91c1c;}
.v2-ins-item.tone-warn .v2-ins-num{background:#b45309;}
.v2-ins-item.tone-positive .v2-ins-num{background:#047857;}
.v2-ins-item.tone-opportunity .v2-ins-num{background:#0369a1;}
.v2-ins-body{display:flex;flex-direction:column;gap:4px;}
.v2-ins-meta{display:flex;align-items:center;gap:7px;flex-wrap:wrap;}
.v2-ins-topic{font-size:12.5px;font-weight:800;color:#0f2744;line-height:1.3;}
body.theme-dark .v2-ins-topic,body.dark .v2-ins-topic{color:#e2e8f0;}
.v2-ins-tag{font-size:10px;font-weight:700;padding:1px 7px;border-radius:4px;background:#e2e8f0;color:#334155;}
.v2-ins-item.tone-positive .v2-ins-tag{background:#dcfce7;color:#166534;}
.v2-ins-item.tone-risk .v2-ins-tag{background:#fee2e2;color:#991b1b;}
.v2-ins-item.tone-warn .v2-ins-tag{background:#fef3c7;color:#92400e;}
.v2-ins-item.tone-opportunity .v2-ins-tag{background:#e0f2fe;color:#075985;}
body.theme-dark .v2-ins-tag,body.dark .v2-ins-tag{background:#1e293b;color:#cbd5e1;}
.v2-ins-sent{margin:0;font-size:13px;line-height:1.72;color:#1e293b;font-weight:400;}
body.theme-dark .v2-ins-sent,body.dark .v2-ins-sent{color:#e2e8f0;}
.v2-ins-sent .hl-logic{color:#0f3a6e;font-weight:800;}
body.theme-dark .v2-ins-sent .hl-logic,body.dark .v2-ins-sent .hl-logic{color:#7dd3fc;}
.v2-ins-sent .hl-num{color:#1d4ed8;background:#eff6ff;padding:0 4px;border-radius:3px;font-weight:700;font-variant-numeric:tabular-nums;}
body.theme-dark .v2-ins-sent .hl-num,body.dark .v2-ins-sent .hl-num{color:#93c5fd;background:rgba(59,130,246,.18);}
.v2-ins-sent .hl-ent{color:#312e81;font-weight:700;}
body.theme-dark .v2-ins-sent .hl-ent,body.dark .v2-ins-sent .hl-ent{color:#c7d2fe;}
.v2-ins-sent .hl-pos{color:#065f46;background:#d1fae5;padding:0 4px;border-radius:3px;font-weight:700;}
body.theme-dark .v2-ins-sent .hl-pos,body.dark .v2-ins-sent .hl-pos{color:#6ee7b7;background:rgba(16,185,129,.2);}
.v2-ins-sent .hl-risk{color:#b91c1c;background:#fee2e2;padding:0 4px;border-radius:3px;font-weight:700;}
body.theme-dark .v2-ins-sent .hl-risk,body.dark .v2-ins-sent .hl-risk{color:#fca5a5;background:rgba(239,68,68,.22);}
.v2-ins-sent .hl-opp{color:#075985;background:#e0f2fe;padding:0 4px;border-radius:3px;font-weight:700;}
body.theme-dark .v2-ins-sent .hl-opp,body.dark .v2-ins-sent .hl-opp{color:#7dd3fc;background:rgba(14,165,233,.2);}
@media print {
  .v2-insights-panel{max-width:none;margin:8px 0 10px;padding:11px 14px;box-shadow:none !important;border:1px solid #cbd5e1 !important;border-top:2.5px solid #0f3a6e !important;}
  .v2-ins-item{padding:7px 10px;gap:8px;break-inside:avoid;page-break-inside:avoid;}
  .v2-ins-title{font-size:14px;}
  .v2-ins-topic{font-size:11px;}
  .v2-ins-sent{font-size:10.5px;line-height:1.58;}
}
"""


def insights_scope_note(payload: Mapping[str, Any]) -> str:
    source = payload.get("data_source")
    quality = source.get("quality_report") if isinstance(source, Mapping) else None
    note = quality.get("scope_note") if isinstance(quality, Mapping) else None
    return note.strip() if isinstance(note, str) else ""


def render_data_insights_html(items: Sequence[Mapping[str, Any]], *, scope_note: str = "") -> str:
    valid = [x for x in items if isinstance(x, Mapping) and (x.get("sentence") or (x.get("evidence") and x.get("conclusion")))]
    if not valid:
        scope_html = f'<p class="v2-ins-sub">{_html.escape(scope_note)}</p>' if scope_note else ""
        return (
            '<section class="v2-insights-panel" id="v2-data-insights">'
            '<div class="v2-ins-head"><div class="v2-ins-head-left">'
            '<h2 class="v2-ins-title">数据洞察</h2>'
            f'<p class="v2-ins-sub">{INSIGHTS_INSUFFICIENT_NOTICE}</p>'
            f'{scope_html}</div></div></section>'
        )
    cards = []
    for i, it in enumerate(valid, 1):
        idx = _html.escape(str(it.get("index") or f"{i:02d}"))
        topic = _html.escape(str(it.get("topic") or "核心数据洞察"))
        tag = _html.escape(str(it.get("tag") or "核心洞察"))
        tone = str(it.get("tone") or "info")
        if tone not in ("positive", "risk", "warn", "opportunity", "info"):
            tone = "info"
        sent = str(it.get("sentence") or "").strip()
        if not sent:
            sent = _compose_one_sentence(str(it.get("evidence") or ""), str(it.get("conclusion") or ""), i - 1, topic=str(it.get("topic") or ""))
        sent_html = highlight_insight_sentence_html(sent)
        cards.append(
            f'<div class="v2-ins-item tone-{tone}">'
            f'<span class="v2-ins-num">{idx}</span>'
            f'<div class="v2-ins-body">'
            f'<div class="v2-ins-meta"><span class="v2-ins-topic">{topic}</span><span class="v2-ins-tag">{tag}</span></div>'
            f'<p class="v2-ins-sent">{sent_html}</p>'
            f'</div>'
            f'</div>'
        )
    return (
        '<section class="v2-insights-panel" id="v2-data-insights">'
        '<div class="v2-ins-head">'
        '<div class="v2-ins-head-left">'
        '<h2 class="v2-ins-title">数据洞察</h2>'
        f'<p class="v2-ins-sub">{_html.escape(str(valid[0].get("scope_note") or "按本次公开记录和已核实的业务指标解读。"))}</p>'
        '</div>'
        '</div>'
        f'<div class="v2-ins-list">{"".join(cards)}</div>'
        '</section>'
    )


def render_data_insights_md(items: Sequence[Mapping[str, Any]]) -> str:
    valid = [x for x in items if isinstance(x, Mapping) and (x.get("sentence") or (x.get("evidence") and x.get("conclusion")))]
    if not valid:
        return ""
    lines = [
        "## 数据洞察",
        "",
    ]
    for i, it in enumerate(valid, 1):
        idx = str(it.get("index") or f"{i:02d}")
        topic = str(it.get("topic") or "核心数据洞察").strip()
        tag = str(it.get("tag") or "核心洞察").strip()
        sent = str(it.get("sentence") or "").strip()
        if not sent:
            sent = _compose_one_sentence(str(it.get("evidence") or ""), str(it.get("conclusion") or ""), i - 1, topic=topic)
        lines.append(f"{i}. **{idx}｜{topic}**（{tag}）：{highlight_insight_sentence_md(sent)}")
    lines.append("")
    return "\n".join(lines)


def get_insights_panel_css() -> str:
    return _INSIGHTS_PANEL_CSS
