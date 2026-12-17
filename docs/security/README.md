# 综合安全报告（2026-12-17）

本目录存放 `pv-asset-inspection` 的综合安全评估交付物，评估基线为 `main@ee630b6`。报告覆盖软件物料清单（SBOM）、软件成分分析（SCA）、OpenSSF Scorecard 与整改建议，并附可复核的过程证据。

## 文件

| 文件 | 说明 |
| --- | --- |
| [综合安全报告（Markdown）](<pv-asset-inspection_综合安全报告.md>) | 正文、图表与完整附录，适合在线阅读 |
| [综合安全报告（Word）](<pv-asset-inspection_综合安全报告.docx>) | 带封面、目录与页码的排版版，适合评审和打印 |
| [合并 SBOM](pv-asset-inspection-sbom.cdx.json) | CycloneDX 1.7；50 个唯一组件、51 条依赖记录，已通过 Schema 校验 |
| [图表](report-assets/) | 漏洞分布图与 Scorecard 得分图 |
| [评估证据](findings/) | pip-audit、Grype、OSV、Scorecard、Bandit 的原始结果及两个 profile 的 SBOM |

## 结论摘要

- 默认运行面（`mvp/requirements.txt`）的 24 个组件未发现已知漏洞。
- 可选 Studio 模型栈（`mvp/studio/requirements-studio.txt`）的 32 个组件命中 25 个去重 GHSA：High 5、Medium 14、Low 6，集中在 `torch 2.6.0` 与 `transformers 4.49.0`。
- OpenSSF Scorecard 本地模式实测 **1.7/10**；按官方权重补齐公开 GitHub 证据后的完整推算约 **1.9/10**。
- 当前不满足生产准入条件。P0 整改项包括：撤下公开演示凭据、下线或升级可选 Studio 栈、锁定依赖与基础镜像、收口令牌与登录入口、建立分支保护与 CI 安全门禁。

## 口径与限制

- 官方 GitHub Scorecard 结果未生成（本机未配置 `GITHUB_AUTH_TOKEN`）；1.9 分是依据官方权重与公开 API 证据的推算值。
- 仓库没有锁文件，SBOM 是 2026-12-17 的依赖解析快照，不等同于某个历史发布镜像的可复现物证。
- 本次未做生产环境渗透测试或动态业务验证；SBOM 仅覆盖 Python 依赖，未覆盖基础镜像 OS 包或模型权重。
- `findings/` 中的 Grype 结果已移除本机缓存路径，其余内容保持扫描输出原样。
