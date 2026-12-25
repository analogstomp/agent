# NHL Daily Betting Workflow

An automated, ethically rate-limited NHL matchup scraper, bet reviewer, email publisher, and HTML report publisher.

See [docs/WORKFLOW.md](docs/WORKFLOW.md) for the complete architecture, CSV schema, GitHub Actions schedule, HTML publishing, SMTP email, and weekly Wix CMS publishing.

## Quick Manual Run

Run from `packages/nhl-betting/` so `data/` paths resolve locally:

```bash
../../.venv/bin/nhl-review
../../.venv/bin/nhl-daily
```

Cloud / headless run (skips Apple Notes and sends email):

```bash
../../.venv/bin/nhl-review
../../.venv/bin/nhl-daily --skip-note --send-email
```

Daily HTML reports render from `src/nhl_betting/templates/daily-report.html` and are saved to
`data/analyst/site/index.html` plus a date-stamped archive. The GitHub Actions
daily workflow publishes that site to GitHub Pages after the report succeeds on `main`.

## Development

- Run tests: `../../.venv/bin/pytest -v`
- Lint code: `../../.venv/bin/ruff check .`
- Format code: `../../.venv/bin/ruff format .`
