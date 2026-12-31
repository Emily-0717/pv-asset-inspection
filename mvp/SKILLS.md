# Agent 与 Skill 说明（MVP 智能体 / 工具清单）

本文件是 `mvp/` 可运行原型的 **Agent 与 Skill 对照说明**：列出每个 Skill（可被调用的能力模块 / 工具）的**名称、代码位置、输入、输出、被哪个 Agent（或岗位流程）调用、对应 HTTP 接口与所需权限**。

> 术语口径：
> - **Agent（智能体）**：由一个入口接口驱动、按固定链路编排若干 Skill 完成一类任务的执行主体。
> - **Skill（工具 / 能力模块）**：`app/services/` 下一个职责单一、可被 Agent 或岗位流程调用的函数模块；每个 Skill 都有明确的入参、出参和权限边界。
> - 所有输出均为只读核对与建议，不预设根因、不承诺发电增益或收益；演示数据为原创合成数据。

---

## 1. Agent 清单

| Agent 编号 | Agent 名称 | 职责 | 入口接口 | 执行器（代码） | 调用的 Skill | 主要权限 |
|---|---|---|---|---|---|---|
| A1 | 知识问答 Agent（运维知识助手） | 围绕用户提问检索知识库、查询知识图谱，产出带来源引用的回答；未配模型时退化为原文摘录 | `POST /agent/ask` | `app/services/harness.py::Harness`（工具循环、步数预算、超时、轨迹落库） | `search_knowledge`、`wiki_lookup`、`model_gateway` | `agent:ask` |
| A2 | 异常分流 Agent（分流建议与闭环助手） | 对「晴天发电偏低」单元计算偏差与候选原因，挂载图谱证据，走安全审查 + 人工确认双卡点后导出只读草稿 | `POST /triage/advise`（不落库）、`POST /triage/decisions`（落库）、`.../safety`、`.../confirm`、`.../export` | `app/services/triage.py::advise`（规则判定）+ `app/services/decisions.py`（闭环状态机） | `triage_advise`、`decision_close_loop`、`wiki_lookup`（挂载证据） | `triage:advise`、`triage:confirm`、`decision:export` |
| A3 | 资产巡检闭环流程（岗位驱动的巡检链路） | 维护站/单元/组串/逆变器台账，创建与提交巡检任务，巡检问题自动生成缺陷并跟踪消缺闭环 | `/assets`、`/inspections`、`/defects` 系列接口 | `app/services/assets.py` | `asset_inspection` | `asset:read`、`asset:write`、`inspection:write` |

> 知识维护类 Skill（文档入库、图谱维护）由数据工程师 / 工程师岗位在控制台直接调用，不进入 A1 的模型工具白名单。

---

## 2. Skill 总览表

