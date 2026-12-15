"""Minimal Groq chat client for weekly report generation."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pulse.env import load_dotenv

DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_TIMEOUT_SECONDS = 60
DEFAULT_REASONING_EFFORT = "low"

# Free-tier ceilings for openai/gpt-oss-120b vary by org (often ~100 RPD on_demand).
# Pipeline uses 2 chat calls/run (insights + validate). Keep output budgets lean but
# high enough that gpt-oss reasoning does not truncate action JSON mid-sentence.
INSIGHTS_MAX_TOKENS = 700
# gpt-oss reasoning shares this budget; too low yields empty/truncated JSON.
VALIDATE_MAX_TOKENS = 500
DEFAULT_MAX_TOKENS = INSIGHTS_MAX_TOKENS


class GroqError(RuntimeError):
    """Raised when Groq configuration or API calls fail."""


@dataclass(frozen=True)
class GroqSettings:
    api_key: str
    model: str
    base_url: str


def load_groq_settings(
    *,
    project_root: Path | None = None,
    require_key: bool = True,
) -> GroqSettings:
    """Read Groq settings from the environment, optionally loading `.env` first."""

    root = project_root
    if root is None:
        root = Path(__file__).resolve().parents[3]
    load_dotenv(root / ".env")

    api_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    model = (os.environ.get("GROQ_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    base_url = (os.environ.get("GROQ_BASE_URL") or DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL
    base_url = base_url.rstrip("/")

    if require_key and not api_key:
        raise GroqError(
            "GROQ_API_KEY is missing. Set it in the environment or .env before Phase 4."
        )

    return GroqSettings(api_key=api_key, model=model, base_url=base_url)


class GroqClient:
    """Small OpenAI-compatible chat client pointed at Groq."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        project_root: Path | None = None,
    ) -> None:
        settings = load_groq_settings(project_root=project_root, require_key=api_key is None)
        self.api_key = api_key if api_key is not None else settings.api_key
        self.model = model or settings.model
        self.base_url = (base_url or settings.base_url).rstrip("/")
        self.timeout_seconds = timeout_seconds

        if not self.api_key:
            raise GroqError(
                "GROQ_API_KEY is missing. Set it in the environment or .env before Phase 4."
            )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    ) -> str:
        """Call Groq chat completions and return the assistant text.

        Logs only counts and failure reasons — never full raw review exports.
        Keep max_tokens tight: gpt-oss reasoning shares the same budget.
        """

        if not messages:
            raise GroqError("Groq chat requires at least one message")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            # gpt-oss reasoning tokens count against max_tokens; budgets stay lean.
            "max_tokens": max_tokens,
            "reasoning_effort": reasoning_effort,
        }
        url = f"{self.base_url}/chat/completions"
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                # Cloudflare blocks Python-urllib's default UA (error 1010).
                "User-Agent": "groww-weekly-pulse/0.1 (+https://api.groq.com)",
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise GroqError(f"Groq API HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise GroqError(f"Groq API request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise GroqError("Groq API request timed out") from exc

        try:
            parsed: dict[str, Any] = json.loads(body)
        except json.JSONDecodeError as exc:
            raise GroqError("Groq API returned non-JSON response") from exc

        choices = parsed.get("choices")
        if not isinstance(choices, list) or not choices:
            raise GroqError("Groq API returned no choices")
        choice = choices[0] if isinstance(choices[0], dict) else None
        if choice is None:
            raise GroqError("Groq API returned an unusable choice")
        message = choice.get("message")
        if not isinstance(message, dict):
            raise GroqError("Groq API returned an unusable message")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            finish_reason = choice.get("finish_reason")
            if finish_reason == "length":
                raise GroqError(
                    "Groq API returned empty content because max_tokens was consumed by reasoning"
                )
            raise GroqError("Groq API returned empty content")
        return content.strip()
