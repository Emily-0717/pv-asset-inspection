# 晨曦光伏 · 知识增强分流 MVP

面向「晴天发电偏低」的**只读分流与排查辅助**最小可用版本：FastAPI 单进程 + SQLite 裸 SQL + 自建 Agent Harness + RAG + Wiki 知识图谱 + 多租户分层权限。

> 原创合成案例（energy-solar-01~04），不代表真实授权、业务执行或客户验收；不预设根因、不承诺发电增益或收益。

## 0. 项目速览（六件套）

| 项 | 内容 |
|---|---|
| 项目简介 | 面向「晴天发电偏低」的只读分流与排查辅助：偏差检测 → 候选原因 → 证据 → 安全审查 → 人工确认 → 只读草稿；带岗位登录、知识问答、资产巡检 |
| 运行步骤 | `pip install -r requirements.txt` → `python scripts\bootstrap.py` → `python run.py`（或 `.\start.ps1`），打开 `http://127.0.0.1:8010/login` |
| 依赖清单 | 见 `requirements.txt`：Python 3.12+、FastAPI、Uvicorn、Pydantic v2、httpx、PyYAML、pytest；无数据库/消息队列/前端构建依赖 |
| 部署地址 | https://solar-triage-mvp.onrender.com/login （Render 免费实例，15 分钟无访问会休眠，首次打开等 30–60 秒） |
| 测试方法 | `pytest`（23 用例）、`scripts\verify.py`（13 项自检）、`scripts\evaluate.py`（24 条评测）、`scripts\check_deploy.py`（线上 10 项） |
| 已知局限 | ① 免费实例休眠 + 临时磁盘，重启重建演示数据；② 演示口令公开，仅合成数据；③ 本地 4B 模型单次约 20–60 秒；④ 向量检索默认关闭（需 embedding 模型）；⑤ SQLite 单进程，多人并发写会锁 |

## 1. 六块能力

| 模块 | 实现 | 关键约束 |
|---|---|---|
| FastAPI | `app/main.py` + `app/routers.py`，统一 `{ok,data,error}` 信封 | 错误码集中在 `errors.py`，信封不泄漏堆栈 |
| Harness | `app/services/harness.py`：工具循环、步数预算、工具超时、轨迹落库 | 未配置模型时自动降级为"检索摘录"，仍给引用 |
| 知识库 | RAG（`rag.py`，SQLite FTS5 + 可选向量）+ Wiki 图谱（`wiki.py`）+ LLM（`llm.py`） | 中文二元组分词；引用只认真实 chunk_id |
| 资产巡检 | `assets.py` + `002_assets_decisions.sql`：站点/单元/组串/逆变器、巡检任务、缺陷闭环 | 提交巡检自动建缺陷；消缺必须写说明 |
| 分流闭环 | `decisions.py`：结论落库、安全审查、人工确认、只读导出 | 双卡点独立；同一人不能双签；未 confirmed 禁止导出 |
| 登录与角色 | `security.py` 会话令牌 + `login.html` / `console.html` | 角色不同则导航、待办、按钮不同；后端仍强制鉴权 |
| 指标与用户 | `services/metrics.py` + `/metrics/summary`；`/admin/users` | 12 项 T/R/C 口径全部标“待采集”；管理员可建人、改角色、停用 |
| 权限 | `security.py`：API Key + 角色能力表 + 租户隔离 | 默认拒绝；跨租户读/写均 403；提权路径被掐断 |

## 1.5 Agent 与 Skill 清单

系统由 3 个执行主体（Agent / 岗位流程）编排 9 个 Skill 模块。**每个 Skill 的名称、代码位置、输入、输出、被哪个 Agent 调用、对应接口与权限**，见独立说明文件 [SKILLS.md](SKILLS.md)。

| Agent / 流程 | 入口 | 调用的 Skill |
|---|---|---|
| A1 知识问答 Agent | `POST /agent/ask` | `search_knowledge`、`wiki_lookup`、`model_gateway` |
| A2 异常分流 Agent | `/triage/advise`、`/triage/decisions` 及审查 / 确认 / 导出 | `triage_advise`、`decision_close_loop`、`wiki_lookup` |
| A3 资产巡检闭环流程 | `/assets`、`/inspections`、`/defects` | `asset_inspection` |

| Skill | 功能 | 代码位置 |
|---|---|---|
| `search_knowledge` | 知识库检索 | `app/services/rag.py::search` |
| `wiki_lookup` | 图谱节点查询 | `app/services/wiki.py::lookup` |
| `rag_ingest` | 文档入库建索引 | `app/services/rag.py::ingest` |
| `wiki_manage` | 图谱维护 | `app/services/wiki.py` |
| `triage_advise` | 偏差与候选判定 | `app/services/triage.py::advise` |
| `decision_close_loop` | 分流闭环双卡点 | `app/services/decisions.py` |
| `asset_inspection` | 资产巡检缺陷闭环 | `app/services/assets.py` |
| `metrics_summary` | 指标口径汇总 | `app/services/metrics.py::summary` |
| `model_gateway` | 模型网关 | `app/services/llm.py`、`local_llm.py` |

