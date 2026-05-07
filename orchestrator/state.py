from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, Optional

from orchestrator.triage import Batch, Issue


_MIGRATIONS: list[str] = [
    # Migration 1 — initial schema
    """
    CREATE TABLE IF NOT EXISTS schema_version (
        version    INTEGER PRIMARY KEY,
        applied_at TEXT    NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS projects (
        project_key TEXT PRIMARY KEY,
        sonar_url   TEXT NOT NULL,
        created_at  TEXT NOT NULL DEFAULT (datetime('now')),
        last_run_at TEXT
    );

    CREATE TABLE IF NOT EXISTS issues (
        id          TEXT    PRIMARY KEY,
        project_key TEXT    NOT NULL,
        rule        TEXT    NOT NULL,
        component   TEXT    NOT NULL,
        file_path   TEXT    NOT NULL,
        line        INTEGER,
        message     TEXT    NOT NULL,
        severity    TEXT    NOT NULL,
        effort      TEXT,
        status      TEXT    NOT NULL DEFAULT 'queued',
        batch_id    TEXT,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at  TEXT    NOT NULL DEFAULT (datetime('now')),
        FOREIGN KEY (project_key) REFERENCES projects(project_key)
    );

    CREATE TABLE IF NOT EXISTS batches (
        batch_id          TEXT PRIMARY KEY,
        project_key       TEXT NOT NULL,
        rule              TEXT NOT NULL,
        component         TEXT NOT NULL,
        file_path         TEXT NOT NULL,
        prompt_template   TEXT NOT NULL,
        status            TEXT NOT NULL DEFAULT 'queued',
        claude_session_id TEXT,
        created_at        TEXT NOT NULL DEFAULT (datetime('now')),
        started_at        TEXT,
        finished_at       TEXT,
        error_message     TEXT,
        FOREIGN KEY (project_key) REFERENCES projects(project_key)
    );

    CREATE TABLE IF NOT EXISTS fix_results (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id   TEXT    NOT NULL,
        issue_id   TEXT    NOT NULL,
        outcome    TEXT    NOT NULL,
        detail     TEXT,
        created_at TEXT    NOT NULL DEFAULT (datetime('now')),
        FOREIGN KEY (batch_id)  REFERENCES batches(batch_id),
        FOREIGN KEY (issue_id)  REFERENCES issues(id)
    );

    CREATE INDEX IF NOT EXISTS idx_issues_project ON issues(project_key);
    CREATE INDEX IF NOT EXISTS idx_issues_status  ON issues(status);
    CREATE INDEX IF NOT EXISTS idx_batches_status ON batches(status);

    INSERT OR IGNORE INTO schema_version(version) VALUES (1);
    """,
]

DB_SCHEMA_VERSION = len(_MIGRATIONS)


