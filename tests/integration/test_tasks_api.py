"""Integration tests for Task API endpoints (/api/plugins/zerofactory/tasks)."""

import json

from fastapi.testclient import TestClient


def test_task_lifecycle_crud(api_client: TestClient, default_board: str):
    """Verify task creation, details fetch, updating, moving, and listing."""
    # 1. Create task
    create_res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Build Integration Test Suite",
            "description": "Create modular pytest suites",
            "board_slug": default_board,
            "status": "triage",
            "priority": "P1",
            "assignee": "zf-builder",
        },
    )
    assert create_res.status_code == 200
    task_id = create_res.json()["id"]
    assert task_id.startswith("zf-")

    # 2. Get task
    get_res = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}")
    assert get_res.status_code == 200
    task = get_res.json()["task"]
    assert task["title"] == "Build Integration Test Suite"
    assert task["status"] == "triage"
    assert task["priority"] == "P1"

    # 3. Move task
    move_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "todo", "actor": "user"},
    )
    assert move_res.status_code == 200
    assert move_res.json()["status"] == "todo"

    # 4. Update task
    update_res = api_client.patch(
        f"/api/plugins/zerofactory/tasks/{task_id}",
        json={"title": "Build Integration Test Suite (Updated)", "priority": "P0"},
    )
    assert update_res.status_code == 200
    assert update_res.json()["ok"] is True

    # 5. Add comment
    comment_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/comments",
        json={"author": "zf-reviewer", "body": "Looking good so far!"},
    )
    assert comment_res.status_code == 200

    # 6. Verify comments & activities in details
    task_updated = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()[
        "task"
    ]
    assert task_updated["title"] == "Build Integration Test Suite (Updated)"
    assert task_updated["priority"] == "P0"
    assert len(task_updated["comments"]) == 1
    assert task_updated["comments"][0]["body"] == "Looking good so far!"
    assert len(task_updated["activity"]) >= 2

    # 7. List tasks with filter
    list_res = api_client.get("/api/plugins/zerofactory/tasks?status=todo&priority=P0")
    assert list_res.status_code == 200
    filtered_tasks = list_res.json()["tasks"]
    assert any(t["id"] == task_id for t in filtered_tasks)


def test_task_dependencies(api_client: TestClient, default_board: str):
    """Verify linking and unlinking task dependencies with repo_alias and link_type."""
    t1_id = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Parent Task",
            "board_slug": default_board,
            "repo_alias": "common-lib",
        },
    ).json()["id"]
    t2_id = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Child Task",
            "board_slug": default_board,
            "repo_alias": "order-service",
        },
    ).json()["id"]

    # Verify repo_alias was set
    t1_data = api_client.get(f"/api/plugins/zerofactory/tasks/{t1_id}").json()["task"]
    assert t1_data["repo_alias"] == "common-lib"

    # Link t1 as blocking parent of t2
    link_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{t2_id}/dependencies",
        json={"parent_id": t1_id, "link_type": "blocks"},
    )
    assert link_res.status_code == 200
    assert link_res.json()["ok"] is True
    assert link_res.json()["link_type"] == "blocks"

    # Check child task shows parent dependency with link_type and repo_alias
    child_details = api_client.get(f"/api/plugins/zerofactory/tasks/{t2_id}").json()[
        "task"
    ]
    matching_parent = next(
        (p for p in child_details.get("parents", []) if p["id"] == t1_id), None
    )
    assert matching_parent is not None
    assert matching_parent["link_type"] == "blocks"
    assert matching_parent["repo_alias"] == "common-lib"

    # Test peer link relates_to
    t3_id = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Peer Task",
            "board_slug": default_board,
            "repo_alias": "api-gateway",
        },
    ).json()["id"]
    peer_link_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{t3_id}/dependencies",
        json={"parent_id": t2_id, "link_type": "relates_to"},
    )
    assert peer_link_res.status_code == 200
    assert peer_link_res.json()["link_type"] == "relates_to"

    # Delete link
    del_res = api_client.delete(
        f"/api/plugins/zerofactory/tasks/{t2_id}/dependencies/{t1_id}"
    )
    assert del_res.status_code == 200
    assert del_res.json()["ok"] is True

    # Check child task no longer has parent
    child_after = api_client.get(f"/api/plugins/zerofactory/tasks/{t2_id}").json()[
        "task"
    ]
    assert not any(parent["id"] == t1_id for parent in child_after.get("parents", []))


