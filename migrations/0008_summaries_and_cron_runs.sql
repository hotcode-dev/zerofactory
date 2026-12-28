-- 0008_summaries_and_cron_runs.sql
-- Add cron_runs ledger and summary_reports storage, and clean up legacy Langfuse settings.

CREATE TABLE IF NOT EXISTS cron_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    category TEXT NOT NULL,
    board_slug TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok',
    details TEXT NOT NULL DEFAULT '',
    started_at INTEGER NOT NULL,
    finished_at INTEGER DEFAULT NULL,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cron_runs_created ON cron_runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cron_runs_category_created ON cron_runs(category, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cron_runs_board_created ON cron_runs(board_slug, created_at DESC);

CREATE TABLE IF NOT EXISTS summary_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    window_hours INTEGER NOT NULL DEFAULT 24,
    window_start INTEGER NOT NULL,
    window_end INTEGER NOT NULL,
    headline TEXT NOT NULL DEFAULT '',
    summary_markdown TEXT NOT NULL DEFAULT '',
    stats_json TEXT NOT NULL DEFAULT '{}',
    payload_json TEXT NOT NULL DEFAULT '{}',
    model TEXT DEFAULT NULL,
    status TEXT NOT NULL DEFAULT 'ok',
    error TEXT DEFAULT NULL,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_summary_reports_kind_created ON summary_reports(kind, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_summary_reports_created ON summary_reports(created_at DESC);

-- Remove legacy Langfuse configuration keys (replaced by native SQLite session analytics).
DELETE FROM settings WHERE key IN (
    'langfuse_enabled',
    'langfuse_base_url',
    'langfuse_public_key',
    'langfuse_secret_key',
    'langfuse_capture_mode',
    'langfuse_env'
);
