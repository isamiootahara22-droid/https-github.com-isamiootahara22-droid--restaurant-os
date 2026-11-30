-- Upgrade existing v0.11/v0.12 standalone core installations to reversal support.
-- Run this through the deployment migration process, not ad hoc in production.
ALTER TABLE inventory_postings
  DROP CONSTRAINT IF EXISTS inventory_postings_source_type_check;
ALTER TABLE inventory_postings
  ADD CONSTRAINT inventory_postings_source_type_check
  CHECK (source_type IN ('PURCHASE_RECEIPT','POS_ORDER','REVERSAL'));

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'inventory_ledger_entries_reversal_of_key'
      AND conrelid = 'inventory_ledger_entries'::regclass
  ) THEN
    ALTER TABLE inventory_ledger_entries
      ADD CONSTRAINT inventory_ledger_entries_reversal_of_key UNIQUE (reversal_of);
  END IF;
END $$;
