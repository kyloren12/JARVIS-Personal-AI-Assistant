"""Local command planner. Turns plain English automation requests into validated steps."""

from __future__ import annotations

import re
from typing import Any

from .tools import KNOWN_SITES, TOOLS_BY_NAME

DOMAIN_RE = re.compile(
    r"^(?:https?://|www\.)|(?:^|\.)[a-z0-9-]+\.(?:com|org|net|io|dev|ai|co|gov|edu|app|me|tv|info|xyz|uk|de|fr|in|us|ca|au)(?:/.*)?$",
    re.I,
)
URL_START_RE = re.compile(r"^(?:https?://|www\.)", re.I)
ACTION_VERB_RE = r"(?:open|launch|start|close|quit|search|find|look|wait|sleep|type|write|run|execute|delete|remove|read)"
RECENT_PROJECT_RE = re.compile(
    r"(?:most\s+recently\s+(?:modified|updated|changed|edited)|most\s+recent|latest|newest|last|recent)\s+(?:\w+\s+){0,2}project|recent\s+project",
    re.I,
)
OPEN_EDITOR_RE = re.compile(r"\b(vs\s*code|vscode|visual studio code|dev(elopment)?\s+environment|code\s+editor|editor|open\s+it|open\s+the\s+project|open\s+that\s+project)\b", re.I)


class PlanError(ValueError):
    pass


def _clean_command(text: str) -> str:
    value = re.sub(r"\s+", " ", (text or "").strip())
    value = re.sub(r"^(?:hey\s+|ok(?:ay)?\s+)?(?:jarvis|assistant)[\s,:-]+", "", value, flags=re.I)
    value = re.sub(r"^(?:(?:and\s+)?then\s+|(?:and\s+)?after\s+that\s+|next[,:]?\s+)", "", value, flags=re.I)
    value = re.sub(r"^(?:please\s+|can you\s+|could you\s+|would you\s+|i want you to\s+|i need you to\s+)", "", value, flags=re.I)
    value = re.sub(r"[\s,]*\bplease\b[\s.!?]*$", "", value, flags=re.I)
    value = value.strip().strip(".!?; ")
    return value


def _strip_target(target: str) -> str:
    value = (target or "").strip().strip("\"'").strip()
    value = re.sub(r"\s+(?:for me|please|now|right now)$", "", value, flags=re.I).strip()
    value = re.sub(r"^(?:the|my)\s+", "", value, flags=re.I).strip()
    return value.strip(" .!?")


def _looks_like_website(target: str) -> bool:
    low = target.lower().strip()
    if low.startswith(("http://", "https://", "www.")):
        return True
    if low in KNOWN_SITES:
        return True
    if low.startswith("website "):
        return True
    first = low.split("/")[0]
    if DOMAIN_RE.search(target.strip()):
        return True
    return bool(re.match(r"^[a-z0-9-]+\.(com|org|net|io|dev|ai|co|gov|edu|app|me|tv|info|xyz|uk|de|fr|in|us|ca|au)$", first))


def _website_url(target: str) -> str:
    value = _strip_target(target)
    value = re.sub(r"^website\s+", "", value, flags=re.I).strip()
    low = value.lower()
    if low in KNOWN_SITES:
        return KNOWN_SITES[low]
    if not URL_START_RE.match(value):
        value = "https://" + value
    return value


def _step(tool: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"tool": tool, "params": params or {}}