## 2. 目录

```
mvp/
├── SKILLS.md             # Agent 与 Skill 清单（名称 / 输入 / 输出 / 调用方 / 接口 / 权限）
├── app/
│   ├── main.py            # 应用装配、中间件、异常处理
│   ├── routers.py         # 全部 HTTP 路由
│   ├── config.py          # config.yaml 加载与校验（含 thresholds）
│   ├── errors.py          # 错误码与 AppError
│   ├── response.py        # 统一信封
│   ├── db.py              # sqlite3 连接、建表、审计
│   ├── security.py        # RBAC 能力表、租户隔离
│   ├── schemas.py         # Pydantic v2 入参
│   ├── logging_conf.py    # JSON 行日志
│   ├── services/          # llm / rag / wiki / harness / triage / assets / decisions
│   ├── sql/001_init.sql   # 基础表
│   ├── sql/002_assets_decisions.sql  # 资产/巡检/缺陷/结论
│   └── static/wiki.html   # 单文件图谱视图
├── scripts/
│   ├── bootstrap.py       # 建库 + 合成样例数据（含资产树）
│   ├── verify.py          # 一键自检（13 项）
│   ├── evaluate.py        # 95% 口径离线评测
│   └── eval_cases.json    # 24 条合成标注样本
├── tests/test_api.py      # pytest：16 个用例
├── config.yaml            # 本地配置（演示默认关闭模型）
├── config.example.yaml    # 配置模板（环境变量注入）
└── run.py                 # 启动入口
```

## 3. 快速开始

```powershell
cd mvp
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

$env:SOLAR_DEMO_SEED = '1'
$env:SOLAR_DEMO_PASSWORD = '请替换为至少12位的强口令'
python scripts\bootstrap.py        # 建表 + 灌合成样例（首次必须显式给口令）
Remove-Item Env:SOLAR_DEMO_SEED, Env:SOLAR_DEMO_PASSWORD
python run.py                      # http://127.0.0.1:8010
```

打开登录页：`http://127.0.0.1:8010/login`。**系统不再提供固定演示口令，也没有一键登录卡片**；口令由 `SOLAR_DEMO_PASSWORD` 决定，演示账号用户名见下表。

| 用户名 | 角色 | 登录后能看到什么 |
|---|---|---|
| `asset` | 资产经理 | 全站结论、确认/否决、导出草稿 |
| `engineer` | 数据工程师 | 知识库维护、图谱、资产台账 |
| `inspector` | 巡检员 | 巡检任务、缺陷消缺、现场知识 |
| `clean` | 清洗调度 | 清洗类候选、排期建议 |
| `safety` | 安全专员 | 安全审查队列、审计日志 |
| `finance` | 财务经理 | 只读汇总，无业务写入 |
| `admin` | 租户管理员 | 用户管理 + 全部业务 |
| `platform` | 平台管理员 | 跨租户 |
| `viewer` | 只读访客 | 知识、问答、图谱 |

登录后导航只显示该角色有权限的页签；越权调用仍会被 403 拦下（前端隐藏 + 后端强制）。

接入本地 Ollama（数据不出域）：

```powershell
ollama serve && ollama pull qwen3:4b
$env:SOLAR_MVP_CONFIG = 'config.ollama.yaml'
python run.py            # http://127.0.0.1:8011
```

详见 [OLLAMA.md](OLLAMA.md)。线上（Render）调用本机 Ollama 的做法见该文档第 6 节：隧道 + `SOLAR_MODEL_*` 环境变量。

想在 ModelScope Studio 里跑**进程内本地模型**（不依赖 Ollama）：见 [STUDIO.md](STUDIO.md)，打包命令 `python scripts\build_studio.py`。

自检：

```powershell
python scripts\verify.py           # 预期最后一行：ALL CHECKS PASSED (13/13)
python -m pytest tests -q          # 预期：26 passed
python scripts\evaluate.py         # 预期：Top-1 准确率 100%（24 条合成样本）

# 线上部署后自检（7 项，含冷启动等待）
python scripts\check_deploy.py https://<你的服务名>.onrender.com
```

接入真实模型（可选）：把 `config.example.yaml` 里的 `${SOLAR_MODEL_*}` 配好环境变量后复制为 `config.yaml`；`embedding_model` 留空则只走 FTS。

## 4. 演示账号（仅合成环境）

| API Key | 角色 | 层级 | 能做什么 |
|---|---|---|---|
| `sk_platform_demo` | platform_admin | SaaS | 跨租户、建租户、建管理员 |
| `sk_admin_demo` | tenant_admin | L3 | 本租户管人、管知识、看审计 |
| `sk_asset_demo` | asset_manager | L3 | 确认分流建议、看汇总 |
| `sk_safety_demo` | safety_officer | L3 | 安全卡点、看审计 |
| `sk_clean_demo` | cleaning_dispatcher | L2 | 写清洗知识、确认清洗类 |
| `sk_engineer_demo` | data_engineer | L2 | 管数据与知识、建图谱 |
| `sk_inspector_demo` | inspector | L2 | 提交现场知识 |
| `sk_finance_demo` | finance_manager | L1 | 只读汇总 |
| `sk_viewer_demo` | viewer | L1 | 只读 + 问答 |
| `sk_other_demo` | viewer | L1 | 对照租户，用于隔离测试 |

