# ModelScope Studio 部署说明（离线模型安全模式）

本方案把模型推理放在 Studio 容器内。**运行时不会从模型仓库下载模型，也不会执行模型仓库提供的自定义代码。** 模型文件必须由部署者提前下载、检查并随构建包提供。

## 1. 准备目录

在 `mvp/` 下准备模型目录：

```text
mvp/
  models/
    Qwen2.5-0.5B-Instruct/
      config.json
      tokenizer.json
      tokenizer_config.json
      model.safetensors
      ...
```

仅使用来源可信、版本明确且包含 safetensors 权重的模型。不要使用来源不明的 pickle 权重文件。模型目录名称应与 `studio/config.studio.yaml` 中的 `model.local_model` 一致。

## 2. 构建上传包

在 `mvp/` 目录执行：

```powershell
python scripts\build_studio.py
```

脚本生成 `mvp/dist/studio/`。如果没有准备 `mvp/models/`，脚本会提示；此时应用可以启动，但本地模型推理会返回明确的模型目录缺失错误。

## 3. 部署前检查

- 检查 `dist/studio/models/` 中只有预期模型文件。
- 不要把 API Key、管理员密码、会话 Cookie 或数据库文件打包。
- 通过部署平台的 Secret/Environment Variables 管理任何外部服务凭据。
- 使用平台当前支持的 Docker 部署方式和端口设置；平台要求可能变化，请以其官方控制台提示为准。
- 确保部署服务有持久化数据卷；否则容器重建可能导致 SQLite 数据丢失。

## 4. 验证

先访问 `/health`，再使用正常登录流程取得 HttpOnly 会话 Cookie，访问需要认证的模型状态与预热接口。不要使用旧文档中的 `sk_admin_demo`、`sk_viewer_demo` 等固定 Key；它们不是有效的生产凭据，也不应重新加入文档或代码。

## 5. 安全边界与限制

- 本地模型只从 `/app/models/` 下的预置目录加载。
- Transformers 加载时关闭 `trust_remote_code`，并要求 safetensors。
- 模型下载、模型版本校验和恶意模型扫描属于部署前流程，不由线上应用自动完成。
- 该方案仍需在目标平台验证镜像构建、内存占用、持久化和访问控制后才能用于真实业务。
