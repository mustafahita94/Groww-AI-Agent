"""Streamable HTTP MCP client for the existing hosted workspace-actions server."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_PROTOCOL_VERSION = "2025-11-25"
DEFAULT_TIMEOUT_SECONDS = 60
DOCS_TOOL_NAME = "update_google_doc"
EMAIL_TOOL_NAME = "send_email"


class McpError(RuntimeError):
    """Raised when MCP discovery or tool calls fail."""


@dataclass(frozen=True)
class McpTool:
    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)


class SupportsMcp(Protocol):
    def list_tools(self) -> list[McpTool]: ...

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...

    def require_tool(self, name: str) -> McpTool: ...


def normalize_mcp_server_url(server_url: str) -> str:
    """Ensure the MCP endpoint ends with ``/mcp`` (POST to host root returns 405)."""

    value = (server_url or "").strip().rstrip("/")
    if not value:
        raise McpError("MCP_SERVER_URL is missing")
    if not value.endswith("/mcp"):
        value = f"{value}/mcp"
    return value


class McpClient:
    """Minimal Streamable HTTP MCP client (JSON-RPC over POST /mcp)."""

    def __init__(
        self,
        *,
        server_url: str,
        api_key: str,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        protocol_version: str = DEFAULT_PROTOCOL_VERSION,
        client_name: str = "groww-weekly-pulse",
        client_version: str = "1.0.0",
    ) -> None:
        if not api_key or not api_key.strip():
            raise McpError("MCP_API_KEY is missing")

        self.server_url = normalize_mcp_server_url(server_url)
        self.api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self.protocol_version = protocol_version
        self.client_name = client_name
        self.client_version = client_version
        self._session_id: str | None = None
        self._initialized = False
        self._next_id = 1

    def _next_request_id(self) -> int:
        request_id = self._next_id
        self._next_id += 1
        return request_id

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    @staticmethod
    def _parse_response_body(raw: str, content_type: str) -> dict[str, Any]:
        text = raw.strip()
        if not text:
            raise McpError("MCP server returned an empty response")

        if "text/event-stream" in content_type:
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped.startswith("data:"):
                    continue
                payload = stripped[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                parsed = json.loads(payload)
                if isinstance(parsed, dict) and ("result" in parsed or "error" in parsed):
                    return parsed
            raise McpError("MCP SSE response did not include a JSON-RPC result")

        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise McpError("MCP response must be a JSON object")
        return parsed

    def _post(self, payload: dict[str, Any], *, expect_result: bool) -> dict[str, Any] | None:
        body = json.dumps(payload).encode("utf-8")
        request = Request(
            self.server_url,
            data=body,
            headers=self._headers(),
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
                content_type = response.headers.get("Content-Type", "")
                session_id = response.headers.get("Mcp-Session-Id")
                if session_id:
                    self._session_id = session_id
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8")
            except Exception:  # noqa: BLE001
                detail = str(exc.reason)
            # Notifications may return empty / non-JSON; do not fail the session.
            if not expect_result and exc.code in {202, 204, 405}:
                return None
            hint = ""
            if exc.code == 405:
                hint = (
                    f" (check MCP_SERVER_URL points at the /mcp path; "
                    f"using {self.server_url})"
                )
            raise McpError(
                f"MCP HTTP {exc.code}: {detail or exc.reason}{hint}"
            ) from exc
        except URLError as exc:
            raise McpError(f"MCP server unreachable: {exc.reason}") from exc

        if not expect_result:
            return None

        parsed = self._parse_response_body(raw, content_type)
        if "error" in parsed and parsed["error"]:
            error = parsed["error"]
            if isinstance(error, dict):
                message = error.get("message") or json.dumps(error)
            else:
                message = str(error)
            raise McpError(f"MCP JSON-RPC error: {message}")
        if "result" not in parsed:
            raise McpError("MCP response missing result")
        result = parsed["result"]
        if not isinstance(result, dict) and not isinstance(result, list):
            # tools/call may return structured content as object; keep as-is via wrapper
            return {"value": result}
        if isinstance(result, list):
            return {"items": result}
        return result

    def initialize(self) -> None:
        if self._initialized:
            return
        self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_request_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": self.protocol_version,
                    "capabilities": {},
                    "clientInfo": {
                        "name": self.client_name,
                        "version": self.client_version,
                    },
                },
            },
            expect_result=True,
        )
        self._post(
            {
                "jsonrpc": "2.0",
                "method": "notifications/initialized",
                "params": {},
            },
            expect_result=False,
        )
        self._initialized = True

    def list_tools(self) -> list[McpTool]:
        self.initialize()
        result = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_request_id(),
                "method": "tools/list",
                "params": {},
            },
            expect_result=True,
        )
        assert result is not None
        raw_tools = result.get("tools")
        if not isinstance(raw_tools, list):
            raise McpError("MCP tools/list did not return a tools array")

        tools: list[McpTool] = []
        for item in raw_tools:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            schema = item.get("inputSchema") or item.get("input_schema") or {}
            if not isinstance(schema, dict):
                schema = {}
            tools.append(
                McpTool(
                    name=str(item["name"]),
                    description=str(item.get("description") or ""),
                    input_schema=schema,
                )
            )
        return tools

    def require_tool(self, name: str) -> McpTool:
        tools = self.list_tools()
        for tool in tools:
            if tool.name == name:
                return tool
        available = ", ".join(tool.name for tool in tools) or "(none)"
        raise McpError(f"Required MCP tool '{name}' is unavailable. Found: {available}")

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.initialize()
        result = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_request_id(),
                "method": "tools/call",
                "params": {
                    "name": name,
                    "arguments": arguments,
                },
            },
            expect_result=True,
        )
        assert result is not None
        if result.get("isError") is True:
            content = result.get("content")
            message = "MCP tool returned isError=true"
            if isinstance(content, list) and content:
                first = content[0]
                if isinstance(first, dict) and first.get("text"):
                    message = str(first["text"])
            raise McpError(message)
        return result


def new_request_id(prefix: str = "pulse") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"
