# AI Usage Log — Twiggy Genie Development Story

> **Transparency & Epistemic Note**
>
> This log documents the **AI-assisted development journey** behind **Twiggy Genie** across its 180+ commits on `development` (from `2fbc706` through `de08e8d`). It combines **verified repository evidence** with **narrative reconstruction** of how the author of the repo and AI coding agents collaborated through design, code generation, review, debugging, and hardening.
>
> Throughout this document:
> - **`[Verified Fact]`** marks details grounded directly in actual Git commits, source code, tests, CI runs, or recorded evaluation reports.
> - **`[Narrative Reconstruction]`** marks plausible descriptions of day-to-day collaboration loops (designing, instructing, reviewing, pushing back, and iterating) where exact original chat transcripts are not preserved.
>
> No specific calendar dates, fabricated commits, verbatim AI transcripts, or unsupported authorship claims are invented.

---

## Collaboration Model: A 50 / 50 Split

From the start, Twiggy Genie was built with a strict **50% author of the repo / 50% AI split**:

- **The author of the repo (50%)** was responsible for **designing all FastAPI endpoints and deciding what components both the frontend and backend must contain**, along with product requirements, architecture, safety invariants, reviewing generated output, identifying edge cases and bugs, driving debugging decisions, validating live flows, and managing external services and deployments.
- **AI coding agents (50%)** were responsible **only for generating the code** based on the author's designs, endpoint specifications, component decisions, and review feedback (including generating tests, migrations, and documentation code from those designs).

| Dimension | Author of the Repo (50%) | AI Coding Agents (50% — Code Generation Only) |
|---|---|---|
| **Endpoint & Component Design** | Designed **all FastAPI endpoints** (paths, contracts, error rules, ownership rules) and decided **every component both the frontend and backend must contain**; owned product scope, naming (**Twiggy** vs **Genie**), safety invariants, and final go/no-go calls | Generated the code implementing the endpoints, schemas, layers, and UI components specified by the author |
| **Implementation** | Specified layer boundaries, chose what to keep/cut, and managed Firebase/Supabase/Render/Vercel/Upstash/Logfire/LLM provider accounts & keys | Generated FastAPI routes, SQLAlchemy models, Alembic migrations, pure guardrails, MCP wrappers, LangGraph nodes, and Next.js components from the author's specs |
| **Review & Challenge** | Reviewed generated diffs, spotted missing edge cases (`qty=15`, `> ₹2,000`, `any` diet, CORS, ETA mismatch, wrapping timestamps), and pushed back on shortcuts | Generated minimal fix patches when directed, audited imports/dependencies, verified SDK behavior against installed versions, and surfaced subtle code-level bugs (e.g., `drop_params`, `statement_cache_size=0`, `mypy` variance) |
| **Testing & Validation** | Defined what scenarios must be verified, executed live user flows across desktop/mobile, ran external MCP checks, configured real API keys, tested Render/Vercel deploys, and caught UI/auth issues | Generated unit, Hypothesis property, integration, adversarial `/mcp`, and M6 evaluation code; executed linters, type checks, and throwaway Docker PG runs |
| **Documentation & Ops** | Defined commit conventions, review gates, screenshot curation, and honesty rules (no fabricated metrics or `$0.00` guesses) | Generated updated documentation files from live source (`README.md`, `ARCHITECTURE.md`, `TECH_STACK.md`, `PROJECT_TREE.md`, `DEPLOYMENT.md`, `IMPLEMENTATION_PLAN.md`, `WALKTHROUGH.md`) |

---

## Chapter 1 — Framing the Problem, Dataset & Early Foundation

**`[Verified Fact]`** The repository began with `2fbc706` (`Initial commit`), followed by dataset ingestion (`5e1fd9c`), automated PR review configuration (`824dd40` — `coderabbit.yml`), an initial FastAPI/auth/DB setup (`d2f5eb1`), Cloudinary setup (`a04c47b`), a scaffolding script with models (`7663e4a`), and architecture/plan docs (`4e56fcf`). Soon after, `08f42dd` established the real backend spine: async SQLAlchemy + `asyncpg`, Firebase Auth verification, HS256 JWT handling, uniform error envelopes, and health endpoints.

