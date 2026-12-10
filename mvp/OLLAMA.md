# 接入 Ollama 本地模型

本项目的模型层本来就是 **OpenAI 兼容**（`base_url + api_key + model`），Ollama 从 0.1.24 起提供 `/v1` 兼容端点，所以**不需要改代码**，只换配置即可。

最大的收益：模型跑在本机，发电数据、组串明细、巡检记录**完全不出域**，正好满足项目红线里的"不出域"要求。

## 一、前置

```powershell
ollama --version            # 需 >= 0.1.24
ollama serve                # 默认 127.0.0.1:11434，装完通常已在后台
ollama pull qwen3:4b        # 4B 约 2.5 GB；也可 qwen2.5:3b / llama3.2:3b
```

确认接口可用：

```powershell
Invoke-RestMethod http://127.0.0.1:11434/api/tags | Select-Object -ExpandProperty models
```

## 二、启动 MVP（用 Ollama 配置）

仓库自带 `mvp/config.ollama.yaml`（端口 8011，库文件独立为 `data/mvp-ollama.db`）：

```powershell
cd mvp
$env:SOLAR_MVP_CONFIG = 'config.ollama.yaml'
python run.py
```

看到 `Uvicorn running on http://127.0.0.1:8011` 即启动成功。

## 三、验证

1）看模型是否真的连上：

```powershell
$h = @{ 'X-API-Key' = 'sk_viewer_demo' }
Invoke-RestMethod http://127.0.0.1:8011/model/status -Headers $h | ConvertTo-Json -Depth 4
```

预期 `enabled: true`、`reachable: true`、`models` 里能看到 `qwen3:4b`。

2）问一句，确认走的是模型而不是降级摘录：

```powershell
$body = @{ question = '积灰怎么排查'; top_k = 3 } | ConvertTo-Json
$r = Invoke-RestMethod http://127.0.0.1:8011/agent/ask -Method Post -Headers $h `
  -ContentType 'application/json' -Body $body
"degraded=$($r.data.degraded) status=$($r.data.status) cites=$($r.data.citations.Count)"
$r.data.answer
```

`degraded=false` 才说明模型生效。

3）健康检查里也会变成 `model_enabled: true`。

## 四、容器 / 云上怎么连

| 场景 | base_url |
|---|---|
| 直接跑在本机 | `http://127.0.0.1:11434/v1` |
| Docker Desktop（Win/Mac） | `http://host.docker.internal:11434/v1` |
| Linux 宿主机 | `http://172.17.0.1:11434/v1`，或容器 `--network host` 后用 `127.0.0.1` |
| 云服务器自建 | `http://<内网IP>:11434/v1`，**不要暴露公网 11434** |

Render 这类平台跑不了 Ollama（无 GPU、镜像大），云端仍用 API 模型；本地方案适合演示与"数据不出域"场景。

## 五、性能与稳定性

实测（本机 CPU，qwen3:4b）：

| 设置 | 单次耗时 |
|---|---|
| 默认（带思考链） | 约 55 秒 |
| `disable_thinking: true`（`/no_think`） | 约 19 秒 |

建议：

- `timeout_seconds` 至少 120–180，`max_retries: 0`（本地重试只会让等待翻倍）；
- `harness.max_steps: 2`，本地模型慢，步数多容易超时；
- 4B 模型对 JSON 协议不稳定，若频繁返回 `MODEL_INVALID_OUTPUT`（502），换 `qwen2.5:7b` 或 `llama3.1:8b`；
- 回答含"预计增发/可节省"等词会被安全拦截，这是项目红线，不是模型坏了。

## 六、向量检索（可选）

```powershell
ollama pull nomic-embed-text
```

然后把 `embedding_model` 填成 `nomic-embed-text`，重启即可从纯 FTS 切到 FTS + 向量混合检索（`rag.mode: hybrid` 自动生效）。

## 七、常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `/model/status` 里 `reachable:false` | Ollama 没启动或端口不对 | `ollama serve`；确认 11434 可连 |
| `MODEL_TIMEOUT` 504 | 首次加载模型慢 / 超时太短 | 先把 `timeout_seconds` 调到 180，再试一次 |
| `MODEL_INVALID_OUTPUT` 502 | 小模型没按 JSON 协议返回 | 换更大模型；或看 `mvp/app/services/harness.py` 的 `_parse` 是否已覆盖该格式 |
| 一直 `degraded:true` | 配置没被加载 | 确认 `SOLAR_MVP_CONFIG` 指向 `config.ollama.yaml`，且 `model_enabled` 为 true |
