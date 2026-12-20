# 接入 Ollama 本地模型（安全部署）

本项目的远程模型接口兼容 OpenAI API。Ollama 可通过本机服务提供推理。建议先在开发机或受控内网使用，不要把 Ollama 原生端口直接暴露到公网。

## 1. 本机运行

安装 Ollama 后，在本机启动服务并准备模型：

```powershell
ollama --version
ollama pull qwen3:4b
```

Ollama 默认监听本机地址。检查模型列表：

```powershell
Invoke-RestMethod http://127.0.0.1:11434/api/tags
```

## 2. 配置 MVP

使用仓库中的 `config.ollama.yaml`：

```powershell
cd mvp
$env:SOLAR_MVP_CONFIG = 'config.ollama.yaml'
python run.py
```

确保 `model.base_url` 指向本机 Ollama 的 OpenAI 兼容端点（通常为 `http://127.0.0.1:11434/v1`），并按应用配置要求提供非空模型凭据占位值。Ollama 本身不验证该占位值，因此它不能作为安全边界。

## 3. Docker 场景

容器访问宿主机服务时，使用 Docker Desktop 提供的宿主机网关地址，并确认防火墙仅允许预期的本机/容器流量。不要为了让容器访问 Ollama 而将服务监听到所有公网网卡。

## 4. 远程或云端部署

不要使用无访问控制的临时公网隧道把 Ollama 原生接口暴露出去。Ollama 原生服务不提供足够的用户认证与授权能力；只要入口地址泄露，第三方就可能消耗算力或调用管理接口。

如确有远程调用需求，应先部署在私有网络/VPN 内，或置于经过安全审查的 HTTPS 反向代理之后，并配置强身份认证、访问控制、速率限制、日志和网络防火墙。不要将真实业务数据发送到未经批准的个人设备或第三方服务。

## 5. 验证

- `/model/status` 应显示模型服务可达。
- `/agent/ask` 返回 `degraded=false` 才表示真实调用模型。
- 若模型不可达，应用应按设计降级到知识检索结果；不要为了绕过错误而开放公网端口。

## 6. 性能提示

本地模型首次推理通常需要加载权重。可以在受控环境中使用预热接口减少首次请求等待；预热接口仍需要正常认证。较小模型可能无法稳定遵循结构化输出协议，应保留应用侧 JSON 校验与人工复核。
