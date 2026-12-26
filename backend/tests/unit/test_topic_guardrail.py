"""Unit tests for the pure off-topic guardrail."""

from __future__ import annotations

import pytest

from app.guardrails import (
    HINGLISH_OFF_TOPIC_REFUSAL,
    OFF_TOPIC_REFUSAL,
    detect_response_language,
    get_off_topic_refusal,
    is_off_topic_request,
    looks_like_hinglish,
)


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
        "mujhe python script likh do",
        "ek essay likh do climate change par",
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
        "Mujhe kuch spicy khana hai.",
        "300 ke andar kuch accha suggest karo.",
        "Do masala dosa add kar do.",
        "Kuch kam mirch wala recommend karo.",
        "Mera favourite restaurant yahi hai.",
        "Can you suggest kuch accha for dinner?",
    ],
)
def test_allows_food_ordering_requests(prompt: str) -> None:
    assert is_off_topic_request(prompt) is False


def test_hinglish_detection_and_off_topic_refusal_language() -> None:
    assert looks_like_hinglish("Mujhe kuch spicy khana hai.") is True
    assert looks_like_hinglish("Can you suggest kuch accha for dinner?") is True
    assert looks_like_hinglish("Do masala dosa add kar do.") is True
    assert looks_like_hinglish("Something spicy under 300 please") is False
    # English homographs ("do", "the", "main") must never trigger Hinglish mode.
    assert looks_like_hinglish("Do the main dishes have peanuts?") is False
    assert looks_like_hinglish("Do you have a main course under 300?") is False
    # Explicit response-language requests override sentence phrasing.
    assert detect_response_language("English mein batao, mera cart kya hai?") == "en"
    assert detect_response_language("Reply in Hinglish, what is in my cart?") == "hinglish"
    assert detect_response_language("Tell me in English please, kya spicy hai?") == "en"
    assert detect_response_language("Please respond in Hindi, show my cart") == "hinglish"
    assert detect_response_language("Do the main dishes have peanuts?") == "en"
    assert get_off_topic_refusal("mujhe python script likh do") == HINGLISH_OFF_TOPIC_REFUSAL
    assert get_off_topic_refusal("write a python script") == OFF_TOPIC_REFUSAL
    assert get_off_topic_refusal("English mein batao write a python script") == OFF_TOPIC_REFUSAL