def parse_single_action(clause: str, inherited_verb: str | None = None) -> dict[str, Any] | None:
    """Parse one clause into a step, or None when it is not an automation command."""
    text = _clean_command(clause)
    if not text:
        return None

    # Recent project (standalone clause)
    if RECENT_PROJECT_RE.search(text) and re.match(r"^(?:find|locate|get|show|open|what(?:'s| is) my|check)?", text, flags=re.I):
        if re.search(r"\b(find|locate|get|show|recent|latest|newest|last)\b", text, flags=re.I) or "project" in text.lower():
            if not re.match(r"^(?:open|launch)\s+(?!my\s+(?:most|latest|newest|last|recent)|the\s+(?:most|latest|newest|last|recent))", text, flags=re.I):
                return _step("recent_project", {})

    # Read document / file
    match = re.match(r"^(?:read|open)\s+(?:the\s+|my\s+)?(?:document|doc|file)\s+(.+)$", text, flags=re.I)
    if match:
        return _step("read_document", {"path": match.group(1).strip().strip("\"'")})

    # File search (before web search and open)
    match = re.match(
        r"^(?:search|find|look\s+for|locate)\s+(?:my\s+|the\s+|through\s+my\s+)?(?:files|documents|folders|computer)\s+(?:for\s+)?(.+)$",
        text,
        flags=re.I,
    )
    if match:
        return _step("search_files", {"query": match.group(1).strip().strip("\"'")})
    match = re.match(r"^(?:find|locate)\s+(?:the\s+|a\s+)?file\s+(?:called|named\s+)?(.+)$", text, flags=re.I)
    if match:
        return _step("search_files", {"query": match.group(1).strip().strip("\"'")})
    match = re.match(r"^(?:search|find)\s+(?:for\s+)?(.+?)\s+in\s+(?:my\s+)?(?:files|documents|folders)$", text, flags=re.I)
    if match:
        return _step("search_files", {"query": match.group(1).strip().strip("\"'")})

    # Wait
    match = re.match(r"^(?:wait|sleep)(?:\s+for)?\s+(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)?$", text, flags=re.I)
    if match:
        seconds = float(match.group(1))
        unit = (match.group(2) or "s").lower()
        if unit.startswith("m"):
            seconds *= 60
        elif unit.startswith("h"):
            seconds *= 3600
        return _step("wait", {"seconds": min(300, max(0, seconds))})

    # Type text
    match = re.match(r"^(?:type|write)\s+(?:the\s+text\s+|out\s+)?(.+)$", text, flags=re.I)
    if match:
        content = match.group(1).strip()
        if content and not re.match(r"^(?:a\s+)?(?:note|reminder)\b", content, flags=re.I):
            return _step("type_text", {"text": content.strip("\"'")})

    # Run script
    match = re.match(r"^(?:run|execute)\s+(?:the\s+)?(?:script|file)\s+(.+)$", text, flags=re.I)
    if match:
        raw = match.group(1).strip().strip("\"'")
        # Split "path with args" only on explicit " with " or " --".
        parts = re.split(r"\s+(?:with\s+args?|args)\s+", raw, maxsplit=1, flags=re.I)
        path = parts[0].strip().strip("\"'")
        args = parts[1].strip() if len(parts) > 1 else ""
        return _step("run_script", {"path": path, "args": args})
    match = re.match(r"^(?:run|execute)\s+((?:[A-Za-z]:\\|/|~|\./|\.\./)\S+\.(?:py|ps1|sh|bat|cmd))(?:\s+(.*))?$", text, flags=re.I)
    if match:
        return _step("run_script", {"path": match.group(1), "args": (match.group(2) or "").strip()})

    # Delete file
    match = re.match(r"^(?:delete|remove|erase)\s+(?:the\s+)?(?:file\s+)?(.+)$", text, flags=re.I)
    if match and not re.match(r"^(?:note|memory|reminder|task|workflow|event|conversation)\b", match.group(1), flags=re.I):
        return _step("delete_file", {"path": match.group(1).strip().strip("\"'")})

    # Close application
    match = re.match(r"^(?:close|quit|terminate)\s+(?:the\s+|my\s+)?(.+?)(?:\s+app(?:lication)?)?$", text, flags=re.I)
    if match:
        return _step("close_application", {"app": _strip_target(match.group(1))})

    # Open / launch / start
    match = re.match(r"^(?:open|launch|start)\s+(?:up\s+)?(.+)$", text, flags=re.I)
    if match:
        if re.match(r"^search\b", match.group(1), flags=re.I):
            return None
        raw_target = match.group(1).strip()
        # "open VS Code with project X" / "open website" forms.
        target = _strip_target(raw_target)
        if not target:
            return None
        if RECENT_PROJECT_RE.search(target):
            return None  # Handled by parse_plan / recent project logic.
        if _looks_like_website(target):
            return _step("open_website", {"url": _website_url(target)})
        path_hint: str | None = None
        path_split = re.match(r"^(.+?)\s+(?:with|in|at|for|on)\s+(.+)$", target, flags=re.I)
        if path_split:
            candidate_app, candidate_path = path_split.group(1).strip(), path_split.group(2).strip().strip("\"'")
            candidate_path = re.sub(r"^(?:the\s+|my\s+)?(?:project\s+(?:folder\s+|directory\s+)?|folder\s+|directory\s+)", "", candidate_path, flags=re.I).strip()
            if candidate_app.lower() in {"vscode", "vs code", "code", "visual studio code", "development environment", "my development environment", "editor", "my editor"} or re.search(r"[\\/]", candidate_path) or candidate_path.startswith("~"):
                target = candidate_app
                path_hint = candidate_path
        app_target = re.sub(r"\s+(?:app|application)$", "", target, flags=re.I).strip()
        params: dict[str, Any] = {"app": app_target}
        if path_hint:
            params["path"] = path_hint
        return _step("open_application", params)

    return None


