import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from orchestrator.runner import (
    ClaudeFixResult,
    ClaudeInvocationError,
    IssueResult,
    _build_prompt,
    _invoke_claude,
    _parse_result,
    run_batch,
)
from orchestrator.state import init_db, get_connection, upsert_project, upsert_issues, upsert_batch
from tests.conftest import make_batch, make_issue


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_claude_output(fixed=None, skipped=None, errors=None, summary="ok") -> dict:
    inner = {
        "fixed":   fixed   or [],
        "skipped": skipped or [],
        "errors":  errors  or [],
        "summary": summary,
    }
    return {"type": "result", "result": json.dumps(inner), "session_id": "sess-xyz"}


def _setup_db(tmp_path: Path, issue, batch) -> Path:
    db = tmp_path / "test.db"
    init_db(db)
    with get_connection(db) as conn:
        upsert_project(conn, "myapp", "http://localhost:9000")
        upsert_issues(conn, [issue])
        upsert_batch(conn, batch, "myapp")
    return db


# ---------------------------------------------------------------------------
# _build_prompt
# ---------------------------------------------------------------------------

def test_build_prompt_substitutes_issue_block(tmp_path: Path) -> None:
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "fix-sql-injection.md").write_text("HEADER\n{ISSUE_BLOCK}\nFOOTER")

    issue = make_issue(key="k1", line=42, message="SQL injection here", rule="java:S3649")
    batch = make_batch(issues=[issue])
    prompt = _build_prompt(batch, prompts_dir)

    assert "HEADER" in prompt
    assert "FOOTER" in prompt
    assert "k1" in prompt
    assert "42" in prompt
    assert "SQL injection here" in prompt


def test_build_prompt_includes_file_path(tmp_path: Path) -> None:
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "fix-sql-injection.md").write_text("{ISSUE_BLOCK}")

    batch = make_batch(file_path="src/main/java/UserDao.java")
    prompt = _build_prompt(batch, prompts_dir)
    assert "src/main/java/UserDao.java" in prompt


def test_build_prompt_falls_back_to_generic(tmp_path: Path) -> None:
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "fix-generic.md").write_text("GENERIC\n{ISSUE_BLOCK}")

    batch = make_batch(prompt_template="fix-sql-injection")  # template file missing
    prompt = _build_prompt(batch, prompts_dir)
    assert "GENERIC" in prompt


def test_build_prompt_handles_issue_without_line(tmp_path: Path) -> None:
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "fix-sql-injection.md").write_text("{ISSUE_BLOCK}")

    issue = make_issue(key="k1", line=None, message="No line number")
    batch = make_batch(issues=[issue])
    prompt = _build_prompt(batch, prompts_dir)
    assert "No line number" in prompt


# ---------------------------------------------------------------------------
# _invoke_claude
# ---------------------------------------------------------------------------

def test_invoke_claude_returns_parsed_json(tmp_path: Path) -> None:
    expected = _make_claude_output(fixed=[{"issue_id": "k1", "outcome": "fixed"}])
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(
            returncode=0, stdout=json.dumps(expected), stderr=""
        )
        result = _invoke_claude("some prompt", tmp_path, timeout=30)
    assert result["session_id"] == "sess-xyz"


def test_invoke_claude_raises_on_nonzero_exit(tmp_path: Path) -> None:
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="permission denied")
        with pytest.raises(ClaudeInvocationError, match="exited 1"):
            _invoke_claude("prompt", tmp_path, timeout=30)


def test_invoke_claude_raises_on_timeout(tmp_path: Path) -> None:
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="claude", timeout=5)):
        with pytest.raises(ClaudeInvocationError, match="timed out"):
            _invoke_claude("prompt", tmp_path, timeout=5)


def test_invoke_claude_raises_when_cli_not_found(tmp_path: Path) -> None:
    with patch("subprocess.run", side_effect=FileNotFoundError()):
        with pytest.raises(ClaudeInvocationError, match="not found"):
            _invoke_claude("prompt", tmp_path, timeout=30)


