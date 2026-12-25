"""Unit tests for the pure off-topic guardrail."""

from __future__ import annotations

import pytest

from app.guardrails import is_off_topic_request


@pytest.mark.parametrize(
    "prompt",
    [
        "provide me a python script to add 2 numbers",
        "Write a JavaScript function to reverse a string",
        "debug this SQL query for me",
        "write an essay about climate change",
        "solve this equation please",
        "give me code for fibonacci",
        "Genie, write a Python function to reverse a string",
        "Explain C++",
        "Explain Java code",
    ],
)
def test_blocks_clearly_off_topic_requests(prompt: str) -> None:
    assert is_off_topic_request(prompt) is True


@pytest.mark.parametrize(
    "prompt",
    [
        "Something spicy under ₹300 that arrives in 30 min, no peanuts, I'm vegetarian",
        "Make it two",
        "Show me Jain options nearby",
        "What's in my cart?",
        "Start over",
        "Preview my order",
        "Track my last order",
        "Add paneer tikka from Chaat Hub 1",
        "Do you have Java chip frappuccinos?",
    ],
)
def test_allows_food_ordering_requests(prompt: str) -> None:
    assert is_off_topic_request(prompt) is False
