from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich import box

from orchestrator.runner import ClaudeFixResult
from orchestrator.state import get_connection, get_summary
from orchestrator.triage import Batch


console = Console()

_SEVERITY_STYLE = {
    "BLOCKER":  "bold red",
    "CRITICAL": "red",
    "MAJOR":    "yellow",
    "MINOR":    "cyan",
    "INFO":     "dim",
}

_STATUS_STYLE = {
    "fixed":        "bold green",
    "failed":       "bold red",
    "needs_review": "yellow",
    "in_progress":  "blue",
    "queued":       "dim",
}


def print_summary(db_path: Path, project_key: str) -> None:
    with get_connection(db_path) as conn:
        data = get_summary(conn, project_key)

    issues = data["issues"]
    by_severity = data["by_severity"]
    batches = data["batches"]

    console.print()
    console.rule(f"[bold]SAST-Fixer Summary — {project_key}[/bold]")

    # Treat stale in_progress as failed (happens when a session timed out mid-run)
    stale = issues.pop("in_progress", 0)
    issues["failed"] = issues.get("failed", 0) + stale

    t = Table(box=box.SIMPLE_HEAD, show_header=True, title_style="bold")
    t.add_column("Status", style="bold", min_width=14)
    t.add_column("Issues", justify="right")
    for status in ("fixed", "failed", "needs_review", "queued"):
        count = issues.get(status, 0)
        if count:
            t.add_row(status, str(count), style=_STATUS_STYLE.get(status, ""))
    t.add_row("TOTAL", str(issues.get("total", 0)), style="bold")
    console.print(t)

    # Issues by severity (only if interesting)
    if by_severity:
        s = Table(title="By Severity", box=box.SIMPLE_HEAD)
        s.add_column("Severity", style="bold")
        s.add_column("Fixed",  justify="right")
        s.add_column("Failed", justify="right")
        s.add_column("Queued", justify="right")
        for severity in ("BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"):
            if severity in by_severity:
                sv = by_severity[severity]
                fixed  = sv.get("fixed", 0)
                failed = sv.get("failed", 0) + sv.get("in_progress", 0)
                queued = sv.get("queued", 0)
                if fixed or failed or queued:
                    s.add_row(severity, str(fixed), str(failed), str(queued),
                              style=_SEVERITY_STYLE.get(severity, ""))
        console.print(s)

    console.print()


def print_batch_progress(result: ClaudeFixResult) -> None:
    status_icon = {
        "fixed":   "[green]✓[/green]",
        "skipped": "[yellow]~[/yellow]",
        "error":   "[red]✗[/red]",
    }

    for r in result.fixed + result.skipped + result.errors:
        icon = status_icon.get(r.outcome, "?")
        detail = f" [dim]{r.detail}[/dim]" if r.detail else ""
        console.print(f"  {icon} {r.outcome.upper():<8} {detail}")

    if result.summary:
        console.print(f"  [dim]→ {result.summary}[/dim]")
