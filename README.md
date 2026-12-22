# 企业用工成本与商业态势分析（recruitment-skill）

基于公开招聘岗位明细、招聘统计画像、多年度工商年报参保人数、专利统计与司法涉诉风险画像的用工态势分析工具，支持**单企全维剖析（`enterprise`）**、**多企人才与薪酬对标（`--compare`）**及**企业经营脉搏先行监测（`--mode pulse`）**三大场景，按场景规范精准输出离线交互式 HTML 看板（含离线 SVG、筛选/CSV 导出与原生 `@media print` A4 打印）、机构级可编辑 Word 专报（内嵌高清 2x 图谱与彩色数据洞察）与结构化 `data.json`。

## 一句话安装

### 给智能体的一句话安装指引（旷湖 SKILL 平台）

将下方整段复制给你的 AI 智能体，仅替换最后一行的 Token 即可完成安装、配置并按需正式执行真实查询：

```text
请帮我安装并配置 recruitment-skill：
1. 阅读并遵循本 Skill 的 SKILL.md 与 README.md，仓库地址按网络环境二选一：
   国外环境：https://github.com/handaas/recruitment-skill
   国内环境：https://gitee.com/handaas/recruitment-skill
   按当前环境规范安装到实际包含 SKILL.md 的目录；保留已有配置，不默认全局注册。
2. 使用旷湖 SKILL 平台在线 MCP：配置 RECRUITMENT_MCP_URL（默认地址 https://mcp.handaas.com/recruiting/recruiting_bigdata，平台返回地址优先）；不部署本地 MCP，不索要 INTEGRATOR_ID / SECRET_ID / SECRET_KEY。
3. 将下方提供的完整 RECRUITMENT_MCP_TOKEN 仅作为本 Skill 专属环境变量 RECRUITMENT_MCP_TOKEN 注入运行 Python 的进程，不要配置或复用其他共享或跨 Skill 令牌变量；环境变量必须真正到达该进程，原样保留逗号等字符，不拆分、不解码、不放进 URL、不手动加 Bearer，不写入仓库、README、SKILL.md、示例配置、报告或终端历史，也不回显 Token 或原始鉴权错误。
4. 按本指引正式执行真实查询：使用 collect_data.py --live --build 按业务场景生成 离线交互 HTML 看板、Word 专报（.docx）、结构化 data.json，并通过 verify_gate.py 完成交付质量验收。安装依赖后在 Skill 目录运行 scripts/install_charts.py 校验离线 ECharts（隔离网络可用 --from-dir 指定本地资源目录），生成离线图表需要 Node.js，Word 高清图谱嵌入需本机可用 Chromium / Chrome / Edge。
5. 仅返回脱敏结果：安装目录、服务连接与工具元数据状态、真实查询数据范围与交付文件路径；缺少地址或 Token 时明确指出缺失项。

RECRUITMENT_MCP_TOKEN：<在此粘贴本人在旷湖 SKILL 平台获取的 recruitment-skill 专属完整 Token>
```

### 命令行手动安装与环境变量配置

```bash
python3 -m pip install -r recruitment-skill/requirements.txt
python3 recruitment-skill/scripts/install_charts.py

# （可选）配置远程在线 MCP 服务地址与专属令牌；未配置时自动连接本地 handaas-mcp-server
export RECRUITMENT_MCP_URL="https://mcp.handaas.com/recruiting/recruiting_bigdata"
export RECRUITMENT_MCP_TOKEN="<你的专属令牌>"
```

独立检出时从 Skill 根目录运行同一组命令，路径去掉前面的 `recruitment-skill/` 前缀即可。隔离网络可用 `python3 scripts/install_charts.py --from-dir <本地图表资源目录>` 校验并安装 ECharts 及许可证；图表生成和成品查看均支持离线。

