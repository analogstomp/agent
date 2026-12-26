"""Core agent wrapper around the Google GenAI Interactions API."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
import time
import random
import httpx
    
from google.genai import types

from dotenv import load_dotenv
from google import genai

from my_agent.tools import AVAILABLE_TOOLS, TOOL_DECLARATIONS

try:
    from google.genai._interactions_errors import (
        APIConnectionError as InteractionsConnectionError,
        APITimeoutError as InteractionsTimeoutError,
        InternalServerError,
        RateLimitError as InteractionsRateLimitError,
    )
except ImportError:  # pragma: no cover
    InternalServerError = Exception  # type: ignore[assignment,misc]
    InteractionsConnectionError = Exception  # type: ignore[assignment,misc]
    InteractionsTimeoutError = Exception  # type: ignore[assignment,misc]
    InteractionsRateLimitError = Exception  # type: ignore[assignment,misc]
    
DEFAULT_MODEL = "gemini-4-hydrogen"
DEFAULT_SYSTEM_INSTRUCTION = (
    "You are a helpful, concise AI assistant. "
    "Use the available tools whenever an exact calculation or current UTC time is needed."
)

RETRYABLE_EXCEPTIONS: tuple[type[BaseException], ...] = tuple(
    dict.fromkeys(
        cls
        for cls in (
            InternalServerError,
            InteractionsRateLimitError,
            InteractionsConnectionError,
            InteractionsTimeoutError,
            httpx.TimeoutException,
            httpx.TransportError,
            TimeoutError,
            ConnectionResetError,
        )
        if cls is not Exception
    )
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
    max_retries: int = 1
    base_backoff_s: float = 1.0
    max_backoff_s: float = 8.0
    retry_budget_s: float = 30.0  # wall-clock cap per model / interaction call
    request_timeout_ms: int = 30_000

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
        self.client = client if client is not None else self._create_client(self.config)
        self._previous_interaction_id: str | None = None

    @classmethod
    def _create_client(cls, config: AgentConfig | None = None) -> genai.Client:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key or api_key == "your_api_key_here":
            raise RuntimeError(
                "GEMINI_API_KEY is not configured. Copy .env.example to .env and add your key."
            )
        timeout_ms = int(getattr(config, "request_timeout_ms", 120_000))
        http_options = types.HttpOptions(timeout=timeout_ms)
        return genai.Client(api_key=api_key, http_options=http_options)

    
    def _execute_tool(self, name: str, arguments: dict[str, Any] | None) -> str:
        tool_fn = self.config.available_tools.get(name)
        if tool_fn is None:
            return json.dumps({"error": f"Unknown tool: {name}"})
        try:
            result = tool_fn(**(arguments or {}))
        except (TypeError, ValueError, KeyError) as exc:
            # Let the model correct bad arguments instead of aborting the run.
            return json.dumps({"error": f"{type(exc).__name__}: {exc}"})
        return result if isinstance(result, str) else json.dumps(result)
        
    def _create_interaction_with_retry(self, create_kwargs: dict[str, Any],*,round_num: int = 1, max_rounds: int = 1 )-> Any:
        models = [self.config.model]
        fallback = (getattr(self.config, "fallback_model", None) or "").strip()
        if fallback and fallback != self.config.model:
            models.append(fallback)

        max_retries = max(1, int(getattr(self.config, "max_retries", 2)))
        base_backoff = max(0.1, float(getattr(self.config, "base_backoff_s", 1.0)))
        max_backoff = max(base_backoff, float(getattr(self.config, "max_backoff_s", 8.0)))
        budget_s = max(1.0, float(getattr(self.config, "retry_budget_s", 120.0)))

        last_exc: Exception | None = None

        for model_name in models:
            model_t0 = time.monotonic()
            deadline = model_t0 + budget_s
            attempt_kwargs = {**create_kwargs, "model": model_name}
            for attempt in range(max_retries):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    print(
                        f"[retry] wall-clock budget ({budget_s:.0f}s) exhausted before calling {model_name}",
                        flush=True,
                    )
                    break
                call_t0 = time.monotonic()
                try:
                    print(
                        f"[retry] round={round_num}/{max_rounds} calling interactions.create "
                        f"model={model_name} attempt={attempt + 1}/{max_retries} "
                        f"elapsed={call_t0 - model_t0:.1f}s",
                        flush=True,
                    )
                    interaction = self.client.interactions.create(**attempt_kwargs)
                    print(
                        f"[retry] round={round_num}/{max_rounds} completed interactions.create "
                        f"model={model_name} call_elapsed={time.monotonic() - call_t0:.1f}s",
                        flush=True,
                    )
                    return interaction
                except RETRYABLE_EXCEPTIONS as exc:
                    call_elapsed = time.monotonic() - call_t0
                    last_exc = exc
                    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                    is_transport_or_timeout = isinstance(
                        exc,
                        (
                            InteractionsTimeoutError,
                            InteractionsConnectionError,
                            httpx.TimeoutException,
                            httpx.TransportError,
                            TimeoutError,
                            ConnectionResetError,
                        ),
                    )
                    is_retryable_status = status in (408, 429, 500, 502, 503, 504) or any(
                        code in str(exc) for code in ("429", "500", "502", "503", "504")
                    )
                    if not (is_transport_or_timeout or is_retryable_status) or attempt == max_retries - 1:
                        print(
                            f"[retry] round={round_num}/{max_rounds} giving up on model={model_name} "
                            f"attempt={attempt + 1}/{max_retries} type={type(exc).__name__} "
                            f"status={status} call_elapsed={call_elapsed:.1f}s",
                            flush=True,
                        )
                        break


                    raw_delay = min(base_backoff * (2**attempt), max_backoff) + random.uniform(0.0, 0.5)
                    remaining_after_call = deadline - time.monotonic()
                    if remaining_after_call <= 0.5:
                        break

                    delay = min(raw_delay, remaining_after_call)
                    print(
                        f"[retry] model={model_name} attempt={attempt + 1}/{max_retries} got {status}; "
                        f"sleeping {delay:.1f}s (remaining budget {remaining_after_call:.1f}s)",
                        flush=True,
                    )
                    time.sleep(delay)

            if model_name != models[-1]:
                next_model = models[models.index(model_name) + 1]
                print(f"[retry] falling back from {model_name} to {next_model}", flush=True)

        if last_exc is not None:
            raise last_exc
        raise RuntimeError("Interaction retry loop exited without an exception or response.")
    
    def ask(self, prompt: str) -> str:
        """Send a user message to the agent, handle tool calls, and return the final text."""
        next_input: Any = prompt
        previous_id = self._previous_interaction_id

        for round_idx in range(self.config.max_tool_rounds):
            round_num = round_idx + 1
            
            create_kwargs: dict[str, Any] = {
                "model": self.config.model,
                "input": next_input,
                "system_instruction": self.config.system_instruction,
                "tools": list(self.config.tool_declarations),
            }
            if previous_id is not None:
                create_kwargs["previous_interaction_id"] = previous_id

            interaction = self._create_interaction_with_retry(create_kwargs,round_num=round_num,max_rounds=self.config.max_tool_rounds)
            #interaction = self.client.interactions.create(**create_kwargs)
            previous_id = interaction.id

            function_results: list[dict[str, Any]] = []
            for step in getattr(interaction, "steps", None) or []:
                if getattr(step, "type", None) == "function_call":
                    tool_t0 = time.monotonic()
                    print(f"[tool] round={round_num}/{self.config.max_tool_rounds} start name={step.name}", flush=True)
                    tool_output = self._execute_tool(step.name, getattr(step, "arguments", None))
                    print(
                        f"[tool] round={round_num}/{self.config.max_tool_rounds} end name={step.name} "
                        f"elapsed={time.monotonic() - tool_t0:.1f}s",
                        flush=True,
                    )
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
