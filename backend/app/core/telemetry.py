"""Centralized Pydantic Logfire observability, privacy scrubbing, and metrics.

Privacy posture:
- Metadata-only by default (no LLM prompts/responses, SQL bind params, tokens, or PII).
- Safe to initialize even when Logfire credentials or network are unavailable.
- Avoids duplicate instrumentation: MCP 2.4+ emits native OpenTelemetry spans;
  SQLAlchemy is instrumented once at the engine level (not duplicated via asyncpg).
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import StatusCode
from sqlalchemy import event
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings, settings

logger = logging.getLogger(__name__)

_configured = False
_configure_lock = threading.Lock()
_sqlalchemy_listeners_attached = False
_logging_handler_attached = False
_instrumented_apps: set[int] = set()
_metrics_cache: dict[str, Any] = {}
_metrics_lock = threading.Lock()

_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "cookie",
    "set-cookie",
    "api_key",
    "apikey",
    "x-goog-api-key",
    "x-api-key",
    "jwt",
    "bearer",
    "firebase",
    "credential",
    "service_account",
    "database_url",
    "connection_string",
    "conninfo",
    "dsn",
    "phone",
    "mobile",
    "address",
    "flat_no",
    "building",
    "street",
    "landmark",
    "pincode",
    "email",
    "share_token",
    "confirmation_id",
    "db.statement.parameters",
    "query_params",
)

_CONTENT_KEY_TOKENS: tuple[str, ...] = (
    "llm.input_messages",
    "llm.output_messages",
    "llm.prompts",
    "gen_ai.prompt",
    "gen_ai.completion",
    "gen_ai.input.messages",
    "gen_ai.output.messages",
    "input.value",
    "output.value",
    "embedding.vector",
    "embeddings",
    "request_data",
    "response_data",
    "http.request.body",
    "http.response.body",
    "http.request.header",
    "http.response.header",
)

_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+")
_KEY_QUERY_RE = re.compile(r"(?i)([?&](?:key|api_key|token|access_token)=)[^&\s]+")
_DB_URI_RE = re.compile(r"(?i)(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)[^@\s]+(@)")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s\-]?)?[6-9]\d{9}(?!\d)")
_WHITESPACE_RE = re.compile(r"\s+")
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{1,128}$")

# Active pool checkout start timestamps keyed by connection id().
_checkout_starts: dict[int, float] = {}
_checkout_lock = threading.Lock()


@dataclass
class RequestTelemetry:
    """Mutable per-request database and identity stats stored in a ContextVar."""

    request_id: str = ""
    route: str = ""
    method: str = ""
    user_id: str | None = None
    token_kind: str | None = None
    db_query_count: int = 0
    db_total_ms: float = 0.0
    db_max_query_ms: float = 0.0
    db_slow_query_count: int = 0
    db_error_count: int = 0
    db_pool_checkout_ms: float = 0.0
    query_fingerprints: Counter[str] = field(default_factory=Counter)


_current_request: ContextVar[RequestTelemetry | None] = ContextVar(
    "twiggy_request_telemetry",
    default=None,
)


def get_request_telemetry() -> RequestTelemetry | None:
    """Return the active request telemetry accumulator, if inside a request."""
    return _current_request.get()


def set_request_user_context(user_id: str | uuid.UUID, *, token_kind: str | None = None) -> None:
    """Attach an opaque user UUID and token kind to the active request/span."""
    uid = str(user_id)
    req = _current_request.get()
    if req is not None:
        req.user_id = uid
        if token_kind:
            req.token_kind = token_kind
    span = trace.get_current_span()
    if span is not None and span.is_recording():
        span.set_attribute("user.id", uid)
        if token_kind:
            span.set_attribute("auth.token_kind", token_kind)


def get_current_traceparent() -> str | None:
    """Return the active W3C traceparent header value, if a valid span is recording."""
    span = trace.get_current_span()
    if span is None:
        return None
    ctx = span.get_span_context()
    if ctx is None or not ctx.is_valid:
        return None
    flags = f"{int(ctx.trace_flags):02x}"
    return f"00-{ctx.trace_id:032x}-{ctx.span_id:016x}-{flags}"


def _scrub_string(value: str) -> str:
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", value)
    cleaned = _KEY_QUERY_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _DB_URI_RE.sub(r"\1[REDACTED]\2", cleaned)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    return cleaned


def scrub_callback(match: Any) -> Any:
    """Logfire scrubbing callback enforcing metadata-only privacy and PII redaction."""
    try:
        path = getattr(match, "path", ()) or ()
        joined = ".".join(str(part).lower() for part in path)
        if any(tok in joined for tok in _SENSITIVE_KEY_TOKENS):
            return "[REDACTED]"
        if not settings.logfire_capture_content and any(
            tok in joined for tok in _CONTENT_KEY_TOKENS
        ):
            return "[REDACTED_CONTENT]"
        val = getattr(match, "value", None)
        if isinstance(val, str):
            redacted = _scrub_string(val)
            if redacted != val:
                return redacted
    except Exception:
        return "[REDACTED]"
    return None


def _transform_scrubbed_string(string_val: Any) -> str:
    raw = getattr(string_val, "value", None)
    if not isinstance(raw, str):
        return ""
    return _scrub_string(raw)


def _find_logfire_config_dir() -> Path | None:
    """Locate a non-symlink `.logfire/logfire_credentials.json` in cwd or parent dirs."""
    candidates: list[Path] = []
    cwd = Path.cwd().resolve()
    candidates.extend([cwd, *cwd.parents[:3]])
    module_root = Path(__file__).resolve().parents[3]
    if module_root not in candidates:
        candidates.append(module_root)

    for base in candidates:
        dot_dir = base / ".logfire"
        cred_file = dot_dir / "logfire_credentials.json"
        try:
            if dot_dir.is_symlink() or cred_file.is_symlink():
                continue
            if cred_file.is_file():
                return dot_dir
        except OSError:
            continue
    return None


def _parse_send_mode(raw: str) -> bool | str:
    normalized = raw.strip().lower()
    if normalized in ("true", "1", "yes"):
        return True
    if normalized in ("false", "0", "no"):
        return False
    return "if-token-present"


def _get_meter_instrument(kind: str, name: str, *, unit: str = "1", description: str = "") -> Any:
    """Lazily create and cache Logfire metric instruments."""
    with _metrics_lock:
        existing = _metrics_cache.get(name)
        if existing is not None:
            return existing
        try:
            import logfire

            inst: Any
            if kind == "counter":
                inst = logfire.metric_counter(name, unit=unit, description=description)
            elif kind == "histogram":
                inst = logfire.metric_histogram(name, unit=unit, description=description)
            elif kind == "up_down_counter":
                inst = logfire.metric_up_down_counter(name, unit=unit, description=description)
            else:
                return None
            _metrics_cache[name] = inst
            return inst
        except Exception:
            return None


def _record_metric(
    kind: str,
    name: str,
    value: int | float,
    attributes: dict[str, str | int | float | bool],
    *,
    unit: str = "1",
    description: str = "",
) -> None:
    try:
        inst = _get_meter_instrument(kind, name, unit=unit, description=description)
        if inst is None:
            return
        if kind == "histogram":
            inst.record(value, attributes)
        else:
            inst.add(value, attributes)
    except Exception:
        pass


def configure_telemetry(*, cfg: Settings = settings) -> bool:
    """Initialize Logfire once for the process. Never raises on telemetry errors."""
    global _configured, _logging_handler_attached

    if not cfg.logfire_enabled:
        return False

    with _configure_lock:
        if _configured:
            return True

        try:
            import logfire

            token = cfg.logfire_token.strip() or os.environ.get("LOGFIRE_TOKEN", "").strip() or None
            data_dir = None if token else _find_logfire_config_dir()
            send_mode = _parse_send_mode(cfg.logfire_send_to_logfire)

            # Avoid blocking startup with remote GitHub model cost fetches in offline envs.
            os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

            console_opt: Any = False if not cfg.logfire_console_enabled else None
            logfire.configure(
                service_name=cfg.logfire_service_name,
                service_version=cfg.logfire_service_version,
                environment=cfg.logfire_environment.strip() or cfg.app_env,
                token=token,
                data_dir=data_dir,
                send_to_logfire=send_mode,  # type: ignore[arg-type]
                console=console_opt,
                inspect_arguments=False,
                scrubbing=logfire.ScrubbingOptions(
                    callback=scrub_callback,
                    extra_patterns=[
                        "firebase",
                        "pincode",
                        "flat_no",
                        "conninfo",
                        "database_url",
                    ],
                ),
            )

            # Route existing stdlib logging records (warnings/exceptions) into Logfire.
            if not _logging_handler_attached:
                root_logger = logging.getLogger()
                if not any(
                    isinstance(h, logfire.LogfireLoggingHandler) for h in root_logger.handlers
                ):
                    root_logger.addHandler(logfire.LogfireLoggingHandler())
                _logging_handler_attached = True

            # Reduce noisy HTTP transport debug logs.
            logging.getLogger("httpcore").setLevel(logging.WARNING)
            logging.getLogger("httpx").setLevel(logging.WARNING)

            _instrument_libraries(logfire, cfg=cfg)
            _configured = True
            return True
        except Exception as exc:
            logger.warning(
                "Logfire initialization failed (%s); continuing without telemetry export.",
                type(exc).__name__,
            )
            return False


def _build_openinference_trace_config(*, capture_content: bool) -> Any:
    from openinference.instrumentation import TraceConfig

    hide = not capture_content
    return TraceConfig(
        hide_llm_invocation_parameters=hide,
        hide_llm_tools=hide,
        hide_inputs=hide,
        hide_outputs=hide,
        hide_input_messages=hide,
        hide_output_messages=hide,
        hide_input_images=hide,
        hide_input_text=hide,
        hide_output_text=hide,
        hide_embedding_vectors=True,
        hide_embeddings_vectors=True,
        hide_embeddings_text=hide,
        hide_prompts=hide,
        hide_choices=hide,
        hide_retrieval_documents=hide,
    )


def _instrument_libraries(logfire_mod: Any, *, cfg: Settings) -> None:
    """Instrument HTTPX, psycopg, LiteLLM, and OpenAI (MCP 2.4+ emits native spans)."""
    try:
        logfire_mod.instrument_httpx(
            capture_headers=False,
            capture_request_body=False,
            capture_response_body=False,
        )
    except Exception as exc:
        logger.warning("Failed to instrument httpx: %s", type(exc).__name__)

    try:
        # Target psycopg v3 explicitly (psycopg2-binary is also installed for legacy tooling).
        logfire_mod.instrument_psycopg("psycopg", enable_commenter=False)
    except Exception as exc:
        logger.warning("Failed to instrument psycopg: %s", type(exc).__name__)

    try:
        trace_cfg = _build_openinference_trace_config(capture_content=cfg.logfire_capture_content)
        logfire_mod.instrument_litellm(config=trace_cfg)
    except Exception as exc:
        logger.warning("Failed to instrument litellm: %s", type(exc).__name__)

    # Note: Do NOT call logfire.instrument_mcp() — mcp>=2.0 emits native OpenTelemetry spans.


def _normalize_sql(statement: str) -> str:
    collapsed = _WHITESPACE_RE.sub(" ", statement or "").strip()
    return collapsed[:300]


def _sql_operation(statement: str) -> str:
    head = (statement or "").lstrip().split(" ", 1)[0].upper()
    return head if head in ("SELECT", "INSERT", "UPDATE", "DELETE", "BEGIN", "COMMIT") else "OTHER"


def instrument_sqlalchemy_engine(async_engine: AsyncEngine, *, cfg: Settings = settings) -> None:
    """Instrument SQLAlchemy once per engine with query counts, pool stats, and slow warnings."""
    global _sqlalchemy_listeners_attached

    if not cfg.logfire_enabled:
        return

    try:
        import logfire

        logfire.instrument_sqlalchemy(engine=async_engine, enable_commenter=False)
    except Exception as exc:
        logger.warning("Failed to instrument SQLAlchemy engine: %s", type(exc).__name__)

    if _sqlalchemy_listeners_attached:
        return

    sync_engine = async_engine.sync_engine

    @event.listens_for(sync_engine, "before_cursor_execute")
    def _before_cursor_execute(
        conn: Connection,
        _cursor: Any,
        _statement: str,
        _parameters: Any,
        context: Any,
        _executemany: bool,
    ) -> None:
        del conn
        context._twiggy_query_started = time.perf_counter()

    @event.listens_for(sync_engine, "after_cursor_execute")
    def _after_cursor_execute(
        _conn: Connection,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        context: Any,
        _executemany: bool,
    ) -> None:
        started = getattr(context, "_twiggy_query_started", None)
        if started is None:
            return
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        op = _sql_operation(statement)
        fingerprint = _normalize_sql(statement)
        _record_metric(
            "histogram",
            "twiggy.db.query_duration_ms",
            elapsed_ms,
            {"operation": op},
            unit="ms",
            description="SQL query execution duration",
        )

        req = _current_request.get()
        if req is not None:
            req.db_query_count += 1
            req.db_total_ms += elapsed_ms
            if elapsed_ms > req.db_max_query_ms:
                req.db_max_query_ms = elapsed_ms
            req.query_fingerprints[fingerprint] += 1
            if elapsed_ms >= cfg.logfire_slow_query_ms:
                req.db_slow_query_count += 1

        if elapsed_ms >= cfg.logfire_slow_query_ms:
            logger.warning(
                "Slow SQL query operation=%s duration_ms=%.1f statement=%s",
                op,
                elapsed_ms,
                fingerprint,
            )

    @event.listens_for(sync_engine, "handle_error")
    def _handle_db_error(exception_context: Any) -> None:
        req = _current_request.get()
        if req is not None:
            req.db_error_count += 1
        exc = getattr(exception_context, "original_exception", None)
        stmt = _normalize_sql(str(getattr(exception_context, "statement", "") or ""))
        logger.warning(
            "Database error type=%s statement=%s",
            type(exc).__name__ if exc is not None else "Unknown",
            stmt,
        )

    @event.listens_for(sync_engine.pool, "checkout")
    def _on_pool_checkout(dbapi_conn: Any, _conn_rec: Any, _conn_proxy: Any) -> None:
        with _checkout_lock:
            _checkout_starts[id(dbapi_conn)] = time.perf_counter()

    @event.listens_for(sync_engine.pool, "checkin")
    def _on_pool_checkin(dbapi_conn: Any, _conn_rec: Any) -> None:
        with _checkout_lock:
            _checkout_starts.pop(id(dbapi_conn), None)

    _sqlalchemy_listeners_attached = True


def get_db_pool_snapshot(async_engine: AsyncEngine) -> dict[str, int]:
    """Return current SQLAlchemy QueuePool utilization stats (safe, non-blocking)."""
    try:
        pool = async_engine.sync_engine.pool
        return {
            "size": int(pool.size()) if hasattr(pool, "size") else 0,
            "checked_out": int(pool.checkedout()) if hasattr(pool, "checkedout") else 0,
            "checked_in": int(pool.checkedin()) if hasattr(pool, "checkedin") else 0,
            "overflow": int(pool.overflow()) if hasattr(pool, "overflow") else 0,
        }
    except Exception:
        return {}


def instrument_fastapi_app(app: Any, *, cfg: Settings = settings) -> None:
    """Instrument the FastAPI app once without capturing headers or request bodies."""
    if not cfg.logfire_enabled:
        return
    app_id = id(app)
    if app_id in _instrumented_apps:
        return
    try:
        import logfire

        logfire.instrument_fastapi(
            app,
            capture_headers=False,
            record_send_receive=False,
            excluded_urls="/healthz",
        )
        _instrumented_apps.add(app_id)
    except Exception as exc:
        logger.warning("Failed to instrument FastAPI app: %s", type(exc).__name__)


def _route_label(scope: Scope) -> str:
    route = scope.get("route")
    if route is not None:
        path = getattr(route, "path", None)
        if isinstance(path, str) and path:
            return path
    raw_path = str(scope.get("path") or "/")
    return raw_path


def _sanitize_request_id(raw: str | None) -> str:
    if raw and _SAFE_REQUEST_ID_RE.match(raw):
        return raw
    return uuid.uuid4().hex


class RequestObservabilityMiddleware:
    """Pure ASGI middleware for trace correlation, DB-per-request metrics, and slow alerts."""

    def __init__(self, app: ASGIApp, *, async_engine: AsyncEngine) -> None:
        self.app = app
        self.async_engine = async_engine

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "GET").upper()
        headers = {k.lower(): v for k, v in scope.get("headers") or []}
        raw_req_id = headers.get(b"x-request-id", b"").decode("latin-1").strip()
        request_id = _sanitize_request_id(raw_req_id or None)

        req_stats = RequestTelemetry(
            request_id=request_id,
            method=method,
            route=str(scope.get("path") or "/"),
        )
        token = _current_request.set(req_stats)
        started = time.perf_counter()
        status_code = 500
        stats_flushed = False
        active_span = trace.get_current_span()
        if active_span is not None and active_span.is_recording():
            active_span.set_attribute("twiggy.request_id", request_id)

        def _flush_span_attributes() -> None:
            nonlocal stats_flushed
            if stats_flushed:
                return
            stats_flushed = True
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            repeated_count = sum(
                count - 1 for count in req_stats.query_fingerprints.values() if count > 1
            )
            pool_stats = get_db_pool_snapshot(self.async_engine)
            span = active_span if (active_span is not None and active_span.is_recording()) else None
            if span is not None:
                span.set_attribute("twiggy.request_id", request_id)
                span.set_attribute("twiggy.duration_ms", duration_ms)
                span.set_attribute("twiggy.db.query_count", req_stats.db_query_count)
                span.set_attribute("twiggy.db.total_ms", round(req_stats.db_total_ms, 2))
                span.set_attribute("twiggy.db.max_query_ms", round(req_stats.db_max_query_ms, 2))
                span.set_attribute("twiggy.db.slow_query_count", req_stats.db_slow_query_count)
                span.set_attribute("twiggy.db.repeated_query_count", repeated_count)
                span.set_attribute("twiggy.db.error_count", req_stats.db_error_count)
                if pool_stats:
                    span.set_attribute("twiggy.db.pool_checked_out", pool_stats["checked_out"])
                    span.set_attribute("twiggy.db.pool_size", pool_stats["size"])
                    span.set_attribute("twiggy.db.pool_overflow", pool_stats["overflow"])
                if req_stats.user_id:
                    span.set_attribute("user.id", req_stats.user_id)
                if req_stats.token_kind:
                    span.set_attribute("auth.token_kind", req_stats.token_kind)

        async def _send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 200))
                out_headers = list(message.get("headers") or [])
                out_headers.append((b"x-request-id", request_id.encode("latin-1")))
                tp = get_current_traceparent()
                if tp:
                    out_headers.append((b"traceparent", tp.encode("latin-1")))
                message["headers"] = out_headers
            elif message["type"] == "http.response.body" and not message.get("more_body", False):
                # Flush while FastAPI's OpenTelemetry server span is still recording.
                _flush_span_attributes()
            await send(message)

        try:
            await self.app(scope, receive, _send_wrapper)
        finally:
            _flush_span_attributes()
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            route = _route_label(scope)
            repeated_count = sum(
                count - 1 for count in req_stats.query_fingerprints.values() if count > 1
            )

            if route != "/healthz":
                metric_attrs: dict[str, str | int | float | bool] = {
                    "method": method,
                    "route": route,
                    "status_code": status_code,
                }
                _record_metric(
                    "counter",
                    "twiggy.http.requests",
                    1,
                    metric_attrs,
                    unit="1",
                    description="Total HTTP API requests",
                )
                _record_metric(
                    "histogram",
                    "twiggy.http.request_duration_ms",
                    duration_ms,
                    metric_attrs,
                    unit="ms",
                    description="HTTP request duration",
                )
                if req_stats.db_query_count > 0:
                    _record_metric(
                        "histogram",
                        "twiggy.db.queries_per_request",
                        req_stats.db_query_count,
                        {"route": route, "method": method},
                        unit="1",
                        description="SQL queries executed per HTTP request",
                    )

            if duration_ms >= settings.logfire_slow_request_ms and route != "/healthz":
                logger.warning(
                    "Slow HTTP request method=%s route=%s status=%d duration_ms=%.1f "
                    "db_queries=%d db_total_ms=%.1f repeated_queries=%d",
                    method,
                    route,
                    status_code,
                    duration_ms,
                    req_stats.db_query_count,
                    req_stats.db_total_ms,
                    repeated_count,
                )

            _current_request.reset(token)


@contextmanager
def start_span(name: str, **attributes: Any) -> Any:
    """Open an OpenTelemetry span safely; attaches scalar attributes without raising."""
    tracer = trace.get_tracer("twiggy-genie")
    with tracer.start_as_current_span(name) as span:
        for key, value in attributes.items():
            if value is None:
                continue
            if isinstance(value, (bool, int, float, str)):
                span.set_attribute(key, value)
            else:
                span.set_attribute(key, str(value))
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(StatusCode.ERROR, type(exc).__name__)
            raise


# ---------------------------------------------------------------------------
# LLM usage & verified pricing helpers (never fabricates unmapped model costs)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ModelCostBreakdown:
    """Verified per-call cost breakdown from LiteLLM's local model cost map."""

    cost_available: bool
    input_cost_usd: float | None = None
    output_cost_usd: float | None = None
    total_cost_usd: float | None = None
    pricing_source: str | None = None


