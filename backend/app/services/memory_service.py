"""Local memory: conversations, structured memories, notes, and optional extraction."""

from __future__ import annotations

import re
from typing import Any

from ..database import Database
from ..utils import clean_text, dumps, loads, new_id, now_iso, word_tokens

MEMORY_KINDS = {"fact", "preference", "note", "project", "context", "task"}
SENSITIVE_PATTERN = re.compile(
    r"\b(password|passcode|api[-_ ]?key|secret|token|credit card|card number|cvv|ssn|social security|bank account|pin)\b",
    re.I,
)
MEMORY_PATTERNS = [
    (re.compile(r"^(?:please\s+)?remember(?:\s+that|\s+this)?[:,]?\s+(.+)$", re.I), "fact"),
    (re.compile(r"^(?:please\s+)?(?:don'?t|do not)\s+forget(?:\s+that)?[:,]?\s+(.+)$", re.I), "fact"),
    (re.compile(r"^(?:please\s+)?note\s+that\s+(.+)$", re.I), "fact"),
    (re.compile(r"^my\s+(?:favorite|favourite)\s+.+?\s+is\s+(.+)$", re.I), "preference"),
    (re.compile(r"^i\s+(?:prefer|like|love|usually use|always use)\s+(.+)$", re.I), "preference"),
    (re.compile(r"^i(?:'m| am)\s+working on\s+(.+)$", re.I), "project"),
    (re.compile(r"^my\s+name\s+is\s+(.+)$", re.I), "fact"),
    (re.compile(r"^i\s+live\s+in\s+(.+)$", re.I), "fact"),
]


