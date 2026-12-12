# -*- coding: utf-8 -*-
"""分流结论：落库、安全审查、人工确认、只读导出。

两个卡点彼此独立：
- 安全审查（safety）只看红线，不看业务对错；
- 人工确认（confirm）按候选类型找对应角色，不能跨角色代确认。
两者都通过才允许导出；任一未过，结论只能停在"仅供人工参考"。
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..config import Settings
from ..db import new_id, now_iso
from ..errors import AppError, ErrorCode
from .triage import advise

# 候选类型 → 有权确认的角色；这里写死是刻意的，避免"配错表就放权"
CONFIRM_ROLE = {
    "dust": "cleaning_dispatcher",
    "curtailment": "asset_manager",
    "shading": "inspector",
    "data_quality": "data_engineer",
    "other": "asset_manager",
}

SAFETY_ROLES = {"safety_officer", "tenant_admin", "platform_admin"}


def _row(row: sqlite3.Row) -> dict[str, Any]:
    """行转字典，解析候选人 JSON；坏数据不抛异常，返回空列表。"""
    try:
        candidates = json.loads(row["candidates_json"])
    except json.JSONDecodeError:
        candidates = []
    try:
        evidence_ids = json.loads(row["evidence_ids_json"])
    except json.JSONDecodeError:
        evidence_ids = []
    return {
        "decision_id": row["decision_id"],
        "unit_code": row["unit_code"],
        "deviation_ratio": row["deviation_ratio"],
        "severity": row["severity"],
        "candidates": candidates,
        "evidence_ids": evidence_ids,
        "threshold_version": row["threshold_version"],
        "status": row["status"],
        "safety": {"status": row["safety_status"], "reviewer": row["safety_reviewer"],
                   "note": row["safety_note"], "at": row["safety_at"]},
        "confirm": {"status": row["confirm_status"], "by": row["confirmed_by"],
                    "note": row["confirm_note"], "at": row["confirm_at"]},
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _load(conn: sqlite3.Connection, tenant_id: str, decision_id: str) -> sqlite3.Row:
    """取结论并校验租户；不存在 404，跨租户 403。"""
    row = conn.execute("SELECT * FROM decisions WHERE decision_id=?", (decision_id,)).fetchone()
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, 404, "分流结论不存在")
    if row["tenant_id"] != tenant_id:
        raise AppError(ErrorCode.TENANT_FORBIDDEN, 403, "结论不属于当前租户")
    return row


def _refresh_status(conn: sqlite3.Connection, decision_id: str, safety: str, confirm: str) -> str:
    """按两个卡点重新计算总状态，并立刻写库。

    规则：安全 block 一票否决；reject 终止；两者都过才 confirmed。
    """
    if safety == "block":
        status = "safety_blocked"
    elif confirm == "rejected":
        status = "rejected"
    elif safety == "pass" and confirm == "confirmed":
        status = "confirmed"
    else:
        status = "pending_confirmation"
    conn.execute(
        "UPDATE decisions SET status=?, updated_at=? WHERE decision_id=?",
        (status, now_iso(), decision_id),
    )
    conn.commit()
    return status


def create(
    conn: sqlite3.Connection,
    settings: Settings,
    tenant_id: str,
    *,
    unit_code: str,
    actual_kwh: float,
    theoretical_kwh: float,
    irradiance: float,
    alarms: list[str],
    days_since_cleaning: int | None,
    shading_logged: bool,
    data_quality_ok: bool,
    created_by: str,
) -> dict[str, Any]:
    """算候选并落库为 pending_confirmation；不落任何"已确认"结论。"""
    result = advise(
        conn, settings, tenant_id,
        unit_code=unit_code, actual_kwh=actual_kwh, theoretical_kwh=theoretical_kwh,
        irradiance=irradiance, alarms=alarms, days_since_cleaning=days_since_cleaning,
        shading_logged=shading_logged, data_quality_ok=data_quality_ok,
    )
    evidence: list[str] = []
    for cand in result["candidates"]:
        evidence.extend(cand.get("evidence_ids") or [])

    decision_id = new_id("dec")
    conn.execute(
        """INSERT INTO decisions(decision_id, tenant_id, unit_code, deviation_ratio, severity,
                                 candidates_json, evidence_ids_json, threshold_version, status,
                                 safety_status, confirm_status, created_by, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (decision_id, tenant_id, unit_code, result["deviation_ratio"], result["severity"],
         json.dumps(result["candidates"], ensure_ascii=False),
         json.dumps(sorted(set(evidence)), ensure_ascii=False),
         result["threshold_version"], "pending_confirmation",
         "pending", "pending", created_by, now_iso(), now_iso()),
    )
    conn.commit()
    return get(conn, tenant_id, decision_id)


