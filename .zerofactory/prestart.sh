#!/usr/bin/env bash
# Zero Factory pre-start script — hotcode-dev/zerofactory
#
# Opt-in deterministic worktree bootstrap (0 LLM tokens) executed by the
# dispatcher (`dispatcher/worker_spawner.py:run_worktree_prestart`) inside the
# task's Git worktree immediately before `zf-builder` starts.
#
# Contract:
#   - Exit 0  : Worktree is ready; stdout (<= 4,000 chars) is injected into
#               `zf-builder`'s prompt as `## Worktree Pre-Start Context`.
#   - Exit !=0: Soft warning; combined output is injected as a prominent
#               `## ⚠️ Worktree Pre-Start Warning` so the builder sees env or
#               baseline issues immediately without burning exploratory turns.
#   - Exit 78 : Hard environment block (`EX_CONFIG`); aborts builder launch
#               without spending any LLM tokens.
#   - Escape  : Set `ZEROFACTORY_SKIP_PRESTART=1` to bypass.
#
# Safety:
#   - Idempotent and fast (<2s warm path).
#   - Never modifies tracked files or creates untracked symlinks (copies
#     `node_modules/` as a real directory so `.gitignore`'s `node_modules/`
#     entry keeps `git status` clean).

set -uo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# Keep Python imports hermetic (matching .zerofactory/precommit.sh).
unset PYTHONPATH

# Pinned tooling versions (keep aligned with .zerofactory/precommit.sh).
RUFF_VERSION="0.16.9"
PYTEST_VERSION="9.0.3"
FASTAPI_VERSION="0.133.1"
HTTPX_VERSION="0.28.1"
PYDANTIC_VERSION="2.13.4"
PYYAML_VERSION="6.0.3"

warnings=0
notes=()

# 1. Hard prerequisite: python3 must exist.
if ! command -v python3 >/dev/null 2>&1; then
  echo "HARD BLOCK: python3 is not installed or not on PATH."
  exit 78
fi
py_ver="$(python3 --version 2>&1)"

# 2. Verify / hydrate pinned Python test & runtime stack.
test_deps=(
  "pytest==${PYTEST_VERSION}"
  "fastapi==${FASTAPI_VERSION}"
  "httpx==${HTTPX_VERSION}"
  "pydantic==${PYDANTIC_VERSION}"
  "PyYAML==${PYYAML_VERSION}"
)
py_stack_status="ok"
if ! python3 -c "import pytest, fastapi, httpx, yaml" >/dev/null 2>&1; then
  install_err=""
  if command -v uv >/dev/null 2>&1; then
    install_err="$(uv pip install --python "$(command -v python3)" "${test_deps[@]}" 2>&1)" \
      || install_err="$(uv pip install --system --python "$(command -v python3)" "${test_deps[@]}" 2>&1)" \
      || true
  elif python3 -m pip --version >/dev/null 2>&1; then
    install_err="$(python3 -m pip install --user "${test_deps[@]}" 2>&1)" || true
  elif command -v pip3 >/dev/null 2>&1; then
    install_err="$(pip3 install --user "${test_deps[@]}" 2>&1)" || true
  fi
  if python3 -c "import pytest, fastapi, httpx, yaml" >/dev/null 2>&1; then
    py_stack_status="hydrated"
  else
    py_stack_status="missing"
    warnings=$((warnings + 1))
    notes+=("Python test stack missing (pytest/fastapi/httpx/pydantic/PyYAML): ${install_err:-unable to auto-install}")
  fi
fi

# 3. Verify / hydrate ruff formatter & linter.
ruff_status="missing"
if ! command -v ruff >/dev/null 2>&1; then
  if command -v uv >/dev/null 2>&1; then
    uv tool install "ruff==${RUFF_VERSION}" >/dev/null 2>&1 || true
  elif command -v pip3 >/dev/null 2>&1; then
    pip3 install --user "ruff==${RUFF_VERSION}" >/dev/null 2>&1 || true
  fi
fi
if command -v ruff >/dev/null 2>&1; then
  ruff_status="$(ruff --version 2>&1)"
else
  warnings=$((warnings + 1))
  notes+=("ruff not found on PATH (install with: uv tool install ruff==${RUFF_VERSION})")
