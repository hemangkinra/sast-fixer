from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional


BATCH_SIZE_LIMIT = 5

SEVERITY_ORDER = {"BLOCKER": 0, "CRITICAL": 1, "MAJOR": 2, "MINOR": 3, "INFO": 4}

RULE_PROMPT_MAP: dict[str, str] = {
    "java:S3649": "fix-sql-injection",
    "java:S5131": "fix-xss",
    "java:S6437": "fix-hardcoded-secret",
    "java:S2068": "fix-hardcoded-secret",
    "java:S2755": "fix-xxe",
    "java:S4426": "fix-weak-crypto",
    "java:S5542": "fix-weak-crypto",
    "DEFAULT":    "fix-generic",
}


@dataclass
class Issue:
    key: str
    rule: str
    component: str
    file_path: str
    line: Optional[int]
    message: str
    severity: str
    effort: Optional[str]
    status: str
    project_key: str


@dataclass
class Batch:
    batch_id: str
    rule: str
    component: str
    file_path: str
    issues: list[Issue]
    prompt_template: str


def _batch_id(component: str, rule: str, suffix: int = 0) -> str:
    raw = f"{component}:{rule}:{suffix}"
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def resolve_prompt_template(rule: str) -> str:
    return RULE_PROMPT_MAP.get(rule, RULE_PROMPT_MAP["DEFAULT"])


def _severity_key(issue: Issue) -> int:
    return SEVERITY_ORDER.get(issue.severity, 99)


def build_batches(issues: list[Issue], strategy: str = "per-file") -> list[Batch]:
    """
    strategy="per-file"  : one batch per file, all rules fixed in a single session
    strategy="per-rule"  : one batch per (file, rule) — more isolated but more sessions
    """
    queued = [i for i in issues if i.status == "queued"]

    if strategy == "per-rule":
        return _build_batches_per_rule(queued)
    return _build_batches_per_file(queued)


def _build_batches_per_file(issues: list[Issue]) -> list[Batch]:
    grouped: dict[str, list[Issue]] = defaultdict(list)
    for issue in issues:
        grouped[issue.component].append(issue)

    batches: list[Batch] = []
    for component, group in grouped.items():
        group.sort(key=_severity_key)
        file_path = group[0].file_path

        # Use "fix-multi-rule" template when multiple rules present, else specific template
        rules_present = {i.rule for i in group}
        if len(rules_present) == 1:
            template = resolve_prompt_template(next(iter(rules_present)))
        else:
            template = "fix-multi-rule"

        for chunk_idx, start in enumerate(range(0, len(group), BATCH_SIZE_LIMIT)):
            chunk = group[start : start + BATCH_SIZE_LIMIT]
            # Use component as batch key (no rule suffix since we're mixing rules)
            batches.append(
                Batch(
                    batch_id=_batch_id(component, "per-file", chunk_idx),
                    rule=",".join(sorted(rules_present)),
                    component=component,
                    file_path=file_path,
                    issues=chunk,
                    prompt_template=template,
                )
            )

    batches.sort(key=lambda b: _severity_key(b.issues[0]))
    return batches


def _build_batches_per_rule(issues: list[Issue]) -> list[Batch]:
    grouped: dict[tuple[str, str], list[Issue]] = defaultdict(list)
    for issue in issues:
        grouped[(issue.component, issue.rule)].append(issue)

    batches: list[Batch] = []
    for (component, rule), group in grouped.items():
        group.sort(key=_severity_key)
        file_path = group[0].file_path
        template = resolve_prompt_template(rule)

        for chunk_idx, start in enumerate(range(0, len(group), BATCH_SIZE_LIMIT)):
            chunk = group[start : start + BATCH_SIZE_LIMIT]
            batches.append(
                Batch(
                    batch_id=_batch_id(component, rule, chunk_idx),
                    rule=rule,
                    component=component,
                    file_path=file_path,
                    issues=chunk,
                    prompt_template=template,
                )
            )

    batches.sort(key=lambda b: _severity_key(b.issues[0]))
    return batches