def _split_clauses(text: str) -> list[str]:
    # "open calculator and open notepad" etc. Split on explicit sequence words and lists.
    strong = re.split(
        r"\s*(?:;\s*|,\s*|\s+(?:and\s+then|and\s+after\s+that|then)\s+)\s*",
        text,
        flags=re.I,
    )
    clauses: list[str] = []
    for chunk in strong:
        parts = re.split(rf"\s+and\s+(?={ACTION_VERB_RE}\b)", chunk, flags=re.I)
        clauses.extend(p.strip() for p in parts if p and p.strip())
    return clauses


def _title_for_steps(steps: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for step in steps:
        spec = TOOLS_BY_NAME.get(step["tool"], {})
        label = spec.get("label", step["tool"].replace("_", " ").title())
        params = step.get("params") or {}
        detail = params.get("app") or params.get("query") or params.get("url") or ""
        parts.append(f"{label} ({detail})" if detail else label)
    title = " → ".join(parts)
    return title[:120] if title else "Automation task"


def parse_plan(text: str) -> tuple[list[dict[str, Any]], str] | None:
    """Parse a single or multi-step local automation command. Returns (steps, title) or None."""
    original = _clean_command(text)
    if not original or len(original) > 800:
        return None
    low = original.lower()

    # Special combined plan: find most recent project and open it in the development environment.
    if RECENT_PROJECT_RE.search(original):
        has_open_intent = bool(OPEN_EDITOR_RE.search(original)) or bool(re.match(r"^(?:open|launch|start)\b", original, flags=re.I))
        # If the sentence begins with opening some *other* app, do not hijack it.
        if has_open_intent and not re.search(r"\b(?:open|launch|start)\s+(?:the\s+)?(?:calculator|notepad|paint|browser|website|file explorer|my files)\b", low):
            steps = [_step("recent_project", {})]
            if has_open_intent:
                steps.append(_step("open_application", {"app": "vscode", "path": "{{prev.path}}"}))
            return steps, _title_for_steps(steps)
        if re.match(r"^(?:find|locate|get|show|what(?:'s| is))\b", low):
            steps = [_step("recent_project", {})]
            return steps, _title_for_steps(steps)

    # "open calculator and notepad" → inherit "open" for the second item.
    inherit_verb: str | None = None
    inherit_match = re.match(r"^(open|launch|start|close)\s+(.+?)\s+and\s+([a-z0-9 ._&+-]+)$", original, flags=re.I)
    if inherit_match and not re.search(rf"\band\s+{ACTION_VERB_RE}\b", original, flags=re.I):
        verb = inherit_match.group(1)
        first_target = inherit_match.group(2).strip()
        # Avoid splitting a single website/app name containing "and" ("open intel and amd").
        if not _looks_like_website(first_target) and len(first_target) <= 60:
            clauses = [f"{verb} {first_target}", f"{verb} {inherit_match.group(3).strip()}"]
            steps: list[dict[str, Any]] = []
            for clause in clauses:
                step = parse_single_action(clause)
                if step is None:
                    return None
                steps.append(step)
            return steps, _title_for_steps(steps)

    clauses = _split_clauses(original)
    if not clauses:
        return None
    steps = []
    previous_verb: str | None = None
    for idx, clause in enumerate(clauses):
        if idx == 0 and RECENT_PROJECT_RE.search(clause):
            if OPEN_EDITOR_RE.search(original):
                # The rest of the sentence may be "and open it in VS Code" — handled by the special case above.
                pass
        step = parse_single_action(clause)
        if step is None and previous_verb:
            # "open calculator and notepad" where the split produced "notepad".
            step = parse_single_action(f"{previous_verb} {clause}")
        if step is None:
            return None
        if step["tool"] in {
            "open_application", "open_website", "close_application", "search_files", "read_document",
            "type_text", "run_script", "delete_file", "recent_project", "wait",
        }:
            verb_match = re.match(r"^(open|launch|start|close|search|find|wait|sleep|type|write|run|execute|delete|remove|read)\b", _clean_command(clause), flags=re.I)
            if verb_match:
                verb = verb_match.group(1).lower()
                previous_verb = {"launch": "open", "start": "open", "quit": "close", "write": "type", "execute": "run", "remove": "delete"}.get(verb, verb)
        steps.append(step)
        if len(steps) >= 12:
            break
    if not steps:
        return None
    return steps, _title_for_steps(steps)
