# 企业用工成本与商业态势分析（recruitment-skill）

基于公开招聘岗位明细、招聘统计与工商年报参保人数数据的用工成本分析工具，输出交互式 HTML 看板、6 工作表 Excel 测算台账、Markdown 摘要速报与结构化 `data.json`。

## 一句话安装

```bash
pip install -r recruitment-skill/requirements.txt
# （可选）配置远程服务专属环境变量；未配置时自动连接本地 handaas-mcp-server
export RECRUITMENT_MCP_URL="https://mcp.handaas.com/recruitment/recruitment_bigdata"
export RECRUITMENT_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `RECRUITMENT_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 快速上手

### 1. 环境检查与离线样例验通（不消耗接口额度）

`--dry-run` 仅使用内置示例数据验证脚本与输出流程，不调用真实数据接口：

```bash
python3 recruitment-skill/scripts/validate_config.py --allow-placeholders
python3 recruitment-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir recruitment-skill/output/dry_demo \
  --build
```

### 2. 真实企业用工分析（含可选 PDF）

```bash
python3 recruitment-skill/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 3 \
  --output-dir recruitment-skill/output/case1 \
  --build --pdf

# 基于已有 data.json 重编译与质量复检
python3 recruitment-skill/scripts/build_deliverables.py \
  --input recruitment-skill/output/case1/data.json \
  --output-dir recruitment-skill/output/case1 \
  --pdf

python3 recruitment-skill/scripts/verify_gate.py --dir recruitment-skill/output/case1
```

## 交付物清单

| 文件 | 用途 |
| --- | --- |
| `用工成本与商业态势驾驶舱_<主体>.html` | 离线交互式用工看板（内嵌 SVG 图表，支持 A4 打印） |
| `用工成本测算与薪酬结构_<主体>.xlsx` | 6 工作表 Excel 测算台账（总览、岗位族成本、城市梯度、社保底座、组织合规核对与岗位原始明细） |
| `用工态势速报_<主体>.md` | 精简 Markdown 摘要速报 |
| `data.json` | 清洗后的结构化招聘与用工数据及 `quality_report` |
| `用工成本与商业态势驾驶舱_<主体>.pdf` | 传入 `--pdf` 时导出的 A4 PDF |
