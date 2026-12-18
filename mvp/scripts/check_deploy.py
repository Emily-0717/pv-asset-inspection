# -*- coding: utf-8 -*-
"""线上部署自检：给一个 URL，逐项验证服务是否真的可用。

为什么单独写：浏览器打开一次只能看到首页，很容易"首页能开就算上线"，
而实际评审会看 /health、控制台、图谱、检索。这个脚本把这几项一次跑完，
并且容忍免费实例冷启动（默认最多等 90 秒）。

用法：
    python scripts/check_deploy.py https://xxx.onrender.com
    # 演示口令来自 SOLAR_DEMO_PASSWORD；API Key 已改为随机生成，需显式传 --key
    $env:SOLAR_DEMO_PASSWORD='...' ; python scripts/check_deploy.py https://xxx.onrender.com
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

CHECKS: list[tuple[str, bool, str]] = []
COOKIE = ""


def check(name: str, passed: bool, detail: str) -> None:
    """记录一项检查并打印。"""
    CHECKS.append((name, passed, detail))
    print(f"{'PASS' if passed else 'FAIL'}  {name}  {detail}")


def http(url: str, key: str | None = None, timeout: int = 20) -> tuple[int, bytes]:
    """GET 一次，返回状态码与响应体；网络错误返回 (0, 空)。"""
    req = urllib.request.Request(url, headers={"User-Agent": "deploy-check"})
    if key:
        req.add_header("X-API-Key", key)
    if COOKIE:
        req.add_header("Cookie", COOKIE)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception:
        return 0, b""


def post_json(url: str, payload: dict, timeout: int = 20) -> tuple[int, bytes]:
    """POST JSON；用于登录接口。"""
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "deploy-check"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            # 登录成功后服务端用 HttpOnly Cookie 维持会话，后续请求带上它
            raw = resp.headers.get("Set-Cookie", "")
            if raw:
                global COOKIE
                COOKIE = raw.split(";", 1)[0]
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception:
        return 0, b""


def wait_ready(base: str, wait_seconds: int) -> bool:
    """冷启动等待：免费实例可能要 30–60 秒才醒。"""
    deadline = time.time() + wait_seconds
    attempt = 0
    while time.time() < deadline:
        attempt += 1
        code, body = http(base + "/health", timeout=15)
        print(f"  wait {attempt}: HTTP {code}")
        if code == 200:
            try:
                return bool(json.loads(body).get("ok"))
            except json.JSONDecodeError:
                return False
        time.sleep(6)
    return False


def main() -> int:
    """跑完所有检查并返回退出码。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("base", help="服务根地址，如 https://xxx.onrender.com")
    parser.add_argument("--key", default=os.environ.get("SOLAR_VERIFY_KEY", ""), help="API Key（可选）")
    parser.add_argument("--password", default=os.environ.get("SOLAR_DEMO_PASSWORD", ""), help="演示账号口令")
    parser.add_argument("--wait", type=int, default=90, help="冷启动最长等待秒数")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    print(f"target: {base}")
    ready = wait_ready(base, args.wait)
    check("冷启动就绪", ready, "health 200" if ready else "超过等待时间仍不可达（000/超时）")
    if not ready:
        print("\n可能原因：服务未部署成功 / 正在冷启动 / URL 写错。详见 DEPLOY.md 的 000 排查。")
        return 1

    code, body = http(base + "/health")
    try:
        health = json.loads(body)["data"]
    except Exception:
        health = {}
    check("health 字段", code == 200 and health.get("status") == "ok",
          f"env={health.get('env')} model={health.get('model_enabled')} ver={health.get('threshold_version')}")
    check("构建版本", bool(health.get("commit")), f"commit={health.get('commit')}")

    code, body = http(base + "/login")
    check("登录页", code == 200 and "登录" in body.decode("utf-8", "ignore"), f"HTTP {code}")

    code, body = post_json(base + "/auth/login", {"username": "asset", "password": args.password})
    try:
        role = json.loads(body)["data"]["user"]["role"]
    except Exception:
        role = "-"
    check("登录接口", code == 200 and role == "asset_manager", f"role={role}")

    code, body = http(base + "/console")
    check("控制台页面", code == 200 and "分流控制台" in body.decode("utf-8", "ignore"), f"HTTP {code}")

    code, body = http(base + "/docs")
    check("Swagger 文档", code == 200, f"HTTP {code}")

    code, body = http(base + f"/wiki/view?api_key={args.key}")
    check("知识图谱页", code == 200 and "知识图谱" in body.decode("utf-8", "ignore"), f"HTTP {code}")

    code, body = http(base + "/assets", key=args.key)
    try:
        count = json.loads(body)["data"]["count"]
    except Exception:
        count = -1
    check("演示数据", code == 200 and count >= 0, f"assets={count}")

    code, body = http(base + "/knowledge/search?q=%E7%A7%AF%E7%81%B0&top_k=3", key=args.key)
    try:
        hits = len(json.loads(body)["data"]["items"])
    except Exception:
        hits = -1
    check("检索可用", code == 200 and hits > 0, f"hits={hits}")

    passed = sum(1 for _, ok, _ in CHECKS if ok)
    print(f"\n{'ALL CHECKS PASSED' if passed == len(CHECKS) else 'CHECKS FAILED'} ({passed}/{len(CHECKS)})")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
