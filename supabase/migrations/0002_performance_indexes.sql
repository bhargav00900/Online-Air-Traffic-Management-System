-- ===========================================================================
-- OATMS - extra indexes for the pages that read the most rows.
--
-- Safe to run more than once. Apply it after 0001_init.sql:
--     .venv\Scripts\python.exe scripts/apply_schema.py
-- ===========================================================================

-- Dashboard "recently updated" list and every list that hides archived rows.
create index if not exists ix_flights_archived_updated on flights (archived, updated_at desc);

-- Unread alert badge (counted on every page) and the open alert list.
create index if not exists ix_alerts_unread on alerts (status) where is_read = false;

-- Monitoring scan: instructions that are still waiting for an acknowledgement.
create index if not exists ix_atc_ack_created on atc_instructions (acknowledged, created_at);

-- Report history list.
create index if not exists ix_reports_created on report_history (created_at desc);
