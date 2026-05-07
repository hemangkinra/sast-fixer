# Task: Fix Security Vulnerability

## Vulnerability Description
A security issue has been identified by SonarQube static analysis. Review the flagged code
and apply the recommended fix based on the rule description and issue message.

## Fix Strategy
1. Read the SonarQube issue message carefully to understand the vulnerability.
2. Look up the rule documentation if needed to understand the recommended fix pattern.
3. Apply the minimal change that addresses the root cause.
4. Prefer well-established Java security patterns (Java Cryptography Architecture,
   OWASP Java Encoder, parameterized queries, etc.).

## Constraints
- Do NOT change method signatures or public API contracts.
- Do NOT introduce new dependencies not already in `pom.xml` or `build.gradle`.
- Apply minimal, surgical fixes only.
- You MAY edit any file needed — subclasses, callers, utilities. Only skip if the fix requires a new external dependency or a full architectural rewrite.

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
