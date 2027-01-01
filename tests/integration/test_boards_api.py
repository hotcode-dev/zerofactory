"""Integration tests for Board API endpoints (/api/plugins/zerofactory/boards)."""

import subprocess

from fastapi.testclient import TestClient


def test_create_and_list_boards(api_client: TestClient):
    """Verify creating a board and listing boards via API."""
    res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/hotcode-dev/zerofactory.git",
            "description": "Zero Factory multi-agent coordination",
            "target_branch": "main",
            "max_concurrent_running": 2,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    slug = data["slug"]
    assert slug == "hotcode-dev-zerofactory"

    # List boards
    list_res = api_client.get("/api/plugins/zerofactory/boards")
    assert list_res.status_code == 200
    boards = list_res.json()["boards"]
    matching = [b for b in boards if b["slug"] == slug]
    assert len(matching) == 1
    assert matching[0]["target_branch"] == "main"
    assert matching[0]["max_concurrent_running"] == 2


def test_update_board(api_client: TestClient):
    """Verify updating board target_branch and max_concurrent_running."""
    # First create
    api_client.post(
        "/api/plugins/zerofactory/boards",
        json={"git_url": "https://github.com/test-org/repo-b.git"},
    )

    # Update
    update_res = api_client.patch(
        "/api/plugins/zerofactory/boards/test-org-repo-b",
        json={
            "description": "Updated description",
            "target_branch": "release/v1",
            "max_concurrent_running": 3,
        },
    )
    assert update_res.status_code == 200
    assert update_res.json()["ok"] is True

    # Check GET
    boards = api_client.get("/api/plugins/zerofactory/boards").json()["boards"]
    board = next(b for b in boards if b["slug"] == "test-org-repo-b")
    assert board["description"] == "Updated description"
    assert board["target_branch"] == "release/v1"
    assert board["max_concurrent_running"] == 3


def test_delete_board(api_client: TestClient):
    """Verify deleting a board."""
    api_client.post(
        "/api/plugins/zerofactory/boards",
        json={"git_url": "https://github.com/delete-org/repo-del.git"},
    )

    del_res = api_client.delete("/api/plugins/zerofactory/boards/delete-org-repo-del")
    assert del_res.status_code == 200
    assert del_res.json()["ok"] is True

    # Should no longer be present
    boards = api_client.get("/api/plugins/zerofactory/boards").json()["boards"]
    assert not any(b["slug"] == "delete-org-repo-del" for b in boards)


def test_board_precommit_endpoints(api_client: TestClient):
    """Verify precommit-status and setup-precommit API endpoints."""
    # Create board without auto setup
    create_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/precommit-org/repo-pc.git",
            "auto_setup_precommit": False,
        },
    )
    assert create_res.status_code == 200
    slug = create_res.json()["slug"]

    # Check status
    status_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/precommit-status"
    )
    assert status_res.status_code == 200
    status_data = status_res.json()
    assert status_data["ok"] is True
    assert status_data["has_precommit"] is False
    assert status_data["pending_task_id"] is None

    # Trigger setup via API
    setup_res = api_client.post(
        f"/api/plugins/zerofactory/boards/{slug}/setup-precommit"
    )
    assert setup_res.status_code == 200
    setup_data = setup_res.json()
    assert setup_data["ok"] is True
    task_id = setup_data["task_id"]
    assert task_id is not None

    # Status check should now report pending setup task
    status_res2 = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/precommit-status"
    )
    assert status_res2.status_code == 200
    status_data2 = status_res2.json()
    assert status_data2["pending_task_id"] == task_id


def test_create_board_with_auto_setup(api_client: TestClient):
    """Verify board creation with auto_setup_precommit=True generates setup task."""
    res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/auto-setup-org/repo-auto.git",
            "auto_setup_precommit": True,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "setup_task_id" in data
    assert data["setup_task_id"] is not None


def test_board_prestart_endpoints(api_client: TestClient):
    """Verify prestart-status and setup-prestart API endpoints."""
    create_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/prestart-org/repo-ps.git",
            "auto_setup_precommit": False,
            "auto_setup_prestart": False,
        },
    )
    assert create_res.status_code == 200
    slug = create_res.json()["slug"]

    status_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/prestart-status"
    )
    assert status_res.status_code == 200
    status_data = status_res.json()
    assert status_data["ok"] is True
    assert status_data["has_prestart"] is False
    assert status_data["pending_task_id"] is None

    setup_res = api_client.post(
        f"/api/plugins/zerofactory/boards/{slug}/setup-prestart"
    )
    assert setup_res.status_code == 200
    setup_data = setup_res.json()
    assert setup_data["ok"] is True
    task_id = setup_data["task_id"]
    assert task_id is not None

    status_res2 = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/prestart-status"
    )
    assert status_res2.status_code == 200
    status_data2 = status_res2.json()
    assert status_data2["pending_task_id"] == task_id


