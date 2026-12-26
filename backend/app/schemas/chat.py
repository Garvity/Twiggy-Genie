"""Chat endpoint request and feedback schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ChatRequest(BaseModel):
    """Either send a user `message` or resume a pending approval with `approve`."""

    thread_id: str | None = Field(default=None, min_length=1, max_length=128)
    message: str | None = Field(default=None, max_length=4000)
    approve: bool | None = None
    ack_high_value: bool | None = None

    @model_validator(mode="after")
    def _validate_message_or_approve(self) -> ChatRequest:
        has_message = bool(self.message and self.message.strip())
        if not has_message and self.approve is None:
            raise ValueError("Provide either 'message' or 'approve'.")
        if self.approve is not None and not self.thread_id:
            raise ValueError("'thread_id' is required when approving or rejecting an order.")
        return self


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
