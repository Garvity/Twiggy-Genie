"""In-memory speech-to-text (STT) and optional text-to-speech (TTS) service.

Reuses existing GROQ_API_KEY and GEMINI_API_KEY credentials with ordered failover.
Supports English, Indian English accents, and Roman-script Hinglish code-switching.
Never persists raw audio bytes to disk, database, or Redis.
"""

from __future__ import annotations

import base64
import io
import logging
import mimetypes
import re
import time
import wave
from pathlib import Path
from typing import Any

import httpx

from app.core.config import Settings, settings
from app.core.errors import AppError
from app.core.telemetry import record_external_call_metric, start_span
from app.guardrails import looks_like_hinglish
from app.schemas.chat import TranscribeResponse, VoiceLanguageHint

logger = logging.getLogger(__name__)

_GROQ_TRANSCRIPTION_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_ENGLISH_CUES_RE = re.compile(
    r"\b("
    r"can|could|would|please|show|find|suggest|recommend|order|add|remove|clear|"
    r"preview|track|cancel|something|spicy|mild|under|within|near|nearby|with|"
    r"without|options|restaurant|restaurants|dinner|lunch|breakfast|cart|favorite|"
    r"favourite|want|like|minutes|from|the|for|my|me|what|is|in|make|it|two"
    r")\b",
    re.IGNORECASE,
)

# Concise prompt (<224 tokens) steering Whisper toward Roman-script Hinglish & Indian food terms.
_STT_WHISPER_PROMPT = (
    "Indian English and Roman-script Hinglish food ordering for Twiggy Genie. "
    "Write Hindi words strictly in Roman/Latin script, never Devanagari. "
    "Common terms: masala dosa, paneer tikka, biryani, idli, naan, roti, paratha, "
    "dal, chaat, samosa, mirch, teekha, kam spice, jyada, andar, ke, kar do, add, "
    "remove, preview, order, cancel, haan, nahi, mera favourite restaurant, rupees."
)

_STT_GEMINI_INSTRUCTION = (
    "Transcribe this audio clip verbatim for an Indian food-ordering assistant (Twiggy Genie). "
    "Rules:\n"
    "1. Preserve English words in English and Hindi words strictly in natural Roman-script "
    "Hinglish (Latin letters only — NEVER output Devanagari script).\n"
    "2. Do NOT translate Hinglish into English and do NOT rewrite or summarize.\n"
    "3. Preserve numbers, quantities, prices (e.g. 300, ₹300, 2), dish names, and restaurant "
    "names accurately (e.g. masala dosa, paneer tikka, Urban Point 115).\n"
    "4. Return ONLY the plain transcript text with no quotes, labels, or commentary. "
    "If there is only silence or unintelligible noise, return an empty string."
)

_ALLOWED_EXTENSIONS = {
    ".webm",
    ".mp4",
    ".m4a",
    ".mp3",
    ".wav",
    ".ogg",
    ".flac",
    ".mpeg",
    ".mpga",
}

_EXTENSION_TO_MIME = {
    ".webm": "audio/webm",
    ".mp4": "audio/mp4",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".mpeg": "audio/mpeg",
    ".mpga": "audio/mpeg",
}

_MIME_ALIASES = {
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/x-m4a": "audio/mp4",
    "audio/mp4a-latm": "audio/mp4",
    "audio/mp3": "audio/mpeg",
    "audio/x-flac": "audio/flac",
    "video/webm": "audio/webm",
    "video/mp4": "audio/mp4",
    "application/ogg": "audio/ogg",
}


def has_devanagari(text: str) -> bool:
    """Return True if text contains any Devanagari script characters."""
    return bool(_DEVANAGARI_RE.search(text))


def detect_language_hint(text: str) -> VoiceLanguageHint:
    """Classify text lightly as 'en', 'hinglish', or 'mixed'."""
    cleaned = text.strip()
    if not cleaned:
        return "en"
    hinglish = looks_like_hinglish(cleaned)
    if not hinglish:
        return "en"
    has_english = bool(_ENGLISH_CUES_RE.search(cleaned))
    if has_english:
        return "mixed"
    return "hinglish"


def _strip_provider_prefix(model: str, prefix: str) -> str:
    cleaned = model.strip()
    full_prefix = f"{prefix}/"
    return cleaned[len(full_prefix) :] if cleaned.startswith(full_prefix) else cleaned


