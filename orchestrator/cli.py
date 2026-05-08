from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.prompt import Confirm

from orchestrator import __version__
from orchestrator.reporter import print_batch_progress, print_summary
from orchestrator.runner import run_batch
from orchestrator.sonar_client import SonarClient
from orchestrator.state import (
    get_connection,
    init_db,
    upsert_batch,
    upsert_issues,
    upsert_project,
)
from orchestrator.triage import build_batches

app = typer.Typer(
    name="sast-fixer",
    add_completion=False,
    help="Automatically fix SonarQube SAST issues in Spring Boot projects using Claude Code.",
)
console = Console()
err_console = Console(stderr=True)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"sast-fixer {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", "-v", callback=_version_callback, is_eager=True
    ),
) -> None:
    pass


@app.command()
def run(
    project: str = typer.Option(..., "--project", "-p", help="SonarQube project key"),
    sonar_url: str = typer.Option(
        "http://localhost:9000", "--sonar-url", envvar="SONARQUBE_URL",
        help="SonarQube server URL",
    ),
    sonar_token: str = typer.Option(
        ..., "--sonar-token", envvar="SONARQUBE_TOKEN",
        help="SonarQube authentication token",
    ),
    workspace: Optional[Path] = typer.Option(
        None, "--workspace", "-w",
        help="Path to the project source. Defaults to current directory.",
    ),
    db_path: Path = typer.Option(
        "sast-fixer.db", "--db", envvar="SAST_FIXER_DB",
        help="Path to the SQLite state database",
    ),
    severities: Optional[str] = typer.Option(
        None, "--severities",
        help="Comma-separated severities to fetch (e.g. BLOCKER,CRITICAL)",
    ),
    rules: Optional[str] = typer.Option(
        None, "--rules",
        help="Comma-separated SonarQube rule keys to filter",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run",
        help="Fetch and triage issues only; skip Claude invocation",
    ),
    max_batches: Optional[int] = typer.Option(
        None, "--max-batches",
        help="Cap the number of batches to process (useful for testing)",
    ),
    timeout: int = typer.Option(
        300, "--timeout",
        help="Per-batch Claude Code timeout in seconds",
    ),
    strategy: str = typer.Option(
        "per-file", "--strategy",
        help="Batching strategy: 'per-file' (one session per file) or 'per-rule' (one session per file+rule)",
    ),
) -> None:
    """Fetch SonarQube issues, triage them into batches, and fix each batch with Claude Code."""
    ws = workspace or Path.cwd()
    if not ws.exists():
        err_console.print(f"[red]Workspace does not exist: {ws}[/red]")
        raise typer.Exit(code=1)

    severity_list = [s.strip() for s in severities.split(",")] if severities else None
    rule_list = [r.strip() for r in rules.split(",")] if rules else None

    console.print(f"[bold]sast-fixer[/bold] {__version__}  project=[cyan]{project}[/cyan]")
    if dry_run:
        console.print("[yellow]Dry-run mode — no changes will be made[/yellow]")

    # 1. Init DB
    init_db(db_path)

    # 2. Fetch issues from SonarQube
    console.print(f"\n[dim]Connecting to SonarQube at {sonar_url}…[/dim]")
    with SonarClient(sonar_url, sonar_token) as client:
        with get_connection(db_path) as conn:
            upsert_project(conn, project, sonar_url)
        try:
            issues = client.fetch_issues(
                project,
                severities=severity_list,
                rules=rule_list,
            )
        except Exception as exc:
            err_console.print(f"[red]Failed to fetch issues from SonarQube: {exc}[/red]")
            raise typer.Exit(code=1) from exc

    console.print(f"Fetched [bold]{len(issues)}[/bold] open issues from SonarQube.")

    # 3. Upsert issues into state DB
    with get_connection(db_path) as conn:
        upsert_issues(conn, issues)

    # 4. Build batches
    batches = build_batches(issues, strategy=strategy)
    console.print(f"Triaged into [bold]{len(batches)}[/bold] batch(es).")

    if not batches:
        console.print("[green]No actionable batches. Nothing to do.[/green]")
        print_summary(db_path, project)
        return

    # 5. Persist batches and upsert links
    with get_connection(db_path) as conn:
        for batch in batches:
            upsert_batch(conn, batch, project)

    # 6. Process each batch
    if max_batches is not None:
        batches = batches[:max_batches]
        console.print(f"[dim]Capped to {max_batches} batch(es) via --max-batches[/dim]")

    # Session reuse — same session chain across batches, reset after limit
    from orchestrator.runner import SESSION_BATCH_LIMIT
    current_session_id: Optional[str] = None
    session_batch_count = 0

    for i, batch in enumerate(batches, 1):
        session_tag = (
            f" [dim](session {current_session_id[:8]}, "
            f"batch {session_batch_count + 1}/{SESSION_BATCH_LIMIT})[/dim]"
            if current_session_id else " [dim](new session)[/dim]"
        )
        console.print(
            f"\n[{i}/{len(batches)}] [bold]{batch.file_path}[/bold]"
            f"  [cyan]{batch.rule}[/cyan]  {len(batch.issues)} issue(s){session_tag}"
        )

        result, new_session_id = run_batch(
            batch, ws, db_path,
            timeout_seconds=timeout,
            dry_run=dry_run,
            session_id=current_session_id,
        )
        print_batch_progress(result)

        # Advance session chain; reset after limit
        session_batch_count += 1
        if session_batch_count >= SESSION_BATCH_LIMIT:
            current_session_id = None
            session_batch_count = 0
        else:
            current_session_id = new_session_id

    # 7. Final summary
    print_summary(db_path, project)


@app.command()
def status(
    project: str = typer.Option(..., "--project", "-p", help="SonarQube project key"),
    db_path: Path = typer.Option(
        "sast-fixer.db", "--db", envvar="SAST_FIXER_DB",
    ),
) -> None:
    """Show the current fix status for a project."""
    if not db_path.exists():
        err_console.print(f"[red]Database not found: {db_path}[/red]")
        raise typer.Exit(code=1)
    print_summary(db_path, project)


@app.command()
def reset(
    project: str = typer.Option(..., "--project", "-p", help="SonarQube project key"),
    db_path: Path = typer.Option(
        "sast-fixer.db", "--db", envvar="SAST_FIXER_DB",
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
) -> None:
    """Reset all issue and batch statuses to 'queued' for a project."""
    if not db_path.exists():
        err_console.print(f"[red]Database not found: {db_path}[/red]")
        raise typer.Exit(code=1)

    if not yes:
        confirmed = Confirm.ask(
            f"Reset all issues for project [cyan]{project}[/cyan] to 'queued'?"
        )
        if not confirmed:
            console.print("Aborted.")
            return

    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE issues SET status='queued', batch_id=NULL, updated_at=datetime('now') "
            "WHERE project_key=?",
            (project,),
        )
        conn.execute(
            "UPDATE batches SET status='queued', started_at=NULL, finished_at=NULL, "
            "error_message=NULL, claude_session_id=NULL WHERE project_key=?",
            (project,),
        )
        conn.execute("DELETE FROM fix_results WHERE batch_id IN "
                     "(SELECT batch_id FROM batches WHERE project_key=?)", (project,))

    console.print(f"[green]Reset complete for project [bold]{project}[/bold].[/green]")


if __name__ == "__main__":
    app()
