"""Provider manager: verification, usage tracking, retries, rate limits, and routing."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ...database import Database
from ...events import EventHub
from ...settings_defaults import PROVIDERS
from ...utils import now_iso
from ..settings_service import PROVIDER_NAMES, PROVIDER_SETUP_URLS
from .providers import (
    BaseProvider,
    GeminiProvider,
    GroqProvider,
    OllamaProvider,
    ProviderError,
    ProviderUnavailable,
    RateLimitError,
)

logger = logging.getLogger("jarvis.ai")

CACHE_TTL = 45.0
UNCONFIGURED_TTL = 10.0

GEMINI = "gemini"
GROQ = "groq"
OLLAMA = "ollama"


class ProviderManager:
    def __init__(self, settings_service: Any, db: Database, hub: EventHub, notifications: Any | None = None):
        self.settings = settings_service
        self.db = db
        self.hub = hub
        self.notifications = notifications
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(75.0, connect=8.0),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )
        self._providers: dict[str, BaseProvider] = {
            "gemini": GeminiProvider(settings_service, self._client),
            "groq": GroqProvider(settings_service, self._client),
            "ollama": OllamaProvider(settings_service, self._client),
        }
        self._cache: dict[str, dict[str, Any]] = {}
        self._cooldown_until: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {pid: asyncio.Lock() for pid in PROVIDERS}
        self._call_locks: dict[str, asyncio.Lock] = {pid: asyncio.Lock() for pid in PROVIDERS}

    async def close(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------
    # Verification and status
    # ------------------------------------------------------------------
    def _empty_cache(self, provider: str, error: str) -> dict[str, Any]:
        return {
            "provider": provider,
            "models": [],
            "available": False,
            "last_error": error,
            "checked_at": time.monotonic(),
            "checked_at_iso": now_iso(),
        }

    def _cached(self, provider: str) -> dict[str, Any] | None:
        entry = self._cache.get(provider)
        if not entry:
            return None
        ttl = CACHE_TTL if entry.get("available") else UNCONFIGURED_TTL
        if time.monotonic() - float(entry.get("checked_at", 0.0)) > ttl:
            return None
        return entry

    def _cache_valid(self, provider: str) -> dict[str, Any]:
        return self._cache.get(provider) or self._empty_cache(provider, "Not checked yet")

    async def refresh_provider(self, provider: str, force: bool = False) -> dict[str, Any]:
        if provider not in PROVIDERS:
            raise ProviderError(f"Unknown AI provider: {provider}")
        if not force:
            cached = self._cached(provider)
            if cached is not None:
                return cached
        lock = self._locks[provider]
        async with lock:
            if not force:
                cached = self._cached(provider)
                if cached is not None:
                    return cached
            adapter = self._providers[provider]
            cfg = adapter.config()
            public_cfg = self.settings.provider_public(provider)
            if not cfg.get("enabled", True):
                entry = self._empty_cache(provider, "Disabled in settings")
                self._cache[provider] = entry
                return entry
            if provider in ("gemini", "groq") and not public_cfg.get("has_api_key"):
                entry = self._empty_cache(provider, f"No API key configured for {adapter.name}")
                self._cache[provider] = entry
                return entry
            model = adapter.model()
            if not model:
                entry = self._empty_cache(provider, "No model is configured")
                self._cache[provider] = entry
                return entry
            try:
                models = await adapter.fetch_models(timeout=3.0 if provider == "ollama" else 12.0)
                if model not in models:
                    if models:
                        error = (
                            f"Configured model '{model}' is not available. "
                            f"Choose a model from the fetched list or set another model ID."
                        )
                    else:
                        error = "The provider returned no usable models for this account."
                    entry = {
                        "provider": provider,
                        "models": models,
                        "available": False,
                        "last_error": error,
                        "checked_at": time.monotonic(),
                        "checked_at_iso": now_iso(),
                    }
                else:
                    entry = {
                        "provider": provider,
                        "models": models,
                        "available": True,
                        "last_error": None,
                        "checked_at": time.monotonic(),
                        "checked_at_iso": now_iso(),
                    }
            except ProviderError as exc:
                entry = {
                    "provider": provider,
                    "models": [],
                    "available": False,
                    "last_error": str(exc),
                    "checked_at": time.monotonic(),
                    "checked_at_iso": now_iso(),
                }
            except Exception as exc:  # noqa: BLE001 - keep the app resilient
                logger.exception("Provider check failed for %s", provider)
                entry = self._empty_cache(provider, f"Verification failed: {exc}")
            self._cache[provider] = entry
            return entry

    async def summary(self, refresh: bool = False) -> dict[str, Any]:
        settings = self.settings.get()
        ai = settings["ai"]
        results = await asyncio.gather(
            *(self.refresh_provider(pid, force=refresh) for pid in PROVIDERS),
            return_exceptions=True,
        )
        providers: dict[str, Any] = {}
        for pid, result in zip(PROVIDERS, results):
            if isinstance(result, Exception):
                cache = self._empty_cache(pid, f"Verification failed: {result}")
            else:
                cache = result
            cfg = ai[pid]
            public_cfg = self.settings.provider_public(pid)
            enabled = bool(cfg.get("enabled", True))
            has_key = bool(public_cfg.get("has_api_key"))
            adapter = self._providers[pid]
            info: dict[str, Any] = {
                "id": pid,
                "name": PROVIDER_NAMES[pid],
                "enabled": enabled,
                "configured": True if pid == "ollama" else has_key,
                "has_api_key": has_key,
                "api_key_hint": public_cfg.get("api_key_hint", ""),
                "model": cfg.get("model", ""),
                "available": bool(cache.get("available")) and enabled,
                "last_error": cache.get("last_error"),
                "models": list(cache.get("models") or []),
                "setup_url": PROVIDER_SETUP_URLS[pid],
            }
            if pid == "ollama":
                info["base_url"] = cfg.get("base_url", "http://127.0.0.1:11434")
            providers[pid] = info
        return {
            "routing_mode": ai["routing_mode"],
            "preferred_provider": ai["preferred_provider"],
            "allow_fallback": bool(ai["allow_fallback"]),
            "providers": providers,
        }

    async def refresh_models(self, provider: str | None = None) -> dict[str, Any]:
        if provider:
            if provider not in PROVIDERS:
                raise ProviderError(f"Unknown AI provider: {provider}")
            await self.refresh_provider(provider, force=True)
            return await self.summary(refresh=False)
        return await self.summary(refresh=True)

    def invalidate(self, provider: str | None = None) -> None:
        """Called after settings or keys change so the next summary re-verifies."""
        if provider:
            self._cache.pop(provider, None)
        else:
            self._cache.clear()

    # ------------------------------------------------------------------
    # Usage tracking
    # ------------------------------------------------------------------
    def record_usage(
        self,
        provider: str,
        model: str,
        *,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        latency_ms: int = 0,
        ok: bool = True,
        error: str | None = None,
    ) -> None:
        try:
            self.db.execute(
                "INSERT INTO ai_usage(provider, model, prompt_tokens, completion_tokens, total_tokens, latency_ms, ok, error, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    provider,
                    model or "",
                    int(prompt_tokens),
                    int(completion_tokens),
                    int(total_tokens or (prompt_tokens + completion_tokens)),
                    int(latency_ms),
                    1 if ok else 0,
                    (error or "")[:500] if error else None,
                    now_iso(),
                ),
            )
        except Exception:  # noqa: BLE001 - usage logging must never break a reply
            logger.exception("Failed to record AI usage")

    def get_usage_summary(self, days: int = 7) -> dict[str, Any]:
        days = max(1, min(int(days or 7), 90))
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        since_day = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
        today_iso = today_start.isoformat(timespec="seconds").replace("+00:00", "Z")
        days_prefix = since_day.strftime("%Y-%m-%d")

        def bucket(where: str = "", params: tuple[Any, ...] = ()) -> dict[str, int]:
            row = self.db.one(
                f"SELECT COUNT(*) AS requests, COALESCE(SUM(total_tokens),0) AS tokens, "
                f"COALESCE(SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END),0) AS errors FROM ai_usage {where}",
                params,
            ) or {}
            return {
                "requests": int(row.get("requests") or 0),
                "tokens": int(row.get("tokens") or 0),
                "errors": int(row.get("errors") or 0),
            }

        by_provider_rows = self.db.query(
            "SELECT provider, COUNT(*) AS requests, COALESCE(SUM(total_tokens),0) AS tokens, "
            "COALESCE(AVG(latency_ms),0) AS avg_latency_ms, "
            "COALESCE(SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END),0) AS errors "
            "FROM ai_usage WHERE created_at >= ? GROUP BY provider ORDER BY requests DESC",
            (days_prefix,),
        )
        by_provider = [
            {
                "provider": r["provider"],
                "requests": int(r["requests"]),
                "tokens": int(r["tokens"]),
                "avg_latency_ms": int(round(float(r["avg_latency_ms"] or 0))),
                "errors": int(r["errors"]),
            }
            for r in by_provider_rows
        ]
        day_rows = self.db.query(
            "SELECT substr(created_at,1,10) AS date, COUNT(*) AS requests, COALESCE(SUM(total_tokens),0) AS tokens "
            "FROM ai_usage WHERE created_at >= ? GROUP BY substr(created_at,1,10)",
            (days_prefix,),
        )
        day_map = {r["date"]: r for r in day_rows}
        by_day = []
        for offset in range(days):
            date_str = (since_day + timedelta(days=offset)).strftime("%Y-%m-%d")
            row = day_map.get(date_str)
            by_day.append(
                {
                    "date": date_str,
                    "requests": int(row["requests"]) if row else 0,
                    "tokens": int(row["tokens"]) if row else 0,
                }
            )
        recent_rows = self.db.query("SELECT * FROM ai_usage ORDER BY id DESC LIMIT 25")
        recent = [
            {
                "id": r["id"],
                "provider": r["provider"],
                "model": r["model"],
                "prompt_tokens": r["prompt_tokens"],
                "completion_tokens": r["completion_tokens"],
                "total_tokens": r["total_tokens"],
                "latency_ms": r["latency_ms"],
                "ok": bool(r["ok"]),
                "error": r.get("error"),
                "created_at": r["created_at"],
            }
            for r in recent_rows
        ]
        return {
            "today": bucket("WHERE created_at >= ?", (today_iso,)),
            "total": bucket(),
            "by_provider": by_provider,
            "by_day": by_day,
            "recent": recent,
        }

    # ------------------------------------------------------------------
    # Routing and calls
    # ------------------------------------------------------------------
    def _routing_plan(self, complex_task: bool, routing_mode: str, preferred: str, allow_fallback: bool) -> list[str]:
        if routing_mode == "local_only":
            return [OLLAMA]
        if routing_mode == "prefer_provider":
            ordered = [preferred] + [p for p in (GROQ, GEMINI, OLLAMA) if p != preferred]
        elif complex_task:
            ordered = [GEMINI, GROQ, OLLAMA]
        else:
            ordered = [GROQ, GEMINI, OLLAMA]
        # Gemini is used for complex reasoning; Ollama is local and used as a fallback.
        # allow_fallback is applied after the first available provider is selected.
        return ordered

    async def _call_provider(
        self,
        provider: str,
        messages: list[dict[str, str]],
        system: str | None,
        json_mode: bool,
        image_b64: str | None,
        image_mime: str,
        max_tokens: int,
        task_type: str,
    ) -> dict[str, Any]:
        adapter = self._providers[provider]
        model = adapter.model()
        now = time.monotonic()
        cooldown = self._cooldown_until.get(provider, 0.0)
        if cooldown > now:
            wait = cooldown - now
            if wait <= 3.0:
                await asyncio.sleep(wait)
            else:
                raise RateLimitError(f"{adapter.name} is cooling down after a rate limit. Try again in {int(wait)} seconds.")
        last_exc: ProviderError | None = None
        async with self._call_locks[provider]:
            for attempt in range(2):
                started = time.perf_counter()
                try:
                    result = await adapter.chat(
                        model=model,
                        messages=messages,
                        system=system,
                        json_mode=json_mode,
                        image_b64=image_b64,
                        image_mime=image_mime,
                        max_tokens=max_tokens,
                        temperature=0.4,
                    )
                except ProviderError as exc:
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    last_exc = exc
                    self.record_usage(provider, model, latency_ms=latency_ms, ok=False, error=str(exc))
                    if isinstance(exc, RateLimitError):
                        retry_after = exc.retry_after if exc.retry_after is not None else 10.0
                        self._cooldown_until[provider] = time.monotonic() + max(1.0, retry_after)
                        if attempt == 0 and retry_after <= 2.0:
                            await asyncio.sleep(retry_after + 0.1)
                            continue
                        break
                    if exc.retryable and attempt == 0:
                        await asyncio.sleep(0.8)
                        continue
                    break
                except Exception as exc:  # noqa: BLE001 - never crash chat because of a provider bug
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    self.record_usage(provider, model, latency_ms=latency_ms, ok=False, error=str(exc))
                    last_exc = ProviderError(f"{adapter.name} failed unexpectedly: {exc}", kind="error")
                    if attempt == 0:
                        await asyncio.sleep(0.6)
                        continue
                    break
                latency_ms = int((time.perf_counter() - started) * 1000)
                self.record_usage(
                    provider,
                    result.get("model") or model,
                    prompt_tokens=result.get("prompt_tokens", 0),
                    completion_tokens=result.get("completion_tokens", 0),
                    total_tokens=result.get("total_tokens", 0),
                    latency_ms=latency_ms,
                    ok=True,
                )
                self._cooldown_until.pop(provider, None)
                return {
                    "text": result["text"],
                    "provider": provider,
                    "provider_name": adapter.name,
                    "model": result.get("model") or model,
                    "usage": {
                        "prompt_tokens": int(result.get("prompt_tokens") or 0),
                        "completion_tokens": int(result.get("completion_tokens") or 0),
                        "total_tokens": int(result.get("total_tokens") or 0),
                    },
                    "latency_ms": latency_ms,
                    "task_type": task_type,
                    "fallback_from": None,
                }
        assert last_exc is not None
        raise last_exc

    async def complete(
        self,
        messages: list[dict[str, str]],
        system: str | None = None,
        *,
        complex_task: bool = False,
        json_mode: bool = False,
        task_type: str = "chat",
        image_b64: str | None = None,
        image_mime: str = "image/jpeg",
        max_tokens: int = 1400,
        explicit_provider: str | None = None,
        bypass_router: bool = False,
    ) -> dict[str, Any]:
        """Route to an available, verified provider. Raises ProviderUnavailable with a clear reason."""
        settings = self.settings.get()
        ai = settings["ai"]
        routing_mode = ai["routing_mode"]
        preferred = ai["preferred_provider"]
        allow_fallback = bool(ai["allow_fallback"])

        if explicit_provider:
            if explicit_provider not in PROVIDERS:
                raise ProviderUnavailable(f"Unknown AI provider: {explicit_provider}")
            order = [explicit_provider]
            allow_fallback = False
        elif bypass_router:
            order = [explicit_provider] if explicit_provider else [preferred] + [p for p in PROVIDERS if p != preferred]
            allow_fallback = False
        else:
            order = self._routing_plan(complex_task, routing_mode, preferred, allow_fallback)

        skipped: list[str] = []
        first_attempted: str | None = None
        tried_any = False
        unavailable_reasons: list[str] = []
        for provider in order:
            cache = await self.refresh_provider(provider)
            if not cache.get("available"):
                reason = cache.get("last_error") or "not available"
                if explicit_provider:
                    raise ProviderUnavailable(f"{PROVIDER_NAMES[provider]} is not available: {reason}")
                if routing_mode == "prefer_provider" and provider == preferred and not allow_fallback:
                    raise ProviderUnavailable(
                        f"Preferred provider {PROVIDER_NAMES[provider]} is not available: {reason}. "
                        "Enable fallback or choose another provider in AI Core."
                    )
                skipped.append(f"{PROVIDER_NAMES[provider]}: {reason}")
                unavailable_reasons.append(f"{PROVIDER_NAMES[provider]}: {reason}")
                continue
            adapter = self._providers[provider]
            if first_attempted is None:
                first_attempted = provider
            tried_any = True
            try:
                result = await self._call_provider(
                    provider=provider,
                    messages=messages,
                    system=system,
                    json_mode=json_mode,
                    image_b64=image_b64,
                    image_mime=image_mime,
                    max_tokens=max_tokens,
                    task_type=task_type,
                )
            except ProviderError as exc:
                self._cache[provider] = {**cache, "available": False, "last_error": str(exc), "checked_at": time.monotonic()}
                unavailable_reasons.append(f"{PROVIDER_NAMES[provider]}: {exc}")
                if not allow_fallback:
                    raise ProviderUnavailable(str(exc)) from exc
                continue
            if result["provider"] != first_attempted:
                result["fallback_from"] = first_attempted
                result["notice"] = (
                    f"{PROVIDER_NAMES[first_attempted]} was unavailable. Answered with {result['provider_name']} instead."
                )
            elif skipped and routing_mode == "prefer_provider" and result["provider"] != preferred:
                result["fallback_from"] = preferred
                result["notice"] = f"{PROVIDER_NAMES[preferred]} was unavailable. Answered with {result['provider_name']} instead."
            return result

        if not tried_any:
            if routing_mode == "local_only":
                detail = (
                    "Local-only mode is on and Ollama is not available. Start Ollama and install a model, "
                    "or switch routing mode in AI Core."
                )
            else:
                detail = (
                    "No AI provider is available. Add a Gemini or Groq API key in AI Core, or start Ollama. "
                    "Local features still work without AI."
                )
            reasons = "; ".join(dict.fromkeys(unavailable_reasons))
            raise ProviderUnavailable(f"{detail}" + (f" Details: {reasons}" if reasons else ""))
        reasons = "; ".join(dict.fromkeys(unavailable_reasons))
        raise ProviderUnavailable(f"AI request failed. {reasons}".strip())

    async def test_provider(self, provider: str) -> dict[str, Any]:
        """Verify a provider with a real minimal completion. Returns ok/message/model/latency."""
        if provider not in PROVIDERS:
            return {"ok": False, "provider": provider, "model": "", "message": f"Unknown provider: {provider}", "latency_ms": 0}
        started = time.perf_counter()
        cache = await self.refresh_provider(provider, force=True)
        adapter = self._providers[provider]
        model = adapter.model()
        if not cache.get("available"):
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "message": cache.get("last_error") or "Provider is not available",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        try:
            result = await self._call_provider(
                provider=provider,
                messages=[{"role": "user", "content": "Reply with the single word OK."}],
                system="You are a connection test. Reply with OK only.",
                json_mode=False,
                image_b64=None,
                image_mime="image/jpeg",
                max_tokens=16,
                task_type="test",
            )
            return {
                "ok": True,
                "provider": provider,
                "model": result["model"],
                "message": f"Connection OK. {adapter.name} answered.",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        except ProviderError as exc:
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "message": str(exc),
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
