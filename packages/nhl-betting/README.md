# NHL Daily Betting Workflow

An automated, ethically rate-limited NHL matchup scraper, bet reviewer, email publisher, and Wix CMS bridge.

See [docs/WORKFLOW.md](docs/WORKFLOW.md) for the complete architecture, CSV schema, GitHub Actions schedule, SMTP email publishing, and Wix CMS provisioning.

## Quick Manual Run

Run from `packages/nhl-betting/` so `data/` paths resolve locally:

```bash
../../.venv/bin/nhl-review
../../.venv/bin/nhl-daily
```

Cloud / headless run (skips Apple Notes, sends email, and stages Wix CMS payload):

```bash
../../.venv/bin/nhl-review
../../.venv/bin/nhl-daily --skip-note --send-email --publish-wix
```

## Development

- Run tests: `../../.venv/bin/pytest -v`
- Lint code: `../../.venv/bin/ruff check .`
- Format code: `../../.venv/bin/ruff format .`