请求头：`X-API-Key: sk_viewer_demo`。

## 5. 接口

| 方法 | 路径 | 权限 |
|---|---|---|
| POST | `/auth/login` | 匿名（用户名 + 口令） |
| POST | `/auth/logout` | 登录态 |
| GET | `/login` | 登录页（单文件 HTML） |
| GET | `/health` | 匿名 |
| GET | `/model/status` | agent:ask（探测模型服务连通性） |
| GET | `/auth/me` | 任意已登记角色 |
| POST | `/knowledge/docs` | knowledge:write |
| GET | `/knowledge/docs` | knowledge:read（可带 tenant，仅平台管理员） |
| GET | `/knowledge/search?q=` | knowledge:read |
| GET | `/knowledge/docs/{doc_id}` | knowledge:read（文档正文分块） |
| POST | `/model/warmup` | agent:ask（本地模型预热，未配模型时 503） |
| GET | `/metrics/summary` | metrics:read（12 项指标口径，全部待采集） |
| POST | `/wiki/nodes`、`/wiki/edges` | wiki:write |
| GET | `/wiki/nodes`、`/wiki/graph`、`/wiki/nodes/{id}/neighbors` | wiki:read |
| GET | `/wiki/view?api_key=` | wiki:read（单文件 HTML） |
| POST | `/agent/ask` | agent:ask |
| POST | `/triage/advise` | triage:advise（不落库） |
| POST | `/triage/decisions` | triage:advise（落库为 pending_confirmation） |
| GET | `/triage/decisions`、`/triage/decisions/{id}` | triage:advise |
| POST | `/triage/decisions/{id}/safety` | triage:confirm（仅安全专员） |
| POST | `/triage/decisions/{id}/confirm` | triage:confirm（按首位候选匹配角色） |
| POST | `/triage/decisions/{id}/export` | decision:export（必须 confirmed） |
| POST/GET | `/assets` | asset:write / asset:read |
| POST/GET | `/inspections` | inspection:write / asset:read |
| POST | `/inspections/{id}/submit` | inspection:write（自动建缺陷） |
| GET | `/defects` | asset:read |
| POST | `/defects/{id}/close` | inspection:write（必须写说明） |
| GET/POST/PATCH | `/admin/users` | admin:users |
| POST | `/admin/tenants` | admin:tenants |
| GET | `/audit` | audit:read |

示例：

```powershell
$h = @{ "X-API-Key" = "sk_viewer_demo" }
Invoke-RestMethod http://127.0.0.1:8010/knowledge/search?q=积灰怎么排查 -Headers $h
Invoke-RestMethod http://127.0.0.1:8010/agent/ask -Method Post -Headers $h `
  -ContentType "application/json" -Body '{"question":"积灰怎么排查"}'
```

浏览器打开图谱：`http://127.0.0.1:8010/wiki/view?api_key=sk_viewer_demo`

## 6. 实现要点

- **中文检索**：`unicode61` 会把连续汉字当一个 token，故入库与查询都做"逐字加空格"，查询再拆成二元组用 OR 交给 bm25。
- **证据门槛**：置信度只由"规则强度 × 证据"决定，图谱里没有对应原因节点时就返回 `confidence=null`、`evidence_status=insufficient`。
- **双卡点**：安全审查（safety_officer）与人工确认（按首位候选匹配角色）相互独立；同一人不能双签；未 `confirmed` 导出直接 409。
- **降级路径**：模型未配置走检索摘录；模型超时/返回不合规直接返回错误码并转人工；回答命中"预计增发/可节省"等词直接拦截。
- **阈值可配**：`config.yaml` 的 `thresholds` 决定偏差分档、置信度下限、复核比例，决策落库时带 `threshold_version`。
- **审计**：入库、建图、分流、过卡点、导出、建人、改角色全部落 `audit`，含 `before/after` 与 `request_id`。
- **合成隔离**：`synthetic_only=true` 时非 synthetic 文档写入返回 409。
- **资料自动入库**：`app/materials/*.html`（2026-12 更新的 7 份资料）启动建库时自动解析进知识库，问答可直接引用。
- **登录态**：`/auth/login` 签发 12 小时会话令牌，`Authorization: Bearer` 使用；`X-API-Key` 仍保留给脚本调用。

## 7. 已知边界

- 工单只生成 markdown 草稿，不自动派工、不回写任何系统；导出内容固定带水印与免责声明。
- 评测样本是 24 条合成标注，100% 只说明规则与标注自洽，不代表真实场景 95% 已达成。
- 向量检索为 Python 暴力余弦，规模上限由 `rag.max_scan` 控制，适合单站万级 chunk。
- 认证只有 API Key，无登录态与刷新；生产需接 IdP 或网关。
- 图谱视图为演示级放射布局，无拖拽与编辑。
