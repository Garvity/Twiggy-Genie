"""Lazy Firebase Admin SDK initialization and ID token verification."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import firebase_admin
from firebase_admin import auth, credentials

from app.core.config import settings
from app.core.errors import AppError
from app.core.telemetry import record_external_call_metric, start_span

_init_lock = threading.Lock()
_BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _load_credential() -> credentials.Base:
    """Build a Firebase credential from JSON env var, file path, or ADC."""
    raw_json = settings.firebase_service_account_json.strip()
    if raw_json:
        try:
            cert_dict = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise AppError(
                "AUTH_NOT_CONFIGURED",
                "FIREBASE_SERVICE_ACCOUNT_JSON is not valid JSON.",
                status_code=503,
            ) from exc
        return credentials.Certificate(cert_dict)

    raw_path = settings.firebase_credentials_path.strip()
    if raw_path:
        cred_path = Path(raw_path)
        if not cred_path.is_absolute():
            candidate = _BACKEND_ROOT / cred_path
            if candidate.exists():
                cred_path = candidate
        if not cred_path.exists():
            raise AppError(
                "AUTH_NOT_CONFIGURED",
                f"Firebase credentials file not found: {cred_path}",
                status_code=503,
            )
        return credentials.Certificate(str(cred_path))

    raise AppError(
        "AUTH_NOT_CONFIGURED",
        "Firebase credentials are not configured.",
        status_code=503,
    )


def get_firebase_app() -> firebase_admin.App:
    """Return the singleton Firebase Admin app, initializing it on first use."""
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass

    with _init_lock:
        try:
            return firebase_admin.get_app()
        except ValueError:
            cred = _load_credential()
            return firebase_admin.initialize_app(cred)


def verify_firebase_id_token(id_token: str) -> dict[str, Any]:
    """Verify a Firebase ID token and return its decoded claims."""
    if not id_token or not id_token.strip():
        raise AppError("UNAUTHORIZED", "Missing Firebase ID token.", status_code=401)

    app = get_firebase_app()
    started = time.perf_counter()
    with start_span("firebase.verify_id_token", service="firebase"):
        try:
            claims = auth.verify_id_token(id_token, app=app)
        except (
            auth.InvalidIdTokenError,
            auth.ExpiredIdTokenError,
            auth.RevokedIdTokenError,
            auth.UserDisabledError,
            ValueError,
        ) as exc:
            record_external_call_metric(
                service="firebase",
                operation="verify_id_token",
                status="unauthorized",
                duration_ms=(time.perf_counter() - started) * 1000.0,
            )
            raise AppError(
                "UNAUTHORIZED",
                "Invalid or expired Firebase ID token.",
                status_code=401,
            ) from exc
        except Exception as exc:
            record_external_call_metric(
                service="firebase",
                operation="verify_id_token",
                status="error",
                duration_ms=(time.perf_counter() - started) * 1000.0,
            )
            raise AppError(
                "AUTH_UNAVAILABLE",
                "Firebase token verification failed.",
                status_code=502,
            ) from exc

        record_external_call_metric(
            service="firebase",
            operation="verify_id_token",
            status="ok",
            duration_ms=(time.perf_counter() - started) * 1000.0,
        )
        return dict(claims)
