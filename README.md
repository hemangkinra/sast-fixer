# sast-fixer

Orchestration system that automatically fixes [SonarQube](https://www.sonarsource.com/products/sonarqube/) SAST issues in Spring Boot projects using [Claude Code](https://claude.ai/code) as the AI worker.

## How It Works

```
Orchestrator CLI
    → Fetches open issues from SonarQube REST API
    → Groups issues into batches by file + rule type
    → For each batch: spawns Claude Code headlessly with a focused fix prompt
    → Claude reads the source, applies the fix, and returns structured JSON
    → Orchestrator persists results in SQLite and shows a summary
```

## Phase 1 Status

Working walking skeleton — no Docker, no MCP servers, no Postgres.

**Supported SonarQube rules:**

| Rule | Vulnerability | OWASP |
|------|--------------|-------|
| `java:S3649` | SQL Injection | A03:2021 |
| `java:S5131` | XSS | A03:2021 |
| `java:S6437` / `java:S2068` | Hardcoded Credentials | A07:2021 |
| `java:S2755` | XXE | A05:2021 |
| `java:S4426` / `java:S5542` | Weak Cryptography | A02:2021 |

## Prerequisites

- Python 3.11+
- [Claude Code CLI](https://claude.ai/download) installed and authenticated (`claude --version`)
- SonarQube instance with at least one analysed Java project

## Installation

```bash
# Clone the repo
git clone <repo-url>
cd sast-fixer

# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate  # on Windows: .venv\Scripts\activate

# Install
pip install -e ".[dev]"

# Verify
sast-fixer --version
```

## Configuration

Set environment variables (or pass as CLI flags):

```bash
export SONARQUBE_URL=http://localhost:9000    # default
export SONARQUBE_TOKEN=squ_xxxxxxxxxxxxx
export SAST_FIXER_DB=sast-fixer.db           # default
```

## Usage

### Fetch + Triage Only (no AI invocation)

```bash
sast-fixer run --project=myapp --dry-run
```

### Fix One Batch (cost-safe test)

```bash
sast-fixer run \
  --project=myapp \
  --workspace=/path/to/myapp/src \
  --severities=CRITICAL \
  --max-batches=1
```

### Full Run

```bash
sast-fixer run \
  --project=myapp \
  --workspace=/path/to/myapp/src \
  --severities=BLOCKER,CRITICAL
```

### Check Status

```bash
sast-fixer status --project=myapp
```

### Reset (re-queue all issues)

```bash
sast-fixer reset --project=myapp --yes
```

## End-to-End Demo

The `sample-vulns/` directory contains `UserController.java` with two SQL injection issues (`java:S3649`) on lines 29 and 52.

**Steps to reproduce:**

1. Point SonarQube at `sample-vulns/` and run an analysis. Note the project key.
2. Run:
   ```bash
   sast-fixer run \
     --project=<key> \
     --workspace=./sample-vulns \
     --rules=java:S3649 \
     --max-batches=1
   ```
3. Claude Code will replace both `Statement.executeQuery(builtString)` calls with
   parameterized `PreparedStatement` queries.
4. Review the diff:
   ```bash
   git diff ./sample-vulns
   ```

## Project Structure

```
sast-fixer/
├── orchestrator/
│   ├── cli.py           # typer CLI: run / status / reset
│   ├── sonar_client.py  # SonarQube REST API client
│   ├── triage.py        # Issue/Batch models + grouping logic
│   ├── state.py         # SQLite persistence
│   ├── runner.py        # Claude Code subprocess invocation
│   └── reporter.py      # Rich terminal output
├── prompts/             # Fix prompt templates per vulnerability class
├── playbooks/
│   └── CLAUDE.md        # Knowledge layer injected into each Claude session
├── sample-vulns/        # Intentionally vulnerable Spring Boot code for demo
├── tests/               # pytest suite (run without SonarQube or Claude)
├── config/
│   └── mcp-servers.json # MCP server config (stub — populated in Phase 2)
└── pyproject.toml
```

## Running Tests

```bash
pytest tests/ -v
```

All tests run without a SonarQube instance or Claude Code — HTTP calls are mocked with
`respx`, subprocess calls are mocked with `pytest-mock`.

## Guardrails

- **No auto-merge**: Claude never pushes or opens PRs (Phase 1 outputs diffs locally only).
- **Test gate**: Integrate `mvn test` in Phase 2 before committing any fix.
- **Scope limit**: `--allowed-tools Read,Edit,Bash(git diff:*)` — Claude cannot run arbitrary shell.
- **Idempotent**: `upsert_issues` uses `INSERT OR IGNORE` — rerunning never resets fixed issues.
- **Cost control**: `--max-batches` caps Claude invocations; `--dry-run` skips them entirely.

## Roadmap

| Phase | Focus |
|-------|-------|
| **1** (current) | Walking skeleton: local fix loop, SQLite state, no Docker |
| **2** | SonarQube + Build MCP servers; Docker worker isolation; GitHub PR automation |
| **3** | Postgres + Redis; webhook triggers; Slack reporting; multi-repo support |
