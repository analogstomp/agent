# NHL Betting Workflow: Architecture, Philosophy & Usage

This document explains the folder structure, design philosophy behind every stage, and operational instructions for the daily NHL betting workflow.

---

## 1. Folder Structure

```text
packages/nhl-betting/
├── .github/workflows/daily-nhl-betting.yml  # (at repo root) targets packages/nhl-betting
├── data/
│   ├── bets.csv                         # Running worksheet (all bets + Win/Loss outcomes)
│   ├── cache/
│   │   └── YYYY-MM-DD/                  # Cached pregame & postgame HTML (prevents re-scraping)
│   ├── reports/
│   │   └── NHL_REPORT_YYYY_MM_DD.txt    # Daily plain-text report archive
│   ├── state/
│   │   └── run_history.json             # Daily execution lock (blocks >1 scrape per day)
│   ├── site/
│   │   ├── index.html                   # Latest daily report for GitHub Pages
│   │   └── reports/                     # Date-stamped HTML report archive
├── docs/
│   └── WORKFLOW.md                      # This architecture & usage guide
├── scripts/
│   ├── review_previous_bets.py          # Script 2 wrapper: grades prior-day pending bets
│   └── run_daily_scrape.py              # Script 1 wrapper: scrapes today, logs CSV, publishes
├── src/nhl_betting/
│   ├── __init__.py
│   ├── templates/
│   │   └── daily-report.html            # Ticket-style template for daily published HTML
│   ├── constants.py                     # Teams, thresholds, Covers URLs, headers, timezone
│   ├── daily.py                         # Script 1 orchestration & single-run guard
│   ├── html_report.py                   # Ticket-style HTML renderer for GitHub Pages
│   ├── notes.py                         # Report formatter, Apple Notes, & SMTP email publisher
│   ├── review.py                        # Script 2 CLI orchestration
│   ├── reviewer.py                      # Completed-game HTML parser & W/L evaluator
│   ├── scraper.py                       # Matchup scraper & per-section tie/over counter
│   ├── storage.py                       # Atomic CSV I/O, deduplication, run_history lock
│   ├── totals.py                        # Over/under line & linescore goal total parser
│   ├── ricos.py                         # Pure HTML→Wix Ricos Rich Content AST converter
│   └── wix_cms.py                       # Weekly/monthly Wix Insights CMS publisher
├── tests/
│   └── test_nhl_betting.py              # Offline unit tests using HTML fixtures
├── .env.example
├── .gitignore
├── pyproject.toml                       # Dependencies & console scripts (nhl-daily, nhl-review, nhl-wix-sync)
└── README.md
```

---

## 2. Philosophy of Each Workflow Step

### Step 1 — Review Previous Day Bets First (`review_previous_bets.py` / `nhl-review`)
- **Why run before today's scrape?** Closing yesterday's open bets before generating today's card keeps the worksheet accurate every morning and lets today's Apple Note include a **Previous Day Results** summary at the top.
- **Direct game-page lookup (no blind re-crawling):** Each row in `data/bets.csv` stores the `game_url` captured during the morning scrape. The reviewer only visits URLs for rows where `win_loss == "PENDING"` and `date < today`.
- **URL deduplication & caching:** If a game triggered both a `tie` bet and an `over` bet, its URL is fetched **once** per review run. Once a game is `FINAL`, its postgame HTML is cached in `data/cache/YYYY-MM-DD/<id>_postgame.html` so subsequent runs never re-fetch it.
- **Outcome rules (`reviewer.py` + `totals.py`):**
  - `tie`: Marks `WIN` if the game went to `OT` or `SO` (checked across `.matchup-DateTime .matchup-time`, `Livescore Details` period columns, and `Scoring Summary`), otherwise `LOSS`.
  - `over`: Uses the stored `line` (backfilled from the postgame page when missing) and `extract_total_goals` (regulation + OT, excluding shootout goals) when available, falling back to Covers' `O/U (Margin)` summary cell (`WIN` / `LOSS` / `PUSH`).
  - Non-final/postponed games remain `PENDING`.

