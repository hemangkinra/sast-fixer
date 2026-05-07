# Task: Fix XML External Entity (XXE) Vulnerability (SonarQube java:S2755)

## Vulnerability Description
XXE occurs when an XML parser processes external entity references embedded in attacker-controlled
XML. This can expose local files, enable SSRF, or cause denial of service.
This is OWASP A05:2021 (Security Misconfiguration).

## Fix Strategy
Apply the appropriate hardening for the parser type found in the flagged file:

### DocumentBuilderFactory
```java
DocumentBuilderFactory dbf = DocumentBuilderFactory.newInstance();
dbf.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
dbf.setFeature("http://xml.org/sax/features/external-general-entities", false);
dbf.setFeature("http://xml.org/sax/features/external-parameter-entities", false);
dbf.setXIncludeAware(false);
dbf.setExpandEntityReferences(false);
```

### SAXParserFactory
```java
SAXParserFactory spf = SAXParserFactory.newInstance();
spf.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
spf.setFeature("http://xml.org/sax/features/external-general-entities", false);
spf.setFeature("http://xml.org/sax/features/external-parameter-entities", false);
```

### XMLInputFactory (StAX)
```java
XMLInputFactory xif = XMLInputFactory.newInstance();
xif.setProperty(XMLInputFactory.IS_SUPPORTING_EXTERNAL_ENTITIES, false);
xif.setProperty(XMLInputFactory.SUPPORT_DTD, false);
```

### TransformerFactory
```java
TransformerFactory tf = TransformerFactory.newInstance();
tf.setAttribute(XMLConstants.ACCESS_EXTERNAL_DTD, "");
tf.setAttribute(XMLConstants.ACCESS_EXTERNAL_STYLESHEET, "");
```

Place the hardening calls immediately after the factory `newInstance()` call, before any
document or parser is created from the factory.

## Constraints
- Do NOT change method signatures or public API contracts.
- Preserve the rest of the XML processing logic exactly.
- If the factory is created in a shared utility method used by many callers, fix it there
  (single fix covers all callers).
- If the factory comes from a dependency injection container and cannot be modified locally,
  mark as `skipped`.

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
