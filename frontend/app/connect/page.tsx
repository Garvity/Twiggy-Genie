"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Check,
  Copy,
  Eye,
  EyeOff,
  Loader2,
  Plug,
  ShieldCheck,
  Sparkles,
  Terminal,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/auth-provider";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { api, getBackendUrl } from "@/lib/api";
import {
  CANONICAL_ALLERGENS,
  DIET_OPTIONS,
  SUPPORTED_CITIES,
} from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import type { DietLiteral } from "@/lib/types";
import { cn } from "@/lib/utils";

const MCP_TOOLS = [
  { name: "search_restaurants", type: "read-only", desc: "Dish-aware search filtered by diet & allergens" },
  { name: "get_menu", type: "read-only", desc: "Menu of one kitchen (reports hidden_for_safety)" },
  { name: "add_to_cart", type: "writes", desc: "Add or set qty; enforces safety & mismatch rules" },
  { name: "view_cart", type: "read-only", desc: "Active cart lines, INR totals, ETA & flags" },
  { name: "preview_order", type: "writes", desc: "Returns single-use expiring confirmation_id" },
  { name: "place_order", type: "destructive", desc: "Consumes ticket; requires ack above ₹2,000" },
  { name: "track_order", type: "read-only", desc: "Advances lazy simulator & returns timeline" },
  { name: "cancel_order", type: "destructive", desc: "Cancels in PLACED, ACCEPTED, or PREPARING" },
] as const;