def test_create_board_with_auto_setup_prestart(api_client: TestClient):
    """Verify board creation with auto_setup_prestart=True generates prestart setup task."""
    res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/auto-prestart-org/repo-ps-auto.git",
            "auto_setup_precommit": False,
            "auto_setup_prestart": True,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert "prestart_setup_task_id" in data
    assert data["prestart_setup_task_id"] is not None


def test_board_openwiki_endpoints(api_client: TestClient):
    """Verify GET openwiki-status and POST setup-openwiki integration."""
    # Create board
    create_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={"git_url": "https://github.com/example/openwiki-demo.git"},
    )
    assert create_res.status_code == 200
    slug = create_res.json()["slug"]

    # Initial openwiki status check
    status_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/openwiki-status"
    )
    assert status_res.status_code == 200
    status_data = status_res.json()
    assert status_data["ok"] is True
    assert status_data["has_openwiki"] is False
    assert status_data["pending_task_id"] is None

    # Trigger setup via API
    setup_res = api_client.post(
        f"/api/plugins/zerofactory/boards/{slug}/setup-openwiki"
    )
    assert setup_res.status_code == 200
    setup_data = setup_res.json()
    assert setup_data["ok"] is True
    task_id = setup_data["task_id"]
    assert task_id is not None

    # Status check should now report pending setup task
    status_res2 = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/openwiki-status"
    )
    assert status_res2.status_code == 200
    status_data2 = status_res2.json()
    assert status_data2["pending_task_id"] == task_id


def test_board_status_endpoints_do_not_clone(api_client: TestClient, monkeypatch):
    """Read-only status endpoints must not spawn a git clone subprocess.

    The board is created first (board creation is the sanctioned clone point),
    then ZEROFACTORY_SKIP_GIT / ZEROFACTORY_AUTO_CLONE are cleared and a fake
    subprocess.run records every spawn: the status endpoints must not clone.
    """
    calls: list[list[str]] = []

    def fake_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(
            args=cmd, returncode=1, stdout=b"", stderr=b""
        )

    create_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/no-clone-org/no-clone-endpoints.git",
            "auto_setup_precommit": False,
        },
    )
    assert create_res.status_code == 200
    slug = create_res.json()["slug"]

    # With auto-clone enabled, the read-only status endpoints must stay read-only.
    monkeypatch.delenv("ZEROFACTORY_SKIP_GIT", raising=False)
    monkeypatch.delenv("ZEROFACTORY_AUTO_CLONE", raising=False)
    monkeypatch.setattr(subprocess, "run", fake_run)

    precommit_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/precommit-status"
    )
    assert precommit_res.status_code == 200
    precommit_data = precommit_res.json()
    assert precommit_data["ok"] is True
    assert precommit_data["has_precommit"] is False

    prestart_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/prestart-status"
    )
    assert prestart_res.status_code == 200
    prestart_data = prestart_res.json()
    assert prestart_data["ok"] is True
    assert prestart_data["has_prestart"] is False

    openwiki_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/openwiki-status"
    )
    assert openwiki_res.status_code == 200
    openwiki_data = openwiki_res.json()
    assert openwiki_data["ok"] is True
    assert openwiki_data["has_openwiki"] is False

    clones = [c for c in calls if len(c) >= 2 and c[1] == "clone"]
    assert not clones, f"status endpoints triggered git clone: {clones}"


