"""Example tools and Interactions API tool declarations for `StarterAgent`.

Big-picture role:
    Supplies the default lightweight tools (`get_current_time`, `calculate`) used by
    the interactive `my-agent` REPL. The NHL analyst agents swap these out for domain-
    specific tools in `my_agent.nhl_analyst.tools`.

Dependencies:
    - Imported by `my_agent.agent` as default `AgentConfig` values.
    - Tested by `packages/agent/tests/test_agent.py`.
"""

from __future__ import annotations

import ast
import operator
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

_BINARY_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def get_current_time() -> str:
    """Return the current UTC date and time in ISO-8601 format."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def _eval_math_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_math_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPS:
        left = _eval_math_node(node.left)
        right = _eval_math_node(node.right)
        return float(_BINARY_OPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return float(_UNARY_OPS[type(node.op)](_eval_math_node(node.operand)))
    raise ValueError("Unsupported mathematical expression.")


def calculate(expression: str) -> str:
    """Safely evaluate a basic arithmetic expression (e.g., '(12 + 8) / 4')."""
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        result = _eval_math_node(tree)
        if result.is_integer():
            return str(int(result))
        return str(result)
    except ZeroDivisionError:
        return "Error: Division by zero."
    except (SyntaxError, ValueError, TypeError) as exc:
        return f"Error: {exc}"


TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "get_current_time",
        "description": "Return the current UTC date and time in ISO-8601 format.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "type": "function",
        "name": "calculate",
        "description": "Safely evaluate a basic arithmetic expression (e.g., '(12 + 8) / 4').",
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Arithmetic expression using +, -, *, /, %, and **.",
                },
            },
            "required": ["expression"],
        },
    },
]

AVAILABLE_TOOLS: dict[str, Callable[..., Any]] = {
    "get_current_time": get_current_time,
    "calculate": calculate,
}
