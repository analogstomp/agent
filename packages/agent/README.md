# My First AI Agent

A starter Python 3.11+ AI agent built on the `google-genai` Interactions API (`gemini-4-hydrogen`).

## Structure

```text
packages/agent/
├── src/my_agent/
│   ├── __init__.py
│   ├── agent.py         # Stateful Gemini Interactions API agent
│   ├── cli.py           # Interactive CLI entry point (`my-agent`)
│   ├── tools.py         # Example arithmetic & UTC time tools
│   └── nhl_analyst/     # Weekly NHL edge-tracking & refinement analyst (`nhl-analyst`)
├── tests/
│   ├── test_agent.py
│   └── test_nhl_analyst.py
├── .env.example
└── pyproject.toml
```

## Setup & Usage

1. Copy `.env.example` to `.env` (in this folder or the workspace root) and set `GEMINI_API_KEY`.
2. Install dependencies (`pip install -e ".[dev]"`).
3. Run the interactive CLI:

   ```bash
   my-agent
   ```

4. Run the weekly NHL Analyst agent. It reads `packages/nhl-betting/data/bets.csv` and writes
   Markdown, dated HTML, JSON, and the stable `site/weekly-nhl-report.html` page under
   `packages/nhl-betting/data/analyst/`:

   ```bash
   nhl-analyst
   # Deterministic telemetry only (no Gemini call):
   nhl-analyst --no-llm --no-scrape
   ```

The weekly GitHub Actions workflow publishes the latest HTML report at
[`https://analogstomp.github.io/agent/weekly-nhl-report.html`](https://analogstomp.github.io/agent/weekly-nhl-report.html).
The report page uses a scrollable layout and is publicly accessible for website embeds.
The `Publish Existing Weekly NHL Report` workflow deploys the committed page without generating a new report.

## Development

- Run tests: `pytest -v`
- Lint code: `ruff check .`
- Format code: `ruff format .`
