# 光伏发电与资产巡检

本仓库收录「光伏发电与资产巡检」项目从业务挖掘到可运行原型的完整过程：业务挖掘报告、四份访谈材料、现场调研记录、需求定义、技术方案，以及一个可运行的分流 MVP（FastAPI + SQLite + RAG + 知识图谱 + 双卡点权限）。

## 交付索引（按评审维度）

| 维度 | 对应内容 |
|---|---|
| 选题对应 | 仓库全部围绕「晴天发电偏低」异常分流与资产巡检：需求、方案、代码、测试同一主题 |
| 材料完整度 | 业务挖掘（[报告](<光伏发电与资产巡检-业务挖掘报告(1).md>)）· 访谈（[纪要](访谈纪要.md)、[问题库](业务发现访谈问题库.html)、[客户简报](客户简报.html)、[请求表](现状信息请求表.html)、[分工](利益相关者资料与分工.html)）· 现场调研（[记录](现场调研记录.md)）· 需求定义（[说明书](需求定义说明书.md)、[发现报告](<业务需求发现报告-晨曦光伏.md>)）· 技术方案（[md](技术方案.md)/[docx](技术方案.docx)） |
| 代码 / 原型 | `mvp/`：23 个 Python 文件、17 个 pytest 用例、13 项端到端自检、95% 离线评测脚本，单命令启动 |
| 更新迭代 | 最近提交见 [commits/main](https://github.com/Emily-0717/pv-asset-inspection/commits/main)，含 2026-12-02/03 的功能提交 |
| 过程索引 | [docs/过程文档索引.md](docs/过程文档索引.md) |

## 报告目录

| 文件 | 说明 |
| --- | --- |
| [光伏发电与资产巡检-业务挖掘报告(1).md](<光伏发电与资产巡检-业务挖掘报告(1).md>) | 业务挖掘报告：任务 1–3 的理解与结论、基线假设与项目章程草案 |
| [晨曦光伏-晴天发电少，天气不是原因-四份可核对资料.html](<晨曦光伏-晴天发电少，天气不是原因-四份可核对资料.html>) | 晴天发电异常的四份可核对资料整理（可直接用浏览器打开或打印） |
| [综合安全报告（2026-12-17）](<docs/security/pv-asset-inspection_综合安全报告.md>) | SBOM、SCA、OpenSSF Scorecard 与整改建议；Word 版、合并 SBOM 与评估证据见 [docs/security/](docs/security/) |

## 访谈与需求材料

| 文件 | 编号 | 说明 |
| --- | --- | --- |
| [客户简报.html](客户简报.html) | energy-solar-01 | 客户提出的问题、项目目标与范围、六角色诉求（尚不等于确认需求） |
| [现状信息请求表.html](现状信息请求表.html) | energy-solar-02 | 按角色索取的处理记录、输入输出、交接与权限，全部条目为待索取 |
| [业务发现访谈问题库.html](业务发现访谈问题库.html) | energy-solar-03 | 六角色访谈提纲：目标、流程、异常、权限、验收、反馈 |
| [利益相关者资料与分工.html](利益相关者资料与分工.html) | energy-solar-04 | 六角色公开资料、核对重点与协作要求（审批权待访谈确认） |
| [业务需求发现报告-晨曦光伏.md](<业务需求发现报告-晨曦光伏.md>) | — | 基于 36 条事实的需求发现报告：6 个待验证假设、四来源收敛、缺口清单、事实索引 |

## 测试与协作证据

| 文件 | 说明 |
| --- | --- |
| [测试工具使用报告.md](测试工具使用报告.md) | pytest 17 passed、端到端 13/13、95% 离线评测 24/24 的真实执行记录与命令 |
| [docs/PR截图/](docs/PR截图/) | 提交记录截图（commit log）与 Issue #2 协作截图 |
| [docs/contribution/](docs/contribution/) | 开源协作过程记录（Issue 原文与 Word 版） |


## 技术方案与 MVP

| 路径 | 说明 |
| --- | --- |
| [技术方案.md](技术方案.md) | 分流辅助智能体的技术方案（架构、数据模型、权限、API、指标基线） |
| [技术方案.docx](技术方案.docx) | 同一方案的 Word 版，便于评审打印 |
| [对话提示词.md](对话提示词.md) | 需求提示词与复用版提示词 |
| [mvp/](mvp/) | 可运行 MVP：岗位登录 + 角色化工作台 + 知识问答 + FastAPI + SQLite + RAG（FTS5）+ Wiki 图谱 + 资产巡检 + 双卡点分流 + 多租户权限；支持本地 Ollama（[OLLAMA.md](mvp/OLLAMA.md)） |
| [mvp/SKILLS.md](mvp/SKILLS.md) | **Agent 与 Skill 清单**：各 Skill 名称、代码位置、输入、输出、被哪个 Agent 调用、对应接口与权限 |

## Agent 与 Skill 概览

MVP 内有 3 个执行主体（Agent / 岗位流程），编排 9 个职责单一的 Skill（能力模块）。完整的输入输出字段、调用链与权限对照见独立说明文件 [mvp/SKILLS.md](mvp/SKILLS.md)。

| Agent / 流程 | 职责 | 入口 | 调用的 Skill |
|---|---|---|---|
| A1 知识问答 Agent | 检索知识库 + 查询图谱，产出带来源引用的回答 | `POST /agent/ask` | `search_knowledge`、`wiki_lookup`、`model_gateway` |
| A2 异常分流 Agent | 偏差与候选原因判定，双卡点审查后导出只读草稿 | `/triage/advise`、`/triage/decisions` 及审查 / 确认 / 导出接口 | `triage_advise`、`decision_close_loop`、`wiki_lookup` |
| A3 资产巡检闭环流程 | 资产台账、巡检任务、缺陷消缺闭环 | `/assets`、`/inspections`、`/defects` | `asset_inspection` |

| Skill 名称 | 功能 | 代码位置 | 调用方 |
|---|---|---|---|
| `search_knowledge` | 知识库检索（FTS5 / 向量 / 混合） | `mvp/app/services/rag.py::search` | A1 |
| `wiki_lookup` | 知识图谱节点查询 | `mvp/app/services/wiki.py::lookup` | A1、A2 |
| `rag_ingest` | 文档入库建索引 | `mvp/app/services/rag.py::ingest` | 知识维护流程 |
| `wiki_manage` | 图谱节点 / 边维护 | `mvp/app/services/wiki.py::create_node/create_edge` | 知识维护流程 |
| `triage_advise` | 偏差与候选原因判定 | `mvp/app/services/triage.py::advise` | A2 |
| `decision_close_loop` | 分流落库 / 安全审查 / 人工确认 / 导出 | `mvp/app/services/decisions.py` | A2 |
| `asset_inspection` | 资产与巡检缺陷闭环 | `mvp/app/services/assets.py` | A3 |
| `metrics_summary` | 指标口径汇总（只读） | `mvp/app/services/metrics.py::summary` | 看板 / 汇总流程 |
| `model_gateway` | 模型对话 / 向量 / 预热网关 | `mvp/app/services/llm.py`、`local_llm.py` | A1、检索 |

MVP 启动与自测：

```powershell
cd mvp
python -m venv .venv && .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
$env:SOLAR_DEMO_SEED='1'
$env:SOLAR_DEMO_PASSWORD='请替换为至少12位随机强口令'
python scripts\bootstrap.py
Remove-Item Env:SOLAR_DEMO_SEED
Remove-Item Env:SOLAR_DEMO_PASSWORD
python run.py          # http://127.0.0.1:8010
python scripts\verify.py   # 预期 ALL CHECKS PASSED (9/9)
```

> 全站为原创合成数据，不代表真实授权、业务执行或客户验收；系统不预设根因，不承诺发电增益或收益。


## 背景

业务机会并非直接“做一个 AI 识别积灰/遮挡的模型”，而是在晴天发电量偏低事件中，建立可核对的异常分流与排查辅助能力，降低手工排查的时效与返工。最终原因需由访谈和运行记录核实，当前报告中的基线与角色均为待确认草案。

## 使用方式

- Markdown 报告可直接在 GitHub 中阅读；
- HTML 资料可下载后用浏览器打开，页面已适配打印。

## 状态

报告导出时间：2026-11-05；阶段状态：未确认（待样本与访谈回填）。
