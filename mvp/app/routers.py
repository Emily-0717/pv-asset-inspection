# -*- coding: utf-8 -*-
"""HTTP 路由：鉴权 → 参数校验 → 业务 → 审计 → 统一信封。"""
from __future__ import annotations

import ipaddress
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse

from .services import rag, wiki
from .services import assets as asset_svc
from .services import decisions as decision_svc
from .services import metrics as metric_svc
from .config import Settings
from .db import audit, get_conn, new_id, now_iso
from .errors import AppError, ErrorCode
from .response import ok
from .schemas import (
    AskIn,
    AssetIn,
    ConfirmIn,
    DecisionIn,
    DefectCloseIn,
    DocIn,
    ExportIn,
    InspectionIn,
    InspectionSubmitIn,
    LoginIn,
    SafetyIn,
    TenantIn,
    TriageIn,
    UserIn,
    UserPatchIn,
    WikiEdgeIn,
    WikiNodeIn,
)
from .security import (
    CAP_ADMIN_TENANTS,
    CAP_ADMIN_USERS,
    CAP_AGENT_ASK,
    CAP_ASSET_READ,
    CAP_ASSET_WRITE,
    CAP_AUDIT_READ,
    CAP_DECISION_EXPORT,
    CAP_INSPECTION_WRITE,
    CAP_KNOWLEDGE_READ,
    CAP_KNOWLEDGE_WRITE,
    CAP_METRICS_READ,
    CAP_TRIAGE_ADVISE,
    CAP_TRIAGE_CONFIRM,
    CAP_WIKI_READ,
    CAP_WIKI_WRITE,
    ROLE_POLICY,
    Principal,
    get_principal,
    hash_key,
    login as security_login,
    require,
    resolve_tenant,
    revoke_session,
)
from .services.harness import Harness
from .services.triage import advise

router = APIRouter()


def _html_response(request: Request, html: str) -> HTMLResponse:
    """Attach the request-scoped CSP nonce to trusted inline script/style elements."""
    nonce = getattr(request.state, "csp_nonce", None)
    if nonce:
        html = html.replace("<script", f'<script nonce="{nonce}"')
        html = html.replace("<style", f'<style nonce="{nonce}"')
    return HTMLResponse(html)


def _client_ip(request: Request) -> str:
    """Resolve the client address without trusting spoofable forwarding headers.

    X-Forwarded-For is honored only when the direct TCP peer belongs to an
    explicitly configured trusted proxy CIDR. With no configuration, use the
    socket peer address and ignore all forwarding headers.
    """
    peer = request.client.host if request.client else "unknown"
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer

    trusted_networks = []
    for item in os.environ.get("SOLAR_TRUSTED_PROXY_CIDRS", "").split(","):
        item = item.strip()
        if not item:
            continue
        try:
            trusted_networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            # Invalid proxy configuration must fail closed: do not trust XFF.
            continue

    if not any(peer_ip in network for network in trusted_networks):
        return str(peer_ip)

    forwarded = request.headers.get("x-forwarded-for", "")
    candidate = forwarded.split(",", 1)[0].strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return str(peer_ip)


def _settings(request: Request) -> Settings:
    """配置在 app.state 上，路由通过依赖注入式函数取，避免全局单例。"""
    return request.app.state.settings


def _rid(request: Request) -> str:
    """请求 ID 由中间件塞入；直接调用（测试）时兜底为 unknown。"""
    return getattr(request.state, "request_id", "unknown")


