# My First AI Agent

A starter Python 3.11+ AI agent built on the `google-genai` Interactions API (`gemini-4-hydrogen`).

## Structure

```text
packages/agent/
├── src/my_agent/
│   ├── __init__.py
│   ├── agent.py     # Stateful Gemini Interactions API agent
│   ├── cli.py       # Interactive CLI entry point (`my-agent`)
│   └── tools.py     # Example arithmetic & UTC time tools
├── tests/
│   └── test_agent.py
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

## Development

- Run tests: `pytest -v`
- Lint code: `ruff check .`
- Format code: `ruff format .`