def test_board_multi_repositories_and_architecture(api_client: TestClient):
    """Verify multi-repo management and architecture notes endpoints on boards."""
    # 1. Create a board with initial repositories and architecture
    arch_initial = """---
dependencies:
  api-gateway: [common-lib, order-service]
---
### Notes
Shared protobufs in common-lib.
"""
    res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/my-org/api-gateway.git",
            "description": "API Gateway service",
            "architecture": arch_initial,
            "repositories": [
                {
                    "repo_alias": "common-lib",
                    "git_url": "https://github.com/my-org/common-lib.git",
                    "target_branch": "main",
                },
                {
                    "repo_alias": "order-service",
                    "git_url": "https://github.com/my-org/order-service.git",
                    "target_branch": "main",
                },
            ],
        },
    )
    assert res.status_code == 200
    slug = res.json()["slug"]
    assert slug == "my-org-api-gateway"

    # 2. GET board and verify repositories and architecture
    board_res = api_client.get(f"/api/plugins/zerofactory/boards/{slug}")
    assert board_res.status_code == 200
    b = board_res.json()["board"]
    assert b["architecture"] == arch_initial.strip()
    aliases = {r["repo_alias"] for r in b["repositories"]}
    assert "api-gateway" in aliases
    assert "common-lib" in aliases
    assert "order-service" in aliases

    # 3. Add 4th repository via POST /repositories
    add_repo_res = api_client.post(
        f"/api/plugins/zerofactory/boards/{slug}/repositories",
        json={
            "repo_alias": "event-worker",
            "git_url": "https://github.com/my-org/event-worker.git",
            "target_branch": "main",
            "additional_reviewer_usernames": ["worker-lead"],
        },
    )
    assert add_repo_res.status_code == 200
    assert add_repo_res.json()["repository"]["repo_alias"] == "event-worker"

    # 4. List repositories
    list_repos_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/repositories"
    )
    assert list_repos_res.status_code == 200
    repo_aliases = [r["repo_alias"] for r in list_repos_res.json()["repositories"]]
    assert "event-worker" in repo_aliases
    assert len(repo_aliases) == 4

    # 5. Update repository
    put_repo_res = api_client.put(
        f"/api/plugins/zerofactory/boards/{slug}/repositories/event-worker",
        json={
            "target_branch": "develop",
            "additional_reviewer_usernames": ["worker-lead", "qa-eng"],
        },
    )
    assert put_repo_res.status_code == 200
    assert put_repo_res.json()["repository"]["target_branch"] == "develop"
    assert (
        "qa-eng" in put_repo_res.json()["repository"]["additional_reviewer_usernames"]
    )

    # 6. Update architecture via PUT /architecture
    new_arch = "### Updated Architecture\nAll services ready."
    arch_res = api_client.put(
        f"/api/plugins/zerofactory/boards/{slug}/architecture",
        json={"architecture": new_arch},
    )
    assert arch_res.status_code == 200
    assert arch_res.json()["architecture"] == new_arch

    get_arch_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/architecture"
    )
    assert get_arch_res.status_code == 200
    assert get_arch_res.json()["architecture"] == new_arch

    # 7. Delete repository
    del_repo_res = api_client.delete(
        f"/api/plugins/zerofactory/boards/{slug}/repositories/event-worker"
    )
    assert del_repo_res.status_code == 200

    list_after_del = api_client.get(
        f"/api/plugins/zerofactory/boards/{slug}/repositories"
    )
    aliases_after = [r["repo_alias"] for r in list_after_del.json()["repositories"]]
    assert "event-worker" not in aliases_after
    assert len(aliases_after) == 3


