"""Business observations and supporting figures for the HTML lead section."""
from collections.abc import Mapping
import math
import re


# Each entry specifies the facts in the observation and the figures shown beside it.
# A unit is added only when the source provides a bare number.
_SCENES = {
    3: (
        ("拟建项目样本", "在期直采样本"),
        "本次查到 {0}拟建项目，仍在公告有效期内的直采线索为 {1}。项目跟进可先核对拟建进度和后续招标公告。",
        (("参与公告样本", "参与公告样本", ""), ("采购公告样本", "采购公告样本", ""),
         ("可参考的复购线索", "可参考的复购线索", "")),
    ),
    4: (
        ("近12个月标讯总量", "500万以上占比"),
        "近 12 个月检索到 {0}标讯。在有金额区间统计的项目中，金额不低于 500 万元的项目占 {1}。",
        (("近期有效样本", "近期标讯样本", ""), ("活跃采购甲方", "样本采购方", ""),
         ("活跃中标玩家", "样本中标企业", "")),
    ),
    5: (
        ("对照楼宇甲名称", "对照楼宇甲租金", "对照楼宇乙名称", "对照楼宇乙租金"),
        "{0}的在租均价为 {1}，{2}为 {3}。比较相同面积的月租成本时，还需计入物业费。",
        (("累计入驻企业总数", "累计入驻企业", ""), ("高企 / 专精特新密度", "重点企业数量", ""),
         ("已采驻楼走访名录", "收录走访企业", "")),
    ),
    6: (
        ("异地办公活跃省市", "全国在册办公网点"),
        "异地办公活动覆盖 {0}，在册办公网点共 {1}。各地的办公地址、子公司和中标记录分列于省市明细中。",
        (("有网点、子公司和中标记录的省份", "三类记录均可查的省份", ""),
         ("在营对外投资子公司", "在营投资子公司", ""),
         ("多页标讯样本 / 中标候选", "所查标讯及中标候选", "")),
    ),
    7: (
        ("办公地址总数", "全资子公司新增办公地址"),
        "控股主体名下有 {0}办公地址。单列全资子公司后，可再查到 {1}办公记录，按实际办公主体确认联系地址。",
        (("覆盖城市数", "控股主体覆盖城市", "个"), ("明确ID关联楼宇数", "控股主体已关联楼宇", "栋"),
         ("全资子公司新增办公地址", "全资子公司新增办公记录", "")),
    ),
    8: (
        ("累计入驻企业总数", "实际办公入驻", "主力锚定业态"),
        "园区累计入驻企业 {0}，其中记录为实际办公入驻的有 {1}，主要行业为{2}。走访名录另列具体企业及地址。",
        (("已采驻楼走访名录", "收录走访企业", ""), ("高企 / 专精特新密度", "重点企业数量", ""),
         ("驻楼租户风控与标讯核查", "核查租户记录", "")),
    ),
    9: (
        ("区域在册载体总量", "优选去重载体名录"),
        "全区在册楼宇和园区共 {0}，筛选去重后保留 {1}。可按所在区县和入驻企业数缩小走访范围。",
        (("重点核查的楼宇", "重点核查楼宇", ""), ("已采驻楼走访名录", "收录走访企业", ""),
         ("标杆载体科创密度", "核查楼宇重点企业", "")),
    ),
    29: (
        ("本次查阅的高频参展企业", "人均累计参展"),
        "本次查阅 {0}高频参展企业，平均每家累计参展 {1}。核对具体展商时，可结合参展年份和企业最新经营信息。",
        (("高新技术企业占比", "样本高新技术企业占比", ""), ("千万级资本占比", "样本千万级资本占比", ""),
         ("重点展商招采命中", "重点展商招采查得数", "")),
    ),
    30: (
        ("全量历史参展合计", "同届重合交锋展会"),
        "所选企业历史参展记录合计 {0}，其中有 {1}展会可确认多家企业同届参展。逐届记录列出展会名称、举办日期与地点。",
        (("近三年出展合计", "近三年参展记录", ""), ("各方独自参展合计", "单方参展记录", ""),
         ("对标竞品数量", "对照企业", "")),
    ),
    34: (
        ("下游样本", "上游样本", "双重身份样本"),
        "公开往来明细中有 {0}下游客户和 {1}上游供应商，其中兼具客户和供应商身份的企业有 {2}。",
        (("重复合作企业", "有重复合作记录的企业", ""), ("已核查往来方", "已核查往来企业", ""),
         ("前五客户金额占比", "披露金额样本前五客户占比", "")),
    ),
    35: (
        ("正面重合客户", "重合上游供应商"),
        "公开往来记录中有 {0}共同客户、{1}共同供应商。仅在一家企业样本中出现的重复合作客户单独列示。",
        (("对标企业数", "对照企业", ""),
         ("样本中仅单方可见的重复合作客户", "仅单方公开的重复合作客户", "")),
    ),
    53: (
        ("纳入FTO分析样本", "有效在权专利"),
        "纳入技术实施风险初筛的专利有 {0}，其中有效在权 {1}。涉及具体实施方案时，可据此优先核对相应权利要求。",
        (("该领域公开专利总量", "公开专利", ""), ("发明型专利占比", "发明专利占比", ""),
         ("头部申请人CR3", "前三申请人占比", "")),
    ),
    62: (
        ("对标企业数", "合计当前在招人数", "中位薪酬领先主体"),
        "公开招聘统计覆盖 {0}企业，当前在招人数合计 {1}。在披露月薪的岗位中，薪资中位数最高的是{2}。",
        (("累计清洗样本岗位", "有效岗位样本", ""), ("近三月发布岗位合计", "近三个月发布岗位", ""),
         ("合计当前在招人数", "公开在招人数", "")),
    ),
    63: (
        ("职位检索命中总数", "本次岗位样本数"),
        "职位检索返回 {0}，其中 {1}岗位纳入本次明细分析。城市分布和岗位画像以明细样本为依据。",
        (("当前招聘人数", "公开在招人数", "人"), ("近三月岗位数", "近三个月岗位", "个"),
         ("本次样本城市数", "样本涉及城市", "个")),
    ),
    64: (
        ("当前在招人数", "母公司年报参保"),
        "公开在招人数为 {0}，母公司年报披露参保人数为 {1}。招聘需求与参保人数统计时间、主体范围不同，无法直接换算人员增减。",
        (("样本月薪中位数", "样本月薪中位数", ""), ("清洗有效在招样本", "有效在招样本", ""),
         ("近12月新增被执行", "近12个月新增被执行记录", "")),
    ),
    66: (
        ("门店总数(汇总)", "线下门店检索结果"),
        "各品牌门店数合计 {0}，未经跨品牌去重。线下门店检索另返回 {1}记录，门店明细表列出本次取得的样本。",
        (("旗下品牌数", "旗下品牌", "个"), ("已返回城市数", "披露城市分布", "个"),
         ("已返回城市CR3", "已披露城市中前三占比", "")),
    ),
    67: (
        ("已披露客单价门店", "40元+精品高端占比"),
        "披露客单价的门店共有 {0}，客单价不低于 40 元的门店占 {1}。各商圈的分布按本次取得的门店明细统计。",
        (("在营门店总量", "检索在营门店", ""), ("主力价格带", "主要客单价区间", ""),
         ("多页入样门店 / 商圈", "入样门店及覆盖商圈", "")),
    ),
    68: (
        ("合作餐饮供应商总数", "已抽查供应商", "检出高风险记录的供应商"),
        "公开记录列出 {0}餐饮供应商。本次抽查 {1}，其中 {2}有高风险记录。核查明细列出相关事项及发生时间。",
        (("旗下品牌 / 门店总量", "品牌与门店", ""), ("共享供应链同行品牌", "有共用供应商的品牌", ""),
         ("母体当前 / 历史风险项", "母公司当前及历史风险事项", "")),
    ),
    69: (
        ("检索展示限额", "去重下游企业样本"),
        "下游企业检索已达到 {0}展示上限，实际总量未知。本次去重后纳入 {1}下游企业，用于查看行业和地域分布。",
        (("下游行业数", "下游行业", "个"), ("主要下游行业", "主要下游行业", ""),
         ("已返回城市数", "检索显示城市", "个")),
    ),
    70: (
        ("清洗有效企业样本", "重合省域 / 重合度", "跨材料重合买家"),
        "本次纳入 {0}企业样本。买家所在省份重合 {1}，已取得的明细中有 {2}共同买家。",
        (("对标材料数量", "对照材料", ""), ("合并下游行业数", "合计下游行业", ""),
         ("已验厂企业对照", "另行查询的已验厂企业", "")),
    ),
    71: (
        ("外贸下游买家数", "核心产业带(省/市)", "工厂买家样本", "验厂买家样本"),
        "本次筛出 {0}外贸买家，主要集中在{1}。其中工厂型买家 {2}，有验厂记录的买家 {3}。",
        (("占常规下游总池", "占所查常规下游买家", ""), ("下游行业 / 产品条目", "下游行业及产品条目", ""),
         ("含结构化关联理由", "列有业务关联依据的买家", "")),
    ),
    80: (
        ("母体拟建项目总量", "买方招标样本数"),
        "该企业披露了 {0}拟建项目。本次查阅其作为采购方发布的 {1}招标公告，项目进度与供应商资格要求需按公告逐项核对。",
        (("标讯记录总量", "检索标讯记录", "条"), ("中标标的统计合计", "中标标的统计", "项"),
         ("当前招聘公开数", "公开在招人数", "人")),
    ),
}