def test_task_grill_with_docs_triage_and_interview_reply(
    api_client: TestClient, default_board: str
):
    """Verify Grill-with-Docs triage dispatch and human interview reply workflow."""
    # 1. Create a task in blocked awaiting input
    create_res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Add Database Sharding",
            "description": "Partition tenant database across nodes",
            "board_slug": default_board,
            "status": "blocked",
            "assignee": "zf-builder",
        },
    )
    assert create_res.status_code == 200
    task_id = create_res.json()["id"]

    # 2. Trigger Grill-with-Docs triage dispatch
    triage_res = api_client.post(f"/api/plugins/zerofactory/tasks/{task_id}/triage")
    assert triage_res.status_code == 200
    assert triage_res.json()["status"] == "triage"
    assert triage_res.json()["assignee"] == "zf-orchestrator"

    # Verify task state in database
    task_details = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()[
        "task"
    ]
    assert task_details["status"] == "triage"
    assert task_details["assignee"] == "zf-orchestrator"

    # 3. Simulate zf-orchestrator posting a Grill-with-Docs question
    question_body = (
        "### 🎯 Grill-with-Docs: Decision Required\n"
        "**Question:** Which partitioning key should be used for sharding?\n"
        "- [ ] **Option A:** Tenant ID hash (even distribution)\n"
        "- [ ] **Option B:** Geographic Region (latency optimized)\n"
        "**Documentation Context:** openwiki/architecture.md recommends tenant isolation."
    )
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/comments",
        json={"author": "zf-orchestrator", "body": question_body},
    )

    # 4. Human replies via interactive interview endpoint
    reply_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/interview-reply",
        json={
            "selection": "Option A: Tenant ID hash (even distribution)",
            "notes": "Ensure consistent hashing is used with 128 virtual nodes.",
            "advance": False,
        },
    )
    assert reply_res.status_code == 200
    assert reply_res.json()["ok"] is True
    assert reply_res.json()["status"] == "triage"

    # 5. Verify the comment and metadata were recorded
    task_after = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()[
        "task"
    ]
    comments = task_after.get("comments", [])
    assert any("[Grill-with-Docs Human Response]" in c["body"] for c in comments)
    assert any("Option A" in c["body"] for c in comments)
    assert any("consistent hashing" in c["body"] for c in comments)


def test_move_done_semantics_human_terminal_vs_agent_awaiting_pr(
    api_client: TestClient, default_board: str
):
    """A human move to 'done' is terminal (task is never re-dispatched), while an
    agent (zf-builder) move to 'done' flags the task for dispatcher PR packaging."""

    def _metadata(task_id: str) -> dict:
        task = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()[
            "task"
        ]
        meta = task.get("metadata") or {}
        if isinstance(meta, str):
            meta = json.loads(meta or "{}")
        return meta

    task_id = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Done Semantics Task",
            "board_slug": default_board,
            "status": "todo",
            "assignee": "zf-builder",
        },
    ).json()["id"]

    # Human closes the task -> terminal: no awaiting_pr flag set
    res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "done", "actor": "user"},
    )
    assert res.status_code == 200
    assert _metadata(task_id).get("awaiting_pr") is None

    # Revive, then let the builder report completion -> PR packaging may proceed
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "todo", "actor": "user"},
    )
    assert _metadata(task_id).get("awaiting_pr") is None

    api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "done", "actor": "zf-builder"},
    )
    assert _metadata(task_id).get("awaiting_pr") is True

    # Reviving clears the flag again so the task dispatches normally
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "todo", "actor": "zf-builder"},
    )
    assert _metadata(task_id).get("awaiting_pr") is None

    # A human close with an open PR additionally marks it for archival
    # (dispatcher closes the PR and deletes the remote branch)
    api_client.patch(
        f"/api/plugins/zerofactory/tasks/{task_id}",
        json={"pr_url": "https://github.com/example/repo/pull/42"},
    )
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "done", "actor": "user"},
    )
    meta = _metadata(task_id)
    assert meta.get("close_pr") is True
    assert meta.get("awaiting_pr") is None

    # Reviving the task drops the archival marker as well
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "todo", "actor": "user"},
    )
    assert _metadata(task_id).get("close_pr") is None


