<!-- cover -->
# 光伏资产巡检系统
## 综合安全报告

**SBOM · SCA · OpenSSF Scorecard · 安全建议**

| 项目 | 内容 |
| --- | --- |
| 评估对象 | 晨曦光伏 · 知识增强分流 MVP |
| 代码仓库 | [Emily-0717/pv-asset-inspection](https://github.com/Emily-0717/pv-asset-inspection) |
| 基线提交 | `ee630b68471d66fac30d92fdccb780eb68455c72`（`main`） |
| 报告日期 | 2026-12-17（Asia/Shanghai） |
| 评估方式 | 静态审查、SBOM、SCA、仓库成熟度评分 |
| 报告版本 | 1.0 |
| 密级 | 内部 / 供项目评审使用 |

> **免责声明**：本报告基于公开仓库快照和公开漏洞情报形成，未开展生产环境渗透测试或动态业务验证，也不构成法律意见。漏洞披露与版本信息会随时间变化，建议整改后按附录 D 的命令复测。
<!-- /cover -->

<!-- pagebreak -->

## 目录

- 执行摘要
- 评估范围与方法
- 1. 清单 SBOM（软件物料清单）
- 2. 系统分析 SCA（软件成分分析）
- 3. 系统评分：OpenSSF Scorecard
- 4. 安全建议
- 附录 A：默认运行时 SBOM 清单
- 附录 B：可选 Studio SBOM 清单
- 附录 C：完整漏洞清单
- 附录 D：工具、复现命令与证据文件
- 附录 E：参考资料

<!-- pagebreak -->

## 执行摘要

> **总体判断：当前不满足生产准入条件，建议按本报告 P0 项整改后复评。** 作为合成数据演示原型，项目在角色权限、租户隔离、人工卡点和可追溯性方面具备较好的基础；但公开演示凭据、可选模型栈的高危依赖、不可复现的依赖构建以及仓库治理缺失，使其不适合直接承载真实业务数据或对公网生产开放。

**关键结论：**

1. **默认运行面是干净的，但不能据此推断整个仓库安全。** `mvp/requirements.txt` 解析出的 24 个组件在本次扫描中未发现已知漏洞；风险集中在可选的 ModelScope Studio 模型栈，`requirements-studio.txt` 解析出的 32 个组件中有 2 个组件命中 25 个去重后的 GHSA 公告，其中 5 个为 High。
2. **认证授权设计有亮点，但演示凭据抵消了这些控制。** 后端实现了基于能力集的 RBAC、租户隔离、会话与 API Key 哈希存储；但 `login.html` 内嵌全部演示 API Key，演示口令统一为 `demo1234`，并支持一键登录。按默认 dev 配置公开部署时，任何访问者都可以取得管理员身份。
3. **供应链可复现性不足。** 仓库没有锁文件或哈希固定，基础镜像使用浮动标签，未在构建流程中持续生成 SBOM；本次 SBOM 是特定日期依赖解析结果，不是可复现发布物的证明。
4. **仓库治理成熟度低。** OpenSSF Scorecard 本地模式实测 1.7/10；按官方权重补齐 GitHub 侧证据后约为 1.9/10。18 项检查中 13 项为 0 分，3 项不适用，只有 2 项满分。
5. **可优先修复，成本不高。** 移除公开凭据、下线或升级可选模型栈、增加锁文件与 CI 安全门禁、开启分支保护和最小权限，均可在短期完成；项目不需要推倒重来。

**关键指标**

| 指标 | 结果 |
| --- | --- |
| SBOM 唯一 Python 组件 | 50 个（默认运行面 24 个，可选 Studio 32 个，重叠 6 个） |
| 默认运行面已知漏洞 | 0 个（pip-audit + Grype） |
| 可选 Studio 已知漏洞 | 25 个 GHSA（High 5 / Medium 14 / Low 6；Critical 0） |
| OpenSSF Scorecard | 本地实测 1.7/10；完整推算约 1.9/10 |
| 许可证 | 仓库无顶层 `LICENSE`；依赖以 MIT、BSD、Apache 为主 |
| 演示凭据 | 公网可读、前端硬编码、可一键登录 |
| 依赖锁定 | 无锁文件、无哈希约束 |
| 代码审查与发布 | 0 个 PR、0 个 release/tag、单人直接提交 |

**适用边界：** 如果项目仅用于课堂演示、截图和合成数据评审，可在明确标注、限制访问、禁止真实数据的前提下接受为演示原型；如果计划对客户或生产系统提供，务必先完成第 4 节 P0 项。第 3 节的 1.9 分是依据 Scorecard 权重和公开证据推算的完整分，不是 GitHub 上官方 API 的认证结果，引用时应注明口径。

## 评估范围与方法

**评估对象。** 本次评估固定仓库 `main` 分支提交 `ee630b68471d66fac30d92fdccb780eb68455c72`（2026-12-12）。该快照包含 150 个受版本控制的文件，共 44 次提交、1 个贡献者、1 个活跃工作流，无 release、tag、PR 或 issue。评估覆盖 Python 依赖、Dockerfile、GitHub Actions、FastAPI 认证与授权实现、前端令牌处理、配置文件以及仓库治理元数据。

**方法。** 采用四类互补证据：其一，用 Syft 生成 CycloneDX 1.7 SBOM，并按默认运行面和可选 Studio 两个 profile 拆分；其二，用 pip-audit、Grype 和 OSV 对依赖做已知漏洞比对；其三，用 OpenSSF Scorecard 5.7.0 做仓库成熟度检查，并用 GitHub 公共 API 核实本地模式无法获取的仓库侧证据；其四，对关键代码路径做人工审查，并用 Bandit 检查高风险调用模式。

**表 0-1 评估工具**

| 工具 | 版本 | 用途 |
| --- | --- | --- |
| Python | 3.12.16 | 依赖解析、SBOM 与扫描运行环境 |
| Syft | 1.58.0 | CycloneDX SBOM 生成 |
| Grype | 0.122.1 | 依赖漏洞扫描 |
| pip-audit | 2.10.1 | OSV/PyPI 依赖审计 |
| OpenSSF Scorecard | 5.7.0 | 仓库成熟度评分 |
| Bandit | 1.9.4 | Python 静态安全扫描 |
| OSV API | 2026-12-17 查询 | 漏洞情报交叉核对 |
| GitHub REST API | 2026-12-17 查询 | 分支、贡献者、发布与工作流证据 |

**限制。** 本次没有生产环境的动态测试或渗透测试，也没有在容器构建后对基础镜像的 OS 包做扫描；SBOM 仅覆盖 Python 依赖，不包含模型权重、系统包或浏览器端内联脚本。GitHub 访问未配置 token，因此 Scorecard 以本地模式 11 项检查为基础；另外 7 项在本地模式无法执行，Dangerous-Workflow 与 Token-Permissions 虽返回结果但为 N/A，这些项依据公开 API 和仓库内容人工补齐或推断；完整 18 项得分不受官方 GitHub 结果背书。此外，仓库没有锁文件，两个 profile 的组件版本是在 2026-12-17 用 Python 3.12.16 重新解析得到的，不能保证与某个历史部署完全一致。漏洞数量会随扫描数据库更新而变化，复测时应重新拉取数据库。

## 1. 清单 SBOM（软件物料清单）

### 1.1 生成方法与覆盖范围

本次生成三份 CycloneDX 1.7 JSON：默认运行时 SBOM、可选 Studio SBOM，以及合并去重后的应用 SBOM。默认运行时视图对 `mvp/requirements.txt` 在当前约束下解析出的 24 个安装组件建模；可选视图对 `mvp/studio/requirements-studio.txt` 在 PyTorch CPU 索引与 PyPI 联合解析出的 32 个组件建模；合并视图按“组件名 + 版本”去重，共 50 个唯一组件。两者重叠 6 个：`certifi`、`colorama`、`idna`、`packaging`、`pyyaml`、`typing-extensions`。

**表 1-1 SBOM 元数据**

| 属性 | 值 |
| --- | --- |
| 标准 | CycloneDX 1.7 JSON |
| 生成日期 | 2026-12-17（Asia/Shanghai） |
| 默认运行时 | Syft 1.58.0，扫描 Python 3.12.16 虚拟环境中的已安装包 |
| 可选 Studio | uv pip compile（Python 3.12）+ Syft 1.58.0 |
| 组件数量 | 50 个唯一组件（默认 24 个；Studio 32 个；重叠 6 个） |
| 依赖关系 | 51 条 dependency 记录，含应用根节点 |
| 包标识 | PyPI Package URL（purl） |
| 许可证 | 运行时包元数据 + Studio 的 PyPI 元数据，规范化为 SPDX 表达式 |
| 哈希与签名 | 无 wheel 哈希、无 SBOM 签名 |
| 校验 | CycloneDX 1.7 JSON Schema 通过；依赖引用完整性通过 |
| 文件 | `pv-asset-inspection-sbom.cdx.json` |

本报告将 `pytest` 标记为测试依赖，但它与运行时依赖写在同一个 `requirements.txt` 中，并被主 Dockerfile 安装进镜像。可选 Studio 视图只在 `mvp/studio/requirements-studio.txt` 和 Studio Dockerfile 中出现，主 Dockerfile 不安装它；这一区分对漏洞可达性判断非常重要。

**表 1-2 组件数量与结构**

| 视图 | 组件 | 直接依赖 | 传递依赖 | 说明 |
| --- | --- | --- | --- | --- |
| 默认运行时 | 24 | 6（含 pytest） | 18 | 由 requirements.txt 解析并实际安装 |
| 可选 Studio | 32 | 6 | 26 | 由 requirements-studio.txt 联合索引解析 |
| 合并去重 | 50 | 12 | 38 | 6 个组件同时出现在两个 profile |

### 1.2 直接依赖与解析版本

**表 1-3 默认运行时直接依赖**

| 直接依赖 | 版本约束 | 解析版本 | 用途 / 备注 |
| --- | --- | --- | --- |
| fastapi | `>=0.115,<1.0` | 0.168.1 | Web API 与 OpenAPI |
| uvicorn | `>=0.30` | 0.58.0 | ASGI 服务器 |
| pydantic | `>=2.7` | 2.14.4 | 请求/配置数据校验 |
| httpx | `>=0.27` | 0.29.0 | 模型与外部 HTTP 调用 |
| PyYAML | `>=6.0` | 6.0.5 | YAML 配置解析 |
| pytest | `>=8.0` | 9.2.0 | 测试框架；随默认运行镜像安装 |

**表 1-4 可选 Studio 直接依赖**

| 直接依赖 | 版本约束 | 解析版本 | 用途 / 备注 |
| --- | --- | --- | --- |
| torch | `==2.6.0` | 2.6.0+cpu | 本地模型推理 |
| transformers | `==4.49.0` | 4.49.0 | 分词器与因果语言模型加载 |
| tokenizers | `==0.21.4` | 0.21.4 | Tokenizer 实现 |
| huggingface-hub | `>=0.26,<1` | 0.36.2 | Hugging Face 生态依赖 |
| accelerate | `>=0.34` | 1.16.0 | 模型加载与推理辅助 |
| modelscope | `>=1.20` | 1.40.3 | 模型下载与运行环境 |

默认运行时共 6 个直接依赖（其中 `pytest` 为测试用途）和 18 个传递依赖；Studio 视图共 6 个直接依赖和 26 个传递依赖。运行时依赖中的 `fastapi`、`starlette`、`pydantic`、`httpx`、`uvicorn` 的安全更新较活跃，但当前版本均未锁定；Studio 视图中的 `torch`、`transformers`、`tokenizers` 使用精确固定版本，意图是保护已验证组合，却也把已知漏洞固定了下来。

### 1.3 SBOM 结果解读

1. **快照性明显，不具备发布可复现性。** 仓库没有锁文件（`uv.lock`、`requirements.lock` 或哈希约束），`requirements.txt` 只给出下界与上界。今天重新解析会得到一组版本，明天可能不同；本次 SBOM 反映的是 2026-12-17 的解析结果，而不是某个已发布镜像的物证。
2. **缺少完整性凭据。** SBOM 中没有 wheel 哈希、构建来源证明或签名；主 Dockerfile 和 Studio Dockerfile 的基础镜像 `python:3.12-slim` 未按 digest 固定，`pip install` 也没有使用 `--require-hashes`。
3. **生产镜像混入测试依赖。** `pytest`、`pluggy`、`iniconfig`、`pygments` 随 `requirements.txt` 进入默认运行镜像。它们本次没有已知漏洞，但增加了攻击面和镜像体积，建议拆分为 `requirements.txt` 与 `requirements-dev.txt`。
4. **设备/模型资产不在 SBOM 内。** 模型权重通过 ModelScope 在运行时下载，版本未固定；模型仓库的代码和权重没有哈希或签名记录。这不是 Python 包 SBOM 能覆盖的部分，需要单独的模型清单与 provenance 机制。
5. **许可证信息以元数据为准。** 默认运行时许可证由 Syft 从已安装包的元数据读取；Studio 视图由 PyPI 元数据补充并规范化为 SPDX 表达式。两者都没有做逐文件许可证扫描，不能替代法律意见。合并 SBOM 中未识别到 GPL/AGPL；许可证以 MIT、BSD-3-Clause、Apache-2.0 为主，另有 MPL-2.0、PSF-2.0、CNRI-Python 等需要保留声明或做合规审查的许可证。

**完整清单见附录 A、附录 B。** 合并 SBOM 文件为 `pv-asset-inspection-sbom.cdx.json`，已通过 CycloneDX 1.7 JSON Schema 校验，并检查了依赖引用的完整性。

## 2. 系统分析 SCA（软件成分分析）

### 2.1 扫描方法

默认运行时用 pip-audit（OSV 服务）和 Grype 扫描；可选 Studio 用 Grype 扫描由 `uv pip compile` 生成的锁定清单，并用 OSV `/v1/querybatch` 交叉核对。Grype 使用其漏洞数据库快照，pip-audit 使用 OSV 服务；两者都只回答“是否存在已知漏洞公告”，不回答“当前业务调用路径是否必然可触发”。因此下文将“组件命中”与“实际可达性”分开表述。

**表 2-1 扫描结果汇总**

| 扫描器 | 覆盖范围 | 组件数 | 结果 | 结论 |
| --- | --- | --- | --- | --- |
| pip-audit（OSV） | 默认运行时 | 24 | 0 | 无已知漏洞 |
| Grype | 默认运行时 | 24 | 0 | 无已知漏洞 |
| Grype | 可选 Studio | 32 | 25 条 / 2 个组件 | 5 High、14 Medium、6 Low |
| OSV querybatch | 可选 Studio | 32 | 61 条记录 | 22 条 GHSA + 39 条 PYSEC |
| Scorecard 漏洞项 | 仓库 | — | 49 条记录 | 单项 0 分 |

### 2.2 默认运行时：0 个已知漏洞

默认运行时的 24 个组件未命中 pip-audit 或 Grype 的已知漏洞。这个结果是好消息，但只说明“截至 2026-12-17 的已知漏洞情报为空”，不意味着代码不存在逻辑缺陷、配置错误或供应链风险。默认运行面仍然存在未锁定依赖、测试依赖进入镜像、基础镜像浮动和演示凭据等问题。

### 2.3 可选 Studio：25 个 GHSA，5 个 High

可选 Studio 视图的 32 个组件中有 2 个受影响：`torch 2.6.0+cpu`（9 条）和 `transformers 4.49.0`（16 条）。按公告严重度去重后为 High 5、Medium 14、Low 6、Critical 0。OSV 交叉查询返回 61 条记录（22 条 GHSA + 39 条 PYSEC）；Scorecard 的 Vulnerabilities 检查报 49 条，是另一种混合告警计数。本报告以 Grype 去重后的 25 个 GHSA 为主口径，附录 C 给出全部 25 条明细。

**表 2-2 高（High）级别漏洞（均位于可选 Studio profile）**

| 严重度 | 公告 | 组件 | 问题 | CVSS | 修复版本 |
| --- | --- | --- | --- | --- | --- |
| 高 | [GHSA-63cw-57p8-fm3p](https://github.com/advisories/GHSA-63cw-57p8-fm3p) | `torch 2.6.0+cpu` | 不可信 checkpoint 反序列化导致远程代码执行 | 8.8 | 2.10.0 |
| 高 | [GHSA-fgcw-684q-jj6r](https://github.com/advisories/GHSA-fgcw-684q-jj6r) | `transformers 4.49.0` | LightGlue 模型初始化期间任意代码执行 | 8 | 5.5.0 |
| 高 | [GHSA-x9r9-c232-4q39](https://github.com/advisories/GHSA-x9r9-c232-4q39) | `transformers 4.49.0` | 在 trust 同意前下载自定义生成代码 | 7.8 | 未记录 |
| 高 | [GHSA-29pf-2h5f-8g72](https://github.com/advisories/GHSA-29pf-2h5f-8g72) | `transformers 4.49.0` | 远程代码执行 | 7.8 | 5.3.0 |
| 高 | [GHSA-xrqw-3rrv-vx5w](https://github.com/advisories/GHSA-xrqw-3rrv-vx5w) | `transformers 4.49.0` | save_pretrained 路径穿越导致任意文件写入 | 7.1 | 5.10.0 |

![图 2-1 已知漏洞数量分布](report-assets/fig-vulns.png "图 2-1 去重后的 GHSA 公告数量")

**修复版本并不轻松。** `torch` 的最高修复要求已到 2.10.0；`transformers` 的修复版本分布在 4.50.0 到 5.10.0 之间，且 `GHSA-x9r9-c232-4q39` 在扫描数据库中未记录修复版本。对一个刻意固定在“2.6 + 4.49 实测组合”的项目来说，逐项升级意味着兼容性回归，不能简单执行 `pip install --upgrade`。如果必须保留旧组合，应至少把该 profile 视为不可信执行环境：不要加载不受信任的模型、隔离网络、限制可写目录和出站访问。

### 2.4 可达性与影响判断

**默认部署路径不安装 Studio 依赖。** 主 Dockerfile 只执行 `pip install -r requirements.txt`，默认 `config.yaml` 使用远程 OpenAI 兼容模型；`app.services.local_llm` 只在 `provider: local` 时由 `main.py` 实例化。因此，25 个 Studio 漏洞默认不进入默认运行面，不应在生产风险统计中与默认 24 个组件混在一起。

**Studio 路径把风险放大了。** `local_llm.py` 在加载分词器和模型时使用 `trust_remote_code=True`，并通过 ModelScope 的 `snapshot_download` 按模型标识拉取内容，而不是按 commit/revision 固定。`config.studio.yaml` 指定 `Qwen/Qwen2.5-0.5B-Instruct`，但没有版本号、哈希或签名校验。一旦模型仓库或其上游依赖被篡改，应用会在启动或首次请求时执行下载到本地的代码；“RCE via untrusted model/checkpoint”类漏洞与这条路径直接相关。

**并非每条公告都等价于“当前可被远程利用”。** 例如 `save_pretrained` 路径穿越、LightGlue 模型初始化、特定 Tokenizer 的 ReDoS，需要应用实际走到相应代码路径；当前应用的功能面并未全部覆盖。对这些条目应结合业务调用路径做 reachability 复核，而不是仅凭公告数量下结论。即便如此，5 个 High 已经足以阻止将该可选 profile 作为生产组件发布。

**Studio Dockerfile 还存在构建阻断。** 第 19–20 行先安装 `requirements.txt`，随后执行 `pip install --index-url https://download.pytorch.org/whl/cpu -r requirements-studio.txt`。`--index-url` 会把包索引替换为 PyTorch CPU 索引，而 `transformers`、`accelerate`、`modelscope` 等并不在该索引中；实测 `pip index versions transformers --index-url https://download.pytorch.org/whl/cpu` 返回 `No matching distribution found for transformers`。这意味着该 Dockerfile 按当前写法无法完成安装，也意味着“修复漏洞后再构建”的补丁路径可能被阻断。建议改为拆分安装或使用 `--extra-index-url`，并配合锁文件。

### 2.5 许可证与合规

50 个唯一组件的许可证均已记录，或可由 PyPI 元数据补齐。无 GPL/AGPL；需要特别关注的是 `certifi`（MPL-2.0）、`tqdm`（MPL-2.0 AND MIT）、`regex`（Apache-2.0 AND CNRI-Python）等带附加义务的组件，以及 `numpy` 的多许可证组合。更重要的是，仓库自身没有顶层 `LICENSE` 文件。按照默认版权规则，这意味着没有向任何外部使用者授予复制、修改、分发权限；无论依赖许可证多宽松，这都会阻碍对外复用、客户交付和闭源集成。建议先明确项目许可证，再补充第三方声明文件。

### 2.6 补充：应用与配置安全观察

SCA 只能回答依赖层问题。由于用户关心的是“综合安全”，这里补充若干代码与配置层的观察；它们不属于依赖漏洞，但会直接影响风险等级。

**表 2-3 应用与配置风险**

| 编号 | 等级 | 发现 | 证据与影响 |
| --- | --- | --- | --- |
| SEC-01 | 高 | 公开演示账号、共享口令和 API Key 硬编码 | `login.html:150-160` 内嵌 9 个 API Key；`:137`、`:143` 显示共享口令 `demo1234`；`bootstrap.py:36` 固定口令；`README.md:117-126` 公开 Key。按默认 dev 配置公开部署并自动灌入演示数据时，任何访问者均可一键取得管理员权限；若接入真实数据，等同越权接管。 |
| SEC-02 | 高 | 可选 Studio 依赖命中 5 个 High 公告 | `studio/requirements-studio.txt` 固定 torch 2.6.0 / transformers 4.49.0；Grype 结果为 25 条、5 条 High（见 2.3 与附录 C）。 |
| SEC-03 | 中 | 模型加载使用 `trust_remote_code=True` 且未固定 revision | `local_llm.py:41-43` 两次 `from_pretrained(..., trust_remote_code=True)`；`:58-60` 按模型名从 ModelScope 拉取，无 revision 或哈希。可选本地模型路径上，恶意模型仓库可在加载时执行代码。 |
| SEC-04 | 中 | Studio Dockerfile 的索引配置阻断构建 | `studio/Dockerfile:19-20` 通过 `--index-url` 只指向 PyTorch CPU 索引；实测 `pip index versions transformers --index-url https://download.pytorch.org/whl/cpu` 返回 `No matching distribution`。补丁无法构建会放大供应链风险。 |
| SEC-05 | 中 | 会话/API Key 可经 URL 传递，令牌存 `localStorage` | `security.py:134`、`:245` 接受 `api_key`/`token` 查询参数；`login.html:203-206` 将令牌与 API Key 写入 `localStorage`；`wiki.html:94` 把 Key 拼进 URL。易受历史记录、代理日志、Referer 与 XSS 影响。 |
| SEC-06 | 中 | 登录无限速/锁定，所有演示账号共用口令 | `routers.py:182-203` 的登录端点没有速率限制、验证码或失败锁定；所有演示账号共用 `demo1234`。公网暴露时存在暴力尝试与撞库风险。 |
| SEC-07 | 低 | 缺少安全响应头/CSP，生产接口文档默认开放 | `main.py:41-52` 未配置 CSP、HSTS、X-Content-Type-Options、Referrer-Policy；FastAPI 默认启用 `/docs`、`/redoc`、`/openapi.json`。 |
| SEC-08 | 低 | PBKDF2 迭代次数偏低 | `security.py:138` 为 120,000；OWASP 对 PBKDF2-HMAC-SHA256 的当前建议至少 600,000 次。演示口令公开时影响有限，生产应提升迭代次数或改用 Argon2id。 |
| SEC-09 | 低 | 测试依赖进入默认运行镜像 | `requirements.txt:6` 包含 pytest；`Dockerfile:14-15` 安装全部依赖，增加攻击面与镜像体积。 |

**已具备的正面控制：**

- **授权模型清晰。** `ROLE_POLICY` 将角色映射到能力集，路由用 `require(...)` 声明式校验；跨租户访问统一经 `resolve_tenant` 检查，平台管理员是唯一跨租户角色。
- **凭据存储有基本保护。** API Key 和会话令牌在库中只存 SHA-256 哈希；口令使用 PBKDF2-SHA256 加盐哈希，比较使用常量时间实现；API Key 只在创建时返回一次。
- **SQL 采用参数化。** 虽然 Bandit 的 B608 对 `wiki.py` 的 `IN (?, ?, ...)` 字符串拼接报警，但占位符由固定字符生成，值通过参数绑定，人工复核判断不是 SQL 注入。
- **输出有转义。** 前端提供 `esc()` 与“先转义再渲染”的轻量 Markdown 函数，降低了模型输出导致 XSS 的概率。
- **产品定位有安全约束。** `synthetic_only` 配置意图拒绝非合成数据；分流结论有安全审查与人工确认双卡点；未 confirmed 的结论不可导出。这些控制应在后续继续保留并补测试。

Bandit 对 `mvp/app` 的扫描给出 3 个 Medium、0 个 High：2 个 B615 对应 `from_pretrained` 未固定 revision，1 个 B608 为上述误报。人工审查的主要风险仍是演示凭据、URL 中的令牌、缺少限速与安全响应头。

### 2.7 小结

- **默认运行时**：目前没有已知依赖漏洞，可以作为继续开发的基础；在对外提供前仍需做依赖锁定、镜像最小化和安全测试。
- **可选 Studio**：组件命中 5 个 High，且模型加载路径使用 `trust_remote_code`；在修复前不应部署到任何承载真实数据或可被公网访问的环境。
- **应用层**：RBAC 和审计设计值得保留，但公开演示凭据使认证形同虚设；令牌在 URL 与 `localStorage` 中的处理也需要收口。

## 3. 系统评分：OpenSSF Scorecard

### 3.1 评分结果

| 评分口径 | 结果 | 说明 |
| --- | --- | --- |
| 本地模式实测 | **1.7 / 10** | 仅执行文件型检查，11 项返回结果，其中 8 项有效计分、3 项 N/A |
| 完整评估推算 | **约 1.9 / 10** | 用 GitHub 公共 API 和仓库文件补齐缺失 7 项，并补充 2 项本地 N/A 的工作流检查，按官方风险权重计算 |
| 官方 GitHub 结果 | 未生成 | 未配置 GitHub token，Scorecard 远程模式拒绝执行；需自行运行附录 D 命令 |

**表 3-1 Scorecard 逐项判定**

| 检查项 | 风险权重 | 得分 | 证据 / 判定 |
| --- | --- | --- | --- |
| Binary-Artifacts | 高（7.5） | 10 | 本地实测：未发现二进制制品 |
| Branch-Protection | 高（7.5） | 0 | 推断：GitHub API 返回 `protected=false`；无保护规则 |
| CI-Tests | 低（2.5） | N/A | 0 个 PR；无法评估合并前是否运行测试 |
| CII-Best-Practices | 低（2.5） | 0 | 推断：无 OpenSSF Best Practices 徽章 |
| Code-Review | 高（7.5） | 0 | 推断：0 个 PR；44 次提交均由同一作者直推 |
| Contributors | 低（2.5） | 0 | 推断：仅 1 个贡献者账号，无多组织贡献 |
| Dangerous-Workflow | 严重（10） | 10 | 推断：仅 keepalive.yml，未使用危险触发器或不可信上下文注入 |
| Dependency-Update-Tool | 高（7.5） | 0 | 本地实测：无 Dependabot/Renovate 配置 |
| Fuzzing | 中（5） | 0 | 本地实测：无 fuzzer 集成 |
| License | 低（2.5） | 0 | 本地实测：根目录无 LICENSE |
| Maintained | 高（7.5） | 0 | 推断：创建于 2026-11-07，评估日未满 90 天 |
| Packaging | 中（5） | N/A | 无发布/打包工作流 |
| Pinned-Dependencies | 中（5） | 0 | 本地实测：0/2 容器镜像、0/3 pip 命令固定哈希 |
| SAST | 中（5） | 0 | 本地实测：无 CodeQL/Semgrep 等工作流 |
| Security-Policy | 中（5） | 0 | 本地实测：无 SECURITY.md |
| Signed-Releases | 高（7.5） | N/A | 0 个 release / tag |
| Token-Permissions | 高（7.5） | 0 | 推断：keepalive.yml 无顶层 permissions，job 未声明权限 |
| Vulnerabilities | 高（7.5） | 0 | 本地实测：Scorecard 报 49 条漏洞记录，全部来自 Studio 依赖 |

**完整性说明。** 本地模式能解析 Dockerfile、requirements、许可证和部分工作流，但不会查询 GitHub 的分支保护、PR、发布、贡献者和维护活跃度。因此 Branch-Protection、CI-Tests、CII-Best-Practices、Code-Review、Contributors、Maintained、Signed-Releases 这 7 项由公开 API 和仓库内容人工补齐；Dangerous-Workflow 与 Token-Permissions 在本地返回 N/A（本地目录扫描没有识别到 `.github/workflows`），本次依据 `keepalive.yml` 的公开内容推断。Branch-Protection 之外的推断值不等同于官方扫描输出，但对排序和整改优先级没有影响。

### 3.2 得分结构

按 Scorecard 的聚合方式，只统计非 N/A 的检查；风险权重为 Critical 10、High 7.5、Medium 5、Low 2.5。本次完整推算中有 15 项计分，只有 Binary-Artifacts 和 Dangerous-Workflow 得满分：

`(10 × 7.5 + 10 × 10) / 90 = 1.94`

也就是说，其他 13 项计分检查全部为 0。这个分数低不是因为代码本身不可靠，而是因为仓库缺少开源项目应有的治理、测试自动化和供应链实践。对于以“单人、短周期、课程原型”为背景的仓库，这一成熟度并不意外；但它仍然意味着项目不能按成熟开源组件的方式被信任和集成。

![图 3-1 OpenSSF Scorecard 检查得分](report-assets/fig-scorecard.png "图 3-1 本地实测与公开证据推算的检查得分")

### 3.3 主要扣分原因

- **许可证与安全政策缺失（License 0、Security-Policy 0）。** 没有 `LICENSE`、`SECURITY.md`；外部使用者不知道授权边界，也不知道如何私下报告漏洞。
- **分支保护与代码审查缺失（Branch-Protection 0、Code-Review 0）。** `main` 分支未开启保护，44 次提交由同一作者直接提交；0 个 PR、0 个审批。供应链投毒或误提交无法在合并前被拦截。
- **依赖锁定与更新工具缺失（Pinned-Dependencies 0、Dependency-Update-Tool 0）。** 2 个容器镜像、3 处 `pip install` 未固定哈希；没有 Dependabot/Renovate 等更新机制。
- **安全测试与 CI 缺失（CI-Tests 不适用、SAST 0、Fuzzing 0）。** 仓库唯一的工作流是 5 分钟一次的 keepalive 检查，不跑测试、不做静态扫描、不做依赖审计。
- **工作流令牌权限未收敛（Token-Permissions 0）。** `keepalive.yml` 未声明顶层 `permissions`；按 Scorecard 规则，顶层与作业级权限均未声明时应判 0。虽然该工作流只调用 `curl`、没有第三方 action，仍需显式设置 `permissions: read-all`，以防将来新增步骤时继承过大权限。
- **维护活跃度与贡献者多样性（Maintained 0、Contributors 0）。** 仓库创建于 2026-11-07，评估日尚未满 90 天，Scorecard 直接给 0；44 次提交全部来自同一账号，也缺少跨组织贡献。
- **已知漏洞（Vulnerabilities 0）。** 本地 Scorecard 报告 49 条漏洞记录，全部来自 Studio 依赖；即使计数口径与 Grype 的 25 个 GHSA 不同，0 分结论一致。

**保留项。** Binary-Artifacts 得 10 分：仓库未发现二进制制品；Dangerous-Workflow 推断得 10 分：`keepalive.yml` 只由定时任务触发，未使用 `pull_request_target`/`workflow_run`，也未把不可信上下文变量直接插入脚本。这两项是后续保持的正面基线。

## 4. 安全建议

### 4.1 整改原则

1. **先切断公网可直接利用的路径。** 公开演示凭据和可选模型栈是本次最高优先级；先断开、再治理。
2. **把安全从“人工记得做”变为“流水线自动做”。** 锁文件、CI 测试、SAST、SCA、SBOM 和分支保护应形成闭环。
3. **对可选能力做隔离，而不是把风险混入默认值。** Studio 能力应显式启用、单独构建、单独评估，不让它的依赖和模型成为默认信任链的一部分。
4. **优先降低“可利用性”，再补齐文档与评分。** 先修凭据、依赖和权限，再补 LICENSE/SECURITY.md/Scorecard 徽章。

### 4.2 P0：上线前必须完成

**表 4-1 P0 行动项**

| 编号 | 行动 | 具体做法 | 验收标准 |
| --- | --- | --- | --- |
| R-01 | 撤下公开演示凭据，隔离演示环境 | 删除 `login.html` 中的 `DEMO`/`KEY_OF`、一键登录和共享口令提示；bootstrap 只在明确演示模式下注入随机口令；设置 `env=production` 并禁用 `SOLAR_DEMO_SEED`；轮换全部 `sk_*_demo`；演示实例单独部署、加访问控制、显著标注合成数据并禁止录入真实数据。 | 仓库与前端无固定凭据；未认证不能登录；生产无演示账号；演示账号可审计并一键失效。 |
| R-02 | 可选 Studio 栈：下线或升级到修复版 | 默认不安装 requirements-studio；必须保留时，按各 GHSA 修复版本升级 torch/transformers（最高要求 torch ≥ 2.10.0、transformers ≥ 5.10.0），对尚无修复记录的 `GHSA-x9r9-c232-4q39` 禁用相关能力或下线该 profile；移除 `trust_remote_code=True`；固定模型 revision 与哈希；修复 Dockerfile 索引配置，使补丁可重建。 | Grype 对 Studio 0 个 High/Critical；SBOM 中无已知 High；不能因加载模型执行远程代码；模型来源可核验。 |
| R-03 | 锁定依赖与构建产物 | 为两个 profile 生成带哈希的锁文件（uv 或 pip-tools）；基础镜像按 digest 固定；构建时自动生成覆盖 OS 包与 Python 包的 SBOM；SBOM、镜像和构建证明签名并归档。 | 全新环境可按锁文件重现构建；SBOM 通过 Schema 并记录哈希；CI 每次构建生成可追溯制品。 |
| R-04 | 收口令牌与登录入口 | 删除 query 参数 `token`/`api_key` 回退；浏览器改用 HttpOnly、Secure、SameSite cookie 或请求头；前端不持久化令牌；加入登录限速、失败锁定；生产关闭 `/docs`、`/redoc`、`/openapi.json`；补安全响应头与 CSP。 | URL 与访问日志中无凭据；无效会话不能回退到 API Key；暴力登录触发限速；安全头检查通过。 |
| R-05 | 建立仓库安全基线 | 增加 LICENSE、SECURITY.md、CODEOWNERS；保护 main，要求 PR 审批和状态检查；启用 Dependabot/Renovate；CI 跑 pytest、pip-audit、Syft/Grype、Bandit/CodeQL；workflow 顶层设置 `permissions: read-all`。 | main 分支受保护；所有变更经审阅；CI 对测试失败或高危漏洞自动失败；Scorecard 相关项达到 7 分以上。 |

### 4.3 P1：30 天内完成

**表 4-2 P1 行动项**

| 编号 | 行动 | 具体做法 | 验收标准 |
| --- | --- | --- | --- |
| R-06 | 运行时镜像最小化 | 拆分 `requirements.txt` 与 `requirements-dev.txt`；多阶段构建；以非 root 用户运行；移除运行时不需要的 pytest、curl、git；基础镜像按 digest 固定。 | 运行镜像不含测试依赖；无 root 进程；镜像体积与攻击面下降。 |
| R-07 | 模型供应链安全 | 模型使用固定 revision/commit 和 SHA-256 校验；关闭 `trust_remote_code`；离线镜像或白名单下载；推理进程沙箱化、限制网络和文件写权限；建立模型清单与来源记录。 | 模型来源可核验；禁用远程代码执行；模型变更可审计。 |
| R-08 | 漏洞响应机制 | 指定安全负责人和披露渠道；按 Critical/High 设定修复 SLA；对不可达漏洞出具带理由的 VEX 或忽略记录；持续监控 Python 与模型/ML 生态公告。 | 有公开 SECURITY.md；漏洞有分级、负责人和关闭记录；SLA 可度量。 |
| R-09 | 安全测试与发布 | 建立威胁建模；在 CI 中执行 SAST、依赖审计和测试；对关键输入与模型输出做模糊/对抗测试；引入签名发布和构建 provenance 后再对外提供。 | CI 自动执行且结果可追溯；发布物签名；上线前完成一次安全测试。 |
| R-10 | 身份与密钥管理 | 接入企业 SSO/MFA；提升口令哈希强度；建立 API Key 生命周期、轮换和吊销；禁止把密钥固化为演示值；审计登录、权限变更与导出。 | 生产账号由 IdP 管理；密钥可轮换、可吊销；审计记录覆盖关键操作。 |

### 4.4 P2：90 天内完成

**表 4-3 P2 行动项**

| 编号 | 行动 | 具体做法 | 验收标准 |
| --- | --- | --- | --- |
| R-11 | 开源项目治理与可持续性 | 增加共同维护者，考虑迁入组织；使用标签与变更日志；补充 CONTRIBUTING、CODE_OF_CONDUCT 和贡献者协议；降低单点维护风险。 | 至少 2 名不同组织的维护者；发布流程和贡献指南可用。 |
| R-12 | Scorecard、SLSA 与生态认证 | 在 CI 中运行 Scorecard Action 并发布结果；申请 OpenSSF Best Practices 徽章；逐步达到 SLSA Build L2/L3；对外提供签名 SBOM。 | Scorecard 达到 5.0 后继续提升至 7.0；SBOM 与构建证明可验证。 |
| R-13 | AI/LLM 专项红队 | 对提示注入、工具滥用、数据外泄、输出渲染和模型幻觉做系统化测试；限制可用工具与数据范围；建立模型/提示变更的回归集。 | 有 LLM 安全测试集与回归门槛；高危提示注入用例在上线前被阻断或降级。 |
| R-14 | 许可证与法律复核 | 确定项目自身许可证；生成第三方声明/NOTICE；对 MPL-2.0、CNRI-Python、模型卡片许可证和模型权重使用条款做法律确认。 | 仓库 LICENSE 与 NOTICE 完整；对外分发前完成法务复核。 |

### 4.5 发布门槛与复评标准

建议在下一轮发布前设定以下硬门槛，任意一项不满足即不进入生产：

- 仓库和前端中不存在任何固定口令、API Key 或演示一键登录入口；未认证请求不能访问任何业务接口。
- 默认运行面 0 个 High/Critical 已知漏洞；如果保留 Studio，可选 profile 同样为 0 个 High/Critical，或明确下线该 profile。
- 锁文件、基础镜像 digest、SBOM 和 SCA 结果随构建产物存档；SBOM 覆盖系统包与 Python 包。
- 主分支受保护；所有变更经 PR 和至少一名非作者审批；CI 运行测试、SAST 和 SCA。
- 工作流顶层权限为只读，按需在 job 级提升；`SECURITY.md` 和 `LICENSE` 存在。
- 复测 OpenSSF Scorecard 达到 5.0 以上，且 License、Security-Policy、Branch-Protection、Token-Permissions 不再为 0；未覆盖的 N/A 项需说明原因。

### 4.6 演示例外与残余风险

如果项目仅作为课堂/竞赛演示，无法立即完成全部整改，至少应做到：使用独立演示实例和独立域名；对演示实例加访问控制；页面显著标注“合成数据，禁止录入真实信息”；不允许真实客户数据进入；在演示结束后轮换或删除演示账号和 API Key。**演示例外不是生产豁免**，且必须由项目负责人书面确认残余风险。

### 4.7 结论

项目在权限模型、人工卡点、审计和已知漏洞清理方面有可取的工程基础；默认运行面的依赖卫生也好于可选模型栈。当前最大的风险不是“漏洞数量多”，而是**可被直接利用的演示凭据、可选模型栈的代码执行类漏洞，以及缺少锁文件和自动化门禁**。完成 P0 后，项目可以从“高风险原型”提升到“可受控试用”；再完成 P1/P2，才具备作为生产组件被信任的条件。

## 附录 A：默认运行时 SBOM 清单

以下 24 个组件来自 `mvp/requirements.txt` 在 Python 3.12.16 下的解析结果。关系列中的“直接”表示 requirements 中声明；“传递”表示仅作为其他包的依赖被安装。许可证来自 Syft 读取的包元数据。

| 组件 | 版本 | 关系 | 许可证 |
| --- | --- | --- | --- |
| `fastapi` | 0.168.1 | 直接 | MIT |
| `httpx` | 0.29.0 | 直接 | BSD-3-Clause |
| `pydantic` | 2.14.4 | 直接 | MIT |
| `pytest` | 9.2.0 | 直接（测试） | MIT |
| `pyyaml` | 6.0.5 | 直接 | MIT |
| `uvicorn` | 0.58.0 | 直接 | BSD-3-Clause |
| `annotated-doc` | 0.0.7 | 传递 | MIT |
| `annotated-types` | 0.8.0 | 传递 | MIT |
| `anyio` | 4.16.0 | 传递 | MIT |
| `certifi` | 2026.11.20 | 传递 | MPL-2.0 |
| `click` | 8.5.1 | 传递 | BSD-3-Clause |
| `colorama` | 0.4.6 | 传递 | BSD-3-Clause |
| `h11` | 0.16.0 | 传递 | MIT |
| `httpcore` | 1.0.9 | 传递 | BSD-3-Clause |
| `idna` | 3.22 | 传递 | BSD-3-Clause |
| `iniconfig` | 2.3.1 | 传递 | MIT |
| `opentelemetry-api` | 1.46.1 | 传递 | Apache-2.0 |
| `packaging` | 26.4 | 传递 | Apache-2.0 OR BSD-2-Clause |
| `pluggy` | 1.7.0 | 传递 | MIT |
| `pydantic-core` | 2.50.5 | 传递 | MIT |
| `pygments` | 2.21.0 | 传递 | BSD-2-Clause |
| `starlette` | 1.10.0 | 传递 | BSD-3-Clause |
| `typing-extensions` | 4.16.0 | 传递 | PSF-2.0 |
| `typing-inspection` | 0.4.5 | 传递 | MIT |

## 附录 B：可选 Studio SBOM 清单

以下 32 个组件来自 `mvp/studio/requirements-studio.txt`，使用 PyTorch CPU 索引与 PyPI 联合解析。许可证由 PyPI 元数据补充并规范为 SPDX 表达式，`torch` 版本为 `2.6.0+cpu`。

| 组件 | 版本 | 关系 | 许可证 |
| --- | --- | --- | --- |
| `accelerate` | 1.16.0 | 直接 | Apache-2.0 |
| `huggingface-hub` | 0.36.2 | 直接 | Apache-2.0 |
| `modelscope` | 1.40.3 | 直接 | Apache-2.0 |
| `tokenizers` | 0.21.4 | 直接 | Apache-2.0 |
| `torch` | 2.6.0+cpu | 直接 | BSD-3-Clause |
| `transformers` | 4.49.0 | 直接 | Apache-2.0 |
| `certifi` | 2026.11.20 | 传递 | MPL-2.0 |
| `cffi` | 2.1.1 | 传递 | MIT-0 |
| `charset-normalizer` | 3.5.3 | 传递 | MIT |
| `colorama` | 0.4.6 | 传递 | BSD-3-Clause |
| `cryptography` | 51.0.1 | 传递 | Apache-2.0 OR BSD-3-Clause |
| `filelock` | 4.6.1 | 传递 | MIT |
| `fsspec` | 2026.9.0 | 传递 | BSD-3-Clause |
| `idna` | 3.22 | 传递 | BSD-3-Clause |
| `jinja2` | 3.1.6 | 传递 | BSD-3-Clause |
| `markupsafe` | 3.0.4 | 传递 | BSD-3-Clause |
| `modelscope-hub` | 0.7.3 | 传递 | Apache-2.0 |
| `mpmath` | 1.3.0 | 传递 | BSD-3-Clause |
| `networkx` | 3.7 | 传递 | BSD-3-Clause |
| `numpy` | 2.5.5 | 传递 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| `packaging` | 26.4 | 传递 | Apache-2.0 OR BSD-2-Clause |
| `psutil` | 7.2.2 | 传递 | BSD-3-Clause |
| `pycparser` | 3.12 | 传递 | BSD-3-Clause |
| `pyyaml` | 6.0.5 | 传递 | MIT |
| `regex` | 2026.12.10 | 传递 | Apache-2.0 AND CNRI-Python |
| `requests` | 2.34.2 | 传递 | Apache-2.0 |
| `safetensors` | 0.8.0 | 传递 | Apache-2.0 |
| `setuptools` | 84.2.1 | 传递 | MIT |
| `sympy` | 1.13.1 | 传递 | BSD-3-Clause |
| `tqdm` | 4.70.2 | 传递 | MPL-2.0 AND MIT |
| `typing-extensions` | 4.16.0 | 传递 | PSF-2.0 |
| `urllib3` | 2.8.1 | 传递 | MIT |

## 附录 C：完整漏洞清单

以下 25 条为 Grype 对 Studio 锁定清单去重后的 GHSA 公告，按严重度、组件和公告 ID 排序。严重度沿用扫描器的 High/Medium/Low，本表译为高/中/低。修复版本来自扫描数据库；“未记录”表示数据库未记录修复版本，不等于厂商不会修复。

| 严重度 | 公告 | 组件 | 问题 | 修复版本 |
| --- | --- | --- | --- | --- |
| 高 | [GHSA-63cw-57p8-fm3p](https://github.com/advisories/GHSA-63cw-57p8-fm3p) | `torch 2.6.0+cpu` | 不可信 checkpoint 反序列化导致 RCE | 2.10.0 |
| 高 | [GHSA-29pf-2h5f-8g72](https://github.com/advisories/GHSA-29pf-2h5f-8g72) | `transformers 4.49.0` | RCE | 5.3.0 |
| 高 | [GHSA-fgcw-684q-jj6r](https://github.com/advisories/GHSA-fgcw-684q-jj6r) | `transformers 4.49.0` | LightGlue 模型初始化期间任意代码执行 | 5.5.0 |
| 高 | [GHSA-x9r9-c232-4q39](https://github.com/advisories/GHSA-x9r9-c232-4q39) | `transformers 4.49.0` | 在 trust 同意前下载自定义生成代码 | 未记录 |
| 高 | [GHSA-xrqw-3rrv-vx5w](https://github.com/advisories/GHSA-xrqw-3rrv-vx5w) | `transformers 4.49.0` | save_pretrained 路径穿越与任意文件写入 | 5.10.0 |
| 中 | [GHSA-887c-mr87-cxwp](https://github.com/advisories/GHSA-887c-mr87-cxwp) | `torch 2.6.0+cpu` | 资源关闭/释放不当 | 2.8.0 |
| 中 | [GHSA-f4hp-rmr7-r7v8](https://github.com/advisories/GHSA-f4hp-rmr7-r7v8) | `torch 2.6.0+cpu` | pad_packed_sequence 内存消耗 | 未记录 |
| 中 | [GHSA-vgrw-7cvw-pwgx](https://github.com/advisories/GHSA-vgrw-7cvw-pwgx) | `torch 2.6.0+cpu` | unpack_sequence 内存破坏 | 2.9.1 |
| 中 | [GHSA-37mw-44qp-f5jm](https://github.com/advisories/GHSA-37mw-44qp-f5jm) | `transformers 4.49.0` | DonutProcessor ReDoS | 4.52.1 |
| 中 | [GHSA-489j-g2vx-39wf](https://github.com/advisories/GHSA-489j-g2vx-39wf) | `transformers 4.49.0` | SETTING_RE 正则 ReDoS | 4.51.0 |
| 中 | [GHSA-4w7r-h757-3r74](https://github.com/advisories/GHSA-4w7r-h757-3r74) | `transformers 4.49.0` | AdamWeightDecay 优化器 ReDoS | 4.53.0 |
| 中 | [GHSA-59p9-h35m-wg4g](https://github.com/advisories/GHSA-59p9-h35m-wg4g) | `transformers 4.49.0` | MarianTokenizer ReDoS | 4.53.0 |
| 中 | [GHSA-69w3-r845-3855](https://github.com/advisories/GHSA-69w3-r845-3855) | `transformers 4.49.0` | Trainer 类中的任意代码执行 | 5.0.0rc3 |
| 中 | [GHSA-9356-575x-2w9m](https://github.com/advisories/GHSA-9356-575x-2w9m) | `transformers 4.49.0` | ReDoS | 4.53.0 |
| 中 | [GHSA-fpwr-67px-3qhx](https://github.com/advisories/GHSA-fpwr-67px-3qhx) | `transformers 4.49.0` | ReDoS | 4.50.0 |
| 中 | [GHSA-jjph-296x-mrcr](https://github.com/advisories/GHSA-jjph-296x-mrcr) | `transformers 4.49.0` | get_imports() ReDoS | 4.51.0 |
| 中 | [GHSA-q2wp-rjmx-x6x9](https://github.com/advisories/GHSA-q2wp-rjmx-x6x9) | `transformers 4.49.0` | get_configuration_file 灾难性回溯 | 4.51.0 |
| 中 | [GHSA-qq3j-4f4f-9583](https://github.com/advisories/GHSA-qq3j-4f4f-9583) | `transformers 4.49.0` | 正则表达式 ReDoS | 4.50.0 |
| 中 | [GHSA-rcv9-qm8p-9p6j](https://github.com/advisories/GHSA-rcv9-qm8p-9p6j) | `transformers 4.49.0` | ReDoS | 4.53.0 |
| 低 | [GHSA-3749-ghw9-m3mg](https://github.com/advisories/GHSA-3749-ghw9-m3mg) | `torch 2.6.0+cpu` | 本地拒绝服务 | 2.7.1-rc1 |
| 低 | [GHSA-c678-jfcj-6jmf](https://github.com/advisories/GHSA-c678-jfcj-6jmf) | `torch 2.6.0+cpu` | tuple handler 内存破坏 | 未记录 |
| 低 | [GHSA-qfhq-4f3w-5fph](https://github.com/advisories/GHSA-qfhq-4f3w-5fph) | `torch 2.6.0+cpu` | torch.lstm_cell 内存破坏 | 2.10.0 |
| 低 | [GHSA-rrmf-rvhw-rf47](https://github.com/advisories/GHSA-rrmf-rvhw-rf47) | `torch 2.6.0+cpu` | torch.jit.script 内存破坏 | 2.13.0 |
| 低 | [GHSA-x3gm-94wq-g975](https://github.com/advisories/GHSA-x3gm-94wq-g975) | `torch 2.6.0+cpu` | 量化 Sigmoid 参数处理问题 | 未记录 |
| 低 | [GHSA-phhr-52qp-3mj4](https://github.com/advisories/GHSA-phhr-52qp-3mj4) | `transformers 4.49.0` | 用户名注入导致的输入验证问题 | 4.52.1 |

## 附录 D：工具、复现命令与证据文件

工具版本见前文表 0-1。

**复现命令（在仓库根目录执行，路径按本机调整）**

```powershell
# 1) 生成默认运行面 SBOM（已安装依赖的虚拟环境）
syft scan dir:mvp-venv/Lib/site-packages --select-catalogers python,-file `
  -o cyclonedx-json=findings/sbom-runtime.cdx.json

# 2) 审计默认运行面
pip-audit --path mvp-venv/Lib/site-packages --vulnerability-service osv `
  --format json --output findings/pip-audit-runtime.json
grype sbom:findings/sbom-runtime.cdx.json -o json=findings/grype-runtime.json

# 3) 生成可选 Studio 的锁文件与 SBOM
uv pip compile security-report-src/mvp/studio/requirements-studio.txt `
  --python 3.12 --index-url https://download.pytorch.org/whl/cpu `
  --extra-index-url https://pypi.org/simple --index-strategy unsafe-best-match `
  -o findings/requirements-studio.lock.txt
syft scan file:findings/requirements-studio.lock.txt --select-catalogers python,-file `
  -o cyclonedx-json=findings/sbom-studio.cdx.json
grype sbom:findings/sbom-studio.cdx.json -o json=findings/grype-studio.json

# 4) Scorecard 本地检查（远程检查需配置 GITHUB_AUTH_TOKEN）
scorecard --local security-report-src --format json --show-details `
  -o findings/scorecard-local.json
# scorecard --repo=github.com/Emily-0717/pv-asset-inspection --format json --show-details

# 5) 静态代码检查
bandit -r security-report-src/mvp/app -f json -o findings/bandit.json
```

**证据文件**

| 文件 | 用途 |
| --- | --- |
| `findings/pv-asset-inspection-sbom.cdx.json` | 合并后的 CycloneDX 1.7 应用 SBOM（50 个组件、51 条依赖记录） |
| `findings/sbom-runtime.cdx.json` | 默认运行时 SBOM（24 个组件） |
| `findings/sbom-studio.cdx.json` | 可选 Studio SBOM（32 个组件） |
| `findings/pip-audit-runtime.json` | pip-audit/OSV 默认运行面审计结果 |
| `findings/grype-runtime.json` | Grype 默认运行面审计结果 |
| `findings/grype-studio.json` | Grype 可选 Studio 审计结果 |
| `findings/osv-studio.json` | OSV 对 Studio 的交叉查询结果 |
| `findings/scorecard-local.json` | Scorecard 5.7.0 本地模式原始结果 |
| `findings/bandit.json` | Bandit 静态扫描结果 |
| `findings/licenses-studio.json` | Studio 组件 PyPI 许可证元数据 |

## 附录 E：参考资料

1. [OpenSSF Scorecard — Checks & Documentation](https://github.com/ossf/scorecard/blob/main/docs/checks.md)
2. [OpenSSF Scorecard — 聚合权重实现](https://github.com/ossf/scorecard/blob/main/pkg/scorecard/scorecard_result.go)
3. [CycloneDX Specification Overview](https://cyclonedx.org/specification/overview/)
4. [OSV — Open Source Vulnerabilities](https://osv.dev/)
5. [NIST SP 800-218 — Secure Software Development Framework](https://csrc.nist.gov/pubs/sp/800/218/final)
6. [OWASP Application Security Verification Standard](https://owasp.org/www-project-application-security-verification-standard/)
7. [GitHub Actions — Security hardening for GitHub Actions](https://docs.github.com/en/actions/security-guides/security-hardening-for-github-actions)
8. [SLSA — Supply-chain Levels for Software Artifacts](https://slsa.dev/)
