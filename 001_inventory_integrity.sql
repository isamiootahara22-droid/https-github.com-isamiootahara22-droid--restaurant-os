-- PostgreSQL Inventory Integrity Core v0.13 (standalone integration migration)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS inventory_ledger_entries (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL,
  branch_id UUID NOT NULL,
  warehouse_id UUID NOT NULL,
  ingredient_id UUID NOT NULL,
  movement_type TEXT NOT NULL CHECK (movement_type IN ('PURCHASE_RECEIPT','OPENING','TRANSFER_IN','TRANSFER_OUT','SALE_RECIPE','WASTE','ADJUSTMENT','RETURN','REVERSAL')),
  quantity NUMERIC(18,6) NOT NULL CHECK (quantity <> 0), -- signed: inbound +, outbound -
  unit TEXT NOT NULL,
  unit_cost NUMERIC(18,6) NOT NULL CHECK (unit_cost >= 0),
  total_cost NUMERIC(18,6) NOT NULL CHECK (total_cost >= 0),
  source_type TEXT NOT NULL,
  source_id UUID NOT NULL,
  source_line_id UUID NOT NULL,
  idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  actor_user_id UUID NOT NULL,
  reversal_of UUID REFERENCES inventory_ledger_entries(id),
  UNIQUE (reversal_of),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key),
  UNIQUE (tenant_id, source_type, source_id, source_line_id, movement_type)
);
CREATE INDEX IF NOT EXISTS ix_ledger_stock_lookup ON inventory_ledger_entries(tenant_id, branch_id, warehouse_id, ingredient_id, created_at);

CREATE TABLE IF NOT EXISTS inventory_stock_balances (
  tenant_id UUID NOT NULL, branch_id UUID NOT NULL, warehouse_id UUID NOT NULL, ingredient_id UUID NOT NULL,
  quantity NUMERIC(18,6) NOT NULL DEFAULT 0 CHECK (quantity >= 0),
  average_cost NUMERIC(18,6) NOT NULL DEFAULT 0 CHECK (average_cost >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, branch_id, warehouse_id, ingredient_id)
);

CREATE TABLE IF NOT EXISTS inventory_postings (
  tenant_id UUID NOT NULL,
  source_type TEXT NOT NULL CHECK (source_type IN ('PURCHASE_RECEIPT','POS_ORDER','REVERSAL')),
  source_id UUID NOT NULL,
  idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  posted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  posted_by UUID NOT NULL,
  PRIMARY KEY (tenant_id, source_type, source_id),
  UNIQUE (tenant_id, idempotency_key)
);

-- Protect ledger rows against UPDATE/DELETE even if application code accidentally attempts it.
CREATE OR REPLACE FUNCTION reject_inventory_ledger_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'inventory ledger is append-only; post a reversal instead' USING ERRCODE='55000';
END $$;
DROP TRIGGER IF EXISTS trg_inventory_ledger_immutable ON inventory_ledger_entries;
CREATE TRIGGER trg_inventory_ledger_immutable BEFORE UPDATE OR DELETE ON inventory_ledger_entries
FOR EACH ROW EXECUTE FUNCTION reject_inventory_ledger_mutation();

-- Application role should also be denied UPDATE/DELETE at permission level after deployment.
-- Add FK constraints to tenant/branch/warehouse/ingredient/user/source tables when integrated.
