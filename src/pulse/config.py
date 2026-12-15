"""Load and validate pulse configuration at startup."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from pulse.env import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.yaml"
DEFAULT_THEMES_PATH = PROJECT_ROOT / "config" / "themes.yaml"
DEFAULT_MCP_SERVER_URL = "https://mcp-server-git-main-mustafahita94.vercel.app/mcp"

MIN_WINDOW_WEEKS = 8
MAX_WINDOW_WEEKS = 12
MAX_THEMES_LIMIT = 5
MAX_TOP_THEMES = 3
MAX_WORDS_LIMIT = 250


class ConfigError(ValueError):
    """Raised when configuration fails startup validation."""


@dataclass(frozen=True)
class ThemeConfig:
    id: str
    name: str
    order: int
    match_phrases: tuple[str, ...]


@dataclass(frozen=True)
class Settings:
    app_id: str
    locale: str
    export_path: str
    window_weeks: int
    max_themes: int
    top_themes: int
    quote_count: int
    action_count: int
    max_words: int
    draft_recipient: str
    doc_title_prefix: str
    mcp_server_url: str = DEFAULT_MCP_SERVER_URL
    doc_id: str = ""
    mcp_api_key: str = ""


@dataclass(frozen=True)
class AppConfig:
    settings: Settings
    themes: tuple[ThemeConfig, ...]
    project_root: Path


def _read_yaml(path: Path) -> Any:
    if not path.is_file():
        raise ConfigError(f"Configuration file not found: {path}")
    with path.open(encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle)
    if loaded is None:
        raise ConfigError(f"Configuration file is empty: {path}")
    return loaded


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{label} must be a mapping")
    return value


def _require_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{label} must be an integer")
    return value


def _require_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} must be a non-empty string")
    return value.strip()


def _optional_str(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ConfigError("optional string settings must be strings")
    return value.strip()


def _env_override(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _load_settings(raw: dict[str, Any]) -> Settings:
    required = (
        "app_id",
        "locale",
        "export_path",
        "window_weeks",
        "max_themes",
        "top_themes",
        "quote_count",
        "action_count",
        "max_words",
        "draft_recipient",
        "doc_title_prefix",
    )
    missing = [key for key in required if key not in raw]
    if missing:
        raise ConfigError(f"Missing settings: {', '.join(missing)}")

    window_weeks = _require_int(raw["window_weeks"], "window_weeks")
    if window_weeks < MIN_WINDOW_WEEKS or window_weeks > MAX_WINDOW_WEEKS:
        raise ConfigError("window_weeks must be between 8 and 12")

    max_themes = _require_int(raw["max_themes"], "max_themes")
    if max_themes > MAX_THEMES_LIMIT:
        raise ConfigError("max_themes must be at most 5")
    if max_themes < 1:
        raise ConfigError("max_themes must be at least 1")

    top_themes = _require_int(raw["top_themes"], "top_themes")
    if top_themes > MAX_TOP_THEMES:
        raise ConfigError("top_themes must be at most 3")
    if top_themes < 1:
        raise ConfigError("top_themes must be at least 1")

    max_words = _require_int(raw["max_words"], "max_words")
    if max_words > MAX_WORDS_LIMIT:
        raise ConfigError("max_words must be at most 250")
    if max_words < 1:
        raise ConfigError("max_words must be at least 1")

    draft_recipient = _require_str(raw["draft_recipient"], "draft_recipient")
    env_recipient = _env_override("DRAFT_RECIPIENT")
    if env_recipient:
        draft_recipient = env_recipient

    mcp_server_url = _optional_str(raw.get("mcp_server_url")) or DEFAULT_MCP_SERVER_URL
    env_mcp_url = _env_override("MCP_SERVER_URL")
    if env_mcp_url:
        mcp_server_url = env_mcp_url

    doc_id = _optional_str(raw.get("doc_id"))
    env_doc_id = _env_override("GOOGLE_DOC_ID")
    if env_doc_id:
        doc_id = env_doc_id

    mcp_api_key = _env_override("MCP_API_KEY") or ""

    return Settings(
        app_id=_require_str(raw["app_id"], "app_id"),
        locale=_require_str(raw["locale"], "locale"),
        export_path=_require_str(raw["export_path"], "export_path"),
        window_weeks=window_weeks,
        max_themes=max_themes,
        top_themes=top_themes,
        quote_count=_require_int(raw["quote_count"], "quote_count"),
        action_count=_require_int(raw["action_count"], "action_count"),
        max_words=max_words,
        draft_recipient=draft_recipient,
        doc_title_prefix=_require_str(raw["doc_title_prefix"], "doc_title_prefix"),
        mcp_server_url=mcp_server_url.rstrip("/"),
        doc_id=doc_id,
        mcp_api_key=mcp_api_key,
    )


def _load_themes(raw: Any, max_themes: int) -> tuple[ThemeConfig, ...]:
    mapping = _require_mapping(raw, "themes configuration")
    items = mapping.get("themes")
    if not isinstance(items, list) or not items:
        raise ConfigError("themes must be a non-empty list")
    if len(items) > MAX_THEMES_LIMIT or len(items) > max_themes:
        raise ConfigError("theme configuration must define at most 5 themes")

    themes: list[ThemeConfig] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(items, start=1):
        theme = _require_mapping(item, f"theme {index}")
        theme_id = _require_str(theme.get("id"), f"theme {index} id")
        if theme_id in seen_ids:
            raise ConfigError(f"duplicate theme id: {theme_id}")
        seen_ids.add(theme_id)

        phrases = theme.get("match_phrases")
        if not isinstance(phrases, list) or not phrases:
            raise ConfigError(f"theme {theme_id} must define match_phrases")
        match_phrases = tuple(_require_str(phrase, f"theme {theme_id} phrase") for phrase in phrases)

        order_value = theme.get("order", index)
        themes.append(
            ThemeConfig(
                id=theme_id,
                name=_require_str(theme.get("name"), f"theme {theme_id} name"),
                order=_require_int(order_value, f"theme {theme_id} order"),
                match_phrases=match_phrases,
            )
        )

    themes.sort(key=lambda theme: theme.order)
    return tuple(themes)


def load_config(
    settings_path: str | Path | None = None,
    themes_path: str | Path | None = None,
    *,
    project_root: str | Path | None = None,
) -> AppConfig:
    """Load settings and themes, rejecting values outside the project limits."""

    root = Path(project_root) if project_root else PROJECT_ROOT
    load_dotenv(root / ".env")

    settings_file = Path(settings_path) if settings_path else root / "config" / "settings.yaml"
    themes_file = Path(themes_path) if themes_path else root / "config" / "themes.yaml"
    if settings_path is None and not settings_file.is_file():
        settings_file = DEFAULT_SETTINGS_PATH
    if themes_path is None and not themes_file.is_file():
        themes_file = DEFAULT_THEMES_PATH

    settings = _load_settings(_require_mapping(_read_yaml(settings_file), "settings"))
    themes = _load_themes(_read_yaml(themes_file), settings.max_themes)
    return AppConfig(settings=settings, themes=themes, project_root=root)
