# Task: Fix Multiple Security Issues in One File

The issues below span multiple SonarQube rules. Fix all of them in a single pass.
Refer to the CLAUDE.md playbook for the fix pattern for each rule.

## General Constraints
- Do NOT change method signatures or public API contracts.
- Do NOT introduce dependencies not already in `pom.xml` or `build.gradle`.
- Apply minimal, surgical fixes only.
- You MAY edit any file needed to complete the fix — subclasses, callers, utilities.

## Issues to Fix
{ISSUE_BLOCK}

## Required Output Format
Respond ONLY with a JSON object. No prose before or after the JSON.

```json
{
  "fixed":   [{"issue_id": "<sonarqube-issue-key>", "outcome": "fixed",   "detail": "brief description of the change made"}],
  "skipped": [{"issue_id": "<sonarqube-issue-key>", "outcome": "skipped", "detail": "reason why this issue was skipped"}],
  "errors":  [{"issue_id": "<sonarqube-issue-key>", "outcome": "error",   "detail": "what went wrong during the fix attempt"}],
  "summary": "one-sentence overall summary"
}
```
