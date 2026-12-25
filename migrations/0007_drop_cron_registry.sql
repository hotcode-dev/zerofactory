-- Drop legacy Hermes native cron registry table (all periodic automation now runs in-process).

DROP INDEX IF EXISTS idx_zf_cron_registry_board;
DROP TABLE IF EXISTS zf_cron_registry;