> **令牌安全提示**：专属 `RECRUITMENT_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 运行环境与接入说明

- **运行依赖**：Python 3.10+（核心依赖见 [requirements.txt](requirements.txt)）；Node.js（推荐当前 LTS，用于本地 ECharts 静态 SVG 预渲染及 HTML 内联脚本校验；查看已生成成品无需 Node.js）；Word 专报依赖 `python-docx` 与 `Pillow`（本地生成 A4 场景封面插图），2x 高清图表通过 Playwright Chromium 或本机 Chrome / Edge 确定性软件渲染；若尚未安装浏览器，可执行 `python3 -m playwright install chromium`。
- **远程在线接入（推荐）**：在运行 Python 的进程中注入 `RECRUITMENT_MCP_URL` 与 `RECRUITMENT_MCP_TOKEN`（连接 `mcp.handaas.com` 官方域名时，鉴权查询参数由 `scripts/mcp_client.py` 自动装配，调用方切勿将令牌拼入 URL）；客户端直接读取进程环境变量，不从 Skill 目录配置文件读取密钥。接入后可运行 `python3 scripts/validate_config.py --allow-placeholders` 与 `python3 scripts/mcp_client.py ping` 核验连通与工具元数据。
- **本地 STDIO 联调（可选）**：未配置远程 URL 时，通过 `scripts/mcp_server_wrapper.py` 自动拉起相邻仓库 `handaas-mcp-server` 下的专属服务；网关凭据保留在服务端 `.env` 中（可用 `HANDAAS_MCP_SERVER_ROOT` 与 `HANDAAS_UNIFIED_ENV` 指定路径），本 Skill 不读取、不复制、不打印密钥。
- **查询边界与质量口径**：传入 `--dry-run` 仅使用离线样例验证链路、不消耗接口额度；传入 `--live` 时将发起真实业务查询。所有示例命令中的 `output/` 路径均为本机输出目录，不包含在远端 Git 仓库中；`data.json` 在 `data_source.quality_report` 中分列章节覆盖率（`section_coverage_pct`）、各范围明细覆盖（`detail_coverage`）与字段完整率（`field_completeness`），并在 `data_source.call_usage` 记录调用统计与 `BILLING_UNKNOWN` 保护状态；分页与断点环境变量支持 `HANDAAS_TAIL_PAGES`（0–10，调整满足条件时的尾页补采上限）、`HANDAAS_STRATIFIED_PAGES=1`（超百页大样本场景按位置分段抽样）、`HANDAAS_CHECKPOINT_BATCH`（同自然日同条件复用已校验分页断点，存放在本机 `output/.page-checkpoints/`）。
- **Word 跨平台版式与零截断门禁**：Word 专报采用场景化 A4 全出血封面、跨平台无衬线字体回退链（`微软雅黑` → `PingFang SC` / `Noto Sans CJK SC`，避免 macOS/Linux 字体变形）与分句完整性保护；每次构建由 `scripts/verify_gate.py` 自动核验文件组合、图文一致、括号闭合、无截断残尾与零内部工程术语泄露。

## 快速上手

### 1. 环境检查与离线样例验通（不消耗接口额度）

```bash
python3 recruitment-skill/scripts/validate_config.py --allow-placeholders

# 单企模式 / 多企对标 / 经营脉搏 均支持 --dry-run
python3 recruitment-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" --dry-run \
  --output-dir recruitment-skill/output/dry_demo --build
```

### 2. 三大实战业务模式（真实数据）

```bash
# 1) 单企全维用工成本与商业态势（默认多页采样 6 页 + 司法近期和历史记录）
python3 recruitment-skill/scripts/collect_data.py \
  --enterprise "华为技术有限公司" --live --max-pages 6 \
  --output-dir recruitment-skill/output/recruit_huawei --build

# 2) 多企人才扩张与薪酬竞争力横向对标（P25/P50/P75/P90 + 岗位族 + 专利密度 + 风险记录核查）
python3 recruitment-skill/scripts/collect_data.py \
  --compare "比亚迪股份有限公司,华为技术有限公司,宁德时代新能源科技股份有限公司" \
  --live --max-pages 4 \
  --output-dir recruitment-skill/output/recruit_compare_ev --build

# 3) 企业经营脉搏与用工健康度先行监测（招聘动能 × 多年度社保 × 专利曲线 × 近期和历史司法记录）
python3 recruitment-skill/scripts/collect_data.py \
  --enterprise "比亚迪股份有限公司" --mode pulse --live --max-pages 6 \
  --output-dir recruitment-skill/output/recruit_pulse_byd --build

# 基于已有 data.json 重编译与交付检查
python3 recruitment-skill/scripts/build_deliverables.py \
  --input recruitment-skill/output/recruit_compare_ev/data.json \
  --output-dir recruitment-skill/output/recruit_compare_ev
