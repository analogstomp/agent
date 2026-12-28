# My First AI Agent & NHL Analyst (`my-first-agent`)

Provides two related capabilities in `packages/agent/`:
1. **`my_agent.agent` / `my_agent.cli`**: A general-purpose stateful tool-calling wrapper (`StarterAgent`) built on the `google-genai` Interactions API with retry/fallback model support.
2. **`my_agent.nhl_analyst`**: Weekly and monthly quantitative + LLM auditing agents that read `packages/nhl-betting/data/bets.csv`, enrich games ethically from Covers.com, simulate Round-Robin tie parlays, backtest Challenger thresholds, maintain a shared `suggestions.json` backlog, and emit HTML/Markdown reports for Wix Insights CMS.

## Architecture & Module Map

```text
packages/agent/
├── src/my_agent/
│   ├── __init__.py                  # Exports AgentConfig, StarterAgent
│   ├── agent.py                     # Core Interactions API loop, retry/backoff, & fallback model
│   ├── cli.py                       # Interactive REPL (`my-agent`) using agent.py + tools.py
│   ├── tools.py                     # Starter tools (`get_current_time`, `calculate`)
│   └── nhl_analyst/
│       ├── __init__.py              # Public exports for weekly analyst
│       ├── scraper.py               # Ethical Covers context scraper (records, rosters, injuries, goalies, stats)
│       ├── analytics.py             # Deterministic telemetry, slices, Round-Robin sims, & Challenger backtests
│       ├── tools.py                 # Binds analytics.py + scraper.py to Gemini function declarations
│       ├── rendering.py             # Markdown→HTML parser, responsive CSS, & appendix tables
│       ├── emailer.py               # SMTP publisher shared by weekly & monthly runs
│       ├── feedback.py              # Reads reader/operator guidance from data/analyst/feedback.json
│       ├── suggestions.py           # Shared weekly/monthly proposal box (`suggestions.json`) & alt_model scoring
│       ├── analyst.py               # Weekly orchestration (`nhl-analyst`) & shared pipeline helpers
│       ├── cli.py                   # CLI entry point (`nhl-analyst`) & shared CLI flags
│       ├── monthly.py               # Monthly deep-dive, weekly claim audit, & steering (`nhl-monthly-analyst`)
│       └── monthly_cli.py           # CLI entry point (`nhl-monthly-analyst`)
├── tests/
│   ├── test_agent.py                # Unit tests for StarterAgent, retry/fallback, and starter tools
│   ├── test_nhl_analyst.py          # Offline tests for scraper, analytics, RR allocation, & mock LLM runs
│   └── test_suggestions.py          # Tests for suggestion box extraction, ranking, & alt_model backtesting
├── .env.example
└── pyproject.toml
```

### Dependencies with the Rest of the Repo
- **No Python imports from `nhl_betting`:** `nhl_analyst` parses `bets.csv` independently (`load_analyst_bet_rows`) and has its own team division lookup (`TEAM_META` — flagged for future consolidation).
- **Reads & writes `packages/nhl-betting/data/`:**
  - Reads `bets.csv` and optionally reuses cached HTML from `data/cache/`.
  - Reads `data/analyst/feedback.json` and reads/writes `data/analyst/suggestions.json`.
  - Writes `NHL_ANALYST_REPORT_*` / `NHL_MONTHLY_REPORT_*` (`.md`, `.html`, `.json`) to `data/analyst/`.
- **Consumed by `packages/nhl-betting` (`nhl-wix-sync`):** Both `weekly-nhl-analyst.yml` and `monthly-nhl-analyst.yml` pass the generated `.html` report to `nhl-wix-sync` in `packages/nhl-betting` for Wix Ricos conversion and CMS upload.

## Setup & Usage

1. Copy `.env.example` to `.env` (in this folder or workspace root) and set `GEMINI_API_KEY` (and optional `GEMINI_FALLBACK_MODEL`).
2. Install dependencies (`pip install -e ".[dev]"`).
3. Run the interactive starter agent:
   ```bash
   my-agent
   ```
4. Run the weekly or monthly NHL Analyst:
   ```bash
   nhl-analyst
   nhl-analyst --no-llm --no-scrape       # Deterministic tables from cached data only

   nhl-monthly-analyst
   nhl-monthly-analyst --no-llm --no-scrape
   ```

## Automated Workflows & Suggestion Box
- **Weekly (`weekly-nhl-analyst.yml`)**: Runs Mondays at 09:00 `America/New_York`, refreshes outcomes via `nhl-review`, runs `nhl-analyst`, publishes HTML to Wix `insights`, and commits updated reports/CSV.
- **Monthly (`monthly-nhl-analyst.yml`)**: Runs on the 1st of each month at 10:00 `America/New_York`, audits the last ~35 days of weekly reports claim-by-claim, proposes `alt_model` backtests, and steers the weekly agent.
- **Suggestion Box (`data/analyst/suggestions.json`)**: Weekly (up to 3 strong items, no `alt_model`) and Monthly (up to 8 items, `1.5x` weight) append structured proposals ranked by `priority_score` (halved when `sample_size < 50`). Set `status` to `accepted` / `implemented` / `rejected` / `superseded` with a `resolution` note when acting on an entry.

## Development

- Run tests: `pytest -v`
- Lint code: `ruff check .`
- Format code: `ruff format .`
