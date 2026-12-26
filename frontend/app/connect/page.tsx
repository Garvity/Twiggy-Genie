"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Check,
  Copy,
  Eye,
  EyeOff,
  Loader2,
  Plug,
  ShieldCheck,
  Terminal,
  UserRound,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/auth-provider";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { ProfileRequiredBanner } from "@/components/ui/profile-required-banner";
import { api, getBackendUrl } from "@/lib/api";
import { DIET_LABEL, formatAllergenName } from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { formatPaise } from "@/lib/money";
import type { McpTokenResponse } from "@/lib/types";
import { cn } from "@/lib/utils";

const MCP_TOOLS = [
  { name: "search_restaurants", type: "read-only", desc: "Dish-aware search filtered by diet & allergens" },
  { name: "get_menu", type: "read-only", desc: "Menu of one kitchen (reports hidden_for_safety)" },
  { name: "add_to_cart", type: "writes", desc: "Add or set qty; enforces safety & mismatch rules" },
  { name: "view_cart", type: "read-only", desc: "Active cart lines, INR totals, ETA & flags" },
  { name: "clear_cart", type: "destructive", desc: "Removes all items from the authenticated user's cart" },
  { name: "preview_order", type: "writes", desc: "Returns single-use expiring confirmation_id" },
  { name: "place_order", type: "destructive", desc: "Consumes ticket; requires ack above ₹2,000" },
  { name: "track_order", type: "read-only", desc: "Advances lazy simulator & returns timeline" },
  { name: "cancel_order", type: "destructive", desc: "Cancels in PLACED, ACCEPTED, or PREPARING" },
] as const;