def infer_provider_from_model(model: str) -> str:
    """Extract provider prefix (groq/openrouter/gemini/jina/...) from a model identifier."""
    cleaned = (model or "").strip().lower()
    if "/" in cleaned:
        return cleaned.split("/", 1)[0]
    if "gemini" in cleaned:
        return "gemini"
    if "whisper" in cleaned or "llama" in cleaned:
        return "groq"
    if "jina" in cleaned:
        return "jina"
    return "unknown"


def lookup_model_cost(
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
) -> ModelCostBreakdown:
    """Calculate verified USD cost ONLY when LiteLLM's cost map has explicit per-token prices."""
    if not model:
        return ModelCostBreakdown(cost_available=False)
    try:
        import litellm

        cost_map = getattr(litellm, "model_cost", None)
        if not isinstance(cost_map, dict):
            return ModelCostBreakdown(cost_available=False)

        candidates = [model.strip()]
        if "/" in model:
            candidates.append(model.split("/", 1)[1].strip())

        entry: dict[str, Any] | None = None
        matched_key: str | None = None
        for key in candidates:
            raw = cost_map.get(key)
            if isinstance(raw, dict):
                entry = raw
                matched_key = key
                break

        if entry is None:
            return ModelCostBreakdown(cost_available=False)

        in_rate = entry.get("input_cost_per_token")
        out_rate = entry.get("output_cost_per_token")
        if not isinstance(in_rate, (int, float)) or not isinstance(out_rate, (int, float)):
            return ModelCostBreakdown(cost_available=False)

        in_cost = float(input_tokens) * float(in_rate)
        out_cost = float(output_tokens) * float(out_rate)
        return ModelCostBreakdown(
            cost_available=True,
            input_cost_usd=in_cost,
            output_cost_usd=out_cost,
            total_cost_usd=in_cost + out_cost,
            pricing_source=f"litellm.model_cost:{matched_key}",
        )
    except Exception:
        return ModelCostBreakdown(cost_available=False)