_UNITS = {
    "办公地址总数": "处",
    "覆盖城市数": "个",
    "本次岗位样本数": "条",
    "门店总数(汇总)": "家",
    "线下门店检索结果": "条",
    "母体拟建项目总量": "项",
    "买方招标样本数": "条",
}


def _plain(value: object, unit: str = "") -> str:
    if type(value) is int:
        value = f"{value:,}"
    elif type(value) is float and math.isfinite(value):
        value = str(value)
    if not isinstance(value, str):
        return ""
    value = " ".join(value.split())
    if value.lower() in {"", "-", "--", "—", "n/a", "null", "none", "暂无", "未查询", "未披露"}:
        return ""
    if "<" in value or ">" in value:
        return ""
    if re.fullmatch(r"[1-9]\d{3,}(?:\s*[家条个项处岗人件])?", value):
        value = re.sub(r"^\d+", lambda m: f"{int(m[0]):,}", value)
    if unit and re.fullmatch(r"[+-]?[\d,]+(?:\.\d+)?", value):
        return f"{value} {unit}"
    return value


def _mapping(value: object) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def _augment(payload: Mapping, scene: int, facts: dict[str, str]) -> None:
    core = _mapping(payload.get("core_analysis"))
    sources: tuple[tuple[str, str, str], ...]
    if scene == 3:
        raw = _mapping(_mapping(core.get("bidding_opportunities")).get("kpis"))
        sources = (
            ("planned_count", "拟建项目样本", "项"), ("active_purchase_count", "在期直采样本", "条"),
            ("notice_count", "参与公告样本", "条"), ("purchase_count", "采购公告样本", "条"),
            ("valid_potential_count", "可参考的复购线索", "条"),
        )
    elif scene in {5, 8}:
        rows = core.get("building_overview")
        if not isinstance(rows, list) or not rows:
            return
        keys = ("对照楼宇甲", "对照楼宇乙")
        for key, row in zip(keys, rows):
            building = _mapping(row)
            facts[key + "名称"] = _plain(building.get("楼宇名称"))
            facts[key + "租金"] = _plain(building.get("在租均价"))
        facts["实际办公入驻"] = _plain(_mapping(rows[0]).get("实际办公入驻"), "家")
        return
    elif scene == 7:
        raw = _mapping(core.get("affiliate_expansion"))
        sources = (("added_office_records", "全资子公司新增办公地址", "处"),)
    elif scene == 34:
        raw = _mapping(_mapping(core.get("channel_forensics")).get("summary_kpis"))
        sources = (
            ("customer_count", "下游样本", "家"), ("supplier_count", "上游样本", "家"),
            ("dual_role_count", "双重身份样本", "家"), ("repeat_partner_count", "重复合作企业", "家"),
            ("probed_counterparties", "已核查往来方", "家"), ("customer_top5_share", "前五客户金额占比", ""),
        )
    elif scene == 68:
        raw = _mapping(_mapping(core.get("supply_chain_audit")).get("kpis"))
        sources = (("supplier_total", "合作餐饮供应商总数", "家"),
                   ("screened_suppliers", "已抽查供应商", "家"),
                   ("redline_suppliers", "检出高风险记录的供应商", "家"))
    elif scene == 69:
        raw = _mapping(core.get("downstream_sample"))
        sources = (("unique_enterprises", "去重下游企业样本", "家"),)
        if raw.get("at_display_limit") is True:
            sources += (("upstream_display_total", "检索展示限额", "条"),)
    elif scene == 71:
        raw = _mapping(_mapping(core.get("export_buyers")).get("stratification"))
        sources = (("factory_count", "工厂买家样本", "家"), ("inspected_count", "验厂买家样本", "家"))
    else:
        return
    for key, label, unit in sources:
        value = _plain(raw.get(key), unit)
        if value:
            facts[label] = value