| Skill 名称 | 代码位置 | 输入（主要参数） | 输出（返回结构） | 调用方 | 对应接口 | 权限 |
|---|---|---|---|---|---|---|
| `search_knowledge` 知识库检索 | `app/services/rag.py::search`（命中结构 `Hit`，同文件） | `query:str`、`top_k:int`、`mode:fts/vector/hybrid`；上下文 `conn / settings / gateway / tenant_id` | `(hits, meta)`：`hits=[{chunk_id, doc_id, title, content, score, source}]`；`meta={mode, degraded, reason}` | A1 知识问答 Agent（Harness 工具循环）；也可由人直接调检索接口 | `POST /agent/ask`（间接）；`GET /knowledge/search` | `agent:ask` / `knowledge:read` |
| `wiki_lookup` 图谱节点查询 | `app/services/wiki.py::lookup` | `text:str`（原因/证据标签关键词）、`limit:int`、`tenant_id` | `[{node_id, kind, label, summary, props, ...}]` | A1 知识问答 Agent；A2 挂载候选证据；图谱看板 | `POST /agent/ask`（间接）；`GET /wiki/nodes/{id}/neighbors`、`GET /wiki/graph` | `agent:ask` / `wiki:read` |
| `rag_ingest` 文档入库建索引 | `app/services/rag.py::ingest` | `title:str`、`content:str`、`doc_type`、`source:str`、`version:str`、`synthetic:bool`、`principal` | `{doc_id, chunks:int, embedded:bool, degraded:bool}` | 知识维护流程（工程师岗位） | `POST /knowledge/docs` | `knowledge:write` |
| `wiki_manage` 图谱节点 / 边维护 | `app/services/wiki.py::create_node`、`create_edge` | 节点：`kind/label/summary/props`；边：`src_id/dst_id/relation/weight/evidence_id` | 节点对象 / 边对象 | 知识维护流程（工程师岗位） | `POST /wiki/nodes`、`POST /wiki/edges` | `wiki:write` |
| `triage_advise` 偏差与候选原因判定 | `app/services/triage.py::advise` | `unit_code:str`、`actual_kwh:float`、`theoretical_kwh:float`、`irradiance:float`、`alarms:list[str]`、`days_since_cleaning:int|None`、`shading_logged:bool`、`data_quality_ok:bool` | `{unit_code, deviation_ratio, severity, candidates:[{type, reason, evidence_ids, evidence_status, confidence, low_confidence, missing, rank}], threshold_version, status, note}` | A2 异常分流 Agent（`/triage/advise` 直接调用；`decision_close_loop.create` 内部复用） | `POST /triage/advise`；`POST /triage/decisions`（内部复用） | `triage:advise` |
| `decision_close_loop` 分流闭环（落库 / 审查 / 确认 / 导出） | `app/services/decisions.py::create`、`safety_review`、`confirm`、`export_markdown` | 落库：同 `triage_advise` + `created_by`；审查：`result:pass/block`、`note`；确认：`action:confirm/reject`、`note`；导出：`format:md` | 决策对象 `{decision_id, unit_code, deviation_ratio, severity, candidates, evidence_ids, threshold_version, status, safety_status, confirm_status, ...}`；导出：`{content:markdown 草稿, ...}` | A2 异常分流 Agent 双卡点闭环流程 | `POST /triage/decisions`、`POST /triage/decisions/{id}/safety`、`POST /triage/decisions/{id}/confirm`、`POST /triage/decisions/{id}/export` | `triage:advise` / `triage:confirm` / `decision:export` |
| `asset_inspection` 资产与巡检闭环 | `app/services/assets.py::create_asset`、`create_inspection`、`submit_inspection`、`list_assets`、`list_inspections`、`list_defects`、`close_defect` | 资产：`kind/label/parent_id/unit_code/capacity_kw`；巡检：`asset_id/scheduled_at/items`；提交：`results:[{name,result,severity,note}]`；消缺：`note/evidence_id` | 资产 / 巡检任务 / 缺陷对象；提交后返回自动生成的 `defects[]`；消缺返回更新后的缺陷 | A3 资产巡检闭环流程（巡检员 / 资产经理岗位） | `POST/GET /assets`、`POST/GET /inspections`、`POST /inspections/{id}/submit`、`GET /defects`、`POST /defects/{id}/close` | `asset:read` / `asset:write` / `inspection:write` |
| `metrics_summary` 指标口径汇总 | `app/services/metrics.py::summary` | 无入参（口径写死在代码 `METRICS`） | `{items:[{code,name,numerator,denominator,window,source,owner,status,value,unit}], collected, total, note}` | 看板 / 汇总流程（只读） | `GET /metrics/summary` | `metrics:read` |
| `model_gateway` 模型网关（对话 / 向量 / 预热） | `app/services/llm.py::ModelGateway`、`app/services/local_llm.py::LocalGateway` | 对话：`messages:list[dict]`；向量：`chunks:list[str]`；预热：无 | 聊天文本 `str`；向量 `list[list[float]]`；预热耗时 `latency_ms` | A1 知识问答 Agent（Harness）；`search_knowledge` 取 embedding | 间接调用；`GET /model/status`、`POST /model/warmup` | `agent:ask` |

---

## 3. 各 Agent 调用链与 Skill 输入输出详解

### 3.1 A1 知识问答 Agent（`POST /agent/ask`）

**链路**：入参校验 → `Harness.run` → 按模型配置选择路径（降级摘录 / 本地直答 / 工具循环）→ 调 `search_knowledge`、`wiki_lookup` 收集证据 → 模型网关生成回答 → 红线审查 → 引用与图谱链接落库。

**接口入参**（`schemas.py::AskIn`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `question` | str，2–2000 字 | 用户问题 |
| `top_k` | int，1–10，默认 5 | 最多召回条数 |
| `use_wiki` | bool，默认 true | 是否同时查询知识图谱 |

**Skill 调用关系**：

1. **`search_knowledge`**（`rag.search`）
   - 输入：`query=question`，`top_k`，`mode`（取 `config.rag.mode`）。
   - 输出：命中片段列表 + 检索元信息（`mode`：词法/向量/混合；`degraded`：是否退化为词法；`reason`：降级原因）。
   - 说明：FTS5 中文二元组分词；向量未配置时自动降级词法检索，不阻断主链路。

2. **`wiki_lookup`**（`wiki.lookup`）
   - 输入：`text=question`，`limit=3~5`。
   - 输出：标签 / 摘要模糊命中的图谱节点，用于补充原因—证据上下文。

3. **`model_gateway`**（`ModelGateway.chat` / `embed`）
   - 输入：对话消息列表；需要 embedding 时输入待向量化片段。
   - 输出：模型回答文本；`search_knowledge` 所需向量。
   - 说明：未配置模型时走 `_retrieval_only` 确定性摘录路径；本地小模型走 `_direct_answer`（给定资料 + 回答），不走 JSON 工具协议。

**接口出参**（`Harness.run`）：

| 字段 | 说明 |
|---|---|
| `run_id` | 本次问答运行 ID（落 `agent_runs`） |
| `answer` | 回答文本 |
| `citations` | 真实召回过的来源 `[{chunk_id, doc_id, title, score}]`（模型自报 id 不作数） |
| `wiki_links` | 关联图谱节点 `[{node_id, label}]` |
| `status` | `ok` / `degraded` / `insufficient_evidence` |
| `degraded` | 是否未启用大模型 |
| `trace` | 工具循环轨迹（步数、动作、工具名、参数、命中条数） |
| `model` | 实际使用模型名 |
| `latency_ms` | 耗时（毫秒） |

