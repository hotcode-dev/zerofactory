"""Integration tests for Memories API endpoints (/api/plugins/zerofactory/memories)."""

from fastapi.testclient import TestClient


def test_memories_lifecycle(api_client: TestClient, default_board: str):
    """Verify creating, listing, updating, superseding, and deleting memories."""
    # 1. Create memory with role_scope and scope_paths
    create_res = api_client.post(
        f"/api/plugins/zerofactory/boards/{default_board}/memories",
        json={
            "category": "gotcha",
            "content": "Always test SQLite timeout in multithreaded environments.",
            "tags": ["sqlite", "concurrency"],
            "role_scope": "zf-builder",
            "scope_paths": ["dispatcher/reaper.py"],
        },
    )
    assert create_res.status_code == 200
    mem_data = create_res.json()["memory"]
    mem_id = mem_data["id"]
    assert mem_data["category"] == "gotcha"
    assert mem_data["status"] == "active"
    assert mem_data["role_scope"] == "zf-builder"
    assert mem_data["scope_paths"] == ["dispatcher/reaper.py"]

    # 2. List memories for board
    list_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{default_board}/memories?status=active&role_scope=zf-builder"
    )
    assert list_res.status_code == 200
    memories = list_res.json()["memories"]
    assert any(m["id"] == mem_id for m in memories)

    # 3. Update memory
    update_res = api_client.put(
        f"/api/plugins/zerofactory/memories/{mem_id}",
        json={
            "content": "Always set timeout >= 15.0 on SQLite connections.",
            "category": "convention",
        },
    )
    assert update_res.status_code == 200
    updated = update_res.json()["memory"]
    assert updated["category"] == "convention"
    assert "Always set timeout >= 15.0" in updated["content"]

    # 4. Supersede memory via POST --supersedes
    sup_res = api_client.post(
        f"/api/plugins/zerofactory/boards/{default_board}/memories",
        json={
            "category": "convention",
            "content": "Use busy_timeout=15000 on SQLite connections.",
            "supersedes": mem_id,
        },
    )
    assert sup_res.status_code == 200
    new_id = sup_res.json()["memory"]["id"]

    superseded_list = api_client.get(
        f"/api/plugins/zerofactory/boards/{default_board}/memories?status=superseded"
    ).json()["memories"]
    assert any(
        m["id"] == mem_id and m["superseded_by"] == new_id for m in superseded_list
    )

    # 5. Search memories via query param q
    search_res = api_client.get("/api/plugins/zerofactory/memories?q=busy_timeout")
    assert search_res.status_code == 200
    assert any(m["id"] == new_id for m in search_res.json()["memories"])

    # 6. Delete memories
    for mid in (mem_id, new_id):
        del_res = api_client.delete(f"/api/plugins/zerofactory/memories/{mid}")
        assert del_res.status_code == 200
        assert del_res.json()["ok"] is True


def test_memories_reflect_and_staleness_routes(
    api_client: TestClient, default_board: str
):
    """Verify /memories/check-staleness and /memories/reflect endpoints run cleanly without Mem0."""
    # Seed a junk fragment + exact duplicate
    r1 = api_client.post(
        f"/api/plugins/zerofactory/boards/{default_board}/memories",
        json={"category": "gotcha", "content": "HeuristicRule, arg: string) =>"},
    )
    assert r1.status_code == 200

    r_stale = api_client.post(
        f"/api/plugins/zerofactory/boards/{default_board}/memories/check-staleness"
    )
    assert r_stale.status_code == 200
    assert r_stale.json()["ok"] is True

    r_ref = api_client.post(
        f"/api/plugins/zerofactory/boards/{default_board}/memories/reflect",
        json={"use_llm": False, "dry_run": False},
    )
    assert r_ref.status_code == 200
    body = r_ref.json()
    assert body["ok"] is True
    assert body["total_applied"] >= 1
