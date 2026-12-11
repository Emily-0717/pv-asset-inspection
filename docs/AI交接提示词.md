# 交给下一个 AI 的交接提示词

> 用法：把下面「提示词正文」整段复制给另一个 AI 即可；仓库与资料都在 GitHub 上，它应当先读仓库再动手。

---

## 提示词正文

你是一名资深 AI 应用工程师。请接手一个已经在运行的项目，继续做增量改进。**先读仓库、再动手**，不要重写、不要换框架。

### 1. 项目是什么

「光伏发电与资产巡检」——晨曦光伏「晴天发电偏低」异常分流辅助智能体（代号 solar-triage）。它不是积灰识别模型，也不是自动处置系统，而是：把一次发电偏差拆成候选原因（积灰 / 遮挡 / 限功率 / 数据质量 / 其他），每条候选给证据编号、置信度、待补材料，经**安全审查**与**人工确认**后，输出只读的排查建议草稿。

项目含岗位登录、角色化工作台、知识问答（RAG + 可选模型）、知识图谱、资产巡检与缺陷闭环、双卡点分流。数据全部为合成训练案例（energy-solar-01~04），不代表真实业务。

### 2. 仓库与资料（都在仓库里）

- 仓库：`https://github.com/Emily-0717/pv-asset-inspection`（分支 `main`）
- 代码目录：`mvp/`（所有应用代码、测试、Dockerfile、部署文档都在这里）
- 线上演示：`https://solar-triage-mvp.onrender.com/login`（Render 免费实例，会休眠；演示口令 `demo1234`）
- 必读资料（按顺序）：
  1. `README.md`（仓库总览、交付索引）
  2. `docs/过程文档索引.md`（五类过程文档的入口）
  3. `业务需求发现报告-晨曦光伏.md`（36 条事实 → 6 个待验证假设）
  4. `需求定义说明书.md`（15 条功能需求、8 条非功能需求、验收与停止条件）
  5. `技术方案.md`（架构、数据模型、权限、API、指标基线）
  6. `mvp/README.md`（运行与接口）
  7. `mvp/OLLAMA.md`（本地/线上接 Ollama）
  8. `mvp/DEPLOY.md`（部署与 000 排查）
  9. `测试报告/自测报告_f25011308_陆文雨.docx`（八方面测试记录、缺陷清单）
- 知识库原始资料：`mvp/app/materials/*.html`（7 份 2026-12 更新资料，启动时自动解析入库）

### 3. 硬性技术约束（不可替换）

- 语言 Python 3.11+（代码兼容 3.11；容器用 3.12，本地可能是 3.14）
- Web：FastAPI + Uvicorn，**单进程**；不引入 Celery / Redis / Kafka
- 校验：Pydantic v2
- 存储：SQLite + 标准库 `sqlite3` **手写 SQL，不用 ORM**；建表/变更用 `app/sql/*.sql`，启动按序执行
- 模型：OpenAI 兼容 `/chat/completions`，httpx 直连；`base_url`、`api_key`、`model`、超时、重试全部来自 `config.yaml` 或环境变量
- 测试：pytest
- 日志：标准库 logging，JSON 行
- 前端：**不允许构建工具**，只允许 FastAPI 返回单文件 HTML（现有 `login.html`、`console.html`、`wiki.html`，原生 JS）
- 禁止引入：LangChain / LlamaIndex、向量数据库、消息队列、ORM、前端构建工具，以及清单外的新依赖（唯一例外是配置必需的 PyYAML）。**要加依赖必须先说明理由并等确认。**

### 4. 模型接入规则

- 默认 `model.base_url/api_key/model` 为空 → 模型关闭，问答走“检索摘录”降级，服务仍可用。
- 本地：`mvp/config.ollama.yaml`，`http://127.0.0.1:11434/v1`，模型 `qwen3:4b`，`disable_thinking: true`，超时 180s、重试 0。
- 线上：Render 环境变量 `SOLAR_MODEL_BASE_URL`、`SOLAR_MODEL_API_KEY`、`SOLAR_MODEL_NAME`，可选 `SOLAR_MODEL_TIMEOUT`、`SOLAR_MODEL_MAX_RETRIES`、`SOLAR_MODEL_NO_THINK`。
- 失败即降级：超时/返回不合规/无证据 → 返回错误码转人工，**不得编造，不得猜一个最可能原因**。
- 回答不得出现“预计增发 X%”“可节省 Y 元”；无召回时必须明确说“知识库中没有检索到足够依据”。

### 5. 数据与安全红线

1. 对生产系统只读，不写回；工单/清洗建议只生成草稿；
2. 原始发电数据、组件明细、客户信息不外发；默认只传聚合特征，明细外发需逐次授权留痕；
3. 合成数据 `synthetic=1`，`synthetic_only` 开启时拒绝真实文档入库；
4. 审计留痕：谁、何时、改了什么、原值是什么；留存配置 ≥180 天（**清理任务尚未实现**，是已知缺口）；
5. 对外输出不含真实人名、精确坐标、合同金额；合成数据必须带 `SYNTHETIC` 标识。

### 6. 权限与流程规则

