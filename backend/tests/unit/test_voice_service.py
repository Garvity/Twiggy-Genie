"""Unit tests for in-memory STT/TTS voice service and auth-protected chat voice routes."""

from __future__ import annotations

import base64
import io
import wave
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import AppError
from app.main import app
from app.services.voice_service import (
    detect_language_hint,
    has_devanagari,
    normalize_text_for_speech,
    pcm16_to_wav_bytes,
    synthesize_speech,
    transcribe_audio,
    validate_audio_upload,
)


def _make_cfg(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "_env_file": None,
        "DATABASE_URL": "postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        "DATABASE_URL_DIRECT": "",
        "JWT_SECRET": "test-secret",
        "GROQ_API_KEY": "groq-key",
        "GEMINI_API_KEY": "gemini-key",
        "GEMINI_MODEL": "gemini/gemini-3.5-flash-lite",
        "VOICE_STT_PROVIDER_ORDER": "groq,gemini",
        "VOICE_MAX_AUDIO_BYTES": 1024 * 1024,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[call-arg]


def test_validate_audio_upload_accepts_supported_and_strips_codecs() -> None:
    cfg = _make_cfg()
    filename, mime = validate_audio_upload(
        b"\x00" * 512,
        content_type="audio/webm;codecs=opus",
        filename="clip.webm",
        cfg=cfg,
    )
    assert filename == "voice.webm"
    assert mime == "audio/webm"


def test_validate_audio_upload_rejects_empty_large_and_unsupported() -> None:
    cfg = _make_cfg(VOICE_MAX_AUDIO_BYTES=100)

    with pytest.raises(AppError) as empty_err:
        validate_audio_upload(b"", content_type="audio/webm", filename="a.webm", cfg=cfg)
    assert empty_err.value.code == "EMPTY_AUDIO"
    assert empty_err.value.status_code == 400

    with pytest.raises(AppError) as large_err:
        validate_audio_upload(b"x" * 101, content_type="audio/webm", filename="a.webm", cfg=cfg)
    assert large_err.value.code == "AUDIO_TOO_LARGE"
    assert large_err.value.status_code == 413

    with pytest.raises(AppError) as type_err:
        validate_audio_upload(b"x" * 10, content_type="text/plain", filename="a.txt", cfg=cfg)
    assert type_err.value.code == "UNSUPPORTED_AUDIO_TYPE"
    assert type_err.value.status_code == 415


def test_language_helpers_and_speech_normalization() -> None:
    assert has_devanagari("मुझे कुछ मसाला डोसा चाहिए") is True
    assert has_devanagari("Mujhe kuch masala dosa chahiye") is False
    assert detect_language_hint("Show spicy paneer under 300") == "en"
    assert detect_language_hint("Mujhe kuch kam mirch khana hai") == "hinglish"
    assert detect_language_hint("Can you suggest kuch accha for dinner?") == "mixed"

    spoken = normalize_text_for_speech(
        "Here are **2 × Masala Dosa** for ₹1,250 arriving in 30m! See [menu](https://example.com)."
    )
    assert "**" not in spoken
    assert "https://example.com" not in spoken
    assert "2 Masala Dosa" in spoken
    assert "1250 rupees" in spoken
    assert "30 minutes" in spoken


def test_pcm16_to_wav_bytes_produces_valid_wav() -> None:
    pcm = b"\x00\x00" * 480
    wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=24000)
    assert wav_bytes[:4] == b"RIFF"
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 24000
        assert wf.getnframes() == 480


async def test_transcribe_audio_uses_groq_when_roman_script() -> None:
    seen_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert "audio/transcriptions" in str(request.url)
        return httpx.Response(200, json={"text": "Do masala dosa add kar do"})

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        result = await transcribe_audio(
            b"\x1a\x45\xdf\xa3" + b"\x00" * 200,
            content_type="audio/webm;codecs=opus",
            filename="mic.webm",
            cfg=_make_cfg(),
            http_client=client,
        )

    assert result.text == "Do masala dosa add kar do"
    assert result.provider == "groq"
    assert result.language_hint == "mixed"
    assert len(seen_urls) == 1


