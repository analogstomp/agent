"""Core agent wrapper around the Google GenAI Interactions API.

Big-picture role:
    Shared LLM execution engine for both the interactive starter CLI (`my_agent.cli`)
    and the automated NHL strategy analysts (`nhl_analyst.analyst` / `nhl_analyst.monthly`).
    Handles multi-turn `previous_interaction_id` chaining, tool-call dispatch, bounded
    retries with exponential backoff, and primary -> fallback model failover.

Dependencies:
    - Internal: `my_agent.tools` (default `TOOL_DECLARATIONS` & `AVAILABLE_TOOLS`).
    - Callers: `my_agent.cli`, `my_agent.nhl_analyst.analyst.build_analyst_agent`,
      `my_agent.nhl_analyst.monthly.run_monthly_analysis`.
    - External: `google-genai`, `python-dotenv`, plus optional `httpx` / `httpx2`.
"""

from __future__ import annotations

import json
import logging
import os
import random
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from my_agent.tools import AVAILABLE_TOOLS, TOOL_DECLARATIONS

logger = logging.getLogger(__name__)

try:
    import httpx
except ImportError:  # pragma: no cover - google-genai 3.9+ may install httpx2 instead
    httpx = None  # type: ignore[assignment]

try:
    import httpx2
except ImportError:  # pragma: no cover
    httpx2 = None  # type: ignore[assignment]

try:
    from google.genai._interactions_errors import (
        APIConnectionError as InteractionsConnectionError,
    )
    from google.genai._interactions_errors import (
        APITimeoutError as InteractionsTimeoutError,
    )
    from google.genai._interactions_errors import (
        InternalServerError,
    )
    from google.genai._interactions_errors import (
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

_TRANSPORT_EXCEPTIONS: tuple[type[BaseException], ...] = tuple(
    dict.fromkeys(
        cls
        for cls in (
            InteractionsTimeoutError,
            InteractionsConnectionError,
            getattr(httpx, "TimeoutException", None),
            getattr(httpx, "TransportError", None),
            getattr(httpx2, "TimeoutException", None),
            getattr(httpx2, "TransportError", None),
            TimeoutError,
            ConnectionResetError,
        )
        if isinstance(cls, type) and cls is not Exception
    )
)

RETRYABLE_EXCEPTIONS: tuple[type[BaseException], ...] = tuple(
    dict.fromkeys(
        cls
        for cls in (
            InternalServerError,
            InteractionsRateLimitError,
            *_TRANSPORT_EXCEPTIONS,
        )
        if cls is not Exception
    )
)


@dataclass(slots=True)
class AgentConfig:
    """Configuration for StarterAgent."""

    model: str = field(
        default_factory=lambda: (os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_MODEL
    )
    fallback_model: str | None = field(
        default_factory=lambda: (os.getenv("GEMINI_FALLBACK_MODEL") or "").strip() or None
    )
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
    retry_budget_s: float = 30.0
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
    def _create_client(cls, config: AgentConfig) -> genai.Client:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key or api_key == "your_api_key_here":
            raise RuntimeError(
                "GEMINI_API_KEY is not configured. Copy .env.example to .env and add your key."
            )
        http_options = types.HttpOptions(timeout=int(config.request_timeout_ms))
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

    def _create_interaction_with_retry(
        self,
        create_kwargs: dict[str, Any],
        *,
        round_num: int = 1,
        max_rounds: int = 1,
    ) -> Any:
        models = [self.config.model]
        fallback = (self.config.fallback_model or "").strip()
        if fallback and fallback != self.config.model:
            models.append(fallback)

        max_retries = max(1, int(self.config.max_retries))
        base_backoff = max(0.1, float(self.config.base_backoff_s))
        max_backoff = max(base_backoff, float(self.config.max_backoff_s))
        budget_s = max(1.0, float(self.config.retry_budget_s))

        last_exc: Exception | None = None

        for model_name in models:
            model_t0 = time.monotonic()
            deadline = model_t0 + budget_s
            attempt_kwargs = {**create_kwargs, "model": model_name}
            for attempt in range(max_retries):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.warning(
                        "[retry] wall-clock budget (%.0fs) exhausted before calling %s",
                        budget_s,
                        model_name,
                    )
                    break
                call_t0 = time.monotonic()
                try:
                    logger.info(
                        "[retry] round=%d/%d calling interactions.create model=%s "
                        "attempt=%d/%d elapsed=%.1fs",
                        round_num,
                        max_rounds,
                        model_name,
                        attempt + 1,
                        max_retries,
                        call_t0 - model_t0,
                    )
                    interaction = self.client.interactions.create(**attempt_kwargs)
                    logger.info(
                        "[retry] round=%d/%d completed interactions.create model=%s "
                        "call_elapsed=%.1fs",
                        round_num,
                        max_rounds,
                        model_name,
                        time.monotonic() - call_t0,
                    )
                    return interaction
                except RETRYABLE_EXCEPTIONS as exc:
                    call_elapsed = time.monotonic() - call_t0
                    last_exc = exc
                    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                    is_transport_or_timeout = bool(_TRANSPORT_EXCEPTIONS) and isinstance(
                        exc, _TRANSPORT_EXCEPTIONS
                    )
                    is_retryable_status = status in (408, 429, 500, 502, 503, 504) or any(
                        code in str(exc) for code in ("429", "500", "502", "503", "504")
                    )
                    if (
                        not (is_transport_or_timeout or is_retryable_status)
                        or attempt == max_retries - 1
                    ):
                        logger.warning(
                            "[retry] round=%d/%d giving up on model=%s attempt=%d/%d "
                            "type=%s status=%s call_elapsed=%.1fs",
                            round_num,
                            max_rounds,
                            model_name,
                            attempt + 1,
                            max_retries,
                            type(exc).__name__,
                            status,
                            call_elapsed,
                        )
                        break

                    raw_delay = min(base_backoff * (2**attempt), max_backoff) + random.uniform(
                        0.0, 0.5
                    )
                    remaining_after_call = deadline - time.monotonic()
                    if remaining_after_call <= 0.5:
                        break

                    delay = min(raw_delay, remaining_after_call)
                    logger.info(
                        "[retry] model=%s attempt=%d/%d got %s; sleeping %.1fs "
                        "(remaining budget %.1fs)",
                        model_name,
                        attempt + 1,
                        max_retries,
                        status,
                        delay,
                        remaining_after_call,
                    )
                    time.sleep(delay)

            if model_name != models[-1]:
                next_model = models[models.index(model_name) + 1]
                logger.info("[retry] falling back from %s to %s", model_name, next_model)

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

            interaction = self._create_interaction_with_retry(
                create_kwargs,
                round_num=round_num,
                max_rounds=self.config.max_tool_rounds,
            )
            previous_id = interaction.id

            function_results: list[dict[str, Any]] = []
            for step in getattr(interaction, "steps", None) or []:
                if getattr(step, "type", None) == "function_call":
                    tool_t0 = time.monotonic()
                    logger.info(
                        "[tool] round=%d/%d start name=%s",
                        round_num,
                        self.config.max_tool_rounds,
                        step.name,
                    )
                    tool_output = self._execute_tool(step.name, getattr(step, "arguments", None))
                    logger.info(
                        "[tool] round=%d/%d end name=%s elapsed=%.1fs",
                        round_num,
                        self.config.max_tool_rounds,
                        step.name,
                        time.monotonic() - tool_t0,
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