### Step 2 — Ethical Single-Run Guard (`storage.py` & `daily.py`)
- **One scrape per day:** `data/state/run_history.json` records `"daily_scrape_status": "completed"` keyed by `YYYY-MM-DD` (in `America/New_York`). If `nhl-daily` is invoked again on the same date, it exits cleanly without making any HTTP requests.
- **Rate limiting & HTML caching:** `scraper.py` reuses a single `requests.Session()`, waits `2.0` seconds between individual matchup page requests, sends realistic HTTP headers, and stores snapshots under `data/cache/YYYY-MM-DD/` rather than dumping `.html` files into the project root.
- **Offline recovery (`--from-cache`):** If you ever adjust formatting or want to re-generate a report for a date that was already scraped, passing `--from-cache` reads solely from `data/cache/YYYY-MM-DD/` and raises an error rather than touching the network.

### Step 3 — Matchup Analysis & Bet Qualification (`scraper.py`)
- **30-game sample split per matchup:** Each matchup page aggregates 10 Head-to-Head games (`Hockey-h2h-section`), 10 Home games (`home-team-section`), and 10 Away games (`away-team-section`).
- **No future-game reporting:** Matchup pages are checked for their scheduled date before analysis. Games scheduled after the requested workflow date are excluded from reports and the worksheet; matchups without a readable schedule date are skipped rather than risk tracking a future game.
- **Accurate home/away parsing:** Covers renders `h2.founder-heading` as `AWAY vs HOME Records` (including 2- and 4-letter codes like `TB` and `UTAH`). `parse_matchup_html` uses regex (`^([A-Z]+)\s+vs\s+([A-Z]+)\b`) rather than fixed string slicing so home/away teams are never swapped or truncated.
- **Bet thresholds:**
  - `tie` (`combo`): `tot_ties >= 8`
  - `tie` (`combo+single`): `tot_ties >= 11`
  - `over` (`over`): `tot_overs >= 18`
- **Type-dependent "last ten" columns:** Each qualifying bet creates its own row in `data/bets.csv`. When `bet_type == "tie"`, `home_last_ten`, `away_last_ten`, and `h2h_last_ten` record tie counts; when `bet_type == "over"`, those columns record over counts.

### Step 4 — Running Worksheet (`data/bets.csv`)
- **Schema:**
  - `date` (`YYYY-MM-DD`)
  - `home_team`, `away_team`
  - `home_last_ten`, `away_last_ten`, `h2h_last_ten`
  - `bet_type` (`tie` or `over`)
  - `line` (e.g., `o6.5` for `over` rows; empty for `tie` rows)
  - `win_loss` (`PENDING` initially; updated to `WIN`, `LOSS`, or `PUSH` by Script 2)
  - `bet_tier` (`combo`, `combo+single`, `over`)
  - `game_url` (used by Script 2 to review completed results)
  - `result_detail` (human-readable outcome note, e.g., `FINAL OT | 5.5o (1.5)`)
- **Safety:** Writes go to a temporary file in `data/` and atomically replace `data/bets.csv` via `os.replace`, preventing partial/corrupted files. Rows are deduplicated by `(date, home_team, away_team, bet_type)`.

### Step 5 — Report Archive, Email Publishing & Apple Notes (`notes.py`)
- **Daily report & cleanup:** Saves plain-text output to `data/reports/NHL_REPORT_YYYY_MM_DD.txt` and automatically deletes any prior `NHL_REPORT_*.txt` files once the new report is written.
- **Formatted HTML:** Renders `src/nhl_betting/templates/daily-report.html` with the scraped matchups and saves the latest page at `data/site/index.html` plus a dated copy in `data/site/reports/`.
- **Email publishing (`--send-email` / `NHL_EMAIL_ENABLED=true`):** Sends a multipart (`text/plain` + `text/html`) email via SMTP (`STARTTLS` on port `587` by default, or `SMTP_SSL` when `SMTP_PORT=465` / `SMTP_USE_SSL=true`) using `SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_FROM`, and `EMAIL_TO`.
- **Apple Notes (`*NHL DAILY REPORT*`, macOS only):** Maintained in clean HTML when running locally without `--skip-note`. Cloud/Linux runs pass `--skip-note`.

