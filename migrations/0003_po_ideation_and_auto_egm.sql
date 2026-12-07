-- Add per-board auto_egm_enabled flag (0 = off, 1 = on) for creation-time
-- routing of new non-external triage tasks into standalone Auto EGM.
ALTER TABLE boards ADD COLUMN auto_egm_enabled INTEGER NOT NULL DEFAULT 0;