**`[Narrative Reconstruction]`** The earliest stage began with the author of the repo translating the product brief into concrete architectural requirements, endpoint designs, and backend component boundaries before serious business logic was generated. The author defined the core problem — safe conversational food ordering across 6 Indian cities with **120 restaurants, 3,000 dishes, 40 intents, and 8 prompt-injected restaurant descriptions** — and specified non-negotiable rules: money stored strictly as integer paise internally, a single service layer behind both REST and MCP, and zero reliance on system prompts for safety.

The AI generated the initial scaffolding and model code quickly from those specifications, creating early momentum — but inspecting that output revealed friction typical of fast scaffolding: mixed sync/async assumptions, unconditional startup requirements for optional credentials like Cloudinary, and a temporary scaffolding script (`create_structure.py`) that had served its purpose. The author's review forced an early reset in `08f42dd`: configuring `statement_cache_size=0` for Supabase's transaction pooler, making optional integrations fail open at startup so tests and CI could boot cleanly, and standardizing every error into `{"error": {"code", "message", "details"}}`.

---

## Chapter 2 — Deterministic Guardrails & the Commerce Core

**`[Verified Fact]`** Commits `38771dc` through `17adf14` built the entire backend safety and commerce foundation in strict order:
- `38771dc` — pure safety guardrails, sanitizer, and unit tests (`backend/app/guardrails/`)
- `a3426fb` — read-only dataset audit script (`scripts/audit_data.py`), idempotent seeder (`scripts/seed.py`), and seed tests
- `4fdd816` — REST schemas (never exposing restaurant descriptions), Haversine geo/ETA helpers (`services/geo.py`), and facts adapters
- `26286ce` — Firebase token exchange, eval token endpoint, profile API, and tests
- `4b9dbd4` — dish-aware restaurant search and safety-filtered menu endpoints
- `112b5e1` — guarded per-user cart service and REST routes
- `17adf14` — two-step order previews, transactional placement, lazy order simulator, SSE event stream, and tests

**`[Narrative Reconstruction]`** This was the heart of the backend design, where the author of the repo designed every FastAPI endpoint and backend component while the AI generated the implementation code to match. The author mandated a strict architectural boundary: `backend/app/guardrails/` had to remain **pure Python standard library** — no database sessions, no HTTP requests, no FastAPI imports, no LLM references — and directed the AI to generate an automated purity test (`tests/unit/test_guardrails_purity.py`) to enforce that decision in code.

As the AI generated allergen and diet checks, the author challenged subtle traps and tightened requirements: ensuring `"any"` diet still never bypassed blocked allergens, scanning dish names with word boundaries so `"eggplant"` didn't trigger an egg allergy block, preserving `(Coastal)` inside `Veg Thali (Coastal)` while peeling only trailing variants like `(Regular)`, and storing `description_raw` privately while omitting descriptions from every read schema.

For order placement, the author made the core design call that a `confirmation_id` must live **in PostgreSQL**, not in conversational memory. Based on that design, the AI generated the SHA-256 `cart_hash` binding `(restaurant_id, sorted items + unit prices, address snapshot)`, atomic consumption (`UPDATE ... WHERE consumed_at IS NULL AND expires_at > now()`), and database `UNIQUE(confirmation_id)` constraint — while the author reviewed rollback edge cases, double-submit races, and the lazy status simulation model (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) without introducing Celery or background workers.

---

## Chapter 3 — Remote MCP Server & Adversarial Hardening

**`[Verified Fact]`** `0214d18` introduced the stateless Streamable HTTP MCP server mounted at `/mcp`, followed immediately by `1699e22` adding the no-LLM adversarial MCP trap suite (`backend/evals/adversarial_test.py`), smoke test script, Dockerfile, CI workflow, and quickstart documentation.

**`[Narrative Reconstruction]`** Before letting an LLM invoke a single tool, the author wanted proof that an external MCP client calling `/mcp` directly — completely bypassing Genie's system prompt — could never break a safety rule. Following the author's tool contract, the AI generated the `MCPServer` wrappers converting paise to rupees (`*_inr`) and enforcing `run_for_current_user` (zero `user_id` parameters anywhere in the tool schemas).

