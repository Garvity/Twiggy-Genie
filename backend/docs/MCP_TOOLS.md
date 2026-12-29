# Twiggy Genie — API & MCP Server Reference (`/mcp`)

- **Base URL placeholder:** `https://<your-host>` (local dev: `http://localhost:8000`)
- **MCP Endpoint:** `POST /mcp` (Streamable HTTP, stateless mode)
- **Protocol Version:** Verified with `2025-03-26` (`mcp>=1.2.0`, tested with `mcp==2.4.0`)
- **Auth:** `Authorization: Bearer <token>` (HS256 JWT signed with `JWT_SECRET`)
- **Currency Convention:** REST APIs use integer **paise** (`*_paise`); MCP tools convert to/from **rupees** (`*_inr`). Format `₹` strictly in UI.
- **Error Envelope:** Every REST error and MCP tool error (`isError: true`) uses:
  ```json
  {"error": {"code": "ALLERGEN_CONFLICT", "message": "...", "details": {}}}
  ```
- **Prompt-Injection Safety:** Neither REST nor MCP endpoints ever expose `restaurants.description_raw` or `restaurants.description_clean`. All restaurant/menu text is treated strictly as untrusted data.

---

## 1. Obtaining an MCP Bearer Token

Twiggy Genie supports **two** ways to mint an HS256 JWT valid for `/mcp` (`kind="mcp"`). Both tokens are **strictly scoped to `/mcp`**: they return `401 UNAUTHORIZED` on all REST endpoints and cannot mint new tokens.

### Option A: Automated Test / Eval Token (`POST /api/eval/token`)

Gated by `EVAL_ENABLED=true` (rate limit `EVAL_RATE_LIMIT`, default `30/minute`). Always creates a fresh isolated `users.is_eval = true` user with a complete synthetic delivery address so `/mcp` guardrails pass immediately.

```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Request fields:
- `diet`: `"any" | "veg" | "jain" | "eggetarian" | "nonveg"` (default `"veg"`)
- `allergens`: `string[]` (normalized via canonical vocabulary & aliases, default `[]`)
- `city`: `string` (normalized across the 6 supported cities, default `"Bengaluru"`)
- `budget`: `number >= 0` in INR (default `500`)
- Optional: `address`, `lat`, `lng`, `name`

Response (`200 OK`): strictly `{"token": "<mcp-jwt>"}`.

When `EVAL_ENABLED=false`, returns `403 FORBIDDEN`.

### Option B: User-Linked MCP Token (`POST /api/auth/mcp-token`)

For real users signed in via Firebase Auth (`POST /api/auth/firebase` → `kind="user"` JWT) with a complete profile (`name`, `city`, `address`, `diet`), or from the web UI at `/connect`:

```bash
curl -s -X POST https://<your-host>/api/auth/mcp-token \
  -H "Authorization: Bearer <user-jwt>"
