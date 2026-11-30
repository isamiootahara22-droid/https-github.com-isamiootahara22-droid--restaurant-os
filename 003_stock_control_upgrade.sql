-- v0.14-dev stock control posting types; apply through migration runner.
ALTER TABLE inventory_postings DROP CONSTRAINT IF EXISTS inventory_postings_source_type_check;
ALTER TABLE inventory_postings ADD CONSTRAINT inventory_postings_source_type_check
  CHECK (source_type IN ('PURCHASE_RECEIPT','POS_ORDER','REVERSAL','WASTE','STOCK_COUNT'));