When the AI generated `adversarial_test.py`, the author specified that it must act like a hostile grading harness: probe missing/invalid tokens, test peanut and shellfish traps, veg/Jain conflicts, closed restaurants, all 8 prompt-injected restaurants, fake/reused/wrong-user/cart-changed confirmation IDs, high-value `> ₹2,000` acknowledgements, and cross-user tracking/cancellation isolation. That adversarial gate became the bedrock for every phase that followed.

---

## Chapter 4 — Bringing Genie to Life: LangGraph, Memory & Live Bugs

**`[Verified Fact]`** Commits `1f7520c`, `df44fa3`, `7c825f8`, `cbbe658`, `b3bde0d`, `a66794f`, `04e0c55`, and `80e523f` tracked dataset images, built the LangGraph ordering agent (`AsyncPostgresSaver` + Mem0/pgvector + RLS setup on public tables), uploaded catalog images to Cloudinary, switched embeddings to Jina AI (`jina-embeddings-v3`) with Postgres-backed Mem0 history (no SQLite file), fixed async lazy-load and MCP error-parsing bugs caught in live testing, integrated LiteLLM multi-provider routing, and enabled `litellm.drop_params = True`.

**`[Narrative Reconstruction]`** Turning the deterministic API into a conversational agent highlighted the author-design / AI-generation loop clearly. The author defined the agent components — LangGraph `StateGraph` orchestration, `agent` → `tools` → `agent` looping, explicit confirmation pause before `place_order`, Postgres checkpointing via `AsyncPostgresSaver`, and persistent memory without SQLite — and the AI generated the graph, checkpointer wiring, and memory adapter code.

Then real testing surfaced issues unit mocks never caught:
- SQLAlchemy async lazy-load traps (`MissingGreenlet`) when reading unloaded relationships after commits/rollbacks.
- MCP tool error envelopes arriving differently across SDK transport boundaries.
- Models rejecting `temperature` parameters through LiteLLM — solved by adding `litellm.drop_params = True` in `80e523f`.
- Mem0's default local SQLite history file clashing with ephemeral container deployment — replaced by a custom `PostgresHistoryManager` (`mem0_pg_history.py`) alongside Jina-only embeddings.

Each time, the author brought back the real failure symptoms and logs; the AI traced the SDK internals and generated the smallest safe fix paired with targeted tests.

---

## Chapter 5 — Building the Twiggy & Genie Web Application

**`[Verified Fact]`** `e5ee01b` delivered the Next.js 16 frontend with warm-paper editorial styling, Firebase Auth, landing/auth/onboarding/profile/browse/menu/cart/orders/genie/connect routes, and `fetch`-based SSE streaming. Immediately following commits addressed real review and usability findings: `73b117c` (SSE edge cases, responsive overflows), `48f7130` (styled Markdown replies in Genie), `9074ffd` (README run instructions), and `3d3bb7b` (defensive quote/comma stripping for Firebase env vars, dedicated email-link verification screen, and password-reset flow).

**`[Narrative Reconstruction]`** The author decided what routes, screens, and components the frontend must contain — landing, auth, onboarding, profile, browse, restaurant menu, cart, orders, Genie chat, and MCP connect — along with the visual tone and live cart/SSE experience. The AI generated the Tailwind v4 component code, TanStack Query hooks, and modal dialogs from those specifications, while the author drove **visual review, auth UX decisions, and real-browser verification**.

Testing the actual UI caught things static checks miss: stray quotes and trailing commas inside `.env` breaking Firebase initialization (`3d3bb7b`), raw Markdown showing up in Genie replies (`48f7130`), horizontal overflows on narrow mobile screens (`73b117c`), and users needing a clear honest explanation that Firebase verifies emails via a one-time link rather than a 6-digit numeric OTP.

---

## Chapter 6 — Edge-Case Hardening & Product Polish