def extract_token_usage(response: Any) -> tuple[int | None, int | None, int | None]:
    """Extract (input_tokens, output_tokens, total_tokens) from LangChain/LiteLLM responses."""
    # 1. LangChain AIMessage.usage_metadata
    usage_meta = getattr(response, "usage_metadata", None)
    if isinstance(usage_meta, dict):
        inp = usage_meta.get("input_tokens")
        out = usage_meta.get("output_tokens")
        tot = usage_meta.get("total_tokens")
        if inp is not None or out is not None:
            in_i = int(inp or 0)
            out_i = int(out or 0)
            return in_i, out_i, int(tot) if tot is not None else in_i + out_i

    # 2. LangChain response_metadata["token_usage"] / ["usage"]
    resp_meta = getattr(response, "response_metadata", None)
    if isinstance(resp_meta, dict):
        usage_dict = resp_meta.get("token_usage") or resp_meta.get("usage")
        if isinstance(usage_dict, dict):
            inp = usage_dict.get("prompt_tokens", usage_dict.get("input_tokens"))
            out = usage_dict.get("completion_tokens", usage_dict.get("output_tokens"))
            tot = usage_dict.get("total_tokens")
            if inp is not None or out is not None:
                in_i = int(inp or 0)
                out_i = int(out or 0)
                return in_i, out_i, int(tot) if tot is not None else in_i + out_i

    # 3. Direct LiteLLM / OpenAI response.usage
    raw_usage = getattr(response, "usage", None)
    if raw_usage is not None:
        if isinstance(raw_usage, dict):
            inp = raw_usage.get("prompt_tokens", raw_usage.get("input_tokens"))
            out = raw_usage.get("completion_tokens", raw_usage.get("output_tokens"))
            tot = raw_usage.get("total_tokens")
        else:
            inp = getattr(raw_usage, "prompt_tokens", getattr(raw_usage, "input_tokens", None))
            out = getattr(raw_usage, "completion_tokens", getattr(raw_usage, "output_tokens", None))
            tot = getattr(raw_usage, "total_tokens", None)
        if inp is not None or out is not None:
            in_i = int(inp or 0)
            out_i = int(out or 0)
            return in_i, out_i, int(tot) if tot is not None else in_i + out_i

    return None, None, None


