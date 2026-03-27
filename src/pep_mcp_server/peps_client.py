"""Client utilities for fetching and searching Python PEP metadata/content."""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

import httpx

PEPS_INDEX_URL = "https://peps.python.org/api/peps.json"
PEP_RAW_URL_TEMPLATE = "https://raw.githubusercontent.com/python/peps/main/peps/pep-{padded}.rst"
PEP_BLOB_PLAIN_TEMPLATE = (
    "https://github.com/python/peps/blob/main/peps/pep-{padded}.rst?plain=1"
)

# Defaults tuned for smaller MCP payloads (full PEPs can be very large).
DEFAULT_MAX_FULL_CONTENT_CHARS = 20_000
DEFAULT_EXCERPT_MAX_CHARS = 5_000
DEFAULT_EXCERPT_MAX_MATCHES = 5


class PepsClient:
    """Fetch and cache Python PEP metadata/content."""

    def __init__(self, ttl_seconds: int = 300, timeout_seconds: float = 20.0) -> None:
        self._ttl_seconds = ttl_seconds
        self._timeout_seconds = timeout_seconds
        self._cache_lock = asyncio.Lock()
        self._cached_index: dict[str, dict[str, Any]] | None = None
        self._cached_at: float = 0.0

    async def list_active_peps(self) -> list[dict[str, Any]]:
        """Return compact metadata for active PEPs only."""
        index = await self._get_index()
        return self._to_compact_active_list(index)

    async def search_active_peps(self, query: str) -> list[dict[str, Any]]:
        """Search active PEP titles using case-insensitive substring matching."""
        normalized_query = query.strip().lower()
        if not normalized_query:
            return []

        active = await self.list_active_peps()
        return [
            pep
            for pep in active
            if normalized_query in str(pep.get("title", "")).lower()
        ]

    async def get_pep_context(
        self,
        pep: int | str,
        query: str | None = None,
        excerpt_context_lines: int = 3,
        max_full_content_chars: int | None = None,
    ) -> dict[str, Any]:
        """Return metadata and full content or focused excerpt for a single PEP."""
        pep_number = self._normalize_pep_number(pep)
        padded = self._pad_pep_number(pep_number)
        index = await self._get_index()
        metadata = index.get(str(pep_number), {})

        text = await self._fetch_pep_text(padded)
        result: dict[str, Any] = {
            "number": pep_number,
            "title": metadata.get("title"),
            "status": metadata.get("status"),
            "type": metadata.get("type"),
            "topic": metadata.get("topic"),
            "created": metadata.get("created"),
            "url": metadata.get("url"),
        }

        limit = self._resolve_full_content_limit(max_full_content_chars)

        query_value = (query or "").strip()
        if query_value:
            excerpt = self.extract_relevant_excerpt(
                text=text,
                query=query_value,
                context_lines=excerpt_context_lines,
            )
            result["query"] = query_value
            result["excerpt"] = excerpt
            result["content_truncated"] = bool(excerpt)
            if not excerpt:
                result["content"] = self._truncate_text(text, limit)
                result["content_truncated"] = result["content"] != text
            return result

        result["content"] = self._truncate_text(text, limit)
        result["content_truncated"] = result["content"] != text
        return result

    async def _get_index(self) -> dict[str, dict[str, Any]]:
        now = time.monotonic()
        if self._cached_index is not None and (now - self._cached_at) < self._ttl_seconds:
            return self._cached_index

        async with self._cache_lock:
            now = time.monotonic()
            if self._cached_index is not None and (now - self._cached_at) < self._ttl_seconds:
                return self._cached_index

            payload = await self._http_get_json(PEPS_INDEX_URL)
            if not isinstance(payload, dict):
                raise ValueError("Unexpected response shape from peps.json")
            self._cached_index = payload
            self._cached_at = time.monotonic()
            return payload

    async def _fetch_pep_text(self, padded: str) -> str:
        primary_url = PEP_RAW_URL_TEMPLATE.format(padded=padded)
        fallback_url = PEP_BLOB_PLAIN_TEMPLATE.format(padded=padded)

        try:
            return await self._http_get_text(primary_url)
        except httpx.HTTPError:
            return await self._http_get_text(fallback_url)

    async def _http_get_json(self, url: str) -> Any:
        timeout = httpx.Timeout(self._timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.json()

    async def _http_get_text(self, url: str) -> str:
        timeout = httpx.Timeout(self._timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.text

    def _to_compact_active_list(
        self, index: dict[str, dict[str, Any]]
    ) -> list[dict[str, Any]]:
        compact: list[dict[str, Any]] = []
        for key, data in index.items():
            if data.get("status") != "Active":
                continue
            try:
                number = int(key)
            except ValueError:
                continue
            compact.append(
                {
                    "number": number,
                    "title": data.get("title"),
                    "type": data.get("type"),
                    "topic": data.get("topic"),
                    "created": data.get("created"),
                    "url": data.get("url"),
                }
            )
        compact.sort(key=lambda item: int(item["number"]))
        return compact

    @staticmethod
    def _normalize_pep_number(pep: int | str) -> int:
        if isinstance(pep, int):
            if pep < 0:
                raise ValueError("PEP number must be non-negative")
            return pep

        text = str(pep).strip().lower()
        match = re.search(r"(\d+)", text)
        if not match:
            raise ValueError(f"Invalid PEP identifier: {pep!r}")
        return int(match.group(1))

    @staticmethod
    def _pad_pep_number(number: int) -> str:
        return f"{number:04d}"

    @staticmethod
    def _resolve_full_content_limit(max_full_content_chars: int | None) -> int | None:
        """Return max chars for full body, or None for no limit.

        ``None`` uses DEFAULT_MAX_FULL_CONTENT_CHARS. ``0`` means unlimited.
        """
        if max_full_content_chars is None:
            return DEFAULT_MAX_FULL_CONTENT_CHARS
        if max_full_content_chars == 0:
            return None
        return max_full_content_chars

    @staticmethod
    def _truncate_text(text: str, max_chars: int | None) -> str:
        if max_chars is None or len(text) <= max_chars:
            return text
        return text[: max_chars - 3] + "..."

    @staticmethod
    def extract_relevant_excerpt(
        text: str,
        query: str,
        context_lines: int = 3,
        max_matches: int = DEFAULT_EXCERPT_MAX_MATCHES,
        max_chars: int = DEFAULT_EXCERPT_MAX_CHARS,
    ) -> str:
        """Return compact excerpts around query matches."""
        query_lower = query.lower()
        if not query_lower:
            return ""

        lines = text.splitlines()
        match_indices = [
            idx for idx, line in enumerate(lines) if query_lower in line.lower()
        ]
        if not match_indices:
            return ""

        ranges: list[tuple[int, int]] = []
        for idx in match_indices[:max_matches]:
            start = max(0, idx - context_lines)
            end = min(len(lines) - 1, idx + context_lines)
            ranges.append((start, end))

        merged: list[tuple[int, int]] = []
        for start, end in ranges:
            if not merged or start > merged[-1][1] + 1:
                merged.append((start, end))
            else:
                prev_start, prev_end = merged[-1]
                merged[-1] = (prev_start, max(prev_end, end))

        parts: list[str] = []
        for start, end in merged:
            block = [f"{line_no + 1}: {lines[line_no]}" for line_no in range(start, end + 1)]
            parts.append("\n".join(block))

        excerpt = "\n\n...\n\n".join(parts)
        if len(excerpt) > max_chars:
            excerpt = excerpt[: max_chars - 3] + "..."
        return excerpt
