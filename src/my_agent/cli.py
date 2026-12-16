"""Interactive CLI entry point for StarterAgent."""

from __future__ import annotations

import sys

from my_agent.agent import StarterAgent


def main() -> int:
    """Run an interactive terminal chat loop with the starter agent."""
    try:
        agent = StarterAgent()
    except RuntimeError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    print(f"StarterAgent ready (model: {agent.config.model}). Type 'exit' or 'quit' to stop.")
    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            return 0

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye!")
            return 0

        reply = agent.ask(user_input)
        print(f"\nAgent: {reply}")


if __name__ == "__main__":
    raise SystemExit(main())
