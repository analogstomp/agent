# Workspace Repository Overview

This repository contains two independent Python 3.11+ packages under `packages/`:

| Package | Path | Description | README |
| --- | --- | --- | --- |
| `my-first-agent` | [packages/agent/](packages/agent/) | Starter AI agent built on the `google-genai` Interactions API | [packages/agent/README.md](packages/agent/README.md) |
| `nhl-daily-betting` | [packages/nhl-betting/](packages/nhl-betting/) | Automated NHL scraper, bet reviewer, email publisher, & Wix CMS sync | [packages/nhl-betting/README.md](packages/nhl-betting/README.md) |

## Repository Layout

```text
.
├── .github/workflows/
│   ├── daily-nhl-betting.yml      # Daily GitHub Actions job targeting packages/nhl-betting
│   ├── weekly-nhl-analyst.yml     # Weekly analyst report generation and Pages publishing
│   └── publish-weekly-report.yml  # Publish the existing report without rerunning analysis
├── .vscode/                       # Shared workspace interpreter, debugger, and Ruff settings
├── packages/
│   ├── agent/                     # Independent Gemini starter agent package
│   └── nhl-betting/               # Independent NHL daily betting package + data/
├── .env.example
├── .gitignore
└── pyproject.toml                 # Workspace-wide Ruff & Pytest configuration
```

## Quick Commands (Workspace Root)

- Activate virtual environment: `source .venv/bin/activate`
- Run all tests across both packages: `.venv/bin/pytest -v`
- Lint both packages: `.venv/bin/ruff check .`
- Format both packages: `.venv/bin/ruff format .`
- Run the starter agent CLI: `.venv/bin/my-agent`
- Run the NHL workflow manually (from `packages/nhl-betting/`):
  ```bash
  cd packages/nhl-betting
  ../../.venv/bin/nhl-review
  ../../.venv/bin/nhl-daily
  ```

The weekly analyst HTML report is published at
[`https://analogstomp.github.io/agent/weekly-nhl-report.html`](https://analogstomp.github.io/agent/weekly-nhl-report.html).
