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

### 预热与提速（对应自测报告 D3）

首次调用慢，主要是模型加载 + 生成长度不可控。现在有三层缓解：

1. **预热接口**：`POST /model/warmup`（需登录），先生成一次极短回答把模型加载进内存/显存：

   ```powershell
   $h = @{ 'Authorization' = 'Bearer <token>' }
   Invoke-RestMethod http://127.0.0.1:8011/model/warmup -Method Post -Headers $h `
     -ContentType 'application/json' -Body '{}'
   ```

   返回 `latency_ms` 与模型名；之后正常提问会明显变快。控制台「知识问答」页也有「预热模型」按钮。

2. **关闭思考链**：`config.ollama.yaml` 里 `think: false`（Ollama 原生参数）。只靠提示词 `/no_think` 不可靠，Qwen3 会把 token 全用在思考上，正文可能为空；`max_tokens` 保持 `0`（不限制），限制小了一样会空。
3. **模型常驻**：`keep_alive: -1`（数字，不要写成字符串 "-1"，Ollama 会报 `missing unit in duration`），Ollama 不会在空闲后卸载权重。

配合 `think: false` 与预热，本机 qwen3:4b（CPU）实测：预热 9.9 秒，之后两次问答 32.6 / 31.0 秒，仍有 3 条引用；比未优化时的 52.9 秒有所下降，但要到 10 秒内需要 GPU 或更小的模型。

## 六、向量检索（可选）

```powershell
ollama pull nomic-embed-text
```

然后把 `embedding_model` 填成 `nomic-embed-text`，重启即可从纯 FTS 切到 FTS + 向量混合检索（`rag.mode: hybrid` 自动生效）。

## 六、让线上（Render）调用本机 Ollama

Render 免费实例**跑不了 Ollama**（无 GPU、内存 512MB、镜像也装不下）。可行架构是：

```
浏览器 → Render 上的 MVP → HTTPS 隧道 → 你电脑上的 Ollama(11434) → qwen3:4b
```

### 6.1 临时演示：Cloudflare 快速隧道（5 分钟）

1）本机启动 Ollama（默认只听 127.0.0.1，隧道会连它，不用改监听地址）：

```powershell
ollama serve
ollama pull qwen3:4b
```

2）下载 cloudflared（Windows amd64），解压后开一个**常驻**窗口：

```powershell
cloudflared tunnel --url http://127.0.0.1:11434
```

它会打印一个 `https://xxxx.trycloudflare.com` 地址，这个地址就是公网入口。

3）到 Render → 服务 → Environment，加这几个变量：

| 变量 | 值 |
|---|---|
| `SOLAR_MODEL_BASE_URL` | `https://xxxx.trycloudflare.com/v1` |
| `SOLAR_MODEL_API_KEY` | `ollama`（Ollama 不校验，但代码要求非空） |
| `SOLAR_MODEL_NAME` | `qwen3:4b` |
| `SOLAR_MODEL_TIMEOUT` | `180` |
| `SOLAR_MODEL_MAX_RETRIES` | `0` |
| `SOLAR_MODEL_NO_THINK` | `1` |

保存后 Render 会自动重启，然后验证：

```powershell
# 从公网看隧道是否通（应返回 models 列表）
curl.exe https://xxxx.trycloudflare.com/v1/models

# 从应用侧看
$h = @{ 'X-API-Key' = 'sk_viewer_demo' }
Invoke-RestMethod https://solar-triage-mvp.onrender.com/model/status -Headers $h
```

`reachable: true`、`models` 里有 `qwen3:4b` 即接通；再问一次，`degraded` 应为 `false`。

### 6.2 必须知道的风险

- **Ollama 没有任何鉴权**：隧道地址一旦泄露，别人可以直接用你的显卡算力，甚至 `ollama rm` 删模型。临时演示够用，别长期挂。
- **地址会变**：快速隧道每次重启换域名，Render 环境变量要跟着改。
- **电脑不能睡**：休眠/断网即不可用；Windows 电源计划要把睡眠设为“从不”。
- **超时**：Render 代理对单请求有时限（约 100 秒），4B 冷启动可能踩线；先手动问一次把模型加载进显存/内存，并设置 `OLLAMA_KEEP_ALIVE=-1` 常驻。
- **流量**：每次问答都要把 prompt 和结果走一遍公网，注意别把真实数据发进去（本项目是合成数据）。

### 6.3 稳定方案：自己的 VPS（推荐长期用）

一台 4C8G 以上、带公网 IP 的机器：

```yaml
# docker-compose.yml
services:
  ollama:
    image: ollama/ollama
    restart: always
    volumes: ["./ollama:/root/.ollama"]
  caddy:
    image: caddy:2
    restart: always
    ports: ["443:443"]
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile
      - ./data:/data
```

```
# Caddyfile：反代 + Basic Auth，避免裸奔
ollama.example.com {
    basicauth {
        solar $2a$14$<bcrypt哈希>
    }
    reverse_proxy ollama:11434
}
```

然后 Render 环境变量：

```
SOLAR_MODEL_BASE_URL=https://ollama.example.com/v1
SOLAR_MODEL_API_KEY=任意非空
SOLAR_MODEL_NAME=qwen3:4b
```

注意：Caddy 的 Basic Auth 和应用的 Bearer 是两套；Ollama 忽略 Bearer，所以 `api_key` 只用于通过代码的“非空”判断，真正拦人的是 Caddy。

## 七、常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `/model/status` 里 `reachable:false` | Ollama 没启动或端口不对 | `ollama serve`；确认 11434 可连 |
| `MODEL_TIMEOUT` 504 | 首次加载模型慢 / 超时太短 | 先把 `timeout_seconds` 调到 180，再试一次 |
| `MODEL_INVALID_OUTPUT` 502 | 小模型没按 JSON 协议返回 | 换更大模型；或看 `mvp/app/services/harness.py` 的 `_parse` 是否已覆盖该格式 |
| 一直 `degraded:true` | 配置没被加载 | 确认 `SOLAR_MVP_CONFIG` 指向 `config.ollama.yaml`，且 `model_enabled` 为 true |
