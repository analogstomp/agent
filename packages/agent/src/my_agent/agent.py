"""Core agent wrapper around the Google GenAI Interactions API."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
import time
import random
from google.genai._interactions_errors import InternalServerError

from dotenv import load_dotenv
from google import genai

from my_agent.tools import AVAILABLE_TOOLS, TOOL_DECLARATIONS

DEFAULT_MODEL = "gemini-4-hydrogen"
DEFAULT_SYSTEM_INSTRUCTION = (
    "You are a helpful, concise AI assistant. "
    "Use the available tools whenever an exact calculation or current UTC time is needed."
)


@dataclass(slots=True)
class AgentConfig:
    """Configuration for StarterAgent."""

    model: str = field(default_factory=lambda: (os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_MODEL)
    fallback_model: str | None = field(default_factory=lambda: (os.getenv("GEMINI_FALLBACK_MODEL") or "").strip() or None)
    system_instruction: str = DEFAULT_SYSTEM_INSTRUCTION
    tool_declarations: Sequence[dict[str, Any]] = field(
        default_factory=lambda: list(TOOL_DECLARATIONS)
    )
    available_tools: Mapping[str, Callable[..., Any]] = field(
        default_factory=lambda: dict(AVAILABLE_TOOLS)
    )
    max_tool_rounds: int = 8
    max_retries: int = 3
    base_backoff_s: float = 2.0

    def __post_init__(self) -> None:
        if not self.model or not self.model.strip():
            self.model = DEFAULT_MODEL


class StarterAgent:
    """Stateful multi-turn tool-using agent backed by the Gemini Interactions API."""

    def __init__(
        self,
        config: AgentConfig | None = None,
        client: genai.Client | None = None,
    ) -> None:
        load_dotenv()
        self.config = config or AgentConfig()
        self.client = client if client is not None else self._create_client()
        self._previous_interaction_id: str | None = None

    @staticmethod
    def _create_client() -> genai.Client:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key or api_key == "your_api_key_here":
            raise RuntimeError(
                "GEMINI_API_KEY is not configured. Copy .env.example to .env and add your key."
            )
        return genai.Client(api_key=api_key)

    def _execute_tool(self, name: str, arguments: dict[str, Any] | None) -> str:
        tool_fn = self.config.available_tools.get(name)
        if tool_fn is None:
            return json.dumps({"error": f"Unknown tool: {name}"})
        result = tool_fn(**(arguments or {}))
        return result if isinstance(result, str) else json.dumps(result)
        
    def _create_interaction_with_retry(self, create_kwargs: dict[str, Any]) -> Any:
        models = [self.config.model]
        fallback = getattr(self.config, "fallback_model", None)
        if fallback and fallback.strip() and fallback.strip() != self.config.model:
            models.append(fallback.strip())

        max_retries = int(getattr(self.config, "max_retries", 3))
        base_backoff = float(getattr(self.config, "base_backoff_s", 2.0))
        last_exc: Exception | None = None

        for model_name in models:
            attempt_kwargs = {**create_kwargs, "model": model_name}
            for attempt in range(max_retries):
                try:
                    return self.client.interactions.create(**attempt_kwargs)
                except InternalServerError as exc:
                    last_exc = exc
                    is_transient = getattr(exc, "code", None) in (429, 503) or "503" in str(exc)
                    if not is_transient or attempt == max_retries - 1:
                        break
                    delay = min(base_backoff * (2**attempt), 30.0) + random.uniform(0.0, 1.0)
                    time.sleep(delay)

        assert last_exc is not None
        raise last_exc
    
    def ask(self, prompt: str) -> str:
        """Send a user message to the agent, handle tool calls, and return the final text."""
        next_input: Any = prompt
        previous_id = self._previous_interaction_id

        for _ in range(self.config.max_tool_rounds):
            create_kwargs: dict[str, Any] = {
                "model": self.config.model,
                "input": next_input,
                "system_instruction": self.config.system_instruction,
                "tools": list(self.config.tool_declarations),
            }
            if previous_id is not None:
                create_kwargs["previous_interaction_id"] = previous_id

            interaction = self._create_interaction_with_retry(create_kwargs)
            #interaction = self.client.interactions.create(**create_kwargs)
            previous_id = interaction.id

            function_results: list[dict[str, Any]] = []
            for step in getattr(interaction, "steps", None) or []:
                if getattr(step, "type", None) == "function_call":
                    tool_output = self._execute_tool(step.name, getattr(step, "arguments", None))
                    function_results.append(
                        {
                            "type": "function_result",
                            "name": step.name,
                            "call_id": step.id,
                            "result": [{"type": "text", "text": tool_output}],
                        }
                    )

            if not function_results:
                self._previous_interaction_id = interaction.id
                return interaction.output_text or ""

            next_input = function_results

        raise RuntimeError(f"Exceeded max_tool_rounds ({self.config.max_tool_rounds}).")