def test_invoke_claude_raises_on_invalid_json(tmp_path: Path) -> None:
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout="not json", stderr="")
        with pytest.raises(ClaudeInvocationError, match="JSON"):
            _invoke_claude("prompt", tmp_path, timeout=30)


# ---------------------------------------------------------------------------
# _parse_result
# ---------------------------------------------------------------------------

def test_parse_result_from_string_result_field() -> None:
    inner = {
        "fixed":   [{"issue_id": "k1", "outcome": "fixed", "detail": "used PreparedStatement"}],
        "skipped": [],
        "errors":  [],
        "summary": "Fixed 1 issue",
    }
    raw = {"type": "result", "result": json.dumps(inner), "session_id": "s1"}
    batch = make_batch()
    result = _parse_result(raw, batch)
    assert len(result.fixed) == 1
    assert result.fixed[0].issue_id == "k1"


def test_parse_result_from_dict_result_field() -> None:
    inner = {"fixed": [], "skipped": [], "errors": [], "summary": "nothing done"}
    raw = {"type": "result", "result": inner}
    result = _parse_result(raw, make_batch())
    assert result.fixed == []


def test_parse_result_raises_on_invalid_schema() -> None:
    raw = {"type": "result", "result": json.dumps({"bad_key": []})}
    with pytest.raises(ClaudeInvocationError, match="validation"):
        _parse_result(raw, make_batch())


# ---------------------------------------------------------------------------
# run_batch
# ---------------------------------------------------------------------------

def test_run_batch_dry_run_skips_all(tmp_path: Path) -> None:
    issue = make_issue(key="k1")
    batch = make_batch(issues=[issue])
    db = _setup_db(tmp_path, issue, batch)

    result, session_id = run_batch(batch, tmp_path / "workspace", db, dry_run=True)
    assert len(result.skipped) == 1
    assert result.skipped[0].detail == "dry-run mode"
    assert result.fixed == []
    assert result.errors == []


def test_run_batch_success_updates_db(tmp_path: Path) -> None:
    issue = make_issue(key="k1")
    batch = make_batch(issues=[issue])
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "Dao.java").write_text("// stub")
    db = _setup_db(tmp_path, issue, batch)

    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "fix-sql-injection.md").write_text("{ISSUE_BLOCK}")

    claude_output = _make_claude_output(
        fixed=[{"issue_id": "k1", "outcome": "fixed", "detail": "used PreparedStatement"}]
    )
    with patch("orchestrator.runner._invoke_claude", return_value=claude_output):
        result, session_id = run_batch(batch, workspace, db, prompts_dir=prompts_dir)

    assert len(result.fixed) == 1
    with get_connection(db) as conn:
        row = conn.execute("SELECT status FROM issues WHERE id='k1'").fetchone()
        b_row = conn.execute(
            "SELECT status FROM batches WHERE batch_id=?", (batch.batch_id,)
        ).fetchone()
    assert row["status"] == "fixed"
    assert b_row["status"] == "fixed"


def test_run_batch_invocation_error_marks_failed(tmp_path: Path) -> None:
    issue = make_issue(key="k1")
    batch = make_batch(issues=[issue])
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    db = _setup_db(tmp_path, issue, batch)

    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "fix-sql-injection.md").write_text("{ISSUE_BLOCK}")

    with patch(
        "orchestrator.runner._invoke_claude",
        side_effect=ClaudeInvocationError("claude exited 1"),
    ):
        result, session_id = run_batch(batch, workspace, db, prompts_dir=prompts_dir)

    assert len(result.errors) == 1
    with get_connection(db) as conn:
        row = conn.execute(
            "SELECT status FROM batches WHERE batch_id=?", (batch.batch_id,)
        ).fetchone()
    assert row["status"] == "failed"