def test_blocked_assigns_human_except_changes_requested(
    api_client: TestClient, default_board: str
):
    """'blocked' parks the task on the human queue (assignee=human); the sole
    exception is 'changes-requested', which is builder-bound feedback."""

    def _assignee(task_id: str) -> str:
        return api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()[
            "task"
        ]["assignee"]

    def _new_task(title: str) -> str:
        return api_client.post(
            "/api/plugins/zerofactory/tasks",
            json={
                "title": title,
                "board_slug": default_board,
                "status": "todo",
                "assignee": "zf-builder",
            },
        ).json()["id"]

    # 1. Reviewer verdict prose (classifies as human-gate) -> human queue
    t1 = _new_task("Approved Merge Gate")
    res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{t1}/move",
        json={
            "status": "blocked",
            "actor": "zf-reviewer",
            "reason": "Human Review & Merge",
        },
    )
    assert res.status_code == 200
    assert _assignee(t1) == "human"

    # 2. Canonical 'approved' code -> human queue
    t2 = _new_task("Approved Canonical Code")
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{t2}/move",
        json={"status": "blocked", "actor": "zf-reviewer", "reason": "approved"},
    )
    assert _assignee(t2) == "human"

    # 3. 'changes-requested' is builder-bound feedback -> assignee unchanged
    t3 = _new_task("Changes Requested Feedback")
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{t3}/move",
        json={
            "status": "blocked",
            "actor": "zf-reviewer",
            "reason": "changes-requested",
        },
    )
    assert _assignee(t3) == "zf-builder"


def test_unknown_status_rejected(api_client: TestClient, default_board: str):
    """Unknown status values are rejected by the move endpoint."""
    task_id = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Status validation",
            "board_slug": default_board,
            "status": "todo",
        },
    ).json()["id"]

    res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "bogus-status", "actor": "user"},
    )
    # Rejected by model validation (422) or status validation (400)
    assert res.status_code in (400, 422)


def test_patch_cannot_change_status(api_client: TestClient, default_board: str):
    """Status is a lifecycle transition owned by /move — PATCH must reject it."""
    task_id = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Patch status guard",
            "board_slug": default_board,
            "status": "todo",
        },
    ).json()["id"]

    res = api_client.patch(
        f"/api/plugins/zerofactory/tasks/{task_id}",
        json={"status": "running"},
    )
    assert res.status_code == 400
    assert (
        api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()["task"][
            "status"
        ]
        == "todo"
    )