def test_test_clone_board_already_existing(
    api_client: TestClient, tmp_path, monkeypatch
):
    """When repo already exists locally, test-clone returns ok without calling git clone."""
    target_repo = tmp_path / "workspaces" / "my-board" / "repos" / "my-repo"
    target_repo.mkdir(parents=True)
    (target_repo / ".git").mkdir()

    monkeypatch.setattr(
        "paths.get_board_repos_dir", lambda b: tmp_path / "workspaces" / b / "repos"
    )
    monkeypatch.delenv("ZEROFACTORY_SKIP_GIT", raising=False)

    res = api_client.post(
        "/api/plugins/zerofactory/boards/test-clone",
        json={
            "git_url": "https://github.com/my-org/my-repo.git",
            "slug": "my-board",
            "repo_alias": "my-repo",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["cloned"] is True
    assert "Already cloned" in data["message"]


def test_test_clone_board_remote_failure(api_client: TestClient, tmp_path, monkeypatch):
    """When remote check fails (ls-remote error), test-clone returns 400 with exact error."""
    monkeypatch.setattr(
        "paths.get_board_repos_dir", lambda b: tmp_path / "workspaces" / b / "repos"
    )
    monkeypatch.delenv("ZEROFACTORY_SKIP_GIT", raising=False)

    class FakeLsRemoteFail:
        returncode = 128
        stdout = ""
        stderr = "fatal: Repository 'https://github.com/nonexistent/fake.git' not found"

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: FakeLsRemoteFail())

    res = api_client.post(
        "/api/plugins/zerofactory/boards/test-clone",
        json={
            "git_url": "https://github.com/nonexistent/fake.git",
            "slug": "test-slug",
        },
    )
    assert res.status_code == 400
    assert (
        "fatal: Repository 'https://github.com/nonexistent/fake.git' not found"
        in res.json()["detail"]
    )


def test_test_clone_board_clone_failure_cleaned_up(
    api_client: TestClient, tmp_path, monkeypatch
):
    """When git clone fails, corrupted dir is cleaned up and exact error is returned."""
    board_repos_dir = tmp_path / "workspaces" / "my-board" / "repos"
    monkeypatch.setattr(
        "paths.get_board_repos_dir", lambda b: tmp_path / "workspaces" / b / "repos"
    )
    monkeypatch.delenv("ZEROFACTORY_SKIP_GIT", raising=False)

    target_dir = board_repos_dir / "my-repo"

    def fake_subprocess_run(cmd, *args, **kwargs):
        if cmd[1] == "ls-remote":

            class LsRes:
                returncode = 0
                stdout = "hash\trefs/heads/main"
                stderr = ""

            return LsRes()
        if cmd[1] == "clone":
            # Simulate clone starting and creating partial folder before failing
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / "partial.tmp").write_text("broken")

            class CloneRes:
                returncode = 128
                stdout = ""
                stderr = "fatal: unable to access 'https://github.com/broken/repo.git/': Connection reset by peer"

            return CloneRes()
        raise NotImplementedError(cmd)

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)

    res = api_client.post(
        "/api/plugins/zerofactory/boards/test-clone",
        json={
            "git_url": "https://github.com/broken/repo.git",
            "slug": "my-board",
            "repo_alias": "my-repo",
        },
    )
    assert res.status_code == 500
    assert "fatal: unable to access" in res.json()["detail"]
    assert "Connection reset by peer" in res.json()["detail"]
    # Verify partial directory was wiped so retry won't fail with 'directory not empty'
    assert not target_dir.exists()


def test_test_clone_board_success(api_client: TestClient, tmp_path, monkeypatch):
    """When git clone succeeds, returns 200 with path."""
    board_repos_dir = tmp_path / "workspaces" / "my-board" / "repos"
    monkeypatch.setattr(
        "paths.get_board_repos_dir", lambda b: tmp_path / "workspaces" / b / "repos"
    )
    monkeypatch.delenv("ZEROFACTORY_SKIP_GIT", raising=False)

    target_dir = board_repos_dir / "my-repo"

    def fake_subprocess_run(cmd, *args, **kwargs):
        if cmd[1] == "ls-remote":

            class LsRes:
                returncode = 0
                stdout = "hash\trefs/heads/main"
                stderr = ""

            return LsRes()
        if cmd[1] == "clone":
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / ".git").mkdir()

            class CloneRes:
                returncode = 0
                stdout = ""
                stderr = "Cloning into..."

            return CloneRes()
        raise NotImplementedError(cmd)

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)

    res = api_client.post(
        "/api/plugins/zerofactory/boards/test-clone",
        json={
            "git_url": "https://github.com/success/repo.git",
            "slug": "my-board",
            "repo_alias": "my-repo",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["cloned"] is True
    assert "Successfully cloned repository" in data["message"]


def test_board_quality_mode_crud_and_validation(api_client: TestClient):
    """Verify board quality_mode creation default, explicit thorough, PATCH/PUT updates, null no-op, and invalid value rejection."""
    # 1. Invalid quality_mode rejected with 422
    bad_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/qm/invalid.git",
            "quality_mode": "fast",
        },
    )
    assert bad_res.status_code == 422

    # 2. Create with default (omitted)
    c1 = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={"git_url": "https://github.com/qm/default-repo.git"},
    )
    assert c1.status_code == 200
    assert c1.json()["quality_mode"] == "default"
    slug1 = c1.json()["slug"]

    # 3. Create with explicit thorough
    c2 = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/qm/thorough-repo.git",
            "quality_mode": "thorough",
        },
    )
    assert c2.status_code == 200
    assert c2.json()["quality_mode"] == "thorough"
    slug2 = c2.json()["slug"]

    # 4. GET /boards and GET /boards/{slug} return quality_mode
    list_res = api_client.get("/api/plugins/zerofactory/boards")
    by_slug = {b["slug"]: b for b in list_res.json()["boards"]}
    assert by_slug[slug1]["quality_mode"] == "default"
    assert by_slug[slug2]["quality_mode"] == "thorough"

    g2 = api_client.get(f"/api/plugins/zerofactory/boards/{slug2}")
    assert g2.status_code == 200
    assert g2.json()["board"]["quality_mode"] == "thorough"

    # 5. PATCH to thorough, then explicit null is a no-op
    p1 = api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug1}",
        json={"quality_mode": "thorough"},
    )
    assert p1.status_code == 200
    assert p1.json()["board"]["quality_mode"] == "thorough"

    p_null = api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug1}",
        json={"quality_mode": None, "description": "Updated"},
    )
    assert p_null.status_code == 200
    assert p_null.json()["board"]["quality_mode"] == "thorough"

    # 6. PUT back to default
    put_res = api_client.put(
        f"/api/plugins/zerofactory/boards/{slug1}",
        json={"quality_mode": "default"},
    )
    assert put_res.status_code == 200
    assert put_res.json()["board"]["quality_mode"] == "default"


