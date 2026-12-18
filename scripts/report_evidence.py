"""Compute coverage and follow-up from the same snapshot used by the report."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import Path
import re
import runpy


def _count(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.strip().isdecimal():
        return int(value)
    return None


def _present(value):
    if isinstance(value, str):
        return value.strip().lower() not in {"", "-", "—", "未知", "未披露", "未提供", "暂无", "null", "none", "n/a"}
    if isinstance(value, (tuple, list, dict)):
        return bool(value)
    return value is not None


def _rows(value):
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _pct(n, total):
    return round(100 * n / total, 2) if total else None


def _detail(name, meta):
    # The transport count can include a rejected repeat or a page with a changed total.
    fetched = _count(meta.get("rows_scanned", meta.get("rows_fetched", meta.get("fetched"))))
    total = _count(meta.get("upstream_total", meta.get("total")))
    latest = _count(meta.get("latest_total"))
    stop = str(meta.get("stop_reason") or "")
    pct = None
    if (meta.get("repeated_from_page") is not None or "repeat" in stop or "duplicate" in stop
            or "drift" in stop or stop == "total_changed" or (latest is not None and latest != total)):
        status = "unstable"
    elif (fetched == 0 and total is None and latest is None and stop == "confirmed_empty"
          and meta.get("query_empty") is True and meta.get("pages_succeeded") == 1):
        status = "confirmed_empty"
    elif total is None or fetched is None:
        status = "unknown"
    elif fetched > total or (fetched == total and meta.get("source_exhausted") is False):
        status = "inconsistent"
    elif total == 0:
        status = "empty"
    else:
        status = "partial" if fetched < total else "complete"
        pct = _pct(fetched, total)
    return dict(scope=str(name), fetched=fetched, total=total, pct=pct, status=status)


def _fields(data):
    rows = _rows(data.get("representative_records"))
    if not rows:
        core = data.get("core_analysis") or {}
        rows = _rows(core.get("info_records"))
    if rows:
        keys = sorted({k for row in rows for k in row if not str(k).startswith("_")})
        filled = sum(_present(row.get(k)) for row in rows for k in keys)
        basis, slots = "代表记录", len(rows) * len(keys)
    else:
        items = [r for r in _rows(data.get("metrics")) if r.get("label")]
        basis, slots = "摘要指标", len(items)
        filled = sum(_present(r.get("value")) for r in items)
    return dict(basis=basis, filled=filled, slots=slots, pct=_pct(filled, slots))


def _scope_label(name):
    # Never expose implementation names or unbounded search strings in a business subtitle.
    if len(name) > 18 or re.search(r"mcp|skill|[<>/_]|--|https?:", name, re.I):
        return "该项"
    return name


def _scope_note(q):
    chunks = []
    if _count(q.get("populated_sections")) is not None and _count(q.get("total_sections")):
        chunks.append(f"章节覆盖 {q['populated_sections']}/{q['total_sections']}")
    details = q["detail_coverage"]
    partial = [x for x in details if x["status"] == "partial"]
    unknown = [x for x in details if x["status"] == "unknown"]
    confirmed_empty = sum(x["status"] == "confirmed_empty" for x in details)
    unstable = [x for x in details if x["status"] in {"inconsistent", "unstable"}]
    # Do not pool overlapping scopes or mix ordered records and distinct entities.
    if partial:
        shown = partial[:3] if len(partial) <= 3 else sorted(partial, key=lambda x:x["pct"])[:1]
        examples = "、".join(f"{_scope_label(x['scope'])} {x['fetched']:,}/{x['total']:,}" for x in shown)
        label = "明细采集" if len(shown) == len(partial) else f"{len(partial)} 项明细部分采集，例"
        chunks.append(f"{label} {examples}，按样本解读")
    elif details and not (unknown or unstable):
        n = sum(x["status"] == "complete" for x in details)
        if n:
            chunks.append(f"{n} 项明细采集量与披露总量一致")
        if len(details) > n + confirmed_empty:
            chunks.append(f"{len(details)-n-confirmed_empty} 项明细为零")
    if confirmed_empty:
        chunks.append(f"{confirmed_empty} 项明细已确认查无记录")
    elif not details:
        chunks.append("未记录可比的明细采集量")
    if unknown:
        missing = sum(x["total"] is None for x in unknown)
        if missing:
            chunks.append(f"{missing} 项明细总量未知")
        if len(unknown) > missing:
            chunks.append(f"{len(unknown)-missing} 项未记录采集量")
    if unstable:
        chunks.append(f"{len(unstable)} 项明细数量待核")
    f = q["field_completeness"]
    if f["slots"]:
        chunks.append(f"{f['basis']}字段完整率约 {f['pct']:g}%（{f['filled']:,}/{f['slots']:,}）")
    return " · ".join(chunks)


def _finding(topic, evidence, conclusion):
    evidence = evidence.strip("。 ，")
    conclusion = conclusion.strip("。 ，")
    return {"topic": topic, "evidence": evidence, "conclusion": conclusion,
            "tag": "核查重点", "tone": "info",
            "sentence": f"{evidence}。{conclusion}。"}


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _bid_cycle(core):
    grouped = defaultdict(lambda: (set(), set()))
    dated = 0
    stages = {"招标/采购公告": 0, "中标/成交结果": 1}
    for item in _rows(core.get("raw_bidding_items")):
        stage = stages.get(item.get("_notice_stage"))
        day = _day(item.get("publishDate") or item.get("biddingPublishTime"))
        if not day or stage is None:
            continue
        dated += 1
        # The hygiene key may be a truncated title with the lot removed.
        # Require both identifiers independently of that deduplication key.
        project = item.get("biddingProjectID")
        lot = next((item[k] for k in ("lotNo", "lotId", "packageNo", "sectionNo")
                    if _present(item.get(k))), None)
        if _present(project) and len(str(project).strip()) >= 5 and lot is not None:
            grouped[(str(project).strip(), str(lot).strip())][stage].add(day)
    gaps = []
    for starts, ends in grouped.values():
        if len(starts) != 1 or not ends:
            continue
        diff = (min(ends) - min(starts)).days
        if diff >= 0:
            gaps.append(diff)
    if gaps:
        window = f"{min(gaps)} 至 {max(gaps)} 天" if len(set(gaps)) > 1 else f"{gaps[0]} 天"
        return _finding("采购周期核查", f"样本中 {len(gaps)} 组项目编号和标包相同的公告，采购公告至首份结果公告相隔 {window}",
                        "这些项目存在可追踪的公告时间线，安排跟进前应逐项确认标包编号和投标截止日")
    if dated:
        return _finding("采购周期核查", f"样本中 {dated} 条带日期的采购或结果公告",
                        "现有记录缺少可直接配对的起止日期，排期前应按项目编号补齐同一标包的公告及结果")


def _hiring(core):
    pulse = core.get("operating_pulse") or {}
    positions = _rows(core.get("job_records")) or _rows(pulse.get("positions"))
    dates = [day for row in positions if (day := _day(row.get("发布日期") or row.get("published_date")))]
    if dates:
        cutoff = max(dates)
        recent = sum((cutoff - day).days < 30 for day in dates)
        return _finding("招聘是否对应扩员", f"以样本最新发布日期 {cutoff} 为截止日，{len(dates)} 条有日期的职位中近 30 天发布 {recent} 条",
                        "这里衡量的是发布活动，需按城市和岗位剔除重复发布，再与同期入职及离职人数核实净增员")
    peers = _rows((core.get("peer_compare") or {}).get("peers"))
    matched = [(p.get("short_name"), _count(p.get("parsed_salary_count")), _count(p.get("sample_count"))) for p in peers]
    if len(matched) > 1 and all(_present(k) and n is not None and m and n <= m for k,n,m in matched):
        amounts = "、".join(f"{k} {n}/{m}" for k,n,m in matched[:4])
        return _finding("薪酬对标范围", f"各企业薪酬可解析岗位数与岗位样本数的对照，{amounts}",
                        "薪酬排序只反映披露岗位，复核扩招方向时需比较同城、同职类近两期新增职位")


def _special(domain, core):
    if domain == "bidding":
        return _bid_cycle(core)
    if domain == "recruitment":
        return _hiring(core)
    if domain == "patent":
        rows = [r for r in _rows(core.get("ipc_dist")) if r.get("ipc") and _count(r.get("count"))]
        if rows:
            top = max(rows, key=lambda r:int(r["count"]))
            return _finding("技术路线与权利边界", f"样本中分类号 {top['ipc']} 出现 {top['count']} 次",
                            "该分类值得优先检索，同一专利可涉及多个分类，应按专利族去重并核对在权独立权利要求")
    if domain == "supply":
        rows = [r for r in _rows(core.get("region_dist")) if _present(r.get("城市")) and _count(r.get("企业数"))]
        if len(rows) >= 2:
            top, alt = sorted(rows, key=lambda r:-int(r["企业数"]))[:2]
            return _finding("下游客户地域分布", f"已披露城市中{top['城市']}有 {top['企业数']} 家下游企业，{alt['城市']}有 {alt['企业数']} 家",
                            "两地均有可核实的买家，先按应用产品交叉去重，再比较不同区域的获客机会")


def _summary_copy(text):
    if not isinstance(text, str):
        return text
    text = text.replace("【P0红线｜", "【优先核查｜").replace("[P0红线]", "[优先核查]")
    text = re.sub(r"^【(优先核查|核心发现|高关注|中关注|提示参考)｜[高中低]置信[(（]([^()（）】]+)[)）]】",
                  r"【\1｜\2】", text)
    return re.sub(r"（[高中低]置信[(（]([^()（）]+)[)）]）", r"（\1）", text)


def enrich_report(data, domain):
    """Update derived metadata only. An offline snapshot has no implied billable-call count."""
    source = data.setdefault("data_source", {})
    if not isinstance(source, dict):
        raise ValueError("数据来源必须为结构化对象")
    quality = source.get("quality_report")
    if not isinstance(quality, dict):
        quality = source["quality_report"] = {}
    raw = source.get("pagination") or {}
    quality["section_coverage_pct"] = quality.get("coverage_pct")
    quality["detail_coverage"] = [_detail(k, v) for k,v in raw.items() if isinstance(v, dict)] if isinstance(raw, dict) else []
    quality["field_completeness"] = _fields(data)
    quality["scope_note"] = _scope_note(quality)
    if isinstance(raw, dict) and any(isinstance(v, dict) and v.get("page_strata") for v in raw.values()):
        quality["scope_note"] += " · 部分明细按结果位置分层取样，各层条数按首次披露总量计算"
    if not source.get("call_usage"):
        source["call_usage"] = {"scope":"not_recorded", "executed_requests":None, "reused_requests":None}
    if source.get("dry_run"):
        data.pop("decision_evidence", None)
        return
    # Limit legacy label changes to derived text. Leave source records and rating codes intact.
    if isinstance(data.get("executive_summary"), list):
        data["executive_summary"] = [_summary_copy(line) for line in data["executive_summary"]]
    for item in _rows(data.get("insights")):
        for field in ("feature", "evidence", "interpretation"):
            if isinstance(item.get(field), str):
                item[field] = _summary_copy(item[field])
    data["decision_evidence"] = _decisions(data, domain)


def _decisions(data, domain):
    if domain in {"competitive-analysis","full-profile","business-opportunity","due-diligence","supplier-evaluation"}:
        find = runpy.run_path(str(Path(__file__).with_name("fusion_evidence.py")))["fusion_findings"]
        findings = []
        for i, line in enumerate(find(data)[:2]):
            evidence, _, action = line.strip("。").partition("。")
            if not action:
                evidence, _, action = evidence.rpartition("，")
            if evidence and action:
                findings.append(_finding(("交叉核验", "补充核查")[i], evidence, action))
        return findings
    special = _special(domain, data.get("core_analysis") or {})
    if special:
        return [special]
    values = {r.get("label"):str(r["value"]).strip() for r in _rows(data.get("metrics"))
              if isinstance(r.get("label"), str) and _present(r.get("value"))}
    if domain in {"estore", "store"}:
        suffix = "全球网店(内/外)" if domain == "estore" else " 门店数"
        counts = [(k, v) for k, v in values.items() if k.endswith(suffix) and k != suffix]
        if len(counts) >= 2:
            evidence = "、".join(f"{k} {v}" for k, v in counts[:3])
            action = ("网店数反映布局广度，应先核对各平台的在营状态和经营主体，再比较同款商品销量"
                      if domain == "estore" else "品牌网点数反映布点规模，应按同一城市匹配营业店址，再核实商圈重合与新开店进度")
            return [_finding("渠道规模对照", evidence, action)]
    for first, second, topic, observation, action in RULES.get(domain, ()):
        first_keys = (first, *METRIC_ALIASES.get(first, ()))
        second_keys = (second, *METRIC_ALIASES.get(second, ()))
        first_value = next((values[key] for key in first_keys if key in values), None)
        second_value = next((values[key] for key in second_keys if key in values), None)
        if first_value is None or second_value is None:
            continue
        if any(len(value) > 80 or re.search(r"mcp|skill|https?://|[<>]", value, re.I)
               for value in (first_value, second_value)):
            continue
        if first == "红黄绿准入分布":
            first_value = re.sub(r"绿\s*(?=\d)", "常规准入 ", first_value)
            first_value = re.sub(r"黄\s*(?=\d)", "补充核验 ", first_value)
            first_value = re.sub(r"红\s*(?=\d)", "暂缓准入 ", first_value)
        # Retain the displayed values verbatim, adding a unit only to bare counts.
        for placeholder, value in (("{a}", first_value), ("{b}", second_value)):
            if not re.fullmatch(r"[\d,]+(?:\.\d+)?", value):
                observation = re.sub(re.escape(placeholder) + r" [个处栋份家场条项件篇]", placeholder, observation)
        return [_finding(topic, observation.format(a=first_value, b=second_value), action)]
    return []


# Accept labels from saved reports and from current collectors.
METRIC_ALIASES = {
    "国家+省级高阶立项领跑": ("国家级和省级立项合计最多的企业",),
    "30天内冲刺窗口": ("30 天内申报截止",),
    "初筛高适配项目": ("初筛较为匹配的项目",),

    "近3月外贸招聘脉冲": ("近3月外贸岗位发布情况",),
    "本次实采线索池": ("本次查阅的参展商",),
    "实采高活展商数": ("本次查阅的高频参展企业",),
    "头部标杆深度体检": ("重点核查的楼宇",),
    "当前/历史风险样本": ("当前与历史风险记录",),
    "红黄绿准入分布": ("准入分布", "准入建议分布"),
    "红灯直系关联对": ("发现直接关联对", "发现直接关联", "直接关联对"),
    "黄灯间接交叉对": ("发现间接关联对", "发现间接关联", "间接关联对"),
    "绿灯优先入库": ("优先入库", "建议优先入库"),
}


# Only exact, domain-specific metric pairs qualify. Never derive business exposure
# from arbitrary high-level numbers or silently convert missing observations to zero.
RULES = {
    "bidding": [
        ("确认中标样本","重合终端甲方","竞争范围",
         "已确认中标的公告有 {a}，各方共同服务的采购单位有 {b}",
         "当前交集只覆盖已确认中标且能识别买方的公告，核查正面竞争应进一步匹配项目编号与标包"),
        ("近期有效样本","活跃采购甲方","采购节奏",
         "近期查到 {a}有效公告，涉及 {b}采购单位",
         "可以按采购单位归集公告，逐月核对同一品类的续采间隔，剔除更正和重复公告后再排定拜访月份"),
    ],
    "building": [
        ("累计入驻企业总数","已采驻楼走访名录","园区走访覆盖",
         "公开记录显示累计有 {a}企业入驻，本次走访名单列出 {b}",
         "首轮可按楼栋和业态各选代表租户，再向物业核对迁出及空置情况"),
        ("全国在册办公网点","在营对外投资子公司","办公与经营布局",
         "全国登记的办公网点有 {a}，另有 {b}在营投资子公司",
         "地址与投资主体属于两种记录，应先把同址企业归并，再核实每个网点是否有独立采购权限"),
        ("办公地址总数","明确ID关联楼宇数","地址核验",
         "查到 {a} 处办公地址，可确认涉及 {b} 栋楼宇",
         "办公地址与楼宇并非一一对应，安排走访前应按楼栋及门牌去重并核实实际使用单位"),
        ("区域在册载体总量","头部标杆深度体检","选址样本范围",
         "区域内登记了 {a}办公场所，本次详细核查了其中 {b}",
         "深度考察集中于优选载体，选址前应按实际租金及通勤半径再选同规模园区比较"),
    ],
    "cloudmigration": [
        ("有效域名数","子域名数","迁移范围",
         "查到 {a} 个有效域名和 {b} 个子域名",
         "主域与子域存在层级关系，应按业务系统归并域名，再核实各系统的托管方与停机窗口"),
    ],
    "customs": [
        ("本次入库 / 终端直客","P0 / P1 优先直拓买方","买方核验",
         "买方名单总数与终端买方数分别为 {a}。优先联系的两组买方（P0、P1）分别有 {b}",
         "入库买家和终端买家范围不同，应先确认收货人角色，再按末次采购日期筛选复购对象"),
        ("出口年度数（已返回）","出口地区总数","出口持续性",
         "出口记录覆盖 {a}，涉及 {b} 个地区",
         "年度和地区需交叉查看，先找出连续两年出现的目的地，再核对相同商品编码的出口额变化"),
        ("正面重合出口目的国","近3月外贸招聘脉冲","海外竞争核查",
         "各企业共同出口至 {a}，近三个月发布的外贸岗位共计 {b}",
         "进入相同国家仅表明地域交集，先核对同一商品编码和买家，再判断当地销售岗位对应的业务"),
        ("纳入分析名录","高频稳定买方(≥20单)","复购线索",
         "本次分析的 {a}买方中，有 {b}的订单数达到 20 单",
         "累计订单频次可以辅助排序，联系前应剔除货代并核查目标商品最近两次下单的间隔"),
    ],
    "enterprise-operation": [
        ("融资次数","上榜次数","经营增长核验",
         "公开资料记载融资 {a}，另有 {b}上榜记录",
         "融资与榜单反映不同阶段的公开活动，核实增长应把最近融资日期与后续营收、人员变化对齐"),
        ("同赛道相似项目去重","近12月新增被执行","同行筛选",
         "同类项目去重后涉及 {a}企业。近 12 个月，所查企业新增 {b}被执行记录",
         "相似项目和司法记录范围不同，先按具体业务筛选可比企业，再逐户核实执行状态"),
    ],
    "enterprise-risk": [
        ("母公司近12月被执行","下属限高 / 近12月被执行","风险传导路径",
         "近 12 个月母公司有 {a}被执行记录。下属企业的限制高消费记录与近 12 个月被执行记录分别为 {b}",
         "母子公司需分别核实案号，只有查到连带担保、共同债务或资金往来后才评估风险传导"),
        ("近12月新增被执行","历史已结风险项","风险解除核查",
         "近 12 个月新增 {a}被执行记录，另有 {b}历史风险事项已经办结",
         "近期执行与历史结案无法直接抵消，应按案号匹配终结执行、履行完毕及解除限高的日期"),
        ("红黄绿准入分布","当前/历史风险样本","准入复核",
         "按现有记录，建议{a}。当前与历史风险记录的样本量分别为 {b}",
         "风险分层需区分在办与历史事项，先复核高关注主体的执行状态，再逐案核实是否已解除"),
        ("开庭公告","裁判文书","案件去重",
         "公开资料包括 {a} 份开庭公告和 {b} 份裁判文书",
         "开庭和裁判可能属于同一诉讼，先按案号与当事人归并，再核对判决义务及履行状态"),
    ],
    "enterprise": [
        ("对外投资","分支机构","关联主体边界",
         "企业对外投资 {a}，另设有 {b}分支机构",
         "投资企业与分支机构的责任边界不同，签约前应逐户核对统一社会信用代码、控制权和授权范围"),
        ("红灯直系关联对","黄灯间接交叉对","关联关系穿透",
         "直接关联对为 {a}，间接关联对为 {b}",
         "直接和间接关联应分开复核，按登记变更日比对共同股东与实际控制人的任职区间"),
        ("对外投资全量 / 存续率","控股(≥50%) / 参股(<50%)","投资组合复核",
         "对外投资涉及 {a}。按持股比例分组，持股达到 50% 和低于 50% 的企业分别为 {b}",
         "持股分档仅反映股权比例，判断控制权还需逐户核对表决协议和董事席位"),
    ],
    "estore": [
        ("实采在营/已下线店铺","产品画像商品数/评分","在售核验",
         "样本中在营和已下线店铺分别有 {a}，商品数和评分分别为 {b}",
         "商品评价与店铺状态需分开核实，应按平台和店铺编号匹配仍可下单的商品"),
        ("网店总数","覆盖平台","平台覆盖范围",
         "共查到 {a} 家网店，分布在 {b}平台",
         "店铺和平台的统计单位不同，评估渠道依赖前应核对同一运营主体在各平台的成交额"),
    ],
    "exhibition": [
        ("实采高活展商数","人均累计参展","展商复访",
         "本次查阅了 {a}经常参展的企业，平均每家累计参展 {b}",
         "历史参展频次只适合初筛，优先核对最近两届同主题展会的参展产品和采购负责人"),
        ("近三年出展合计","同届重合交锋展会","展会竞争范围",
         "近三年合计参展 {a}，其中有 {b}为多家企业同届参展",
         "同届参展可能涉及不同展区，核对展位和产品目录后再安排同类客户走访"),
        ("旗舰展公开参展商","本次实采线索池","参展线索范围",
         "展会公开列出 {a}参展商，本次查阅了其中 {b}",
         "先按展位和产品类别去重，再向参展企业核实是否有采购需求"),
        ("展会参与","参展展馆数","复展计划",
         "企业累计参展 {a} 场，涉及 {b} 个展馆",
         "参展次数包含不同届次，应按展会名称与年份归并，优先回访连续出展的产品线"),
    ],
    "factory-channel": [
        ("下游客户覆盖","上游供应商全量","替代渠道核查",
         "按已查阅家数和公开总数列示，下游客户为 {a}，上游供应商为 {b}",
         "上下游覆盖范围不同，先按同规格物料核对供应商和交期，再为单一来源物料安排备选"),
        ("注册资本同行排名","营收同行排名","渠道实力对照",
         "按名次和参评企业总数列示，注册资本排名为 {a}，营业收入排名为 {b}",
         "两个排名的参照企业数不同，筛选渠道前应统一行业、地区和营收年份，再比较实际履约记录"),
        ("正面重合客户","重合上游供应商","替代渠道核查",
         "对比企业的下游客户有 {a}重合，上游供应商有 {b}重合",
         "上下游交集不能互相替代，应先核对重合客户的产品规格及采购期，再筛选可替代供应商"),
        ("深度核查候选商","优先接洽推荐","渠道准入",
         "核查了 {a}候选企业，建议优先联系其中 {b}",
         "核查名单与推荐范围有别，洽谈前应逐家核实代理授权地区、期限与现有品牌冲突"),
    ],
    "factory-insight": [
        ("主营产品广度对比","去重研发资质对比","产能核查",
         "各厂主营产品数分别为 {a}，研发资质去重后分别为 {b}",
         "产品广度和资质数量不能直接换算产能，应以同规格样品试制和近期交付记录复核"),
        ("主营产品数","研发资质(去重)","工厂能力核查",
         "产品目录列出 {a} 项主营产品，研发资质去重后有 {b}",
         "产品目录与研发资质各有范围，采购前应把目标型号与实际生产地址、检验报告逐一对应"),
        ("抽样画像 / 深度审厂","绿灯优先入库","入库核验",
         "样本规模与重点核查范围分别为 {a}，其中 {b}建议优先入库",
         "入库推荐仅覆盖已审工厂，应先核对生产许可证地址和有效期，再安排小批量试产"),
    ],
    "goods": [
        ("商品体量领先","渠道布局领先","商品与渠道",
         "商品数量最多的是{a}，店铺数量最多的是{b}",
         "商品数量和店铺数量衡量不同维度，先按型号去重，再比较同一渠道在售率与近月动销"),
        ("企业零售商品数","店铺/渠道数","在售广度",
         "查到零售商品 {a} 件，涉及 {b} 个店铺或渠道",
         "商品库与店铺的统计单位不同，核对销售覆盖时应按型号匹配各店铺近期在售记录"),
        ("纳入分析SKU样本","主流价格带(P25–P75)","定价参照",
         "本次分析了 {a}商品记录，价格的第 25 至第 75 百分位区间为 {b}",
         "中间价格带来自样本，定价前应控制容量、配置及促销条件，再核对同款成交价格"),
        ("高销量梯队占比","平台集中度(CR3)","平台依赖",
         "高销量商品占样本的 {a}，前三个平台合计占{b}",
         "销量分组和平台集中度需分开解读，应对照同款商品在主要平台的售价、佣金和退货率"),
    ],
    "information": [
        ("正面资讯","负面资讯","事件核查",
         "正面报道有 {a} 条，负面报道有 {b} 条",
         "正负报道可能涉及同一事件，应先合并转载，再按首发日期核实公司公告或监管进展"),
        ("全量舆情汇总","共同关联实体","关联线索",
         "共查到 {a} 条报道，各方报道共同提及 {b}企业",
         "多家企业被同篇报道提及只能提示关联，核对合同公告或产品合作记录后再判断合作关系"),
        ("窗口月度切片总量","去重深度有效报道","热点延续性",
         "观察期内各月报道合计 {a} 条，用于分析的去重样本有 {b} 篇",
         "月度检索量与去重报道范围不同，应将峰值月份按独立事件重算，再查看次月是否有实质进展"),
    ],
    "news": [
        ("负面声量合计(原值单列)","独立负面样本数","负面事件复核",
         "各品牌的负面报道合计 {a}，去重后用于分析的样本为 {b}",
         "报道量和事件数不可直接等同，应按主体、日期与事件归并，再核对后续澄清或处理结果"),
        ("核验独立负面样本","近12月新增被执行","舆情与司法关联",
         "本次核对了 {a}负面报道。近 12 个月另有 {b}新增被执行记录",
         "报道和执行记录需逐案对应，优先核实同一主体、同一案号及最近履行状态"),
        ("负面舆情","舆情明细数","舆情变化核查",
         "查阅了 {b} 条舆情明细，负面舆情统计为 {a} 条",
         "报道条数可能包含重复转载，应按事件首发日期和来源合并，再查看新增事项与历史跟进的比例"),
    ],
    "patent": [
        ("发明申请","发明授权","技术壁垒核查",
         "发明专利申请有 {a} 件，发明授权有 {b} 件",
         "申请和授权对应的年度可能不同，评估研发转化前应按同族申请号追溯授权、失效及剩余期限"),
        ("专利规模首位","专利有效率首位","技术路线对标",
         "专利数量最多的是{a}，有效专利占比最高的是{b}",
         "规模和有效率需要分开比较，优先将同一技术分类下的有效专利按权利要求和地域对照"),
        ("已逾期/滞纳宽限期","90天内紧急续费","续费优先次序",
         "已逾期或处于滞纳宽限期的专利有 {a}，另有 {b}需在 90 天内核对续费日期",
         "两组专利的缴费时点不同，应先核对临近宽限期届满的缴费凭证，再按产品依赖度安排续费"),
    ],
    "policy": [
        ("国家级项目","省级项目","项目匹配",
         "获批项目中，国家级项目有 {a} 项，省级项目有 {b} 项",
         "立项层级对应不同主管部门，复报前应按年度和项目编号核实同一事项是否可重复申报"),
        ("合计获批立项(全量)","国家+省级高阶立项领跑","支持方向",
         "各企业合计获批 {a}。其中国家级和省级立项合计最多的是{b}",
         "累计立项与高层级项目范围不同，应按同一年度和主管单位比对获批方向与申请资格"),
        ("30天内冲刺窗口","初筛高适配项目","申报排期",
         "有 {a}申报将在 30 天内截止，初筛结果中 {b}与企业条件较为匹配",
         "时限和适配度是两项条件，应先取两个名单的交集，再核实属地、行业及材料截止日"),
        ("申报指南总量(全量)","政策全文精读","申报条件核对",
         "共检索到 {a}申报指南，本次逐份查阅了 {b}政策全文",
         "全文核验只覆盖部分指南，立项前要逐条检查申报主体、支持额度及公示期限"),
    ],
    "qualification": [
        ("共同持有资质类别","近12月新增处罚合计","投标准入核验",
         "各企业共同持有 {a}资质，近 12 个月共新增 {b}处罚记录",
         "共有资质不代表各主体均符合标书要求，应逐一匹配证书等级、有效期及处罚影响期限"),
        ("证书总数","近一年获证","证书效力核查",
         "共查到 {a} 份证书，其中 {b} 份在近一年取得",
         "累计持证和近期获证口径不同，应按投标截止日复核发证主体、许可范围、续期与注销记录"),
    ],
    "store": [
        ("旗下品牌数","门店总数(汇总)","门店口径",
         "旗下有 {a} 个品牌，汇总门店数为 {b} 家",
         "品牌汇总可能包含同址多店，应先按门牌与店号归并，再比较直营和加盟店的在营情况"),
        ("在营门店总量","已披露客单价门店","商圈价格参照",
         "在营门店共 {a}，其中 {b}披露了客单价",
         "价格带仅适用于披露价格的门店，选址前应比较同一商圈、同类店型的客流和租金"),
        ("合作餐饮供应商总数","共享供应链同行品牌","供应替代核查",
         "公开记录列出 {a}餐饮供应商，与该企业共用供应商的同行品牌有 {b}",
         "品牌间共用供应商只提供备选线索，应按食材品类核对供货区域、资质和冷链配送能力"),
    ],
    "supply": [
        ("重合省域 / 重合度","跨材料重合买家","材料替代线索",
         "各方共同覆盖的地区有 {a}，有 {b}买方购买了不同材料",
         "地域交集与同一买家采用两种材料是两类证据，需按应用工况及认证规格核查替代可能"),
        ("外贸下游买家数","工厂型 / 已验厂","买家触达顺序",
         "查到 {a}外贸买方，其中工厂型买方和已验厂企业分别有 {b}",
         "工厂属性和已验厂状态需要区分，先核对验厂日期与适用产品，再联系匹配的采购部门"),
    ],
    "trademark": [
        ("45类共同覆盖","本年新申领先","品牌布局对比",
         "各企业共同覆盖的商标类别为 {a}，本年新增申请数量最高为 {b}",
         "大类交集和近期申请体现不同层面，应按类似群与核定商品核查实际冲突"),
        ("有效/在审冲突样本","已无效历史样本","在先权利核查",
         "近似商标样本中，有效或在审的有 {a}，已经失效的有 {b}",
         "两组商标的法律状态不同，先核实拟用商品所在类似群及有效权利人的最新状态"),
        ("商标总数","有效商标","品牌保护范围",
         "共查到 {a} 件商标，其中 {b} 件仍然有效",
         "累计注册不能代表当前保护范围，先把核心在售产品映射到有效商标的核定商品和续展日期"),
        ("已届满 + 1年内急需续展","2年内续展预警","续展排期",
         "已到期或一年内到期的商标有 {a}，两年内的续展提醒涉及 {b}",
         "两类窗口可能重叠，应按注册号去重，再优先核实已届满商标的宽展期和缴费凭证"),
    ],
}
