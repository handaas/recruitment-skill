"""Art direction for independently distributable Word reports."""
from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from typing import NamedTuple


class Design(NamedTuple):
    label: str
    layout: str
    motif: str
    ink: str
    accent: str


# The identifiers are defined in word_scenario. The palettes are print colors,
# not risk levels. Each topic has its own composition, illustration and ink pair.
DESIGNS = {
    0: Design("专项研究", "folio", "compare", "173348", "11666B"),
    1: Design("中标竞争格局", "balance", "compare", "183558", "1B6885"),
    2: Design("招采合规核查", "dossier", "verify", "312E44", "904638"),
    3: Design("工程招投标", "atlas", "skyline", "1E3548", "926136"),
    4: Design("招采市场研究", "journal", "chip", "1E3657", "395BB5"),
    5: Design("园区选址比较", "summit", "district", "233F44", "296D61"),
    6: Design("办公地点分布", "index", "skyline", "253A50", "236992"),
    7: Design("集团办公网络", "folio", "skyline", "2E3546", "406085"),
    8: Design("园区走访", "journal", "district", "253F3E", "60713B"),
    9: Design("产业园区筛选", "index", "terrain", "453537", "995139"),
    10: Design("云服务与技术架构", "dossier", "chip", "142E55", "335CAD"),
    11: Design("海外采购商研究", "atlas", "routes", "193B46", "0B7176"),
    12: Design("进出口与贸易合规", "folio", "freight", "133453", "286284"),
    13: Design("出口市场比较", "balance", "freight", "173851", "975039"),
    14: Design("境外客户开发", "journal", "routes", "2B344D", "4356A3"),
    15: Design("经营指标比较", "balance", "ledger", "203E41", "397455"),
    16: Design("企业成长性研究", "index", "signal", "1C3B48", "166A76"),
    17: Design("经营与融资", "folio", "ledger", "203B44", "28695D"),
    18: Design("交易对手比较", "balance", "verify", "3C2D3B", "863F52"),
    19: Design("集团风险传导", "dossier", "network", "332E3F", "7B4C77"),
    20: Design("历史与近期风险", "journal", "index", "303441", "925338"),
    21: Design("关联方风险核查", "dossier", "skyline", "372837", "8D3D4D"),
    22: Design("股东与控制关系", "folio", "network", "1C354D", "10687C"),
    23: Design("双主体关联核查", "balance", "network", "233152", "505BA3"),
    24: Design("利益冲突核验", "index", "verify", "352F42", "91404E"),
    25: Design("投资与分支机构", "atlas", "district", "253F3D", "346B5C"),
    26: Design("电商品牌比较", "balance", "retail", "422D43", "854B7E"),
    27: Design("跨境电商", "index", "routes", "253455", "574F99"),
    28: Design("网店经营周期", "journal", "retail", "353245", "97502E"),
    29: Design("区域参展企业", "atlas", "exhibit", "2B3645", "886338"),
    30: Design("同展企业对照", "summit", "exhibit", "283758", "7A4E76"),
    31: Design("展商与潜在客户", "folio", "people", "163F48", "246E71"),
    32: Design("参展轨迹", "journal", "exhibit", "15394C", "336699"),
    33: Design("供应链风险", "dossier", "factory", "333541", "8B4937"),
    34: Design("上下游交易关系", "journal", "network", "143C44", "227365"),
    35: Design("渠道结构比较", "summit", "network", "20414C", "305E93"),
    36: Design("经销商寻访", "journal", "terrain", "183E43", "557332"),
    37: Design("制造能力比较", "summit", "factory", "253A4B", "985530"),
    38: Design("工厂产能核验", "atlas", "factory", "183A55", "256291"),
    39: Design("委托生产与准入", "journal", "factory", "1B4049", "236E6C"),
    40: Design("产品与知识产权", "balance", "chip", "27365A", "85476A"),
    41: Design("产品布局", "folio", "chip", "22304C", "9C393C"),
    42: Design("品类与价格带", "folio", "retail", "49362D", "92522B"),
    43: Design("海外选品", "atlas", "freight", "26365B", "3B5791"),
    44: Design("企业动态", "journal", "press", "233D4B", "1A687B"),
    45: Design("同行报道比较", "summit", "press", "2D3151", "604E90"),
    46: Design("产业动态追踪", "atlas", "patent", "1C3151", "315DB0"),
    47: Design("品牌声誉比较", "balance", "signal", "322F4A", "8A4568"),
    48: Design("舆情与声誉", "dossier", "press", "392735", "963E42"),
    49: Design("报道与公开记录", "journal", "signal", "273548", "8D553B"),
    50: Design("专利布局", "folio", "patent", "132F51", "1E628D"),
    51: Design("技术路线比较", "balance", "patent", "1D3654", "3D5B9D"),
    52: Design("专利权属与年费", "dossier", "patent", "213746", "7E5A2D"),
    53: Design("技术专题研究", "summit", "crystal", "313354", "5F4C95"),
    54: Design("政策与申报条件", "folio", "index", "2B334A", "974333"),
    55: Design("政策立项比较", "balance", "index", "3D3042", "824255"),
    56: Design("可申报项目", "atlas", "index", "253E47", "2C6A68"),
    57: Design("区域产业政策", "summit", "terrain", "263B4E", "386593"),
    58: Design("投标资质比较", "summit", "verify", "293953", "765D39"),
    59: Design("证照与环保合规", "dossier", "index", "263F40", "41714C"),
    60: Design("企业资质", "folio", "orbit", "1E334B", "855B2E"),
    61: Design("集团资质", "atlas", "network", "2A3850", "3F6292"),
    62: Design("人才与薪酬比较", "balance", "people", "403148", "804976"),
    63: Design("招聘与用工成本", "atlas", "ledger", "2C374C", "4C5894"),
    64: Design("招聘动态", "journal", "people", "203D4A", "167069"),
    65: Design("连锁品牌比较", "summit", "retail", "43322F", "985130"),
    66: Design("直营与连锁门店", "atlas", "retail", "263459", "2B5AA4"),
    67: Design("城市消费市场", "folio", "terrain", "42362F", "7D5532"),
    68: Design("餐饮供应链", "dossier", "retail", "462E2D", "9D402E"),
    69: Design("下游应用与客户", "atlas", "chip", "182E4B", "345E9E"),
    70: Design("材料应用比较", "balance", "crystal", "332E50", "664D95"),
    71: Design("出口买家研究", "index", "freight", "17394C", "0E6F72"),
    72: Design("商标类别比较", "balance", "orbit", "482D43", "964567"),
    73: Design("近似商标筛查", "dossier", "orbit", "382841", "814C79"),
    74: Design("商标资产", "summit", "orbit", "263550", "395C98"),
    75: Design("续展与维权", "index", "index", "412F39", "934444"),
    76: Design("交易尽职调查", "folio", "verify", "273E44", "346864"),
    77: Design("并购标的比较", "balance", "skyline", "28354B", "8B5835"),
    78: Design("债务与履约核验", "dossier", "ledger", "372A37", "8D4049"),
    79: Design("客户优先顺序", "summit", "people", "2B3651", "54549B"),
    80: Design("项目与交易机会", "index", "network", "1D3948", "197160"),
    81: Design("供应商准入", "folio", "factory", "213849", "276777"),
    82: Design("供应商履约比较", "summit", "compare", "23364D", "405D94"),
    83: Design("客群风险分层", "index", "people", "3A3044", "814F6F"),
    84: Design("存量客户特征", "atlas", "people", "1B3946", "197071"),
    85: Design("区域渠道与客户", "atlas", "terrain", "173E45", "247160"),
    86: Design("产业客户拓展", "folio", "crystal", "193749", "336881"),
}


