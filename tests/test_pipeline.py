"""Phase 6 pipeline orchestration tests."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from pulse.cli import main as cli_main
from pulse.models import RawReview
from pulse.pipeline import run_pipeline

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "groww_reviews_sample.csv"
RUN_DATE = date(2026, 12, 12)
PROJECT_ROOT = Path(__file__).resolve().parents[1]


class StubGroq:
    """Deterministic Groq stand-in for compose + validation stages."""

    def __init__(self, *, validation_passed: bool = True) -> None:
        self.validation_passed = validation_passed
        self.calls = 0

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 900,
    ) -> str:
        self.calls += 1
        user = json.loads(messages[-1]["content"])

        if "themes" in user:
            insights = []
            actions = []
            for theme in user["themes"]:
                insights.append(
                    {
                        "theme_id": theme["theme_id"],
                        "insight": f"{theme['theme_name']} shows recurring friction this period.",
                    }
                )
                actions.append(
                    {
                        "theme_id": theme["theme_id"],
                        "text": (
                            f"Review {theme['theme_name']} using "
                            f"{theme['mention_count']} mentions and publish next steps."
                        ),
                    }
                )
            return json.dumps({"insights": insights, "actions": actions})

        if "fixed_facts" in user:
            if self.validation_passed:
                return json.dumps({"passed": True, "failures": []})
            return json.dumps({"passed": False, "failures": ["Stubbed Groq validation failure"]})

        if "body" in user.get("response_schema", {}):
            facts = user["fixed_facts"]
            lines = [
                "Groww Weekly Review Pulse",
                f"Period: {facts['period_start']} to {facts['period_end']}",
                f"Reviews analyzed: {facts['review_count']}",
                f"Average rating: {facts['average_rating']}",
                "",
                "Top themes",
            ]
            for index, theme in enumerate(user["top_themes"], start=1):
                lines.append(
                    f"{index}. {theme['name']} — {theme['mention_count']} reviews. {theme['insight']}"
                )
            lines.extend(["", "What users said"])
            for quote in user["quotes"]:
                lines.append(f'- "{quote["text"]}" ({quote["rating"]} stars)')
            lines.extend(["", "Next actions"])
            for index, action in enumerate(user["actions"], start=1):
                lines.append(f"{index}. {action['theme_name']}: {action['text']}")
            return json.dumps({"body": "\n".join(lines) + "\n"})

        raise AssertionError(f"Unexpected stub payload: {sorted(user)}")


def test_successful_fixture_run_writes_cleaned_outputs(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    output = tmp_path / "output"
    client = StubGroq(validation_passed=True)

    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=processed,
        output_dir=output,
        client=client,
    )

    assert result.success
    assert result.stage == "complete"
    assert result.validation_passed
    assert result.delivery_status == "not_started"
    assert result.review_count > 0
    assert result.pulse_path is not None

    pulse_path = Path(result.pulse_path)
    assert pulse_path.is_file()
    body = pulse_path.read_text(encoding="utf-8")
    assert "Groww Weekly Review Pulse" in body
    assert "Top themes" in body
    assert "What users said" in body
    assert "Next actions" in body

    reviews_path = processed / "reviews_sanitized.json"
    theme_path = output / "theme_summary.json"
    summary_path = output / "run_summary.json"
    assert reviews_path.is_file()
    assert theme_path.is_file()
    assert summary_path.is_file()

    reviews = json.loads(reviews_path.read_text(encoding="utf-8"))
    assert reviews
    assert "source_fields" not in reviews[0]
    assert "reviewer_name" not in json.dumps(reviews)
    assert "Sample Reviewer" not in body

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["validation_passed"] is True
    assert summary["window_weeks"] == 10
    assert summary["review_count"] == result.review_count
    assert summary["theme_ids"]
    assert summary["top_theme_ids"]
    assert len(summary["top_theme_ids"]) <= 3
    assert client.calls >= 2  # compose insights + groq validation


def test_sanitize_failure_stops_pipeline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pulse import pipeline as pipeline_mod

    def boom(_raw):
        from pulse.sanitize import SanitizeError

        raise SanitizeError("No usable reviews remain after sanitization")

    monkeypatch.setattr(pipeline_mod, "sanitize_reviews", boom)

    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=tmp_path / "processed",
        output_dir=tmp_path / "output",
        client=StubGroq(),
    )
    assert not result.success
    assert result.stage == "sanitize"
    assert "No usable reviews" in result.reason
    assert not (tmp_path / "output" / "weekly_pulse.md").exists()


def test_window_failure_stops_pipeline(tmp_path: Path) -> None:
    # All dates far outside a window anchored in 2020.
    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=date(2020, 1, 1),
        project_root=PROJECT_ROOT,
        processed_dir=tmp_path / "processed",
        output_dir=tmp_path / "output",
        client=StubGroq(),
    )
    assert not result.success
    assert result.stage == "window"
    assert "analysis window" in result.reason.lower()
    assert not result.validation_passed
    assert not (tmp_path / "output" / "weekly_pulse.md").exists()


def test_validation_failure_is_fail_closed(tmp_path: Path) -> None:
    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=tmp_path / "processed",
        output_dir=tmp_path / "output",
        client=StubGroq(validation_passed=False),
    )
    assert not result.success
    assert result.stage == "validate"
    assert "Stubbed Groq validation failure" in result.reason
    assert result.delivery_status == "blocked"
    assert result.pulse_path is None
    assert (tmp_path / "output" / "run_summary.json").is_file()
    assert not (tmp_path / "output" / "weekly_pulse.md").exists()

    summary = json.loads((tmp_path / "output" / "run_summary.json").read_text(encoding="utf-8"))
    assert summary["validation_passed"] is False
    assert summary["delivery_status"] == "blocked"


def test_cli_rejects_weeks_outside_8_to_12(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["run", "--export", str(FIXTURE_PATH), "--weeks", "7"]) == 2
    err = capsys.readouterr().err
    assert "between 8 and 12" in err

    assert cli_main(["run", "--export", str(FIXTURE_PATH), "--weeks", "13"]) == 2


def test_cli_run_success_with_stub(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from pulse import cli as cli_mod
    from pulse import pipeline as pipeline_mod

    processed = tmp_path / "processed"
    output = tmp_path / "output"

    def fake_run_pipeline(**kwargs):
        kwargs = dict(kwargs)
        kwargs["client"] = StubGroq()
        kwargs["processed_dir"] = processed
        kwargs["output_dir"] = output
        kwargs["run_date"] = RUN_DATE
        kwargs["project_root"] = PROJECT_ROOT
        return pipeline_mod.run_pipeline(**kwargs)

    monkeypatch.setattr(cli_mod, "run_pipeline", fake_run_pipeline)

    code = cli_main(
        [
            "run",
            "--export",
            str(FIXTURE_PATH),
            "--weeks",
            "10",
            "--run-date",
            "2026-12-12",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "Success" in captured.out
    assert "weekly_pulse.md" in captured.out
    assert (output / "weekly_pulse.md").is_file()


def test_missing_export_fails_at_ingest(tmp_path: Path) -> None:
    missing = tmp_path / "missing.csv"
    result = run_pipeline(
        export_path=missing,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=tmp_path / "processed",
        output_dir=tmp_path / "output",
        client=StubGroq(),
    )
    assert not result.success
    assert result.stage == "ingest"
    assert str(missing) in result.reason or "missing" in result.reason.lower() or "not found" in result.reason.lower() or "No such file" in result.reason or "expected" in result.reason.lower()


class StubMcpDocs:
    """Minimal MCP stub used by pipeline Docs/Gmail delivery tests."""

    def __init__(
        self,
        *,
        fail_docs: bool = False,
        fail_email: bool = False,
        fail_call: bool | None = None,
    ) -> None:
        # fail_call kept for older Docs-only tests.
        self.fail_docs = fail_docs or bool(fail_call)
        self.fail_email = fail_email
        self.calls: list[tuple[str, dict]] = []

    def list_tools(self):
        from pulse.mcp.client import McpTool

        return [McpTool(name="update_google_doc"), McpTool(name="send_email")]

    def require_tool(self, name: str):
        from pulse.mcp.client import McpError, McpTool

        if name not in {"update_google_doc", "send_email"}:
            raise McpError(f"Required MCP tool '{name}' is unavailable")
        return McpTool(name=name)

    def call_tool(self, name: str, arguments: dict) -> dict:
        from pulse.mcp.client import McpError

        self.calls.append((name, arguments))
        if name == "update_google_doc":
            if self.fail_docs:
                raise McpError("stubbed MCP docs failure")
            doc_id = arguments["document_id"]
            return {
                "isError": False,
                "structuredContent": {
                    "status": "preview" if arguments.get("dry_run") else "success",
                    "operation": "update_google_doc",
                    "request_id": arguments["request_id"],
                    "summary": "stubbed update",
                    "data": {
                        "document_id": doc_id,
                        "document_url": f"https://docs.google.com/document/d/{doc_id}/edit",
                    },
                    "error": None,
                },
            }
        if name == "send_email":
            if self.fail_email:
                raise McpError("stubbed MCP email failure")
            return {
                "isError": False,
                "structuredContent": {
                    "status": "preview" if arguments.get("dry_run") else "success",
                    "operation": "send_email",
                    "request_id": arguments["request_id"],
                    "summary": "stubbed send",
                    "data": {
                        "message_id": "msg-pipeline-001",
                        "thread_id": "thread-pipeline-001",
                        "accepted_for_sending": not arguments.get("dry_run"),
                    },
                    "error": None,
                },
            }
        raise McpError(f"Unexpected tool: {name}")


def test_docs_delivery_after_validation_with_stubbed_mcp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed = tmp_path / "processed"
    output = tmp_path / "output"
    mcp = StubMcpDocs()

    # Ensure config resolves a document id without requiring a real .env value.
    monkeypatch.setenv("GOOGLE_DOC_ID", "pipeline-doc-001")
    monkeypatch.setenv("MCP_API_KEY", "test-key")

    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=processed,
        output_dir=output,
        client=StubGroq(validation_passed=True),
        mcp_client=mcp,
        enable_docs=True,
        docs_dry_run=True,
    )

    assert result.success
    assert result.validation_passed
    assert result.delivery_status == "docs_preview"
    assert result.doc_id == "pipeline-doc-001"
    assert result.doc_link is not None
    assert "pipeline-doc-001" in result.doc_link
    assert result.pulse_path is not None
    assert Path(result.pulse_path).is_file()
    assert (output / "doc_index.json").is_file()
    summary = json.loads((output / "run_summary.json").read_text(encoding="utf-8"))
    assert summary["delivery_status"] == "docs_preview"
    assert summary.get("doc_id") == "pipeline-doc-001"
    assert len(mcp.calls) == 1
    assert mcp.calls[0][0] == "update_google_doc"
    assert mcp.calls[0][1]["document_id"] == "pipeline-doc-001"
    assert "Groww Weekly Review Pulse —" in mcp.calls[0][1]["text"]


def test_docs_failure_keeps_local_pulse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed = tmp_path / "processed"
    output = tmp_path / "output"
    mcp = StubMcpDocs(fail_call=True)
    monkeypatch.setenv("GOOGLE_DOC_ID", "pipeline-doc-002")
    monkeypatch.setenv("MCP_API_KEY", "test-key")

    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=processed,
        output_dir=output,
        client=StubGroq(validation_passed=True),
        mcp_client=mcp,
        enable_docs=True,
    )

    assert not result.success
    assert result.stage == "docs"
    assert result.validation_passed
    assert result.delivery_status == "docs_failed"
    assert result.pulse_path is not None
    assert Path(result.pulse_path).is_file()
    assert (output / "weekly_pulse.md").is_file()


def test_gmail_delivery_after_validation_with_dry_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed = tmp_path / "processed"
    output = tmp_path / "output"
    mcp = StubMcpDocs()
    monkeypatch.setenv("GOOGLE_DOC_ID", "pipeline-doc-003")
    monkeypatch.setenv("MCP_API_KEY", "test-key")
    monkeypatch.setenv("DRAFT_RECIPIENT", "pulse-alias@example.com")

    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=processed,
        output_dir=output,
        client=StubGroq(validation_passed=True),
        mcp_client=mcp,
        enable_docs=True,
        enable_gmail=True,
        docs_dry_run=True,
        gmail_dry_run=True,
    )

    assert result.success
    assert result.validation_passed
    assert "email_preview" in result.delivery_status
    assert result.doc_link is not None
    assert result.draft_id == "msg-pipeline-001"
    assert result.pulse_path is not None
    assert Path(result.pulse_path).is_file()
    summary = json.loads((output / "run_summary.json").read_text(encoding="utf-8"))
    assert "email_preview" in summary["delivery_status"]
    assert summary.get("email_message_id") == "msg-pipeline-001"
    assert summary.get("doc_link")

    assert [name for name, _ in mcp.calls] == ["update_google_doc", "send_email"]
    email_args = mcp.calls[1][1]
    assert email_args["to"] == ["pulse-alias@example.com"]
    assert email_args["body_format"] == "html"
    assert email_args["dry_run"] is True
    assert "Groww Weekly Review Pulse —" in email_args["subject"]
    assert "Groww Weekly Review Pulse" in email_args["body"]
    assert result.doc_link in email_args["body"]
    assert "<h2" in email_args["body"]
    assert "Sample Reviewer" not in email_args["body"]
    assert "pulse-alias@example.com" not in email_args["body"]
    docs_args = mcp.calls[0][1]
    assert docs_args["mode"] == "append_and_format"
    assert docs_args.get("formatting")


def test_gmail_not_called_when_validation_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mcp = StubMcpDocs()
    monkeypatch.setenv("DRAFT_RECIPIENT", "pulse-alias@example.com")
    monkeypatch.setenv("MCP_API_KEY", "test-key")
    monkeypatch.setenv("GOOGLE_DOC_ID", "pipeline-doc-004")

    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=tmp_path / "processed",
        output_dir=tmp_path / "output",
        client=StubGroq(validation_passed=False),
        mcp_client=mcp,
        enable_docs=True,
        enable_gmail=True,
    )

    assert not result.success
    assert result.stage == "validate"
    assert result.delivery_status == "blocked"
    assert mcp.calls == []


def test_gmail_failure_keeps_local_pulse_and_doc_link(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed = tmp_path / "processed"
    output = tmp_path / "output"
    mcp = StubMcpDocs(fail_email=True)
    monkeypatch.setenv("GOOGLE_DOC_ID", "pipeline-doc-005")
    monkeypatch.setenv("MCP_API_KEY", "test-key")
    monkeypatch.setenv("DRAFT_RECIPIENT", "pulse-alias@example.com")

    result = run_pipeline(
        export_path=FIXTURE_PATH,
        weeks=10,
        run_date=RUN_DATE,
        project_root=PROJECT_ROOT,
        processed_dir=processed,
        output_dir=output,
        client=StubGroq(validation_passed=True),
        mcp_client=mcp,
        enable_docs=True,
        enable_gmail=True,
        docs_dry_run=True,
    )

    assert not result.success
    assert result.stage == "gmail"
    assert result.validation_passed
    assert result.delivery_status == "gmail_failed"
    assert result.pulse_path is not None
    assert Path(result.pulse_path).is_file()
    assert result.doc_link is not None
    assert "pipeline-doc-005" in result.doc_link
    assert [name for name, _ in mcp.calls] == ["update_google_doc", "send_email"]
