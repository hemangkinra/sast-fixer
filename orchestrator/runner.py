from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ValidationError

from orchestrator.state import (
    get_connection,
    mark_batch_finished,
    mark_batch_in_progress,
    save_fix_results,
)
from orchestrator.triage import Batch


_PROMPTS_DIR = Path(__file__).parent.parent / "prompts"


class IssueResult(BaseModel):
    issue_id: str
    outcome: str
    detail: Optional[str] = None


class ClaudeFixResult(BaseModel):
    fixed: list[IssueResult]
    skipped: list[IssueResult]
    errors: list[IssueResult]
    summary: Optional[str] = None


class ClaudeInvocationError(Exception):
    pass


def run_batch(
    batch: Batch,
    workspace: Path,
    db_path: Path,
    *,
    timeout_seconds: int = 300,
    dry_run: bool = False,
    prompts_dir: Optional[Path] = None,
    session_id: Optional[str] = None,
) -> tuple[ClaudeFixResult, Optional[str]]:
    pdir = prompts_dir or _PROMPTS_DIR

    if dry_run:
        return ClaudeFixResult(
            fixed=[],
            skipped=[IssueResult(issue_id=i.key, outcome="skipped", detail="dry-run mode")
                     for i in batch.issues],
            errors=[],
            summary="dry-run: no changes made",
        ), None

    try:
        # Place playbook so Claude auto-discovers it
        playbook_src = Path(__file__).parent.parent / "playbooks" / "CLAUDE.md"
        if playbook_src.exists():
            shutil.copy2(playbook_src, workspace / "CLAUDE.md")

        prompt = _build_prompt(batch, pdir)

        with get_connection(db_path) as conn:
            mark_batch_in_progress(conn, batch.batch_id)

        raw_output = _invoke_claude(prompt, workspace, timeout_seconds, session_id=session_id)
        result = _parse_result(raw_output, batch)
        new_session_id = raw_output.get("session_id")

        all_results = [
            {"issue_id": r.issue_id, "outcome": r.outcome, "detail": r.detail}
            for r in result.fixed + result.skipped + result.errors
        ]
        batch_outcome = "fixed" if result.fixed else ("failed" if result.errors else "needs_review")

        with get_connection(db_path) as conn:
            save_fix_results(conn, batch.batch_id, all_results)
            mark_batch_finished(
                conn, batch.batch_id, batch_outcome,
                claude_session_id=new_session_id,
            )

        return result, new_session_id

    except ClaudeInvocationError as exc:
        with get_connection(db_path) as conn:
            mark_batch_finished(conn, batch.batch_id, "failed", error_message=str(exc))
        return ClaudeFixResult(
            fixed=[],
            skipped=[],
            errors=[
                IssueResult(issue_id=i.key, outcome="error", detail=str(exc))
                for i in batch.issues
            ],
            summary=f"Claude invocation failed: {exc}",
        ), None


def _build_prompt(batch: Batch, prompts_dir: Path) -> str:
    template_path = prompts_dir / f"{batch.prompt_template}.md"
    if not template_path.exists():
        template_path = prompts_dir / "fix-generic.md"

    template = template_path.read_text()

    lines = [f"File: {batch.file_path}", ""]
    for issue in batch.issues:
        lines.append(f"Issue {issue.rule} (id: {issue.key})")
        if issue.line is not None:
            lines.append(f"  Line {issue.line}: {issue.message}")
        else:
            lines.append(f"  {issue.message}")
        lines.append("")

    issue_block = "\n".join(lines).rstrip()
    return template.replace("{ISSUE_BLOCK}", issue_block)


SESSION_BATCH_LIMIT = 10  # reset session after this many batches to avoid context bloat


def _invoke_claude(
    prompt: str,
    workspace_dir: Path,
    timeout: int,
    session_id: Optional[str] = None,
) -> dict:
    cmd = [
        "claude",
        "--print",
        "--output-format", "json",
        "--permission-mode", "bypassPermissions",
        "--add-dir", str(workspace_dir),
        "--allowedTools", "Read,Edit,Bash(git diff:*)",
        "--max-turns", "10",
        "--model", "claude-sonnet-4-6",
    ]
    if session_id:
        cmd += ["--resume", session_id]
    cmd.append(prompt)

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(workspace_dir),
        )
    except subprocess.TimeoutExpired as exc:
        raise ClaudeInvocationError(f"Claude timed out after {timeout}s") from exc
    except FileNotFoundError as exc:
        raise ClaudeInvocationError(
            "claude CLI not found. Install Claude Code: https://claude.ai/download"
        ) from exc

    if proc.returncode != 0:
        stderr_snippet = proc.stderr[:500] if proc.stderr else "(no stderr)"
        raise ClaudeInvocationError(
            f"claude exited {proc.returncode}: {stderr_snippet}"
        )

    if not proc.stdout.strip():
        stderr_snippet = proc.stderr[:500] if proc.stderr else "(no stderr)"
        raise ClaudeInvocationError(
            f"claude produced no output (exit 0 but empty stdout). stderr: {stderr_snippet}"
        )

    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ClaudeInvocationError(
            f"Could not parse claude output as JSON: {exc}\nOutput: {proc.stdout[:500]}"
        ) from exc


def _parse_result(raw_output: dict, batch: Batch) -> ClaudeFixResult:
    result_field = raw_output.get("result", raw_output)

    if isinstance(result_field, str):
        result_field = _strip_markdown_fences(result_field)
        try:
            result_field = json.loads(result_field)
        except json.JSONDecodeError:
            # Claude returned prose instead of JSON — treat the whole batch as skipped
            return ClaudeFixResult(
                fixed=[],
                skipped=[
                    IssueResult(
                        issue_id=i.key,
                        outcome="skipped",
                        detail=result_field[:200],
                    )
                    for i in batch.issues
                ],
                errors=[],
                summary="Claude returned prose instead of JSON — marked as skipped",
            )

    try:
        return ClaudeFixResult.model_validate(result_field)
    except ValidationError as exc:
        raise ClaudeInvocationError(f"Claude output failed schema validation: {exc}") from exc


def _strip_markdown_fences(text: str) -> str:
    """Extract JSON from Claude's response regardless of surrounding prose or code fences."""
    text = text.strip()

    # If there's a ```json ... ``` block anywhere, extract just that
    fenced = re.search(r"```(?:json)?\s*\n?(.*?)```", text, re.DOTALL)
    if fenced:
        return fenced.group(1).strip()

    # If no fences, find the first { and last } and extract that substring
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1].strip()

    return text


