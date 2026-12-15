"""MCP delivery adapters for Google Docs and Gmail."""

from pulse.mcp.client import DOCS_TOOL_NAME, EMAIL_TOOL_NAME, McpClient, McpError
from pulse.mcp.docs import DocPublishResult, DocsDeliveryError, publish_pulse_to_docs
from pulse.mcp.gmail import EmailSendResult, GmailDeliveryError, send_pulse_email

__all__ = [
    "DOCS_TOOL_NAME",
    "EMAIL_TOOL_NAME",
    "DocPublishResult",
    "DocsDeliveryError",
    "EmailSendResult",
    "GmailDeliveryError",
    "McpClient",
    "McpError",
    "publish_pulse_to_docs",
    "send_pulse_email",
]