def extract_model_name(response: Any, fallback: str = "unknown") -> str:
    """Extract provider-resolved model name from a LangChain/LiteLLM response."""
    resp_meta = getattr(response, "response_metadata", None)
    if isinstance(resp_meta, dict):
        for key in ("model_name", "model"):
            val = resp_meta.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    raw_model = getattr(response, "model", None)
    if isinstance(raw_model, str) and raw_model.strip():
        return raw_model.strip()
    return fallback


def extract_provider_cost(response: Any) -> ModelCostBreakdown | None:
    """Extract exact provider-reported USD cost (e.g. OpenRouter `usage.cost`) if present."""
    usage_candidates: list[Any] = []
    raw_usage = getattr(response, "usage", None)
    if raw_usage is not None:
        usage_candidates.append(raw_usage)
    resp_meta = getattr(response, "response_metadata", None)
    if isinstance(resp_meta, dict):
        for key in ("token_usage", "usage"):
            val = resp_meta.get(key)
            if val is not None:
                usage_candidates.append(val)

    for usage in usage_candidates:
        if isinstance(usage, dict):
            total = usage.get("cost")
            details = usage.get("cost_details")
        else:
            total = getattr(usage, "cost", None)
            details = getattr(usage, "cost_details", None)
        if not isinstance(total, (int, float)):
            continue
        in_cost: float | None = None
        out_cost: float | None = None
        if isinstance(details, dict):
            raw_in = details.get("upstream_inference_prompt_cost")
            raw_out = details.get("upstream_inference_completions_cost")
            if isinstance(raw_in, (int, float)):
                in_cost = float(raw_in)
            if isinstance(raw_out, (int, float)):
                out_cost = float(raw_out)
        return ModelCostBreakdown(
            cost_available=True,
            input_cost_usd=in_cost,
            output_cost_usd=out_cost,
            total_cost_usd=float(total),
            pricing_source="provider_reported_usage.cost",
        )
    return None


