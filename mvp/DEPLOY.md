# 部署说明（安全基线）

本目录是 FastAPI + SQLite 的 MVP。当前项目适合本地开发和隔离演示；在完成生产账号初始化、持久化存储、反向代理和备份验证前，不应将演示实例作为真实业务系统公开使用。

## 1. 本地运行

需要 Python 3.12+。

```bash
cd mvp
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python run.py
```

默认监听地址为 `127.0.0.1:8010`。不要为了方便而把本地开发服务直接暴露到公网。

## 2. 隔离演示环境

演示数据初始化必须显式开启，且只允许在 `app.env=dev` 时运行。设置一个仅用于演示、至少 12 个字符的口令：

PowerShell:
```powershell
$env:SOLAR_DEMO_SEED = "1"
$env:SOLAR_DEMO_PASSWORD = "<随机且仅用于演示的强口令>"
python run.py
```

macOS/Linux:
```bash
SOLAR_DEMO_SEED=1 SOLAR_DEMO_PASSWORD='<随机且仅用于演示的强口令>' python run.py
```

未显式设置至少 12 个字符的 `SOLAR_DEMO_PASSWORD` 时，初始化会直接停止；应用不会生成口令并把它打印到日志。不要把口令写进代码、配置文件、命令截图或 Git 提交。不要在公开或生产环境启用演示数据初始化。显式重新初始化会轮换演示用户的口令哈希和 API Key 哈希；重新初始化前请备份并理解对现有演示用户的影响。

## 3. 模型服务配置

模型凭据只通过部署平台的 Secret/Environment Variables 注入，不要写进 `config.yaml`、Dockerfile、启动命令的仓库文本或 URL。

可选变量：
- `SOLAR_MODEL_BASE_URL`
- `SOLAR_MODEL_API_KEY`
- `SOLAR_MODEL_NAME`
- `SOLAR_EMBED_MODEL`
- `SOLAR_MODEL_TIMEOUT`
- `SOLAR_MODEL_MAX_RETRIES`

未配置模型时，问答功能按应用设计走本地知识检索降级路径。不要把真实 API Key 放进 Issue、PR、日志或截图。

## 4. Docker

从 `mvp/` 目录构建：

```bash
docker build -t solar-mvp .
```

容器默认以非 root 用户运行。Dockerfile 的 Python 基础镜像使用多架构 digest 固定；升级基础镜像时，应先核对官方镜像摘要与漏洞扫描结果，再在独立 PR 中更新 digest 并运行完整 Docker CI。生产部署还必须配置持久化卷（挂载到 `/app/data`）、HTTPS 反向代理、可信代理头处理、备份与恢复流程，并验证健康检查。SQLite 当前按单实例/单进程设计，不要用多个副本同时写同一个数据库文件。

## 5. 生产环境限制

- 将 `app.env` 设置为 `production`；生产模式会关闭 FastAPI 文档与 OpenAPI 路由。
- `SOLAR_DEMO_SEED=1` 在非 dev 环境会被拒绝。生产首个管理员只能通过下方的一次性 CLI 创建；应用启动不会自动创建管理员。
- 在已保护的部署环境中，先完成数据库持久化与备份，再进入 `mvp/` 目录。通过 Secret 管理器或安全终端会话设置以下环境变量：`SOLAR_BOOTSTRAP_USERNAME`、`SOLAR_BOOTSTRAP_PASSWORD`、`SOLAR_BOOTSTRAP_NAME`、`SOLAR_BOOTSTRAP_TENANT_NAME`。初始口令必须为 16–128 个字符。
- 执行 `python scripts/bootstrap_admin.py`。脚本仅在 `users` 表为空时，在一个 SQLite 写事务中创建平台租户、首个 `platform_admin`、密码哈希和审计记录；如果已有任何用户（包括演示用户），会拒绝执行。成功后只显示用户名和 ID，不显示密码或 API Key。
- 初始化完成后立即从运行环境清除这四个引导变量，并通过 HTTPS 登录。请保管好初始口令；该脚本没有重置或覆盖功能。若执行失败，先检查数据库状态与备份，不要反复对真实库试运行。
- 浏览器会话使用 HttpOnly Cookie。不要把会话、API Key 或其他凭据放进 URL 查询参数；URL 可能进入浏览器历史、代理日志和分析系统。
- Cookie/CSRF 的 Origin 校验依赖应用看到的 scheme 与 Host。Uvicorn 转发头默认只信任回环地址；使用反向代理时，必须通过 `FORWARDED_ALLOW_IPS` 显式配置代理 IP/CIDR，并通过 `SOLAR_TRUSTED_PROXY_CIDRS` 配置登录限流所用的可信代理网段。代理必须覆盖/规范化传入的转发头，不能把客户端可伪造的原始值直接透传。不要将任一可信代理配置设为 `*`，除非网络边界已严格限制所有可连接来源。
- 登录失败限流目前是单实例数据库实现。多实例部署前需改为共享限流存储，并正确配置客户端 IP 的可信代理解析。
- CSP 已为每个 HTML 响应生成随机 nonce，并要求内联 `<script>`/`<style>` 元素携带对应 nonce；`script-src` 与 `script-src-attr` 均不再允许 `unsafe-inline`。控制台原有 46 处内联点击处理器已迁移为基于 `data-action` 的事件委托，未使用 `eval`/`new Function`。目前仍有控制台和 Wiki 页面的内联 `style` 属性，因此 `style-src-attr 'unsafe-inline'` 暂时保留；下一步应将这些样式属性迁移到 CSS 类或受 nonce 保护的样式表后移除此例外。

## 6. 安全问题报告

请通过仓库的 GitHub 私密漏洞报告渠道提交，不要在公开 Issue 中发布凭据、个人信息或可直接复现生产环境的敏感数据。详见仓库根目录的 `SECURITY.md`。
