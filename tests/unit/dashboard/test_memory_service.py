"""Unit tests for dashboard/memory_service.py: FTS5 recall, Git staleness, Reflect, and extraction."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path

from dashboard.memory_service import (
    apply_reflect_actions,
    check_memory_staleness,
    compute_dedup_key,
    extract_and_record_memory,
    get_repo_head_sha,
    is_junk_memory_fragment,
    list_rejected_proposals,
    normalize_file_path,
    normalize_memory_content,
    record_rejected_proposal_memory,
    reflect_board_memories,
    search_board_memories,
)
from migrations.runner import run_migrations


def _init_migrated_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    return conn


def test_normalize_memory_content_and_file_path():
    """Verify stripping of quotes, backticks, casefolding, and path normalizing."""
    assert normalize_memory_content("  `*Important Rule*`  ") == "important rule"
    assert normalize_file_path("./src/utils/file.ts") == "src/utils/file.ts"
    assert normalize_file_path("src\\utils\\file.ts") == "src/utils/file.ts"


def test_compute_dedup_key():
    """Deterministic fingerprint from file list and category."""
    files = ["src/b.py", "src/a.py", "./src/b.py"]
    key = compute_dedup_key(files, category="bug-fix")
    assert key == "src/a.py,src/b.py:bug-fix"
    assert compute_dedup_key([]) is None
    assert compute_dedup_key(None) is None


def test_junk_fragment_rejection_and_regex_hardening():
    """Code signatures, CSS blocks, and truncated fragments are rejected by extraction."""
    assert is_junk_memory_fragment("HeuristicRule, recommendation: string) =>")
    assert is_junk_memory_fragment(".filter-btn, .img-view-tab { color: red }")
    assert is_junk_memory_fragment("root entry = published API, do not break it).")
    assert is_junk_memory_fragment(
        'An "openwiki docs sync" task that ships with zero openwiki/ changes and a'
    )
    assert not is_junk_memory_fragment(
        "Always run db migrations before starting the worker."
    )

    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at, auto_record_memory) VALUES ('b1', '', 1, 1, 1)"
    )
    conn.commit()

    noisy_code = (
        "const fn = (rule: HeuristicRule, recommendation: string) => null;\n"
        "const css = 'rule: .filter-btn, .tab { display: flex }';\n"
    )
    assert extract_and_record_memory(conn, "b1", noisy_code) == []


def test_extract_and_record_memory_basic_and_dedup():
    """Reviewer feedback containing GOTCHA: is extracted, stored, and deduplicated."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at, auto_record_memory) VALUES ('test-board', '', 1, 1, 1)"
    )
    conn.commit()

    feedback = "LGTM! One note for future: **GOTCHA**: Always run db migrations before starting worker."
    recorded = extract_and_record_memory(
        conn, "test-board", feedback, task_id=None, author="zf-reviewer"
    )

    assert len(recorded) == 1
    assert recorded[0]["category"] == "gotcha"
    assert "Always run db migrations before starting worker" in recorded[0]["content"]
    assert recorded[0]["status"] == "active"

    # Second run with same feedback deduplicates
    assert extract_and_record_memory(conn, "test-board", feedback) == []


