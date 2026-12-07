"""Integration tests for Memories API endpoints (/api/plugins/zerofactory/memories)."""

from fastapi.testclient import TestClient


def test_memories_lifecycle(api_client: TestClient, default_board: str):
    """Verify creating, listing, updating, and deleting memories."""
    # 1. Create memory
    create_res = api_client.post(
        f"/api/plugins/zerofactory/boards/{default_board}/memories",
        json={
            "category": "gotcha",
            "content": "Always test SQLite timeout in multithreaded environments.",
            "tags": ["sqlite", "concurrency"],
        },
    )
    assert create_res.status_code == 200
    mem_data = create_res.json()["memory"]
    mem_id = mem_data["id"]
    assert mem_data["category"] == "gotcha"
    assert "Always test SQLite timeout" in mem_data["content"]

    # 2. List memories for board
    list_res = api_client.get(
        f"/api/plugins/zerofactory/boards/{default_board}/memories"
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

    # 4. Search memories via query param q
    search_res = api_client.get("/api/plugins/zerofactory/memories?q=timeout")
    assert search_res.status_code == 200
    assert any(m["id"] == mem_id for m in search_res.json()["memories"])

    # 5. Delete memory
    del_res = api_client.delete(f"/api/plugins/zerofactory/memories/{mem_id}")
    assert del_res.status_code == 200
    assert del_res.json()["ok"] is True

    # Check deleted
    list_after = api_client.get(
        f"/api/plugins/zerofactory/boards/{default_board}/memories"
    ).json()["memories"]
    assert not any(m["id"] == mem_id for m in list_after)


def test_memories_rejected_proposal_skips_and_deletes_mem0_vectors(
    api_client: TestClient, default_board: str, monkeypatch
):
    """POST with category=rejected_proposal skips Mem0 add; PUT recategorizing to rejected_proposal deletes Mem0 vector."""
    import dashboard.memory_service as ms

    added = []
    deleted = []

    class _FakeMem0:
        def add(self, content, **kwargs):
            added.append((content, kwargs))

        def delete(self, mem_id):
            deleted.append(mem_id)

    monkeypatch.setattr(ms, "get_mem0_client", lambda conn=None: _FakeMem0())

    # 1. Creating a rejected_proposal memory writes to SQLite only (no Mem0 add)
    r_rej = api_client.post(
        f"/api/plugins/zerofactory/boards/{default_board}/memories",
        json={
            "category": "rejected_proposal",
            "content": "Dismissed proposal: Native mobile app",
            "tags": ["proposal:native mobile app"],
        },
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["memory"]["category"] == "rejected_proposal"
    assert added == []

    # 2. Creating a normal memory adds to Mem0, and recategorizing it to rejected_proposal deletes from Mem0
    r_norm = api_client.post(
        f"/api/plugins/zerofactory/boards/{default_board}/memories",
        json={
            "category": "decision",
            "content": "Initial product note",
        },
    )
    assert r_norm.status_code == 200
    norm_id = r_norm.json()["memory"]["id"]
    assert len(added) == 1

    r_recat = api_client.put(
        f"/api/plugins/zerofactory/memories/{norm_id}",
        json={"category": "rejected_proposal"},
    )
    assert r_recat.status_code == 200
    assert r_recat.json()["memory"]["category"] == "rejected_proposal"
    assert norm_id in deleted