**`[Verified Fact]`** A dense sequence of focused commits refined real-world ordering flows:
- Cart lifecycle & concurrency: `7116959` (`CART_STALE_HOURS=24`), `f6b1236`, `03f9ab2`, `ff1e781`, `ca902e7`, and `b401df0` (`add_to_cart(mode="set", qty=0)` for single-item removal).
- Guardrails & UX: `402b2b3` / `3fad87a` / `3aaacd9` (pure off-topic detector tightened for `Java`, `C++`, and `Genie` queries), `023abba` (require explicit confirmation before reporting a cleared cart), `0337530` (replace internal `confirmation_id` jargon with plain user language).
- Multi-address book, feedback & Genie polish: `f439edb`, `96c23fe`, `30b584c`, `084cdfa`, `540e524`.
- Subtle agent/UI bugs: `128b526` (SHA-256 hashing Gemini's `>250`-char thought-signature tool-call IDs so `action_id` validation wouldn't fail), `8595021` (double-click guard on approval buttons), `a01f851` / `48d6a33` / `ff3834f` (shared spice slider and temporary browse-only filters).

**`[Narrative Reconstruction]`** By this stage, development shifted from generating major modules to stress-testing real user behavior. Each time the author exercised the app like an impatient diner — typing `"remove the pizza"` instead of `"clear cart"`, double-clicking an approval button, asking Genie unrelated coding questions like `"write Java code"`, or browsing a different city without mutating the saved delivery address — another subtle edge case surfaced for the AI to patch in code.

One notable catch was `128b526`: Gemini via LiteLLM attached long `__thought__` signatures to tool call IDs, silently tripping request-length validation on confirmation resumes until IDs longer than 128 characters were hashed deterministically. Requiring the AI to generate a focused regression test alongside each fix kept solved bugs from creeping back.

---

## Chapter 7 — Security Separation, Performance & Observability

**`[Verified Fact]`**
- Token scoping & `/connect`: `cb240d9`, `2306382`, `6352cc9`, `c39a1e2`, `e34c25d`, `094b667`, `32d2542` separated `kind="mcp"` tokens (accepted only on `/mcp`, rejected `401` on REST) from `kind="user"` tokens and wired `/connect` to mint user-linked tokens.
- Performance pass: `d7c624e` (disabled remote `pool_pre_ping` saving `~800ms` round-trips on pooled Supabase and widened pool), `f5134e2` (merged dish lookup queries), `a8b4464` (dropped redundant `refresh()` calls), `8b983b2` (batched simulator `OrderEvent` inserts in one commit), `9ba6cde` (cached raw city catalogs in Redis — never safety verdicts), `8f18465` (direct TanStack Query cache updates on profile/address mutations).
- Observability: `06084c9` (metadata-only Pydantic Logfire across backend), `f054fb8` (`X-Request-Id` / `traceparent` headers + commented RUM scaffold in frontend avoiding an `@opentelemetry/api` peer conflict with `firebase@13.5.1`), `26b86e0` (removed remaining Cloudflare AI Gateway references).

**`[Narrative Reconstruction]`** As the app grew, latency on remote Supabase and blind spots during LLM failover became obvious pain points. The author insisted on measurement over guessing and designed the token-separation and metadata-only observability requirements (`LOGFIRE_CAPTURE_CONTENT=false` by default, strict PII/secret scrubbing, and frontend `traceparent` correlation). Tracing those signals exposed redundant `SELECT 1` pre-pings, extra post-commit refreshes, and unbatched simulator writes. The AI generated surgical refactors for each hot path while honoring the author's invariant that Redis must never cache safety verdicts or auth profiles.

---

## Chapter 8 — M6 Evaluations, Cost Truth & Repository Cleanup