### Step 6 — Cloud Execution via GitHub Actions (`.github/workflows/daily-nhl-betting.yml`)
- **Schedule (1:00 AM `America/Winnipeg`):** Runs daily on UTC cron `0 6,7 * * *` with a DST guard (`TZ=America/Winnipeg date +%H`) so execution begins at 1:00 AM during both CDT (`06:00 UTC`) and CST (`07:00 UTC`), while `data/state/run_history.json` blocks duplicate scrapes on the same date (`America/New_York`).
- **State persistence:** Verifies `data/site/index.html` was generated, then commits and pushes updated `data/bets.csv`, `data/state/run_history.json`, `data/reports/`, and generated HTML under `data/site/`.
- **HTML hosting:** The daily workflow uploads `data/site/` and deploys it to GitHub Pages after a successful run on `main`. Enable Pages with the GitHub Actions source in repository settings if it is not already enabled.
- **Required GitHub Repository Secrets:**
  - `SMTP_HOST`, `SMTP_PORT` (optional, default `587`), `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_TO`, and optionally `EMAIL_FROM` / `SMTP_USE_SSL`.

### Step 7 — Weekly LLM Report Wix CMS Publishing (`wix_cms.py` / `nhl-wix-sync`)
- The weekly analyst workflow saves a dated HTML report, converts its headings, paragraphs, lists, links, and tables into Wix Ricos Rich Content nodes, uploads `data/analyst/NHL_ANALYST_HERO_IMAGE.jpeg` to Wix Media Manager, and upserts one dated item into the `insights` collection. Default field IDs are `publishDate`, `title`, `richContent`, and `heroImage`; the Wix repeater's report body must be connected to `richContent`. Set `WIX_INSIGHTS_COLLECTION` and the `WIX_INSIGHTS_*_FIELD` variables to match the collection's actual IDs. The uploaded Wix media URL is cached in `data/wix/insights_hero_image_url.txt` to avoid duplicate media uploads.
- **Two ways to publish to Wix:**
  1. **Wix Data REST API v2:** Set GitHub Secrets `WIX_API_KEY` and `WIX_SITE_ID` (and optional collection variables) to upload the hero image via Wix Media Manager and upsert the weekly Insights item via `https://www.wixapis.com/wix-data/v2`.
  2. **Custom Wix CMS Command:** Set `WIX_INSIGHTS_CMS_COMMAND` for the weekly report. It receives `WIX_PAYLOAD_PATH`, `WIX_REPORT_DATE`, Insights collection/field IDs in its environment, and the payload JSON on `stdin`; `insightItem.richContent` contains the converted Wix-compatible Ricos document.
- The weekly GitHub Action runs `nhl-wix-sync --strict` and retains the JSON payload for retry if the CMS item cannot be published. Daily reports are published as formatted HTML, not Wix CMS records.
- The manually triggered **Republish / Refresh Wix** workflow republishes an existing weekly report to Wix and independently redeploys the existing daily HTML from `main` to Pages, without rerunning analysis or scraping. Provide the weekly report date when starting it. It does not regenerate the daily HTML or apply template changes.
- To publish an already-generated weekly HTML report locally without running analysis again:
  ```bash
  .venv/bin/nhl-wix-sync \
    --data-dir packages/nhl-betting/data \
    --weekly-report-html packages/nhl-betting/data/analyst/NHL_ANALYST_REPORT_2026_12_24.html \
    --date 2026-12-24 --strict
  ```

---

## 3. Usage Instructions

### Daily Manual Execution
Activate the virtual environment and run the two steps in order:

```bash
source .venv/bin/activate

# 1. Grade yesterday's (or older) pending bets
.venv/bin/python scripts/review_previous_bets.py

# 2. Run today's scrape, update data/bets.csv, and update Apple Notes
.venv/bin/python scripts/run_daily_scrape.py
```

Or use the installed console entry points:

```bash
.venv/bin/nhl-review
.venv/bin/nhl-daily
```

### Helpful Flags
- **Re-generate today's report/note from cached HTML only (zero network traffic):**
  ```bash
  .venv/bin/nhl-daily --from-cache
  ```
- **Dry-run without modifying Apple Notes:**
  ```bash
  .venv/bin/nhl-daily --skip-note
  ```
- **Cloud / email / Wix CMS mode:**
  ```bash
  .venv/bin/nhl-daily --skip-note --send-email
  .venv/bin/nhl-wix-sync \
    --weekly-report-html data/analyst/NHL_ANALYST_REPORT_2026_12_24.html \
    --date 2026-12-24 --strict
  ```
- **Inspect or override target date:**
  ```bash
  .venv/bin/nhl-review --before-date 2026-12-15
  .venv/bin/nhl-daily --date 2026-12-14
  ```

### Running Tests & Linting
All tests run offline against HTML fixtures and never hit `covers.com`:

```bash
.venv/bin/ruff check .
.venv/bin/pytest -v
```
