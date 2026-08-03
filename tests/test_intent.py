"""Intent classification contract tests (mocked LLM)."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fmcg_agent.nodes.intent import intent_gate  # noqa: E402


def test_greeting_intent():
    with patch("fmcg_agent.nodes.intent.chat_json", return_value={"intent": "greeting"}):
        out = intent_gate({"normalized_query": "Hi!", "resolved_entities": {}})
    assert out["intent"] == "greeting"


def test_oos_intent():
    with patch(
        "fmcg_agent.nodes.intent.chat_json",
        return_value={"intent": "out_of_scope"},
    ):
        out = intent_gate({"normalized_query": "write a poem", "resolved_entities": {}})
    assert out["intent"] == "out_of_scope"


def test_clarify_intent():
    with patch(
        "fmcg_agent.nodes.intent.chat_json",
        return_value={
            "intent": "needs_clarification",
            "clarification_question": "Which KPI?",
        },
    ):
        out = intent_gate({"normalized_query": "how is performance?", "resolved_entities": {}})
    assert out["intent"] == "needs_clarification"
    assert out["clarification_question"]
