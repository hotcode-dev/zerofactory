-- ZF-owned registry of cron jobs registered into the Hermes cron store.
-- The registry is the concurrency lock for reserve-then-create registration:
-- UNIQUE(zf_job_id) serializes concurrent adds, and the row is reserved
-- (hermes_job_id NULL) BEFORE `hermes cron create` runs so a crash between
-- create and record can never orphan a live Hermes job invisibly.
CREATE TABLE IF NOT EXISTS zf_cron_registry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zf_job_id TEXT NOT NULL UNIQUE,
    board_slug TEXT,
    hermes_name TEXT NOT NULL,
    hermes_job_id TEXT,
    schedule TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'agent',
    script TEXT,
    prompt TEXT,
    workdir TEXT,
    deliver TEXT,
    repeat_count INTEGER,
    registered_at INTEGER NOT NULL,
    last_synced_at INTEGER
);

CREATE INDEX IF NOT EXISTS idx_zf_cron_registry_board
    ON zf_cron_registry(board_slug);