def record_llm_usage(
    *,
    span: Any | None,
    model: str,
    provider: str | None = None,
    purpose: str,
    duration_ms: float,
    status: str = "ok",
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    total_tokens: int | None = None,
    user_id: str | None = None,
    error_type: str | None = None,
    provider_cost: ModelCostBreakdown | None = None,
) -> ModelCostBreakdown:
    """Attach safe LLM metadata, tokens, latency, and verified cost to span & metrics."""
    resolved_provider = (provider or infer_provider_from_model(model)).strip().lower()
    cost = ModelCostBreakdown(cost_available=False)
    if provider_cost is not None and provider_cost.cost_available:
        cost = provider_cost
    elif input_tokens is not None and output_tokens is not None:
        cost = lookup_model_cost(
            model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

    base_attrs: dict[str, str | int | float | bool] = {
        "provider": resolved_provider,
        "model": model,
        "purpose": purpose,
        "status": status,
    }
    _record_metric(
        "histogram",
        "twiggy.llm.duration_ms",
        duration_ms,
        base_attrs,
        unit="ms",
        description="LLM invocation duration",
    )

    if span is not None and span.is_recording():
        span.set_attribute("gen_ai.system", resolved_provider)
        span.set_attribute("gen_ai.request.model", model)
        span.set_attribute("twiggy.llm.purpose", purpose)
        span.set_attribute("twiggy.llm.duration_ms", round(duration_ms, 2))
        span.set_attribute("twiggy.llm.status", status)
        span.set_attribute("twiggy.llm.cost_available", cost.cost_available)
        if user_id:
            span.set_attribute("user.id", user_id)
        if error_type:
            span.set_attribute("error.type", error_type)
        if input_tokens is not None:
            span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
        if output_tokens is not None:
            span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
        if total_tokens is not None:
            span.set_attribute("gen_ai.usage.total_tokens", total_tokens)
        if cost.cost_available and cost.total_cost_usd is not None:
            span.set_attribute("twiggy.llm.input_cost_usd", cost.input_cost_usd or 0.0)
            span.set_attribute("twiggy.llm.output_cost_usd", cost.output_cost_usd or 0.0)
            span.set_attribute("twiggy.llm.total_cost_usd", cost.total_cost_usd)
            if cost.pricing_source:
                span.set_attribute("twiggy.llm.pricing_source", cost.pricing_source)

    tok_attrs: dict[str, str | int | float | bool] = {
        "provider": resolved_provider,
        "model": model,
        "purpose": purpose,
    }
    if user_id:
        tok_attrs["user_id"] = user_id
    if input_tokens is not None:
        _record_metric(
            "counter",
            "twiggy.llm.tokens",
            input_tokens,
            {**tok_attrs, "token_type": "input"},
            unit="1",
            description="LLM token consumption",
        )
    if output_tokens is not None:
        _record_metric(
            "counter",
            "twiggy.llm.tokens",
            output_tokens,
            {**tok_attrs, "token_type": "output"},
            unit="1",
            description="LLM token consumption",
        )
    if cost.cost_available and cost.total_cost_usd is not None:
        _record_metric(
            "counter",
            "twiggy.llm.cost_usd",
            cost.total_cost_usd,
            tok_attrs,
            unit="USD",
            description="Verified LLM cost from LiteLLM cost map",
        )

    return cost


def record_mcp_tool_metric(
    *,
    tool_name: str,
    status: str,
    duration_ms: float,
    error_code: str | None = None,
) -> None:
    """Record MCP tool call count and latency metrics."""
    attrs: dict[str, str | int | float | bool] = {
        "tool_name": tool_name,
        "status": status,
        "error_code": error_code or "none",
    }
    _record_metric(
        "counter",
        "twiggy.mcp.tool_calls",
        1,
        attrs,
        unit="1",
        description="Total MCP tool invocations",
    )
    _record_metric(
        "histogram",
        "twiggy.mcp.tool_duration_ms",
        duration_ms,
        {"tool_name": tool_name, "status": status},
        unit="ms",
        description="MCP tool execution duration",
    )


def record_external_call_metric(
    *,
    service: str,
    operation: str,
    status: str,
    duration_ms: float,
) -> None:
    """Record external service call latency metrics."""
    _record_metric(
        "histogram",
        "twiggy.external.request_duration_ms",
        duration_ms,
        {"service": service, "operation": operation, "status": status},
        unit="ms",
        description="External service call duration",
    )


def shutdown_telemetry() -> None:
    """Flush pending Logfire spans on application shutdown without raising."""
    if not _configured:
        return
    try:
        import logfire

        logfire.force_flush()
    except Exception:
        pass
