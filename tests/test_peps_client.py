"""Tests for PEP metadata and content helpers."""

from __future__ import annotations

import pytest

from pep_mcp_server.peps_client import PepsClient


@pytest.mark.asyncio
async def test_list_active_peps_filters_and_sorts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only active PEPs should be returned, sorted by number."""
    client = PepsClient()
    payload = {
        "9": {"title": "Inactive", "status": "Withdrawn", "url": "u9"},
        "8": {"title": "Style Guide", "status": "Active", "url": "u8", "type": "Process"},
        "1": {"title": "PEP Purpose", "status": "Active", "url": "u1", "type": "Process"},
    }

    async def fake_get_json(_: str) -> dict:
        return payload

    monkeypatch.setattr(client, "_http_get_json", fake_get_json)
    results = await client.list_active_peps()

    assert [item["number"] for item in results] == [1, 8]
    assert all("status" not in item for item in results)


@pytest.mark.asyncio
async def test_search_active_peps_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    """Search should match title case-insensitively."""
    client = PepsClient()
    payload = {
        "8": {"title": "Style Guide for Python Code", "status": "Active", "url": "u8"},
        "257": {"title": "Docstring Conventions", "status": "Active", "url": "u257"},
    }

    async def fake_get_json(_: str) -> dict:
        return payload

    monkeypatch.setattr(client, "_http_get_json", fake_get_json)
    results = await client.search_active_peps("python")

    assert len(results) == 1
    assert results[0]["number"] == 8


def test_pep_number_normalize_and_pad() -> None:
    """PEP identifiers should normalize and pad correctly."""
    assert PepsClient._normalize_pep_number(7) == 7
    assert PepsClient._normalize_pep_number("pep-0007") == 7
    assert PepsClient._normalize_pep_number("PEP 8") == 8
    assert PepsClient._pad_pep_number(7) == "0007"


def test_extract_relevant_excerpt_returns_lines_with_numbers() -> None:
    """Excerpts should include context and line numbers."""
    text = "\n".join(
        [
            "line one",
            "line two",
            "match target line",
            "line four",
            "line five",
        ]
    )
    excerpt = PepsClient.extract_relevant_excerpt(text=text, query="target", context_lines=1)

    assert "2: line two" in excerpt
    assert "3: match target line" in excerpt
    assert "4: line four" in excerpt


@pytest.mark.asyncio
async def test_get_pep_context_with_query_prefers_excerpt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Query mode should return excerpts when matches exist."""
    client = PepsClient()
    payload = {
        "8": {
            "title": "Style Guide for Python Code",
            "status": "Active",
            "url": "https://peps.python.org/pep-0008/",
            "type": "Process",
            "topic": "",
            "created": "05-Jul-2001",
        }
    }
    pep_text = "intro\nnaming conventions\nother\n"

    async def fake_get_json(_: str) -> dict:
        return payload

    async def fake_get_text(_: str) -> str:
        return pep_text

    monkeypatch.setattr(client, "_http_get_json", fake_get_json)
    monkeypatch.setattr(client, "_http_get_text", fake_get_text)
    result = await client.get_pep_context(pep=8, query="naming")

    assert result["number"] == 8
    assert result["query"] == "naming"
    assert "excerpt" in result
    assert "2: naming conventions" in result["excerpt"]
    assert result["content_truncated"] is True


@pytest.mark.asyncio
async def test_get_pep_context_truncates_full_body_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full body without query should be capped unless limit is disabled."""
    client = PepsClient()
    payload = {
        "1": {
            "title": "Sample",
            "status": "Active",
            "url": "https://peps.python.org/pep-0001/",
        }
    }
    long_text = "x" * 25_000

    async def fake_get_json(_: str) -> dict:
        return payload

    async def fake_get_text(_: str) -> str:
        return long_text

    monkeypatch.setattr(client, "_http_get_json", fake_get_json)
    monkeypatch.setattr(client, "_http_get_text", fake_get_text)

    truncated = await client.get_pep_context(pep=1)
    assert truncated["content_truncated"] is True
    assert len(truncated["content"]) < len(long_text)

    full = await client.get_pep_context(pep=1, max_full_content_chars=0)
    assert full["content_truncated"] is False
    assert full["content"] == long_text