def test_stale_agent_completion_cannot_clobber_parked_state(
    api_client: TestClient, default_board: str
):
    """Regression (zf-hdz-4dc03cee): a zombie builder's `move done` flipped an
    approved-for-merge task back to running and wiped its blocked_reason.

    'done' is strictly terminal and 'blocked' is a human/reviewer gate — stale
    worker completions must be ignored for both, except the builder-bound
    'changes-requested' park where finishing the fix is the desired outcome.
    """
    task_id = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Stale completion guard",
            "board_slug": default_board,
            "status": "todo",
            "assignee": "zf-builder",
        },
    ).json()["id"]

    # Parked states: approved / human-gate / stuck must all reject the zombie.
    for parked_reason in ("approved", "human-gate", "stuck"):
        park_res = api_client.post(
            f"/api/plugins/zerofactory/tasks/{task_id}/move",
            json={"status": "blocked", "actor": "zf-reviewer", "reason": parked_reason},
        )
        assert park_res.status_code == 200

        stale_res = api_client.post(
            f"/api/plugins/zerofactory/tasks/{task_id}/move",
            json={"status": "done", "actor": "zf-builder"},
        )
        assert stale_res.status_code == 200
        assert stale_res.json()["ignored"] is True
        assert stale_res.json()["status"] == "blocked"

        # State unchanged: still blocked, and the block reason survives.
        check = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()[
            "task"
        ]
        assert check["status"] == "blocked"
        assert check["metadata"]["blocked_reason_type"] == parked_reason

    # Builder-bound exception: 'changes-requested' accepts the fix's completion.
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={
            "status": "blocked",
            "actor": "zf-reviewer",
            "reason": "changes-requested",
        },
    )
    fix_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "done", "actor": "zf-builder"},
    )
    assert fix_res.status_code == 200
    assert "ignored" not in fix_res.json()
    assert fix_res.json()["status"] == "running"

    # Terminal 'done' is also protected: a late completion cannot resurrect it.
    api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "done", "actor": "user"},
    )
    late_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "done", "actor": "zf-builder"},
    )
    assert late_res.status_code == 200
    assert late_res.json()["ignored"] is True
    assert (
        api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()["task"][
            "status"
        ]
        == "done"
    )


def test_triage_task_split_multi_repo(api_client: TestClient):
    """Verify decomposing a multi-repo triage task into separate todo tasks per repo."""
    # 1. Create a multi-repo board with frontend and backend
    board_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "slug": "split-test-board",
            "description": "Multi-repo Split Board",
            "repositories": [
                {
                    "repo_alias": "frontend",
                    "git_url": "https://github.com/org/front.git",
                },
                {"repo_alias": "backend", "git_url": "https://github.com/org/back.git"},
            ],
        },
    )
    assert board_res.status_code == 200
    board_slug = board_res.json()["slug"]

    # 2. Create a triage task targeting both repositories
    task_res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "[Triage] [Bug] Session token serialization mismatch",
            "description": "Token signature mismatch across gateway and service",
            "board_slug": board_slug,
            "status": "triage",
            "priority": "P0",
            "target_repos": ["frontend", "backend"],
        },
    )
    assert task_res.status_code == 200
    parent_id = task_res.json()["id"]

    # Verify task details expose target_repos
    detail_res = api_client.get(f"/api/plugins/zerofactory/tasks/{parent_id}")
    assert detail_res.status_code == 200
    parent_task = detail_res.json()["task"]
    assert parent_task["status"] == "triage"
    assert parent_task.get("target_repos") == ["frontend", "backend"]

    # 3. Call split endpoint
    split_res = api_client.post(f"/api/plugins/zerofactory/tasks/{parent_id}/split")
    assert split_res.status_code == 200
    split_data = split_res.json()
    assert split_data["ok"] is True
    assert split_data["parent_task_id"] == parent_id
    created = split_data["created_tasks"]
    assert len(created) == 2

    front_task = next(c for c in created if c["repo_alias"] == "frontend")
    back_task = next(c for c in created if c["repo_alias"] == "backend")
    assert front_task["status"] == "todo"
    assert front_task["assignee"] == "zf-builder"
    assert back_task["status"] == "todo"
    assert back_task["assignee"] == "zf-builder"

    # 4. Verify parent task moved to done and has task_links and summary comments
    parent_after = api_client.get(f"/api/plugins/zerofactory/tasks/{parent_id}").json()[
        "task"
    ]
    assert parent_after["status"] == "done"
    assert parent_after["assignee"] == "zf-orchestrator"
    children = parent_after.get("children", [])
    assert len(children) == 2
    assert all(c["link_type"] == "relates_to" for c in children)
    comments = parent_after.get("comments", [])
    assert any("Triage Decomposition Complete" in c["body"] for c in comments)