def get(conn: sqlite3.Connection, tenant_id: str, decision_id: str) -> dict[str, Any]:
    """读单条结论。"""
    return _row(_load(conn, tenant_id, decision_id))


def list_decisions(
    conn: sqlite3.Connection, tenant_id: str, limit: int = 50, status: str | None = None
) -> list[dict[str, Any]]:
    """按租户列结论，默认最近 50 条。"""
    sql = "SELECT * FROM decisions WHERE tenant_id=?"
    params: list[Any] = [tenant_id]
    if status:
        sql += " AND status=?"
        params.append(status)
    rows = conn.execute(sql + " ORDER BY created_at DESC LIMIT ?", (*params, limit)).fetchall()
    return [_row(r) for r in rows]


def safety_review(
    conn: sqlite3.Connection,
    tenant_id: str,
    decision_id: str,
    *,
    result: str,
    note: str,
    reviewer_id: str,
    reviewer_role: str,
) -> dict[str, Any]:
    """安全审查卡点；只有安全专员/租户管理员可执行。

    失败行为：角色不符 403；已确认/已否决 409（不允许翻炒）。
    """
    if reviewer_role not in SAFETY_ROLES:
        raise AppError(ErrorCode.ROLE_FORBIDDEN, 403, "只有安全专员可执行安全审查")
    row = _load(conn, tenant_id, decision_id)
    if row["status"] in ("confirmed", "rejected"):
        raise AppError(ErrorCode.CONFLICT, 409, "已闭环的结论不能再做安全审查")

    conn.execute(
        """UPDATE decisions SET safety_status=?, safety_reviewer=?, safety_note=?, safety_at=?, updated_at=?
           WHERE decision_id=?""",
        (result, reviewer_id, note, now_iso(), now_iso(), decision_id),
    )
    conn.commit()
    _refresh_status(conn, decision_id, result, row["confirm_status"])
    return get(conn, tenant_id, decision_id)


def confirm(
    conn: sqlite3.Connection,
    tenant_id: str,
    decision_id: str,
    *,
    action: str,
    note: str,
    actor_id: str,
    actor_role: str,
) -> dict[str, Any]:
    """人工确认卡点；按首位候选类型匹配角色，禁止跨角色与同一人双签。

    为什么查首位候选：一条结论可能有多个候选，谁有权拍板取决于"当前主因"，
    不能因为某人有清洗权限就把限功率结论也确认了。
    """
    row = _load(conn, tenant_id, decision_id)
    if row["status"] in ("confirmed", "rejected"):
        raise AppError(ErrorCode.CONFLICT, 409, "结论已闭环")
    if row["status"] == "safety_blocked":
        raise AppError(ErrorCode.CONFLICT, 409, "安全审查未通过，不能确认")

    try:
        candidates = json.loads(row["candidates_json"])
    except json.JSONDecodeError:
        candidates = []
    if not candidates:
        raise AppError(ErrorCode.EVIDENCE_INSUFFICIENT, 409, "没有候选原因，无法确认")
    top_type = candidates[0]["type"]
    allowed_role = CONFIRM_ROLE.get(top_type, "asset_manager")

    if actor_role not in (allowed_role, "tenant_admin"):
        raise AppError(
            ErrorCode.ROLE_FORBIDDEN, 403,
            f"候选 {top_type} 只能由 {allowed_role} 确认，当前角色 {actor_role}",
        )
    # 双签分离：同一个人不能既做安全审查又做业务确认，否则卡点等于没有
    if row["safety_reviewer"] == actor_id:
        raise AppError(ErrorCode.CONFLICT, 409, "安全审查人与确认人不能是同一人")

    confirm_status = "confirmed" if action == "confirm" else "rejected"
    conn.execute(
        """UPDATE decisions SET confirm_status=?, confirmed_by=?, confirm_note=?, confirm_at=?, updated_at=?
           WHERE decision_id=?""",
        (confirm_status, actor_id, note, now_iso(), now_iso(), decision_id),
    )
    conn.commit()
    _refresh_status(conn, decision_id, row["safety_status"], confirm_status)
    return get(conn, tenant_id, decision_id)


