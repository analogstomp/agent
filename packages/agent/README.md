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
   dated Markdown, HTML, and JSON files under `packages/nhl-betting/data/analyst/`:

   ```bash
   nhl-analyst
   # Deterministic telemetry only (no Gemini call):
   nhl-analyst --no-llm --no-scrape
   ```

The weekly GitHub Actions workflow converts the HTML report to Wix Rich Content and upserts an
item into the Wix `Insights` collection. The default field IDs are `publishDate`, `title`, and
`richContent`; configure the Wix Data API credentials or `WIX_INSIGHTS_CMS_COMMAND` in repository
secrets/variables. Use the `Publish Existing Weekly NHL Report to Wix` workflow with an existing
report date to retry publishing without rerunning the analysis.

5. Run the monthly NHL Analyst agent. It repeats the weekly analysis with more tool rounds and a
   longer timeout, audits the last ~35 days of weekly reports claim-by-claim, and ends with
   steering recommendations for the weekly agent. It writes `NHL_MONTHLY_REPORT_*` and
   `NHL_MONTHLY_SNAPSHOT_*` files beside the weekly outputs and is published to the same Wix `Insights` collection
   (`nhl-wix-sync --monthly-report-html ...`):

   ```bash
   nhl-monthly-analyst
   nhl-monthly-analyst --no-llm --no-scrape
   ```

   The `Monthly NHL Analyst Agent` workflow runs it on the 1st of each month at 10:00 ET.

### Suggestion box

Weekly and monthly analysts append proposals to `packages/nhl-betting/data/analyst/suggestions.json`
(schema documented in `nhl_analyst/suggestions.py`). Entries carry a `source`, confidence/impact/effort
tags, sample size, and an implementation-ready `proposal` (steps, files, acceptance criteria).
Ranking weights monthly (1.5x) over weekly (1.0x), scales by confidence, impact and sample size
(n < 50 halves the score), and repeated keys endorse existing entries. Weekly may submit up to 3
strong changes per run; monthly up to 8 and may add `alt_model` entries whose rule backtest is
recomputed by code. To act on one, implement it and set `status` (`accepted`, `implemented`,
`rejected`, `superseded`) with a `resolution` note.

## Development

- Run tests: `pytest -v`
- Lint code: `ruff check .`
- Format code: `ruff format .`
