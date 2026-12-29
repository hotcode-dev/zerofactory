-- 0009_custom_crons.sql
-- Add SQLite-backed custom_crons definitions table (per-board or global, script / llm / both).

CREATE TABLE IF NOT EXISTS custom_crons (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    board_slug TEXT DEFAULT NULL,
    kind TEXT NOT NULL DEFAULT 'script',
    schedule_kind TEXT NOT NULL DEFAULT 'interval',
    interval_minutes INTEGER DEFAULT NULL,
    cron_expr TEXT DEFAULT NULL,
    script TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL DEFAULT '',
    profile TEXT NOT NULL DEFAULT 'zf-orchestrator',
    workdir TEXT NOT NULL DEFAULT '',
    script_timeout_seconds INTEGER NOT NULL DEFAULT 120,
    llm_timeout_seconds INTEGER NOT NULL DEFAULT 600,
    max_turns INTEGER DEFAULT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_by TEXT NOT NULL DEFAULT 'user',
    last_run_at INTEGER NOT NULL DEFAULT 0,
    last_status TEXT NOT NULL DEFAULT 'idle',
    last_error TEXT NOT NULL DEFAULT '',
    last_output TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_custom_crons_board ON custom_crons(board_slug);
CREATE INDEX IF NOT EXISTS idx_custom_crons_enabled ON custom_crons(enabled);