def test_board_auto_egm_enabled_lifecycle_and_partial_patch(api_client: TestClient):
    """POST /boards persists auto_egm_enabled (default False), and partial PATCH preserves it when omitted."""
    c_default = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={"git_url": "https://github.com/aegm/default-off.git"},
    )
    assert c_default.status_code == 200
    assert c_default.json()["auto_egm_enabled"] is False
    slug_off = c_default.json()["slug"]

    c_on = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/aegm/enabled-on.git",
            "auto_egm_enabled": True,
        },
    )
    assert c_on.status_code == 200
    assert c_on.json()["auto_egm_enabled"] is True
    slug_on = c_on.json()["slug"]

    g_on = api_client.get(f"/api/plugins/zerofactory/boards/{slug_on}")
    assert g_on.status_code == 200
    assert g_on.json()["board"]["auto_egm_enabled"] is True

    # Partial PATCH updating only description must NOT reset auto_egm_enabled
    p_desc = api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug_on}",
        json={"description": "Updated goals"},
    )
    assert p_desc.status_code == 200
    assert p_desc.json()["board"]["auto_egm_enabled"] is True

    # Explicit toggle off persists
    p_off = api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug_on}",
        json={"auto_egm_enabled": False},
    )
    assert p_off.status_code == 200
    assert p_off.json()["board"]["auto_egm_enabled"] is False

    list_by_slug = {
        b["slug"]: b
        for b in api_client.get("/api/plugins/zerofactory/boards").json()["boards"]
    }
    assert list_by_slug[slug_off]["auto_egm_enabled"] is False
    assert list_by_slug[slug_on]["auto_egm_enabled"] is False


def test_board_skip_ci_commits_lifecycle_and_partial_patch(api_client: TestClient):
    """POST /boards persists skip_ci_commits (default False), and partial PATCH preserves it when omitted."""
    c_default = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={"git_url": "https://github.com/skipci/default-off.git"},
    )
    assert c_default.status_code == 200
    assert c_default.json()["skip_ci_commits"] is False
    slug_off = c_default.json()["slug"]

    c_on = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/skipci/enabled-on.git",
            "skip_ci_commits": True,
        },
    )
    assert c_on.status_code == 200
    assert c_on.json()["skip_ci_commits"] is True
    slug_on = c_on.json()["slug"]

    g_on = api_client.get(f"/api/plugins/zerofactory/boards/{slug_on}")
    assert g_on.status_code == 200
    assert g_on.json()["board"]["skip_ci_commits"] is True

    # Partial PATCH updating only description must NOT reset skip_ci_commits
    p_desc = api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug_on}",
        json={"description": "Updated goals"},
    )
    assert p_desc.status_code == 200
    assert p_desc.json()["board"]["skip_ci_commits"] is True

    # Explicit toggle off persists
    p_off = api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug_on}",
        json={"skip_ci_commits": False},
    )
    assert p_off.status_code == 200
    assert p_off.json()["board"]["skip_ci_commits"] is False

    list_by_slug = {
        b["slug"]: b
        for b in api_client.get("/api/plugins/zerofactory/boards").json()["boards"]
    }
    assert list_by_slug[slug_off]["skip_ci_commits"] is False
    assert list_by_slug[slug_on]["skip_ci_commits"] is False


