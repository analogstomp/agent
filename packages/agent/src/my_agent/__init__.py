"""Starter AI agent package (`packages/agent`).

Big-picture role:
    Provides `StarterAgent` and `AgentConfig` on top of the Google GenAI Interactions API.
    Used directly by `my_agent.cli` (interactive REPL) and by `my_agent.nhl_analyst`
    (weekly/monthly betting strategy audits). Completely decoupled from `nhl_betting`.
"""

from my_agent.agent import AgentConfig, StarterAgent

__all__ = ["AgentConfig", "StarterAgent"]
