# -*- coding: utf-8 -*-
"""身份与权限：API Key 认证 + 角色能力表 + 租户隔离。

设计取舍：
- 不做注册/密码，MVP 用一次性 API Key（管理员创建时返回一次），
  比"用户名密码"少一半攻击面，也符合"默认拒绝"。
- 角色能力表写在代码而不是库表：能力项与路由一一对应，改代码即改权限，
  避免"库里偷偷加了一行就多给了一个权限"。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable

from fastapi import Depends, Request

from .db import get_conn
from .errors import AppError, ErrorCode

# 能力项：与路由一一对应，新增路由必须在这里出现
CAP_KNOWLEDGE_READ = "knowledge:read"
CAP_KNOWLEDGE_WRITE = "knowledge:write"
CAP_WIKI_READ = "wiki:read"
CAP_WIKI_WRITE = "wiki:write"
CAP_AGENT_ASK = "agent:ask"
CAP_TRIAGE_ADVISE = "triage:advise"
CAP_TRIAGE_CONFIRM = "triage:confirm"
CAP_ADMIN_USERS = "admin:users"
CAP_ADMIN_TENANTS = "admin:tenants"
CAP_AUDIT_READ = "audit:read"
CAP_ASSET_READ = "asset:read"
CAP_ASSET_WRITE = "asset:write"
CAP_INSPECTION_WRITE = "inspection:write"
CAP_DECISION_EXPORT = "decision:export"
CAP_METRICS_READ = "metrics:read"

ALL_CAPS = {
    CAP_KNOWLEDGE_READ, CAP_KNOWLEDGE_WRITE, CAP_WIKI_READ, CAP_WIKI_WRITE,
    CAP_AGENT_ASK, CAP_TRIAGE_ADVISE, CAP_TRIAGE_CONFIRM,
    CAP_ADMIN_USERS, CAP_ADMIN_TENANTS, CAP_AUDIT_READ,
    CAP_ASSET_READ, CAP_ASSET_WRITE, CAP_INSPECTION_WRITE, CAP_DECISION_EXPORT,
    CAP_METRICS_READ,
}

# 角色 → 能力集合；tier 是给界面看的层级，cap 才是真正的闸门
ROLE_POLICY: dict[str, dict] = {
    # SaaS 管理员：跨租户，可建租户、建用户，但不碰业务结论
    "platform_admin": {"tier": "SaaS", "caps": ALL_CAPS},
    # 租户管理员：本租户内管人管知识，额度与租户由平台侧控制
    "tenant_admin": {
        "tier": "L3",
        "caps": {
            CAP_KNOWLEDGE_READ, CAP_KNOWLEDGE_WRITE, CAP_WIKI_READ, CAP_WIKI_WRITE,
            CAP_AGENT_ASK, CAP_TRIAGE_ADVISE, CAP_TRIAGE_CONFIRM,
            CAP_ADMIN_USERS, CAP_AUDIT_READ,
            CAP_ASSET_READ, CAP_ASSET_WRITE, CAP_INSPECTION_WRITE, CAP_DECISION_EXPORT,
            CAP_METRICS_READ,
        },
    },
    # 资产经理：能确认分流结论与导出，不能改原始数据（由写入能力缺失来体现）
    "asset_manager": {
        "tier": "L3",
        "caps": {CAP_KNOWLEDGE_READ, CAP_WIKI_READ, CAP_AGENT_ASK, CAP_TRIAGE_ADVISE,
                 CAP_TRIAGE_CONFIRM, CAP_AUDIT_READ, CAP_ASSET_READ, CAP_DECISION_EXPORT, CAP_METRICS_READ},
    },
    # 安全专员：独立卡点，可看审计、可看结论队列、可驳回
    "safety_officer": {
        "tier": "L3",
        "caps": {CAP_KNOWLEDGE_READ, CAP_WIKI_READ, CAP_AGENT_ASK, CAP_TRIAGE_ADVISE,
                 CAP_TRIAGE_CONFIRM, CAP_AUDIT_READ, CAP_ASSET_READ, CAP_METRICS_READ},
    },
    # 清洗调度员：能写知识、能确认清洗类结论，不能确认限功率（服务层再判）
    "cleaning_dispatcher": {
        "tier": "L2",
        "caps": {CAP_KNOWLEDGE_READ, CAP_KNOWLEDGE_WRITE, CAP_WIKI_READ, CAP_AGENT_ASK,
                 CAP_TRIAGE_ADVISE, CAP_TRIAGE_CONFIRM, CAP_ASSET_READ, CAP_METRICS_READ, CAP_DECISION_EXPORT},
    },
    # 数据工程师：管数据与知识，不改业务结论
    "data_engineer": {
        "tier": "L2",
        "caps": {CAP_KNOWLEDGE_READ, CAP_KNOWLEDGE_WRITE, CAP_WIKI_READ, CAP_WIKI_WRITE,
                 CAP_AGENT_ASK, CAP_TRIAGE_ADVISE, CAP_ASSET_READ, CAP_ASSET_WRITE, CAP_METRICS_READ},
    },
    # 巡检员：写现场知识与巡检记录，不能导出全站
    "inspector": {
        "tier": "L2",
        "caps": {CAP_KNOWLEDGE_READ, CAP_KNOWLEDGE_WRITE, CAP_WIKI_READ, CAP_AGENT_ASK,
                 CAP_TRIAGE_ADVISE, CAP_ASSET_READ, CAP_INSPECTION_WRITE, CAP_METRICS_READ},
    },
    # 财务：只读汇总 + 图谱只读，不给任何写权限
    "finance_manager": {"tier": "L1", "caps": {CAP_KNOWLEDGE_READ, CAP_WIKI_READ, CAP_AGENT_ASK, CAP_METRICS_READ}},
    # 只读访客：可看知识、图谱与资产台账，不涉及明细写入
    "viewer": {"tier": "L1", "caps": {CAP_KNOWLEDGE_READ, CAP_WIKI_READ, CAP_AGENT_ASK,
                                      CAP_ASSET_READ}},
}


@dataclass
class Principal:
    """当前请求主体；所有路由只能拿到它，拿不到原始 Key。"""

    user_id: str
    tenant_id: str
    name: str
    role: str
    tier: str
    caps: set[str] = field(default_factory=set)

    def has(self, cap: str) -> bool:
        """能力判断统一入口，避免各处自己拼集合。"""
        return cap in self.caps

    @property
    def is_platform_admin(self) -> bool:
        """平台管理员是唯一可跨租户的角色。"""
        return self.role == "platform_admin"


def hash_key(raw: str) -> str:
    """Key 只存哈希；库里泄露也无法直接拿来调用。"""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _extract_key(request: Request) -> str | None:
    """仅接受请求头中的 API Key；不从 URL 查询参数读取凭据。"""
    key = request.headers.get("X-API-Key")
    if key:
        return key.strip()
    return None


# ---------- 登录态 ----------
_PBKDF2_ROUNDS = 120_000
# 存储哈希里的轮数来自数据库，必须设范围：过小会弱化口令，过大可被用来打 CPU。
_MIN_PBKDF2_ROUNDS = 100_000
_MAX_PBKDF2_ROUNDS = 2_000_000


def hash_password(password: str) -> str:
    """PBKDF2-SHA256 加盐哈希；格式 pbkdf2$轮数$盐$摘要。"""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), _PBKDF2_ROUNDS
    ).hex()
    return f"pbkdf2${_PBKDF2_ROUNDS}${salt}${digest}"


def verify_password(password: str, stored: str | None) -> bool:
    """常量时间比较；格式不对一律判失败，不抛异常。"""
    if not stored:
        return False
    try:
        algo, rounds, salt, digest = stored.split("$")
        if algo != "pbkdf2":
            return False
        rounds_int = int(rounds)
        if not (_MIN_PBKDF2_ROUNDS <= rounds_int <= _MAX_PBKDF2_ROUNDS):
            return False
        if len(salt) != 32 or len(digest) != 64:
            return False
        calc = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), rounds_int
        ).hex()
        return hmac.compare_digest(calc, digest)
    except (ValueError, TypeError):
        return False


def _now() -> datetime:
    """统一 UTC 时间。"""
    return datetime.now(timezone.utc)


def create_session(conn: sqlite3.Connection, user_id: str, tenant_id: str, hours: int) -> tuple[str, str]:
    """签发会话令牌；库里只存哈希，令牌只在响应里出现一次。"""
    token = secrets.token_urlsafe(32)
    expires = (_now() + timedelta(hours=hours)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    conn.execute(
        "INSERT INTO sessions(token_hash, user_id, tenant_id, created_at, expires_at) VALUES(?,?,?,?,?)",
        (hash_key(token), user_id, tenant_id, _now().isoformat().replace("+00:00", "Z"), expires),
    )
    conn.commit()
    return token, expires


def revoke_session(conn: sqlite3.Connection, token: str) -> None:
    """登出：删除会话，令牌立即失效。"""
    conn.execute("DELETE FROM sessions WHERE token_hash=?", (hash_key(token),))
    conn.commit()


def _principal_from_row(row: sqlite3.Row) -> Principal:
    """行转主体；角色不在白名单按未登记处理。"""
    policy = ROLE_POLICY.get(row["role"])
    if policy is None:
        raise AppError(ErrorCode.AUTH_INVALID, 401, "角色未登记")
    return Principal(
        user_id=row["user_id"],
        tenant_id=row["tenant_id"],
        name=row["name"],
        role=row["role"],
        tier=policy["tier"],
        caps=set(policy["caps"]),
    )


def login(conn: sqlite3.Connection, username: str, password: str, hours: int) -> dict:
    """用户名密码登录。

    失败行为：用户不存在、口令错误、账号/租户停用，统一抛 401（不泄漏是哪一种）。
    """
    row = conn.execute(
        """SELECT u.*, t.status AS tenant_status
           FROM users u JOIN tenants t ON t.tenant_id = u.tenant_id
           WHERE u.username = ?""",
        (username,),
    ).fetchone()
    if row is None or not verify_password(password, row["password_hash"]):
        raise AppError(ErrorCode.AUTH_INVALID, 401, "用户名或密码错误")
    if row["status"] != "active" or row["tenant_status"] != "active":
        raise AppError(ErrorCode.AUTH_INVALID, 401, "账号已停用")

    token, expires = create_session(conn, row["user_id"], row["tenant_id"], hours)
    principal = _principal_from_row(row)
    return {
        "token": token,
        "expires_at": expires,
        "user": {
            "user_id": principal.user_id,
            "tenant_id": principal.tenant_id,
            "name": principal.name,
            "role": principal.role,
            "tier": principal.tier,
            "caps": sorted(principal.caps),
        },
    }


def get_principal(
    request: Request,
    conn: sqlite3.Connection = Depends(get_conn),
) -> Principal:
    """解析调用方身份：显式 Bearer 优先，其次请求头 API Key，最后浏览器会话 Cookie。

    不同凭据互不兜底：某种凭据被明确提供但无效时，直接拒绝，避免无效会话降级。
    """
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        session_row = conn.execute(
            """SELECT u.*, t.status AS tenant_status
               FROM sessions s
               JOIN users u ON u.user_id = s.user_id
               JOIN tenants t ON t.tenant_id = u.tenant_id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (hash_key(token), _now().isoformat().replace("+00:00", "Z")),
        ).fetchone()
        if session_row is not None and session_row["status"] == "active" and session_row["tenant_status"] == "active":
            return _principal_from_row(session_row)
        raise AppError(ErrorCode.AUTH_INVALID, 401, "登录已过期，请重新登录")

    raw = _extract_key(request)
    if raw:
        row = conn.execute(
            """SELECT u.*, t.status AS tenant_status
               FROM users u JOIN tenants t ON t.tenant_id = u.tenant_id
               WHERE u.api_key_hash = ?""",
            (hash_key(raw),),
        ).fetchone()
        if row is None or row["status"] != "active" or row["tenant_status"] != "active":
            raise AppError(ErrorCode.AUTH_INVALID, 401, "API Key 无效或已停用")
        return _principal_from_row(row)

    token = request.cookies.get("solar_session")
    if token:
        session_row = conn.execute(
            """SELECT u.*, t.status AS tenant_status
               FROM sessions s
               JOIN users u ON u.user_id = s.user_id
               JOIN tenants t ON t.tenant_id = u.tenant_id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (hash_key(token), _now().isoformat().replace("+00:00", "Z")),
        ).fetchone()
        if session_row is not None and session_row["status"] == "active" and session_row["tenant_status"] == "active":
            return _principal_from_row(session_row)
        raise AppError(ErrorCode.AUTH_INVALID, 401, "登录已过期，请重新登录")

    raise AppError(ErrorCode.AUTH_MISSING, 401, "缺少登录令牌或 X-API-Key")


def require(*caps: str) -> Callable[..., Principal]:
    """生成路由依赖：要求同时具备全部能力。

    为什么用工厂：路由声明式写依赖，权限判断在进入业务函数之前完成，
    业务里不会出现"忘了判断"的分支。
    """

    def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        missing = [c for c in caps if c not in principal.caps]
        if missing:  # 缺任意一项即拒绝，并说明缺哪项
            raise AppError(
                ErrorCode.ROLE_FORBIDDEN, 403, f"角色 {principal.role} 缺少权限: {','.join(missing)}"
            )
        return principal

    return _dep


def resolve_tenant(principal: Principal, requested: str | None) -> str:
    """确定本次操作的目标租户；非平台管理员不得跨租户。

    为什么单独抽：跨租户读是最容易被忽略的越权，集中一处才能保证每条 SQL
    都拿到"经校验的 tenant_id"，而不是直接信任 query 参数。
    """
    if not requested or requested == principal.tenant_id:
        return principal.tenant_id
    if principal.is_platform_admin:
        return requested
    raise AppError(ErrorCode.TENANT_FORBIDDEN, 403, "不得访问其他租户数据")


def ensure_caps(principal: Principal, caps: Iterable[str]) -> None:
    """非依赖场景（如按候选类型细分确认权）复用同一套判断。"""
    missing = [c for c in caps if c not in principal.caps]
    if missing:
        raise AppError(ErrorCode.ROLE_FORBIDDEN, 403, f"缺少权限: {','.join(missing)}")