export default function ConnectPage() {
  const { profile, isAuthenticated, isLoading } = useAuth();

  const [tokenData, setTokenData] = useState<McpTokenResponse | null>(null);
  const [showToken, setShowToken] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const backendUrl = getBackendUrl();
  const mcpUrl = `${backendUrl}/mcp`;
  const token = tokenData?.token ?? null;
  const profileIncomplete = Boolean(profile && profile.profile_complete === false);

  const handleGenerate = async () => {
    if (!isAuthenticated || profileIncomplete) return;
    setError(null);
    setBusy(true);
    try {
      const res = await api.mintMcpToken();
      setTokenData(res);
      setShowToken(false);
    } catch (err) {
      setError(
        isApiError(err)
          ? { code: err.code, message: err.message }
          : { message: "Could not generate MCP token." },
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

  const expiryLabel = useMemo(() => {
    if (!tokenData?.expires_at) return null;
    const d = new Date(tokenData.expires_at);
    return Number.isNaN(d.getTime()) ? tokenData.expires_at : d.toLocaleString();
  }, [tokenData]);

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
            Generate a personal bearer token linked to your Twiggy account from{" "}
            <span className="font-mono text-[13px] text-on-surface">
              POST /api/auth/mcp-token
            </span>{" "}
            and connect Claude Desktop, Cursor, or MCP Inspector directly to{" "}
            <span className="font-mono text-[13px] text-on-surface">{mcpUrl}</span>.
          </p>
        </header>

        <div className="grid lg:grid-cols-12 gap-7 items-start">
          {/* Left: Account-linked MCP token generator */}
          <section className="lg:col-span-5 min-w-0 rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-5 sm:p-6 space-y-5">
            <div>
              <h2 className="font-headline font-semibold text-[22px]">
                1. Your account MCP token
              </h2>
              <p className="text-[12px] text-on-surface-variant mt-0.5">
                Tokens are scoped strictly to your signed-in account, profile guardrails, cart, and orders.
              </p>
            </div>

            {isLoading ? (
              <div className="rounded-xl bg-surface-low border border-outline-variant p-6 flex items-center justify-center gap-2 text-[13px] text-on-surface-variant">
                <Loader2 className="w-4 h-4 animate-spin" />
                Checking your session...
              </div>
            ) : !isAuthenticated || !profile ? (
              <div className="rounded-xl bg-surface-low border border-outline-variant p-5 space-y-4">
                <div className="flex items-start gap-3">
                  <span className="w-9 h-9 rounded-xl bg-primary-container text-primary border border-border-ink flex items-center justify-center shrink-0">
                    <UserRound className="w-4 h-4" />
                  </span>
                  <div className="space-y-1">
                    <p className="text-[14px] font-semibold">Sign in required</p>
                    <p className="text-[12px] leading-5 text-on-surface-variant">
                      MCP access is available only for registered Twiggy accounts. Sign in to generate a token linked to your profile.
                    </p>
                  </div>
                </div>
                <Link
                  href="/auth?next=/connect"
                  className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95"
                >
                  Sign in to generate token
                  <ArrowRight className="w-4 h-4" />
                </Link>
              </div>
            ) : (
              <>
                <div className="rounded-xl bg-surface-low border border-outline-variant p-4 space-y-2 text-[12px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold uppercase tracking-wider text-[10px] text-on-surface-variant">
                      Linked account
                    </span>
                    <Link
                      href="/profile"
                      className="text-[11px] font-semibold text-primary hover:underline"
                    >
                      Edit profile
                    </Link>
                  </div>
                  <p className="text-[14px] font-semibold truncate">{profile.name}</p>
                  <p className="text-on-surface-variant truncate">{profile.email || "None"}</p>
                  <div className="pt-1.5 border-t border-outline-variant/60 flex flex-wrap gap-1.5">
                    <span className="px-2 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary/50 font-semibold">
                      {DIET_LABEL[profile.diet]}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-surface-lowest border border-outline-variant font-mono">
                      {profile.city || "No city"}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-surface-lowest border border-outline-variant font-mono">
                      {formatPaise(profile.default_budget_paise)}
                    </span>
                  </div>
                  <p className="text-on-surface-variant">
                    Address:{" "}
                    <span className="text-on-surface font-medium">
                      {profile.address || "None"}
                    </span>
                  </p>
                  {profile.allergens.length > 0 && (
                    <p className="text-on-surface-variant">
                      Blocked allergens:{" "}
                      <span className="text-error font-semibold">
                        {profile.allergens.map(formatAllergenName).join(", ")}
                      </span>
                    </p>
                  )}
                </div>

                {profileIncomplete && (
                  <ProfileRequiredBanner
                    missingFields={profile.missing_profile_fields}
                    className="!p-4 !rounded-2xl"
                  />
                )}

                {error && (
                  <GuardrailAlert
                    code={error.code}
                    message={error.message}
                    onDismiss={() => setError(null)}
                  />
                )}

                <button
                  type="button"
                  disabled={busy || profileIncomplete}
                  onClick={handleGenerate}
                  className="w-full inline-flex items-center justify-center gap-2 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {busy ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Generating token...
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
                          {showToken ? (
                            <EyeOff className="w-3.5 h-3.5" />
                          ) : (
                            <Eye className="w-3.5 h-3.5" />
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => copyText("token", token)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-surface-lowest border border-border-ink text-[11px] font-semibold cursor-pointer"
                        >
                          {copiedKey === "token" ? (
                            <Check className="w-3 h-3" />
                          ) : (
                            <Copy className="w-3 h-3" />
                          )}
                          {copiedKey === "token" ? "Copied" : "Copy"}
                        </button>
                      </div>
                    </div>
                    <p className="font-mono text-[11px] break-all bg-surface-lowest rounded-lg border border-outline-variant p-2 text-on-surface">
                      {showToken ? token : maskedToken}
                    </p>
                    {expiryLabel && (
                      <p className="text-[11px] text-on-secondary-container/90">
                        Expires: <span className="font-mono font-semibold">{expiryLabel}</span>
                      </p>
                    )}
                  </div>
                )}
              </>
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
              <h2 className="font-headline font-semibold text-[20px] flex items-center gap-2">
                <Terminal className="w-5 h-5 text-primary" />
                MCP Inspector setup
              </h2>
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
            </section>

            {/* Registered tools table */}
            <section className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-headline font-semibold text-[20px]">
                  Registered MCP tools
                </h2>
                <span className="font-mono text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-surface-low border border-border-ink">
                  {MCP_TOOLS.length} tools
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
