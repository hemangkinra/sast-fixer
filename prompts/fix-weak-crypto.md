# Task: Fix Weak Cryptography (SonarQube java:S4426 / java:S5542)

## Vulnerability Description
MD5 and SHA-1 are cryptographically broken for security-sensitive uses (collision attacks).
DES, 3DES, RC4, and ECB mode AES are either brute-forceable or structurally broken.
This is OWASP A02:2021 (Cryptographic Failures).

## Fix Strategy

### Weak hash algorithms (MD5, SHA-1) → SHA-256 or SHA-3
```java
// Before
MessageDigest md = MessageDigest.getInstance("MD5");

// After
MessageDigest md = MessageDigest.getInstance("SHA-256");
```
For password hashing, replace with BCrypt/Argon2 — but only if `spring-security-crypto` or
`bcprov-jdk15on` is already in `pom.xml`. Otherwise use SHA-256 and note in `detail` that
a KDF should be adopted separately.

### Weak symmetric cipher (DES, 3DES, RC4) → AES-GCM
```java
// Before
Cipher cipher = Cipher.getInstance("DES/ECB/PKCS5Padding");

// After
Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
// Also generate a proper key:
KeyGenerator kg = KeyGenerator.getInstance("AES");
kg.init(256);
SecretKey key = kg.generateKey();
// And use GCMParameterSpec:
byte[] iv = new byte[12];
new SecureRandom().nextBytes(iv);
GCMParameterSpec spec = new GCMParameterSpec(128, iv);
cipher.init(Cipher.ENCRYPT_MODE, key, spec);
```

### ECB mode AES → GCM mode
```java
// Before
Cipher.getInstance("AES/ECB/PKCS5Padding")
// After
Cipher.getInstance("AES/GCM/NoPadding")
```

### Weak RSA key size → 2048-bit minimum
```java
// Before
KeyPairGenerator.getInstance("RSA").initialize(512);
// After
KeyPairGenerator.getInstance("RSA").initialize(2048);
```

## Constraints
- Do NOT change method signatures or public API contracts.
- Do NOT change the algorithm used for non-security purposes (e.g., checksums for
  file deduplication where collision resistance is irrelevant). Mark such cases as `skipped`
  with a clear note.
- If changing from DES to AES would require changing the key variable type or the initialization
  logic across multiple files, fix all affected files — don't leave compilation broken.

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