class MemoryService:
    def __init__(self, db: Database):
        self.db = db

    # ---------- conversations ----------
    @staticmethod
    def _conversation(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _message(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "conversation_id": row["conversation_id"],
            "role": row["role"],
            "content": row["content"],
            "route": row.get("route"),
            "provider": row.get("provider"),
            "model": row.get("model"),
            "meta": loads(row.get("meta"), {}) or {},
            "created_at": row["created_at"],
        }

    def list_conversations(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM conversations ORDER BY updated_at DESC, created_at DESC LIMIT ?", (limit,)
        )
        return [self._conversation(r) for r in rows]

    def create_conversation(self, title: str | None = None) -> dict[str, Any]:
        conv_id = new_id()
        ts = now_iso()
        clean_title = (title or "New conversation").strip()[:120] or "New conversation"
        self.db.execute(
            "INSERT INTO conversations(id, title, created_at, updated_at) VALUES(?,?,?,?)",
            (conv_id, clean_title, ts, ts),
        )
        return {"id": conv_id, "title": clean_title, "created_at": ts, "updated_at": ts}

    def get_conversation(self, conv_id: str, with_messages: bool = True) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM conversations WHERE id = ?", (conv_id,))
        if not row:
            return None
        conv = self._conversation(row)
        if with_messages:
            conv["messages"] = self.list_messages(conv_id)
        return conv

    def latest_conversation(self) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM conversations ORDER BY updated_at DESC, created_at DESC LIMIT 1")
        if not row:
            return None
        conv = self._conversation(row)
        conv["messages"] = self.list_messages(conv["id"])
        return conv

    def update_conversation(self, conv_id: str, title: str) -> dict[str, Any] | None:
        clean_title = clean_text(title, 120) or "Conversation"
        changed = self.db.execute_rowcount(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (clean_title, now_iso(), conv_id),
        )
        if not changed:
            return None
        return self.get_conversation(conv_id, with_messages=False)

    def delete_conversation(self, conv_id: str) -> bool:
        return self.db.execute_rowcount("DELETE FROM conversations WHERE id = ?", (conv_id,)) > 0

    def list_messages(self, conv_id: str, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM (SELECT * FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
            (conv_id, limit),
        )
        return [self._message(r) for r in rows]

    def add_message(
        self,
        conv_id: str,
        role: str,
        content: str,
        route: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ts = now_iso()
        msg_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content, route, provider, model, meta, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (conv_id, role, content, route, provider, model, dumps(meta or {}), ts),
        )
        self.db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (ts, conv_id))
        row = self.db.one("SELECT * FROM messages WHERE id = ?", (msg_id,))
        return self._message(row or {})

    # ---------- memories ----------
    @staticmethod
    def _memory(row: dict[str, Any]) -> dict[str, Any]:
        tags = loads(row.get("tags"), [])
        if not isinstance(tags, list):
            tags = []
        return {
            "id": row["id"],
            "kind": row["kind"],
            "content": row["content"],
            "tags": [str(t) for t in tags],
            "source": row.get("source"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_memories(self, q: str | None = None, kind: str | None = None) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if kind and kind in MEMORY_KINDS:
            clauses.append("kind = ?")
            params.append(kind)
        if q:
            clauses.append("(content LIKE ? OR tags LIKE ?)")
            like = f"%{q}%"
            params.extend([like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.db.query(f"SELECT * FROM memories {where} ORDER BY updated_at DESC, id DESC LIMIT 500", params)
        return [self._memory(r) for r in rows]

    def _find_duplicate(self, content: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM memories WHERE lower(content) = lower(?)", (content.strip(),))
        return self._memory(row) if row else None

    def add_memory(
        self,
        content: str,
        kind: str = "fact",
        tags: list[str] | None = None,
        source: str = "user",
        dedupe: bool = True,
    ) -> dict[str, Any]:
        text = clean_text(content, 4000)
        if not text:
            raise ValueError("Memory content cannot be empty")
        if dedupe:
            existing = self._find_duplicate(text)
            if existing:
                return existing
        safe_kind = kind if kind in MEMORY_KINDS else "fact"
        clean_tags = [str(t).strip()[:40] for t in (tags or []) if str(t).strip()][:12]
        ts = now_iso()
        mem_id = self.db.execute(
            "INSERT INTO memories(kind, content, tags, source, created_at, updated_at) VALUES(?,?,?,?,?,?)",
            (safe_kind, text, dumps(clean_tags), clean_text(source, 60), ts, ts),
        )
        return self._memory(self.db.one("SELECT * FROM memories WHERE id = ?", (mem_id,)) or {})

    def update_memory(self, mem_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM memories WHERE id = ?", (mem_id,))
        if not row:
            return None
        content = clean_text(patch.get("content", row["content"]), 4000) or row["content"]
        kind = patch.get("kind", row["kind"])
        if kind not in MEMORY_KINDS:
            kind = row["kind"]
        tags = patch.get("tags", loads(row["tags"], [])) or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        clean_tags = [str(t).strip()[:40] for t in tags if str(t).strip()][:12]
        self.db.execute(
            "UPDATE memories SET content = ?, kind = ?, tags = ?, updated_at = ? WHERE id = ?",
            (content, kind, dumps(clean_tags), now_iso(), mem_id),
        )
        return self._memory(self.db.one("SELECT * FROM memories WHERE id = ?", (mem_id,)) or {})

    def delete_memory(self, mem_id: int) -> bool:
        return self.db.execute_rowcount("DELETE FROM memories WHERE id = ?", (mem_id,)) > 0

    def delete_memories_matching(self, query: str) -> int:
        tokens = word_tokens(query)
        if not tokens:
            return 0
        removed = 0
        for memory in self.list_memories():
            hay = memory["content"].lower()
            if any(tok in hay for tok in tokens) and (len(tokens) == 1 or sum(tok in hay for tok in tokens) >= min(2, len(tokens))):
                if self.delete_memory(memory["id"]):
                    removed += 1
        return removed

    def search_memories(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        tokens = word_tokens(query)
        stop = {"what", "does", "do", "you", "remember", "about", "know", "the", "that", "and", "for", "with", "have", "stored", "memory", "memories", "my", "me", "is", "are"}
        keywords = [t for t in tokens if t not in stop]
        memories = self.list_memories()
        if not keywords:
            return memories[:limit]
        scored: list[tuple[float, dict[str, Any]]] = []
        for mem in memories:
            hay = (mem["content"] + " " + " ".join(mem["tags"])).lower()
            score = sum(2.0 for k in keywords if k in hay)
            score += sum(0.5 for k in keywords if any(k.startswith(h[:4]) and len(h) >= 3 for h in word_tokens(hay)))
            if score > 0:
                scored.append((score, mem))
        scored.sort(key=lambda item: (-item[0], item[1]["updated_at"]), reverse=False)
        return [m for _, m in scored[:limit]]

    # ---------- notes ----------
    def list_notes(self, q: str | None = None) -> list[dict[str, Any]]:
        if q:
            like = f"%{q}%"
            rows = self.db.query(
                "SELECT * FROM notes WHERE title LIKE ? OR content LIKE ? ORDER BY updated_at DESC, id DESC LIMIT 500",
                (like, like),
            )
        else:
            rows = self.db.query("SELECT * FROM notes ORDER BY updated_at DESC, id DESC LIMIT 500")
        return [dict(r) for r in rows]

    def add_note(self, title: str, content: str = "") -> dict[str, Any]:
        clean_title = clean_text(title, 200) or "Untitled note"
        clean_content = clean_text(content, 20000)
        ts = now_iso()
        note_id = self.db.execute(
            "INSERT INTO notes(title, content, created_at, updated_at) VALUES(?,?,?,?)",
            (clean_title, clean_content, ts, ts),
        )
        return dict(self.db.one("SELECT * FROM notes WHERE id = ?", (note_id,)) or {})

    def update_note(self, note_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM notes WHERE id = ?", (note_id,))
        if not row:
            return None
        title = clean_text(patch.get("title", row["title"]), 200) or row["title"]
        content = clean_text(patch.get("content", row["content"]), 20000)
        self.db.execute(
            "UPDATE notes SET title = ?, content = ?, updated_at = ? WHERE id = ?",
            (title, content, now_iso(), note_id),
        )
        return dict(self.db.one("SELECT * FROM notes WHERE id = ?", (note_id,)) or {})

    def delete_note(self, note_id: int) -> bool:
        return self.db.execute_rowcount("DELETE FROM notes WHERE id = ?", (note_id,)) > 0

    # ---------- extraction ----------
    @staticmethod
    def local_candidates(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Heuristic extraction from user messages. Skips secrets and one-off questions."""
        candidates: list[dict[str, Any]] = []
        seen: set[str] = set()
        for msg in messages:
            if msg.get("role") != "user":
                continue
            text = clean_text(msg.get("content", ""), 1000)
            if not text or SENSITIVE_PATTERN.search(text):
                continue
            for pattern, kind in MEMORY_PATTERNS:
                match = pattern.match(text)
                if not match:
                    continue
                content = match.group(1).strip(" .!?")
                if len(content) < 3:
                    break
                if pattern.pattern.startswith("^my\\s+(?:favorite"):
                    content = re.sub(r"^(?:my\s+)", "", content, flags=re.I)
                    # Keep the full statement for preference context.
                    content = text.strip(" .!?")
                if kind == "preference" and not content.lower().startswith("my "):
                    content = text.strip(" .!?")
                if content.lower() in seen:
                    break
                seen.add(content.lower())
                candidates.append({"content": clean_text(content, 500), "kind": kind, "tags": ["auto-extracted"]})
                break
        return candidates

    async def extract_memories(
        self,
        conversation_id: str | None,
        provider_manager: Any | None = None,
        use_ai: bool = True,
    ) -> dict[str, Any]:
        """Extract durable facts from a conversation. Uses configured AI when available, else local rules."""
        if conversation_id:
            conv = self.get_conversation(conversation_id)
            messages = conv["messages"] if conv else []
        else:
            conv = self.latest_conversation()
            messages = conv["messages"] if conv else []
        if not messages:
            return {"created": [], "message": "There are no conversation messages to extract memories from yet."}

        created: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        ai_used = False
        notice = ""
        candidates: list[dict[str, Any]] = []

        if use_ai and provider_manager is not None:
            transcript_lines = []
            for msg in messages[-40:]:
                if msg.get("role") in {"user", "assistant"}:
                    transcript_lines.append(f"{msg['role']}: {msg['content'][:1500]}")
            prompt = (
                "Extract durable, useful personal memories from this conversation. "
                "Return JSON: {\"memories\":[{\"content\":\"...\",\"kind\":\"fact|preference|project|context|task\"}]}. "
                "Only include stable facts or preferences the user would expect to be remembered. "
                "Never include passwords, API keys, tokens, financial or medical secrets. "
                "Return an empty list when nothing is worth saving.\n\n" + "\n".join(transcript_lines)
            )
            try:
                result = await provider_manager.complete(
                    messages=[{"role": "user", "content": prompt}],
                    system="You extract concise, durable memories. Reply with JSON only.",
                    complex_task=False,
                    json_mode=True,
                    task_type="memory_extract",
                )
                from ..utils import first_json_object  # local import avoids a cycle

                parsed = first_json_object(result["text"])
                items = parsed.get("memories") if isinstance(parsed, dict) else None
                if isinstance(items, list):
                    ai_used = True
                    for item in items[:20]:
                        if isinstance(item, dict) and item.get("content"):
                            kind = str(item.get("kind", "fact"))
                            candidates.append(
                                {
                                    "content": clean_text(item["content"], 500),
                                    "kind": kind if kind in MEMORY_KINDS else "fact",
                                    "tags": ["ai-extracted"],
                                }
                            )
            except Exception as exc:  # noqa: BLE001 - fall back to local rules with a notice
                notice = f"AI extraction unavailable ({exc}). Used local rules instead."

        if not ai_used:
            candidates = self.local_candidates(messages)
            if not notice and not candidates:
                notice = "No clear durable facts were found. Try saying 'Remember that ...' in chat."

        for cand in candidates:
            if not cand["content"] or SENSITIVE_PATTERN.search(cand["content"]):
                continue
            existing = self._find_duplicate(cand["content"])
            if existing:
                seen_ids.add(existing["id"])
                continue
            mem = self.add_memory(cand["content"], kind=cand["kind"], tags=cand.get("tags", []), source="extracted")
            if mem["id"] not in seen_ids:
                created.append(mem)
                seen_ids.add(mem["id"])

        if created:
            message = f"Saved {len(created)} new {'memory' if len(created) == 1 else 'memories'}."
        else:
            message = notice or "No new memories were added. Everything useful was already saved."
        if created and notice:
            message = f"{message} {notice}"
        return {"created": created, "message": message}

    def auto_extract(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Local heuristic extraction used after chat when auto_extract_memory is on."""
        created: list[dict[str, Any]] = []
        for cand in self.local_candidates(messages[-6:]):
            if SENSITIVE_PATTERN.search(cand["content"]):
                continue
            if self._find_duplicate(cand["content"]):
                continue
            created.append(self.add_memory(cand["content"], kind=cand["kind"], tags=["auto-extracted"], source="auto"))
        return created
