"""Time-based and WeatherAPI.com context builder for Genie food recommendations.

Uses the server's configured timezone (no external time API) and optional WeatherAPI.com
current conditions keyed strictly to the user's saved delivery address. Weather responses
are cached in Upstash Redis; missing addresses, missing keys, or API failures degrade
gracefully without ever breaking chat or leaking the API key.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx

from app.core.config import Settings, settings
from app.core.redis import cache_get_json, cache_set_json
from app.core.telemetry import record_external_call_metric, start_span
from app.models import User
from app.schemas.chat import ChatContextOut, WeatherContextOut

logger = logging.getLogger(__name__)

MealPeriod = Literal["breakfast", "lunch", "evening_snacks", "dinner", "late_night"]
WeatherCategory = Literal["rainy", "hot", "cold", "humid", "pleasant"]
WeatherReason = Literal["no_saved_address", "not_configured", "unavailable"]

_RAIN_CODES = {
    1063, 1069, 1072, 1150, 1153, 1168, 1171, 1180, 1183, 1186, 1189,
    1192, 1195, 1198, 1201, 1240, 1243, 1246, 1273, 1276,
}


@dataclass(frozen=True, slots=True)
class WeatherSnapshot:
    temp_c: float
    feelslike_c: float
    condition_text: str
    precip_mm: float
    humidity: int
    category: WeatherCategory
    location_name: str
    food_hint: str

    def to_cache_dict(self) -> dict[str, Any]:
        return {
            "temp_c": self.temp_c,
            "feelslike_c": self.feelslike_c,
            "condition_text": self.condition_text,
            "precip_mm": self.precip_mm,
            "humidity": self.humidity,
            "category": self.category,
            "location_name": self.location_name,
            "food_hint": self.food_hint,
        }

    @classmethod
    def from_cache_dict(cls, raw: dict[str, Any]) -> WeatherSnapshot | None:
        try:
            cat = str(raw["category"])
            if cat not in ("rainy", "hot", "cold", "humid", "pleasant"):
                return None
            return cls(
                temp_c=float(raw["temp_c"]),
                feelslike_c=float(raw["feelslike_c"]),
                condition_text=str(raw["condition_text"]),
                precip_mm=float(raw.get("precip_mm", 0.0)),
                humidity=int(raw.get("humidity", 0)),
                category=cat,  # type: ignore[arg-type]
                location_name=str(raw.get("location_name") or ""),
                food_hint=str(raw.get("food_hint") or ""),
            )
        except Exception:
            return None


@dataclass(frozen=True, slots=True)
class FoodContext:
    local_time: str
    timezone: str
    meal_period: MealPeriod
    meal_label: str
    meal_hint: str
    weather: WeatherSnapshot | None = None
    weather_reason: WeatherReason | None = None

    def summary_lines(self) -> list[str]:
        lines = [
            f"- Local time: {self.local_time} ({self.timezone})",
            f"- Current meal period: {self.meal_label} — {self.meal_hint}",
        ]
        if self.weather is not None:
            w = self.weather
            lines.append(
                f"- Current weather near {w.location_name or 'saved delivery address'}: "
                f"{w.temp_c:.0f}°C (feels like {w.feelslike_c:.0f}°C), "
                f"{w.condition_text}, humidity {w.humidity}%, rain {w.precip_mm:.1f} mm "
                f"[{w.category}]"
            )
            lines.append(f"- Weather food guidance: {w.food_hint}")
        elif self.weather_reason == "no_saved_address":
            lines.append(
                "- Weather: unavailable (user has not saved a delivery address yet; "
                "do NOT guess their location or weather)."
            )
        else:
            lines.append(
                "- Weather: temporarily unavailable (recommend using meal period and preferences "
                "without claiming current weather conditions)."
            )
        return lines

    def to_out(self) -> ChatContextOut:
        weather_out = (
            WeatherContextOut(
                temp_c=self.weather.temp_c,
                feelslike_c=self.weather.feelslike_c,
                condition_text=self.weather.condition_text,
                precip_mm=self.weather.precip_mm,
                humidity=self.weather.humidity,
                category=self.weather.category,
                location_name=self.weather.location_name,
                food_hint=self.weather.food_hint,
            )
            if self.weather is not None
            else None
        )
        return ChatContextOut(
            local_time=self.local_time,
            timezone=self.timezone,
            meal_period=self.meal_period,
            meal_label=self.meal_label,
            meal_hint=self.meal_hint,
            weather=weather_out,
            weather_reason=self.weather_reason,
        )


def classify_meal_period(local_dt: datetime) -> tuple[MealPeriod, str, str]:
    """Map local wall-clock time to an Indian meal period and guidance hint."""
    minutes = local_dt.hour * 60 + local_dt.minute
    if 5 * 60 <= minutes < 11 * 60:
        return (
            "breakfast",
            "Breakfast",
            "Suggest morning staples like dosa, idli, poha, upma, paratha, vada, coffee, or chai.",
        )
    if 11 * 60 <= minutes < 16 * 60:
        return (
            "lunch",
            "Lunch",
            (
                "Suggest filling midday meals like thali, biryani, "
                "curry with rice/roti, dal, or lassi."
            ),
        )
    if 16 * 60 <= minutes < 19 * 60:
        return (
            "evening_snacks",
            "Evening Snacks",
            "Suggest lighter bites and drinks like chaat, samosa, masala chai, coffee, or vada.",
        )
    if 19 * 60 <= minutes < 22 * 60 + 30:
        return (
            "dinner",
            "Dinner",
            (
                "Suggest comforting dinners like paneer tikka, biryani, "
                "naan, curries, noodles, or desserts."
            ),
        )
    return (
        "late_night",
        "Late-Night Cravings",
        "Suggest easy comforting options like biryani, noodles, fried rice, paratha, or desserts.",
    )


def classify_weather(
    *,
    temp_c: float,
    condition_text: str,
    condition_code: int,
    precip_mm: float,
    humidity: int,
) -> tuple[WeatherCategory, str]:
    """Derive a food-relevant weather category and suggestion hint from WeatherAPI data."""
    cond_lower = condition_text.lower()
    is_rainy = (
        precip_mm >= 0.2
        or condition_code in _RAIN_CODES
        or any(word in cond_lower for word in ("rain", "drizzle", "shower", "thunder", "monsoon"))
    )
    if is_rainy:
        return (
            "rainy",
            (
                "Rainy weather pairs well with warm comforting dishes and hot drinks "
                "like chai, coffee, samosa, chaat, noodles, or spicy curries."
            ),
        )
    if temp_c >= 31.0:
        return (
            "hot",
            (
                "Hot weather pairs well with refreshing drinks and lighter dishes "
                "like lassi, cold coffee, ice cream, raita, chaat, or mild South Indian meals."
            ),
        )
    if temp_c <= 18.0:
        return (
            "cold",
            (
                "Cool weather pairs well with hot, hearty dishes like dal, biryani, "
                "paratha, paneer tikka, spicy curries, or warm tea/coffee."
            ),
        )
    if humidity >= 78 and temp_c >= 26.0:
        return (
            "humid",
            (
                "Warm, humid weather pairs well with light, fresh dishes and cooling "
                "beverages like lassi, idli, dosa, or mildly spiced meals."
            ),
        )
    return (
        "pleasant",
        (
            "Pleasant weather suits balanced dishes matching the user's current "
            "meal period and spice preference."
        ),
    )


def _weather_query_and_cache_key(user: User) -> tuple[str, str] | None:
    """Return (weatherapi_q, redis_cache_key) strictly from a valid saved delivery address."""
    address = (getattr(user, "address", None) or "").strip()
    city = (getattr(user, "city", None) or "").strip()
    lat = getattr(user, "lat", None)
    lng = getattr(user, "lng", None)

    if not address:
        return None

    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
        r_lat = round(float(lat), 2)
        r_lng = round(float(lng), 2)
        return f"{r_lat},{r_lng}", f"twiggy:weather:geo:{r_lat}:{r_lng}"

    if city:
        norm_city = city.lower()
        return city, f"twiggy:weather:city:{norm_city}"

    return None


async def fetch_weather_for_user(
    user: User,
    *,
    cfg: Settings = settings,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[WeatherSnapshot | None, WeatherReason | None]:
    """Fetch cached WeatherAPI.com current weather for the user's saved address."""
    target = _weather_query_and_cache_key(user)
    if target is None:
        return None, "no_saved_address"

    api_key = cfg.weather_api_key.strip()
    if not api_key:
        return None, "not_configured"

    query_q, cache_key = target
    cached = await cache_get_json(cache_key)
    if isinstance(cached, dict):
        parsed = WeatherSnapshot.from_cache_dict(cached)
        if parsed is not None:
            record_external_call_metric(
                service="weatherapi",
                operation="current",
                status="cache_hit",
                duration_ms=0.0,
            )
            return parsed, None

    url = f"{cfg.weather_api_base_url.rstrip('/')}/current.json"
    params = {"key": api_key, "q": query_q, "aqi": "no"}
    started = time.perf_counter()

    with start_span("external.weatherapi.current", service="weatherapi") as span:
        try:
            if http_client is not None:
                resp = await http_client.get(
                    url,
                    params=params,
                    timeout=cfg.weather_timeout_seconds,
                )
            else:
                async with httpx.AsyncClient() as owned_client:
                    resp = await owned_client.get(
                        url,
                        params=params,
                        timeout=cfg.weather_timeout_seconds,
                    )
            span.set_attribute("http.response.status_code", resp.status_code)
            resp.raise_for_status()
            payload = resp.json()
            current = payload.get("current") if isinstance(payload, dict) else None
            location = payload.get("location") if isinstance(payload, dict) else None
            if not isinstance(current, dict):
                record_external_call_metric(
                    service="weatherapi",
                    operation="current",
                    status="invalid_response",
                    duration_ms=(time.perf_counter() - started) * 1000.0,
                )
                return None, "unavailable"

            raw_condition = current.get("condition")
            condition: dict[str, Any] = raw_condition if isinstance(raw_condition, dict) else {}
            temp_c = float(current["temp_c"])
            feelslike_c = float(current.get("feelslike_c", temp_c))
            precip_mm = float(current.get("precip_mm", 0.0))
            humidity = int(current.get("humidity", 0))
            condition_text = str(condition.get("text") or "Clear").strip()
            condition_code = int(condition.get("code", 0) or 0)
            location_name = (
                str(location.get("name") or "").strip()
                if isinstance(location, dict)
                else ""
            ) or (user.city or "")

            category, food_hint = classify_weather(
                temp_c=temp_c,
                condition_text=condition_text,
                condition_code=condition_code,
                precip_mm=precip_mm,
                humidity=humidity,
            )
            snapshot = WeatherSnapshot(
                temp_c=temp_c,
                feelslike_c=feelslike_c,
                condition_text=condition_text,
                precip_mm=precip_mm,
                humidity=humidity,
                category=category,
                location_name=location_name,
                food_hint=food_hint,
            )
            await cache_set_json(
                cache_key,
                snapshot.to_cache_dict(),
                ttl_seconds=cfg.weather_cache_ttl_seconds,
            )
            duration_ms = (time.perf_counter() - started) * 1000.0
            span.set_attribute("weather.category", category)
            record_external_call_metric(
                service="weatherapi",
                operation="current",
                status="ok",
                duration_ms=duration_ms,
            )
            return snapshot, None
        except Exception as exc:
            duration_ms = (time.perf_counter() - started) * 1000.0
            span.set_attribute("error.type", type(exc).__name__)
            record_external_call_metric(
                service="weatherapi",
                operation="current",
                status="error",
                duration_ms=duration_ms,
            )
            # Never log params/URL because params contains the WeatherAPI key.
            logger.warning(
                "WeatherAPI lookup failed (%s); continuing without weather.",
                type(exc).__name__,
            )
            return None, "unavailable"


async def build_food_context(
    user: User,
    *,
    now: datetime | None = None,
    cfg: Settings = settings,
    http_client: httpx.AsyncClient | None = None,
    include_weather: bool = True,
) -> FoodContext:
    """Build combined local meal-period and optional weather context for recommendations."""
    tz = ZoneInfo(cfg.default_tz)
    local_dt = (now or datetime.now(tz=tz)).astimezone(tz)
    meal_period, meal_label, meal_hint = classify_meal_period(local_dt)

    weather: WeatherSnapshot | None = None
    weather_reason: WeatherReason | None = None
    if include_weather:
        weather, weather_reason = await fetch_weather_for_user(
            user,
            cfg=cfg,
            http_client=http_client,
        )

    return FoodContext(
        local_time=local_dt.strftime("%I:%M %p").lstrip("0"),
        timezone=cfg.default_tz,
        meal_period=meal_period,
        meal_label=meal_label,
        meal_hint=meal_hint,
        weather=weather,
        weather_reason=weather_reason,
    )