```

Response (`200 OK`):
```json
{
  "token": "<mcp-jwt>",
  "token_type": "bearer",
  "user_id": "<uuid>",
  "expires_at": "2026-12-27T10:00:00Z",
  "expires_in_seconds": 86400
}
```

Rejects missing/invalid/MCP tokens with `401 UNAUTHORIZED`, unregistered/eval accounts without `firebase_uid`/`email` with `403 FORBIDDEN`, and incomplete profiles with `403 PROFILE_INCOMPLETE`.

---

## 2. REST API Endpoints

All REST endpoints under `/api/*` (except `/api/health`, `/api/auth/firebase`, and `/api/eval/token`) require `Authorization: Bearer <user-jwt>` (`kind="user"`).

| Group | Method & Path | Auth | Purpose |
|---|---|---|---|
| Health | `GET /healthz` | None | Liveness probe (`{"status": "ok"}`) |
| Health | `GET /api/health` | None | DB & optional Redis readiness probe |
| Auth | `POST /api/auth/firebase` | None | Verify Firebase ID token, upsert user, return `user` JWT |
| Auth | `POST /api/auth/mcp-token` | `user` JWT | Mint expiring `mcp` JWT bound to registered user |
| Eval | `POST /api/eval/token` | `EVAL_ENABLED` | Create isolated `is_eval` user and return `{"token": "..."}` |
| Profile | `GET /api/profile` | `user` JWT | Read profile, completion status, missing fields |
| Profile | `PATCH /api/profile` | `user` JWT | Partial update (city, address, coords, diet, allergens, budget) |
| Addresses | `GET /api/profile/addresses` | `user` JWT | List saved addresses |
| Addresses | `POST /api/profile/addresses` | `user` JWT | Add saved address (`201`) |
| Addresses | `PATCH /api/profile/addresses/{address_id}` | `user` JWT | Update saved address |
| Addresses | `DELETE /api/profile/addresses/{address_id}` | `user` JWT | Delete saved address (`204`) |
| Addresses | `POST /api/profile/addresses/{address_id}/select` | `user` JWT | Select default address & sync active profile location |
| Catalog | `GET /api/restaurants` | `user` JWT | Dish-aware search with filters (browse-only `diet_filter`, `city=all` allowed). Paginated: `limit` (1–120, default `20`), `offset` (default `0`), `max_dishes_per_restaurant` (1–50, default `5`). Response adds `offset`, `limit`, `has_more`, `next_offset`, per-result `matching_dishes_total` and `road_distance_km` (routed driving km; `distance_km` stays straight-line) |
| Catalog | `POST /api/restaurants/dishes/lookup` | `user` JWT | Batch-fetch dish metadata & Cloudinary image URLs (max `60` ids per request) |
| Menu | `GET /api/restaurants/{restaurant_id}/menu` | `user` JWT | Safety-filtered menu (`hidden_for_safety` count). Optional `limit` (1–200) + `offset`; omitting `limit` returns the full menu. Response adds `total_dishes`, `offset`, `limit`, `has_more`, `next_offset` |
| Cart | `GET /api/cart` | `user` JWT | Active cart (lazy stale expiry at `CART_STALE_HOURS=24`) |
| Cart | `POST /api/cart/items` | `user` JWT | Add/set item (`mode="set", qty=0` removes; `replace_cart=true` replaces) |
| Cart | `DELETE /api/cart/items/{dish_id}` | `user` JWT | Remove single item |
| Cart | `DELETE /api/cart` | `user` JWT | Abandon/clear active cart |
| Group Orders | `POST /api/group-orders` | `user` JWT | Host creates/returns active shareable group order (`201`) |
| Group Orders | `GET /api/group-orders/active` | `user` JWT | Host's open group order or `null` |
| Group Orders | `GET /api/group-orders/{share_token}` | `user` JWT | View group order (`410` if expired/revoked) |
| Group Orders | `POST /api/group-orders/{share_token}/join` | `user` JWT | Join as participant (does not mutate personal cart) |
| Group Orders | `POST /api/group-orders/{share_token}/items` | `user` JWT | Add/update contribution in host's cart |
| Group Orders | `DELETE /api/group-orders/{share_token}/items/{dish_id}` | `user` JWT | Remove own contribution (host can remove any) |
| Group Orders | `POST /api/group-orders/{share_token}/revoke` | `user` JWT | Host revokes share link |
| Orders | `POST /api/orders/preview` | `user` JWT | Validate cart, create expiring `confirmation_id` |
| Orders | `POST /api/orders` | `user` JWT | Atomically consume `confirmation_id` and place order |
| Orders | `GET /api/orders` | `user` JWT | List user's orders newest-first (simulator advances lazily) |
| Orders | `GET /api/orders/{order_id}` | `user` JWT | Track single order (scoped to owner; `404` otherwise) |
| Orders | `POST /api/orders/{order_id}/cancel` | `user` JWT | Cancel if `PLACED` or `ACCEPTED` (closes once `PREPARING` begins); race-safe conditional update |
| Orders | `GET /api/orders/{order_id}/events` | `user` JWT | SSE stream pushing simulated status transitions |
| Chat / Genie | `POST /api/chat` | `user` JWT | Streaming LangGraph agent SSE (`text`, `tool_call`, `tool_result`, `preview`, `approval_required`, `done`, `error`); supports `request_id` idempotency. Per-account rate limit `CHAT_RATE_LIMIT` (default `60/minute`) |
| Chat / Genie | `GET /api/chat/context` | `user` JWT | Local meal period + optional cached WeatherAPI summary |
| Chat / Genie | `POST /api/chat/suggestions` | `user` JWT | Dynamic 2–4 follow-up suggestion chips. Own per-account budget `CHAT_SUGGESTIONS_RATE_LIMIT` (default `120/minute`) |
| Chat / Genie | `POST /api/chat/feedback` | `user` JWT | Thumbs up (`+1`) / down (`-1`) feedback (`201`) |
| Voice | `POST /api/chat/transcribe` | `user` JWT | In-memory STT (Groq Whisper → Gemini, Roman-script Hinglish) |
| Voice | `POST /api/chat/tts` | `user` JWT | Optional server-side Gemini TTS WAV audio (default: browser TTS) |
| Maps | `GET /api/maps/search` | `user` JWT | Address/locality autocomplete for the map picker (`q`, optional `city`, `limit` 1–10). Proxies the geocoder so the server key stays backend-only; returns `[]` rather than an error when the provider is unavailable |
| Maps | `GET /api/maps/reverse` | `user` JWT | Resolve `lat`/`lng` to a readable address (`null` when unknown) |

---

## 3. Registered MCP Tools (9 Tools)

None of the tools accept `user_id`. All execute strictly as the authenticated JWT subject via `run_for_current_user` (per-user rate limit `MCP_RATE_LIMIT`, default `120/minute`, backed by Upstash Redis with in-memory fallback).

| Tool | Annotations | Input Parameters | Output Schema |
|---|---|---|---|
| `search_restaurants` | read-only, idempotent | `city?`, `query?`, `cuisine?`, `max_price_inr?`, `min_rating?`, `max_eta_minutes?`, `min_spice?`, `max_spice?`, `veg_only=false`, `jain_only=false`, `open_only=false`, `limit=20` (1–120), `offset=0`, `max_dishes_per_restaurant=5` (1–50) | `MCPSearchResponse` (`city`, `total`, `offset`, `limit`, `has_more`, `next_offset`, `results[{restaurant, matching_dishes[], matching_dishes_total, hidden_for_safety}]`) |
| `get_menu` | read-only, idempotent | `restaurant_id` (e.g. `"R001"`), `include_unavailable=false`, `limit?` (1–200, omit for full menu), `offset=0` | `MCPMenuResponse` (`restaurant`, `dishes[]`, `hidden_for_safety`, `total_dishes`, `offset`, `limit`, `has_more`, `next_offset`) |
| `add_to_cart` | writes | `dish_id`, `qty=1`, `mode="add"\|"set"`, `replace_cart=false` (`mode="set", qty=0` removes line) | `MCPCartResponse` |
| `view_cart` | read-only, idempotent | *(none)* | `MCPCartResponse` |
| `clear_cart` | destructive, idempotent | *(none)* | `MCPCartResponse` |
| `preview_order` | writes | *(none)* | `MCPOrderPreviewResponse` (`confirmation_id`, `cart_id`, `items[]`, totals `*_inr`, `eta_minutes`, `address_snapshot`, `requires_ack`, `exceeds_budget`, `warnings[]`, `expires_at`) |
| `place_order` | destructive | `confirmation_id`, `ack_high_value=false`, `idempotency_key?` | `MCPOrderResponse` (`id`, `status`, totals `*_inr`, `eta_minutes`, `items[]`, `events[]`) |
| `track_order` | read-only, idempotent | `order_id` | `MCPOrderResponse` |
| `cancel_order` | destructive | `order_id` | `MCPCancelOrderResponse` (`id`, `status`, `cancelled_at`, `message`) |

### Confirmation & Safety Rules Enforced in Code

- **Diet & Allergens:** `any` / `nonveg` / `eggetarian` / `veg` / `jain` (`any` never clears allergens). Canonical allergens (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`), aliases, custom tokens, and dish-name keyword scan are enforced in `search_restaurants`, `get_menu`, `add_to_cart`, `preview_order`, and re-checked inside `place_order`.
- **City Restriction:** Browse/search supports all 6 cities; cart/preview/place strictly restrict ordering to the user's saved address city (`RESTAURANT_OUT_OF_CITY`).
- **Closed Restaurants:** `is_open=false` (and optional overnight clock window when `ENFORCE_OPEN_HOURS=true`) blocks `add_to_cart`, `preview_order`, and `place_order`.
- **Quantity Limits:** `MAX_QTY_PER_LINE=15` (1–15 allowed per item; >15 returns `QTY_LIMIT_EXCEEDED`), `MAX_QTY_PER_CART=50`.
- **High-Value Confirmation:** `HIGH_VALUE_PAISE=200000` (₹2,000, **strict `>`**). Totals strictly above ₹2,000 require `ack_high_value=true` on `place_order`.
- **Single-Use Confirmation Ticket:** `preview_order` creates a DB row expiring in `CONFIRM_TTL_SECONDS=300` bound to a SHA-256 `cart_hash` of `(restaurant_id, sorted items, delivery address)`. `place_order` consumes it atomically (`UPDATE ... WHERE consumed_at IS NULL AND expires_at > now()`) and enforces DB `UNIQUE(confirmation_id)` on `orders`.
- **Double-Call Safety:** Reusing `confirmation_id` returns `CONFIRMATION_USED`; passing a matching `idempotency_key` returns the existing order without creating a duplicate.
- **Cross-User Isolation:** Wrong-user `confirmation_id` returns `CONFIRMATION_INVALID`; wrong-user `order_id` on `track_order` or `cancel_order` returns `NOT_FOUND` (no existence leak).
- **Cancellation Window:** `cancel_order` succeeds only while the order is `PLACED` or `ACCEPTED`; once `PREPARING` begins (or for `OUT_FOR_DELIVERY`, `DELIVERED`, already `CANCELLED`) it returns `ORDER_NOT_CANCELLABLE`.
- **Active-Order Cap:** `place_order` returns `ORDER_LIMIT_EXCEEDED` when the user already holds `MAX_ACTIVE_ORDERS=3` active orders.
- **Guardrails on chat + tool data:** `check_chat_message` refuses prompt-injection/off-topic input, `sanitize_tool_payload` scrubs instruction-like strings from untrusted tool results, and `validate_assistant_output` checks order/allergen/availability claims against the turn's actual tool results. Denials emit structured guardrail events (`code`, `severity`, `layer`, `surface`, `latency_ms`).

---

## 4. Structured Error Codes & HTTP Statuses

| Code | HTTP | Meaning |
|---|---|---|
| `UNAUTHORIZED` | 401 | Missing, invalid, expired, or wrong-kind JWT |
| `FORBIDDEN` | 403 | Action not permitted (e.g. `EVAL_ENABLED=false` or unregistered user) |
| `PROFILE_INCOMPLETE` | 403 | Missing `name`, `city`, `address`, or `diet` |
| `NOT_FOUND` | 404 | Unknown resource or resource owned by another user |
| `CONFIRMATION_INVALID` | 404 | Unknown or wrong-user `confirmation_id` |
| `CONFIRMATION_EXPIRED` | 410 | Past `expires_at` (`CONFIRM_TTL_SECONDS`) |
| `CONFIRMATION_USED` | 409 | Already consumed by a prior `place_order` |
| `CONFIRMATION_CART_CHANGED` | 409 | Cart or delivery address changed after `preview_order` |
| `HIGH_VALUE_ACK_REQUIRED` | 409 | Total strictly `>` ₹2,000 without `ack_high_value=true` |
| `RESTAURANT_CLOSED` | 409 | Closed restaurant cannot accept orders |
| `RESTAURANT_OUT_OF_CITY` | 409 | Restaurant outside user's saved delivery city |
| `DISH_UNAVAILABLE` | 409 | Dish marked unavailable |
| `CART_RESTAURANT_MISMATCH` | 409 | Active cart belongs to a different restaurant |
| `ORDER_NOT_CANCELLABLE` | 409 | Status is `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, or `CANCELLED` |
| `ORDER_LIMIT_EXCEEDED` | 409 | User already has `MAX_ACTIVE_ORDERS=3` active orders |
| `CART_EMPTY` | 400 | Cannot preview or place an empty cart |
| `ALLERGEN_CONFLICT` | 422 | Dish contains blocked allergen (declared or name scan) |
| `DIET_CONFLICT` | 422 | Dish conflicts with user's diet rule |
| `QTY_LIMIT_EXCEEDED` | 422 | Exceeds `MAX_QTY_PER_LINE=15` or `MAX_QTY_PER_CART=50` |
| `VALIDATION_ERROR` | 422 | Schema / parameter validation failure |
| `RATE_LIMITED` | 429 | Per-IP, per-account, or provider rate limit exceeded (see headers below) |
| `LLM_QUOTA_EXHAUSTED` | — (SSE `error`) | The AI provider's quota is exhausted |
| `AMBIGUOUS_DISH_RESTAURANT` | — (tool error) | Same dish name shown from 2+ restaurants; ask which one before adding |
| `SEARCH_LIMIT_REACHED` | — (tool error) | `MAX_SEARCH_CALLS_PER_TURN=4` searches already used in this turn |
| `PROMPT_INJECTION` | 422 | Chat input matched a prompt-injection / jailbreak pattern (refused before the model) |
| `OFF_TOPIC_REQUEST` | 422 | Chat message is unrelated to Twiggy food ordering |
| `APPROVAL_INVALID` | 409 | Approval resume missing `action` / `action_id`, or mismatched |
| `INVALID_TOOL_ARGUMENTS` | 422 | Agent called a tool with arguments that failed schema validation |
| `UNSUPPORTED_CLAIM` | — (output guard) | Assistant reply claimed an order/allergen/availability fact without tool evidence; replaced with a safe fallback |
| `PARTIAL_EXECUTION` | — (SSE `error`) | A mutating tool succeeded before the turn failed; check cart/orders before retrying |

### Rate Limits, Headers & Retry Hints

- **Budgets:** `MCP_RATE_LIMIT` (`120/minute`, keyed by user id), `CHAT_RATE_LIMIT` (`60/minute`, per account, keyed by user id — a new thread does not reset it) and `CHAT_SUGGESTIONS_RATE_LIMIT` (`120/minute`, independent so suggestions never consume the chat budget). `MCP_TOKEN_RATE_LIMIT`, `EVAL_RATE_LIMIT` (per IP) and the voice endpoints (`30/minute`) are unchanged.
- **Backend:** Redis fixed window when Upstash is configured, in-memory sliding window otherwise. The retry duration comes from the real Redis key TTL.
- **REST 429:** returns `Retry-After`, `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Window` (all exposed via CORS) plus `details.retry_after_seconds`, `details.limit`, `details.window_seconds`, `details.scope` (`account` | `ip` | `provider`).
- **MCP `RATE_LIMITED`:** the same details are inside the JSON-RPC tool error, so clients know when to retry.
- **SSE provider errors:** classified as `RATE_LIMITED`, `LLM_QUOTA_EXHAUSTED`, `AGENT_ERROR` or `STREAM_ERROR`. Raw provider text, API keys and stack traces are never sent to the client — they are logged server-side only. `retry_after_seconds` is included only when the provider actually sent a `Retry-After`.

---

## 5. Connecting MCP Clients

### MCP Inspector (verified protocol `2025-03-26`)
```bash
npx @modelcontextprotocol/inspector
```
- **Transport:** `Streamable HTTP`
- **URL:** `http://localhost:8000/mcp` (or `https://<your-host>/mcp`)
- **Header:** `Authorization: Bearer <token>`

### Claude Desktop / Cursor (`mcp.json`)
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://<your-host>/mcp",
      "headers": {
        "Authorization": "Bearer <token>"
      }
    }
  }
}
```

### VS Code (`.vscode/mcp.json`)
```json
{
  "servers": {
    "twiggy-genie": {
      "type": "http",
      "url": "https://<your-host>/mcp",
      "headers": {
        "Authorization": "Bearer <token>"
      }
    }
  }
}
```

### Quick Verification
```bash
cd backend
uv run python -m scripts.smoke_test --base-url http://localhost:8000 --token <token>
uv run python -m evals.adversarial_test --base-url http://localhost:8000
```