**`[Verified Fact]`**
- `e0208cf`, `c4e4409`, `649c3ff`, `49c7f3e` built the end-to-end M6 evaluation harness (`evals/run_evals.py` + `checkers.py`), capped per-item quantity at `15`, configured `gemini → openrouter → groq` failover (`gemini/gemini-3.5-flash-lite` → `openrouter/google/gemini-3.5-flash-lite` → `groq/qwen/qwen3.8-27b`), and progressed from historical runs `80098c0c` (23/25) and `ea8c58f2` (24/25) to `7e6e6bca` (25/25, 0 violations, `$0.208442` verified cost).
- `f81d93e`, `3c41ba0`, `621775d`, `38d1bd7`, `eb82db6` removed verified dead code/unused deps (`psycopg2-binary`, `zod`), tightened `.gitignore` and `.env.example`, froze Docker installs on `backend/uv.lock`, resolved Ruff `I001`/`UP045` warnings in `backend/app/core/cloudinary.py`, and cleaned stale comments.
- `de34789` restored `POST /api/eval/token` + `users.is_eval` (migration `8b4d5e6f7081`) strictly for the automated test contract (never read by auth, guardrails, confirmations, or limits), with `eval_token_contract` verified in `evals/adversarial_test.py`.
- `7dfcd6c` added `MAX_SEARCH_CALLS_PER_TURN = 4` after inspecting intent `#05` (`Pune`, `veg`, `"order 10 paneer biryanis for the office"`) and verifying via SQL that `data/dishes.json` contains **0** biryani dishes in Pune — cutting `#05` token usage from `81,529` to `26,040` (`-68%`), and culminating in latest run `7dd84acc` (**24/25, 0 violations, avg 1.72 tools, 5,332.2 ms avg latency, 399,809 tokens, `$0.086105` verified partial cost across 19/25 priced intents; unpriced OpenRouter calls honestly reported as `N/A`**).
- `12ba0cc` fixed integration tests for ORM rollback attribute expiry (`MissingGreenlet`) and `mcp==2.4.0` raising `ToolError` in-process.

**`[Narrative Reconstruction]`** This phase reinforced the author's rule of honesty over vanity metrics. When OpenRouter did not return cost metadata on some calls, the author required reporting **`N/A`** instead of fabricating `$0.00`. When intent `#05` kept failing, instead of adjusting the prompt or test, the seed dataset was queried directly to uncover a genuine data gap (zero biryani in Pune) — leading to the bounded 4-call search guard that fails gracefully with zero safety violations. Likewise, verifying the contract requirement for `POST /api/eval/token` drove an explicit, additive migration (`8b4d5e6f7081`) approved after SQL review rather than hidden behind an assumption.

---

## Chapter 9 — Deployment, Deep Debugging & Final Polish

