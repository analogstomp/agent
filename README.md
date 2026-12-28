# Kosty Covers — NHL Betting & Agentic Analysis Monorepo

This repository houses two decoupled Python 3.11+ packages that share a file-based data contract under `packages/nhl-betting/data/`:

| Package | Path | Role in the System | README |
| --- | --- | --- | --- |
| `nhl-daily-betting` | [packages/nhl-betting/](packages/nhl-betting/) | Deterministic daily scraper, outcome grader, emailer, GitHub Pages HTML generator, and Wix Insights publisher | [packages/nhl-betting/README.md](packages/nhl-betting/README.md) |
| `my-first-agent` | [packages/agent/](packages/agent/) | Gemini Interactions API wrapper (`StarterAgent`) plus weekly & monthly `nhl_analyst` strategy-audit agents | [packages/agent/README.md](packages/agent/README.md) |

## Big-Picture Architecture

```text
                       [Daily: daily-nhl-betting.yml]
                                     │
         ┌───────────────────────────┴───────────────────────────┐
         ▼                                                       ▼
   nhl-review (covers.com)                                nhl-daily (covers.com)
   grades PENDING rows                                    scrapes today's 30-game
   in bets.csv                                            tie/over counts & lines
         │                                                       │
         └───────────────────────────┬───────────────────────────┘
                                     ▼
          packages/nhl-betting/data/bets.csv  (Shared Ledger)
          ├──► SMTP Email + Apple Notes (macOS) + data/reports/
          └──► GitHub Pages (data/site/index.html)
                                     │
         ┌───────────────────────────┴───────────────────────────┐
         ▼                                                       ▼
[Weekly: weekly-nhl-analyst.yml]                 [Monthly: monthly-nhl-analyst.yml]
nhl-review → nhl-analyst                         nhl-review → nhl-monthly-analyst
(7d/overall telemetry, RR sizing,                (30d deep dive, audits weekly claims,
 Challenger rules, matchup context)              proposes alt_models & steering rules)
         │                                                       │
         ├──────────────► data/analyst/suggestions.json ◄────────┘
         │                (read/endorsed by both analysts; steered by feedback.json)
         ▼
nhl-wix-sync (Wix Media Manager + HTML→Ricos AST → Wix Data v2 `insights` CMS)
         ▲
         └── [Manual retry: publish-existing-weekly-report-to-wix.yml]
```

## Package Boundaries & Shared Contracts

There are **zero Python imports** between `my_agent` (`packages/agent`) and `nhl_betting` (`packages/nhl-betting`). Each package can be installed and tested independently. Coordination happens strictly through versioned files in `packages/nhl-betting/data/`:

- **`data/bets.csv`**: Written by `nhl-daily` and `nhl-review`; read by `nhl-analyst` and `nhl-monthly-analyst`.
- **`data/cache/YYYY-MM-DD/`**: Pregame/postgame HTML cached by `nhl-betting` and opportunistically reused by `nhl_analyst.scraper` to minimize network requests.
- **`data/analyst/`**: Holds weekly/monthly `.md`, `.html`, and `.json` outputs, `feedback.json` (human steering), and `suggestions.json` (shared proposal backlog).
- **`data/site/`**: Holds the daily GitHub Pages HTML (`index.html` and `reports/`).
- **`data/wix/`**: Holds staged Wix CMS JSON payloads and the cached `insights_hero_image_url.txt`.

## Repository Layout

```text
.
├── .github/workflows/
│   ├── _nhl-analyst-base.yml                    # Reusable weekly/monthly analyst + Wix job
│   ├── daily-nhl-betting.yml                    # Daily 01:00 America/Winnipeg scrape, email, & Pages deploy
│   ├── weekly-nhl-analyst.yml                   # Monday 09:00 ET audit + Wix Insights publish
│   ├── monthly-nhl-analyst.yml                  # 1st-of-month 10:00 ET deep dive + weekly audit
│   └── publish-existing-weekly-report-to-wix.yml # Manual Wix republish (weekly/monthly) + Pages redeploy
├── .vscode/                                     # Shared workspace interpreter, debugger, & Ruff settings
├── packages/
│   ├── agent/                                   # `my_agent` + `my_agent.nhl_analyst`
│   └── nhl-betting/                             # `nhl_betting` + runtime `data/`
├── .env.example
├── .gitignore
└── pyproject.toml                               # Workspace-wide Ruff & Pytest config
```

## Quick Commands (Workspace Root)

```bash
# Activate local virtual environment
source .venv/bin/activate

# Lint, format-check, and run tests across both packages
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -v

# Run starter agent CLI
.venv/bin/my-agent

# Run daily NHL workflow manually (from packages/nhl-betting so data/ resolves)
cd packages/nhl-betting && ../../.venv/bin/nhl-review && ../../.venv/bin/nhl-daily

# Run weekly / monthly analyst from repo root
.venv/bin/nhl-analyst
.venv/bin/nhl-monthly-analyst
```

## Remaining Refactor Backlog (Low Priority)

Major structural, runtime, and workflow refactors have been completed (`agent.py` `httpx`/`httpx2` compatibility, non-destructive `totals.py`, `ricos.py` extraction, `nhl_analyst` `rendering.py`/`emailer.py` split, `data/site/` separation, reusable `_nhl-analyst-base.yml`, and `weekly-nhl-analyst.yml` LLM schedule fix). Two intentional cross-package boundary duplicates remain:
- **Shared team metadata**: `TEAM_META` in [analytics.py](packages/agent/src/my_agent/nhl_analyst/analytics.py) mirrors `TEAMS` in [constants.py](packages/nhl-betting/src/nhl_betting/constants.py) so each package installs independently.
- **Shared SMTP helper**: [notes.py](packages/nhl-betting/src/nhl_betting/notes.py) and [emailer.py](packages/agent/src/my_agent/nhl_analyst/emailer.py) each implement lightweight stdlib `smtplib` delivery to keep the packages decoupled.
