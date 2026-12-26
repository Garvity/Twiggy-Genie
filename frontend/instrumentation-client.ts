/**
 * Next.js 16 client-side observability entrypoint.
 *
 * Correlation headers (`X-Request-Id` and W3C `traceparent`) are always attached
 * by `frontend/lib/telemetry.ts` inside `api.ts` and `sse.ts` so every browser
 * action correlates end to end with backend Logfire traces.
 *
 * Browser RUM (`@pydantic/logfire-browser`) is intentionally not installed yet
 * because the current latest release (`0.44.3`) requires `@opentelemetry/api <1.10.0`,
 * which conflicts with `firebase@13.5.1` (`@opentelemetry/api@1.10.0` via
 * `@firebase/crashlytics@0.2.1`). Once `@pydantic/logfire-browser` supports
 * `@opentelemetry/api@1.10.0`, install it and uncomment the setup below using
 * a restricted Frontend Application token from Logfire UI -> Frontend -> Applications
 * (never the backend `.logfire` write token):
 *
 *   import * as logfire from '@pydantic/logfire-browser'
 *   import { getNormalizedRouteTemplate } from '@/lib/telemetry'
 *
 *   const baseUrl = process.env.NEXT_PUBLIC_LOGFIRE_BASE_URL?.trim()
 *   const token = process.env.NEXT_PUBLIC_LOGFIRE_TOKEN?.trim()
 *   if (baseUrl && token) {
 *     logfire.configureFrontend({
 *       baseUrl,
 *       token,
 *       rum: {
 *         session: {
 *           getRouteName: () => getNormalizedRouteTemplate(window.location.pathname),
 *         },
 *       },
 *     })
 *   }
 */
export {};
