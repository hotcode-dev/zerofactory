-- Add per-board enabled flag (1 = active/enabled, 0 = paused/disabled).
ALTER TABLE boards ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1;