def tint(color, amount):
    """Mix a print color with white. Return RGB without a leading hash."""
    return "".join(f"{round(255 + (int(color[i:i+2], 16) - 255) * amount):02X}" for i in (0, 2, 4))


@lru_cache(maxsize=4)
def illustration(number):
    from PIL import Image, ImageDraw

    d = DESIGNS[number]
    if d.motif in ("patent", "chip", "crystal", "orbit"):
        from word_technology import draw_technology as draw
    elif d.motif in ("skyline", "factory", "retail", "district"):
        from word_places import draw_places as draw
    elif d.motif in ("press", "signal", "people", "index"):
        from word_editorial import draw_editorial as draw
    elif d.motif in ("freight", "exhibit"):
        from word_trade import draw_trade as draw
    elif d.motif in ("ledger", "verify"):
        from word_finance import draw_finance as draw
    else:
        from word_connections import draw_connections as draw

    paper = "#" + tint(d.accent, .033 if d.layout in ("index", "summit") else 0)
    art = Image.new("RGB", (3600, 1080), paper)
    draw(ImageDraw.Draw(art), d.motif, "#" + d.ink, "#" + d.accent, "#" + tint(d.accent, .21), paper, number)
    page = Image.new("RGB", (1680, 2376), paper)
    if d.layout == "dossier":
        ImageDraw.Draw(page).rectangle((0, 0, 1679, 830), fill="#" + d.ink)
    # The type and disclosure are editable Word paragraphs in separate regions.
    top = {"atlas": 111, "summit": 110, "journal": 288, "dossier": 449}.get(d.layout, 407)
    page.paste(art.resize((1680, 504), Image.Resampling.LANCZOS), (0, round(top * 2376 / 842)))
    out = BytesIO()
    page.save(out, format="PNG")
    return out.getvalue()