def _brands(payload: Mapping, facts: Mapping[str, str]) -> tuple[str, list[tuple[str, str]]]:
    suffix = " 门店数"
    brands = [(label.removesuffix(suffix), _plain(value, "家"))
              for label, value in facts.items() if label.endswith(suffix) and value]
    figures = [(f"{name}检索门店", value) for name, value in brands[:3]]
    if len(brands) != 2:
        return "", figures
    first, second = brands
    core = _mapping(payload.get("core_analysis"))
    rows = core.get("brand_comparison")
    if isinstance(rows, list):
        samples = {_plain(_mapping(row).get("品牌名称")): _plain(_mapping(row).get("样本门店数"), "家")
                   for row in rows}
        if samples.get(first[0]) and samples.get(second[0]):
            figures.append(("双方明细样本", f"{samples[first[0]]} / {samples[second[0]]}"))
    return (
        f"按同一线下门店检索范围，{first[0]}查到 {first[1]}，{second[0]}查到 {second[1]}。"
        "查看城市分布时，可按当地在营状态复核门店。",
        figures,
    )


def brief(payload: Mapping, scene: int) -> tuple[str, list[tuple[str, str]]]:
    """Return one source-based observation and up to three display figures."""
    metrics = payload.get("metrics")
    facts: dict[str, str] = {}
    if isinstance(metrics, list):
        for item in metrics:
            row = _mapping(item)
            key = _plain(row.get("label"))
            value = _plain(row.get("value"), _UNITS.get(key, ""))
            if key and value:
                facts.setdefault(key, value)
    if scene == 65:
        return _brands(payload, facts)
    recipe = _SCENES.get(scene)
    if recipe is None:
        return "", []
    _augment(payload, scene, facts)
    keys, template, figures = recipe
    enabled = _mapping(_mapping(payload.get("data_source")).get("enabled_modules"))
    if scene == 3:
        if enabled.get("deep_probe_enabled") is False:
            figures = tuple(item for item in figures if item[0] != "可参考的复购线索")
        if enabled.get("planned_enabled") is False and enabled.get("purchase_enabled") is False:
            keys = ("参与公告样本", "采购公告样本")
            template = "本次查到 {0}参与公告和 {1}采购公告。可按标讯明细核对采购方、标的和公告日期。"
        elif enabled.get("planned_enabled") is False:
            keys = ("在期直采样本", "参与公告样本")
            template = "本次查到仍在公告有效期内的直采线索 {0}，并同步归集 {1}参与公告。项目跟进可先核对公告截止日期和采购要求。"
        elif enabled.get("purchase_enabled") is False:
            keys = ("拟建项目样本", "参与公告样本")
            template = "本次查到 {0}拟建项目和 {1}参与公告。项目跟进可先核对拟建进度和后续招标公告。"
    elif scene == 7 and enabled.get("affiliate_expand_enabled") is False:
        figures = tuple(item for item in figures if item[0] != "全资子公司新增办公地址")
        keys = ("办公地址总数", "覆盖城市数")
        template = "控股主体名下查到 {0}办公地址，覆盖 {1}城市。可按各城市办公明细确认实际联系地址。"
    elif scene == 8 and enabled.get("deep_probe_enabled") is False:
        figures = tuple(item for item in figures if item[0] != "驻楼租户风控与标讯核查")
    elif scene == 29 and enabled.get("deep_probe_enabled") is False:
        figures = tuple(item for item in figures if item[0] != "重点展商招采命中")
    elif scene == 34 and enabled.get("deep_probe_enabled") is False:
        figures = tuple(item for item in figures if item[0] != "已核查往来方")
    elif scene == 64:
        if enabled.get("deep_probe_enabled") is False:
            figures = tuple(item for item in figures if item[0] != "近12月新增被执行")
        if enabled.get("social_security_enabled") is False:
            keys = ("当前在招人数", "清洗有效在招样本")
            template = "公开在招人数为 {0}，本次纳入分析的有效岗位样本为 {1}。薪酬与岗位分布按公开在招明细统计。"
    elif scene == 66 and enabled.get("brand_enabled") is False:
        figures = tuple(item for item in figures if item[0] != "旗下品牌数")
        keys = ("线下门店检索结果", "已返回城市数")
        template = "线下门店检索返回 {0}记录，已返回城市分布覆盖 {1}城市。门店明细表列出本次取得的样本。"
    values = [facts.get(key, "") for key in keys]
    observation = template.format(*values) if all(values) else ""
    if scene == 69 and not observation and facts.get("去重下游企业样本"):
        observation = f"本次去重后纳入 {facts['去重下游企业样本']}下游企业，可按已取得的企业明细查看行业和地域分布。"
    if scene == 70:
        comparison = _mapping(_mapping(payload.get("core_analysis")).get("material_compare"))
        for row in comparison.get("material_summaries") or ():
            material = _plain(_mapping(row).get("material"))
            evidence = _mapping(_mapping(row).get("sample_evidence"))
            cap = _plain(evidence.get("upstream_display_total"), "条")
            if material and cap and evidence.get("at_display_limit") is True:
                observation += f"{material}检索已达 {cap}展示上限，实际总量未知。"
    return observation, [(label, _plain(facts[key], unit))
                         for key, label, unit in figures if facts.get(key)]
