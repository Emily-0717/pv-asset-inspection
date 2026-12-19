# -*- coding: utf-8 -*-
"""一次性创建首个生产平台管理员。

此脚本必须由操作者在受控环境中手动执行；应用启动时绝不会自动调用。
成功后 users 表不再为空，后续重复执行会拒绝，不提供覆盖或重置路径。
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import load_settings  # noqa: E402
from app.db import connect, init_schema, new_id, now_iso  # noqa: E402
from app.security import ROLE_POLICY, hash_key, hash_password  # noqa: E402


_USERNAME = re.compile(r"^[A-Za-z0-9_.-]{3,40}$")


def provision_first_admin(
    settings,
    *,
    username: str,
    password: str,
    name: str,
    tenant_name: str,
) -> dict[str, str]:
    """仅当 users 表为空时，原子创建平台租户与首个管理员。"""
    username = username.strip()
    name = name.strip()
    tenant_name = tenant_name.strip()
    if settings.app.env != "production":
        raise RuntimeError("首个生产管理员初始化仅允许 app.env=production")
    if not _USERNAME.fullmatch(username):
        raise ValueError("用户名须为 3–40 位字母、数字、点、下划线或连字符")
    if not 16 <= len(password) <= 128:
        raise ValueError("初始口令长度须为 16–128 个字符")
    if not 2 <= len(name) <= 40:
        raise ValueError("管理员显示名称长度须为 2–40 个字符")
    if not 2 <= len(tenant_name) <= 60:
        raise ValueError("平台租户名称长度须为 2–60 个字符")

    init_schema(settings)
    conn = connect(settings.storage.db_path)
    try:
        # SQLite 写锁确保两个并发初始化进程不能同时通过空库检查。
        conn.execute("BEGIN IMMEDIATE")
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count:
            raise RuntimeError("users 表并非空表；首个管理员初始化只能执行一次")

        tenant_id = new_id("t")
        user_id = new_id("u")
        created_at = now_iso()
        conn.execute(
            "INSERT INTO tenants(tenant_id,name,plan,status,created_at) VALUES(?,?,?,?,?)",
            (tenant_id, tenant_name, "enterprise", "active", created_at),
        )
        # api_key_hash 是旧 schema 的必填列。生成不可恢复的随机值；
        # 首个管理员通过用户名口令登录，不向终端输出任何 API Key。
        conn.execute(
            """INSERT INTO users(
                   user_id,tenant_id,name,role,tier,api_key_hash,status,created_at,
                   username,password_hash
               ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                user_id, tenant_id, name, "platform_admin",
                ROLE_POLICY["platform_admin"]["tier"],
                hash_key(secrets.token_urlsafe(32)),
                "active", created_at, username, hash_password(password),
            ),
        )
        conn.execute(
            """INSERT INTO audit(
                   audit_id,tenant_id,actor_id,actor_role,action,object_type,
                   object_id,before_json,after_json,request_id,created_at
               ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                new_id("aud"), tenant_id, user_id, "platform_admin",
                "FIRST_ADMIN_PROVISION", "user", user_id, None,
                json.dumps({"username": username, "role": "platform_admin"}, ensure_ascii=False),
                None, created_at,
            ),
        )
        conn.commit()
        return {"tenant_id": tenant_id, "user_id": user_id, "username": username}
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()


def main() -> int:
    """从环境变量读取一次性引导参数；绝不回显口令或 API Key。"""
    required = {
        "SOLAR_BOOTSTRAP_USERNAME": os.environ.get("SOLAR_BOOTSTRAP_USERNAME", ""),
        "SOLAR_BOOTSTRAP_PASSWORD": os.environ.get("SOLAR_BOOTSTRAP_PASSWORD", ""),
        "SOLAR_BOOTSTRAP_NAME": os.environ.get("SOLAR_BOOTSTRAP_NAME", ""),
        "SOLAR_BOOTSTRAP_TENANT_NAME": os.environ.get("SOLAR_BOOTSTRAP_TENANT_NAME", ""),
    }
    missing = [key for key, value in required.items() if not value]
    if missing:
        print("缺少必需环境变量: " + ", ".join(missing), file=sys.stderr)
        return 2

    settings = load_settings()
    result = provision_first_admin(
        settings,
        username=required["SOLAR_BOOTSTRAP_USERNAME"],
        password=required["SOLAR_BOOTSTRAP_PASSWORD"],
        name=required["SOLAR_BOOTSTRAP_NAME"],
        tenant_name=required["SOLAR_BOOTSTRAP_TENANT_NAME"],
    )
    print("首个生产平台管理员已创建。")
    print(f"用户名: {result['username']}")
    print(f"用户 ID: {result['user_id']}")
    print(f"平台租户 ID: {result['tenant_id']}")
    print("请清除初始化环境变量，并通过 HTTPS 登录后立即按组织流程管理账号。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # 不打印环境变量、密码、数据库记录或完整 traceback。
        print(f"管理员初始化失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