def test_delete_board_kills_background_jobs_and_cleans_po_settings(
    api_client: TestClient, monkeypatch
):
    """DELETE /boards/{slug} calls kill_board_background_jobs and removes all per-board PO settings KV keys."""
    import sqlite3
    from unittest.mock import MagicMock
    import dispatcher
    from dashboard.db import get_db_path

    c_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "git_url": "https://github.com/org/cleanup-po.git",
            "slug": "cleanup-po",
        },
    )
    assert c_res.status_code == 200

    po_keys = [
        "cron_enabled_zero-factory-po-ideation-cleanup-po",
        "po_ideation_interval_hours_cleanup-po",
        "po_ideation_last_run_at_cleanup-po",
        "po_ideation_last_status_cleanup-po",
        "po_ideation_last_error_cleanup-po",
    ]
    with sqlite3.connect(str(get_db_path())) as conn:
        for k in po_keys:
            conn.execute(
                "INSERT OR REPLACE INTO settings VALUES (?, 'val', 1000)", (k,)
            )
        conn.commit()

    kill_mock = MagicMock(return_value=True)
    monkeypatch.setattr(dispatcher, "kill_board_background_jobs", kill_mock)

    del_res = api_client.delete("/api/plugins/zerofactory/boards/cleanup-po")
    assert del_res.status_code == 200
    kill_mock.assert_called_once_with("cleanup-po")

    with sqlite3.connect(str(get_db_path())) as conn:
        remaining = [
            r[0]
            for r in conn.execute(
                "SELECT key FROM settings WHERE key IN ({})".format(
                    ",".join("?" for _ in po_keys)
                ),
                po_keys,
            ).fetchall()
        ]
    assert remaining == []


def test_board_create_auto_clones_and_reports_clone_status(
    api_client: TestClient, tmp_path, monkeypatch
):
    """POST /boards auto-clones missing repos; GET /boards reports is_cloned/uncloned_repositories without cloning."""
    workspaces = tmp_path / "workspaces"
    monkeypatch.setenv("ZEROFACTORY_WORKSPACES_DIR", str(workspaces))
    monkeypatch.delenv("ZEROFACTORY_SKIP_GIT", raising=False)
    monkeypatch.delenv("ZEROFACTORY_SKIP_CLONE", raising=False)
    monkeypatch.delenv("ZEROFACTORY_AUTO_CLONE", raising=False)

    # Create a real local git repository to clone via file:// URL
    src_repo = tmp_path / "origin_demo"
    src_repo.mkdir()
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=src_repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"], cwd=src_repo, check=True
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=src_repo, check=True)
    (src_repo / "README.md").write_text("demo")
    subprocess.run(["git", "add", "."], cwd=src_repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=src_repo, check=True)

    # 1. Board creation auto-clones the repo cleanly
    ok_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "slug": "auto-cloned-board",
            "git_url": f"file://{src_repo}",
            "auto_setup_precommit": False,
        },
    )
    assert ok_res.status_code == 200
    ok_data = ok_res.json()
    assert ok_data["ok"] is True
    assert "clone_warnings" not in ok_data

    board_res = api_client.get("/api/plugins/zerofactory/boards/auto-cloned-board")
    assert board_res.status_code == 200
    board_obj = board_res.json()["board"]
    assert board_obj["uncloned_repositories"] == []
    assert board_obj["repositories"][0]["is_cloned"] is True
    assert board_obj["repositories"][0]["local_path"] is not None

    # 2. Failed auto-clone returns clone_warnings and marks repo uncloned in GET /boards
    bad_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "slug": "uncloned-board",
            "git_url": f"file://{tmp_path / 'missing-origin'}",
            "auto_setup_precommit": False,
        },
    )
    assert bad_res.status_code == 200
    bad_data = bad_res.json()
    assert bad_data["ok"] is True
    assert len(bad_data.get("clone_warnings") or []) == 1

    # GET /boards must remain strictly read-only (no git clone) and report uncloned status
    clone_calls: list[list[str]] = []
    real_run = subprocess.run

    def spy_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "clone":
            clone_calls.append(cmd)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy_run)
    list_res = api_client.get("/api/plugins/zerofactory/boards")
    assert list_res.status_code == 200
    assert not clone_calls
    boards_by_slug = {b["slug"]: b for b in list_res.json()["boards"]}
    uncloned_board = boards_by_slug["uncloned-board"]
    assert uncloned_board["repositories"][0]["is_cloned"] is False
    assert uncloned_board["repositories"][0]["local_path"] is None
    assert uncloned_board["uncloned_repositories"] == [
        uncloned_board["repositories"][0]["repo_alias"]
    ]