def test_extract_and_record_memory_board_disabled():
    """When board has auto_record_memory disabled, nothing is extracted."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at, auto_record_memory) VALUES ('disabled-board', '', 1, 1, 0)"
    )
    conn.commit()

    assert (
        extract_and_record_memory(
            conn, "disabled-board", "GOTCHA: Should not be saved at all."
        )
        == []
    )


def test_search_board_memories_fts5_role_scope_and_path_boost():
    """search_board_memories filters by active status + role_scope and ranks by path overlap + FTS5 BM25."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
    )
    rows = [
        (
            "m-reaper",
            "b1",
            None,
            "gotcha",
            "Always set busy_timeout in dispatcher/reaper.py before writes.",
            '["sqlite"]',
            "zf-reviewer",
            100,
            100,
            "active",
            "zf-builder",
            '["dispatcher/reaper.py"]',
            None,
            None,
            None,
        ),
        (
            "m-rev-only",
            "b1",
            None,
            "convention",
            "Reviewer-only checklist: check net_test_deletion on fixture PRs.",
            '["review"]',
            "zf-reviewer",
            110,
            110,
            "active",
            "zf-reviewer",
            "[]",
            None,
            None,
            None,
        ),
        (
            "m-superseded",
            "b1",
            None,
            "gotcha",
            "Old superseded rule about busy_timeout in reaper.py.",
            "[]",
            "zf-reviewer",
            120,
            120,
            "superseded",
            "all",
            '["dispatcher/reaper.py"]',
            None,
            "m-reaper",
            None,
        ),
        (
            "m-rej-prop",
            "b1",
            None,
            "rejected_proposal",
            "Dismissed proposal: Native mobile app for reaper.py",
            '["proposal:native mobile app"]',
            "user",
            130,
            130,
            "active",
            "all",
            "[]",
            None,
            None,
            None,
        ),
    ]
    conn.executemany(
        """
        INSERT INTO board_memories (
            id, board_slug, task_id, category, content, tags, author,
            created_at, updated_at, status, role_scope, scope_paths,
            evidence_sha, superseded_by, last_verified_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()

    # Builder role excludes reviewer-only, superseded, and rejected_proposal
    builder_res = search_board_memories(
        "b1",
        query="busy_timeout reaper",
        conn=conn,
        role="zf-builder",
        task_paths=["dispatcher/reaper.py"],
    )
    assert [m["id"] for m in builder_res] == ["m-reaper"]

    # Reviewer role sees reviewer-only (and excludes builder-only)
    rev_res = search_board_memories(
        "b1", query="net_test_deletion", conn=conn, role="zf-reviewer"
    )
    assert [m["id"] for m in rev_res] == ["m-rev-only"]


def test_check_memory_staleness_git_evidence_sha(tmp_path: Path):
    """Zero-token Git staleness check flags memories whose scope_paths changed since evidence_sha."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=repo, check=True
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)

    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "b.py").write_text("y = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    sha1 = get_repo_head_sha(repo)
    assert sha1

    # Modify only a.py in a second commit
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "update a"], cwd=repo, check=True)

    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
    )
    conn.execute(
        """
        INSERT INTO board_memories (
            id, board_slug, category, content, tags, author, created_at, updated_at,
            status, role_scope, scope_paths, evidence_sha
        ) VALUES
        ('m-stale', 'b1', 'gotcha', 'Rule about a.py behavior', '[]', 'user', 1, 1, 'active', 'all', '["a.py"]', ?),
        ('m-fresh', 'b1', 'gotcha', 'Rule about b.py behavior', '[]', 'user', 2, 2, 'active', 'all', '["b.py"]', ?)
        """,
        (sha1, sha1),
    )
    conn.commit()

    res = check_memory_staleness(conn, "b1", repo_path=repo)
    assert res["checked"] == 2
    assert res["flagged_stale"] == 1
    assert res["stale_ids"] == ["m-stale"]

    statuses = {
        r["id"]: r["status"]
        for r in conn.execute("SELECT id, status FROM board_memories").fetchall()
    }
    assert statuses == {"m-stale": "needs_reverify", "m-fresh": "active"}


def test_reflect_board_memories_deterministic_and_apply_actions():
    """Reflect archives junk, supersedes exact duplicates, and applies merge/verify actions cleanly."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
    )
    conn.execute(
        """
        INSERT INTO board_memories (
            id, board_slug, category, content, tags, author, created_at, updated_at, status
        ) VALUES
        ('m-junk', 'b1', 'gotcha', 'HeuristicRule, recommendation: string) =>', '[]', 'task-done', 10, 10, 'active'),
        ('m-dup-old', 'b1', 'convention', 'Run npm install in worktrees first.', '[]', 'zf-reviewer', 20, 20, 'active'),
        ('m-dup-new', 'b1', 'convention', '  Run   npm install in worktrees first. ', '[]', 'zf-reviewer', 30, 30, 'active'),
        ('m-a', 'b1', 'gotcha', 'First note about OpenWiki sync headers.', '[]', 'zf-reviewer', 40, 40, 'active'),
        ('m-b', 'b1', 'gotcha', 'Second note about OpenWiki sync headers.', '[]', 'zf-reviewer', 50, 50, 'active')
        """
    )
    conn.commit()

    res = reflect_board_memories(conn, "b1", use_llm=False)
    assert res["ok"] is True
    assert len(res["deterministic"]["applied"]) == 2

    # Apply a merge action over m-a and m-b
    merged = apply_reflect_actions(
        conn,
        "b1",
        [
            {
                "action": "merge",
                "source_ids": ["m-a", "m-b"],
                "content": "OpenWiki sync PRs: verify manifest pageVersion and gitHead.",
                "category": "convention",
                "role_scope": "zf-reviewer",
                "scope_paths": ["openwiki/"],
            }
        ],
        head_sha="abc1234",
    )
    assert len(merged["applied"]) == 1
    new_id = merged["applied"][0]["new_id"]

    active_ids = {
        r["id"]
        for r in conn.execute(
            "SELECT id FROM board_memories WHERE status = 'active'"
        ).fetchall()
    }
    assert active_ids == {"m-dup-new", new_id}


def test_record_rejected_proposal_memory_unconditional_and_ordered():
    """record_rejected_proposal_memory writes even when auto_record_memory=0, deduplicates, and lists newest-first."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at, auto_record_memory) VALUES ('b-disabled', '', 1, 1, 0)"
    )
    conn.commit()

    first = record_rejected_proposal_memory(
        conn,
        "b-disabled",
        title="Add Dark Mode Toggle",
        reason="Not aligned with Q2 roadmap " + ("x" * 600),
        author="user",
        is_po_proposal=True,
    )
    assert first is not None
    assert first["category"] == "rejected_proposal"
    assert len(first["content"]) <= 500
    assert "proposal:add dark mode toggle" in first["tags"]
    assert "po_ideation" in first["tags"]

    dup = record_rejected_proposal_memory(
        conn,
        "b-disabled",
        title="  `Add Dark Mode Toggle` ",
        reason="Duplicate dismissal",
        is_po_proposal=True,
    )
    assert dup is not None and dup["id"] == first["id"]

    conn.execute(
        "UPDATE board_memories SET created_at = 1000 WHERE id = ?", (first["id"],)
    )
    second = record_rejected_proposal_memory(
        conn,
        "b-disabled",
        title="Add GraphQL Endpoint",
        reason="REST is enough",
        is_po_proposal=False,
    )
    assert second is not None
    conn.execute(
        "UPDATE board_memories SET created_at = 2000 WHERE id = ?", (second["id"],)
    )
    conn.commit()

    listed = list_rejected_proposals(conn, "b-disabled", limit=25)
    assert [m["id"] for m in listed] == [second["id"], first["id"]]
    raw_tags = json.loads(
        conn.execute(
            "SELECT tags FROM board_memories WHERE id = ?", (first["id"],)
        ).fetchone()["tags"]
    )
    assert "proposal:add dark mode toggle" in raw_tags