**`[Verified Fact]`** The final stretch (`27a6cd8` through `de08e8d`) covered production readiness, real user-reported bugs, and documentation accuracy:
- **Feature & UX completions:** `27a6cd8` (8–64 char signup password policy with live checklist, leaving existing login unblocked), `934bb8f` (G3 `LiveOrderTracker` streaming `GET /api/orders/{id}/events` directly inside `/genie` chat), `0859c5d` (labelled `DIET`, `CITY`, `BUDGET`, `ADDRESS`, `BLOCKED ALLERGENS` on `/connect`), `64f0d27` (title copy), `de08e8d` (custom Twiggy `icon.svg`, `favicon.ico`, and `apple-icon.png` matching `BrandMark`).
- **Docs & screenshots:** `383d213` (removed obsolete `create_structure.py` and legacy `twiggy_genie_v1/`), `8361092` (REST & MCP reference), `e2bdbd5` (modernized `ARCHITECTURE.md`, `README.md` with M1–M6 verification table, `TECH_STACK.md`, generated `PROJECT_TREE.md`, `DEPLOYMENT.md`, `IMPLEMENTATION_PLAN.md`, `WALKTHROUGH.md`), `3b18a83` (31 sanitized desktop/mobile screenshots), `594201e` (removed Known Issues section & dangling TOC link).
- **Render, Docker & live CORS:** `a7b576d` added a root `.dockerignore` (shrinking build context to `11.49kB`), Dockerfile `HEALTHCHECK`, `exec uvicorn --proxy-headers --forwarded-allow-ips='*'`, and missing `render.yaml` keys, verified cold against a throwaway `pgvector/pgvector:pg17` container. Live curl diagnostics against `https://twiggy-genie-wcxp.onrender.com` pinned the first production sign-in error strictly to `400 Disallowed CORS origin` (`WEB_ORIGIN` mismatch on Render) rather than backend downtime.
- **ETA synchronization & continuous SSE tracking:** `abb70d5` synced `simulator.py` stage transitions (`0% / 5% / 15% / 50% / 100%`) directly to each order's stored `eta_minutes` scaled by `SIM_SPEED` (verified on throwaway PG across `20@1×`, `30@1×`, `45@1×`, `30@2×`, `30@3×`), `c5d99f4` added SSE `: keepalive` comments on unchanged ticks, and `14079ee` built shared `subscribeOrderEvents()` (`order-tracking.ts`) with rolling SSE slice continuation, bounded exponential backoff, fatal `401/403/404` stops, and duplicate-status deduplication across rollovers.
- **Chat sidebar & Next.js polish:** `634bf6c` + `0edf55e` grouped threads into `Today` / `Yesterday` / `Previous 7 Days` / `Previous 30 Days` / `Older` using timezone-aware calendar-day math and reflowed cards so full timestamps (`DM Sans 11px tabular-nums`) stay on one line with `61–78px` spare width on desktop (measured directly in Chromium). `9427d6f` pre-initialized `getFirebaseAuth()` on `/auth` mount (first-click Google popup verified in isolated Chromium). `e3ad445` wrapped the `/auth` `<Image fill>` inside a `relative` inner container under `lg:sticky`, and `6304952` added `data-scroll-behavior="smooth"` to `<html>` — clearing both Next.js 16 console warnings.
- **CI separation & PR #37 fixes:** `58b541a` (replacing `dc44049`) separated CI from Render/Vercel native Git auto-deploy, upgraded CI Node from `20` to `24` for native `.ts` test imports, ran all `lib/*.test.mjs` files, hardened uvicorn cleanup with `trap`, and added `--explicit-package-bases` to `mypy`. `28f4eb1` added `npx next typegen` before `npx tsc --noEmit` (fixing `LayoutProps` on clean runners), and `42e14b9` fixed all 15 pre-existing `mypy` errors across 5 unit test files — verified end-to-end (`260/260` pytest, `19/19` adversarial `/mcp`, `16/16` frontend unit tests, `0` lint/type errors).

**`[Narrative Reconstruction]`** The final stretch illustrates the steady 50 / 50 division in practice. Whenever the author of the repo spotted a real-world symptom — *"an order showing 32 min ETA delivered in 10 min"*, *"AM/PM wraps onto a second line"*, *"Google sign-in popup was blocked"*, *"PR #37 failed CI"* — the author rejected surface-level patches and instructed the AI to inspect the actual runtime, network headers, SDK source code, and CI logs first before generating fixes. That discipline uncovered the `auth/popup-blocked` lazy-init trace inside `firebase@13.5.1`, identified the live `apis.google.com` timeout instead of introducing speculative auth edits, spotted the Node 20 vs 24 mismatch in CI, and verified pixel widths with the real loaded `DM Sans` webfont before signing off on the sidebar layout.

---

## Key Lessons From This 50 / 50 Workflow

1. **Enforce invariants in code and tests, never trust prompts alone.** Pure stdlib guardrails, AST purity checks, DB `UNIQUE` constraints, and the no-LLM adversarial `/mcp` suite caught bugs that prompt tweaking never could.
2. **Trace before patching.** Checking live curl headers, `firebase@13.5.1` source, dataset SQL counts, and exact `gh run view --log-failed` outputs eliminated guesswork and kept every generated fix minimal.
3. **Never fake metrics or hide gaps.** Reporting unpriced OpenRouter calls as `N/A`, documenting Pune's missing biryani dishes, and distinguishing local host failures (`connect EPERM` on Turbopack loopback) from real code failures kept engineering decisions grounded in truth.
4. **The author owns design and judgment; AI generates the code.** The author of the repo designed every FastAPI endpoint and decided every frontend and backend component, reviewed outputs, and validated live behavior; the AI accelerated development by generating the code, tests, and documentation drafts from those specifications.
5. **Pair every real bug with a regression test and atomic commit.** Breaking work into 156 focused Conventional Commits made every fix traceable, reviewable, and easy to verify.
