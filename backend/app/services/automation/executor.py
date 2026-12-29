"""Task and workflow executor with resumable approvals, history, and emergency stop."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import threading
from typing import Any

from ...utils import clean_text, dumps, loads, new_id, now_iso
from .permissions import permission_info, permission_level
from .tools import TOOL_SPECS, TOOLS_BY_NAME, ToolError

logger = logging.getLogger("jarvis.automation")

ACTIVE_STATUSES = ("queued", "running", "waiting_approval")
TEMPLATE_RE = re.compile(r"\{\{\s*(prev|steps\.(\d+))\.([a-zA-Z0-9_]+)\s*\}\}")


class AutomationExecutor:
    def __init__(self, db: Any, settings_service: Any, hub: Any, notifications: Any, tools: Any):
        self.db = db
        self.settings = settings_service
        self.hub = hub
        self.notifications = notifications
        self.tools = tools
        self._emergency = False
        self._lock = threading.RLock()
        self._background: set[asyncio.Task[Any]] = set()

    # ------------------------------------------------------------------
    # Emergency stop
    # ------------------------------------------------------------------
    @property
    def emergency_active(self) -> bool:
        with self._lock:
            return self._emergency

    def emergency_stop(self) -> dict[str, Any]:
        with self._lock:
            self._emergency = True
        ts = now_iso()
        tasks_cancelled = 0
        for row in self.db.query("SELECT * FROM tasks WHERE status IN ('queued','running','waiting_approval')"):
            result = loads(row.get("result"), {}) or {}
            result["cancelled"] = True
            result["reply"] = "Stopped by emergency stop."
            changed = self.db.execute_rowcount(
                "UPDATE tasks SET status = 'cancelled', detail = ?, result = ?, updated_at = ? WHERE id = ? AND status IN ('queued','running','waiting_approval')",
                ("Stopped by emergency stop", dumps(result), ts, row["id"]),
            )
            if changed:
                tasks_cancelled += 1
        approvals_rejected = 0
        for row in self.db.query("SELECT * FROM approvals WHERE status = 'pending'"):
            changed = self.db.execute_rowcount(
                "UPDATE approvals SET status = 'rejected', decided_at = ?, result = ? WHERE id = ? AND status = 'pending'",
                (ts, dumps({"message": "Rejected by emergency stop"}), row["id"]),
            )
            if changed:
                approvals_rejected += 1
        self.db.execute_rowcount(
            "UPDATE action_history SET status = 'cancelled', completed_at = ? WHERE status = 'pending_approval'", (ts,)
        )
        self.hub.publish("stop", {"active": True})
        for row in self.db.query("SELECT * FROM tasks ORDER BY updated_at DESC LIMIT 15"):
            self.hub.publish("task", self._task(row))
        for row in self.db.query("SELECT * FROM approvals WHERE status = 'pending'"):
            self.hub.publish("approval", self._approval(row))
        try:
            self.notifications.record_event(
                "emergency_stop",
                "Emergency stop activated. Pending actions were cancelled and approvals rejected.",
                "warning",
                {"tasks_cancelled": tasks_cancelled, "approvals_rejected": approvals_rejected},
            )
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True, "emergency_stop": True, "tasks_cancelled": tasks_cancelled, "approvals_rejected": approvals_rejected}

    def clear_emergency_stop(self) -> dict[str, Any]:
        with self._lock:
            self._emergency = False
        self.hub.publish("stop", {"active": False})
        try:
            self.notifications.record_event("emergency_stop_cleared", "Emergency stop cleared. Automation is available again.", "info", {})
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True, "emergency_stop": False}

    def recover_interrupted(self) -> None:
        """On startup, close tasks and approvals that were left open by a previous process."""
        ts = now_iso()
        for row in self.db.query("SELECT * FROM tasks WHERE status IN ('queued','running','waiting_approval')"):
            result = loads(row.get("result"), {}) or {}
            result["reply"] = "Interrupted by an application restart."
            self.db.execute(
                "UPDATE tasks SET status = 'failed', detail = ?, result = ?, updated_at = ? WHERE id = ?",
                ("Interrupted by app restart", dumps(result), ts, row["id"]),
            )
        self.db.execute(
            "UPDATE approvals SET status = 'expired', decided_at = ?, result = ? WHERE status = 'pending'",
            (ts, dumps({"message": "Expired after app restart"})),
        )
        self.db.execute_rowcount(
            "UPDATE action_history SET status = 'cancelled', completed_at = ? WHERE status = 'pending_approval'", (ts,)
        )

    # ------------------------------------------------------------------
    # Serialization helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _task(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "kind": row["kind"],
            "status": row["status"],
            "progress": int(row["progress"] or 0),
            "detail": row.get("detail"),
            "result": loads(row.get("result"), {}) or {},
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _approval(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "action": row["action"],
            "params": loads(row.get("params"), {}) or {},
            "risk": row["risk"],
            "reason": row["reason"],
            "status": row["status"],
            "task_id": row.get("task_id"),
            "workflow_run_id": row.get("workflow_run_id"),
            "result": loads(row.get("result"), None),
            "created_at": row["created_at"],
            "decided_at": row.get("decided_at"),
        }

    @staticmethod
    def _workflow(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "steps": loads(row.get("steps"), []) or [],
            "enabled": bool(row["enabled"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _history(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "action": row["action"],
            "params": loads(row.get("params"), {}) or {},
            "status": row["status"],
            "requires_approval": bool(row["requires_approval"]),
            "result": loads(row.get("result"), None),
            "workflow_run_id": row.get("workflow_run_id"),
            "task_id": row.get("task_id"),
            "created_at": row["created_at"],
            "completed_at": row.get("completed_at"),
        }

    # ------------------------------------------------------------------
    # Task persistence
    # ------------------------------------------------------------------
    def create_task(self, title: str, kind: str = "task", status: str = "queued", detail: str | None = None) -> dict[str, Any]:
        task_id = new_id()
        ts = now_iso()
        self.db.execute(
            "INSERT INTO tasks(id, title, kind, status, progress, detail, result, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (task_id, clean_text(title, 200) or "Task", kind, status, 0, detail, dumps({}), ts, ts),
        )
        task = self.get_task(task_id)
        if task:
            self.hub.publish("task", task)
        return task or {}

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return self._task(row) if row else None

    def list_tasks(self, active: bool | None = None, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 50), 200))
        if active is True:
            rows = self.db.query(
                "SELECT * FROM tasks WHERE status IN ('queued','running','waiting_approval') ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            )
        else:
            rows = self.db.query("SELECT * FROM tasks ORDER BY updated_at DESC, created_at DESC LIMIT ?", (limit,))
            if active is False:
                rows = [r for r in rows if r["status"] not in ACTIVE_STATUSES]
        return [self._task(r) for r in rows]

    def update_task(self, task_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {"title", "status", "progress", "detail", "result"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return self.get_task(task_id)
        if "result" in updates and not isinstance(updates["result"], str):
            updates["result"] = dumps(updates["result"])
        if "progress" in updates:
            updates["progress"] = max(0, min(100, int(updates["progress"] or 0)))
        updates["updated_at"] = now_iso()
        columns = ", ".join(f"{key} = ?" for key in updates)
        self.db.execute(f"UPDATE tasks SET {columns} WHERE id = ?", (*updates.values(), task_id))
        task = self.get_task(task_id)
        if task:
            self.hub.publish("task", task)
        return task

    def cancel_task(self, task_id: str) -> dict[str, Any] | None:
        task = self.get_task(task_id)
        if not task:
            return None
        if task["status"] not in ACTIVE_STATUSES:
            return task
        ts = now_iso()
        result = task.get("result") or {}
        result["cancelled"] = True
        self.update_task(task_id, status="cancelled", detail="Cancelled", result=result)
        # Reject any pending approvals for this task.
        for row in self.db.query("SELECT * FROM approvals WHERE task_id = ? AND status = 'pending'", (task_id,)):
            self.db.execute(
                "UPDATE approvals SET status = 'rejected', decided_at = ?, result = ? WHERE id = ? AND status = 'pending'",
                (ts, dumps({"message": "Task cancelled"}), row["id"]),
            )
            approval = self.get_approval(row["id"])
            if approval:
                self.hub.publish("approval", approval)
        self.db.execute_rowcount(
            "UPDATE action_history SET status = 'cancelled', completed_at = ? WHERE task_id = ? AND status = 'pending_approval'",
            (ts, task_id),
        )
        try:
            self.notifications.record_event("task_cancelled", f"Task cancelled: {task['title']}", "info", {"task_id": task_id})
        except Exception:  # noqa: BLE001
            pass
        return self.get_task(task_id)

    # ------------------------------------------------------------------
    # Action history
    # ------------------------------------------------------------------
    def record_action(
        self,
        action: str,
        params: dict[str, Any],
        status: str,
        requires_approval: bool,
        result: Any = None,
        workflow_run_id: str | None = None,
        task_id: str | None = None,
        completed_at: str | None = None,
    ) -> int:
        ts = now_iso()
        return self.db.execute(
            "INSERT INTO action_history(action, params, status, requires_approval, result, workflow_run_id, task_id, created_at, completed_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                action,
                dumps(params or {}),
                status,
                1 if requires_approval else 0,
                dumps(result) if result is not None else None,
                workflow_run_id,
                task_id,
                ts,
                completed_at or (ts if status not in ("pending_approval",) else None),
            ),
        )

    def update_action(self, history_id: int, status: str, result: Any = None, completed_at: str | None = None) -> None:
        self.db.execute(
            "UPDATE action_history SET status = ?, result = ?, completed_at = ? WHERE id = ?",
            (status, dumps(result) if result is not None else None, completed_at or now_iso(), history_id),
        )

    def list_history(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM action_history ORDER BY id DESC LIMIT ?", (max(1, min(int(limit or 100), 500)),))
        return [self._history(r) for r in rows]

    # ------------------------------------------------------------------
    # Approvals
    # ------------------------------------------------------------------
    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM approvals WHERE id = ?", (approval_id,))
        return self._approval(row) if row else None

    def list_approvals(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self.db.query("SELECT * FROM approvals WHERE status = ? ORDER BY created_at DESC LIMIT 100", (status,))
        else:
            rows = self.db.query("SELECT * FROM approvals ORDER BY created_at DESC LIMIT 100")
        return [self._approval(r) for r in rows]

    def create_approval(
        self,
        action: str,
        params: dict[str, Any],
        risk: str,
        reason: str,
        task_id: str | None,
        workflow_run_id: str | None,
        publish: bool = True,
    ) -> dict[str, Any]:
        approval_id = new_id()
        ts = now_iso()
        self.db.execute(
            "INSERT INTO approvals(id, action, params, risk, reason, status, task_id, workflow_run_id, result, created_at, decided_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (approval_id, action, dumps(params or {}), risk, reason, "pending", task_id, workflow_run_id, None, ts, None),
        )
        approval = self.get_approval(approval_id) or {}
        if publish:
            self.hub.publish("approval", approval)
        return approval

    def _schedule(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._background.add(task)

        def _done(t: asyncio.Task[Any]) -> None:
            self._background.discard(t)
            try:
                exc = t.exception()
            except asyncio.CancelledError:
                return
            if exc is not None:
                logger.error("Background automation task failed", exc_info=exc)

        task.add_done_callback(_done)

    def approve(self, approval_id: str) -> dict[str, Any] | None:
        approval = self.get_approval(approval_id)
        if not approval:
            return None
        if approval["status"] != "pending":
            raise ToolError(f"This approval is already {approval['status']}.")
        if self.emergency_active:
            raise ToolError("Emergency stop is active. Clear it before approving actions.")
        ts = now_iso()
        self.db.execute(
            "UPDATE approvals SET status = 'approved', decided_at = ? WHERE id = ? AND status = 'pending'",
            (ts, approval_id),
        )
        approval = self.get_approval(approval_id) or approval
        self.hub.publish("approval", approval)
        task_id = approval.get("task_id")
        if task_id:
            self._schedule(self._resume_after_approval(approval_id, task_id))
        return approval

    def reject(self, approval_id: str) -> dict[str, Any] | None:
        approval = self.get_approval(approval_id)
        if not approval:
            return None
        if approval["status"] != "pending":
            raise ToolError(f"This approval is already {approval['status']}.")
        ts = now_iso()
        self.db.execute(
            "UPDATE approvals SET status = 'rejected', decided_at = ?, result = ? WHERE id = ? AND status = 'pending'",
            (ts, dumps({"message": "Rejected by user"}), approval_id),
        )
        approval = self.get_approval(approval_id) or approval
        self.hub.publish("approval", approval)
        task_id = approval.get("task_id")
        if task_id:
            task = self.get_task(task_id)
            if task and task["status"] in ACTIVE_STATUSES:
                result = task.get("result") or {}
                result["reply"] = "Action rejected by user."
                result["rejected"] = True
                self.update_task(task_id, status="cancelled", detail="Rejected by user", result=result)
                self.db.execute_rowcount(
                    "UPDATE action_history SET status = 'denied', result = ?, completed_at = ? WHERE task_id = ? AND status = 'pending_approval'",
                    (dumps({"error": "Rejected by user"}), ts, task_id),
                )
                try:
                    self.notifications.record_event(
                        "action_rejected",
                        f"Rejected: {approval['action']}",
                        "info",
                        {"approval_id": approval_id, "task_id": task_id},
                    )
                except Exception:  # noqa: BLE001
                    pass
        return approval

    async def _resume_after_approval(self, approval_id: str, task_id: str) -> None:
        task = self.get_task(task_id)
        if not task:
            return
        state = task.get("result") or {}
        plan = state.get("plan")
        if not isinstance(plan, list) or not plan:
            self.update_task(task_id, status="failed", detail="Cannot resume: missing plan")
            return
        next_index = int(state.get("next_index") or 0)
        await self.run_plan(
            task_id,
            plan,
            title=state.get("title") or task["title"],
            kind=state.get("kind") or task["kind"],
            workflow_run_id=state.get("workflow_run_id") or task.get("workflow_run_id"),
            start_index=next_index,
            prior_results=state.get("results") or [],
            pre_approved_index=next_index,
            pending_history_id=state.get("pending_history_id"),
        )

    # ------------------------------------------------------------------
    # Workflows
    # ------------------------------------------------------------------
    def validate_steps(self, steps: Any) -> list[dict[str, Any]]:
        if not isinstance(steps, list) or not steps:
            raise ToolError("A workflow needs at least one step.")
        if len(steps) > 20:
            raise ToolError("A workflow can have at most 20 steps.")
        clean: list[dict[str, Any]] = []
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                raise ToolError(f"Step {idx + 1} must be an object.")
            tool = str(step.get("tool") or "")
            if tool not in TOOLS_BY_NAME:
                raise ToolError(f"Step {idx + 1} uses an unknown tool: '{tool}'")
            params = step.get("params") or {}
            if not isinstance(params, dict):
                raise ToolError(f"Step {idx + 1} params must be an object.")
            spec = TOOLS_BY_NAME[tool]
            clean_params: dict[str, Any] = {}
            for param_spec in spec.get("params", []):
                name = param_spec["name"]
                if name in params:
                    clean_params[name] = params[name]
                elif "default" in param_spec:
                    clean_params[name] = param_spec["default"]
            item: dict[str, Any] = {"tool": tool, "params": clean_params}
            if step.get("label"):
                item["label"] = clean_text(step["label"], 100)
            clean.append(item)
        return clean

    def list_workflows(self) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM workflows ORDER BY updated_at DESC, created_at DESC LIMIT 200")
        return [self._workflow(r) for r in rows]

    def get_workflow(self, workflow_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM workflows WHERE id = ?", (workflow_id,))
        return self._workflow(row) if row else None

    def create_workflow(self, name: str, steps: Any, description: str = "", enabled: bool = True) -> dict[str, Any]:
        clean_name = clean_text(name, 120)
        if not clean_name:
            raise ToolError("A workflow name is required.")
        clean_steps = self.validate_steps(steps)
        wid = new_id()
        ts = now_iso()
        self.db.execute(
            "INSERT INTO workflows(id, name, description, steps, enabled, created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
            (wid, clean_name, clean_text(description, 500), dumps(clean_steps), 1 if enabled else 0, ts, ts),
        )
        return self.get_workflow(wid) or {}

    def update_workflow(self, workflow_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM workflows WHERE id = ?", (workflow_id,))
        if not row:
            return None
        workflow = self._workflow(row)
        name = clean_text(patch.get("name", workflow["name"]), 120) or workflow["name"]
        description = clean_text(patch.get("description", workflow["description"]), 500)
        steps = patch.get("steps", workflow["steps"])
        if not isinstance(steps, list) or not steps:
            raise ToolError("A workflow needs at least one valid step.")
        clean_steps = self.validate_steps(steps)
        enabled = bool(patch.get("enabled", workflow["enabled"]))
        self.db.execute(
            "UPDATE workflows SET name = ?, description = ?, steps = ?, enabled = ?, updated_at = ? WHERE id = ?",
            (name, description, dumps(clean_steps), 1 if enabled else 0, now_iso(), workflow_id),
        )
        return self.get_workflow(workflow_id)

    def delete_workflow(self, workflow_id: str) -> bool:
        return self.db.execute_rowcount("DELETE FROM workflows WHERE id = ?", (workflow_id,)) > 0

    # ------------------------------------------------------------------
    # Plan execution
    # ------------------------------------------------------------------
    @staticmethod
    def _resolve_params(params: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any]:
        def resolve_value(value: Any) -> Any:
            if isinstance(value, dict):
                return {k: resolve_value(v) for k, v in value.items()}
            if isinstance(value, list):
                return [resolve_value(v) for v in value]
            if not isinstance(value, str):
                return value

            def repl(match: re.Match[str]) -> str:
                ref = match.group(1)
                field = match.group(3)
                target: dict[str, Any] | None = None
                if ref == "prev":
                    target = results[-1].get("result") if results else None
                else:
                    idx = int(match.group(2))
                    target = results[idx].get("result") if 0 <= idx < len(results) else None
                if not isinstance(target, dict):
                    return ""
                val = target.get(field, "")
                return "" if val is None else str(val)

            return TEMPLATE_RE.sub(repl, value)

        return resolve_value(copy.deepcopy(params or {}))

    @staticmethod
    def _detail_for(tool: str, params: dict[str, Any]) -> str:
        for key in ("path", "app", "url", "text", "query", "content"):
            if params.get(key):
                return f"{key}: {str(params[key])[:160]}"
        return ""

    @staticmethod
    def _step_reply(step: dict[str, Any], result: dict[str, Any]) -> str:
        tool = step["tool"]
        if not result.get("ok"):
            return ""
        data = result.get("result") or {}
        if tool == "search_files":
            matches = data.get("matches") or []
            if not matches:
                return f"No files matched '{data.get('query', '')}' in the allowed folders."
            shown = "; ".join(f"{m['name']} ({m['path']})" for m in matches[:5])
            more = f" and {len(matches) - 5} more" if len(matches) > 5 else ""
            return f"Found {len(matches)} match{'es' if len(matches) != 1 else ''} for '{data.get('query', '')}': {shown}{more}."
        if tool == "read_document":
            content = str(data.get("content") or "")
            preview = content[:1400].strip()
            if len(content) > 1400:
                preview += " …"
            return f"{data.get('message', 'Read document.')}\n{preview}" if preview else str(data.get("message") or "The document is empty.")
        message = data.get("message")
        if message:
            return str(message)
        return f"{step['tool'].replace('_', ' ')} completed."

    def format_reply(self, steps: list[dict[str, Any]], results: list[dict[str, Any]]) -> str:
        parts = []
        for step, result in zip(steps, results):
            reply = self._step_reply(step, result)
            if reply and (not parts or parts[-1] != reply):
                parts.append(reply)
        return " ".join(parts).strip()

    async def run_plan(
        self,
        task_id: str,
        steps: list[dict[str, Any]],
        *,
        title: str | None = None,
        kind: str | None = None,
        workflow_run_id: str | None = None,
        start_index: int = 0,
        prior_results: list[dict[str, Any]] | None = None,
        pre_approved_index: int | None = None,
        pending_history_id: int | None = None,
    ) -> dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            raise ToolError("Task not found")
        title = title or task["title"]
        kind = kind or task["kind"]
        results = list(prior_results or [])
        clean_steps = steps
        total = max(1, len(clean_steps))

        if self.emergency_active:
            result = {"results": results, "reply": "Emergency stop is active. No actions were run.", "plan": clean_steps}
            self.update_task(task_id, status="cancelled", detail="Emergency stop is active", result=result)
            return {"status": "cancelled", "task": self.get_task(task_id), "approval": None, "reply": result["reply"], "results": results}

        self.update_task(
            task_id,
            status="running",
            detail=f"In progress: {title}" if start_index else f"Starting: {title}",
            progress=int(round(start_index / total * 100)),
        )
        i = start_index
        while i < len(clean_steps):
            fresh = self.get_task(task_id)
            if self.emergency_active or (fresh and fresh["status"] in ("cancelled", "failed")):
                reply = "Emergency stop is active. The task was stopped." if self.emergency_active else "The task was cancelled."
                outcome_state = {"plan": clean_steps, "results": results, "next_index": i, "title": title, "kind": kind, "reply": reply}
                if fresh and fresh["status"] not in ("cancelled", "failed"):
                    self.update_task(task_id, status="cancelled", detail=reply, result=outcome_state)
                return {"status": "cancelled", "task": self.get_task(task_id), "approval": None, "reply": reply, "results": results}

            step = clean_steps[i]
            tool = step.get("tool", "")
            spec = TOOLS_BY_NAME.get(tool)
            if spec is None:
                reply = f"Step {i + 1} uses an unknown tool '{tool}'."
                self.update_task(task_id, status="failed", detail=reply, result={"results": results, "reply": reply, "plan": clean_steps})
                return {"status": "failed", "task": self.get_task(task_id), "approval": None, "reply": reply, "results": results}
            params = self._resolve_params(step.get("params") or {}, results)
            category = spec["category"]
            settings = self.settings.get()
            level = permission_level(settings, category)
            info = permission_info(category)
            risk = info.get("risk", "medium")
            detail = self._detail_for(tool, params)

            if level == "blocked":
                error = f"'{info['label']}' is blocked by your permission settings."
                self.record_action(tool, params, "denied", True, {"error": error}, workflow_run_id, task_id, completed_at=now_iso())
                reply = f"I cannot {spec['label'].lower()}: {error}"
                state = {"plan": clean_steps, "results": results, "next_index": i, "title": title, "kind": kind, "reply": reply, "error": error}
                self.update_task(task_id, status="failed", detail=error, progress=int(round(i / total * 100)), result=state)
                try:
                    self.notifications.record_event("action_blocked", f"Blocked: {spec['label']} ({detail or 'no details'})", "warning", {"tool": tool, "task_id": task_id})
                except Exception:  # noqa: BLE001
                    pass
                return {"status": "failed", "task": self.get_task(task_id), "approval": None, "reply": reply, "results": results}

            if level != "blocked" and i != pre_approved_index:
                try:
                    self.tools.preflight(tool, params)
                except ToolError as exc:
                    error = str(exc)
                    self.record_action(tool, params, "denied", True, {"error": error}, workflow_run_id, task_id, completed_at=now_iso())
                    reply = f"I cannot {spec['label'].lower()}: {error}"
                    state = {"plan": clean_steps, "results": results, "next_index": i, "title": title, "kind": kind, "reply": reply, "error": error}
                    self.update_task(task_id, status="failed", detail=error[:240], progress=int(round(i / total * 100)), result=state)
                    try:
                        self.notifications.record_event("action_blocked", f"Blocked: {spec['label']} ({detail or 'no details'})", "warning", {"tool": tool, "task_id": task_id, "error": error})
                    except Exception:  # noqa: BLE001
                        pass
                    return {"status": "failed", "task": self.get_task(task_id), "approval": None, "reply": reply, "results": results}

            if level == "confirm" and i != pre_approved_index:
                reason = f"{info['label']}: {spec['description']}" + (f" Details — {detail}." if detail else "") + f" Risk level: {risk}. This action needs your explicit confirmation."
                approval = self.create_approval(tool, params, risk, reason, task_id, workflow_run_id)
                history_id = self.record_action(tool, params, "pending_approval", True, None, workflow_run_id, task_id)
                state = {
                    "plan": clean_steps,
                    "results": results,
                    "next_index": i,
                    "title": title,
                    "kind": kind,
                    "workflow_run_id": workflow_run_id,
                    "pending_history_id": history_id,
                    "approval_id": approval["id"],
                }
                self.update_task(
                    task_id,
                    status="waiting_approval",
                    detail=f"Waiting for approval: {spec['label']}",
                    progress=int(round(i / total * 100)),
                    result=state,
                )
                reply = (
                    f"I need your confirmation before I can {spec['label'].lower()}"
                    + (f" ({detail})" if detail else "")
                    + ". Approve or reject it in the confirmation prompt or on the Automation page."
                )
                try:
                    self.notifications.record_event(
                        "approval_required",
                        f"Approval required: {spec['label']}" + (f" — {detail}" if detail else ""),
                        "warning",
                        {"approval_id": approval["id"], "task_id": task_id, "action": tool},
                    )
                except Exception:  # noqa: BLE001
                    pass
                return {"status": "waiting_approval", "task": self.get_task(task_id), "approval": approval, "reply": reply, "results": results}

            # Approved by the user one moment ago, or automatic permission.
            pre_approved_index = None
            self.update_task(
                task_id,
                status="running",
                detail=f"Running: {spec['label']}" + (f" ({detail})" if detail else ""),
                progress=int(round(i / total * 100)),
            )
            try:
                result = await self.tools.execute(tool, params)
                ok = True
                error = None
            except Exception as exc:  # noqa: BLE001 - keep task and app alive
                ok = False
                result = None
                error = str(exc) or type(exc).__name__

            if pending_history_id is not None:
                history_id = pending_history_id
                pending_history_id = None
                self.update_action(history_id, "completed" if ok else "failed", result if ok else {"error": error}, now_iso())
            else:
                self.record_action(tool, params, "completed" if ok else "failed", level == "confirm", result if ok else {"error": error}, workflow_run_id, task_id, completed_at=now_iso())

            step_result = {"tool": tool, "params": params, "ok": ok, "result": result, "error": error}
            results.append(step_result)

            # The user may have pressed Cancel or Emergency Stop while the tool was running.
            fresh = self.get_task(task_id)
            if self.emergency_active or (fresh and fresh["status"] == "cancelled"):
                reply = "Emergency stop is active. The task was stopped." if self.emergency_active else "The task was cancelled."
                state = {"plan": clean_steps, "results": results, "next_index": i + 1, "title": title, "kind": kind, "reply": reply}
                self.update_task(task_id, status="cancelled", detail=reply, result=state)
                return {"status": "cancelled", "task": self.get_task(task_id), "approval": None, "reply": reply, "results": results}

            if not ok:
                reply = f"I could not {spec['label'].lower()}: {error}"
                state = {
                    "plan": clean_steps, "results": results, "next_index": i + 1, "title": title, "kind": kind,
                    "reply": reply, "error": error,
                }
                self.update_task(task_id, status="failed", detail=(error or "Failed")[:240], progress=int(round((i + 1) / total * 100)), result=state)
                try:
                    self.notifications.record_event("task_failed", f"Task failed: {title} — {error}"[:500], "warning", {"task_id": task_id, "tool": tool})
                except Exception:  # noqa: BLE001
                    pass
                return {"status": "failed", "task": self.get_task(task_id), "approval": None, "reply": reply, "results": results}

            self.update_task(
                task_id,
                status="running",
                progress=int(round((i + 1) / total * 100)),
                detail=f"Completed: {spec['label']}",
                result={"plan": clean_steps, "results": results, "next_index": i + 1, "title": title, "kind": kind, "workflow_run_id": workflow_run_id},
            )
            i += 1

        reply = self.format_reply(clean_steps, results)
        state = {"plan": clean_steps, "results": results, "next_index": len(clean_steps), "title": title, "kind": kind, "reply": reply, "workflow_run_id": workflow_run_id}
        self.update_task(task_id, status="completed", progress=100, detail=reply[:240] if reply else "Completed", result=state)
        try:
            self.notifications.record_event("task_completed", f"Task completed: {title}", "info", {"task_id": task_id})
            settings = self.settings.get()
            if settings["notifications"].get("tasks") and (len(clean_steps) > 1 or kind == "workflow") and start_index == 0:
                self.notifications.notify("Task complete", reply[:400] or title, category="task", level="success")
        except Exception:  # noqa: BLE001
            logger.exception("Failed to publish task completion")
        return {"status": "completed", "task": self.get_task(task_id), "approval": None, "reply": reply, "results": results}

    async def execute_plan(self, title: str, steps: list[dict[str, Any]], kind: str = "task", workflow_run_id: str | None = None) -> dict[str, Any]:
        clean_steps = self.validate_steps(steps)
        if self.emergency_active:
            task = self.create_task(title, kind=kind, status="cancelled", detail="Emergency stop is active")
            reply = "Emergency stop is active. Clear it before running new tasks."
            self.update_task(task["id"], result={"reply": reply})
            return {"status": "cancelled", "task": self.get_task(task["id"]), "approval": None, "reply": reply, "results": []}
        task = self.create_task(title, kind=kind, status="queued", detail="Queued")
        return await self.run_plan(task["id"], clean_steps, title=title, kind=kind, workflow_run_id=workflow_run_id)