def _install_fake_secret_scope(monkeypatch, secrets_map: dict[str, str]):
    """Install a fake ``agent.secret_scope`` module backed strictly by ``secrets_map``."""
    import sys
    import types

    agent_mod = sys.modules.get("agent")
    if agent_mod is None:
        agent_mod = types.ModuleType("agent")
        monkeypatch.setitem(sys.modules, "agent", agent_mod)
    scope_mod = types.ModuleType("agent.secret_scope")
    scope_mod.get_secret = lambda name, default=None: secrets_map.get(name, default)  # type: ignore[attr-defined]
    monkeypatch.setattr(agent_mod, "secret_scope", scope_mod, raising=False)
    monkeypatch.setitem(sys.modules, "agent.secret_scope", scope_mod)


def test_custom_model_endpoint_uses_scoped_secret_only_and_never_dotenv_or_env(
    tmp_path: Path, monkeypatch
):
    """Reflect must use agent.secret_scope.get_secret only — never reading .env or os.environ — and never forward OPENAI_API_KEY to non-OpenAI endpoints."""
    import yaml

    from dashboard.memory_service import get_hermes_model_defaults

    hermes_root = tmp_path / "hermes"
    worker_profile = hermes_root / "profiles" / "zf-orchestrator"
    worker_profile.mkdir(parents=True)

    (worker_profile / "config.yaml").write_text(
        yaml.dump(
            {
                "model": {
                    "default": "Qwen4-35B",
                    "provider": "spark",
                    "base_url": "https://spark.example.com/v1",
                },
                "providers": {
                    "spark": {
                        "api": "https://spark.example.com/v1",
                        "default_model": "Qwen4-35B",
                        "key_env": "SPARK_API_KEY",
                    }
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    # Put keys in BOTH profile .env and launch os.environ — neither may be read directly.
    (worker_profile / ".env").write_text(
        "SPARK_API_KEY=sk-from-dotenv-must-not-be-read\n", encoding="utf-8"
    )

    monkeypatch.setenv("HERMES_HOME", str(worker_profile))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-launch-env-never-read")
    monkeypatch.setenv("SPARK_API_KEY", "sk-spark-launch-env-never-read")
    monkeypatch.delenv("ZEROFACTORY_REFLECT_API_KEY", raising=False)

    scoped: dict[str, str] = {}
    _install_fake_secret_scope(monkeypatch, scoped)

    # 1. Empty secret scope -> empty api_key even though .env and os.environ both have SPARK_API_KEY
    model, base_url, api_key = get_hermes_model_defaults()
    assert model == "Qwen4-35B"
    assert base_url == "https://spark.example.com/v1"
    assert api_key == ""

    # 2. Secret present in Hermes secret scope -> resolved cleanly
    scoped["SPARK_API_KEY"] = "sk-spark-scoped-secret"
    model2, base_url2, api_key2 = get_hermes_model_defaults()
    assert (model2, base_url2, api_key2) == (
        "Qwen4-35B",
        "https://spark.example.com/v1",
        "sk-spark-scoped-secret",
    )

    # 3. Even if key_env points to OPENAI_API_KEY on a non-OpenAI endpoint, refuse to use it
    (worker_profile / "config.yaml").write_text(
        yaml.dump(
            {
                "model": {
                    "default": "Qwen4-35B",
                    "provider": "spark",
                    "base_url": "https://spark.example.com/v1",
                },
                "providers": {
                    "spark": {
                        "api": "https://spark.example.com/v1",
                        "key_env": "OPENAI_API_KEY",
                    }
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    scoped["OPENAI_API_KEY"] = "sk-openai-scoped-secret"
    _, _, api_key3 = get_hermes_model_defaults()
    assert api_key3 == ""

    # 4. Official OpenAI endpoint resolves OPENAI_API_KEY strictly from secret scope (not os.environ)
    (hermes_root / "config.yaml").write_text(
        yaml.dump({"model": {"default": "gpt-4o"}}, sort_keys=False),
        encoding="utf-8",
    )
    monkeypatch.setenv("HERMES_HOME", str(hermes_root))
    model4, base_url4, api_key4 = get_hermes_model_defaults()
    assert model4 == "gpt-4o"
    assert base_url4 == ""
    assert api_key4 == "sk-openai-scoped-secret"

    # 5. If OPENAI_API_KEY is removed from secret scope, launch os.environ is NOT used
    scoped.pop("OPENAI_API_KEY", None)
    _, _, api_key5 = get_hermes_model_defaults()
    assert api_key5 == ""


def test_key_selection_binds_to_actual_endpoint_not_provider_name(
    tmp_path: Path, monkeypatch
):
    """Provider credential selection must bind to the configured endpoint URL rather than matching model.provider first."""
    import yaml

    from dashboard.memory_service import get_hermes_model_defaults

    profile = tmp_path / "hermes"
    profile.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile))

    scoped = {
        "SPARK_API_KEY": "sk-spark-key",
        "OTHER_API_KEY": "sk-other-key",
        "TEAM_A_KEY": "sk-team-a",
        "TEAM_B_KEY": "sk-team-b",
    }
    _install_fake_secret_scope(monkeypatch, scoped)

    # Case A: model.provider is "spark", but model.base_url points to another host with no matching provider entry.
    # Must NOT select spark's key for other.example.com.
    (profile / "config.yaml").write_text(
        yaml.dump(
            {
                "model": {
                    "default": "my-model",
                    "provider": "spark",
                    "base_url": "https://other.example.com/v1",
                },
                "providers": {
                    "spark": {
                        "base_url": "https://spark.example.com/v1",
                        "key_env": "SPARK_API_KEY",
                    }
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    model, base_url, api_key = get_hermes_model_defaults()
    assert model == "my-model"
    assert base_url == "https://other.example.com/v1"
    assert api_key == ""

    # Case B: model.provider is "spark", model.base_url points to other.example.com, and providers.other owns other.example.com.
    # Must select OTHER_API_KEY (endpoint match), NOT SPARK_API_KEY (provider name match).
    (profile / "config.yaml").write_text(
        yaml.dump(
            {
                "model": {
                    "default": "my-model",
                    "provider": "spark",
                    "base_url": "https://other.example.com/v1/",
                },
                "providers": {
                    "spark": {
                        "base_url": "https://spark.example.com/v1",
                        "key_env": "SPARK_API_KEY",
                    },
                    "other": {
                        "base_url": "https://other.example.com:443/v1",
                        "key_env": "OTHER_API_KEY",
                    },
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    _, base_url_b, api_key_b = get_hermes_model_defaults()
    assert base_url_b == "https://other.example.com/v1/"
    assert api_key_b == "sk-other-key"

    # Case C: Two providers share the exact same endpoint URL; model.provider disambiguates between them.
    (profile / "config.yaml").write_text(
        yaml.dump(
            {
                "model": {
                    "default": "shared-model",
                    "provider": "team_b",
                    "base_url": "https://shared.example.com/v1",
                },
                "providers": {
                    "team_a": {
                        "base_url": "https://shared.example.com/v1",
                        "key_env": "TEAM_A_KEY",
                    },
                    "team_b": {
                        "base_url": "https://shared.example.com/v1",
                        "key_env": "TEAM_B_KEY",
                    },
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    _, _, api_key_c = get_hermes_model_defaults()
    assert api_key_c == "sk-team-b"

    # Case D: model.base_url omitted, model.provider supplies the endpoint URL from providers.spark -> endpoint matches spark.
    (profile / "config.yaml").write_text(
        yaml.dump(
            {
                "model": {
                    "default": "spark-model",
                    "provider": "spark",
                },
                "providers": {
                    "spark": {
                        "base_url": "https://spark.example.com/v1",
                        "key_env": "SPARK_API_KEY",
                    }
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    _, base_url_d, api_key_d = get_hermes_model_defaults()
    assert base_url_d == "https://spark.example.com/v1"
    assert api_key_d == "sk-spark-key"


def test_lookup_scoped_secret_fails_closed_and_propagates_unscoped_error(monkeypatch):
    """_lookup_scoped_secret returns '' when secret_scope is unavailable and propagates scope errors."""
    import sys
    import types

    import pytest

    from dashboard.memory_service import _lookup_scoped_secret

    monkeypatch.setenv("OPENAI_API_KEY", "sk-ambient-never-returned")

    # 1. Missing agent.secret_scope -> fails closed (never falls back to os.environ)
    monkeypatch.setitem(sys.modules, "agent.secret_scope", None)
    assert _lookup_scoped_secret("OPENAI_API_KEY") == ""

    # 2. UnscopedSecretError (or any RuntimeError from get_secret) propagates
    class _FakeUnscopedSecretError(RuntimeError):
        pass

    def _boom(_name, _default=None):
        raise _FakeUnscopedSecretError("no active profile secret scope")

    agent_mod = sys.modules.get("agent") or types.ModuleType("agent")
    monkeypatch.setitem(sys.modules, "agent", agent_mod)
    scope_mod = types.ModuleType("agent.secret_scope")
    scope_mod.get_secret = _boom  # type: ignore[attr-defined]
    monkeypatch.setattr(agent_mod, "secret_scope", scope_mod, raising=False)
    monkeypatch.setitem(sys.modules, "agent.secret_scope", scope_mod)

    with pytest.raises(_FakeUnscopedSecretError):
        _lookup_scoped_secret("OPENAI_API_KEY")


def test_call_reflect_llm_custom_endpoint_and_cross_origin_redirect_blocked(
    tmp_path: Path, monkeypatch
):
    """_call_reflect_llm omits Authorization when worker lacks creds, sends profile cred to custom host, and blocks cross-origin redirects."""
    import http.server
    import threading
    import urllib.error
    import urllib.request

    import pytest
    import yaml

    from dashboard.memory_service import (
        _SameOriginRedirectHandler,
        _call_reflect_llm,
    )

    received_primary: list[dict[str, str | None]] = []
    received_redirect_target: list[dict[str, str | None]] = []
    redirect_mode = {"enabled": False, "target_url": ""}

    class _TargetHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            received_redirect_target.append({"auth": self.headers.get("Authorization")})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(
                b'{"choices":[{"message":{"content":"{\\"actions\\":[]}"}}]}'
            )

        def log_message(self, format, *args):
            pass

    class _PrimaryHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            received_primary.append({"auth": self.headers.get("Authorization")})
            if redirect_mode["enabled"]:
                self.send_response(307)
                self.send_header("Location", redirect_mode["target_url"])
                self.end_headers()
                return
            body = json.dumps(
                {"choices": [{"message": {"content": json.dumps({"actions": []})}}]}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    primary_srv = http.server.HTTPServer(("127.0.0.1", 0), _PrimaryHandler)
    target_srv = http.server.HTTPServer(("127.0.0.1", 0), _TargetHandler)
    primary_port = primary_srv.server_address[1]
    target_port = target_srv.server_address[1]
    redirect_mode["target_url"] = f"http://127.0.0.1:{target_port}/v1/chat/completions"

    t1 = threading.Thread(target=primary_srv.serve_forever, daemon=True)
    t2 = threading.Thread(target=target_srv.serve_forever, daemon=True)
    t1.start()
    t2.start()

    try:
        worker_profile = tmp_path / "hermes" / "profiles" / "zf-builder"
        worker_profile.mkdir(parents=True)
        base_url = f"http://127.0.0.1:{primary_port}/v1"
        (worker_profile / "config.yaml").write_text(
            yaml.dump(
                {
                    "model": {
                        "default": "local-qwen",
                        "provider": "local",
                        "base_url": base_url,
                    },
                    "providers": {
                        "local": {
                            "api": base_url,
                            "key_env": "LOCAL_LLM_KEY",
                        }
                    },
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        (worker_profile / ".env").write_text("# no creds\n", encoding="utf-8")

        monkeypatch.setenv("HERMES_HOME", str(worker_profile))
        monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-must-not-leak")
        monkeypatch.delenv("ZEROFACTORY_REFLECT_API_KEY", raising=False)

        scoped_secrets: dict[str, str] = {}
        _install_fake_secret_scope(monkeypatch, scoped_secrets)

        sample_memories = [
            {
                "id": "mem-1",
                "category": "gotcha",
                "status": "active",
                "role_scope": "all",
                "scope_paths": [],
                "content": "Always check migrations.",
            }
        ]

        # 1. Worker without credentials sends NO Authorization header to custom endpoint
        actions = _call_reflect_llm("b1", sample_memories)
        assert actions == []
        assert len(received_primary) == 1
        assert received_primary[-1]["auth"] is None

        # 2. Worker with scoped secret sends ONLY its own endpoint-specific key
        scoped_secrets["LOCAL_LLM_KEY"] = "sk-local-worker-only"
        actions2 = _call_reflect_llm("b1", sample_memories)
        assert actions2 == []
        assert received_primary[-1]["auth"] == "Bearer sk-local-worker-only"

        # 3. Cross-origin redirect (different port) is blocked and target receives zero requests
        redirect_mode["enabled"] = True
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            _call_reflect_llm("b1", sample_memories)
        assert exc_info.value.code == 307
        assert received_redirect_target == []

        # 4. Handler directly blocks cross-host, scheme downgrade, and port change from api.openai.com
        handler = _SameOriginRedirectHandler()
        orig_req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": "Bearer sk-openai-must-not-leak"},
            method="POST",
        )
        for bad_target in (
            "https://evil.example.com/v1/chat/completions",
            "http://api.openai.com/v1/chat/completions",
            "https://api.openai.com:8443/v1/chat/completions",
        ):
            with pytest.raises(urllib.error.HTTPError):
                handler.redirect_request(
                    orig_req, None, 307, "Redirect", {}, bad_target
                )
    finally:
        primary_srv.shutdown()
        target_srv.shutdown()
        primary_srv.server_close()
        target_srv.server_close()


def test_list_board_memories_pagination_category_counts_and_search(
    api_client, test_db_path
):
    """GET /boards/{slug}/memories supports pagination, category_counts, and author/task_id search."""
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, description, created_at, updated_at) "
            "VALUES ('mem-page-board', 'Memory pagination board', 1700000000, 1700000000)"
        )
        rows = [
            (
                "mem-p1",
                "mem-page-board",
                "convention",
                "Always run ruff before commit",
                "[]",
                "zf-reviewer",
                "zf-101",
                1700000001,
                1700000001,
            ),
            (
                "mem-p2",
                "mem-page-board",
                "gotcha",
                "SQLite WAL mode requires clean shutdown",
                "[]",
                "zf-builder",
                "zf-102",
                1700000002,
                1700000002,
            ),
            (
                "mem-p3",
                "mem-page-board",
                "convention",
                "Prefer stdlib over third-party deps",
                "[]",
                "alice",
                "zf-103",
                1700000003,
                1700000003,
            ),
        ]
        conn.executemany(
            "INSERT INTO board_memories "
            "(id, board_slug, category, content, tags, author, task_id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        conn.commit()

    # Page 1 (limit=2, offset=0)
    r1 = api_client.get(
        "/api/plugins/zerofactory/boards/mem-page-board/memories?limit=2&offset=0"
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["total"] == 3
    assert d1["category_counts"] == {"convention": 2, "gotcha": 1}
    assert [m["id"] for m in d1["memories"]] == ["mem-p3", "mem-p2"]

    # Page 2 (limit=2, offset=2)
    r2 = api_client.get(
        "/api/plugins/zerofactory/boards/mem-page-board/memories?limit=2&offset=2"
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["total"] == 3
    assert [m["id"] for m in d2["memories"]] == ["mem-p1"]

    # Category filter preserves full category_counts while scoping total/memories
    r_cat = api_client.get(
        "/api/plugins/zerofactory/boards/mem-page-board/memories?category=gotcha"
    )
    assert r_cat.status_code == 200
    d_cat = r_cat.json()
    assert d_cat["total"] == 1
    assert d_cat["category_counts"] == {"convention": 2, "gotcha": 1}
    assert [m["id"] for m in d_cat["memories"]] == ["mem-p2"]

    # Search by author and task_id
    r_author = api_client.get(
        "/api/plugins/zerofactory/boards/mem-page-board/memories?q=alice"
    )
    assert r_author.status_code == 200
    assert [m["id"] for m in r_author.json()["memories"]] == ["mem-p3"]

    r_task = api_client.get(
        "/api/plugins/zerofactory/boards/mem-page-board/memories?q=zf-101"
    )
    assert r_task.status_code == 200
    assert [m["id"] for m in r_task.json()["memories"]] == ["mem-p1"]

    # Mark one memory superseded and verify status_counts + purge endpoint
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "UPDATE board_memories SET status = 'superseded', superseded_by = 'mem-p3' WHERE id = 'mem-p1'"
        )
        conn.commit()

    r_active = api_client.get(
        "/api/plugins/zerofactory/boards/mem-page-board/memories?status=active"
    )
    assert r_active.status_code == 200
    d_active = r_active.json()
    assert d_active["total"] == 2
    assert d_active["status_counts"] == {
        "active": 2,
        "needs_reverify": 0,
        "superseded": 1,
    }
    assert [m["id"] for m in d_active["memories"]] == ["mem-p3", "mem-p2"]

    r_purge = api_client.delete(
        "/api/plugins/zerofactory/boards/mem-page-board/memories/superseded"
    )
    assert r_purge.status_code == 200
    assert r_purge.json()["deleted_count"] == 1

    r_after = api_client.get(
        "/api/plugins/zerofactory/boards/mem-page-board/memories?status=all"
    )
    assert r_after.status_code == 200
    assert r_after.json()["total"] == 2
    assert r_after.json()["status_counts"]["superseded"] == 0


def test_auto_reflect_wake_gate_and_runner(api_client, test_db_path):
    """Auto-reflect wake-gate enforces board enabled, toggle, cooldown, and thresholds; runner records status."""
    from dashboard.memory_service import (
        evaluate_auto_reflect_wake_gate,
        get_auto_reflect_config,
        run_auto_reflect_for_board,
    )

    now = 1700100000
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO boards (slug, description, enabled, created_at, updated_at) "
            "VALUES ('ar-board', 'Auto reflect board', 1, ?, ?)",
            (now - 1000, now - 1000),
        )
        # 1. Too few memories (< 2) -> suppressed
        ok, reason = evaluate_auto_reflect_wake_gate(
            cur, "ar-board", now, min_active=3, min_new=2
        )
        assert ok is False
        assert reason == "too_few_memories"

        # 2. Below threshold (2 memories < min_active=3) -> suppressed
        for i in range(2):
            cur.execute(
                "INSERT INTO board_memories "
                "(id, board_slug, category, content, tags, author, status, created_at, updated_at) "
                "VALUES (?, 'ar-board', 'convention', ?, '[]', 'tester', 'active', ?, ?)",
                (
                    f"ar-m{i}",
                    f"Rule number {i} for testing",
                    now - 500 + i,
                    now - 500 + i,
                ),
            )
        conn.commit()
        ok, reason = evaluate_auto_reflect_wake_gate(
            cur, "ar-board", now, min_active=3, min_new=2
        )
        assert ok is False
        assert reason == "below_threshold"

        # 3. Reaches min_active=3 -> wakes up
        cur.execute(
            "INSERT INTO board_memories "
            "(id, board_slug, category, content, tags, author, status, created_at, updated_at) "
            "VALUES ('ar-m2', 'ar-board', 'convention', 'Rule number 1 for testing', '[]', 'tester', 'active', ?, ?)",
            (now - 100, now - 100),
        )
        conn.commit()
        ok, reason = evaluate_auto_reflect_wake_gate(
            cur, "ar-board", now, min_active=3, min_new=2
        )
        assert ok is True
        assert reason == ""

        # 4. Disabled board -> board_disabled
        cur.execute("UPDATE boards SET enabled = 0 WHERE slug = 'ar-board'")
        conn.commit()
        ok, reason = evaluate_auto_reflect_wake_gate(
            cur, "ar-board", now, min_active=3, min_new=2
        )
        assert ok is False
        assert reason == "board_disabled"

        # Re-enable board and run deterministic auto-reflect
        cur.execute("UPDATE boards SET enabled = 1 WHERE slug = 'ar-board'")
        conn.commit()

    res = run_auto_reflect_for_board("ar-board", db_path=test_db_path, use_llm=False)
    assert res["ok"] is True
    assert res["total_applied"] == 1  # deduplicated ar-m1 / ar-m2

    with sqlite3.connect(str(test_db_path)) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cfg = get_auto_reflect_config("ar-board", cursor=cur)
        assert cfg["last_status"] == "ok"
        assert cfg["last_applied"] == 1
        assert cfg["last_run_at"] > 0

        # 5. Cooldown suppresses immediate re-run
        ok, reason = evaluate_auto_reflect_wake_gate(
            cur, "ar-board", cfg["last_run_at"] + 60, min_active=1, min_new=1
        )
        assert ok is False
        assert reason == "cooldown"

        # 6. Disabled via cron toggle -> disabled
        cur.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, 'false', ?)",
            ("cron_enabled_zero-factory-memory-reflect-ar-board", now),
        )
        conn.commit()
        ok, reason = evaluate_auto_reflect_wake_gate(
            cur, "ar-board", cfg["last_run_at"] + 200000, min_active=1, min_new=1
        )
        assert ok is False
        assert reason == "disabled"


def test_reflect_binds_and_propagates_profile_secret_scope_under_multiplex(
    tmp_path: Path, monkeypatch
):
    """Reflect binds a profile secret scope when unscoped under multiplexing and propagates caller context into background threads."""
    import contextvars
    import sys
    import threading
    import types

    from dashboard.memory_service import (
        _ensure_profile_secret_scope,
        _lookup_scoped_secret,
        reflect_board_memories,
        spawn_board_auto_reflect,
    )

    hermes_home = tmp_path / "hermes-home"
    hermes_home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))

    scope_var: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
        "test_zf_secret_scope", default=None
    )
    multiplex_state = {"active": True}
    built_homes: list[Path] = []

    class _FakeUnscopedError(RuntimeError):
        pass

    def _get_secret(name: str, default=None):
        bound = scope_var.get()
        if bound is not None:
            return bound.get(name, default)
        if multiplex_state["active"]:
            raise _FakeUnscopedError(f"unscoped read of {name}")
        return default

    def _build_profile_secret_scope(home: Path) -> dict[str, str]:
        built_homes.append(Path(home))
        return {"ZEROFACTORY_REFLECT_API_KEY": "sk-profile-built"}

    def _set_secret_scope(secrets_map, *, profile_home=None):
        return scope_var.set(dict(secrets_map) if secrets_map is not None else None)

    def _reset_secret_scope(token):
        scope_var.reset(token)

    agent_mod = sys.modules.get("agent") or types.ModuleType("agent")
    monkeypatch.setitem(sys.modules, "agent", agent_mod)
    scope_mod = types.ModuleType("agent.secret_scope")
    scope_mod.get_secret = _get_secret  # type: ignore[attr-defined]
    scope_mod.is_multiplex_active = lambda: multiplex_state["active"]  # type: ignore[attr-defined]
    scope_mod.current_secret_scope = lambda: scope_var.get()  # type: ignore[attr-defined]
    scope_mod.build_profile_secret_scope = _build_profile_secret_scope  # type: ignore[attr-defined]
    scope_mod.set_secret_scope = _set_secret_scope  # type: ignore[attr-defined]
    scope_mod.reset_secret_scope = _reset_secret_scope  # type: ignore[attr-defined]
    monkeypatch.setattr(agent_mod, "secret_scope", scope_mod, raising=False)
    monkeypatch.setitem(sys.modules, "agent.secret_scope", scope_mod)

    # 1. Unscoped under multiplexing: _ensure_profile_secret_scope binds and resets cleanly
    assert scope_var.get() is None
    with _ensure_profile_secret_scope():
        assert (
            _lookup_scoped_secret("ZEROFACTORY_REFLECT_API_KEY") == "sk-profile-built"
        )
    assert scope_var.get() is None
    assert built_homes == [hermes_home.resolve()]

    # 2. Already-bound scope is preserved untouched (never overwritten)
    built_homes.clear()
    tok = _set_secret_scope({"ZEROFACTORY_REFLECT_API_KEY": "sk-routed-req"})
    try:
        with _ensure_profile_secret_scope():
            assert (
                _lookup_scoped_secret("ZEROFACTORY_REFLECT_API_KEY") == "sk-routed-req"
            )
    finally:
        _reset_secret_scope(tok)
    assert built_homes == []

    # 3. reflect_board_memories wraps _call_reflect_llm so an unscoped call succeeds under multiplexing
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
    )
    for i in range(2):
        conn.execute(
            "INSERT INTO board_memories "
            "(id, board_slug, category, content, tags, author, status, created_at, updated_at) "
            "VALUES (?, 'b1', 'convention', ?, '[]', 'tester', 'active', ?, ?)",
            (f"m{i}", f"Distinct architectural rule {i}", 100 + i, 100 + i),
        )
    conn.commit()
    seen_in_llm: list[str] = []

    def _fake_call_llm(board_slug, memories, head_sha=None):
        seen_in_llm.append(_lookup_scoped_secret("ZEROFACTORY_REFLECT_API_KEY"))
        return []

    monkeypatch.setattr("dashboard.memory_service._call_reflect_llm", _fake_call_llm)
    res = reflect_board_memories(conn, "b1", use_llm=True)
    assert res["llm"]["error"] is None
    assert seen_in_llm == ["sk-profile-built"]
    assert scope_var.get() is None

    # 4. spawn_board_auto_reflect copies caller's contextvars into the daemon thread
    done = threading.Event()
    worker_seen: list[str] = []

    def _fake_run_auto_reflect(
        board_slug, *, db_path=None, repo_path=None, use_llm=True
    ):
        worker_seen.append(_lookup_scoped_secret("ZEROFACTORY_REFLECT_API_KEY"))
        done.set()
        return {"ok": True, "total_applied": 0, "staleness": {}, "llm": {"error": None}}

    monkeypatch.setattr(
        "dashboard.memory_service.run_auto_reflect_for_board", _fake_run_auto_reflect
    )
    req_tok = _set_secret_scope({"ZEROFACTORY_REFLECT_API_KEY": "sk-from-http-request"})
    started = spawn_board_auto_reflect("b1")
    # Simulate FastAPI tearing down the request's secret scope right after returning 200
    _reset_secret_scope(req_tok)
    assert started is True
    assert done.wait(timeout=5.0)
    assert worker_seen == ["sk-from-http-request"]
