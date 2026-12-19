# -*- coding: utf-8 -*-
"""MVP 启动入口：读 config.yaml 后交给 uvicorn 单进程运行。

本地：
    python run.py
    # 或：uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8010

线上（容器 / 云平台）：
    HOST=0.0.0.0 PORT=8080 python run.py
    # 仅 SOLAR_DEMO_SEED=1 且 app.env=dev 时初始化合成演示数据
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import uvicorn

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # 允许 import app / scripts（容器里也可以 python run.py 直接起）

from app.config import load_settings  # noqa: E402
from app.main import create_app  # noqa: E402


def _seed_if_needed(settings) -> dict[str, int] | None:
    """仅在明确设置 SOLAR_DEMO_SEED=1 且为 dev 环境时灌入合成演示数据。"""
    if os.environ.get("SOLAR_DEMO_SEED") != "1":
        return None
    if settings.app.env != "dev":
        raise RuntimeError("禁止在非 dev 环境灌入演示数据")
    if len(os.environ.get("SOLAR_DEMO_PASSWORD", "")) < 12:
        # 不自动生成并打印口令：日志可能被云平台、监控或协作者读取。
        # 演示环境必须由操作者通过 Secret/环境变量显式提供。
        raise RuntimeError("请先设置 SOLAR_DEMO_PASSWORD（至少 12 个字符）；不会将口令写入日志")
    from scripts.bootstrap import bootstrap
    return bootstrap()


if __name__ == "__main__":
    settings = load_settings()
    counts = _seed_if_needed(settings)
    if counts is not None:
        print(f"[seed] {counts}", flush=True)

    # 云平台用 PORT 注入；本地仍按 config.yaml 的 127.0.0.1:8010
    host = os.environ.get("HOST", settings.server.host)
    port = int(os.environ.get("PORT", str(settings.server.port)))
    uvicorn.run(
        create_app(settings=settings),
        host=host,
        port=port,
        # 云平台（Render 等）在反向代理后：信任代理的 X-Forwarded-Proto/Host，
        # 否则 request.url.scheme 仍是 http，CSRF 的 Origin 校验会把所有 HTTPS 请求拒掉。
        proxy_headers=True,
        # 默认只信任本机代理；容器/云平台必须显式配置代理 IP 或 CIDR，禁止默认信任任意来源。
        forwarded_allow_ips=os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1,::1"),
        log_config=None,  # 保留我们自己的 JSON 日志，不让 uvicorn 覆盖
    )
