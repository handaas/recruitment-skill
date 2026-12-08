---
name: recruitment-skill
description: >-
  基于公开企业招聘岗位明细、招聘画像与工商年报参保人数数据的用工成本与组织态势分析工具，支持 5 大岗位族拆分、薪酬分位（P25/中位/P75/P90）与城市溢价对标、显性招聘预算测算，以及劳资争议与研发专利关联核对。
  输出交互式 HTML 看板（支持 A4 打印与 PDF 导出）、多工作表 Excel 测算台账、Markdown 摘要速报与结构化 data.json。
  触发词：招聘分析、用工成本、薪酬结构、招聘态势、岗位分布、参保人数、扩招信号、组织结构分析。
---

# 企业用工成本与商业态势分析（recruitment-skill）

基于公开招聘平台岗位明细、企业招聘统计、工商年报社保参保人数，结合按需关联的劳资争议与发明专利数据，量化评估目标企业的用工投入力度、基地布局与扩张节奏。

## 1. 适用业务场景

- **企业扩张与研发投入观察**：按研发与技术、销售与市场、制造与供应链、职能与运营、服务与支持 5 大岗位族拆分在招结构，观察研发或产线扩招先导信号。
- **薪酬结构与城市基地分工**：计算各岗位族及主要招聘城市的月薪 P25/中位数/P75/P90 与城市薪酬溢价，估算样本显性月度/年度招聘预算区间。
- **用工规模底座与合规核对**：对照工商年报社保参保人数锚点；按需核对劳动争议/劳务合同纠纷案由（仅限定劳资相关案由）与研发招聘热度对专利存量的匹配情况。

## 2. 支持的查询模式与命令参数示例

```bash
# 默认全维用工成本与组织态势分析（含社保底座及劳资/专利关联核对）并一键生成交付物
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 3 \
  --output-dir <输出目录> \
  --build

# 按城市、岗位关键词或发布日期本地过滤，并同步导出 PDF
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --city "深圳市" \
  --job-keyword "算法" \
  --date-start 2025-01-01 \
  --max-pages 5 \
  --output-dir <输出目录> \
  --build --pdf

# 可选参数：
#   --no-social-security   跳过社保参保与规模底座查询
#   --no-deep-probe        关闭劳资争议与专利匹配核对
#   --probe-top N          控制关联核对上限（默认 10）

# 离线样例验证（不消耗接口额度）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir <输出目录> \
  --build
```

已有 `data.json` 时可单独编译与复检：

```bash
python3 <SKILL_DIR>/scripts/build_deliverables.py --input <输出目录>/data.json --output-dir <输出目录> [--pdf]
python3 <SKILL_DIR>/scripts/verify_gate.py --dir <输出目录>
```

## 3. 交付物清单及用途

| 文件名 | 用途 |
| --- | --- |
| `用工成本与商业态势驾驶舱_<主体>.html` | 离线交互式 HTML 看板，展示岗位族预算模型、城市薪酬梯度、社保底座及劳资/专利核对，支持 A4 打印 |
| `用工成本测算与薪酬结构_<主体>.xlsx` | 6 工作表 Excel 台账（含 `用工成本与商业态势总览`、`岗位族成本拆解模型`、`城市用工梯度矩阵`、`社保与经营规模底座`、`组织结构与合规核对`（或 `组织岗位结构与薪资分位`）、`在招岗位薪酬原始明细`） |
| `用工态势速报_<主体>.md` | 适合管理层与业务团队同步的 Markdown 摘要 |
| `data.json` | 清洗后的结构化招聘与测算数据及 `quality_report` |
| `用工成本与商业态势驾驶舱_<主体>.pdf` | 传入 `--pdf` 时导出的 A4 PDF |

## 4. 数据口径与边界

- **显性预算边界**：样本显性月度/年度预算仅基于本次采集在招岗位标明的薪资区间推算，反映当期招聘投入强度，不等同于企业全员薪酬总额或实际录用人数。
- **社保与日期口径**：社保参保人数取自工商年报最新公示（通常滞后约半年）；数据源不保证按日期排序，日期窗口过滤基于已采集分页样本在本地执行。
- **因果劳资定级**：劳资风险仅依据劳动争议/劳务合同纠纷案由评定，不将一般商事诉讼混算为用工风险。
- **空值约定**：`-` 表示未披露，`0` 表示确认为零。

## 5. 运行依赖与配置说明

- **运行环境**：Python 3.10+、Node.js（预渲染离线 SVG 图表）；导出 PDF 需 Chromium 或 Playwright。执行 `pip install -r recruitment-skill/requirements.txt` 安装依赖。
- **服务配置**：远程模式配置专属环境变量 `RECRUITMENT_MCP_URL` 与 `RECRUITMENT_MCP_TOKEN`；未配置时自动连接本地 `handaas-mcp-server/recruitment-mcp-server/server/mcp_server.py`。
- **凭证安全**：令牌仅通过受控环境变量或客户端密钥设置注入，切勿提交到 Git 仓库、写入 URL 或打印到日志中。

详见 [交付物规范](references/deliverable-spec.md) 与 [接口参考](references/mcp-tools-reference.md)。
