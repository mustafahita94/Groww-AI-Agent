"""MCP client URL helpers."""

from __future__ import annotations

import pytest

from pulse.mcp.client import McpError, normalize_mcp_server_url


def test_normalize_mcp_server_url_appends_mcp() -> None:
    assert (
        normalize_mcp_server_url("https://mcp-server.example.com")
        == "https://mcp-server.example.com/mcp"
    )
    assert (
        normalize_mcp_server_url("https://mcp-server.example.com/")
        == "https://mcp-server.example.com/mcp"
    )


def test_normalize_mcp_server_url_keeps_existing_path() -> None:
    assert (
        normalize_mcp_server_url("https://mcp-server.example.com/mcp")
        == "https://mcp-server.example.com/mcp"
    )
    assert (
        normalize_mcp_server_url("https://mcp-server.example.com/mcp/")
        == "https://mcp-server.example.com/mcp"
    )


def test_normalize_mcp_server_url_rejects_empty() -> None:
    with pytest.raises(McpError, match="MCP_SERVER_URL is missing"):
        normalize_mcp_server_url("   ")
