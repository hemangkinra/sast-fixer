import pytest

from orchestrator.triage import build_batches, resolve_prompt_template, BATCH_SIZE_LIMIT
from tests.conftest import make_issue


def test_build_batches_per_file_groups_all_rules_in_same_file() -> None:
    issues = [
        make_issue(key=f"k{i}", rule="java:S3649", component="app:Dao.java") for i in range(3)
    ] + [
        make_issue(key=f"x{i}", rule="java:S5131", component="app:Dao.java") for i in range(2)
    ]
    batches = build_batches(issues, strategy="per-file")
    assert len(batches) == 1
    assert len(batches[0].issues) == 5


def test_build_batches_per_rule_groups_by_component_and_rule() -> None:
    issues = [
        make_issue(key=f"k{i}", rule="java:S3649", component="app:Dao.java") for i in range(3)
    ] + [
        make_issue(key=f"x{i}", rule="java:S5131", component="app:Dao.java") for i in range(2)
    ]
    batches = build_batches(issues, strategy="per-rule")
    assert len(batches) == 2
    rules = {b.rule for b in batches}
    assert "java:S3649" in rules
    assert "java:S5131" in rules


def test_build_batches_caps_at_limit() -> None:
    issues = [
        make_issue(key=f"k{i}", rule="java:S3649", component="app:Dao.java")
        for i in range(BATCH_SIZE_LIMIT + 2)
    ]
    batches = build_batches(issues, strategy="per-file")
    assert len(batches) == 2
    assert len(batches[0].issues) == BATCH_SIZE_LIMIT
    assert len(batches[1].issues) == 2


def test_build_batches_severity_sort() -> None:
    issues = [
        make_issue(key="minor-1", severity="MINOR", component="app:A.java", rule="java:S3649"),
        make_issue(key="blocker-1", severity="BLOCKER", component="app:B.java", rule="java:S3649"),
        make_issue(key="critical-1", severity="CRITICAL", component="app:C.java", rule="java:S3649"),
    ]
    batches = build_batches(issues, strategy="per-file")
    severities = [b.issues[0].severity for b in batches]
    assert severities == ["BLOCKER", "CRITICAL", "MINOR"]


def test_build_batches_only_includes_queued() -> None:
    issues = [
        make_issue(key="k1", status="queued"),
        make_issue(key="k2", status="fixed"),
        make_issue(key="k3", status="in_progress"),
    ]
    batches = build_batches(issues, strategy="per-file")
    total_issues = sum(len(b.issues) for b in batches)
    assert total_issues == 1


def test_build_batches_different_components_are_separate_batches() -> None:
    issues = [
        make_issue(key="k1", component="app:A.java", file_path="A.java", rule="java:S3649"),
        make_issue(key="k2", component="app:B.java", file_path="B.java", rule="java:S3649"),
    ]
    batches = build_batches(issues, strategy="per-file")
    assert len(batches) == 2


def test_build_batches_stable_batch_id() -> None:
    issues = [make_issue(key="k1", component="app:A.java", rule="java:S3649")]
    b1 = build_batches(issues, strategy="per-file")
    b2 = build_batches(issues, strategy="per-file")
    assert b1[0].batch_id == b2[0].batch_id


def test_build_batches_empty_returns_empty() -> None:
    assert build_batches([]) == []


def test_build_batches_per_file_uses_specific_template_for_single_rule() -> None:
    issues = [make_issue(key="k1", rule="java:S3649")]
    batches = build_batches(issues, strategy="per-file")
    assert batches[0].prompt_template == "fix-sql-injection"


def test_build_batches_per_file_uses_multi_rule_template_for_mixed_rules() -> None:
    issues = [
        make_issue(key="k1", rule="java:S3649", component="app:A.java"),
        make_issue(key="k2", rule="java:S5131", component="app:A.java"),
    ]
    batches = build_batches(issues, strategy="per-file")
    assert batches[0].prompt_template == "fix-multi-rule"


def test_resolve_prompt_template_known_rules() -> None:
    assert resolve_prompt_template("java:S3649") == "fix-sql-injection"
    assert resolve_prompt_template("java:S5131") == "fix-xss"
    assert resolve_prompt_template("java:S6437") == "fix-hardcoded-secret"
    assert resolve_prompt_template("java:S2755") == "fix-xxe"
    assert resolve_prompt_template("java:S4426") == "fix-weak-crypto"


def test_resolve_prompt_template_unknown_falls_back() -> None:
    assert resolve_prompt_template("java:S9999") == "fix-generic"
    assert resolve_prompt_template("") == "fix-generic"
