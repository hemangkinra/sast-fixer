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

    # Issues by status
    t = Table(title="Issues by Status", box=box.SIMPLE_HEAD, show_header=True)
    t.add_column("Status", style="bold")
    t.add_column("Count", justify="right")
    for status in ("fixed", "failed", "needs_review", "in_progress", "queued"):
        count = issues.get(status, 0)
        if count:
            style = _STATUS_STYLE.get(status, "")
            t.add_row(status, str(count), style=style)
    t.add_row("TOTAL", str(issues.get("total", 0)), style="bold")
    console.print(t)

    # Issues by severity
    if by_severity:
        s = Table(title="Issues by Severity", box=box.SIMPLE_HEAD)
        s.add_column("Severity", style="bold")
        for status in ("fixed", "failed", "needs_review", "queued"):
            s.add_column(status.capitalize(), justify="right")
        for severity in ("BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"):
            if severity in by_severity:
                row_style = _SEVERITY_STYLE.get(severity, "")
                row = [severity] + [
                    str(by_severity[severity].get(st, 0))
                    for st in ("fixed", "failed", "needs_review", "queued")
                ]
                s.add_row(*row, style=row_style)
        console.print(s)

    # Batch summary
    if batches:
        b = Table(title="Batches", box=box.SIMPLE_HEAD)
        b.add_column("Status", style="bold")
        b.add_column("Count", justify="right")
        for status, count in sorted(batches.items()):
            b.add_row(status, str(count), style=_STATUS_STYLE.get(status, ""))
        console.print(b)

    console.print()


def print_batch_progress(batch: Batch, result: ClaudeFixResult) -> None:
    status_icon = {
        "fixed":   "[green]✓[/green]",
        "skipped": "[yellow]~[/yellow]",
        "error":   "[red]✗[/red]",
    }

    console.print(
        f"\n[bold]Batch[/bold] {batch.batch_id[:8]} "
        f"[dim]{batch.rule}[/dim] → [italic]{batch.file_path}[/italic]"
    )

    for r in result.fixed + result.skipped + result.errors:
        icon = status_icon.get(r.outcome, "?")
        detail = f" [dim]{r.detail}[/dim]" if r.detail else ""
        console.print(f"  {icon} {r.issue_id}{detail}")

    if result.summary:
        console.print(f"  [dim]{result.summary}[/dim]")