def test_move_task_preserves_title_without_mutating(
    api_client: TestClient, default_board: str
):
    """Moving a task from triage to todo/running preserves the title intact as-is."""
    raw_title = "[Triage] [Bug] Invalid name in npm comman in readme.md"
    create_res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": raw_title,
            "board_slug": default_board,
            "status": "triage",
            "assignee": "zf-orchestrator",
        },
    )
    assert create_res.status_code == 200
    task_id = create_res.json()["id"]

    # Orchestrator promotes single-repo task to todo
    move_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={
            "status": "todo",
            "assignee": "zf-builder",
            "actor": "zf-orchestrator",
        },
    )
    assert move_res.status_code == 200

    task = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()["task"]
    assert task["status"] == "todo"
    assert task["assignee"] == "zf-builder"
    assert task["title"] == raw_title


def test_4_column_move_human_and_stage_derivation(
    api_client: TestClient, default_board: str
):
    """Verify 4-column UI drop ('human' / 'todo'), stage derivation, and assignee auto-normalization."""
    create_res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Stage Derivation Test",
            "board_slug": default_board,
            "status": "triage",
        },
    )
    assert create_res.status_code == 200
    task_id = create_res.json()["id"]

    t0 = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()["task"]
    assert t0["assignee"] == "human"
    assert t0["stage"] == "triage"
    assert t0["ui_column"] == "human"

    # Move from triage(human) -> todo without assignee auto-assigns zf-builder
    m1 = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "todo", "actor": "user"},
    )
    assert m1.status_code == 200
    t1 = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()["task"]
    assert t1["status"] == "todo"
    assert t1["assignee"] == "zf-builder"
    assert t1["stage"] == "building"
    assert t1["ui_column"] == "todo"

    # Drop onto 'human' column from todo maps to blocked(human)
    m2 = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "human", "actor": "user"},
    )
    assert m2.status_code == 200
    t2 = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()["task"]
    assert t2["status"] == "blocked"
    assert t2["assignee"] == "human"
    assert t2["stage"] == "blocked"
    assert t2["ui_column"] == "human"

    # Drop from blocked(human) back onto 'todo' auto-assigns zf-builder
    m3 = api_client.post(
        f"/api/plugins/zerofactory/tasks/{task_id}/move",
        json={"status": "todo", "actor": "user"},
    )
    assert m3.status_code == 200
    t3 = api_client.get(f"/api/plugins/zerofactory/tasks/{task_id}").json()["task"]
    assert t3["status"] == "todo"
    assert t3["assignee"] == "zf-builder"
    assert t3["stage"] == "building"
    assert t3["ui_column"] == "todo"


