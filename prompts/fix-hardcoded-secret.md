# Task: Fix Hardcoded Credentials (SonarQube java:S6437 / java:S2068)

## Vulnerability Description
Hardcoded passwords, API keys, and tokens embedded in source code are trivially discoverable
via repository history or decompilation. They cannot be rotated without a code change.
This is OWASP A07:2021 (Identification and Authentication Failures).

## Fix Strategy
1. Replace the literal value with a Spring `@Value` injection from `application.properties`
   or environment variables:
   ```java
   // Before
   private static final String DB_PASSWORD = "s3cr3t";

   // After
   @Value("${app.db.password}")
   private String dbPassword;
   ```
2. If the class is not a Spring bean, read from `System.getenv()`:
   ```java
   private static final String API_KEY = System.getenv("APP_API_KEY");
   ```
3. Add a placeholder in `application.properties` (if it exists in the repo):
   ```properties
   # Set via environment variable APP_DB_PASSWORD
   app.db.password=${APP_DB_PASSWORD}
   ```
4. Do NOT commit actual secret values anywhere, including in `application.properties`.
   Use `${ENV_VAR_NAME}` Spring property placeholder syntax.
5. For test files: replace the literal with a clearly fake test value like `"test-password"` or
   `"change-me"`, or use `@Value` pointing to `application-test.properties`.

## Constraints
- Do NOT change method signatures or public API contracts.
- Do NOT remove the field — replace its value source only.
- If the secret is used in a `static` initializer or a constant referenced in annotations
  (e.g., `@RequestMapping`), mark as `skipped` — Spring cannot inject into annotations.
- If you cannot determine the correct environment variable name from context, use the pattern
  `APP_<FIELD_NAME_UPPERCASE>` and note it in `detail`.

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
