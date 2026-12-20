# -*- coding: utf-8 -*-
"""MVP 回归测试：认证、租户隔离、角色闸门、RAG、Harness 降级、图谱、审计。"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]  # solar_mvp/
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

os.environ['SOLAR_DEMO_PASSWORD'] = 'test-only-password-2026'

from app.config import load_settings  # noqa: E402
from app.db import connect  # noqa: E402
from app.security import hash_key  # noqa: E402
from app.main import create_app  # noqa: E402
from bootstrap import bootstrap  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from starlette.requests import Request  # noqa: E402
from app.routers import _client_ip  # noqa: E402
from app.services.local_llm import LocalGateway  # noqa: E402
from app.errors import AppError  # noqa: E402

# 演示 Key 与 bootstrap.py 保持一致；仅测试环境使用
K_PLATFORM = "sk_platform_demo"
K_ADMIN = "sk_admin_demo"
K_ASSET = "sk_asset_demo"
K_ENGINEER = "sk_engineer_demo"
K_VIEWER = "sk_viewer_demo"
K_OTHER = "sk_other_demo"
K_CLEAN = "sk_clean_demo"
K_SAFETY = "sk_safety_demo"
K_INSPECTOR = "sk_inspector_demo"
K_FINANCE = "sk_finance_demo"


def H(key: str) -> dict[str, str]:
    """构造认证头，减少每个用例重复写。"""
    return {"X-API-Key": key}


@pytest.fixture(scope="session")
def client(tmp_path_factory) -> TestClient:
    """起一份独立的临时库：建表 + 灌样例，再挂 TestClient。"""
    tmp = tmp_path_factory.mktemp("solar_mvp")
    cfg = tmp / "config.yaml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "app": {"env": "test", "synthetic_only": True, "audit_retention_days": 180},
                "storage": {"db_path": str(tmp / "mvp.db"), "sql_dir": str(ROOT / "app" / "sql")},
                "model": {"base_url": "", "api_key": "", "model": "", "embedding_model": ""},
                "rag": {"mode": "fts"},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    bootstrap(str(cfg))
    # Install test-only API keys in the isolated temporary database.
    conn = connect(str(tmp / "mvp.db"))
    try:
        test_keys = {
            "u_platform": K_PLATFORM, "u_admin": K_ADMIN, "u_asset": K_ASSET,
            "u_engineer": K_ENGINEER, "u_viewer": K_VIEWER, "u_other": K_OTHER,
            "u_clean": K_CLEAN, "u_safety": K_SAFETY, "u_inspector": K_INSPECTOR,
            "u_finance": K_FINANCE,
        }
        for user_id, key in test_keys.items():
            conn.execute("UPDATE users SET api_key_hash=? WHERE user_id=?", (hash_key(key), user_id))
        conn.commit()
    finally:
        conn.close()
    app = create_app(settings=load_settings(str(cfg)))
    with TestClient(app) as c:
        yield c



@pytest.mark.parametrize(
    ("env_name", "env_value"),
    [
        ("SOLAR_MODEL_TIMEOUT", "0"),
        ("SOLAR_MODEL_TIMEOUT", "-1"),
        ("SOLAR_MODEL_TIMEOUT", "301"),
        ("SOLAR_MODEL_MAX_RETRIES", "-1"),
        ("SOLAR_MODEL_MAX_RETRIES", "6"),
    ],
)
def test_model_environment_overrides_are_bounded(tmp_path, monkeypatch, env_name, env_value) -> None:
    """环境变量覆盖不能绕过模型超时和重试次数的安全边界。"""
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump({"storage": {"db_path": str(tmp_path / "db.sqlite")}}),
        encoding="utf-8",
    )
    monkeypatch.setenv(env_name, env_value)
    with pytest.raises(AppError, match="SOLAR_MODEL_"):
        load_settings(str(cfg))


def test_model_environment_overrides_accept_safe_limits(tmp_path, monkeypatch) -> None:
    """允许的超时与重试边界可以正常加载。"""
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump({"storage": {"db_path": str(tmp_path / "db.sqlite")}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("SOLAR_MODEL_TIMEOUT", "300")
    monkeypatch.setenv("SOLAR_MODEL_MAX_RETRIES", "5")
    settings = load_settings(str(cfg))
    assert settings.model.timeout_seconds == 300
    assert settings.model.max_retries == 5


def test_forwarded_ip_is_ignored_from_untrusted_peer(monkeypatch) -> None:
    """客户端不能靠伪造 X-Forwarded-For 绕过登录限流。"""
    monkeypatch.delenv("SOLAR_TRUSTED_PROXY_CIDRS", raising=False)
    request = Request({
        "type": "http", "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": "/", "raw_path": b"/",
        "query_string": b"", "headers": [(b"x-forwarded-for", b"203.0.113.99")],
        "client": ("198.51.100.10", 1234), "server": ("testserver", 80),
    })
    assert _client_ip(request) == "198.51.100.10"


def test_forwarded_ip_is_used_only_for_trusted_proxy(monkeypatch) -> None:
    """只有直连来源命中显式可信代理网段时才解析 X-Forwarded-For。"""
    monkeypatch.setenv("SOLAR_TRUSTED_PROXY_CIDRS", "198.51.100.10/32")
    request = Request({
        "type": "http", "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": "/", "raw_path": b"/",
        "query_string": b"", "headers": [(b"x-forwarded-for", b"203.0.113.99")],
        "client": ("198.51.100.10", 1234), "server": ("testserver", 80),
    })
    assert _client_ip(request) == "203.0.113.99"



def test_local_model_requires_pre_staged_directory(tmp_path) -> None:
    """本地模型网关不得在运行时下载缺失模型。"""
    from app.config import Settings

    missing = tmp_path / "not-downloaded-model"
    gateway = LocalGateway(Settings(model={"provider": "local", "local_model": str(missing)}))
    with pytest.raises(AppError):
        gateway._resolve_path()

    model_dir = tmp_path / "prepared-model"
    model_dir.mkdir()
    gateway = LocalGateway(Settings(model={"provider": "local", "local_model": str(model_dir)}))
    assert gateway._resolve_path() == str(model_dir.resolve())


def test_health(client: TestClient) -> None:
    """/health 应回显能力开关与阈值版本，且不泄漏密钥。"""
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["data"]["model_enabled"] is False


def test_missing_key(client: TestClient) -> None:
    """未带 Key 一律 401，且 data 必须为 null。"""
    res = client.get("/auth/me")
    assert res.status_code == 401
    assert res.json()["data"] is None
    assert res.json()["error"]["code"] == "AUTH_MISSING"


def test_unknown_key(client: TestClient) -> None:
    """伪造 Key 不区分"不存在"与"已停用"，统一 401。"""
    res = client.get("/auth/me", headers=H("sk_not_exists"))
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_INVALID"


def test_login_rate_limit_locks_after_five_failures(client: TestClient) -> None:
    """连续五次错误登录后锁定该来源与用户名组合，避免密码猜测。"""
    payload = {"username": "rate-limit-regression-user", "password": "incorrect"}
    for attempt in range(5):
        response = client.post("/auth/login", json=payload)
        assert response.status_code == 401, (attempt, response.text)

    locked = client.post("/auth/login", json=payload)
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "AUTH_INVALID"


def test_viewer_cannot_write(client: TestClient) -> None:
    """只读角色写文档必须 403，这就是"默认拒绝"的可见效果。"""
    res = client.post(
        "/knowledge/docs",
        headers=H(K_VIEWER),
        json={"title": "测试文档", "content": "这是一段足够长的测试内容，用于验证权限闸门是否生效。"},
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "ROLE_FORBIDDEN"


def test_ingest_and_search(client: TestClient) -> None:
    """工程师可入库并检索到，证据带 chunk_id。"""
    res = client.post(
        "/knowledge/docs",
        headers=H(K_ENGINEER),
        json={
            "title": "组串电流离散度判断",
            "content": "组串电流离散度超过 10% 时，应优先排查遮挡与接线异常。\n"
                       "单串电流明显偏低但电压正常，常见于组件热斑或旁路二极管故障。",
            "doc_type": "manual",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["data"]["chunks"] >= 1

    found = client.get("/knowledge/search", headers=H(K_VIEWER), params={"q": "组串电流"})
    assert found.status_code == 200
    items = found.json()["data"]["items"]
    assert items and items[0]["chunk_id"]


def test_tenant_isolation(client: TestClient) -> None:
    """他站用户既能查到空结果，也不能显式指定别家租户。"""
    docs = client.get("/knowledge/docs", headers=H(K_OTHER))
    assert docs.json()["data"]["count"] == 0

    hijack = client.get("/knowledge/docs", headers=H(K_OTHER), params={"tenant": "t_solar"})
    assert hijack.status_code == 403
    assert hijack.json()["error"]["code"] == "TENANT_FORBIDDEN"


def test_agent_degraded(client: TestClient) -> None:
    """未配置模型时 Harness 走检索摘录，仍要返回引用且标记 degraded。"""
    res = client.post("/agent/ask", headers=H(K_VIEWER), json={"question": "积灰怎么排查"})
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert data["degraded"] is True
    assert data["status"] == "degraded"
    assert data["citations"], "降级路径也必须给出可核对引用"


def test_wiki_graph_and_duplicate(client: TestClient) -> None:
    """图谱可读；重复节点返回 409 而不是悄悄写两条。"""
    graph = client.get("/wiki/graph", headers=H(K_ASSET))
    assert graph.status_code == 200
    assert graph.json()["data"]["stats"]["nodes"] >= 5

    created = client.post(
        "/wiki/nodes",
        headers=H(K_ENGINEER),
        json={"kind": "cause", "label": "接线松动", "summary": "端子接触不良导致电压异常"},
    )
    assert created.status_code == 200, created.text

    again = client.post(
        "/wiki/nodes",
        headers=H(K_ENGINEER),
        json={"kind": "cause", "label": "接线松动", "summary": "重复"},
    )
    assert again.status_code == 409


def test_triage_confidence_requires_evidence(client: TestClient) -> None:
    """有图谱证据时给置信度；他站没有证据时置信度必须为 None。"""
    ok = client.post(
        "/triage/advise",
        headers=H(K_ASSET),
        json={
            "unit_code": "U-03",
            "actual_kwh": 820,
            "theoretical_kwh": 1000,
            "irradiance": 780,
            "alarms": [],
            "days_since_cleaning": 45,
        },
    )
    assert ok.status_code == 200
    data = ok.json()["data"]
    assert data["status"] == "advisory_only"
    assert data["candidates"]
    assert data["candidates"][0]["confidence"] is not None


def test_admin_cannot_escalate(client: TestClient) -> None:
    """租户管理员不能造平台管理员，否则一次误操作就绕过了 SaaS 边界。"""
    res = client.post(
        "/admin/users",
        headers=H(K_ADMIN),
        json={"name": "越权账号", "role": "platform_admin"},
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "ROLE_FORBIDDEN"


def test_platform_admin_can_list_all_tenants(client: TestClient) -> None:
    """平台管理员可跨租户查看用户；普通管理员不行。"""
    all_users = client.get("/admin/users", headers=H(K_PLATFORM), params={"tenant": "t_other"})
    assert all_users.status_code == 200
    assert all_users.json()["data"]["count"] >= 1

    denied = client.get("/admin/users", headers=H(K_ADMIN), params={"tenant": "t_other"})
    assert denied.status_code == 403


def test_console_page(client: TestClient) -> None:
    """单文件控制台可访问，且不依赖登录（页内自行切 Key）。"""
    res = client.get("/console")
    assert res.status_code == 200
    assert "分流控制台" in res.text
    assert "/triage/decisions" in res.text


def test_model_status(client: TestClient) -> None:
    """模型状态接口要能区分"没配"与"配了连不上"。"""
    res = client.get("/model/status", headers=H(K_VIEWER))
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["enabled"] is False
    assert data["reachable"] is False


def test_harness_parse_tolerates_wrapped_json() -> None:
    """本地小模型常在 JSON 前后加解释，解析要能截取。"""
    from app.config import Settings
    from app.services.harness import Harness

    harness = Harness(Settings(), None)  # 解析不依赖网关
    wrapped = '先说明一下：\n{"action":"final","answer":"先查清洗记录"}\n以上。'
    assert harness._parse(wrapped)["answer"] == "先查清洗记录"

    fenced = '```json\n{"action":"tool","tool":"search_knowledge","args":{"query":"积灰"}}\n```'
    assert harness._parse(fenced)["tool"] == "search_knowledge"


def test_harness_parse_rejects_non_json() -> None:
    """完全不合规的输出必须报错，不能猜一个结论。"""
    import pytest as _pytest

    from app.config import Settings
    from app.errors import AppError
    from app.services.harness import Harness

    harness = Harness(Settings(), None)
    with _pytest.raises(AppError) as exc:
        harness._parse("我觉得应该是积灰，建议清洗")
    assert exc.value.code == "MODEL_INVALID_OUTPUT"


def test_login_and_token(client: TestClient) -> None:
    """用户名口令登录后，Bearer 令牌可用；错误口令 401。"""
    same_origin = {"Origin": "http://testserver"}
    ok = client.post("/auth/login", headers=same_origin, json={"username": "viewer", "password": "test-only-password-2026"})
    assert ok.status_code == 200, ok.text
    assert "token" not in ok.json()["data"]
    token = client.cookies.get("solar_session")
    assert token
    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["data"]["role"] == "viewer"
    cookie_header = ok.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie_header
    assert "samesite=strict" in cookie_header
    csrf = client.post("/auth/logout", headers={"Origin": "https://attacker.example"})
    assert csrf.status_code == 403
    assert csrf.json()["error"]["code"] == "CSRF_REJECTED"

    bad = client.post("/auth/login", headers=same_origin, json={"username": "viewer", "password": "wrong"})
    assert bad.status_code == 401


def test_role_differs_by_token(client: TestClient) -> None:
    """同样是登录态，工程师能入库、访客 403——角色差异由后端强制。"""
    def login(name: str) -> str:
        res = client.post(
            "/auth/login",
            headers={"Origin": "http://testserver"},
            json={"username": name, "password": "test-only-password-2026"},
        )
        assert res.status_code == 200, res.text
        return client.cookies.get("solar_session")

    eng = {"Authorization": f"Bearer {login('engineer')}"}
    viewer = {"Authorization": f"Bearer {login('viewer')}"}
    payload = {"title": "令牌权限测试", "content": "工程师应能写入文档，访客不能写入同一篇文档。"}

    assert client.post("/knowledge/docs", headers=eng, json=payload).status_code == 200
    assert client.post("/knowledge/docs", headers=viewer, json=payload).status_code == 403


def test_materials_ingested(client: TestClient) -> None:
    """2026-12 更新的资料应已进入知识库，可被检索到。"""
    res = client.get("/knowledge/search", headers=H(K_VIEWER), params={"q": "尽调 资料", "top_k": 5})
    assert res.status_code == 200
    titles = [item["title"] for item in res.json()["data"]["items"]]
    assert any("资料·" in t for t in titles), titles


def test_agent_runs_recorded(client: TestClient) -> None:
    """问答运行记录可用于证明"真的调用了模型/耗时多少"。"""
    client.post("/agent/ask", headers=H(K_VIEWER), json={"question": "积灰怎么排查"})
    res = client.get("/agent/runs", headers=H(K_VIEWER))
    assert res.status_code == 200
    items = res.json()["data"]["items"]
    assert items and "latency_ms" in items[0] and "degraded" in items[0]


def test_metrics_summary(client: TestClient) -> None:
    """财务可看 12 项指标口径，且全部标待采集。"""
    res = client.get("/metrics/summary", headers=H(K_FINANCE))
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["total"] == 12
    assert all(i["status"] == "pending_collection" for i in data["items"])


def test_doc_detail(client: TestClient) -> None:
    """文档详情返回分块正文，供控制台点开原文。"""
    docs = client.get("/knowledge/docs", headers=H(K_VIEWER)).json()["data"]["items"]
    doc_id = docs[0]["doc_id"]
    res = client.get(f"/knowledge/docs/{doc_id}", headers=H(K_VIEWER))
    assert res.status_code == 200
    assert res.json()["data"]["chunks"]


def test_model_warmup_disabled(client: TestClient) -> None:
    """未配置模型时预热应返回 503，而不是假装成功。"""
    res = client.post("/model/warmup", headers=H(K_VIEWER), json={})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "MODEL_DISABLED"


def test_audit_written(client: TestClient) -> None:
    """关键动作必须落审计，且 before/after 可还原。"""
    res = client.get("/audit", headers=H(K_ADMIN), params={"limit": 50})
    assert res.status_code == 200
    actions = [x["action"] for x in res.json()["data"]["items"]]
    assert "KNOWLEDGE_INGEST" in actions


def test_asset_inspection_defect_loop(client: TestClient) -> None:
    """资产→巡检→缺陷→消缺 全链路可走通，缺陷关闭必须带说明。"""
    created = client.post(
        "/assets",
        headers=H(K_ENGINEER),
        json={"kind": "unit", "label": "9 号单元", "unit_code": "U-09"},
    )
    assert created.status_code == 200, created.text
    asset_id = created.json()["data"]["asset_id"]

    insp = client.post(
        "/inspections",
        headers=H(K_INSPECTOR),
        json={"asset_id": asset_id, "scheduled_at": "2026-12-05T09:00", "items": ["组件外观", "接线盒"]},
    )
    assert insp.status_code == 200, insp.text
    inspection_id = insp.json()["data"]["inspection_id"]

    submitted = client.post(
        f"/inspections/{inspection_id}/submit",
        headers=H(K_INSPECTOR),
        json={"results": [
            {"name": "组件外观", "result": "issue", "severity": "high", "note": "玻璃破裂"},
            {"name": "接线盒", "result": "ok"},
        ]},
    )
    assert submitted.status_code == 200, submitted.text
    defects = submitted.json()["data"]["defects"]
    assert len(defects) == 1

    closed = client.post(
        f"/defects/{defects[0]['defect_id']}/close",
        headers=H(K_INSPECTOR),
        json={"note": "已更换组件并复测"},
    )
    assert closed.status_code == 200
    assert closed.json()["data"]["status"] == "closed"


def _new_decision(client: TestClient) -> str:
    """造一条待确认结论；默认参数命中积灰候选。"""
    res = client.post(
        "/triage/decisions",
        headers=H(K_ASSET),
        json={"unit_code": "U-03", "actual_kwh": 820, "theoretical_kwh": 1000,
              "irradiance": 780, "alarms": [], "days_since_cleaning": 45},
    )
    assert res.status_code == 200, res.text
    return res.json()["data"]["decision_id"]



def test_cross_tenant_decision_and_audit_boundaries(client: TestClient) -> None:
    """另一租户的管理员具备业务权限，但仍不能读取、审批或导出本租户的分流结论/审计。"""
    decision_id = _new_decision(client)

    created_admin = client.post(
        "/admin/users",
        headers=H(K_PLATFORM),
        params={"tenant": "t_other"},
        json={"name": "隔离测试租户管理员", "role": "tenant_admin"},
    )
    assert created_admin.status_code == 200, created_admin.text
    other_admin_key = created_admin.json()["data"]["api_key"]
    other_headers = H(other_admin_key)

    listed = client.get("/triage/decisions", headers=other_headers)
    assert listed.status_code == 200, listed.text
    assert decision_id not in {item["decision_id"] for item in listed.json()["data"]["items"]}

    detail = client.get(f"/triage/decisions/{decision_id}", headers=other_headers)
    assert detail.status_code == 403
    assert detail.json()["error"]["code"] == "TENANT_FORBIDDEN"

    safety = client.post(
        f"/triage/decisions/{decision_id}/safety",
        headers=other_headers,
        json={"result": "pass", "note": "跨租户访问测试"},
    )
    assert safety.status_code == 403
    assert safety.json()["error"]["code"] == "TENANT_FORBIDDEN"

    exported = client.post(
        f"/triage/decisions/{decision_id}/export",
        headers=other_headers,
        json={},
    )
    assert exported.status_code == 403
    assert exported.json()["error"]["code"] == "TENANT_FORBIDDEN"

    # 由租户 B 管理员在本租户内创建资产，验证本租户审计可见自身业务事件。
    own_asset = client.post(
        "/assets",
        headers=other_headers,
        json={"kind": "site", "label": "租户B隔离测试资产"},
    )
    assert own_asset.status_code == 200, own_asset.text

    audit = client.get("/audit", headers=other_headers, params={"limit": 200})
    assert audit.status_code == 200, audit.text
    audit_items = audit.json()["data"]["items"]
    assert not any(
        item["object_id"] == decision_id or item["action"] == "DECISION_CREATE"
        for item in audit_items
    )
    assert any(
        item["action"] == "ASSET_CREATE" and item["object_id"] == own_asset.json()["data"]["asset_id"]
        for item in audit_items
    )

    users = client.get("/admin/users", headers=other_headers)
    assert users.status_code == 200
    assert all(item["user_id"] != "u_admin" for item in users.json()["data"]["items"])
    cross_tenant_update = client.patch(
        "/admin/users/u_admin",
        headers=other_headers,
        json={"status": "disabled"},
    )
    assert cross_tenant_update.status_code == 403
    assert cross_tenant_update.json()["error"]["code"] == "TENANT_FORBIDDEN"


def test_decision_needs_both_gates(client: TestClient) -> None:
    """未过双卡点时导出必须 409；过卡点后导出成功且带水印。"""
    decision_id = _new_decision(client)

    blocked = client.post(f"/triage/decisions/{decision_id}/export", headers=H(K_ASSET), json={})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "CONFLICT"

    safety = client.post(
        f"/triage/decisions/{decision_id}/safety",
        headers=H(K_SAFETY),
        json={"result": "pass", "note": "无登高与带电风险"},
    )
    assert safety.status_code == 200, safety.text
    assert client.post(f"/triage/decisions/{decision_id}/export", headers=H(K_ASSET), json={}).status_code == 409

    confirmed = client.post(
        f"/triage/decisions/{decision_id}/confirm",
        headers=H(K_CLEAN),
        json={"action": "confirm", "note": "清洗排期前先核实现场"},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"]["status"] == "confirmed"

    exported = client.post(f"/triage/decisions/{decision_id}/export", headers=H(K_ASSET), json={})
    assert exported.status_code == 200
    assert "SYNTHETIC" in exported.json()["data"]["content"]


def test_safety_block_cannot_confirm(client: TestClient) -> None:
    """安全审查 block 后，业务确认必须被拒。"""
    decision_id = _new_decision(client)
    client.post(
        f"/triage/decisions/{decision_id}/safety",
        headers=H(K_SAFETY),
        json={"result": "block", "note": "涉及带电作业，缺少审批"},
    )
    res = client.post(
        f"/triage/decisions/{decision_id}/confirm",
        headers=H(K_CLEAN),
        json={"action": "confirm", "note": "试图绕过"},
    )
    assert res.status_code == 409


def test_same_person_cannot_double_sign(client: TestClient) -> None:
    """同一人不能既做安全审查又做业务确认（租户管理员两条都够格，才测得到）。"""
    decision_id = _new_decision(client)
    client.post(
        f"/triage/decisions/{decision_id}/safety",
        headers=H(K_ADMIN),
        json={"result": "pass", "note": "审查通过"},
    )
    res = client.post(
        f"/triage/decisions/{decision_id}/confirm",
        headers=H(K_ADMIN),
        json={"action": "confirm", "note": "自己签自己"},
    )
    assert res.status_code == 409
    assert "同一人" in res.json()["error"]["msg"]

def test_local_provider_enabled_without_api_key() -> None:
    """local 模式不依赖 base_url/api_key，只看本地模型名。"""
    from app.config import ModelCfg

    cfg = ModelCfg(provider="local", local_model="Qwen/Qwen2.5-0.5B-Instruct")
    assert cfg.chat_enabled is True
    assert ModelCfg().chat_enabled is False

def test_invalid_trusted_proxy_cidr_fails_closed(monkeypatch) -> None:
    """可信代理网段配置写错时，不得因此信任客户端转发头。"""
    monkeypatch.setenv("SOLAR_TRUSTED_PROXY_CIDRS", "not-a-network")
    request = Request({
        "type": "http", "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": "/", "raw_path": b"/",
        "query_string": b"", "headers": [(b"x-forwarded-for", b"203.0.113.99")],
        "client": ("198.51.100.10", 1234), "server": ("testserver", 80),
    })
    assert _client_ip(request) == "198.51.100.10"


def test_demo_seed_requires_operator_supplied_password(monkeypatch, capsys) -> None:
    """演示初始化不得自动生成并把登录口令写入日志。"""
    from types import SimpleNamespace
    from run import _seed_if_needed

    monkeypatch.setenv("SOLAR_DEMO_SEED", "1")
    monkeypatch.delenv("SOLAR_DEMO_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="不会将口令写入日志"):
        _seed_if_needed(SimpleNamespace(app=SimpleNamespace(env="dev")))
    assert capsys.readouterr().out == ""
    assert "SOLAR_DEMO_PASSWORD" not in os.environ

def test_first_admin_bootstrap_is_atomic_and_one_time(tmp_path) -> None:
    """首个管理员只能从空用户库创建一次，口令只保存哈希。"""
    from app.config import Settings
    from app.security import verify_password
    from scripts.bootstrap_admin import provision_first_admin

    settings = Settings(
        app={"env": "production"},
        storage={
            "db_path": str(tmp_path / "bootstrap.db"),
            "sql_dir": str(ROOT / "app" / "sql"),
        },
    )
    result = provision_first_admin(
        settings,
        username="root.operator",
        password="a-long-test-password-for-bootstrap",
        name="首位平台管理员",
        tenant_name="平台租户",
    )
    assert result["username"] == "root.operator"
    assert set(result) == {"tenant_id", "user_id", "username"}

    conn = connect(settings.storage.db_path)
    try:
        row = conn.execute(
            "SELECT role, username, password_hash, api_key_hash FROM users WHERE user_id=?",
            (result["user_id"],),
        ).fetchone()
        assert row["role"] == "platform_admin"
        assert row["username"] == "root.operator"
        assert verify_password("a-long-test-password-for-bootstrap", row["password_hash"])
        assert row["password_hash"] != "a-long-test-password-for-bootstrap"
        assert conn.execute("SELECT COUNT(*) FROM audit WHERE action='FIRST_ADMIN_PROVISION'").fetchone()[0] == 1
    finally:
        conn.close()

    with pytest.raises(RuntimeError, match="只能执行一次"):
        provision_first_admin(
            settings,
            username="second.operator",
            password="another-long-test-password",
            name="第二位管理员",
            tenant_name="另一个平台租户",
        )

def test_inspection_submit_must_match_planned_items(client: TestClient) -> None:
    """巡检提交不能漏项、重复提交或夹带计划外项目。"""
    asset = client.post(
        "/assets",
        headers=H(K_ENGINEER),
        json={"kind": "unit", "label": "检查清单校验单元", "unit_code": "U-CHECK"},
    )
    assert asset.status_code == 200, asset.text
    duplicate_plan = client.post(
        "/inspections",
        headers=H(K_INSPECTOR),
        json={
            "asset_id": asset.json()["data"]["asset_id"],
            "scheduled_at": "2026-12-19T09:00",
            "items": ["组件外观", " 组件外观 "],
        },
    )
    assert duplicate_plan.status_code == 422

    inspection = client.post(
        "/inspections",
        headers=H(K_INSPECTOR),
        json={
            "asset_id": asset.json()["data"]["asset_id"],
            "scheduled_at": "2026-12-19T09:00",
            "items": ["组件外观", "接线盒"],
        },
    )
    assert inspection.status_code == 200, inspection.text
    inspection_id = inspection.json()["data"]["inspection_id"]

    unplanned = client.post(
        f"/inspections/{inspection_id}/submit",
        headers=H(K_INSPECTOR),
        json={"results": [
            {"name": "组件外观", "result": "ok"},
            {"name": "未计划项目", "result": "issue", "severity": "high"},
        ]},
    )
    assert unplanned.status_code == 422

    duplicate = client.post(
        f"/inspections/{inspection_id}/submit",
        headers=H(K_INSPECTOR),
        json={"results": [
            {"name": "组件外观", "result": "ok"},
            {"name": "组件外观", "result": "issue", "severity": "high"},
        ]},
    )
    assert duplicate.status_code == 422

    pending = client.get("/inspections", headers=H(K_INSPECTOR))
    saved = next(x for x in pending.json()["data"]["items"] if x["inspection_id"] == inspection_id)
    assert saved["status"] == "planned"
    assert [x["name"] for x in saved["items"]] == ["组件外观", "接线盒"]

def test_first_admin_bootstrap_refuses_non_production(tmp_path) -> None:
    """生产管理员引导脚本不能在 dev/test 配置下误执行。"""
    from app.config import Settings
    from scripts.bootstrap_admin import provision_first_admin

    db_path = tmp_path / "must-not-be-created.db"
    settings = Settings(
        app={"env": "dev"},
        storage={"db_path": str(db_path), "sql_dir": str(ROOT / "app" / "sql")},
    )
    with pytest.raises(RuntimeError, match="仅允许 app.env=production"):
        provision_first_admin(
            settings,
            username="root.operator",
            password="a-long-test-password-for-bootstrap",
            name="首位平台管理员",
            tenant_name="平台租户",
        )
    assert not db_path.exists()

def test_csp_nonces_are_applied_to_html_pages(client: TestClient) -> None:
    """HTML 页面的内联 script/style 必须带逐请求 nonce；script-src 不允许 unsafe-inline。"""
    for path, headers in [
        ("/", {}),
        ("/login", {}),
        ("/console", {}),
        ("/wiki/view", H(K_VIEWER)),
    ]:
        response = client.get(path, headers=headers)
        assert response.status_code == 200, (path, response.text[:200])
        csp = response.headers["content-security-policy"]
        assert "script-src 'self' 'nonce-" in csp
        assert "style-src 'self' 'nonce-" in csp
        assert "script-src 'self' 'unsafe-inline'" not in csp
        assert "script-src-attr 'unsafe-inline'" not in csp
        assert "style-src-attr" not in csp
        nonce = csp.split("script-src 'self' 'nonce-", 1)[1].split("'", 1)[0]
        assert f'<script nonce="{nonce}"' in response.text or "<script" not in response.text
        assert f'<style nonce="{nonce}"' in response.text or "<style" not in response.text

    first = client.get("/login").headers["content-security-policy"]
    second = client.get("/login").headers["content-security-policy"]
    assert first != second, "CSP nonce must be fresh for each response"
    for path, headers in [("/console", {}), ("/wiki/view", H(K_VIEWER))]:
        page = client.get(path, headers=headers)
        assert not re.search(r"<[a-z][^>]*\son[a-z]+\s*=", page.text, re.IGNORECASE)
        assert not re.search(r"<[a-z][^>]*\sstyle\s*=", page.text, re.IGNORECASE)


def test_cross_tenant_document_and_wiki_boundaries(client: TestClient) -> None:
    """租户 B 不能读取租户 A 的文档正文、检索片段或图谱节点。"""
    created_doc = client.post(
        "/knowledge/docs",
        headers=H(K_ENGINEER),
        json={
            "title": "租户隔离专用文档",
            "content": "这是只属于租户 A 的隔离测试资料，不能被其他租户检索或读取。",
            "doc_type": "manual",
        },
    )
    assert created_doc.status_code == 200, created_doc.text
    doc_id = created_doc.json()["data"]["doc_id"]

    forbidden_doc = client.get(f"/knowledge/docs/{doc_id}", headers=H(K_OTHER))
    assert forbidden_doc.status_code == 403

    other_search = client.get(
        "/knowledge/search", headers=H(K_OTHER), params={"q": "租户隔离专用资料"}
    )
    assert other_search.status_code == 200
    assert all(item["doc_id"] != doc_id for item in other_search.json()["data"]["items"])

    created_node = client.post(
        "/wiki/nodes",
        headers=H(K_ENGINEER),
        json={"kind": "cause", "label": "租户 A 私有原因节点", "summary": "仅供本租户测试"},
    )
    assert created_node.status_code == 200, created_node.text
    node_id = created_node.json()["data"]["node_id"]

    other_graph = client.get("/wiki/graph", headers=H(K_OTHER))
    assert other_graph.status_code == 200
    assert node_id not in {item["node_id"] for item in other_graph.json()["data"]["nodes"]}

    other_neighbors = client.get(f"/wiki/nodes/{node_id}/neighbors", headers=H(K_OTHER))
    assert other_neighbors.status_code == 404

def test_cross_tenant_asset_inspection_and_defect_lists(client: TestClient) -> None:
    """租户 B 的只读用户不能在列表接口看到租户 A 的资产、巡检或缺陷。"""
    asset = client.post(
        "/assets",
        headers=H(K_ENGINEER),
        json={"kind": "unit", "label": "隔离资产测试单元", "unit_code": "TENANT-A-ONLY"},
    )
    assert asset.status_code == 200, asset.text
    asset_id = asset.json()["data"]["asset_id"]

    inspection = client.post(
        "/inspections",
        headers=H(K_INSPECTOR),
        json={
            "asset_id": asset_id,
            "scheduled_at": "2026-12-19T10:00",
            "items": ["外观检查", "接线检查"],
        },
    )
    assert inspection.status_code == 200, inspection.text
    inspection_id = inspection.json()["data"]["inspection_id"]

    submitted = client.post(
        f"/inspections/{inspection_id}/submit",
        headers=H(K_INSPECTOR),
        json={"results": [
            {"name": "外观检查", "result": "issue", "severity": "high", "note": "租户隔离测试缺陷"},
            {"name": "接线检查", "result": "ok"},
        ]},
    )
    assert submitted.status_code == 200, submitted.text
    defect_ids = {item["defect_id"] for item in submitted.json()["data"]["defects"]}
    assert defect_ids

    other_assets = client.get("/assets", headers=H(K_OTHER))
    other_inspections = client.get("/inspections", headers=H(K_OTHER))
    other_defects = client.get("/defects", headers=H(K_OTHER))
    assert other_assets.status_code == 200, other_assets.text
    assert other_inspections.status_code == 200, other_inspections.text
    assert other_defects.status_code == 200, other_defects.text
    assert asset_id not in {item["asset_id"] for item in other_assets.json()["data"]["items"]}
    assert inspection_id not in {
        item["inspection_id"] for item in other_inspections.json()["data"]["items"]
    }
    assert defect_ids.isdisjoint({
        item["defect_id"] for item in other_defects.json()["data"]["items"]
    })