def test_auto_egm_triage_spec_timestamp_recover_guard_and_split_strip(
    api_client: TestClient,
):
    """Verify triage auto-egm validation, specification_updated_at stamp, agent recover guard, and split_task metadata stripping."""
    b_res = api_client.post(
        "/api/plugins/zerofactory/boards",
        json={
            "slug": "aegm-int-board",
            "repositories": [
                {"repo_alias": "api", "git_url": "https://github.com/org/api.git"},
                {"repo_alias": "web", "git_url": "https://github.com/org/web.git"},
            ],
        },
    )
    assert b_res.status_code == 200

    c_res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Cross-repo Auto EGM feature",
            "board_slug": "aegm-int-board",
            "status": "triage",
            "target_repos": ["api", "web"],
        },
    )
    assert c_res.status_code == 200
    tid = c_res.json()["id"]

    # Invalid triage mode returns 400
    bad_triage = api_client.post(
        f"/api/plugins/zerofactory/tasks/{tid}/triage",
        json={"mode": "bogus"},
    )
    assert bad_triage.status_code == 400

    # Valid auto-egm normalizes to auto_egm
    ok_triage = api_client.post(
        f"/api/plugins/zerofactory/tasks/{tid}/triage",
        json={"mode": "auto-egm"},
    )
    assert ok_triage.status_code == 200
    assert ok_triage.json()["mode"] == "auto_egm"

    # PATCH specification records specification_updated_at
    u_res = api_client.patch(
        f"/api/plugins/zerofactory/tasks/{tid}",
        json={"specification": "## Assumptions & Reversible Defaults\n- API first"},
    )
    assert u_res.status_code == 200
    t_after_spec = api_client.get(f"/api/plugins/zerofactory/tasks/{tid}").json()[
        "task"
    ]
    assert int(t_after_spec["metadata"].get("specification_updated_at") or 0) > 0

    # Agent recover_task on unapproved EGM task is rejected with 400
    rec_agent = api_client.post(
        f"/api/plugins/zerofactory/tasks/{tid}/recover",
        json={"actor": "zf-orchestrator", "guidance": "Try building"},
    )
    assert rec_agent.status_code == 400

    # Split task strips egm, auto_egm, triage_phase, goldfish_audit from children
    s_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{tid}/split",
        json={"repos": ["api", "web"], "actor": "user"},
    )
    assert s_res.status_code == 200
    children = s_res.json()["created_tasks"]
    assert len(children) == 2
    for ch in children:
        ch_detail = api_client.get(f"/api/plugins/zerofactory/tasks/{ch['id']}").json()[
            "task"
        ]
        ch_meta = ch_detail["metadata"]
        for stripped in ("egm", "auto_egm", "triage_phase", "goldfish_audit"):
            assert stripped not in ch_meta


