# 用 ModelScope Studio 跑「进程内本地模型」（方案 B）

目标：应用和模型都跑在 ModelScope 创空间里，模型不出域。
代价：只能用 0.5B–1.5B 小模型，CPU 推理慢；容器重启数据会重建。

## 0. 前提

- ModelScope 账号；
- **阿里云账号绑定 + 实名认证**（Docker 类型创空间的硬性要求，平台规定）；
- 能访问 `modelscope.cn`（模型从这里下载）。

## 1. 本地打包

在 `mvp/` 下执行：

```powershell
python scripts\build_studio.py
```

会生成 `mvp/dist/studio/`，里面是干净的上传目录：

```
dist/studio/
├── app.py                  # 入口，监听 0.0.0.0:7860
├── Dockerfile
├── config.yaml             # provider: local，模型 Qwen/Qwen2.5-0.5B-Instruct
├── requirements.txt
├── requirements-studio.txt # torch / transformers / accelerate / modelscope
├── app/                    # 应用代码、静态页、资料、SQL
└── data/                   # SQLite 落盘目录
```

## 2. 新建创空间

1. 打开 <https://modelscope.cn/studios/create>；
2. 空间类型选 **Docker**（FastAPI 不属于 Gradio/Streamlit，必须走 Docker）；
3. 端口填 **7860**（平台只允许 7860，8080 被占用）；
4. 上传 `dist/studio/` 里的全部文件（网页上传或 git push 均可）。

## 3. 构建与启动

- 首次构建 10–20 分钟（要装 torch，镜像约 2–3 GB）；
- 容器启动后监听 `0.0.0.0:7860`，入口是 `app.py`；
- 首次调用模型会从 ModelScope 下载约 1 GB 权重，建议先预热：

```powershell
# 把 <你的空间地址> 换成实际域名
Invoke-RestMethod https://<你的空间地址>/model/warmup -Method Post `
  -Headers @{ 'X-API-Key' = 'sk_admin_demo' } -ContentType 'application/json' -Body '{}'
```

返回 `latency_ms` 即加载完成，之后问答约 3–10 秒。

## 4. 验证

```powershell
Invoke-RestMethod https://<你的空间地址>/health
Invoke-RestMethod https://<你的空间地址>/model/status -Headers @{ 'X-API-Key' = 'sk_viewer_demo' }
```

`/model/status` 应显示 `provider=local`、`model=Qwen/Qwen2.5-0.5B-Instruct`、`reachable=true`。

## 5. 想换更大模型

改 `config.yaml`：

```yaml
model:
  provider: local
  local_model: Qwen/Qwen2.5-1.5B-Instruct
  local_max_new_tokens: 512
```

1.5B 需要约 4GB 内存，CPU 单次约 10–20 秒；0.5B 更快但回答更短。

## 6. 本地已实测（2026-12-12）

在 Windows + Python 3.12 + torch 2.6.0(cpu) + transformers 4.49.0 下跑通：

| 项 | 结果 |
|---|---|
| `POST /model/warmup` | 3.7 秒（3630 ms），返回 `provider=local` |
| `POST /agent/ask`（积灰怎么排查） | 13.9 秒，`degraded=false`，3 条引用，答案 198 字 |
| 模型 | `Qwen/Qwen2.5-0.5B-Instruct`，`.tmp/models/Qwen2.5-0.5B` |

依赖版本是踩坑后固定的：`transformers` 必须 `<5`（5.x 要求 tokenizers 0.23），`huggingface-hub` 必须 `<1`（2.x 缺 `httpcore2`）。`requirements-studio.txt` 已锁好。

**回答质量**：0.5B 能给出“先看辐照门槛、再看清洗记录、最后同组对比”这类结构，但细节短、偶尔重复。要更好就换 1.5B（见第 5 节）。

## 7. 已知限制（如实写进报告）

1. 0.5B 模型能力有限，复杂问题容易漏依据，只适合演示；
2. Docker 创空间需要实名，免费额度可能排队；
3. 容器重启后 `data/mvp.db` 重建，演示数据需重新 seed（启动会幂等补齐）；
4. 首次下载模型 1GB，构建/冷启动都慢；
5. 这与 Render 部署是两条独立线路，数据不互通。
