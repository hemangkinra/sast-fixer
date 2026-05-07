import pytest
from pathlib import Path

from orchestrator.state import (
    init_db,
    get_connection,
    upsert_project,
    upsert_issues,
    upsert_batch,
    mark_batch_in_progress,
    mark_batch_finished,
    save_fix_results,
    get_summary,
    get_pending_batches,
)
from tests.conftest import make_issue, make_batch


@pytest.fixture
def db(tmp_path: Path) -> Path:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    return db_path


def _setup_project(db: Path, project_key: str = "myapp") -> None:
    with get_connection(db) as conn:
        upsert_project(conn, project_key, "http://localhost:9000")


def test_init_db_creates_all_tables(db: Path) -> None:
    with get_connection(db) as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {"issues", "batches", "fix_results", "projects", "schema_version"} <= tables


def test_schema_version_is_recorded(db: Path) -> None:
    with get_connection(db) as conn:
        row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
    assert row[0] == 1


def test_init_db_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    init_db(db_path)  # should not raise or duplicate data
    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0]
    assert count == 1


def test_upsert_issues_inserts_new(db: Path) -> None:
    _setup_project(db)
    issue = make_issue(key="k1")
    with get_connection(db) as conn:
        upsert_issues(conn, [issue])
        row = conn.execute("SELECT * FROM issues WHERE id='k1'").fetchone()
    assert row is not None
    assert row["status"] == "queued"


def test_upsert_issues_does_not_overwrite_status(db: Path) -> None:
    _setup_project(db)
    issue = make_issue(key="k1", status="queued")
    with get_connection(db) as conn:
        upsert_issues(conn, [issue])
        conn.execute("UPDATE issues SET status='fixed' WHERE id='k1'")

    with get_connection(db) as conn:
        upsert_issues(conn, [issue])  # re-upsert — must not reset to 'queued'
        row = conn.execute("SELECT status FROM issues WHERE id='k1'").fetchone()
    assert row["status"] == "fixed"


def test_upsert_issues_multiple(db: Path) -> None:
    _setup_project(db)
    issues = [make_issue(key=f"k{i}") for i in range(5)]
    with get_connection(db) as conn:
        upsert_issues(conn, issues)
        count = conn.execute("SELECT COUNT(*) FROM issues").fetchone()[0]
    assert count == 5


def test_upsert_batch_links_issues(db: Path) -> None:
    _setup_project(db)
    issue = make_issue(key="k1")
    batch = make_batch(issues=[issue])
    with get_connection(db) as conn:
        upsert_issues(conn, [issue])
        upsert_batch(conn, batch, "myapp")
        row = conn.execute("SELECT batch_id FROM issues WHERE id='k1'").fetchone()
    assert row["batch_id"] == batch.batch_id


def test_mark_batch_in_progress(db: Path) -> None:
    _setup_project(db)
    issue = make_issue(key="k1")
    batch = make_batch(issues=[issue])
    with get_connection(db) as conn:
        upsert_issues(conn, [issue])
        upsert_batch(conn, batch, "myapp")
        mark_batch_in_progress(conn, batch.batch_id)
        b_row = conn.execute(
            "SELECT status FROM batches WHERE batch_id=?", (batch.batch_id,)
        ).fetchone()
        i_row = conn.execute("SELECT status FROM issues WHERE id='k1'").fetchone()
    assert b_row["status"] == "in_progress"
    assert i_row["status"] == "in_progress"


def test_mark_batch_finished(db: Path) -> None:
    _setup_project(db)
    issue = make_issue(key="k1")
    batch = make_batch(issues=[issue])
    with get_connection(db) as conn:
        upsert_issues(conn, [issue])
        upsert_batch(conn, batch, "myapp")
        mark_batch_in_progress(conn, batch.batch_id)
        mark_batch_finished(
            conn, batch.batch_id, "fixed", claude_session_id="sess-abc"
        )
        row = conn.execute(
            "SELECT status, claude_session_id FROM batches WHERE batch_id=?",
            (batch.batch_id,),
        ).fetchone()
    assert row["status"] == "fixed"
    assert row["claude_session_id"] == "sess-abc"


def test_save_fix_results_updates_issue_status(db: Path) -> None:
    _setup_project(db)
    issue = make_issue(key="k1")
    batch = make_batch(issues=[issue])
    with get_connection(db) as conn:
        upsert_issues(conn, [issue])
        upsert_batch(conn, batch, "myapp")
        mark_batch_in_progress(conn, batch.batch_id)
        save_fix_results(conn, batch.batch_id, [
            {"issue_id": "k1", "outcome": "fixed", "detail": "used PreparedStatement"},
        ])
        row = conn.execute("SELECT status FROM issues WHERE id='k1'").fetchone()
        result = conn.execute(
            "SELECT outcome, detail FROM fix_results WHERE issue_id='k1'"
        ).fetchone()
    assert row["status"] == "fixed"
    assert result["outcome"] == "fixed"
    assert "PreparedStatement" in result["detail"]


def test_get_summary_counts_by_status(db: Path) -> None:
    _setup_project(db)
    issues = [make_issue(key=f"k{i}") for i in range(3)]
    with get_connection(db) as conn:
        upsert_issues(conn, issues)
        conn.execute("UPDATE issues SET status='fixed' WHERE id='k0'")
        conn.execute("UPDATE issues SET status='failed' WHERE id='k1'")
    with get_connection(db) as conn:
        summary = get_summary(conn, "myapp")
    assert summary["issues"]["fixed"] == 1
    assert summary["issues"]["failed"] == 1
    assert summary["issues"]["queued"] == 1
    assert summary["issues"]["total"] == 3


def test_get_pending_batches_returns_queued_only(db: Path) -> None:
    _setup_project(db)
    i1 = make_issue(key="k1")
    i2 = make_issue(key="k2", component="myapp:Other.java", file_path="Other.java")
    b1 = make_batch(batch_id="batch-1", issues=[i1])
    b2 = make_batch(batch_id="batch-2", issues=[i2], component="myapp:Other.java", file_path="Other.java")
    with get_connection(db) as conn:
        upsert_issues(conn, [i1, i2])
        upsert_batch(conn, b1, "myapp")
        upsert_batch(conn, b2, "myapp")
        conn.execute("UPDATE batches SET status='fixed' WHERE batch_id='batch-2'")

    with get_connection(db) as conn:
        pending = get_pending_batches(conn, "myapp")
    assert len(pending) == 1
    assert pending[0]["batch_id"] == "batch-1"
