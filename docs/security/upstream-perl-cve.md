# 上游 Critical CVE：Debian perl-base（CVE-2026-151128 / CVE-2026-151129）

状态（2026-12-20）：**已通过更换基础镜像消除，Grype 阻断策略保持不变。**

## 漏洞是什么

| CVE | 组件 | 影响 |
|---|---|---|
| CVE-2026-151128 | Perl `Module::Load` < 0.40 | `load_remote` / `autoload_remote` 拼接字符串 `eval`，可注入并执行任意 Perl 代码 |
| CVE-2026-151129 | Perl `Module::Load` 0.22–0.39 | 连续前导分隔符可让模块名解析为绝对路径，加载 `@INC` 之外的文件（CVE-2011-10043 修复不完整） |

两个漏洞的修复版本都是上游 Module::Load 0.40，Debian Bug #1157740。

## 修复状态

- **Debian**：bookworm / trixie / sid 均登记为 `vulnerable`，unstable 为 `unfixed`；`perl-base` 是 Essential 包，不能通过删除组件绕过。
  来源：<https://security-tracker.debian.org/tracker/CVE-2026-151128>、<https://security-tracker.debian.org/tracker/CVE-2026-151129>
- **Ubuntu（noble 24.04）**：已修复，perl `5.38.2-3.2ubuntu0.9`（USN-9884-1，2026-12-18）。
  来源：<https://ubuntu.com/security/CVE-2026-151128>、<https://ubuntu.com/security/CVE-2026-151129>

## 处理方式

`mvp/Dockerfile` 和 `mvp/studio/Dockerfile` 的基础镜像从 `python:3.12.16-slim`（Debian）改为
`ubuntu:24.04@sha256:6a06111c3b0a8600feadb270aec771dc239bf407b25625f93f44ab00e11f4d3c`，
构建时执行 `apt-get upgrade`，再通过系统 Python 3.12 + venv 安装应用依赖（venv 内仍用 hash-pinned lockfiles）。

- 不添加 Grype 忽略规则，不降低 `severity-cutoff: critical`；
- 不删除 `perl-base` 等系统组件；
- Studio 镜像同时改为非 root 用户运行并补充健康检查。

## 后续条件

- 如果 Ubuntu 24.04 镜像的 perl 版本回退或安全更新未生效，Grype 会重新阻断；
- 若未来切回 Debian 基础镜像，必须确认 Debian tracker 中两个 CVE 已有 fixed 版本，并重新跑 Runtime/Studio 两个镜像的 Grype 扫描；
- 基础镜像 digest 固定后，依赖镜像安全更新时需显式更新 digest（并同步修改本文件与两个 Dockerfile）。
