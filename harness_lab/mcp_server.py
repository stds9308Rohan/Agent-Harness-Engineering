"""Local MCP (Model Context Protocol) server exposing the Agent Harness Engineering tool belt (M2 & Lab 2).

Run over stdio for MCP-compatible hosts (VS Code, Claude Desktop, Agent Framework ``MCPStdioTool``)::

    python -m harness_lab.mcp_server
"""

from __future__ import annotations

from typing import Any

from .tools import (
    check_return_eligibility,
    convert_currency,
    convert_units,
    get_weather,
    lookup_order,
    search_conference_sessions,
    search_knowledge_base,
)


def get_mcp_tool_catalog() -> list[dict[str, Any]]:
    """Return metadata for every tool exposed by this MCP server."""
    tools = [
        lookup_order,
        check_return_eligibility,
        get_weather,
        convert_currency,
        convert_units,
        search_knowledge_base,
        search_conference_sessions,
    ]
    catalog = []
    for t in tools:
        schema = t.parameters() if callable(getattr(t, "parameters", None)) else {}
        catalog.append(
            {
                "name": t.name,
                "description": (t.description or "").strip(),
                "approval_mode": str(getattr(t, "approval_mode", "never_require")),
                "parameters": schema,
            }
        )
    return catalog


def build_mcp_server():
    """Construct a ``FastMCP`` server wrapping all shared harness tools."""
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("agent-harness-engineering")

    @server.tool()
    def mcp_lookup_order(order_id: str) -> str:
        """Look up a Contoso Retail order by id (e.g. CR-1001)."""
        return lookup_order.func(order_id)

    @server.tool()
    def mcp_check_return_eligibility(order_id: str) -> str:
        """Check whether a Contoso order is eligible for return under CONTOSO-RET-30."""
        return check_return_eligibility.func(order_id)

    @server.tool()
    def mcp_get_weather(location: str) -> str:
        """Get reference weather conditions for a city."""
        return get_weather.func(location)

    @server.tool()
    def mcp_convert_currency(amount: float, to_currency: str, from_currency: str = "USD") -> str:
        """Convert currency using reference demo rates."""
        return convert_currency.func(amount, to_currency, from_currency)

    @server.tool()
    def mcp_convert_units(value: float, from_unit: str, to_unit: str) -> str:
        """Convert common distance, weight, volume, and temperature units."""
        return convert_units.func(value, from_unit, to_unit)

    @server.tool()
    def mcp_search_knowledge_base(query: str) -> str:
        """Search project docs and Contoso policy with source citations."""
        return search_knowledge_base.func(query)

    @server.tool()
    def mcp_search_conference_sessions(query: str, day: int | None = None) -> str:
        """Search Cypher 2026 conference schedule sessions."""
        return search_conference_sessions.func(query, day)

    return server


if __name__ == "__main__":
    build_mcp_server().run()
