# My First AI Agent & Daily NHL Betting Workflow

A Python 3.11+ workspace featuring a starter AI agent built on the `google-genai` Interactions API (`gemini-4-hydrogen`) and an automated, ethically rate-limited NHL betting workflow.

## Project Structure

```text
.
├── .github/workflows/       # Cloud GitHub Actions daily schedule
├── .vscode/                 # IDE interpreter, debugger, and formatting settings
├── data/                    # Runtime worksheet (bets.csv), reports, state lock, Wix payloads, cache
├── docs/
│   └── WORKFLOW.md          # Detailed architecture, step-by-step philosophy, and usage guide
├── scripts/
│   ├── review_previous_bets.py  # Script 2: Grades previous days' pending bets
│   └── run_daily_scrape.py      # Script 1: Daily scrape, CSV logging, email/Note & Wix sync
├── src/
│   └── my_agent/
│       ├── agent.py         # Stateful Gemini Interactions API agent
│       ├── cli.py           # Interactive CLI entry point
│       ├── tools.py         # StarterAgent tools
│       └── nhl_betting/     # Scraper, reviewer, storage, Apple Notes/email & Wix CMS modules
├── tests/
│   ├── test_agent.py        # StarterAgent unit tests
│   └── test_nhl_betting.py  # Offline HTML-fixture tests for NHL workflow
├── .env.example             # Environment variable template
├── .gitignore
└── pyproject.toml           # Dependencies, pytest, ruff, and CLI entry points
```

## Starter Agent Setup

1. Activate the virtual environment:

   ```bash
   source .venv/bin/activate
   ```

2. Create your `.env` file from the template and add your Gemini API key:

   ```bash
   cp .env.example .env
   ```

3. Run the agent CLI:

   ```bash
   my-agent
   ```

## NHL Daily Betting Workflow

See [docs/WORKFLOW.md](docs/WORKFLOW.md) for the complete folder breakdown, step-by-step philosophy, CSV schema, GitHub Actions cloud execution, SMTP email publishing, and Wix CMS provisioning.

Quick manual run (review yesterday first, then run today's scrape once):

```bash
.venv/bin/nhl-review
.venv/bin/nhl-daily
```

Cloud / headless run (skips Apple Notes, sends email, and stages Wix CMS payload):

```bash
.venv/bin/nhl-review
.venv/bin/nhl-daily --skip-note --send-email --publish-wix
```

## Development

- Run tests: `.venv/bin/pytest -v`
- Lint code: `.venv/bin/ruff check .`
- Format code: `.venv/bin/ruff format .`
