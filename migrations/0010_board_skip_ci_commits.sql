-- Add per-board skip_ci_commits flag (0 = off, 1 = append [skip ci] to
-- autonomous commits, branch-sync merges, and squash auto-merges).
ALTER TABLE boards ADD COLUMN skip_ci_commits INTEGER NOT NULL DEFAULT 0;