async def test_transcribe_audio_falls_back_to_gemini_on_devanagari_or_404() -> None:
    attempts: list[str] = []

    def _devanagari_handler(request: httpx.Request) -> httpx.Response:
        if "groq.com" in str(request.url):
            attempts.append("groq")
            return httpx.Response(200, json={"text": "मुझे कुछ तीखा खाना है"})
        attempts.append("gemini")
        assert request.headers.get("x-goog-api-key") == "gemini-key"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "Mujhe kuch teekha khana hai."}]
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_devanagari_handler)) as client:
        res = await transcribe_audio(
            b"\x00" * 300,
            content_type="audio/webm",
            filename="mic.webm",
            cfg=_make_cfg(),
            http_client=client,
        )
    assert attempts == ["groq", "gemini"]
    assert res.provider == "gemini"
    assert res.text == "Mujhe kuch teekha khana hai."
    assert res.language_hint == "hinglish"

    attempts.clear()

    def _groq_404_handler(request: httpx.Request) -> httpx.Response:
        if "groq.com" in str(request.url):
            attempts.append("groq")
            return httpx.Response(404, json={"error": {"message": "model_not_found"}})
        attempts.append("gemini")
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "300 ke andar spicy kuch suggest karo"}]
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_groq_404_handler)) as client:
        res2 = await transcribe_audio(
            b"\x00" * 300,
            content_type="audio/mp4",
            filename="mic.mp4",
            cfg=_make_cfg(),
            http_client=client,
        )
    assert attempts == ["groq", "gemini"]
    assert res2.provider == "gemini"
    assert res2.language_hint == "mixed"


async def test_transcribe_audio_raises_503_when_all_providers_fail_or_missing() -> None:
    with pytest.raises(AppError) as missing_err:
        await transcribe_audio(
            b"\x00" * 300,
            content_type="audio/webm",
            filename="mic.webm",
            cfg=_make_cfg(GROQ_API_KEY="", GEMINI_API_KEY=""),
        )
    assert missing_err.value.code == "STT_UNAVAILABLE"
    assert missing_err.value.status_code == 503

    def _fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_fail_handler)) as client:
        with pytest.raises(AppError) as fail_err:
            await transcribe_audio(
                b"\x00" * 300,
                content_type="audio/webm",
                filename="mic.webm",
                cfg=_make_cfg(),
                http_client=client,
            )
    assert fail_err.value.code == "STT_UNAVAILABLE"
    assert fail_err.value.status_code == 503


async def test_synthesize_speech_browser_default_and_gemini_wav() -> None:
    with pytest.raises(AppError) as disabled_err:
        await synthesize_speech("Hello Garv!", cfg=_make_cfg(VOICE_TTS_PROVIDER="browser"))
    assert disabled_err.value.code == "TTS_BROWSER_ONLY"
    assert disabled_err.value.status_code == 503

    pcm_b64 = base64.b64encode(b"\x00\x00" * 240).decode("ascii")

    def _tts_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "gemini-key"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "audio/L16;codec=pcm;rate=24000",
                                        "data": pcm_b64,
                                    }
                                }
                            ]
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_tts_handler)) as client:
        audio_bytes, media_type = await synthesize_speech(
            "Bilkul! 2 × Masala Dosa ₹240 ke andar hai.",
            language_hint="hinglish",
            cfg=_make_cfg(VOICE_TTS_PROVIDER="gemini"),
            http_client=client,
        )
    assert media_type == "audio/wav"
    assert audio_bytes[:4] == b"RIFF"


def test_voice_endpoints_require_auth() -> None:
    client = TestClient(app)
    res_stt = client.post(
        "/api/chat/transcribe",
        files={"file": ("mic.webm", b"\x00" * 100, "audio/webm")},
    )
    assert res_stt.status_code == 401

    res_tts = client.post("/api/chat/tts", json={"text": "Hello"})
    assert res_tts.status_code == 401