@contextmanager
def get_connection(db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    with get_connection(db_path) as conn:
        current = _get_schema_version(conn)
        for i, migration_sql in enumerate(_MIGRATIONS):
            version = i + 1
            if version > current:
                for statement in migration_sql.strip().split(";"):
                    stmt = statement.strip()
                    if stmt:
                        conn.execute(stmt)
                conn.execute(
                    "INSERT OR REPLACE INTO schema_version(version) VALUES (?)",
                    (version,),
                )


def _get_schema_version(conn: sqlite3.Connection) -> int:
    try:
        row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
        return row[0] or 0
    except sqlite3.OperationalError:
        return 0


def upsert_project(conn: sqlite3.Connection, project_key: str, sonar_url: str) -> None:
    conn.execute(
        """
        INSERT INTO projects(project_key, sonar_url)
        VALUES (?, ?)
        ON CONFLICT(project_key) DO UPDATE SET
            sonar_url   = excluded.sonar_url,
            last_run_at = datetime('now')
        """,
        (project_key, sonar_url),
    )


def upsert_issues(conn: sqlite3.Connection, issues: list[Issue]) -> None:
    conn.executemany(
        """
        INSERT OR IGNORE INTO issues
            (id, project_key, rule, component, file_path, line, message, severity, effort, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (i.key, i.project_key, i.rule, i.component, i.file_path,
             i.line, i.message, i.severity, i.effort, i.status)
            for i in issues
        ],
    )


def upsert_batch(conn: sqlite3.Connection, batch: Batch, project_key: str) -> None:
    issue_ids = [i.key for i in batch.issues]
    conn.execute(
        """
        INSERT OR IGNORE INTO batches
            (batch_id, project_key, rule, component, file_path, prompt_template)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (batch.batch_id, project_key, batch.rule, batch.component,
         batch.file_path, batch.prompt_template),
    )
    conn.executemany(
        "UPDATE issues SET batch_id = ?, updated_at = datetime('now') WHERE id = ?",
        [(batch.batch_id, iid) for iid in issue_ids],
    )


def mark_batch_in_progress(conn: sqlite3.Connection, batch_id: str) -> None:
    conn.execute(
        """
        UPDATE batches SET status = 'in_progress', started_at = datetime('now')
        WHERE batch_id = ?
        """,
        (batch_id,),
    )
    conn.execute(
        "UPDATE issues SET status = 'in_progress', updated_at = datetime('now') WHERE batch_id = ?",
        (batch_id,),
    )


def mark_batch_finished(
    conn: sqlite3.Connection,
    batch_id: str,
    outcome: str,
    error_message: Optional[str] = None,
    claude_session_id: Optional[str] = None,
) -> None:
    conn.execute(
        """
        UPDATE batches SET
            status            = ?,
            finished_at       = datetime('now'),
            error_message     = ?,
            claude_session_id = ?
        WHERE batch_id = ?
        """,
        (outcome, error_message, claude_session_id, batch_id),
    )


def save_fix_results(
    conn: sqlite3.Connection,
    batch_id: str,
    results: list[dict],
) -> None:
    for r in results:
        conn.execute(
            "INSERT INTO fix_results(batch_id, issue_id, outcome, detail) VALUES (?, ?, ?, ?)",
            (batch_id, r["issue_id"], r["outcome"], r.get("detail")),
        )
        conn.execute(
            "UPDATE issues SET status = ?, updated_at = datetime('now') WHERE id = ?",
            (r["outcome"], r["issue_id"]),
        )


def get_summary(conn: sqlite3.Connection, project_key: str) -> dict:
    rows = conn.execute(
        """
        SELECT status, COUNT(*) as cnt
        FROM issues WHERE project_key = ?
        GROUP BY status
        """,
        (project_key,),
    ).fetchall()
    summary = {r["status"]: r["cnt"] for r in rows}
    summary["total"] = sum(summary.values())

    severity_rows = conn.execute(
        """
        SELECT severity, status, COUNT(*) as cnt
        FROM issues WHERE project_key = ?
        GROUP BY severity, status
        """,
        (project_key,),
    ).fetchall()
    by_severity: dict[str, dict[str, int]] = {}
    for r in severity_rows:
        by_severity.setdefault(r["severity"], {})[r["status"]] = r["cnt"]

    batch_rows = conn.execute(
        """
        SELECT status, COUNT(*) as cnt
        FROM batches WHERE project_key = ?
        GROUP BY status
        """,
        (project_key,),
    ).fetchall()
    batches = {r["status"]: r["cnt"] for r in batch_rows}

    return {"issues": summary, "by_severity": by_severity, "batches": batches}


def get_pending_batches(conn: sqlite3.Connection, project_key: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT b.batch_id, b.rule, b.component, b.file_path, b.prompt_template,
               GROUP_CONCAT(i.id) as issue_ids
        FROM batches b
        JOIN issues i ON i.batch_id = b.batch_id
        WHERE b.project_key = ? AND b.status = 'queued'
        GROUP BY b.batch_id
        """,
        (project_key,),
    ).fetchall()
    return [dict(r) for r in rows]
