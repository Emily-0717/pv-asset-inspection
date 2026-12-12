-- 第二阶段：资产台账、巡检/缺陷、分流结论与双卡点
-- 全部 IF NOT EXISTS，可叠加在已有库上执行

CREATE TABLE IF NOT EXISTS assets (
  asset_id    TEXT PRIMARY KEY,
  tenant_id   TEXT NOT NULL REFERENCES tenants(tenant_id),
  parent_id   TEXT REFERENCES assets(asset_id),
  kind        TEXT NOT NULL CHECK (kind IN ('site','unit','string','inverter')),
  label       TEXT NOT NULL,
  unit_code   TEXT,                 -- 与分流事件关联的单元编号
  capacity_kw REAL,
  status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','retired')),
  created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assets_tenant ON assets(tenant_id, kind);
CREATE INDEX IF NOT EXISTS idx_assets_unit ON assets(tenant_id, unit_code);

CREATE TABLE IF NOT EXISTS inspections (
  inspection_id TEXT PRIMARY KEY,
  tenant_id     TEXT NOT NULL REFERENCES tenants(tenant_id),
  asset_id      TEXT NOT NULL REFERENCES assets(asset_id),
  scheduled_at  TEXT NOT NULL,
  status        TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned','submitted')),
  items_json    TEXT NOT NULL,      -- [{"name","result":"ok|issue","note"}]
  inspector_id  TEXT,
  submitted_at  TEXT,
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_insp_tenant ON inspections(tenant_id, status);

CREATE TABLE IF NOT EXISTS defects (
  defect_id     TEXT PRIMARY KEY,
  tenant_id     TEXT NOT NULL REFERENCES tenants(tenant_id),
  asset_id      TEXT NOT NULL REFERENCES assets(asset_id),
  inspection_id TEXT REFERENCES inspections(inspection_id),
  item_name     TEXT NOT NULL,
  severity      TEXT NOT NULL CHECK (severity IN ('low','medium','high')),
  description   TEXT NOT NULL DEFAULT '',
  status        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  evidence_id   TEXT,
  closed_by     TEXT,
  closed_at     TEXT,
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_defects_tenant ON defects(tenant_id, status);

CREATE TABLE IF NOT EXISTS decisions (
  decision_id      TEXT PRIMARY KEY,
  tenant_id        TEXT NOT NULL REFERENCES tenants(tenant_id),
  unit_code        TEXT NOT NULL,
  deviation_ratio  REAL NOT NULL,
  severity         TEXT NOT NULL,
  candidates_json  TEXT NOT NULL,
  evidence_ids_json TEXT NOT NULL,
  threshold_version TEXT NOT NULL,
  status           TEXT NOT NULL DEFAULT 'pending_confirmation',
  safety_status    TEXT NOT NULL DEFAULT 'pending',
  safety_reviewer  TEXT,
  safety_note      TEXT,
  safety_at        TEXT,
  confirm_status   TEXT NOT NULL DEFAULT 'pending',
  confirmed_by     TEXT,
  confirm_note     TEXT,
  confirm_at       TEXT,
  created_by       TEXT NOT NULL,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_decisions_tenant ON decisions(tenant_id, created_at);
