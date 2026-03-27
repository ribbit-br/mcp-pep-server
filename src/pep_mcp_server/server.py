"""FastMCP server exposing Python PEP discovery tools."""

from __future__ import annotations

from fastmcp import FastMCP

from pep_mcp_server.peps_client import PepsClient

mcp = FastMCP("PEP MCP Server")
peps_client = PepsClient()


@mcp.tool
async def list_peps() -> list[dict]:
    """List active Python PEPs with compact metadata."""
    return await peps_client.list_active_peps()


@mcp.tool
async def search_peps(query: str) -> list[dict]:
    """Search active PEP titles for a query string."""
    return await peps_client.search_active_peps(query)


@mcp.tool
async def get_pep(
    pep: int | str,
    query: str | None = None,
    max_full_content_chars: int | None = None,
) -> dict:
    """Get a PEP by number. Use ``query`` for excerpts; full body is capped by default.

    Pass ``max_full_content_chars=0`` for an uncapped full document (can be very large).
    """
    return await peps_client.get_pep_context(
        pep=pep,
        query=query,
        max_full_content_chars=max_full_content_chars,
    )


def main() -> None:
    """Run the MCP server."""
    # Explicit stdio avoids accidental FASTMCP_TRANSPORT overrides from the environment.
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
