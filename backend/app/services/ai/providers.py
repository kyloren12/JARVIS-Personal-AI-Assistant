"""Real HTTP adapters for Google Gemini, Groq, and Ollama."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from ...utils import clean_text


class ProviderError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        kind: str = "error",
        retryable: bool = False,
        retry_after: float | None = None,
        status: int | None = None,
    ):
        super().__init__(message)
        self.kind = kind
        self.retryable = retryable
        self.retry_after = retry_after
        self.status = status


class ProviderUnavailable(ProviderError):
    pass


class RateLimitError(ProviderError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message, kind="rate_limit", retryable=True, retry_after=retry_after, status=429)


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if not raw:
        return None
    try:
        return max(0.0, min(float(raw), 60.0))
    except ValueError:
        return None


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return (response.text or "").strip()[:300]
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("status") or "")[:300]
        if isinstance(err, str):
            return err[:300]
        if payload.get("message"):
            return str(payload["message"])[:300]
    return ""


def _wrap_http_error(vendor: str, response: httpx.Response) -> ProviderError:
    status = response.status_code
    detail = _error_detail(response) or f"HTTP {status}"
    lowered = detail.lower()
    if status == 429:
        return RateLimitError(f"{vendor} rate limit reached: {detail}", _retry_after(response))
    if status in (401, 403):
        return ProviderError(
            f"{vendor} rejected the API key ({status}). Check the key in AI Core. {detail}",
            kind="auth",
            status=status,
        )
    if status == 404:
        return ProviderError(f"{vendor} could not find the model or endpoint: {detail}", kind="model_not_found", status=status)
    if status == 400:
        if "api key" in lowered or "api_key" in lowered:
            return ProviderError(f"{vendor} rejected the API key: {detail}", kind="auth", status=status)
        if "model" in lowered and ("not found" in lowered or "does not exist" in lowered or "invalid" in lowered):
            return ProviderError(f"{vendor} model error: {detail}", kind="model_not_found", status=status)
        return ProviderError(f"{vendor} rejected the request: {detail}", kind="bad_request", status=status)
    if status in (408, 409, 425, 500, 502, 503, 504):
        return ProviderError(f"{vendor} is temporarily unavailable ({status}): {detail}", kind="server", retryable=True, status=status)
    return ProviderError(f"{vendor} request failed ({status}): {detail}", kind="error", status=status)


def _network_error(vendor: str, exc: Exception) -> ProviderUnavailable:
    if isinstance(exc, httpx.TimeoutException):
        return ProviderUnavailable(f"{vendor} timed out. Check your connection and try again.", kind="timeout", retryable=True)
    return ProviderUnavailable(f"Cannot reach {vendor}: {exc}", kind="network", retryable=True)


class BaseProvider:
    provider_id = ""
    name = ""

    def __init__(self, settings_service: Any, client: httpx.AsyncClient):
        self.settings = settings_service
        self.client = client

    def config(self) -> dict[str, Any]:
        return self.settings.get()["ai"][self.provider_id]

    def model(self) -> str:
        return str(self.config().get("model") or "").strip()

    def api_key(self) -> str:
        return self.settings.get_api_key(self.provider_id)

    async def fetch_models(self, timeout: float = 10.0) -> list[str]:
        raise NotImplementedError

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        system: str | None,
        json_mode: bool,
        image_b64: str | None,
        image_mime: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        raise NotImplementedError


class GeminiProvider(BaseProvider):
    provider_id = "gemini"
    name = "Google Gemini"
    base_url = "https://generativelanguage.googleapis.com/v1beta"

    def _headers(self) -> dict[str, str]:
        key = self.api_key()
        if not key:
            raise ProviderUnavailable("No API key configured for Google Gemini.", kind="not_configured")
        return {"x-goog-api-key": key, "Content-Type": "application/json"}

    async def fetch_models(self, timeout: float = 10.0) -> list[str]:
        headers = self._headers()
        try:
            response = await self.client.get(
                f"{self.base_url}/models", headers=headers, params={"pageSize": 1000}, timeout=timeout
            )
        except httpx.HTTPError as exc:
            raise _network_error("Gemini", exc) from exc
        if response.status_code >= 400:
            raise _wrap_http_error("Gemini", response)
        payload = response.json()
        models: list[str] = []
        for item in payload.get("models", []):
            methods = item.get("supportedGenerationMethods") or []
            if methods and "generateContent" not in methods:
                continue
            name = str(item.get("name") or "").removeprefix("models/")
            if name:
                models.append(name)
        return sorted(set(models))

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        system: str | None,
        json_mode: bool,
        image_b64: str | None,
        image_mime: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        headers = self._headers()
        contents: list[dict[str, Any]] = []
        for message in messages:
            role = "model" if message.get("role") == "assistant" else "user"
            text = clean_text(message.get("content", ""), 30000)
            contents.append({"role": role, "parts": [{"text": text}]})
        if image_b64:
            if not contents or contents[-1]["role"] != "user":
                contents.append({"role": "user", "parts": [{"text": "Describe this camera frame."}]})
            contents[-1]["parts"].append({"inlineData": {"mimeType": image_mime, "data": image_b64}})
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        try:
            response = await self.client.post(
                f"{self.base_url}/models/{quote(model, safe='')}:generateContent",
                headers=headers,
                json=body,
                timeout=75.0,
            )
        except httpx.HTTPError as exc:
            raise _network_error("Gemini", exc) from exc
        if response.status_code >= 400:
            raise _wrap_http_error("Gemini", response)
        payload = response.json()
        candidates = payload.get("candidates") or []
        if not candidates:
            feedback = (payload.get("promptFeedback") or {}).get("blockReason")
            raise ProviderError(
                f"Gemini returned no answer{f' ({feedback})' if feedback else ''}. The request may have been blocked by safety filters.",
                kind="empty",
            )
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
        if not text:
            finish = candidates[0].get("finishReason") or "unknown"
            raise ProviderError(f"Gemini returned an empty response (finish reason: {finish}).")
        usage = payload.get("usageMetadata") or {}
        prompt_tokens = int(usage.get("promptTokenCount") or 0)
        completion_tokens = int(usage.get("candidatesTokenCount") or 0)
        total_tokens = int(usage.get("totalTokenCount") or (prompt_tokens + completion_tokens))
        model_version = str(payload.get("modelVersion") or model)
        return {
            "text": text,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "model": model_version.replace("models/", "") or model,
        }


class GroqProvider(BaseProvider):
    provider_id = "groq"
    name = "Groq"
    base_url = "https://api.groq.com/openai/v1"

    def _headers(self) -> dict[str, str]:
        key = self.api_key()
        if not key:
            raise ProviderUnavailable("No API key configured for Groq.", kind="not_configured")
        return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    async def fetch_models(self, timeout: float = 10.0) -> list[str]:
        headers = self._headers()
        try:
            response = await self.client.get(f"{self.base_url}/models", headers=headers, timeout=timeout)
        except httpx.HTTPError as exc:
            raise _network_error("Groq", exc) from exc
        if response.status_code >= 400:
            raise _wrap_http_error("Groq", response)
        payload = response.json()
        return sorted({str(item.get("id")) for item in payload.get("data", []) if item.get("id")})

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        system: str | None,
        json_mode: bool,
        image_b64: str | None,
        image_mime: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        headers = self._headers()
        wire: list[dict[str, Any]] = []
        if system:
            wire.append({"role": "system", "content": system})
        for idx, message in enumerate(messages):
            role = message.get("role") if message.get("role") in {"user", "assistant", "system"} else "user"
            text = clean_text(message.get("content", ""), 30000)
            is_last_user = image_b64 and idx == len(messages) - 1 and role == "user"
            if is_last_user:
                wire.append(
                    {
                        "role": role,
                        "content": [
                            {"type": "text", "text": text or "Describe this camera frame."},
                            {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{image_b64}"}},
                        ],
                    }
                )
            else:
                wire.append({"role": role, "content": text})
        body: dict[str, Any] = {
            "model": model,
            "messages": wire,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            response = await self.client.post(
                f"{self.base_url}/chat/completions", headers=headers, json=body, timeout=75.0
            )
        except httpx.HTTPError as exc:
            raise _network_error("Groq", exc) from exc
        if response.status_code >= 400:
            raise _wrap_http_error("Groq", response)
        payload = response.json()
        choices = payload.get("choices") or []
        if not choices:
            raise ProviderError("Groq returned no answer.", kind="empty")
        message = choices[0].get("message") or {}
        text = str(message.get("content") or message.get("reasoning") or "").strip()
        if not text:
            raise ProviderError("Groq returned an empty response.", kind="empty")
        usage = payload.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
        return {
            "text": text,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "model": str(payload.get("model") or model),
        }


class OllamaProvider(BaseProvider):
    provider_id = "ollama"
    name = "Ollama (local)"

    def base_url(self) -> str:
        raw = str(self.config().get("base_url") or "http://127.0.0.1:11434").strip().rstrip("/")
        if not raw.startswith(("http://", "https://")):
            raw = "http://" + raw
        return raw

    def _headers(self) -> dict[str, str]:
        if not self.base_url().startswith(("http://127.0.0.1", "http://localhost", "https://127.0.0.1", "https://localhost")):
            key = self.api_key()
            if key:
                return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        return {"Content-Type": "application/json"}

    async def fetch_models(self, timeout: float = 3.0) -> list[str]:
        base = self.base_url()
        try:
            response = await self.client.get(f"{base}/api/tags", headers=self._headers(), timeout=timeout)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(
                f"Ollama is not reachable at {base}. Start Ollama, then refresh.", kind="network", retryable=True
            ) from exc
        if response.status_code >= 400:
            raise _wrap_http_error("Ollama", response)
        payload = response.json()
        models = []
        for item in payload.get("models", []):
            name = str(item.get("name") or item.get("model") or "").strip()
            if name:
                models.append(name)
        return sorted(set(models))

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        system: str | None,
        json_mode: bool,
        image_b64: str | None,
        image_mime: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        base = self.base_url()
        wire: list[dict[str, Any]] = []
        if system:
            wire.append({"role": "system", "content": system})
        for idx, message in enumerate(messages):
            role = message.get("role") if message.get("role") in {"user", "assistant", "system"} else "user"
            item: dict[str, Any] = {"role": role, "content": clean_text(message.get("content", ""), 30000)}
            if image_b64 and idx == len(messages) - 1 and role == "user":
                item["images"] = [image_b64]
            wire.append(item)
        body: dict[str, Any] = {
            "model": model,
            "messages": wire,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if json_mode:
            body["format"] = "json"
        try:
            response = await self.client.post(f"{base}/api/chat", headers=self._headers(), json=body, timeout=150.0)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "Ollama took too long to answer. A smaller model or lower context may help.",
                kind="timeout",
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise _network_error("Ollama", exc) from exc
        if response.status_code >= 400:
            err = _wrap_http_error("Ollama", response)
            if response.status_code == 404:
                raise ProviderError(
                    f"Ollama model '{model}' is not installed. Run: ollama pull {model}",
                    kind="model_not_found",
                    status=404,
                ) from err
            raise err
        payload = response.json()
        text = str((payload.get("message") or {}).get("content") or "").strip()
        if not text:
            raise ProviderError("Ollama returned an empty response.", kind="empty")
        prompt_tokens = int(payload.get("prompt_eval_count") or 0)
        completion_tokens = int(payload.get("eval_count") or 0)
        return {
            "text": text,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "model": str(payload.get("model") or model),
        }
