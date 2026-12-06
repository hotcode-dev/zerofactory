-- Add per-board quality_mode ('default' | 'thorough') for controlling
-- per-run Hermes reasoning/turn floors and PR review round caps.
ALTER TABLE boards ADD COLUMN quality_mode TEXT NOT NULL DEFAULT 'default';
