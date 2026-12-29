"""Web search without an API key. Uses Bing HTML with a DuckDuckGo fallback."""

from __future__ import annotations

import base64
import binascii
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)


class SearchError(RuntimeError):
    pass


class _BingParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._result: dict[str, Any] | None = None
        self._in_h2 = False
        self._in_title = False
        self._in_snippet = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()
        if tag == "li" and "b_algo" in classes and self._result is None:
            self._result = {"title": [], "snippet": [], "href": ""}
            return
        if self._result is None:
            return
        if tag == "h2":
            self._in_h2 = True
        elif tag == "a" and self._in_h2 and not self._result["href"]:
            self._result["href"] = attr.get("href") or ""
            self._in_title = True
        elif tag == "p" and not self._in_snippet and not self._result["snippet"]:
            self._in_snippet = True

    def handle_endtag(self, tag: str) -> None:
        if self._result is None:
            return
        if tag == "a" and self._in_title:
            self._in_title = False
        elif tag == "h2":
            self._in_h2 = False
            self._in_title = False
        elif tag == "p" and self._in_snippet:
            self._in_snippet = False
        elif tag == "li":
            title = " ".join("".join(self._result["title"]).split())
            snippet = " ".join("".join(self._result["snippet"]).split())
            href = self._decode_url(self._result["href"])
            if title and href.startswith("http"):
                self.results.append({"title": title, "url": href, "snippet": snippet})
            self._result = None

    def handle_data(self, data: str) -> None:
        if self._result is None:
            return
        if self._in_title:
            self._result["title"].append(data)
        elif self._in_snippet:
            self._result["snippet"].append(data)

    @staticmethod
    def _decode_url(href: str) -> str:
        if not href:
            return ""
        if "bing.com/ck/a" in href:
            try:
                query = parse_qs(urlparse(href).query)
                encoded = (query.get("u") or [""])[0]
                if encoded.startswith("a1"):
                    encoded = encoded[2:]
                    padding = "=" * (-len(encoded) % 4)
                    decoded = base64.urlsafe_b64decode(encoded + padding).decode("utf-8", errors="ignore")
                    if decoded.startswith("http"):
                        return decoded
            except (ValueError, binascii.Error, UnicodeDecodeError):
                pass
        if href.startswith("http"):
            return href
        return ""


class _DuckLiteParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, str]] = []
        self._current: dict[str, Any] | None = None
        self._capture: str | None = None
        self._pending_link: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()
        if tag == "a" and "result-link" in classes:
            self._current = {"title": [], "snippet": [], "href": attr.get("href") or ""}
            self._capture = "title"
        elif tag == "td" and "result-snippet" in classes:
            if self._current is not None:
                self._capture = "snippet"

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._capture == "title":
            self._capture = None
        elif tag == "td" and self._capture == "snippet":
            self._capture = None
        elif tag == "tr" and self._current is not None and self._current["snippet"]:
            self._finish()

    def handle_data(self, data: str) -> None:
        if self._current is not None and self._capture:
            self._current[self._capture].append(data)

    def _finish(self) -> None:
        if self._current is None:
            return
        title = " ".join("".join(self._current["title"]).split())
        snippet = " ".join("".join(self._current["snippet"]).split())
        href = self._decode_url(self._current["href"])
        if title and href.startswith("http"):
            self.results.append({"title": title, "url": href, "snippet": snippet})
        self._current = None

    @staticmethod
    def _decode_url(href: str) -> str:
        if "uddg=" in href:
            try:
                query = parse_qs(urlparse(href).query)
                return unquote((query.get("uddg") or [""])[0])
            except ValueError:
                return ""
        return href if href.startswith("http") else ""


class SearchService:
    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(18.0, connect=8.0),
                follow_redirects=True,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept-Language": "en-US,en;q=0.9",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        query = (query or "").strip()
        if not query:
            raise SearchError("Search query is empty")
        limit = max(1, min(int(limit or 5), 10))
        errors: list[str] = []
        client = await self._get_client()

        # Primary: Bing HTML (no key needed).
        try:
            response = await client.get(
                "https://www.bing.com/search",
                params={"q": query, "setlang": "en", "count": str(max(limit + 2, 8))},
            )
            response.raise_for_status()
            parser = _BingParser()
            parser.feed(response.text)
            if parser.results:
                return {"query": query, "provider": "bing", "results": parser.results[:limit]}
            errors.append("Bing returned no results")
        except Exception as exc:  # noqa: BLE001 - try fallback engine
            errors.append(f"Bing: {exc}")

        # Fallback: DuckDuckGo Lite.
        try:
            response = await client.get("https://lite.duckduckgo.com/lite/", params={"q": query})
            response.raise_for_status()
            html = response.text
            if "anomaly" in html.lower() and "result-link" not in html:
                raise SearchError("DuckDuckGo asked for a bot check")
            parser2 = _DuckLiteParser()
            parser2.feed(html)
            if parser2.results:
                return {"query": query, "provider": "duckduckgo", "results": parser2.results[:limit]}
            errors.append("DuckDuckGo returned no results")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"DuckDuckGo: {exc}")

        raise SearchError("Web search failed. " + " | ".join(errors))
