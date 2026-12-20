# -*- coding: utf-8 -*-
"""资产台账与巡检：站点/单元/组串/逆变器 + 巡检任务 + 缺陷闭环。

原则：只记录现场事实，不产生"自动处置"；缺陷只能人工关闭并留说明。
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db import new_id, now_iso
from ..errors import AppError, ErrorCode


def _asset_row(row: sqlite3.Row) -> dict[str, Any]:
    """行转字典；容量可能为空，保持 None 而不是 0。"""
    return {
        "asset_id": row["asset_id"],
        "parent_id": row["parent_id"],
        "kind": row["kind"],
        "label": row["label"],
        "unit_code": row["unit_code"],
        "capacity_kw": row["capacity_kw"],
        "status": row["status"],
    }


def create_asset(
    conn: sqlite3.Connection,
    tenant_id: str,
    *,
    kind: str,
    label: str,
    parent_id: str | None,
    unit_code: str | None,
    capacity_kw: float | None,
) -> dict[str, Any]:
    """新增资产节点；父节点必须同租户存在。

    失败行为：父节点不存在 404；跨租户 403。
    """
    if parent_id:
        parent = conn.execute(
            "SELECT tenant_id FROM assets WHERE asset_id=?", (parent_id,)
        ).fetchone()
        if parent is None:
            raise AppError(ErrorCode.NOT_FOUND, 404, "父节点不存在")
        if parent["tenant_id"] != tenant_id:
            raise AppError(ErrorCode.TENANT_FORBIDDEN, 403, "父节点不属于当前租户")

    asset_id = new_id("ast")
    conn.execute(
        """INSERT INTO assets(asset_id, tenant_id, parent_id, kind, label, unit_code, capacity_kw, status, created_at)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (asset_id, tenant_id, parent_id, kind, label, unit_code, capacity_kw, "active", now_iso()),
    )
    conn.commit()
    return {
        "asset_id": asset_id, "parent_id": parent_id, "kind": kind, "label": label,
        "unit_code": unit_code, "capacity_kw": capacity_kw, "status": "active",
    }


def list_assets(
    conn: sqlite3.Connection, tenant_id: str, unit_code: str | None = None
) -> list[dict[str, Any]]:
    """按租户列资产，可按单元编号过滤；按创建顺序返回，前端自行组树。"""
    if unit_code:
        rows = conn.execute(
            "SELECT * FROM assets WHERE tenant_id=? AND unit_code=? ORDER BY created_at",
            (tenant_id, unit_code),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM assets WHERE tenant_id=? ORDER BY created_at", (tenant_id,)
        ).fetchall()
    return [_asset_row(r) for r in rows]


def _require_asset(conn: sqlite3.Connection, tenant_id: str, asset_id: str) -> sqlite3.Row:
    """取资产并校验租户；不存在 404，跨租户 403。"""
    row = conn.execute("SELECT * FROM assets WHERE asset_id=?", (asset_id,)).fetchone()
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, 404, "资产不存在")
    if row["tenant_id"] != tenant_id:
        raise AppError(ErrorCode.TENANT_FORBIDDEN, 403, "资产不属于当前租户")
    return row


def create_inspection(
    conn: sqlite3.Connection,
    tenant_id: str,
    *,
    asset_id: str,
    scheduled_at: str,
    items: list[str],
    created_by: str,
) -> dict[str, Any]:
    """创建计划态巡检任务；items 为检查项名称。"""
    _require_asset(conn, tenant_id, asset_id)
    inspection_id = new_id("insp")
    payload = [{"name": name, "result": "pending", "note": ""} for name in items]
    conn.execute(
        """INSERT INTO inspections(inspection_id, tenant_id, asset_id, scheduled_at, status,
                                   items_json, inspector_id, created_at)
           VALUES(?,?,?,?,?,?,?,?)""",
        (inspection_id, tenant_id, asset_id, scheduled_at, "planned",
         json.dumps(payload, ensure_ascii=False), created_by, now_iso()),
    )
    conn.commit()
    return {"inspection_id": inspection_id, "asset_id": asset_id, "status": "planned",
            "scheduled_at": scheduled_at, "items": items}


