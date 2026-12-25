"""Unit tests for the starter agent and its tools."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

import my_agent.agent as agent_module
from my_agent.agent import AgentConfig, StarterAgent
from my_agent.tools import calculate, get_current_time


class _FakeInteractions:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        response = self._responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


class _FakeClient:
    def __init__(self, responses: list[SimpleNamespace]) -> None:
        self.interactions = _FakeInteractions(responses)


def test_get_current_time_returns_iso_utc() -> None:
    timestamp = get_current_time()
    parsed = datetime.fromisoformat(timestamp)
    assert parsed.tzinfo is not None


def test_calculate_arithmetic() -> None:
    assert calculate("(12 + 8) / 4") == "5"
    assert calculate("2.5 * 3") == "7.5"
    assert calculate("10 / 0") == "Error: Division by zero."
    assert calculate("__import__('os')") == "Error: Unsupported mathematical expression."


def test_starter_agent_executes_tool_calls_and_chains_interactions() -> None:
    responses = [
        SimpleNamespace(
            id="int-1",
            steps=[
                SimpleNamespace(
                    type="function_call",
                    id="call-1",
                    name="calculate",
                    arguments={"expression": "(12 + 8) / 4"},
                )
            ],
            output_text=None,
        ),
        SimpleNamespace(
            id="int-2",
            steps=[],
            output_text="The answer is 5.",
        ),
        SimpleNamespace(
            id="int-3",
            steps=[],
            output_text="Remembered context!",
        ),
    ]
    fake_client = _FakeClient(responses)
    config = AgentConfig(model="gemini-4-hydrogen")
    agent = StarterAgent(config=config, client=fake_client)  # type: ignore[arg-type]

    first_reply = agent.ask("What is (12 + 8) / 4?")
    second_reply = agent.ask("Thanks!")

    assert first_reply == "The answer is 5."
    assert second_reply == "Remembered context!"

    first_call, tool_result_call, follow_up_call = fake_client.interactions.calls
    assert first_call["model"] == "gemini-4-hydrogen"
    assert first_call["input"] == "What is (12 + 8) / 4?"
    assert "previous_interaction_id" not in first_call

    assert tool_result_call["previous_interaction_id"] == "int-1"
    assert tool_result_call["input"] == [
        {
            "type": "function_result",
            "name": "calculate",
            "call_id": "call-1",
            "result": [{"type": "text", "text": "5"}],
        }
    ]
    assert follow_up_call["previous_interaction_id"] == "int-2"
    assert follow_up_call["input"] == "Thanks!"


def test_starter_agent_requires_api_key(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("my_agent.agent.load_dotenv", lambda: False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is not configured"):
        StarterAgent()


def test_starter_agent_falls_back_after_primary_retryable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class RetryableError(Exception):
        code = 503

    monkeypatch.setattr(agent_module, "RETRYABLE_EXCEPTIONS", (RetryableError,))

    fake_client = _FakeClient(
        [
            RetryableError("primary unavailable"),
            SimpleNamespace(id="int-fallback", steps=[], output_text="Fallback answer."),
        ]
    )
    config = AgentConfig(
        model="gemini-primary",
        fallback_model="gemini-fallback",
        max_retries=1,
    )
    agent = StarterAgent(config=config, client=fake_client)  # type: ignore[arg-type]

    assert agent.ask("Use the fallback") == "Fallback answer."
    assert [call["model"] for call in fake_client.interactions.calls] == [
        "gemini-primary",
        "gemini-fallback",
    ]
