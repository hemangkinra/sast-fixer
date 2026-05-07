# Task: Fix Cross-Site Scripting (XSS) Vulnerability (SonarQube java:S5131)

## Vulnerability Description
Reflected XSS occurs when user-controlled data is echoed back in HTTP responses without
encoding. An attacker can inject JavaScript that runs in the victim's browser, stealing
session tokens or performing actions on their behalf. This is OWASP A03:2021 (Injection).

## Fix Strategy
1. For JSP/JSTL: replace `<%= request.getParameter("x") %>` with `<c:out value="${param.x}"/>`.
   `c:out` HTML-encodes by default.
2. For Spring MVC returning `@ResponseBody` strings that embed user input, use
   `org.owasp.encoder.Encode.forHtml(userInput)`:
   ```java
   return "<p>" + Encode.forHtml(name) + "</p>";
   ```
   Add OWASP Java Encoder only if already in `pom.xml`; otherwise use
   `org.springframework.web.util.HtmlUtils.htmlEscape(userInput)` which is always available.
3. For Thymeleaf: `th:text` escapes by default; replace `th:utext` with `th:text` when the
   value is user-controlled.
4. For error messages reflected into responses: wrap with `HtmlUtils.htmlEscape()`.
5. Set `Content-Type: text/plain` instead of `text/html` when the response is not HTML.

## Constraints
- Do NOT change method signatures or public API contracts.
- Do NOT add new Maven/Gradle dependencies unless `owasp-java-encoder` is already present.
- If the reflection point is inside a JavaScript context (not HTML), mark as `skipped` —
  JS context encoding requires different handling.
- If the issue is in a template file (`.jsp`, `.html`) not covered by this batch, mark as `skipped`.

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
