"""Chat endpoint request and feedback schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ChatRequest(BaseModel):
    """Either send a user `message` or resume a pending approval with `approve`."""

    thread_id: str | None = Field(default=None, min_length=1, max_length=128)
    message: str | None = Field(default=None, max_length=4000)
    request_id: str | None = Field(default=None, min_length=1, max_length=128)
    approve: bool | None = None
    ack_high_value: bool | None = None
    pending_action: Literal["place_order", "clear_cart", "cancel_order"] | None = None
    action_id: str | None = Field(default=None, min_length=1, max_length=1024)

    @model_validator(mode="after")
    def _validate_message_or_approve(self) -> ChatRequest:
        has_message = bool(self.message and self.message.strip())
        if not has_message and self.approve is None:
            raise ValueError("Provide either 'message' or 'approve'.")
        if self.approve is not None and not self.thread_id:
            raise ValueError("'thread_id' is required when approving or rejecting an action.")
        if self.approve is not None:
            if not self.pending_action:
                raise ValueError(
                    "'pending_action' is required when approving or declining an action."
                )
            if not self.action_id:
                raise ValueError(
                    "'action_id' is required when approving or declining an action."
                )
        return self


class SuggestionMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1500)


class ChatSuggestionsRequest(BaseModel):
    """Generate 2-4 contextual follow-up chips for the latest assistant reply."""

    messages: list[SuggestionMessage] = Field(default_factory=list, max_length=12)
    has_cart_items: bool = False
    restaurant_name: str | None = Field(default=None, max_length=120)
    response_language: Literal["en", "hinglish"] | None = None


class ChatSuggestionsOut(BaseModel):
    suggestions: list[str]
    source: Literal["ai", "fallback"]


class ChatFeedbackRequest(BaseModel):
    """Thumbs up (+1) or thumbs down (-1) feedback on an assistant reply."""

    thread_id: str = Field(min_length=1, max_length=128)
    message_id: str = Field(min_length=1, max_length=64)
    rating: Literal[-1, 1]
    reason: str | None = Field(default=None, max_length=1000)


class ChatFeedbackOut(BaseModel):
    id: int
    thread_id: str
    message_id: str
    rating: Literal[-1, 1]
    reason: str | None = None


VoiceLanguageHint = Literal["en", "hinglish", "mixed"]


class TranscribeResponse(BaseModel):
    """In-memory speech-to-text result; audio is never persisted."""

    text: str
    provider: str
    language_hint: VoiceLanguageHint


class TtsRequest(BaseModel):
    """Optional server-side neural TTS synthesis request."""

    text: str = Field(min_length=1, max_length=2500)
    language_hint: VoiceLanguageHint | None = None


class WeatherContextOut(BaseModel):
    """Non-secret weather snapshot derived from the user's saved delivery address."""

    temp_c: float
    feelslike_c: float
    condition_text: str
    precip_mm: float = 0.0
    humidity: int = 0
    category: Literal["rainy", "hot", "cold", "humid", "pleasant"]
    location_name: str
    food_hint: str


class ChatContextOut(BaseModel):
    """Current local meal period and optional weather context for Genie Chat."""

    local_time: str
    timezone: str
    meal_period: Literal["breakfast", "lunch", "evening_snacks", "dinner", "late_night"]
    meal_label: str
    meal_hint: str
    weather: WeatherContextOut | None = None
    weather_reason: Literal["no_saved_address", "not_configured", "unavailable"] | None = None