- 角色能力表在 `mvp/app/security.py` 的 `ROLE_POLICY`；未登记角色一律拒绝，不做“先放行后补权限”。
- 六个业务角色：资产经理（确认/否决、导出）、巡检员（证据、巡检、消缺）、清洗调度（清洗类确认）、数据工程师（数据/知识）、安全专员（安全审查、审计）、财务经理（只读口径）；另有 `tenant_admin` / `platform_admin`。
- **双卡点独立**：安全审查与人工确认是两个卡点，任一未过，结论只能标“仅供人工参考”，导出返回 409。
- **同一人不能双签**（既安全审查又业务确认）。
- 确认角色按“首位候选类型”匹配：积灰→清洗调度、限功率→资产经理、遮挡→巡检员、数据质量→数据工程师、其他→资产经理。
- 任何结论必须挂 ≥1 条 `evidence_id`；无证据不出置信度。
- 统一响应 `{"ok","data","error":{"code","msg"}}`；错误码集中在 `mvp/app/errors.py`。

### 7. 当前已实现（不要重复造）

- 登录：`POST /auth/login`（12 小时会话令牌，Bearer；兼容 `X-API-Key` 与 `?token=`），`/login` 单文件登录页，9 个岗位一键登录卡片。
- 工作台：按角色显示导航与待办；页签含 工作台 / 知识问答 / 知识库 / 资产巡检 / 分流结论 / 指标口径 / 用户管理 / 安全审查 / 审计。
- 知识：入库、检索（SQLite FTS5，中文二元组）、文档详情、图谱（节点/边/一跳邻居）。
- 问答：`POST /agent/ask`，返回答案、引用、`degraded`、耗时；`GET /agent/runs` 可查调用记录（模型名/耗时/是否降级）。
- 资产：`/assets`、`/inspections`、`/defects`，提交巡检时 `issue` 项自动建缺陷，消缺必须写说明。
- 分流：`POST /triage/decisions` 落库；`safety`、`confirm`、`export` 三个动作；导出为 markdown 草稿，带水印与阈值版本；清洗调度只能导出积灰类。
- 指标：`GET /metrics/summary` 返回 T1–T4 / R1–R4 / C1–C4 共 12 项口径，全部标“待采集”。
- 管理：`/admin/users`（建人/改角色/停用）、`/admin/tenants`（平台管理员）。
- 测试：`pytest` 26 passed；`scripts/verify.py` 13/13；`scripts/evaluate.py` 24 条样本；`scripts/check_deploy.py` 线上 10 项。

运行方式（在 `mvp/` 下）：

```powershell
pip install -r requirements.txt
python scripts\bootstrap.py
python run.py            # http://127.0.0.1:8010/login
python -m pytest tests -q
python scripts\verify.py
```

### 8. 已知不足（优先改这些）

1. **数据权限只到角色**：巡检员能看全站资产，“本人负责区域”没实现（按 `unit_code` 过滤）。
2. **指标只能看不能填**：`/metrics/{code}/collect` 未实现，12 项全是待采集。
3. **知识只能粘贴文本**：没有 PDF/Word 上传解析。
4. **审计不完整**：无读操作审计、无模型外发字段记录、无哈希链、无 180 天清理任务。
5. **并发弱**：SQLite 单文件单进程，未做压测。
6. **模型默认关闭**：线上问答是检索摘录；真调用只在本机 Ollama 验证（4B，20–53 秒/次）。
7. **无浏览器端 E2E**：前端只做了可访问性与 JS 语法校验。

建议顺序：① 区域级数据权限 → ② 指标回填接口与界面 → ③ 文件上传解析 → ④ 审计补全。每次只做一件事，做完跑测试。

### 9. 工作方式与交付要求

- 先读代码再改；保持现有目录与命名；不要大范围重构。
- 每个函数写中文 docstring（功能/入参/出参/失败行为）；关键逻辑写中文行内注释说明“为什么这么卡”。
- 配置进 `config.yaml`，密钥/地址/阈值不写死；新增配置要同步 `config.example.yaml`。
- 改行为必须补 pytest 用例；提交前跑 `pytest`、`scripts/verify.py`，涉及线上再跑 `scripts/check_deploy.py`。
- 交付时给我：① 改了哪些文件（路径+作用）② 可复制的启动/自测命令 ③ 验证输出 ④ 3 条以内的风险与兜底。
- 不要提交 `.workbuddy/`、`data/`、`.venv/`、`__pycache__/`；不要把密钥写进仓库。

### 10. 提交到哪里

改完的代码提交到：

- 仓库：`https://github.com/Emily-0717/pv-asset-inspection`
- 分支：`main`
- 目录：应用代码放 `mvp/` 下，文档放 `docs/` 或仓库根目录，测试证据放 `测试报告/`
- 提交信息用中文，格式如：`feat(mvp): 增加区域级数据权限`

如果涉及产品行为变化，同步更新：`mvp/README.md`、`docs/过程文档索引.md`、`测试报告/` 里的报告（至少补一条用例）。

---

## 附：给接手 AI 的一句话

这是一个“演示级原型”，已经能跑通登录、问答、分流双卡点、资产巡检；请把它往“可验收试点”推进，而不是再加页面。