### 3.2 A2 异常分流 Agent（`/triage/*`）

**链路**：`triage_advise` 算偏差与候选 → 候选挂载图谱证据节点（`wiki_lookup` 取 `evidence_ids`）→ `decision_close_loop` 落库为 `pending_confirmation` → 安全审查卡点 → 人工确认卡点 → 只读草稿导出。

**Skill 1：`triage_advise`**（`triage.advise`）

- 输入（`schemas.py::TriageIn` / `DecisionIn`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `unit_code` | str，1–40 | 单元编号 |
| `actual_kwh` | float ≥ 0 | 实际发电量（kWh） |
| `theoretical_kwh` | float > 0 | 理论发电量（kWh） |
| `irradiance` | float ≥ 0，默认 700 | 辐照 |
| `alarms` | list[str] | 告警码列表 |
| `days_since_cleaning` | int ≥ 0 或 null | 距上次清洗天数 |
| `shading_logged` | bool | 是否存在遮挡台账记录 |
| `data_quality_ok` | bool | 数据质量标记是否正常 |

- 输出：偏差比例、严重分档（`normal/warn/alert`）、候选原因排序表；每个候选含类型、理由、图谱证据 `evidence_ids`、证据状态 `evidence_status`、置信度 `confidence`（无证据时为 `null`，不补数字）、是否低于置信下限 `low_confidence`、待补材料 `missing`、名次 `rank`；附带 `threshold_version` 与 `status=advisory_only`。

**Skill 2：`decision_close_loop`**（`decisions.py`）

| 子能力 | 函数 | 输入 | 输出 / 约束 |
|---|---|---|---|
| 落库 | `create` | 同 `triage_advise` + `created_by` | 决策对象，初始 `status=pending_confirmation`，不落任何「已确认」结论 |
| 安全审查 | `safety_review` | `result: pass/block`、`note`、审查人身份 | 更新 `safety_status`；`block` 立即降为 `safety_blocked`；仅安全专员 / 租户管理员可执行；已闭环 409 |
| 人工确认 | `confirm` | `action: confirm/reject`、`note`、确认人身份 | 按首位候选类型匹配允许角色；安全审查人与确认人不能为同一人；已闭环 / 安全未通过 409 |
| 导出草稿 | `export_markdown` | `format: md`、当前角色 | 未 `confirmed` 一律 409；清洗调度只能导出积灰类；返回带水印与免责声明的 markdown 只读草稿 |

### 3.3 A3 资产巡检闭环流程（`/assets`、`/inspections`、`/defects`）

**Skill：`asset_inspection`**（`assets.py`）

| 子能力 | 函数 | 输入 | 输出 |
|---|---|---|---|
| 登记资产 | `create_asset` | `kind(site/unit/string/inverter)`、`label`、`parent_id`、`unit_code`、`capacity_kw` | 资产对象；父节点必须同租户存在 |
| 建巡检任务 | `create_inspection` | `asset_id`、`scheduled_at`、`items:list[str]`（检查项名称） | 计划态巡检任务（`status=planned`） |
| 提交巡检 | `submit_inspection` | `results:[{name, result: ok/issue, severity, note}]` | 巡检结果；`issue` 项自动生成 `open` 缺陷；已提交不可覆盖 |
| 消缺闭环 | `close_defect` | `note`（必填说明）、`evidence_id`（可选） | 缺陷置 `closed`；重复关闭 409 |
| 查询台账 / 任务 / 缺陷 | `list_assets`、`list_inspections`、`list_defects` | 可选状态 / 编号过滤 | 对应对象列表 |

---

## 4. 权限与降级约定

- **默认拒绝**：未在角色能力表（`security.py::ROLE_POLICY`）登记的调用一律 403；跨租户读 / 写均被拒绝。
- **证据门槛**：图谱里没有对应原因节点时，候选 `confidence=null`、`evidence_status=insufficient`，不出伪置信度。
- **红线拦截**：回答命中「预计增发 / 可节省 / 增发百分比 / 节省金额」等收益承诺即判不合规并转人工，不做自动删句掩盖。
- **降级路径**：模型未配置走检索摘录；模型超时 / 返回不合规返回对应错误码并转人工；向量检索失败自动退化为词法检索。
- **阈值可配**：偏差分档、置信度下限、复核比例来自 `config.yaml` 的 `thresholds`，落库时带 `threshold_version`。

## 5. 相关文件

- 接口与权限总表：[`mvp/README.md`](README.md) 第 5 节「接口」
- 技术方案（架构、数据模型、权限、API、指标基线）：[`技术方案.md`](../技术方案.md)
- 部署与本地模型接入：[`DEPLOY.md`](DEPLOY.md)、[`OLLAMA.md`](OLLAMA.md)、[`STUDIO.md`](STUDIO.md)