def export_markdown(
    conn: sqlite3.Connection, tenant_id: str, decision_id: str, actor_role: str = ""
) -> dict[str, Any]:
    """导出只读建议草稿；未 confirmed 一律拒绝。

    失败行为：未过双卡点 409；清洗调度只能导出积灰类（避免越权确认限功率）。
    """
    row = _load(conn, tenant_id, decision_id)
    if row["status"] != "confirmed":
        raise AppError(
            ErrorCode.CONFLICT, 409,
            f"当前状态 {row['status']}，必须安全审查通过且人工确认后才能导出",
        )
    data = _row(row)
    top_type = (data["candidates"][0]["type"] if data["candidates"] else "") or ""
    if actor_role == "cleaning_dispatcher" and top_type != "dust":
        raise AppError(ErrorCode.ROLE_FORBIDDEN, 403, "清洗调度只能导出积灰类建议")
    lines = [
        "# 排查建议（草稿）",
        "",
        "> SYNTHETIC · 仅供人工参考 · 不构成生产指令",
        "> 本建议由系统生成，须由现场人员复核；不自动派工、不自动执行。",
        "",
        f"- 单元：{data['unit_code']}",
        f"- 偏差率：{data['deviation_ratio']:.2%}（{data['severity']}）",
        f"- 阈值版本：{data['threshold_version']}",
        f"- 结论编号：{data['decision_id']}",
        f"- 安全审查：{data['safety']['status']}（{data['safety']['reviewer']}）",
        f"- 人工确认：{data['confirm']['status']}（{data['confirm']['by']}）",
        "",
        "## 候选原因",
        "",
    ]
    for cand in data["candidates"]:
        conf = cand.get("confidence")
        conf_text = f"{conf:.2f}" if conf is not None else "证据不足，不出置信度"
        lines.append(f"### {cand['rank']}. {cand['type']}（{conf_text}）")
        lines.append("")
        lines.append(cand.get("reason", ""))
        lines.append("")
        lines.append(f"- 证据编号：{', '.join(cand.get('evidence_ids') or []) or '无'}")
        lines.append(f"- 待补材料：{'、'.join(cand.get('missing') or [])}")
        lines.append("")

    lines += [
        "## 处置建议（人工执行）",
        "",
        "1. 按候选原因补齐上表材料；材料缺失时不得进入现场作业。",
        "2. 涉及登高、带电作业的，先走安全审批，不引用本建议替代审批。",
        "3. 完成后回填复测数据，由数据工程师确认口径。",
        "",
        "---",
        "本文件不含收益结论；成本口径须引用已登记的财务口径。",
    ]
    if top_type == "dust":
        # 积灰类额外给一段排期草案，供清洗调度参考（仍须人工确认）
        lines[lines.index("---"):lines.index("---")] = [
            "## 清洗排期草案（由清洗调度确认）",
            "",
            "- 建议窗口：下一个非雨天、辐照较低的清晨时段（人工选定）。",
            "- 作业范围：本单元组串表面清洗，不含电气拆装。",
            "- 前置条件：安全审批完成；现场确认无带电风险。",
            "- 复测要求：清洗后 3 日内回填同组对比数据。",
            "",
        ]
    return {"decision_id": decision_id, "format": "md", "filename": f"{decision_id}.md",
            "content": "\n".join(lines)}