fi

# 4. Hydrate node_modules/ in fresh Git worktrees (zero-network copy when lockfile matches).
node_status="not installed"
if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
  node_status="node $(node --version 2>&1), npm $(npm --version 2>&1)"
fi

nm_status="ready"
if [ -f "$ROOT_DIR/package.json" ] && [ ! -d "$ROOT_DIR/node_modules" ]; then
  hydrated_nm=0
  if command -v git >/dev/null 2>&1 && git rev-parse --git-common-dir >/dev/null 2>&1; then
    common_git_dir="$(git rev-parse --git-common-dir 2>/dev/null || true)"
    if [ -n "$common_git_dir" ]; then
      main_repo_dir="$(cd "$common_git_dir/.." 2>/dev/null && pwd || true)"
      if [ -n "$main_repo_dir" ] && [ "$main_repo_dir" != "$ROOT_DIR" ] && [ -d "$main_repo_dir/node_modules" ]; then
        if [ ! -f "$ROOT_DIR/package-lock.json" ] || [ ! -f "$main_repo_dir/package-lock.json" ] || cmp -s "$ROOT_DIR/package-lock.json" "$main_repo_dir/package-lock.json"; then
          if cp -a --reflink=auto "$main_repo_dir/node_modules" "$ROOT_DIR/node_modules" 2>/dev/null || cp -a "$main_repo_dir/node_modules" "$ROOT_DIR/node_modules" 2>/dev/null; then
            nm_status="hydrated (copied from main checkout)"
            hydrated_nm=1
          fi
        fi
      fi
    fi
  fi
  if [ "$hydrated_nm" -eq 0 ]; then
    if command -v npm >/dev/null 2>&1; then
      if [ -f "$ROOT_DIR/package-lock.json" ]; then
        if npm ci --prefer-offline --no-audit --no-fund >/dev/null 2>&1; then
          nm_status="hydrated (npm ci)"
          hydrated_nm=1
        fi
      else
        if npm install --prefer-offline --no-audit --no-fund >/dev/null 2>&1; then
          nm_status="hydrated (npm install)"
          hydrated_nm=1
        fi
      fi
    fi
  fi
  if [ "$hydrated_nm" -eq 0 ]; then
    nm_status="missing (run 'npm ci' if editing dashboard/src/)"
  fi
fi

# 5. Fast static bytecode compile sanity check.
compile_status="ok"
compile_out="$(python3 -m compileall -q -x '(^|/)(\.git|node_modules|__pycache__|dashboard/dist|desktop)' . 2>&1)"
compile_rc=$?
if [ "$compile_rc" -ne 0 ]; then
  compile_status="failed"
  warnings=$((warnings + 1))
  notes+=("python3 -m compileall failed: ${compile_out}")
fi

# 6. Collect concise git & environment metadata.
branch="unknown"
head_commit="unknown"
dirty_count=0
if command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  branch="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  head_commit="$(git log -1 --oneline 2>/dev/null || echo unknown)"
  dirty_count="$(git status --porcelain 2>/dev/null | wc -l | tr -d ' ')"
fi

echo "Worktree: ${ROOT_DIR}"
if [ -n "${ZEROFACTORY_TASK_ID:-}" ]; then
  echo "Task: ${ZEROFACTORY_TASK_ID} (board=${ZEROFACTORY_BOARD_SLUG:-n/a}, repo=${ZEROFACTORY_REPO_ALIAS:-n/a})"
fi
echo "Git: branch=${branch} | HEAD=${head_commit} | dirty_files=${dirty_count}"
echo "Python: ${py_ver} | test_stack=${py_stack_status} | ruff=${ruff_status} | compileall=${compile_status}"
echo "Frontend: ${node_status} | node_modules=${nm_status}"
echo "Commands: ./.zerofactory/precommit.sh | python3 -m pytest tests/unit/ -q | npm run build (after dashboard/src/ edits)"

if [ "${#notes[@]}" -gt 0 ]; then
  echo ""
  echo "Warnings:"
  for n in "${notes[@]}"; do
    echo "- ${n}"
  done
fi

if [ "$warnings" -gt 0 ]; then
  exit 1
fi
exit 0
