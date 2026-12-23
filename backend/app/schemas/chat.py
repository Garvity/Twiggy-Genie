"""Chat endpoint request schema."""

from __future__ import annotations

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