def _audit(
    conn: sqlite3.Connection,
    request: Request,
    principal: Principal,
    action: str,
    object_type: str,
    object_id: str | None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    """路由内审计的薄封装，保证 request_id 与 actor 不遗漏。"""
    audit(
        conn,
        tenant_id=principal.tenant_id,
        actor_id=principal.user_id,
        actor_role=principal.role,
        action=action,
        object_type=object_type,
        object_id=object_id,
        before=before,
        after=after,
        request_id=_rid(request),
    )


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    """存活与能力探针；不返回任何密钥或库路径。"""
    s = _settings(request)
    # Render 会注入 RENDER_GIT_COMMIT；本地启动则显示 local，便于确认线上构建版本
    commit = os.environ.get("RENDER_GIT_COMMIT", "local")[:7]
    return ok(
        {
            "status": "ok",
            "env": s.app.env,
            "commit": commit,
            "synthetic_only": s.app.synthetic_only,
            "model_enabled": s.model.chat_enabled,
            "embedding_enabled": s.model.embedding_enabled,
            "rag_mode": s.rag.mode,
            "threshold_version": s.threshold_version,
            "timezone": s.app.timezone,
        }
    )


@router.get("/model/status")
async def model_status(
    request: Request,
    principal: Principal = Depends(require(CAP_AGENT_ASK)),
) -> dict[str, Any]:
    """探测模型服务是否可达（Ollama / OpenAI 兼容都一样）。

    为什么单独一个接口：/health 只看配置，不看连通性；本地 Ollama 没启动时，
    只有真正发一次 /models 才知道是"没配"还是"配了但服务没起"。
    """
    cfg = _settings(request).model
    info: dict[str, Any] = {
        "enabled": cfg.chat_enabled,
        "provider": cfg.provider,
        "base_url": cfg.base_url,
        "model": cfg.model,
        "embedding_model": cfg.embedding_model,
        "reachable": False,
        "models": [],
        "hint": "",
    }
    # 本地模式没有 /models 接口，用“权重是否已加载”判断可达性
    if cfg.provider == "local":
        loaded = getattr(request.app.state.gateway, "_model", None) is not None
        info.update({
            "model": cfg.local_model,
            "reachable": loaded,
            "models": [cfg.local_model] if loaded else [],
            "hint": "进程内 transformers 模型；调用 /model/warmup 或首次提问时加载权重",
        })
        return ok(info)
    if not cfg.base_url:
        info["hint"] = "未配置 base_url；参考 mvp/config.ollama.yaml"
        return ok(info)
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            resp = await client.get(
                cfg.base_url.rstrip("/") + "/models",
                headers={"Authorization": f"Bearer {cfg.api_key}"},
            )
        if resp.status_code == 200:
            info["reachable"] = True
            info["models"] = [m.get("id") for m in resp.json().get("data", [])][:20]
        else:
            info["hint"] = f"模型服务返回 {resp.status_code}"
    except httpx.HTTPError as exc:
        # 连不上不算服务故障，只作为状态返回，避免把整个 /health 拖红
        info["hint"] = f"无法连接模型服务: {type(exc).__name__}"
    return ok(info)


@router.post("/auth/login")
def auth_login(
    payload: LoginIn,
    request: Request,
    response: Response,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """用户名口令登录；按来源地址执行 15 分钟窗口、5 次失败锁定。"""
    # 按可信解析后的来源地址 + 用户名限速；不能直接信任客户端可伪造的 X-Forwarded-For。
    client_host = _client_ip(request)
    client_key = hash_key(f"{client_host}|{payload.username.lower()}")
    now = time.time()
    # Serialize the read/check/update sequence across processes sharing this
    # SQLite database. Without an immediate write lock, concurrent failures
    # could all observe the same counter and overwrite one another.
    conn.execute("BEGIN IMMEDIATE")
    attempt = conn.execute(
        "SELECT attempts, window_started, locked_until FROM auth_login_attempts WHERE client_key=?",
        (client_key,),
    ).fetchone()
    if attempt and attempt["locked_until"] > now:
        conn.rollback()
        raise AppError(ErrorCode.AUTH_INVALID, 429, "登录尝试过多，请 15 分钟后再试")
    try:
        data = security_login(
            conn, payload.username, payload.password, _settings(request).security.session_hours
        )
    except AppError as exc:
        if exc.status == 401:
            if attempt and now - attempt["window_started"] <= 900:
                count = attempt["attempts"] + 1
                window_started = attempt["window_started"]
            else:
                count = 1
                window_started = now
            locked_until = now + 900 if count >= 5 else 0
            conn.execute(
                "INSERT INTO auth_login_attempts(client_key, attempts, window_started, locked_until) VALUES(?,?,?,?) ON CONFLICT(client_key) DO UPDATE SET attempts=excluded.attempts, window_started=excluded.window_started, locked_until=excluded.locked_until",
                (client_key, count, window_started, locked_until),
            )
            conn.commit()
        else:
            conn.rollback()
        raise
    conn.execute("DELETE FROM auth_login_attempts WHERE client_key=?", (client_key,))
    conn.commit()
    user = data["user"]
    audit(
        conn,
        tenant_id=user["tenant_id"],
        actor_id=user["user_id"],
        actor_role=user["role"],
        action="LOGIN",
        object_type="session",
        object_id=None,
        request_id=_rid(request),
    )
    # 在 HTTPS 反向代理后也要带 Secure；不能只看 app.env（Render 上常是 dev）
    secure_cookie = request.url.scheme == "https" or _settings(request).app.env == "production"
    response.set_cookie(key="solar_session", value=data["token"], max_age=_settings(request).security.session_hours * 3600, httponly=True, secure=secure_cookie, samesite="strict", path="/")
    return ok({"expires_at": data["expires_at"], "user": data["user"]})


@router.post("/auth/logout")
def auth_logout(
    request: Request,
    response: Response,
    principal: Principal = Depends(get_principal),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """登出：删除会话；API Key 调用不受影响。"""
    auth = request.headers.get("Authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else request.cookies.get("solar_session")
    if token:
        revoke_session(conn, token)
    _audit(conn, request, principal, "LOGOUT", "session", None)
    response.delete_cookie("solar_session", path="/", httponly=True, samesite="strict")
    return ok({"logged_out": True})


@router.post("/model/warmup")
async def model_warmup(
    request: Request,
    principal: Principal = Depends(require(CAP_AGENT_ASK)),
) -> dict[str, Any]:
    """预热模型：发一条极短请求，把权重加载进内存/显存。

    为什么需要：本地 Ollama 首次推理要加载模型（几十秒），预热后正常提问
    能降到几秒；这也是自测报告 D3「本地模型慢」的代码层缓解手段。
    """
    s = _settings(request)
    latency = await request.app.state.gateway.warmup()
    return ok({"warmed": True, "model": s.model.model, "latency_ms": latency})


@router.get("/auth/me")
def me(principal: Principal = Depends(get_principal)) -> dict[str, Any]:
    """返回当前身份与能力，便于前端按能力渲染而不是按角色硬编码。"""
    return ok(
        {
            "user_id": principal.user_id,
            "tenant_id": principal.tenant_id,
            "name": principal.name,
            "role": principal.role,
            "tier": principal.tier,
            "caps": sorted(principal.caps),
        }
    )


@router.post("/knowledge/docs")
async def create_doc(
    payload: DocIn,
    request: Request,
    principal: Principal = Depends(require(CAP_KNOWLEDGE_WRITE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """文档入库并建索引；仅具备 knowledge:write 的角色可调用。"""
    result = await rag.ingest(
        conn,
        _settings(request),
        request.app.state.gateway,
        principal,
        title=payload.title,
        content=payload.content,
        doc_type=payload.doc_type,
        source=payload.source,
        version=payload.version,
        synthetic=payload.synthetic,
    )
    _audit(conn, request, principal, "KNOWLEDGE_INGEST", "doc", result["doc_id"],
           after={"title": payload.title, "chunks": result["chunks"]})
    return ok(result)


@router.get("/knowledge/docs")
def list_docs(
    request: Request,
    tenant: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require(CAP_KNOWLEDGE_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """按租户列文档；tenant 参数只对平台管理员生效。"""
    tenant_id = resolve_tenant(principal, tenant)
    rows = conn.execute(
        """SELECT doc_id, title, doc_type, source, version, synthetic, created_at
           FROM knowledge_docs WHERE tenant_id=? AND status='active'
           ORDER BY created_at DESC LIMIT ?""",
        (tenant_id, limit),
    ).fetchall()
    return ok({"items": [dict(r) for r in rows], "count": len(rows)})


@router.get("/knowledge/docs/{doc_id}")
def get_doc(
    doc_id: str,
    request: Request,
    principal: Principal = Depends(require(CAP_KNOWLEDGE_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """文档详情：元信息 + 分块正文，供控制台点开查看原文。"""
    row = conn.execute(
        """SELECT doc_id, title, doc_type, source, version, synthetic, created_at
           FROM knowledge_docs WHERE doc_id=? AND tenant_id=?""",
        (doc_id, principal.tenant_id),
    ).fetchone()
    if row is None:
        # 存在但不属于本租户 → 403；彻底不存在 → 404
        if conn.execute("SELECT 1 FROM knowledge_docs WHERE doc_id=?", (doc_id,)).fetchone():
            raise AppError(ErrorCode.TENANT_FORBIDDEN, 403, "文档不属于当前租户")
        raise AppError(ErrorCode.NOT_FOUND, 404, "文档不存在")
    chunks = conn.execute(
        "SELECT seq, content FROM knowledge_chunks WHERE doc_id=? ORDER BY seq", (doc_id,)
    ).fetchall()
    return ok({**dict(row), "chunks": [{"seq": c["seq"], "content": c["content"]} for c in chunks]})


@router.get("/knowledge/search")
async def search_knowledge(
    request: Request,
    q: str = Query(min_length=1, max_length=200),
    top_k: int = Query(default=5, ge=1, le=10),
    mode: str | None = Query(default=None, pattern="^(fts|vector|hybrid)$"),
    tenant: str | None = Query(default=None),
    principal: Principal = Depends(require(CAP_KNOWLEDGE_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """检索接口；返回命中片段与检索元信息（含是否降级）。"""
    tenant_id = resolve_tenant(principal, tenant)
    hits, meta = await rag.search(
        conn, _settings(request), request.app.state.gateway, tenant_id, q, top_k, mode
    )
    return ok(
        {
            "query": q,
            "meta": meta,
            "items": [
                {
                    "chunk_id": h.chunk_id,
                    "doc_id": h.doc_id,
                    "title": h.title,
                    "snippet": h.content[:220],
                    "score": round(h.score, 6),
                    "source": h.source,
                }
                for h in hits
            ],
        }
    )


@router.post("/wiki/nodes")
def add_node(
    payload: WikiNodeIn,
    request: Request,
    principal: Principal = Depends(require(CAP_WIKI_WRITE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """新增图谱节点；重复标签返回 409。"""
    node = wiki.create_node(
        conn, principal.tenant_id, kind=payload.kind, label=payload.label,
        summary=payload.summary, props=payload.props,
    )
    _audit(conn, request, principal, "WIKI_NODE_CREATE", "wiki_node", node["node_id"],
           after={"label": payload.label})
    return ok(node)


@router.post("/wiki/edges")
def add_edge(
    payload: WikiEdgeIn,
    request: Request,
    principal: Principal = Depends(require(CAP_WIKI_WRITE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """新增有向边；跨租户连边会被拒绝。"""
    edge = wiki.create_edge(
        conn, principal.tenant_id, src_id=payload.src_id, dst_id=payload.dst_id,
        relation=payload.relation, weight=payload.weight, evidence_id=payload.evidence_id,
    )
    _audit(conn, request, principal, "WIKI_EDGE_CREATE", "wiki_edge", edge["edge_id"],
           after={"relation": payload.relation})
    return ok(edge)


@router.get("/wiki/nodes")
def get_nodes(
    request: Request,
    kind: str | None = Query(default=None),
    tenant: str | None = Query(default=None),
    principal: Principal = Depends(require(CAP_WIKI_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """列出节点，可按类型过滤。"""
    tenant_id = resolve_tenant(principal, tenant)
    nodes = wiki.list_nodes(conn, tenant_id, kind)
    return ok({"items": nodes, "count": len(nodes)})


@router.get("/wiki/nodes/{node_id}/neighbors")
def get_neighbors(
    node_id: str,
    request: Request,
    principal: Principal = Depends(require(CAP_WIKI_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """取一跳邻居：回答"这个原因需要哪些证据"。"""
    data = wiki.neighbors(conn, principal.tenant_id, node_id)
    if not data["nodes"]:
        raise AppError(ErrorCode.NOT_FOUND, 404, "节点不存在")
    return ok(data)


@router.get("/wiki/graph")
def get_graph(
    request: Request,
    tenant: str | None = Query(default=None),
    principal: Principal = Depends(require(CAP_WIKI_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """导出整张图，供前端渲染与调试。"""
    tenant_id = resolve_tenant(principal, tenant)
    return ok(wiki.graph(conn, tenant_id))


@router.get("/wiki/view", response_class=HTMLResponse)
def wiki_view(
    request: Request,
    principal: Principal = Depends(require(CAP_WIKI_READ)),
) -> HTMLResponse:
    """单文件 HTML 图视图；浏览器使用同源 HttpOnly 会话 Cookie 鉴权。"""
    # routers.py 位于 app/ 下，static 与之同级，取 parents[0]
    path = Path(__file__).resolve().parents[0] / "static" / "wiki.html"
    return _html_response(request, path.read_text(encoding="utf-8"))


@router.post("/agent/ask")
async def agent_ask(
    payload: AskIn,
    request: Request,
    principal: Principal = Depends(require(CAP_AGENT_ASK)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Agent 问答：工具检索 + 引用 + 轨迹；无模型时退化为检索摘录。"""
    harness = Harness(_settings(request), request.app.state.gateway)
    result = await harness.run(
        conn, principal, payload.question, top_k=payload.top_k, use_wiki=payload.use_wiki
    )
    _audit(conn, request, principal, "AGENT_ASK", "agent_run", result["run_id"],
           after={"degraded": result["degraded"], "citations": len(result["citations"])})
    return ok(result)


@router.get("/agent/runs")
def agent_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require(CAP_AGENT_ASK)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """最近的问答运行记录：模型名、耗时、是否降级、引用数。

    为什么要这个接口：测试要求"证明真的调用了模型"，光有回答不算，
    需要能拿出调用时间、模型名与耗时作为证据。
    """
    rows = conn.execute(
        """SELECT run_id, question, status, model, degraded, latency_ms, citations, created_at
           FROM agent_runs WHERE tenant_id=? ORDER BY created_at DESC LIMIT ?""",
        (principal.tenant_id, limit),
    ).fetchall()
    items = []
    for r in rows:
        try:
            cites = json.loads(r["citations"]) or []
        except json.JSONDecodeError:
            cites = []
        items.append({
            "run_id": r["run_id"], "question": r["question"], "status": r["status"],
            "model": r["model"], "degraded": bool(r["degraded"]),
            "latency_ms": r["latency_ms"], "citations": len(cites),
            "created_at": r["created_at"],
        })
    return ok({"items": items, "count": len(items)})


@router.post("/triage/advise")
def triage_advise(
    payload: TriageIn,
    request: Request,
    principal: Principal = Depends(require(CAP_TRIAGE_ADVISE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """分流建议（不落库、不出结论），证据来自知识图谱。"""
    result = advise(
        conn,
        _settings(request),
        principal.tenant_id,
        unit_code=payload.unit_code,
        actual_kwh=payload.actual_kwh,
        theoretical_kwh=payload.theoretical_kwh,
        irradiance=payload.irradiance,
        alarms=payload.alarms,
        days_since_cleaning=payload.days_since_cleaning,
        shading_logged=payload.shading_logged,
        data_quality_ok=payload.data_quality_ok,
    )
    _audit(conn, request, principal, "TRIAGE_ADVISE", "unit", payload.unit_code,
           after={"candidates": [c["type"] for c in result["candidates"]]})
    return ok(result)


@router.get("/admin/users")
def list_users(
    request: Request,
    tenant: str | None = Query(default=None),
    principal: Principal = Depends(require(CAP_ADMIN_USERS)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """列出租户内用户；平台管理员可指定租户。"""
    tenant_id = resolve_tenant(principal, tenant)
    rows = conn.execute(
        "SELECT user_id, name, role, tier, status, created_at FROM users WHERE tenant_id=? ORDER BY created_at",
        (tenant_id,),
    ).fetchall()
    return ok({"items": [dict(r) for r in rows], "count": len(rows)})


@router.post("/admin/users")
def create_user(
    payload: UserIn,
    request: Request,
    tenant: str | None = Query(default=None),
    principal: Principal = Depends(require(CAP_ADMIN_USERS)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """创建用户并一次性返回 Key；提权路径在这里被掐断。"""
    if payload.role not in ROLE_POLICY:
        raise AppError(ErrorCode.VALIDATION_FAILED, 422, f"未登记角色: {payload.role}")
    # 租户管理员不得创建平台/租户管理员，否则一次误操作就能自建同级账号
    if payload.role in ("platform_admin", "tenant_admin") and not principal.is_platform_admin:
        raise AppError(ErrorCode.ROLE_FORBIDDEN, 403, "只有平台管理员可创建管理员角色")

    tenant_id = resolve_tenant(principal, tenant)
    raw_key = "sk_" + secrets.token_urlsafe(18)
    user_id = new_id("u")
    conn.execute(
        """INSERT INTO users(user_id, tenant_id, name, role, tier, api_key_hash, status, created_at)
           VALUES(?,?,?,?,?,?,?,?)""",
        (user_id, tenant_id, payload.name, payload.role, ROLE_POLICY[payload.role]["tier"],
         # 只存哈希；明文 Key 只在此响应出现一次
         hash_key(raw_key), "active", now_iso()),
    )
    conn.commit()
    _audit(conn, request, principal, "USER_CREATE", "user", user_id,
           after={"role": payload.role, "tenant": tenant_id})
    return ok({"user_id": user_id, "tenant_id": tenant_id, "role": payload.role,
               "api_key": raw_key, "notice": "Key 仅显示一次，请立即保存"})


@router.patch("/admin/users/{user_id}")
def patch_user(
    user_id: str,
    payload: UserPatchIn,
    request: Request,
    principal: Principal = Depends(require(CAP_ADMIN_USERS)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """改角色/状态；before 与 after 都写审计，便于回溯"谁把权限放开的"。"""
    row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, 404, "用户不存在")
    if row["tenant_id"] != principal.tenant_id and not principal.is_platform_admin:
        raise AppError(ErrorCode.TENANT_FORBIDDEN, 403, "不得修改其他租户用户")
    if row["role"] == "platform_admin" and not principal.is_platform_admin:
        raise AppError(ErrorCode.ROLE_FORBIDDEN, 403, "不得修改平台管理员")

    new_role = payload.role or row["role"]
    if new_role not in ROLE_POLICY:
        raise AppError(ErrorCode.VALIDATION_FAILED, 422, f"未登记角色: {new_role}")
    if new_role in ("platform_admin", "tenant_admin") and not principal.is_platform_admin:
        raise AppError(ErrorCode.ROLE_FORBIDDEN, 403, "只有平台管理员可授予管理员角色")

    new_status = payload.status or row["status"]
    conn.execute(
        "UPDATE users SET role=?, tier=?, status=? WHERE user_id=?",
        (new_role, ROLE_POLICY[new_role]["tier"], new_status, user_id),
    )
    conn.commit()
    _audit(conn, request, principal, "USER_UPDATE", "user", user_id,
           before={"role": row["role"], "status": row["status"]},
           after={"role": new_role, "status": new_status})
    return ok({"user_id": user_id, "role": new_role, "status": new_status})


@router.post("/admin/tenants")
def create_tenant(
    payload: TenantIn,
    request: Request,
    principal: Principal = Depends(require(CAP_ADMIN_TENANTS)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """创建租户；仅平台管理员。"""
    tenant_id = new_id("t")
    conn.execute(
        "INSERT INTO tenants(tenant_id, name, plan, status, created_at) VALUES(?,?,?,?,?)",
        (tenant_id, payload.name, payload.plan, "active", now_iso()),
    )
    conn.commit()
    _audit(conn, request, principal, "TENANT_CREATE", "tenant", tenant_id,
           after={"name": payload.name, "plan": payload.plan})
    return ok({"tenant_id": tenant_id, "name": payload.name, "plan": payload.plan})


@router.get("/metrics/summary")
def metrics_summary(
    request: Request,
    principal: Principal = Depends(require(CAP_METRICS_READ)),
) -> dict[str, Any]:
    """T/R/C 12 项指标的口径与采集状态（当前全部待采集）。"""
    return ok(metric_svc.summary())


@router.get("/audit")
def list_audit(
    request: Request,
    tenant: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require(CAP_AUDIT_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """审计查询：按时间倒序，默认只返回本租户。"""
    tenant_id = resolve_tenant(principal, tenant)
    rows = conn.execute(
        """SELECT audit_id, actor_id, actor_role, action, object_type, object_id,
                  before_json, after_json, request_id, created_at
           FROM audit WHERE tenant_id=? ORDER BY created_at DESC LIMIT ?""",
        (tenant_id, limit),
    ).fetchall()
    items = []
    for r in rows:
        item = dict(r)
        for key in ("before_json", "after_json"):  # 还原成对象，前端不用二次 parse
            try:
                item[key] = json.loads(item[key]) if item[key] else None
            except json.JSONDecodeError:
                pass
        items.append(item)
    return ok({"items": items, "count": len(items)})


@router.post("/assets")
def create_asset(
    payload: AssetIn,
    request: Request,
    principal: Principal = Depends(require(CAP_ASSET_WRITE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """登记资产节点（站/单元/组串/逆变器）；父子必须同租户。"""
    asset = asset_svc.create_asset(
        conn, principal.tenant_id, kind=payload.kind, label=payload.label,
        parent_id=payload.parent_id, unit_code=payload.unit_code, capacity_kw=payload.capacity_kw,
    )
    _audit(conn, request, principal, "ASSET_CREATE", "asset", asset["asset_id"],
           after={"kind": payload.kind, "label": payload.label})
    return ok(asset)


@router.get("/assets")
def list_assets(
    request: Request,
    unit_code: str | None = Query(default=None),
    tenant: str | None = Query(default=None),
    principal: Principal = Depends(require(CAP_ASSET_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """列资产台账；前端按 parent_id 自行组树。"""
    tenant_id = resolve_tenant(principal, tenant)
    items = asset_svc.list_assets(conn, tenant_id, unit_code)
    return ok({"items": items, "count": len(items)})


@router.post("/inspections")
def create_inspection(
    payload: InspectionIn,
    request: Request,
    principal: Principal = Depends(require(CAP_INSPECTION_WRITE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """创建计划态巡检任务。"""
    data = asset_svc.create_inspection(
        conn, principal.tenant_id, asset_id=payload.asset_id,
        scheduled_at=payload.scheduled_at, items=payload.items, created_by=principal.user_id,
    )
    _audit(conn, request, principal, "INSPECTION_CREATE", "inspection", data["inspection_id"],
           after={"asset_id": payload.asset_id})
    return ok(data)


@router.get("/inspections")
def list_inspections(
    request: Request,
    status: str | None = Query(default=None, pattern="^(planned|submitted)$"),
    principal: Principal = Depends(require(CAP_ASSET_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """列巡检任务，可按状态过滤。"""
    items = asset_svc.list_inspections(conn, principal.tenant_id, status)
    return ok({"items": items, "count": len(items)})


@router.post("/inspections/{inspection_id}/submit")
def submit_inspection(
    inspection_id: str,
    payload: InspectionSubmitIn,
    request: Request,
    principal: Principal = Depends(require(CAP_INSPECTION_WRITE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """提交巡检结果；有 issue 的项自动生成缺陷。"""
    data = asset_svc.submit_inspection(
        conn, principal.tenant_id, inspection_id,
        [item.model_dump() for item in payload.results], principal.user_id,
    )
    _audit(conn, request, principal, "INSPECTION_SUBMIT", "inspection", inspection_id,
           after={"defects": len(data["defects"])})
    return ok(data)


@router.get("/defects")
def list_defects(
    request: Request,
    status: str | None = Query(default=None, pattern="^(open|closed)$"),
    principal: Principal = Depends(require(CAP_ASSET_READ)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """列缺陷；默认全部。"""
    items = asset_svc.list_defects(conn, principal.tenant_id, status)
    return ok({"items": items, "count": len(items)})


@router.post("/defects/{defect_id}/close")
def close_defect(
    defect_id: str,
    payload: DefectCloseIn,
    request: Request,
    principal: Principal = Depends(require(CAP_INSPECTION_WRITE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """消缺；必须写处置说明，重复关闭返回 409。"""
    data = asset_svc.close_defect(
        conn, principal.tenant_id, defect_id,
        note=payload.note, evidence_id=payload.evidence_id, actor_id=principal.user_id,
    )
    _audit(conn, request, principal, "DEFECT_CLOSE", "defect", defect_id,
           after={"note": payload.note})
    return ok(data)


@router.post("/triage/decisions")
def create_decision(
    payload: DecisionIn,
    request: Request,
    principal: Principal = Depends(require(CAP_TRIAGE_ADVISE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """分流并落库为 pending_confirmation（不是最终结论）。"""
    data = decision_svc.create(
        conn, _settings(request), principal.tenant_id,
        unit_code=payload.unit_code, actual_kwh=payload.actual_kwh,
        theoretical_kwh=payload.theoretical_kwh, irradiance=payload.irradiance,
        alarms=payload.alarms, days_since_cleaning=payload.days_since_cleaning,
        shading_logged=payload.shading_logged, data_quality_ok=payload.data_quality_ok,
        created_by=principal.user_id,
    )
    _audit(conn, request, principal, "DECISION_CREATE", "decision", data["decision_id"],
           after={"candidates": [c["type"] for c in data["candidates"]]})
    return ok(data)


@router.get("/triage/decisions")
def list_decisions(
    request: Request,
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require(CAP_TRIAGE_ADVISE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """列分流结论；状态过滤可选。"""
    items = decision_svc.list_decisions(conn, principal.tenant_id, limit, status)
    return ok({"items": items, "count": len(items)})


@router.get("/triage/decisions/{decision_id}")
def get_decision(
    decision_id: str,
    request: Request,
    principal: Principal = Depends(require(CAP_TRIAGE_ADVISE)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """读单条结论及其双卡点状态。"""
    return ok(decision_svc.get(conn, principal.tenant_id, decision_id))


@router.post("/triage/decisions/{decision_id}/safety")
def safety_review(
    decision_id: str,
    payload: SafetyIn,
    request: Request,
    principal: Principal = Depends(require(CAP_TRIAGE_CONFIRM)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """安全审查卡点；block 会立刻把结论降为 safety_blocked。"""
    data = decision_svc.safety_review(
        conn, principal.tenant_id, decision_id,
        result=payload.result, note=payload.note,
        reviewer_id=principal.user_id, reviewer_role=principal.role,
    )
    _audit(conn, request, principal, "SAFETY_REVIEW", "decision", decision_id,
           after={"result": payload.result, "status": data["status"]})
    return ok(data)


@router.post("/triage/decisions/{decision_id}/confirm")
def confirm_decision(
    decision_id: str,
    payload: ConfirmIn,
    request: Request,
    principal: Principal = Depends(require(CAP_TRIAGE_CONFIRM)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """人工确认卡点；角色按首位候选匹配，且不能与安全审查同一人。"""
    data = decision_svc.confirm(
        conn, principal.tenant_id, decision_id,
        action=payload.action, note=payload.note,
        actor_id=principal.user_id, actor_role=principal.role,
    )
    _audit(conn, request, principal, "DECISION_CONFIRM", "decision", decision_id,
           after={"action": payload.action, "status": data["status"]})
    return ok(data)


@router.post("/triage/decisions/{decision_id}/export")
def export_decision(
    decision_id: str,
    payload: ExportIn,
    request: Request,
    principal: Principal = Depends(require(CAP_DECISION_EXPORT)),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """导出只读建议草稿；未过双卡点一律 409。"""
    data = decision_svc.export_markdown(conn, principal.tenant_id, decision_id, principal.role)
    _audit(conn, request, principal, "DECISION_EXPORT", "decision", decision_id,
           after={"format": payload.format, "bytes": len(data["content"])})
    return ok(data)


@router.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request) -> HTMLResponse:
    """登录页：纯静态单文件，表单提交到 /auth/login。"""
    path = Path(__file__).resolve().parents[0] / "static" / "login.html"
    return _html_response(request, path.read_text(encoding="utf-8"))


@router.get("/console", response_class=HTMLResponse, include_in_schema=False)
def console_page(request: Request) -> HTMLResponse:
    """单文件控制台：概览 / 知识库 / 资产巡检 / 分流结论。

    为什么不做前端工程：约束里只允许 FastAPI 返回单文件 HTML，
    所有交互用原生 fetch + 原生 DOM，免构建、免依赖。
    """
    path = Path(__file__).resolve().parents[0] / "static" / "console.html"
    return _html_response(request, path.read_text(encoding="utf-8"))


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def home(request: Request) -> HTMLResponse:
    """根路径入口页：裸域名直接打开时给人一个能点的页面，而不是 404。

    公开访问、不返回任何数据：只放三个入口链接与一句服务说明。
    """
    html = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>晨曦光伏 · 知识增强分流 MVP</title>
<style>
:root{color-scheme:light}
body{margin:0;padding:28px 20px 40px;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;
     background:#f6f7f4;color:#1f2a1c;line-height:1.65}
.wrap{max-width:640px;margin:0 auto}
h1{font-size:21px;margin:0 0 4px;letter-spacing:.5px}
.sub{font-size:13px;color:#6b7566;margin-bottom:22px}
.card{display:block;background:#fff;border:1px solid #e2e7dc;border-radius:10px;padding:14px 16px;margin-bottom:12px;
      text-decoration:none;color:inherit}
.card:active{background:#f2f5ee}
.t{font-size:15px;font-weight:600;color:#1f2a1c}
.d{font-size:12.5px;color:#6b7566;margin-top:2px}
.tag{display:inline-block;font-size:11px;color:#5b6b4f;background:#eef2e6;border-radius:4px;padding:1px 6px;margin-left:6px;vertical-align:2px}
.note{font-size:12px;color:#8a9285;margin-top:18px;border-top:1px dashed #dfe4d8;padding-top:12px}
code{background:#eef1ea;padding:1px 5px;border-radius:4px;font-size:12px}
</style></head><body><div class="wrap">
<h1>晨曦光伏 · 知识增强分流 MVP</h1>
<div class="sub">只读核对 · 证据可追溯 · 人工交接（合成数据，不接生产系统）</div>

<a class="card" href="/login">
  <div class="t">登录控制台<span class="tag">推荐</span></div>
  <div class="d">按岗位登录，界面与功能各不相同（请使用管理员分配的个人账号）</div>
</a>
<a class="card" href="/docs">
  <div class="t">接口文档<span class="tag">Swagger</span></div>
  <div class="d">所有接口可直接在页面上试调用</div>
</a>
<a class="card" href="/login">
  <div class="t">知识图谱视图<span class="tag">只读</span></div>
  <div class="d">原因 / 证据 / 动作 三元组与相邻节点</div>
</a>
<a class="card" href="/health">
  <div class="t">健康检查</div>
  <div class="d">返回运行环境、检索模式、模型是否启用</div>
</a>

<div class="note">
免费实例 15 分钟无访问会休眠，第一次打开约需 30–60 秒，请稍等再刷新。<br>
调用接口需在请求头带 <code>X-API-Key</code>；图谱页因浏览器使用 HttpOnly 会话 Cookie，禁止在 URL 中传递凭据。
</div>
</div></body></html>"""
    return _html_response(request, html)
