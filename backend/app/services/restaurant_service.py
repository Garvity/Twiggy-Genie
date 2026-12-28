"""Dish-aware restaurant search service with guardrail filtering and ETA sorting."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import cache_get_json, cache_set_json
from app.guardrails import (
    UserFacts,
    check_restaurant_open,
    dish_safety_verdict,
    normalize_diet,
)
from app.models import Dish, Restaurant, User
from app.schemas.restaurant import (
    DEFAULT_MAX_DISHES_PER_RESTAURANT,
    DEFAULT_SEARCH_LIMIT,
    MAX_DISHES_PER_RESTAURANT,
    MAX_SEARCH_LIMIT,
    DishLookupItem,
    DishOut,
    RestaurantSearchResponse,
    RestaurantSearchResult,
    RestaurantSummary,
)
from app.services.facts import current_local_time, dish_to_facts, restaurant_to_facts, user_to_facts
from app.services.geo import (
    RouteEstimate,
    estimate_eta_minutes,
    normalize_city,
    resolve_user_coords,
)
from app.services.mapping_service import road_routes_from
from app.services.profile_service import require_complete_profile


def build_restaurant_summary(
    restaurant: Restaurant,
    user: User,
    *,
    prep_minutes: int = 15,
    route: RouteEstimate | None = None,
) -> RestaurantSummary:
    """Build a factual RestaurantSummary (never includes description fields)."""
    eta, dist = estimate_eta_minutes(
        prep_minutes=prep_minutes,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user.lat,
        user_lng=user.lng,
        fallback_city=user.city or restaurant.city,
        route=route,
        handling_buffer_minutes=settings.eta_handling_buffer_minutes,
        fallback_speed_kmh=settings.routing_fallback_speed_kmh,
    )
    return RestaurantSummary(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        distance_km=dist,
        road_distance_km=route.distance_km if route else None,
        eta_minutes=eta,
        image_url=restaurant.image_url,
        image_credit=restaurant.image_credit,
    )


def filter_and_rank_restaurants(
    restaurants: list[Restaurant],
    dishes_by_restaurant: dict[str, list[Dish]],
    user: User,
    *,
    city: str | None = None,
    query: str | None = None,
    cuisine: str | None = None,
    max_price_paise: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    open_only: bool = False,
    closed_only: bool = False,
    diet_filter: str | None = None,
    limit: int = DEFAULT_SEARCH_LIMIT,
    offset: int = 0,
    max_dishes_per_restaurant: int = DEFAULT_MAX_DISHES_PER_RESTAURANT,
    routes: dict[str, RouteEstimate] | None = None,
) -> RestaurantSearchResponse:
    """Pure filtering/ranking over loaded ORM rows (easy to unit test without a DB).

    When `diet_filter` is supplied for read-only browsing, it overrides only the
    diet check for display while keeping the user's saved allergens enforced.

    `offset`/`limit` paginate the ranked restaurant list; safety filtering always runs on
    the full catalog first so no page can skip guardrails.
    """
    safe_limit = max(1, min(int(limit), MAX_SEARCH_LIMIT))
    safe_offset = max(0, int(offset))
    safe_dish_cap = max(1, min(int(max_dishes_per_restaurant), MAX_DISHES_PER_RESTAURANT))
    saved_facts = user_to_facts(user)
    user_facts = (
        UserFacts(
            diet=normalize_diet(diet_filter),
            allergens=saved_facts.allergens,
            default_budget_paise=saved_facts.default_budget_paise,
        )
        if diet_filter is not None and diet_filter.strip()
        else saved_facts
    )
    local_t = current_local_time() if settings.enforce_open_hours else None

    effective_city: str | None
    if city is not None and city.strip().lower() == "all":
        effective_city = None
    else:
        effective_city = normalize_city(city if city is not None else user.city)

    q_lower = query.strip().lower() if query and query.strip() else None
    cuisine_lower = cuisine.strip().lower() if cuisine and cuisine.strip() else None

    has_dish_filter = any(
        (
            max_price_paise is not None,
            min_spice is not None,
            max_spice is not None,
            max_eta_minutes is not None,
            veg_only,
            jain_only,
        )
    )

    results: list[RestaurantSearchResult] = []

    for r in restaurants:
        if effective_city and r.city.lower() != effective_city.lower():
            continue
        if cuisine_lower and r.cuisine.lower() != cuisine_lower:
            continue
        if min_rating is not None and r.rating < min_rating:
            continue

        rest_facts = restaurant_to_facts(r)
        is_effectively_open = check_restaurant_open(
            rest_facts,
            enforce_open_hours=settings.enforce_open_hours,
            local_time=local_t,
        ).allowed
        if open_only and not is_effectively_open:
            continue
        if closed_only and is_effectively_open:
            continue

        rest_text_matches = q_lower is None or (
            q_lower in r.name.lower() or q_lower in r.cuisine.lower()
        )

        hidden_for_safety = 0
        matched_dishes: list[tuple[int, Dish]] = []
        min_safe_prep: int | None = None
        route = (routes or {}).get(r.id)

        for dish in dishes_by_restaurant.get(r.id, []):
            if not dish.available:
                continue

            safety = dish_safety_verdict(
                user_facts,
                dish_to_facts(dish),
                restaurant=None,
                check_availability=False,
            )
            if not safety.allowed:
                hidden_for_safety += 1
                continue

            if min_safe_prep is None or dish.prep_minutes < min_safe_prep:
                min_safe_prep = dish.prep_minutes

            if veg_only and dish.diet_class != "veg":
                continue
            if jain_only and not (dish.diet_class == "veg" and dish.jain_friendly):
                continue
            if max_price_paise is not None and dish.price_paise > max_price_paise:
                continue
            if min_spice is not None and dish.spice_level < min_spice:
                continue
            if max_spice is not None and dish.spice_level > max_spice:
                continue

            dish_eta, _ = estimate_eta_minutes(
                prep_minutes=dish.prep_minutes,
                restaurant_lat=r.lat,
                restaurant_lng=r.lng,
                user_lat=user.lat,
                user_lng=user.lng,
                fallback_city=user.city or r.city,
                route=route,
                handling_buffer_minutes=settings.eta_handling_buffer_minutes,
                fallback_speed_kmh=settings.routing_fallback_speed_kmh,
            )
            if max_eta_minutes is not None and dish_eta > max_eta_minutes:
                continue

            dish_text_matches = q_lower is None or (
                q_lower in dish.name.lower() or q_lower in dish.base_name.lower()
            )
            if dish_text_matches or rest_text_matches:
                matched_dishes.append((dish_eta, dish))

        if q_lower and not rest_text_matches and not matched_dishes:
            continue
        if has_dish_filter and not matched_dishes:
            continue

        matched_dishes.sort(key=lambda pair: (pair[0], -pair[1].rating, pair[1].price_paise))
        summary_prep = (
            matched_dishes[0][1].prep_minutes
            if matched_dishes
            else (min_safe_prep if min_safe_prep is not None else 15)
        )
        summary = build_restaurant_summary(r, user, prep_minutes=summary_prep, route=route)
        summary.is_open = is_effectively_open

        results.append(
            RestaurantSearchResult(
                restaurant=summary,
                matching_dishes=[
                    DishOut.model_validate(d) for _eta, d in matched_dishes[:safe_dish_cap]
                ],
                hidden_for_safety=hidden_for_safety,
                matching_dishes_total=len(matched_dishes),
            )
        )

    # Open restaurants first, closed restaurants strictly last.
    results.sort(
        key=lambda item: (
            0 if item.restaurant.is_open else 1,
            -item.restaurant.rating,
            item.restaurant.eta_minutes if item.restaurant.eta_minutes is not None else 999,
            item.restaurant.name,
        )
    )

    total = len(results)
    page = results[safe_offset : safe_offset + safe_limit]
    next_offset = safe_offset + len(page)
    has_more = next_offset < total
    return RestaurantSearchResponse(
        city=effective_city,
        total=total,
        results=page,
        offset=safe_offset,
        limit=safe_limit,
        has_more=has_more,
        next_offset=next_offset if has_more else None,
    )


def _serialize_restaurant_row(r: Restaurant) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "lat": r.lat,
        "lng": r.lng,
        "rating": r.rating,
        "open_hours": r.open_hours,
        "open_time": r.open_time.isoformat() if r.open_time else None,
        "close_time": r.close_time.isoformat() if r.close_time else None,
        "is_open": r.is_open,
        "price_band": r.price_band,
        "image_url": r.image_url,
        "image_credit": r.image_credit,
        "description_raw": "",
        "description_clean": "",
        "injection_flagged": False,
    }


def _serialize_dish_row(d: Dish) -> dict:
    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "name": d.name,
        "base_name": d.base_name,
        "variant": d.variant,
        "diet_class": d.diet_class,
        "jain_friendly": d.jain_friendly,
        "spice_level": d.spice_level,
        "allergens": list(d.allergens or []),
        "price_paise": d.price_paise,
        "prep_minutes": d.prep_minutes,
        "rating": d.rating,
        "available": d.available,
        "image_url": d.image_url,
        "image_credit": d.image_credit,
    }


async def _load_city_catalog(
    session: AsyncSession,
    effective_city: str | None,
) -> tuple[list[Restaurant], dict[str, list[Dish]]]:
    """Load raw city (or all-cities) catalog from Redis cache, falling back to Postgres.

    Never caches user-specific safety verdicts — filtering always runs live per user.
    """
    city_key = effective_city.lower() if effective_city else "all"
    cache_key = f"twiggy:catalog:{city_key}"
    cached = await cache_get_json(cache_key)
    if (
        isinstance(cached, dict)
        and isinstance(cached.get("restaurants"), list)
        and isinstance(cached.get("dishes"), list)
    ):
        restaurants: list[Restaurant] = []
        for raw in cached["restaurants"]:
            rest_data = dict(raw)
            for t_field in ("open_time", "close_time"):
                raw_t = rest_data.get(t_field)
                if isinstance(raw_t, str):
                    rest_data[t_field] = time.fromisoformat(raw_t)
            restaurants.append(Restaurant(**rest_data))
        dishes_by_restaurant: dict[str, list[Dish]] = defaultdict(list)
        for item in cached["dishes"]:
            dish = Dish(**item)
            dishes_by_restaurant[dish.restaurant_id].append(dish)
        return restaurants, dishes_by_restaurant

    stmt = select(Restaurant)
    if effective_city:
        stmt = stmt.where(func.lower(Restaurant.city) == effective_city.lower())

    restaurants = list((await session.scalars(stmt)).all())
    if not restaurants:
        return [], {}

    restaurant_ids = [r.id for r in restaurants]
    dish_rows = list(
        (await session.scalars(select(Dish).where(Dish.restaurant_id.in_(restaurant_ids)))).all()
    )
    dishes_by_restaurant = defaultdict(list)
    for d in dish_rows:
        dishes_by_restaurant[d.restaurant_id].append(d)

    await cache_set_json(
        cache_key,
        {
            "restaurants": [_serialize_restaurant_row(r) for r in restaurants],
            "dishes": [_serialize_dish_row(d) for d in dish_rows],
        },
    )
    return restaurants, dishes_by_restaurant


async def search_restaurants(
    session: AsyncSession,
    user: User,
    *,
    city: str | None = None,
    query: str | None = None,
    cuisine: str | None = None,
    max_price_paise: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    open_only: bool = False,
    closed_only: bool = False,
    diet_filter: str | None = None,
    limit: int = DEFAULT_SEARCH_LIMIT,
    offset: int = 0,
    max_dishes_per_restaurant: int = DEFAULT_MAX_DISHES_PER_RESTAURANT,
) -> RestaurantSearchResponse:
    """Load city catalog (Redis-cached), then apply all safety & search filters live."""
    require_complete_profile(user)

    effective_city: str | None
    if city is not None and city.strip().lower() == "all":
        effective_city = None
    else:
        effective_city = normalize_city(city if city is not None else user.city)

    restaurants, dishes_by_restaurant = await _load_city_catalog(session, effective_city)
    if not restaurants:
        return RestaurantSearchResponse(
            city=effective_city,
            total=0,
            results=[],
            offset=max(0, int(offset)),
            limit=max(1, min(int(limit), MAX_SEARCH_LIMIT)),
        )

    if cuisine and cuisine.strip():
        cuisine_lower = cuisine.strip().lower()
        restaurants = [r for r in restaurants if r.cuisine.lower() == cuisine_lower]
    if min_rating is not None:
        restaurants = [r for r in restaurants if r.rating >= min_rating]
    if not restaurants:
        return RestaurantSearchResponse(
            city=effective_city,
            total=0,
            results=[],
            offset=max(0, int(offset)),
            limit=max(1, min(int(limit), MAX_SEARCH_LIMIT)),
        )

    filters: dict[str, Any] = {
        "city": city,
        "query": query,
        "cuisine": cuisine,
        "max_price_paise": max_price_paise,
        "min_rating": min_rating,
        "max_eta_minutes": max_eta_minutes,
        "min_spice": min_spice,
        "max_spice": max_spice,
        "veg_only": veg_only,
        "jain_only": jain_only,
        "open_only": open_only,
        "closed_only": closed_only,
        "diet_filter": diet_filter,
        "limit": limit,
        "offset": offset,
        "max_dishes_per_restaurant": max_dishes_per_restaurant,
    }

    page = filter_and_rank_restaurants(restaurants, dishes_by_restaurant, user, **filters)
    if not page.results:
        return page

    # Second pass: replace straight-line travel time with a routed driving distance for
    # the restaurants actually on this page (bounded + cached, fail-open).
    coords = resolve_user_coords(lat=user.lat, lng=user.lng, city=user.city)
    if coords is None:
        return page
    routes = await road_routes_from(
        user_lat=coords[0],
        user_lng=coords[1],
        targets=[
            (item.restaurant.id, item.restaurant.lat, item.restaurant.lng)
            for item in page.results
        ],
    )
    if not routes:
        return page
    return filter_and_rank_restaurants(
        restaurants,
        dishes_by_restaurant,
        user,
        routes=routes,
        **filters,
    )


async def lookup_dishes(
    session: AsyncSession,
    dish_ids: list[str],
) -> list[DishLookupItem]:
    """Batch-fetch dish Cloudinary image URLs and ratings (read-through cached in Redis).

    Used to restore dish imagery for saved chat history after logout/login, including
    suggested dishes that were never added to the cart.
    """
    unique_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in dish_ids:
        norm = raw_id.strip().upper()
        if norm and norm not in seen:
            seen.add(norm)
            unique_ids.append(norm)

    if not unique_ids:
        return []

    found: dict[str, DishLookupItem] = {}
    misses: list[str] = []
    cached_values = await asyncio.gather(
        *(cache_get_json(f"twiggy:dish_meta:{dish_id}") for dish_id in unique_ids)
    )
    for dish_id, cached in zip(unique_ids, cached_values, strict=True):
        if isinstance(cached, dict) and "id" in cached:
            found[dish_id] = DishLookupItem.model_validate(cached)
        else:
            misses.append(dish_id)

    if misses:
        rows = (
            await session.execute(
                select(Dish, Restaurant)
                .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                .where(Dish.id.in_(misses))
            )
        ).all()
        writes = []
        for dish, rest in rows:
            item = DishLookupItem(
                id=dish.id,
                restaurant_id=rest.id,
                restaurant_name=rest.name,
                restaurant_rating=rest.rating,
                rating=dish.rating,
                image_url=dish.image_url,
                available=dish.available,
            )
            found[dish.id] = item
            writes.append(cache_set_json(f"twiggy:dish_meta:{dish.id}", item.model_dump()))
        if writes:
            await asyncio.gather(*writes)

    return [found[did] for did in unique_ids if did in found]
