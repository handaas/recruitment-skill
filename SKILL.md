---
name: recruitment-skill
description: >-
  基于公开企业大数据 MCP 的 V2 高质量决策交付 Skill：企业用工成本与商业态势分析。
  产出单一旗舰双态 HTML（浏览器交互看板 + 原生 A4 出版级打印/PDF 导出）、领域原生 Office 台账/文档（.xlsx/.docx/.pptx）、IM 决策速报与结构化 data.json。
  触发词：用工成本、招聘分析、薪酬水平、组织扩张、社保人数、岗位结构、研发招聘、商业态势。
---

# 企业用工成本与商业态势分析（`recruitment-skill` V2 高质量交付物架构）

> **核心理念**：彻底抛弃旧版 A4 灰条纹八股模板与“草稿黄条 + 二次审校”仪式，采用**单一旗舰双态 HTML（交互看板 + 原生 A4 打印/PDF）+ 领域原生 Office + IM 决策速报 + 结构化 `data.json`**，确保在 Antigravity、WorkBuddy、Claude Code、Codex、Cursor 等任意智能体上交付同等高水准成品。

## 一、分析前需求澄清（有歧义时触发）

若用户仅提供企业名或宽泛需求（分析范围、可选穿透维度或分页预算尚不明确），调用 MCP 前先发一轮轻量澄清表单（每题首项内置 `(推荐)` 猜想；用户已明确需求则直接跳过）：

1. **分析深度与穿透范围（多选，未选即在交付物中彻底隐藏零空壳）**：`核心指标与全维画像（推荐）` / `L4 深度关联核验（单一专属 MCP 内化工具，推荐）` / `导出出版级 A4 PDF`
2. **明细采样分页预算（单选）**：`快速 1 页（默认初筛，--max-pages 1）` / `标准 5 页（推荐，兼顾规律与成本，--max-pages 5）` / `深度 20 页（全量深挖，--max-pages 20）`

## 二、跨智能体 V2 标准三步闭环（强制执行）

无论在何种宿主智能体中运行，均须通过内置脚本完成交付，**严禁跳过脚本手写简版交付物**（任意工作目录均可用 `python3 <SKILL_DIR>/scripts/...` 执行）：

### Step 1：MCP 采集、第一步数据清洗与领域建模（`collect_data.py`）

```bash
# 采集清洗并落盘 data.json（加 --build 可跳过 Step 2 一键直出成品；--dry-run 离线样例验通）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 1 \
  --output <输出目录>/data.json
```

- **MCP 回数第一步自动清洗**：去重、日期/金额格式归一、异常噪声标记与隔离，透明沉淀「数据问题发现以及处理方式」。
- **按需直隐**：传入 `--no-deep-probe` 等裁剪参数时，对应看板卡片、Excel Sheet 与速报章节彻底隐藏，零空壳。

### Step 2：宿主 AI 深度推理增强（推荐，非阻塞）

阅读 `<输出目录>/data.json` 后，宿主 AI 可发挥综合推理能力编写 `<输出目录>/ai_insights.json`（可选）：

```json
{
  "executive_highlights": [
    {"tone": "navy", "tag": "核心研判", "title": "精炼标题", "body": "含具体量化事实与业务判断"},
    {"tone": "warn", "tag": "重点关注", "title": "风险或边界提示", "body": "客观列出关键异常与核查要点"},
    {"tone": "ok", "tag": "行动建议", "title": "优先落地抓手", "body": "明确下一步商务或核验动作"}
  ]
}
```

> 若跳过 Step 2，不传 `--insights` 也能由内置领域模型直出完整高质成品，**绝不显示“草稿黄条”**。

### Step 3：一键编译全套 V2 交付物 + 质量门禁（`build_deliverables.py`）

```bash
python3 <SKILL_DIR>/scripts/build_deliverables.py \
  --input <输出目录>/data.json \
  --insights <输出目录>/ai_insights.json \
  --output-dir <输出目录> \
  [--pdf]
```

自动产出以下 V2 成品并执行 `verify_gate.py` 质检（返回 `"ok": true` 后才可交付）：
1. **单一旗舰双态 HTML**：顶部 2×2「核心决策研判摘要」+ 7 类结论性关键词语义高亮 + Bento 正式三段「口径与边界」+「数据问题发现以及处理方式」+ 领域专属可视化画布 + 离线首屏 SVG + 术语注释；原生支持 `@media print` 出版级 A4 打印与 `--pdf` 同源 PDF 导出。
2. **领域原生 Office 文件**：CRM/核查 Excel（`.xlsx`）及该域专属 Word（`.docx`）或 PPTX（`.pptx`）。
3. **IM 决策速报（`用工态势速报_<主体>.md`）**：企微/飞书群聊直发，关键词重点加粗。
4. **结构化数据包（`data.json`）**：保留完整清洗数据与 `quality_report`。

## 三、质量、文案与安全铁律

1. **正式口径与零甩锅**：口径直接列明「数据范围 / 参考依据 / 需要注意的点」；清洗统一命名为「数据问题发现以及处理方式」。严禁出现 `不能据此推断总体`、`明细含未完整采集的来源`、`MCP 回数质检与清洗`、`数据草稿`、`严禁将样本金额`。
2. **数值原精度与空值**：所有占比、持股与金额保留上游原始精度；`-` 表未披露，`0` 表真实为零。
3. **凭证与预算安全**：仅读取本 Skill 专属 `RECRUITMENT_MCP_URL` / `RECRUITMENT_MCP_TOKEN`（未设则自动回退本地 stdio），绝不打印任何密钥或签名。

详见 `references/deliverable-spec.md` 与 `references/mcp-tools-reference.md`（若存在）。
