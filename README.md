# Workspace Repository Overview

This repository contains two independent Python 3.11+ packages under `packages/`:

| Package | Path | Description | README |
| --- | --- | --- | --- |
| `my-first-agent` | [packages/agent/](packages/agent/) | Starter AI agent built on the `google-genai` Interactions API | [packages/agent/README.md](packages/agent/README.md) |
| `nhl-daily-betting` | [packages/nhl-betting/](packages/nhl-betting/) | Automated NHL scraper, bet reviewer, email publisher, & hosted HTML reports | [packages/nhl-betting/README.md](packages/nhl-betting/README.md) |

## Repository Layout

```text
.
├── .github/workflows/
│   ├── daily-nhl-betting.yml      # Daily GitHub Actions job targeting packages/nhl-betting
│   ├── weekly-nhl-analyst.yml     # Weekly report generation and Wix Insights publishing
│   ├── monthly-nhl-analyst.yml    # Monthly deep-dive/weekly audit report and Wix Insights publishing
│   └── publish-existing-weekly-report-to-wix.yml # Republish weekly Wix report and refresh daily Pages HTML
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

The weekly analyst workflow converts its generated HTML to Wix Rich Content and upserts it
into the `Insights` CMS collection.