def submit_inspection(
    conn: sqlite3.Connection,
    tenant_id: str,
    inspection_id: str,
    results: list[dict[str, Any]],
    inspector_id: str,
) -> dict[str, Any]:
    """提交巡检结果并自动建缺陷。

    为什么自动建缺陷：现场填 "issue" 却要人工再录一遍，必然出现漏记（对应 f14）。
    失败行为：任务不存在 404；已提交 409（不允许覆盖历史）。
    """
    row = conn.execute(
        "SELECT * FROM inspections WHERE inspection_id=?", (inspection_id,)
    ).fetchone()
    if row is None or row["tenant_id"] != tenant_id:
        raise AppError(ErrorCode.NOT_FOUND, 404, "巡检任务不存在")
    if row["status"] == "submitted":
        raise AppError(ErrorCode.CONFLICT, 409, "巡检任务已提交，不能覆盖")

    # 提交结果必须逐项对应创建任务时的检查清单；否则可能漏项、重复项，
    # 或者把计划外检查内容混入历史记录。
    try:
        planned_items = json.loads(row["items_json"])
    except (TypeError, json.JSONDecodeError) as exc:
        raise AppError(ErrorCode.INTERNAL_ERROR, 500, "巡检任务检查清单损坏") from exc
    if not isinstance(planned_items, list):
        raise AppError(ErrorCode.INTERNAL_ERROR, 500, "巡检任务检查清单格式损坏")
    planned_names = [item.get("name") for item in planned_items if isinstance(item, dict)]
    submitted_names = [item.get("name") for item in results]
    if not all(isinstance(name, str) for name in planned_names + submitted_names):
        raise AppError(ErrorCode.INTERNAL_ERROR, 500, "巡检任务检查项格式损坏")
    if (
        len(planned_names) != len(planned_items)
        or len(planned_names) != len(set(planned_names))
        or len(submitted_names) != len(planned_names)
        or len(submitted_names) != len(set(submitted_names))
        or set(submitted_names) != set(planned_names)
    ):
        raise AppError(
            ErrorCode.VALIDATION_FAILED, 422,
            "提交结果必须与计划检查项完全一致，且每项只能提交一次",
        )

    defects: list[dict[str, Any]] = []
    for item in results:
        if item["result"] != "issue":
            continue
        defect_id = new_id("dfc")
        conn.execute(
            """INSERT INTO defects(defect_id, tenant_id, asset_id, inspection_id, item_name,
                                   severity, description, status, evidence_id, created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (defect_id, tenant_id, row["asset_id"], inspection_id, item["name"],
             item["severity"], item.get("note", ""), "open", None, now_iso()),
        )
        defects.append({"defect_id": defect_id, "item": item["name"], "severity": item["severity"]})

    conn.execute(
        "UPDATE inspections SET status='submitted', items_json=?, submitted_at=? WHERE inspection_id=?",
        (json.dumps(results, ensure_ascii=False), now_iso(), inspection_id),
    )
    conn.commit()
    return {"inspection_id": inspection_id, "status": "submitted", "defects": defects}


def list_inspections(
    conn: sqlite3.Connection, tenant_id: str, status: str | None = None
) -> list[dict[str, Any]]:
    """列巡检任务；items_json 解析失败时给空列表而不是 500。"""
    sql = "SELECT * FROM inspections WHERE tenant_id=?"
    params: list[Any] = [tenant_id]
    if status:
        sql += " AND status=?"
        params.append(status)
    rows = conn.execute(sql + " ORDER BY created_at DESC", params).fetchall()
    items = []
    for r in rows:
        try:
            parsed = json.loads(r["items_json"])
        except json.JSONDecodeError:
            parsed = []
        items.append({
            "inspection_id": r["inspection_id"], "asset_id": r["asset_id"],
            "status": r["status"], "scheduled_at": r["scheduled_at"],
            "submitted_at": r["submitted_at"], "items": parsed,
        })
    return items


def list_defects(
    conn: sqlite3.Connection, tenant_id: str, status: str | None = None
) -> list[dict[str, Any]]:
    """列缺陷；默认全部，可按 open/closed 过滤。"""
    sql = "SELECT * FROM defects WHERE tenant_id=?"
    params: list[Any] = [tenant_id]
    if status:
        sql += " AND status=?"
        params.append(status)
    rows = conn.execute(sql + " ORDER BY created_at DESC", params).fetchall()
    return [dict(r) for r in rows]


def close_defect(
    conn: sqlite3.Connection,
    tenant_id: str,
    defect_id: str,
    *,
    note: str,
    evidence_id: str | None,
    actor_id: str,
) -> dict[str, Any]:
    """消缺；必须写说明，重复关闭返回 409。

    为什么要求说明：没有处置说明的"已关闭"等于把问题藏起来，审计时无法复核。
    """
    row = conn.execute("SELECT * FROM defects WHERE defect_id=?", (defect_id,)).fetchone()
    if row is None or row["tenant_id"] != tenant_id:
        raise AppError(ErrorCode.NOT_FOUND, 404, "缺陷不存在")
    if row["status"] == "closed":
        raise AppError(ErrorCode.CONFLICT, 409, "缺陷已关闭")

    conn.execute(
        "UPDATE defects SET status='closed', closed_by=?, closed_at=?, evidence_id=?, description=? WHERE defect_id=?",
        (actor_id, now_iso(), evidence_id, (row["description"] + f"｜处置：{note}").strip("｜"), defect_id),
    )
    conn.commit()
    return {"defect_id": defect_id, "status": "closed", "closed_by": actor_id,
            "evidence_id": evidence_id}
