# -*- coding: utf-8 -*-
"""验证修复：网关注入假 Bearer 时，X-API-Key 能否兜底鉴权。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app

settings = load_settings(str(ROOT / "config.yaml"))
app = create_app(settings=settings)

with TestClient(app) as client:
    # 1. 正常登录仍可用
    r = client.post("/auth/login", json={"username": "asset", "password": "demo1234"})
    assert r.status_code == 200, (r.status_code, r.text)
    token = r.json()["data"]["token"]
    print("LOGIN_OK token_len=", len(token))

    # 2. 真 Bearer 仍可用
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, (r.status_code, r.text)
    print("BEARER_OK role=", r.json()["data"]["role"])

    # 3. 模拟网关：注入假 Bearer + 有效 X-API-Key，应回退到 API Key 成功
    r = client.get("/auth/me", headers={
        "Authorization": "Bearer GATEWAY_FAKE_TOKEN",
        "X-API-Key": "sk_asset_demo",
    })
    assert r.status_code == 200, (r.status_code, r.text)
    print("FALLBACK_OK role=", r.json()["data"]["role"])

    # 4. 仅有假 Bearer、无有效凭据：仍应 401，安全边界没被打开
    r = client.get("/auth/me", headers={"Authorization": "Bearer GATEWAY_FAKE_TOKEN"})
    assert r.status_code == 401, (r.status_code, r.text)
    print("FAKE_REJECTED code=", r.json()["error"]["code"])

print("ALL FIX CHECKS PASSED")
