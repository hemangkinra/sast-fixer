import pytest
from pathlib import Path
from orchestrator.triage import Issue, Batch


def make_issue(
    key: str = "issue-1",
    rule: str = "java:S3649",
    component: str = "myapp:src/main/java/UserDao.java",
    file_path: str = "src/main/java/UserDao.java",
    line: int = 42,
    message: str = "SQL injection possible here",
    severity: str = "CRITICAL",
    effort: str = "5min",
    status: str = "queued",
    project_key: str = "myapp",
) -> Issue:
    return Issue(
        key=key,
        rule=rule,
        component=component,
        file_path=file_path,
        line=line,
        message=message,
        severity=severity,
        effort=effort,
        status=status,
        project_key=project_key,
    )


def make_batch(
    batch_id: str = "abc123def456",
    rule: str = "java:S3649",
    component: str = "myapp:src/main/java/UserDao.java",
    file_path: str = "src/main/java/UserDao.java",
    issues: list[Issue] | None = None,
    prompt_template: str = "fix-sql-injection",
) -> Batch:
    return Batch(
        batch_id=batch_id,
        rule=rule,
        component=component,
        file_path=file_path,
        issues=issues or [make_issue()],
        prompt_template=prompt_template,
    )
