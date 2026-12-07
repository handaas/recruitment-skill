# 企业用工成本与商业态势分析 Skill（`recruitment-skill` V2）

> 基于 HandaaS 公开企业大数据 MCP，采用 **V2 高质量交付物驱动架构**，输出**单一旗舰双态 HTML（交互看板 + 原生 A4 打印/PDF）+ 领域原生 Office（.xlsx/.docx/.pptx）+ IM 决策速报 + `data.json`**，全面适配 Antigravity、WorkBuddy、Claude Code、Codex 与 Cursor。

## 一句话安装

```bash
pip install -r recruitment-skill/requirements.txt
# （可选）配置远端 MCP 专属环境变量；未配置时自动连接本地 handaas-mcp-server
export RECRUITMENT_MCP_URL="https://mcp.handaas.com/recruitment/recruitment_bigdata"
export RECRUITMENT_MCP_TOKEN="<你的专属令牌>"
```


> **令牌安全提示**：专属 `*_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，请勿写入 URL、代码仓库、日志或对话记录中，如发生泄露请立即轮换。
## 快速上手

### 1. 离线样例 5 秒验通（不消耗 MCP 额度）

```bash
python3 recruitment-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" --dry-run \
  --output-dir recruitment-skill/output/v2/dry_demo \
  --build
```

### 2. 真实分析三步闭环（含出版级 A4 PDF）

```bash
# Step 1: 采集、清洗与建模
python3 recruitment-skill/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 1 \
  --output recruitment-skill/output/v2/case1/data.json

# Step 2 (可选): 宿主 AI 基于 data.json 写入 ai_insights.json

# Step 3: 一键编译全套 V2 交付物 + 质量门禁（--pdf 同步导出 A4 PDF）
python3 recruitment-skill/scripts/build_deliverables.py \
  --input recruitment-skill/output/v2/case1/data.json \
  --output-dir recruitment-skill/output/v2/case1 \
  --pdf
```

### 3. 交付质量门禁复检

```bash
python3 recruitment-skill/scripts/verify_gate.py --dir recruitment-skill/output/v2/case1
```