export default function ConnectPage() {
  const router = useRouter();
  const { setSessionToken } = useAuth();

  const [diet, setDiet] = useState<DietLiteral>("veg");
  const [allergens, setAllergens] = useState<string[]>(["peanut"]);
  const [city, setCity] = useState("Bengaluru");
  const [budget, setBudget] = useState(500);

  const [token, setToken] = useState<string | null>(null);
  const [showToken, setShowToken] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const backendUrl = getBackendUrl();
  const mcpUrl = `${backendUrl}/mcp`;

  const toggleAllergen = (id: string) => {
    setAllergens((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const handleGenerate = async () => {
    setError(null);
    setBusy(true);
    try {
      const parsedBudget = Number(budget);
      const safeBudget =
        Number.isFinite(parsedBudget) && parsedBudget >= 0 ? parsedBudget : 500;
      const res = await api.mintEvalToken({
        diet,
        allergens,
        city,
        budget: safeBudget,
      });
      setToken(res.token);
      setShowToken(false);
    } catch (err) {
      setError(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not mint MCP token." },
      );
    } finally {
      setBusy(false);
    }
  };

  const copyText = async (key: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((curr) => (curr === key ? null : curr)), 1600);
    } catch {
      setError({
        code: "CLIPBOARD_ERROR",
        message: "Clipboard access was blocked by your browser. Please select and copy manually.",
      });
    }
  };

  const displayToken = token ?? "<YOUR_TOKEN>";

  const claudeConfig = useMemo(
    () =>
      JSON.stringify(
        {
          mcpServers: {
            "twiggy-genie": {
              url: mcpUrl,
              headers: {
                Authorization: `Bearer ${displayToken}`,
              },
            },
          },
        },
        null,
        2,
      ),
    [mcpUrl, displayToken],
  );

  const curlSnippet = useMemo(
    () =>
      `curl -s -X POST ${backendUrl}/api/eval/token \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify({ diet, allergens, city, budget })}'`,
    [backendUrl, diet, allergens, city, budget],
  );

  const maskedToken = token
    ? `${token.slice(0, 14)}${"•".repeat(24)}${token.slice(-10)}`
    : "";

  const claudeConfigDisplay = useMemo(
    () =>
      JSON.stringify(
        {
          mcpServers: {
            "twiggy-genie": {
              url: mcpUrl,
              headers: {
                Authorization: `Bearer ${token ? (showToken ? token : maskedToken) : "<YOUR_TOKEN>"}`,
              },
            },
          },
        },
        null,
        2,
      ),
    [mcpUrl, token, showToken, maskedToken],
  );

  return (
    <AppShell>
      <div className="max-w-6xl mx-auto px-4 md:px-6 py-8 space-y-8">
        <header className="max-w-2xl space-y-2.5">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold uppercase tracking-wider">
            <Plug className="w-3.5 h-3.5" />
            Streamable HTTP · /mcp
          </span>
          <h1 className="font-headline font-bold text-[34px] sm:text-[42px] leading-tight">
            Connect any AI assistant
          </h1>
          <p className="text-[15px] leading-6 text-on-surface-variant">
            Mint an isolated per-user JWT from{" "}
            <span className="font-mono text-[13px] text-on-surface">
              POST /api/eval/token
            </span>{" "}
            and connect Claude Desktop, Cursor, or MCP Inspector directly to{" "}
            <span className="font-mono text-[13px] text-on-surface">{mcpUrl}</span>.
          </p>
        </header>

        <div className="grid lg:grid-cols-12 gap-7 items-start">
          {/* Left: Eval Profile Builder */}
          <section className="lg:col-span-5 min-w-0 rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-5 sm:p-6 space-y-5">
            <div>
              <h2 className="font-headline font-semibold text-[22px]">
                1. Configure sandbox user
              </h2>
              <p className="text-[12px] text-on-surface-variant mt-0.5">
                Every generated token creates a fresh isolated user with these exact guardrails.
              </p>
            </div>

            <div className="space-y-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                Diet lock
              </span>
              <div className="grid grid-cols-2 gap-2">
                {DIET_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setDiet(opt.id)}
                    className={cn(
                      "px-3 py-2 rounded-xl border text-[13px] font-semibold cursor-pointer transition-colors",
                      diet === opt.id
                        ? "bg-secondary-container text-on-secondary-container border-secondary paper-card-sm"
                        : "bg-surface-low border-outline-variant hover:border-border-ink",
                    )}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                Blocked allergens
              </span>
              <div className="flex flex-wrap gap-1.5">
                {CANONICAL_ALLERGENS.map((item) => {
                  const active = allergens.includes(item.id);
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => toggleAllergen(item.id)}
                      className={cn(
                        "px-3 py-1 rounded-full border text-[12px] font-semibold cursor-pointer",
                        active
                          ? "bg-error-container text-on-error-container border-error"
                          : "bg-surface-low border-outline-variant hover:border-border-ink",
                      )}
                    >
                      {item.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <label htmlFor="mcp-city" className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                  City
                </label>
                <select
                  id="mcp-city"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink text-[13px] font-semibold"
                >
                  {SUPPORTED_CITIES.map((c) => (
                    <option key={c.name} value={c.name}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <label htmlFor="mcp-budget" className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant block">
                  Budget (₹)
                </label>
                <input
                  id="mcp-budget"
                  type="number"
                  min={0}
                  step={50}
                  value={budget}
                  onChange={(e) => setBudget(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-lg bg-surface-low border-[1.5px] border-border-ink font-mono text-[13px]"
                />
              </div>
            </div>

            {error && (
              <GuardrailAlert
                code={error.code}
                message={error.message}
                onDismiss={() => setError(null)}
              />
            )}

            <button
              type="button"
              disabled={busy}
              onClick={handleGenerate}
              className="w-full inline-flex items-center justify-center gap-2 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold cursor-pointer disabled:opacity-60"
            >
              {busy ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Minting token...
                </>
              ) : (
                <>
                  <ShieldCheck className="w-4 h-4" />
                  Generate MCP bearer token
                </>
              )}
            </button>

            {token && (
              <div className="rounded-xl bg-secondary-container/70 border border-secondary p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-on-secondary-container">
                    Token ready
                  </span>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => setShowToken((prev) => !prev)}
                      aria-label={showToken ? "Hide token" : "Reveal token"}
                      className="p-1.5 rounded-lg bg-surface-lowest border border-border-ink cursor-pointer"
                    >
                      {showToken ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                    </button>
                    <button
                      type="button"
                      onClick={() => copyText("token", token)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-surface-lowest border border-border-ink text-[11px] font-semibold cursor-pointer"
                    >
                      {copiedKey === "token" ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                      {copiedKey === "token" ? "Copied" : "Copy"}
                    </button>
                  </div>
                </div>
                <p className="font-mono text-[11px] break-all bg-surface-lowest rounded-lg border border-outline-variant p-2 text-on-surface">
                  {showToken ? token : maskedToken}
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setSessionToken(token);
                    router.push("/genie");
                  }}
                  className="w-full inline-flex items-center justify-center gap-1.5 py-2 rounded-full bg-surface-lowest text-on-surface border border-border-ink paper-card-sm text-[12px] font-semibold hover:bg-surface-low cursor-pointer"
                >
                  <Sparkles className="w-3.5 h-3.5 text-primary" />
                  Try this sandbox user inside Genie →
                </button>
              </div>
            )}
          </section>

          {/* Right: Config Snippets */}
          <div className="lg:col-span-7 min-w-0 space-y-5">
            <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-headline font-semibold text-[20px]">
                  2. Claude Desktop / Cursor config
                </h2>
                <button
                  type="button"
                  onClick={() => copyText("claude", claudeConfig)}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-low border border-border-ink text-[12px] font-semibold cursor-pointer"
                >
                  {copiedKey === "claude" ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                  {copiedKey === "claude" ? "Copied" : "Copy JSON"}
                </button>
              </div>
              <pre className="rounded-xl bg-surface-low border border-outline-variant p-4 font-mono text-[12px] leading-5 overflow-x-auto text-on-surface">
                {claudeConfigDisplay}
              </pre>
            </section>

            <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-headline font-semibold text-[20px] flex items-center gap-2">
                  <Terminal className="w-5 h-5 text-primary" />
                  MCP Inspector &amp; curl
                </h2>
                <button
                  type="button"
                  onClick={() => copyText("curl", curlSnippet)}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-low border border-border-ink text-[12px] font-semibold cursor-pointer"
                >
                  {copiedKey === "curl" ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                  {copiedKey === "curl" ? "Copied" : "Copy curl"}
                </button>
              </div>
              <div className="text-[13px] text-on-surface-variant space-y-1">
                <p className="break-words">
                  Run{" "}
                  <code className="font-mono text-[12px] bg-surface-low px-1.5 py-0.5 rounded border border-outline-variant break-all">
                    npx @modelcontextprotocol/inspector
                  </code>
                  , pick <strong>Streamable HTTP</strong>, URL{" "}
                  <code className="font-mono text-[12px] bg-surface-low px-1.5 py-0.5 rounded border border-outline-variant break-all">
                    {mcpUrl}
                  </code>
                  , and add header{" "}
                  <code className="font-mono text-[12px] bg-surface-low px-1.5 py-0.5 rounded border border-outline-variant break-all">
                    Authorization: Bearer &lt;token&gt;
                  </code>
                  .
                </p>
              </div>
              <pre className="rounded-xl bg-surface-low border border-outline-variant p-4 font-mono text-[12px] leading-5 overflow-x-auto text-on-surface">
                {curlSnippet}
              </pre>
            </section>

            {/* 8 tools table */}
            <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-headline font-semibold text-[20px]">
                  Registered MCP tools
                </h2>
                <span className="font-mono text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-surface-low border border-border-ink">
                  Exact 8 tools
                </span>
              </div>
              <div className="divide-y divide-surface-container">
                {MCP_TOOLS.map((tool) => (
                  <div
                    key={tool.name}
                    className="py-2.5 flex flex-wrap items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <span className="font-mono text-[13px] font-semibold text-on-surface">
                        {tool.name}
                      </span>
                      <p className="text-[12px] text-on-surface-variant">{tool.desc}</p>
                    </div>
                    <span
                      className={cn(
                        "px-2 py-0.5 rounded-full text-[10px] font-bold uppercase border shrink-0",
                        tool.type === "destructive"
                          ? "bg-error-container text-on-error-container border-error/50"
                          : tool.type === "writes"
                            ? "bg-tertiary-container text-on-tertiary-container border-tertiary"
                            : "bg-secondary-container text-on-secondary-container border-secondary/50",
                      )}
                    >
                      {tool.type}
                    </span>
                  </div>
                ))}
              </div>
            </section>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