def normalize_audio_mime(content_type: str | None, filename: str | None) -> str:
    """Validate and normalize uploaded audio MIME type without trusting codecs suffix."""
    base_mime = (content_type or "").split(";", 1)[0].strip().lower()
    base_mime = _MIME_ALIASES.get(base_mime, base_mime)

    ext = Path(filename or "").suffix.lower()
    if base_mime and base_mime.startswith("audio/"):
        if base_mime == "audio/octet-stream" and ext in _EXTENSION_TO_MIME:
            return _EXTENSION_TO_MIME[ext]
        return base_mime

    if ext in _EXTENSION_TO_MIME:
        return _EXTENSION_TO_MIME[ext]

    guessed, _ = mimetypes.guess_type(filename or "")
    if guessed and guessed.startswith("audio/"):
        return _MIME_ALIASES.get(guessed, guessed)

    raise AppError(
        "UNSUPPORTED_AUDIO_TYPE",
        "Unsupported audio format. Please record or upload WebM, MP4, M4A, MP3, WAV, OGG, or FLAC.",
        status_code=415,
    )


def validate_audio_upload(
    audio_bytes: bytes,
    *,
    content_type: str | None,
    filename: str | None,
    cfg: Settings = settings,
) -> tuple[str, str]:
    """Validate audio payload size and format in memory; return (safe_filename, mime_type)."""
    if not audio_bytes:
        raise AppError(
            "EMPTY_AUDIO",
            "No audio data was received. Please try recording again.",
            status_code=400,
        )
    if len(audio_bytes) > cfg.voice_max_audio_bytes:
        max_mb = max(1, cfg.voice_max_audio_bytes // (1024 * 1024))
        raise AppError(
            "AUDIO_TOO_LARGE",
            f"Audio clip is too large. Please keep recordings under {max_mb} MB.",
            status_code=413,
        )

    mime_type = normalize_audio_mime(content_type, filename)
    ext = Path(filename or "").suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        ext_for_mime = {v: k for k, v in _EXTENSION_TO_MIME.items()}.get(mime_type, ".webm")
        ext = ext_for_mime
    return f"voice{ext}", mime_type


def normalize_text_for_speech(text: str) -> str:
    """Strip markdown and expand prices/units so TTS speaks food replies naturally."""
    cleaned = text.strip()
    if not cleaned:
        return ""
    # Drop fenced code blocks & inline backticks.
    cleaned = re.sub(r"```[\s\S]*?```", " ", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    # Unwrap markdown links [label](url) -> label.
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    # Expand INR amounts (₹1,250 -> 1250 rupees, ₹300 -> 300 rupees).
    cleaned = re.sub(
        r"₹\s*(\d+(?:,\d+)*(?:\.\d+)?)",
        lambda m: f"{m.group(1).replace(',', '')} rupees",
        cleaned,
    )
    # Expand quantity multiplication markers (2 × Masala Dosa -> 2 Masala Dosa).
    cleaned = re.sub(r"\b(\d+)\s*[×xX]\s+(?=[A-Za-z])", r"\1 ", cleaned)
    # Expand common compact ETA/time units (30m -> 30 minutes).
    cleaned = re.sub(r"\b(\d+)\s*m\b", r"\1 minutes", cleaned)
    # Strip markdown headings, bold/italic markers, table pipes, and bullet prefixes.
    cleaned = re.sub(r"^\s*#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*•]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[*_~>|]", " ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\n+", ". ", cleaned)
    cleaned = re.sub(r"\.\s*\.", ".", cleaned)
    return cleaned.strip()


def pcm16_to_wav_bytes(pcm_bytes: bytes, *, sample_rate: int = 24000, channels: int = 1) -> bytes:
    """Wrap raw 16-bit little-endian PCM bytes into a playable WAV container in memory."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)
    return buf.getvalue()


def _parse_sample_rate(mime_type: str, default: int = 24000) -> int:
    match = re.search(r"rate=(\d+)", mime_type)
    if match:
        try:
            rate = int(match.group(1))
            if 8000 <= rate <= 48000:
                return rate
        except ValueError:
            pass
    return default


def _ordered_stt_providers(cfg: Settings) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for raw in cfg.voice_stt_provider_order.split(","):
        name = raw.strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        if name == "groq" and cfg.groq_api_key.strip():
            ordered.append("groq")
        elif name == "gemini" and cfg.gemini_api_key.strip():
            ordered.append("gemini")
    return ordered


async def _transcribe_with_groq(
    audio_bytes: bytes,
    safe_filename: str,
    mime_type: str,
    *,
    cfg: Settings,
    http_client: httpx.AsyncClient,
) -> str:
    headers = {"Authorization": f"Bearer {cfg.groq_api_key.strip()}"}
    data = {
        "model": cfg.voice_stt_groq_model.strip(),
        "prompt": _STT_WHISPER_PROMPT,
        "response_format": "json",
        "temperature": "0",
    }
    files = {"file": (safe_filename, audio_bytes, mime_type)}
    resp = await http_client.post(
        _GROQ_TRANSCRIPTION_URL,
        headers=headers,
        data=data,
        files=files,
        timeout=cfg.voice_timeout_seconds,
    )
    resp.raise_for_status()
    payload = resp.json()
    text = str(payload.get("text") or "").strip() if isinstance(payload, dict) else ""
    return text


async def _transcribe_with_gemini(
    audio_bytes: bytes,
    mime_type: str,
    *,
    cfg: Settings,
    http_client: httpx.AsyncClient,
) -> str:
    raw_model = cfg.voice_stt_gemini_model.strip() or cfg.gemini_model.strip()
    model = _strip_provider_prefix(raw_model, "gemini")
    url = f"{_GEMINI_API_BASE}/{model}:generateContent"
    headers = {
        "x-goog-api-key": cfg.gemini_api_key.strip(),
        "Content-Type": "application/json",
    }
    body: dict[str, Any] = {
        "contents": [
            {
                "parts": [
                    {"text": _STT_GEMINI_INSTRUCTION},
                    {
                        "inlineData": {
                            "mimeType": mime_type,
                            "data": base64.b64encode(audio_bytes).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 512},
    }
    resp = await http_client.post(
        url,
        headers=headers,
        json=body,
        timeout=cfg.voice_timeout_seconds,
    )
    resp.raise_for_status()
    payload = resp.json()
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(candidates, list) or not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    texts = [str(p.get("text") or "") for p in parts if isinstance(p, dict)]
    return "".join(texts).strip()


async def transcribe_audio(
    audio_bytes: bytes,
    *,
    content_type: str | None,
    filename: str | None,
    cfg: Settings = settings,
    http_client: httpx.AsyncClient | None = None,
) -> TranscribeResponse:
    """Transcribe English or Hinglish speech into Roman-script text without storing audio."""
    safe_filename, mime_type = validate_audio_upload(
        audio_bytes,
        content_type=content_type,
        filename=filename,
        cfg=cfg,
    )
    providers = _ordered_stt_providers(cfg)
    if not providers:
        raise AppError(
            "STT_UNAVAILABLE",
            "Voice transcription is not configured right now. Please type your message instead.",
            status_code=503,
        )

    async def _run_with_client(client: httpx.AsyncClient) -> TranscribeResponse:
        devanagari_fallback: tuple[str, str] | None = None
        last_error: Exception | None = None

        for attempt, provider in enumerate(providers, start=1):
            started = time.perf_counter()
            with start_span(
                f"external.stt.{provider}",
                service=provider,
                operation="stt",
                **{"stt.attempt": attempt, "stt.audio_bytes": len(audio_bytes)},
            ) as span:
                try:
                    if provider == "groq":
                        text = await _transcribe_with_groq(
                            audio_bytes,
                            safe_filename,
                            mime_type,
                            cfg=cfg,
                            http_client=client,
                        )
                    else:
                        text = await _transcribe_with_gemini(
                            audio_bytes,
                            mime_type,
                            cfg=cfg,
                            http_client=client,
                        )

                    duration_ms = (time.perf_counter() - started) * 1000.0
                    record_external_call_metric(
                        service=provider,
                        operation="stt",
                        status="ok" if text else "empty",
                        duration_ms=duration_ms,
                    )

                    if not text:
                        # Empty speech from a provider: stop only if no better provider remains.
                        if provider == providers[-1] and devanagari_fallback is None:
                            return TranscribeResponse(
                                text="",
                                provider=provider,
                                language_hint="en",
                            )
                        continue

                    if has_devanagari(text):
                        span.set_attribute("stt.devanagari_retry", True)
                        logger.info(
                            "STT provider=%s returned Devanagari script; trying next provider.",
                            provider,
                        )
                        if devanagari_fallback is None:
                            devanagari_fallback = (provider, text)
                        continue

                    hint = detect_language_hint(text)
                    span.set_attribute("stt.language_hint", hint)
                    return TranscribeResponse(
                        text=text,
                        provider=provider,
                        language_hint=hint,
                    )
                except Exception as exc:
                    last_error = exc
                    duration_ms = (time.perf_counter() - started) * 1000.0
                    span.set_attribute("error.type", type(exc).__name__)
                    record_external_call_metric(
                        service=provider,
                        operation="stt",
                        status="error",
                        duration_ms=duration_ms,
                    )
                    logger.warning(
                        "STT provider=%s failed (%s); trying next provider.",
                        provider,
                        type(exc).__name__,
                    )

        if devanagari_fallback is not None:
            provider, text = devanagari_fallback
            # Avoid silently sending unexpected Devanagari when a Latin fallback wasn't available.
            if _LATIN_WORD_RE.search(text):
                return TranscribeResponse(
                    text=text,
                    provider=provider,
                    language_hint="mixed",
                )
            raise AppError(
                "STT_SCRIPT_UNSUPPORTED",
                "Could not transcribe into English or Roman-script Hinglish. Please try again.",
                status_code=502,
            )

        if last_error is not None:
            raise AppError(
                "STT_UNAVAILABLE",
                "Could not transcribe your audio right now. Please try again or type your message.",
                status_code=503,
            ) from last_error

        return TranscribeResponse(text="", provider=providers[0], language_hint="en")

    if http_client is not None:
        return await _run_with_client(http_client)

    async with httpx.AsyncClient() as owned_client:
        return await _run_with_client(owned_client)


async def synthesize_speech(
    text: str,
    *,
    language_hint: VoiceLanguageHint | None = None,
    cfg: Settings = settings,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[bytes, str]:
    """Synthesize speech via Gemini TTS when enabled; otherwise instruct client to use browser."""
    provider = cfg.voice_tts_provider.strip().lower()
    if provider != "gemini":
        raise AppError(
            "TTS_BROWSER_ONLY",
            "Server TTS is disabled; use browser speech synthesis.",
            status_code=503,
        )
    if not cfg.gemini_api_key.strip():
        raise AppError(
            "TTS_UNAVAILABLE",
            "Server TTS is not configured.",
            status_code=503,
        )

    spoken_text = normalize_text_for_speech(text)
    if not spoken_text:
        raise AppError(
            "EMPTY_TEXT",
            "There is no speakable text in this message.",
            status_code=400,
        )

    style_hint = (
        "Read the following reply naturally in a warm Indian English voice suitable for "
        "Roman-script Hinglish and Indian food names."
        if language_hint in ("hinglish", "mixed") or looks_like_hinglish(spoken_text)
        else "Read the following reply naturally in a clear, friendly Indian English voice."
    )
    model = _strip_provider_prefix(cfg.voice_tts_gemini_model, "gemini")
    url = f"{_GEMINI_API_BASE}/{model}:generateContent"
    headers = {
        "x-goog-api-key": cfg.gemini_api_key.strip(),
        "Content-Type": "application/json",
    }
    body: dict[str, Any] = {
        "contents": [{"parts": [{"text": f"{style_hint}\n\n{spoken_text}"}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": cfg.voice_tts_gemini_voice.strip() or "Kore",
                    }
                }
            },
        },
    }

    async def _call(client: httpx.AsyncClient) -> tuple[bytes, str]:
        resp = await client.post(
            url,
            headers=headers,
            json=body,
            timeout=cfg.voice_timeout_seconds,
        )
        resp.raise_for_status()
        payload = resp.json()
        candidates = payload.get("candidates") if isinstance(payload, dict) else None
        if not isinstance(candidates, list) or not candidates:
            raise ValueError("No TTS candidates returned.")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        for part in parts:
            inline = part.get("inlineData") if isinstance(part, dict) else None
            if not isinstance(inline, dict) or not inline.get("data"):
                continue
            raw_audio = base64.b64decode(str(inline["data"]))
            mime = str(inline.get("mimeType") or "audio/L16;codec=pcm;rate=24000")
            if "wav" in mime.lower():
                return raw_audio, "audio/wav"
            if "mpeg" in mime.lower() or "mp3" in mime.lower():
                return raw_audio, "audio/mpeg"
            rate = _parse_sample_rate(mime, default=24000)
            return pcm16_to_wav_bytes(raw_audio, sample_rate=rate), "audio/wav"
        raise ValueError("No inline audio returned by TTS provider.")

    started = time.perf_counter()
    with start_span(
        "external.tts.gemini",
        service="gemini",
        operation="tts",
        **{"tts.text_chars": len(spoken_text)},
    ) as span:
        try:
            if http_client is not None:
                result = await _call(http_client)
            else:
                async with httpx.AsyncClient() as owned_client:
                    result = await _call(owned_client)
            record_external_call_metric(
                service="gemini",
                operation="tts",
                status="ok",
                duration_ms=(time.perf_counter() - started) * 1000.0,
            )
            return result
        except AppError:
            raise
        except Exception as exc:
            span.set_attribute("error.type", type(exc).__name__)
            record_external_call_metric(
                service="gemini",
                operation="tts",
                status="error",
                duration_ms=(time.perf_counter() - started) * 1000.0,
            )
            logger.warning("Gemini TTS failed (%s).", type(exc).__name__)
            raise AppError(
                "TTS_UNAVAILABLE",
                "Speech synthesis is temporarily unavailable.",
                status_code=503,
            ) from exc