python3 recruitment-skill/scripts/verify_gate.py recruitment-skill/output/recruit_compare_ev
```

需要比较大规模职位库的薪酬样本时，可设置 `HANDAAS_STRATIFIED_PAGES=1`。该开关用于多企薪酬对标，以及单企 `--question "全历史薪酬分布" --max-pages 6` 一类未指定筛选条件或目标条数的查询。来源至少有 100 页、预算至少为 3 页，且首批发布日期有序或集中在同一天时，在原页数预算内分散采样。取样窗口限于前 10,000 条中的完整页，窗口外条数会单独列明。只按结果位置取样，不预设后续页面的日期顺序。口径列出实际采样页和样本日期跨度，跨度内可能有未采集时段。普通单企查询、时间窗口、目标条数和经营脉搏沿用各自的采集方式。

可用 `--job-strata publication-month` 按发布月份归集样本，`--job-strata city` 按工作城市归集，或用 `--job-strata publication-month-city` 查看两者的交叉分组。启用后在结果前 10,000 个位置内取样，遵守每家企业的 `--max-pages`。各组按返回字段统计实际获取的去重岗位，无法核对的日期和城市单列。支持岗位明细、多企对标及经营脉搏。该入口与固定样本条数互斥。

要在原有分段内增加样本，可设置 `--job-strata publication-month-city --job-position-bands 20 --max-pages 40 --page-size 50`。在前 200 页可用且披露量大于 2,000 条时，固定 20 段，优先采首段首页和其余各段中部页，再补各段末页。结果保留分段、页码及实际采纳情况。岗位来源未提供可按发布日期或城市直接过滤的参数，月份和城市的统计范围为已获取的样本。

## 模式专属交付物清单

**HTML 阅读顺序**　用工成本报告先列职位检索量、岗位样本与城市分布。招聘动态将公开在招人数与年报参保人数分列，注明主体及年份。多家企业比较按相同招聘范围排列岗位、人数和薪酬，避免把在招人数写成新增员工。

| 文件类型 | 单企默认模式（`enterprise`） | 多企对标模式（`compare`） | 经营脉搏模式（`pulse`） |
| --- | --- | --- | --- |
| 交互式 HTML 看板 | `用工成本与商业态势驾驶舱_<主体>.html` | `多企人才与薪酬对标看板_<主体>.html` | `经营脉搏与用工健康度看板_<主体>.html` |
| Word 机构专报（`.docx`） | `企业用工成本与商业态势专报_<主体>.docx` | `多企人才扩张与薪酬竞争力专报_<主体>.docx` | `企业经营脉搏与用工健康专报_<主体>.docx` |
| 结构化数据包 | `data.json` | `data.json` | `data.json` |

> 注：默认不再输出 `.xlsx`、`.md` 速报与 `.pdf`（交互式 HTML 看板内置实时筛选导出 CSV 与 `@media print` A4 打印）。Word 报告包含 A4 封面、数据洞察、高清图表和口径附录。编译时运行 `verify_gate.py` 检查交付文件及指标一致性，并运行 `node --check` 检查 HTML 内联脚本。

### 快速查看示例交付物

全部业务场景示例成品已整理在 [examples/README.md](examples/README.md)，点击下方链接可直接快速查看：

| 示例场景 | 模式 | 快速查看 |
| --- | --- | --- |
| 比亚迪 vs 华为 vs 宁德时代 多企人才扩张与薪酬竞争力对标报告 | `compare` | [HTML](examples/recruit_compare_ev/多企人才与薪酬对标看板_比亚迪_vs_华为_vs_宁德时代.html) · [Word](examples/recruit_compare_ev/多企人才扩张与薪酬竞争力专报_比亚迪_vs_华为_vs_宁德时代.docx) · [JSON](examples/recruit_compare_ev/data.json) · [说明](examples/recruit_compare_ev/README.md) |
| 华为技术有限公司 招聘大数据报告 | `enterprise` | [HTML](examples/recruit_huawei/用工成本与商业态势驾驶舱_华为技术有限公司.html) · [Word](examples/recruit_huawei/企业用工成本与商业态势专报_华为技术有限公司.docx) · [JSON](examples/recruit_huawei/data.json) · [说明](examples/recruit_huawei/README.md) |
| 比亚迪股份有限公司 企业经营脉搏与用工健康度先行监测报告 | `pulse` | [HTML](examples/recruit_pulse_byd/经营脉搏与用工健康度看板_比亚迪股份有限公司.html) · [Word](examples/recruit_pulse_byd/企业经营脉搏与用工健康专报_比亚迪股份有限公司.docx) · [JSON](examples/recruit_pulse_byd/data.json) · [说明](examples/recruit_pulse_byd/README.md) |

## 目录结构与延伸阅读

```text
recruitment-skill/
├── README.md                      # 安装、配置与使用指南
├── PRODUCT_README.md              # 面向业务用户的产品介绍与场景说明
├── SKILL.md                       # 智能体使用契约、场景路由与写作规范
├── requirements.txt               # 本 Skill 独立运行依赖
├── agents/openai.yaml             # 智能体元数据定义
├── assets/config.example.json     # 脱敏示例配置
├── examples/                      # 业务场景示例交付物与说明（见 examples/README.md）
├── references/
│   ├── deliverable-spec.md        # 交付物规范与数据口径
│   └── mcp-tools-reference.md     # MCP 工具参考 — recruitment-mcp-server
└── scripts/
    ├── collect_data.py            # 数据采集、清洗、建模与 data.json 生成
    ├── build_deliverables.py      # 按场景清单离线编译交付物
    ├── verify_gate.py             # 交付物结构、图文、零截断与防泄露门禁
    ├── install_charts.py          # 离线 ECharts 校验与安装
    ├── mcp_client.py              # 专属单域 MCP 客户端
    ├── validate_config.py         # 环境与配置自检
    └── mcp_server_wrapper.py      # 本地 STDIO 服务安全启动器
```

- [使用流程、意图路由与执行契约（SKILL.md）](SKILL.md)
- [产品介绍与业务场景说明（PRODUCT_README.md）](PRODUCT_README.md)
- [业务场景示例交付物总览（examples/README.md）](examples/README.md)
- [`recruitment-skill` 交付物规范与数据口径](references/deliverable-spec.md)
- [MCP 工具参考 — recruitment-mcp-server](references/mcp-tools-reference.md)
