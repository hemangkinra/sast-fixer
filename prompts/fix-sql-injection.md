# Task: Fix SQL Injection Vulnerability (SonarQube java:S3649)

## Vulnerability Description
SQL injection occurs when user-controlled input is concatenated directly into SQL strings.
An attacker can manipulate the query to access, modify, or delete arbitrary data, or in some
databases execute OS commands. This is OWASP A03:2021 (Injection).

## Fix Strategy
1. Replace `Statement.executeQuery(builtString)` / `Statement.execute(builtString)` with
   `PreparedStatement` and `?` placeholders:
   ```java
   // Before
   String sql = "SELECT * FROM users WHERE name = '" + name + "'";
   stmt.executeQuery(sql);

   // After
   String sql = "SELECT * FROM users WHERE name = ?";
   PreparedStatement ps = conn.prepareStatement(sql);
   ps.setString(1, name);
   ps.executeQuery();
   ```
2. For Spring JDBC (`JdbcTemplate`), use `?` placeholders with the varargs overload:
   ```java
   jdbcTemplate.query("SELECT * FROM users WHERE name = ?", mapper, name);
   ```
3. For JPA/Hibernate, use named parameters — never `createNativeQuery(built_string)`:
   ```java
   TypedQuery<User> q = em.createQuery("FROM User u WHERE u.name = :name", User.class);
   q.setParameter("name", name);
   ```
4. For Spring Data JPA repositories, use `@Query` with `:param` syntax or method-name queries.

## Constraints
- Do NOT change method signatures or public API contracts.
- Do NOT introduce dependencies not already present in `pom.xml` or `build.gradle`.
- Preserve existing exception handling patterns (checked exceptions, try-with-resources).
- You MAY edit any file needed to complete the fix — callers, utilities, parent classes.
- Only skip if the query spans a framework abstraction you cannot safely modify (e.g. generated code).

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
