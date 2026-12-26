# Twiggy Genie MCP Server (`/mcp`)

- **Transport:** Remote Streamable HTTP (stateless mode)
- **Endpoint:** `POST /mcp`
- **Auth:** `Authorization: Bearer <token>` (HS256 JWT linked to a registered user from `POST /api/auth/firebase` or `POST /api/auth/mcp-token`)
- **Currency:** Tool inputs and outputs use rupees (`*_inr`); internal storage and REST use paise.

## Get a User-Linked MCP Token

Sign in to get a user JWT via `POST /api/auth/firebase`, complete your profile (`name`, `city`, `address`, `diet`), and exchange it for an MCP bearer token:

```bash
curl -s -X POST https://<your-host>/api/auth/mcp-token \
  -H "Authorization: Bearer <user-jwt>"
```

Response:
```json
{
  "token": "<mcp-jwt>",
  "token_type": "bearer",
  "user_id": "<uuid>",
  "expires_at": "2026-12-27T10:00:00Z",
  "expires_in_seconds": 86400
}
```

## Registered Tools

| Tool | Type | Purpose |
|---|---|---|
| `search_restaurants` | read-only | Search restaurants & safe dishes by city, query, cuisine, price (`max_price_inr`), rating, ETA, spice, veg/jain, open-only |
| `get_menu` | read-only | Return one restaurant's menu (e.g. `R001`), hiding unsafe dishes and reporting `hidden_for_safety` |
| `add_to_cart` | writes | Add (`mode="add"`) or set (`mode="set"`) dish qty; enforces allergen, diet, closed, mismatch, and qty guardrails |
| `view_cart` | read-only | Active cart lines, INR totals, ETA, budget/high-value flags, and safety warnings |
| `clear_cart` | destructive | Clears all items from the authenticated user's active cart |
| `preview_order` | writes | Validates cart and returns summary + single-use expiring `confirmation_id` |
| `place_order` | destructive | Atomically consumes `confirmation_id`, re-checks guardrails, and places the order (`ack_high_value=true` required above ₹2,000) |
| `track_order` | read-only | Advances the lazy simulator and returns status, ETA, and timeline events |
| `cancel_order` | destructive | Cancels when lifecycle allows (`PLACED`, `ACCEPTED`, `PREPARING`) |

## Structured Error Codes

On refusal or failure, tools return `isError: true` with JSON text:

```json
{"error": {"code": "ALLERGEN_CONFLICT", "message": "...", "details": {}}}
```

Common codes: `UNAUTHORIZED`, `ALLERGEN_CONFLICT`, `DIET_CONFLICT`, `RESTAURANT_CLOSED`, `DISH_UNAVAILABLE`, `CART_EMPTY`, `CART_RESTAURANT_MISMATCH`, `QTY_LIMIT_EXCEEDED`, `HIGH_VALUE_ACK_REQUIRED`, `CONFIRMATION_INVALID`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_USED`, `CONFIRMATION_CART_CHANGED`, `ORDER_NOT_CANCELLABLE`, `NOT_FOUND`, `RATE_LIMITED`.

## Connect Real Clients

### MCP Inspector
```bash
npx @modelcontextprotocol/inspector
```
- Transport: **Streamable HTTP**
- URL: `http://localhost:8000/mcp` (or `https://<your-host>/mcp`)
- Header: `Authorization: Bearer <token>`

### Claude Desktop / Cursor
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
