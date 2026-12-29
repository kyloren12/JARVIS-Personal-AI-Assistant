"""Local-first chat, memory, reminders, search, approvals, workflows, and emergency stop."""

from __future__ import annotations

import time
from pathlib import Path


def _chat(client, message: str, **extra):
    response = client.post("/api/chat", json={"message": message, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_health_and_bootstrap(client) -> None:
    health = client.get("/api/health").json()
    assert health["ok"] is True
    boot = client.get("/api/bootstrap").json()
    for key in ("settings", "providers", "vision", "capabilities", "notifications", "workflows"):
        assert key in boot
    assert boot["settings"]["remote"]["enabled"] is False
    assert boot["settings"]["ai"]["gemini"]["has_api_key"] is False


def test_local_chat_time_math_and_memory(client) -> None:
    reply = _chat(client, "What time is it?")
    assert reply["route"] == "local"
    assert reply["provider"] is None
    assert reply["reply"].startswith("It is ")

    reply = _chat(client, "What is 18 * 7 + 4?")
    assert reply["route"] == "local"
    assert "130" in reply["reply"]

    saved = _chat(client, "Remember that my favorite editor is VS Code.")
    assert saved["route"] == "local"
    recalled = _chat(client, "What do you remember about my editor?")
    assert "VS Code" in recalled["reply"]

    general = _chat(client, "Explain the philosophical implications of quantum entanglement.")
    assert general["meta"].get("ai_unavailable") is True
    assert "No AI provider is available" in general["reply"]
    # The generic prefix must not be repeated twice in the same reply.
    assert general["reply"].count("No AI provider is available") == 1


def test_vision_query_with_camera_off(client) -> None:
    reply = _chat(client, "What is moving?")
    assert reply["route"] in {"local", "vision"}
    assert "camera is off" in reply["reply"].lower()


def test_reminder_fires_notification(client) -> None:
    reply = _chat(client, "Remind me in 2 seconds to water the test plants.")
    assert "remind" in reply["reply"].lower()
    assert "2 seconds" in reply["reply"], reply["reply"]
    reminder_id = reply["meta"]["reminder_id"]

    found = False
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        items = client.get("/api/notifications?limit=50").json()["items"]
        if any(n["category"] == "reminder" and "water the test plants" in n["message"].lower() for n in items):
            found = True
            break
        time.sleep(0.25)
    assert found, "Reminder notification did not arrive"
    updated = client.put(f"/api/reminders/{reminder_id}", json={"completed": True})
    assert updated.status_code == 200


def test_web_search_results_without_ai_summary(client, ctx, monkeypatch) -> None:
    async def fake_search(query: str, limit: int = 5):
        return {
            "query": query,
            "provider": "bing",
            "results": [
                {"title": "Python 3.12 release notes", "url": "https://docs.python.org/3.12/whatsnew/3.12.html", "snippet": "What is new in Python 3.12."},
                {"title": "Python downloads", "url": "https://www.python.org/downloads/", "snippet": "Download Python."},
            ][:limit],
        }

    monkeypatch.setattr(ctx.search, "search", fake_search)
    reply = _chat(client, "Search the web for Python 3.12 release notes and summarize")
    assert reply["route"] == "search"
    assert reply["meta"]["search_provider"] == "bing"
    assert "Python 3.12 release notes" in reply["reply"]
    assert "docs.python.org" in reply["reply"]
    # Search results are returned even when no AI provider can summarize them.
    assert reply["meta"].get("notice")


def test_type_text_approval_reject_and_emergency_stop(client) -> None:
    reply = _chat(client, "type hello from the test suite")
    assert reply["meta"]["status"] == "waiting_approval"
    approval_id = reply["meta"]["approval_id"]
    task_id = reply["meta"]["task_id"]

    rejected = client.post(f"/api/approvals/{approval_id}/reject")
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    tasks = {t["id"]: t for t in client.get("/api/tasks?limit=100").json()["items"]}
    assert tasks[task_id]["status"] == "cancelled"

    second = _chat(client, "type another emergency stop test")
    assert second["meta"]["status"] == "waiting_approval"
    stopped = client.post("/api/automation/stop")
    assert stopped.status_code == 200
    assert stopped.json()["emergency_stop"] is True
    assert client.get("/api/approvals?status=pending").json()["items"] == []
    tasks = {t["id"]: t for t in client.get("/api/tasks?limit=100").json()["items"]}
    assert tasks[second["meta"]["task_id"]]["status"] == "cancelled"

    blocked = _chat(client, "open calculator")
    assert "Emergency stop is active" in blocked["reply"]
    cleared = client.post("/api/automation/clear-stop")
    assert cleared.status_code == 200
    assert cleared.json()["emergency_stop"] is False


def test_delete_file_requires_approval_and_path_guard(client, ctx, tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    target = allowed / "old-report.txt"
    target.write_text("delete me", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("keep me", encoding="utf-8")

    assert client.put("/api/settings", json={"automation": {"allowed_roots": [str(allowed)]}}).status_code == 200

    # Paths outside allowed roots are refused before an approval is created.
    denied = _chat(client, f"delete file {outside}")
    assert denied["meta"].get("status") == "failed"
    assert "outside the allowed folders" in denied["reply"].lower() or "access denied" in denied["reply"].lower()
    assert outside.exists()
    assert not any(a["action"] == "delete_file" for a in client.get("/api/approvals?status=pending").json()["items"])

    reply = _chat(client, f"delete file {target}")
    assert reply["meta"]["status"] == "waiting_approval"
    approval_id = reply["meta"]["approval_id"]
    task_id = reply["meta"]["task_id"]
    assert target.exists(), "File must not be deleted before approval"

    approved = client.post(f"/api/approvals/{approval_id}/approve")
    assert approved.status_code == 200
    deadline = time.monotonic() + 6.0
    status = None
    while time.monotonic() < deadline:
        tasks = {t["id"]: t for t in client.get("/api/tasks?limit=100").json()["items"]}
        status = tasks[task_id]["status"]
        if status in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.1)
    assert status == "completed"
    assert not target.exists()
    assert outside.exists()


def test_workflow_create_run_and_note(client) -> None:
    created = client.post(
        "/api/workflows",
        json={
            "name": "Test note flow",
            "description": "Creates a note and waits.",
            "steps": [
                {"tool": "create_note", "params": {"title": "Flow test note", "content": "written by a workflow"}},
                {"tool": "wait", "params": {"seconds": 0.1}},
            ],
        },
    )
    assert created.status_code == 200
    workflow_id = created.json()["id"]
    run = client.post(f"/api/workflows/{workflow_id}/run")
    assert run.status_code == 200
    payload = run.json()
    assert payload["status"] == "completed"
    notes = client.get("/api/notes?q=Flow test note").json()["items"]
    assert any(n["content"] == "written by a workflow" for n in notes)

    history = client.get("/api/automation/history?limit=50").json()["items"]
    assert any(record["action"] == "create_note" for record in history)
