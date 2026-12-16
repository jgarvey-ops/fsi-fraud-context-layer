-- Audit table for Act 4. Catalog `iceberg`, schema `fraud`.
-- The Context Service creates this on the first audit write when TRINO_AUTO_CREATE_AUDIT=true.
-- Run this yourself if that user is not allowed to CREATE TABLE.

CREATE TABLE IF NOT EXISTS iceberg.fraud.context_agent_audit (
  session_id varchar,
  turn integer,
  tool varchar,
  params_hash varchar,
  response_hash varchar,
  event_time timestamp(6) with time zone
)
WITH (format = 'PARQUET');

-- After the agent answers a question:
-- SELECT session_id, turn, tool, params_hash, response_hash, event_time
-- FROM iceberg.fraud.context_agent_audit
-- ORDER BY event_time DESC
-- LIMIT 20;