def test_po_ideation_create_cap_dedup_dismiss_and_delete_semantics(
    api_client: TestClient, default_board: str, tmp_path, monkeypatch
):
    """PO ideation creation clamps P3/triage/human, caps at 1 pending (409), deduplicates dismissed titles (409), and dismiss/delete handle rejected_proposal correctly."""
    # 1. PO proposal clamps creation-time priority to P3, status=triage, assignee=human (reprioritizable later)
    r1 = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Add Bulk CSV Export",
            "description": "Export filtered board items as CSV.",
            "board_slug": default_board,
            "priority": "P0",
            "status": "todo",
            "assignee": "zf-builder",
            "metadata": {"source": "po_ideation"},
        },
    )
    assert r1.status_code == 200
    po1_id = r1.json()["id"]
    po1 = api_client.get(f"/api/plugins/zerofactory/tasks/{po1_id}").json()["task"]
    assert po1["priority"] == "P3"
    assert po1["status"] == "triage"
    assert po1["assignee"] == "human"
    assert po1["metadata"]["source"] == "po_ideation"

    # Human can reprioritize PO proposal later
    reprio = api_client.patch(
        f"/api/plugins/zerofactory/tasks/{po1_id}", json={"priority": "P1"}
    )
    assert reprio.status_code == 200
    assert (
        api_client.get(f"/api/plugins/zerofactory/tasks/{po1_id}").json()["task"][
            "priority"
        ]
        == "P1"
    )

    # 2. Second unapproved PO proposal on same board returns 409 Conflict
    r_cap = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Second PO Idea While Pending",
            "board_slug": default_board,
            "metadata": {"source": "po_ideation"},
        },
    )
    assert r_cap.status_code == 409

    # 3. Dismissing PO proposal records rejected_proposal memory and deletes task
    d_res = api_client.post(
        f"/api/plugins/zerofactory/tasks/{po1_id}/dismiss",
        json={"reason": "Not needed this quarter", "actor": "user"},
    )
    assert d_res.status_code == 200
    d_body = d_res.json()
    assert d_body["ok"] is True
    assert d_body["dismissed"] == po1_id
    assert d_body["memory_id"]
    assert api_client.get(f"/api/plugins/zerofactory/tasks/{po1_id}").status_code == 404

    mems = api_client.get(
        f"/api/plugins/zerofactory/boards/{default_board}/memories?category=rejected_proposal"
    ).json()["memories"]
    assert any(m["id"] == d_body["memory_id"] for m in mems)

    # 4. Re-proposing same normalized title returns 409 Conflict
    r_dup = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "  add bulk csv export  ",
            "board_slug": default_board,
            "metadata": {"source": "po_ideation"},
        },
    )
    assert r_dup.status_code == 409

    # 5. DELETE on an unapproved PO proposal records rejected_proposal with deleted_by_user
    r2 = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Add Webhook Retries",
            "board_slug": default_board,
            "metadata": {"source": "po_ideation"},
        },
    )
    assert r2.status_code == 200
    po2_id = r2.json()["id"]
    del_po = api_client.delete(f"/api/plugins/zerofactory/tasks/{po2_id}")
    assert del_po.status_code == 200
    mems2 = api_client.get(
        f"/api/plugins/zerofactory/boards/{default_board}/memories?category=rejected_proposal"
    ).json()["memories"]
    assert any(
        "proposal:add webhook retries" in (m.get("tags") or [])
        and "deleted_by_user" in m.get("content", "")
        for m in mems2
    )

    # 6. Post-approval PO task: dismiss returns 400, and DELETE does NOT record rejected_proposal
    r3 = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Approved Feature Proposal",
            "board_slug": default_board,
            "metadata": {"source": "po_ideation"},
        },
    )
    assert r3.status_code == 200
    po3_id = r3.json()["id"]
    # Save spec & approve -> promotes to todo with approved_at
    assert (
        api_client.patch(
            f"/api/plugins/zerofactory/tasks/{po3_id}",
            json={"specification": "## Plan\nShip it."},
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/plugins/zerofactory/tasks/{po3_id}/approve",
            json={"actor": "user"},
        ).status_code
        == 200
    )

    # Dismissing post-approval task fails with 400
    bad_dismiss = api_client.post(
        f"/api/plugins/zerofactory/tasks/{po3_id}/dismiss",
        json={"reason": "Too late"},
    )
    assert bad_dismiss.status_code == 400

    # Deleting post-approval task succeeds without creating a rejected_proposal memory
    assert (
        api_client.delete(f"/api/plugins/zerofactory/tasks/{po3_id}").status_code == 200
    )
    mems3 = api_client.get(
        f"/api/plugins/zerofactory/boards/{default_board}/memories?category=rejected_proposal"
    ).json()["memories"]
    assert not any(
        "proposal:approved feature proposal" in (m.get("tags") or []) for m in mems3
    )

    # 7. Dismiss cleans up existing worktree when ZEROFACTORY_SKIP_GIT is unset
    from unittest.mock import MagicMock
    import dispatcher

    ws_dir = tmp_path / "wt-clean"
    ws_dir.mkdir()
    r4 = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Cleanup Worktree Proposal",
            "board_slug": default_board,
            "status": "triage",
            "assignee": "human",
            "workspace_path": str(ws_dir),
            "branch_name": "task/zf-cleanup",
        },
    )
    assert r4.status_code == 200
    t4_id = r4.json()["id"]
    rm_wt = MagicMock()
    monkeypatch.delenv("ZEROFACTORY_SKIP_GIT", raising=False)
    monkeypatch.setattr(dispatcher, "resolve_task_repo_path", lambda *a, **kw: tmp_path)
    monkeypatch.setattr(dispatcher, "_remove_worktree", rm_wt)
    monkeypatch.setattr(
        "subprocess.run", lambda *a, **kw: MagicMock(returncode=0, stdout="", stderr="")
    )
    d4 = api_client.post(
        f"/api/plugins/zerofactory/tasks/{t4_id}/dismiss", json={"reason": ""}
    )
    assert d4.status_code == 200
    rm_wt.assert_called_once()
