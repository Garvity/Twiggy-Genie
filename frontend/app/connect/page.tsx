"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Copy,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Plug,
  ShieldCheck,
  Terminal,
  UserRound,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/auth-provider";
import { BrandMark } from "@/components/ui/brand-mark";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { ProfileRequiredBanner } from "@/components/ui/profile-required-banner";
import { ThemeToggle } from "@/components/ui/theme-toggle";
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

const CLIENTS = [
  { id: "claude", label: "Claude Desktop / Cursor" },
  { id: "inspector", label: "MCP Inspector" },
] as const;

type ClientTab = (typeof CLIENTS)[number]["id"];

export default function ConnectPage() {
  const { profile, isAuthenticated, isLoading } = useAuth();

  const [tokenData, setTokenData] = useState<McpTokenResponse | null>(null);
  const [showToken, setShowToken] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [activeClient, setActiveClient] = useState<ClientTab>("claude");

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

  const content = (
    <div className="w-full px-4 sm:px-6 lg:px-8 py-5 sm:py-6 flex flex-col gap-5">
      {/* Compact page intro bar */}
        <section className="w-full rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card px-5 py-4 sm:px-6 sm:py-5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="space-y-1 min-w-0">
            <h1 className="font-headline font-bold text-[28px] sm:text-[34px] leading-tight">
              Connect any AI assistant
            </h1>
            <p className="text-[14px] leading-6 text-on-surface-variant">
              Generate a personal bearer token from{" "}
              <span className="font-mono text-[12px] text-on-surface">
                POST /api/auth/mcp-token
              </span>{" "}
              and connect Claude Desktop, Cursor, or MCP Inspector over Streamable HTTP.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-surface-low border border-border-ink font-mono text-[12px] max-w-full">
              <span className="w-2 h-2 rounded-full bg-secondary shrink-0" />
              <span className="truncate">{mcpUrl}</span>
              <button
                type="button"
                onClick={() => copyText("mcpUrl", mcpUrl)}
                aria-label="Copy MCP endpoint URL"
                className="p-1 rounded-md hover:bg-surface-container cursor-pointer shrink-0"
              >
                {copiedKey === "mcpUrl" ? (
                  <Check className="w-3.5 h-3.5 text-secondary" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
              </button>
            </div>
            <span className="px-2.5 py-1.5 rounded-xl bg-tertiary-container text-on-tertiary-container border border-border-ink font-mono text-[11px] font-bold">
              {MCP_TOOLS.length} tools
            </span>
          </div>
        </section>

        {/* Primary setup cards — full width, equal height */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
          {/* Card 1: Token generator */}
          <section className="lg:col-span-5 min-w-0 rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-5 sm:p-6 flex flex-col gap-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="font-headline font-semibold text-[22px] leading-7">
                  1. Your account MCP token
                </h2>
                <p className="text-[12px] text-on-surface-variant mt-0.5">
                  Scoped strictly to your signed-in account, profile guardrails, cart, and orders.
                </p>
              </div>
              <span className="w-9 h-9 rounded-xl bg-primary-container text-primary border border-border-ink flex items-center justify-center shrink-0">
                <KeyRound className="w-4 h-4" />
              </span>
            </div>

            <div className="flex-1 flex flex-col justify-between gap-4">
              {isLoading ? (
                <div className="flex-1 rounded-xl bg-surface-low border border-outline-variant p-6 flex items-center justify-center gap-2 text-[13px] text-on-surface-variant">
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Checking your session...
                </div>
              ) : !isAuthenticated || !profile ? (
                <div className="flex-1 rounded-xl bg-surface-low border border-outline-variant p-5 flex flex-col justify-between gap-5">
                  <div className="flex items-start gap-3">
                    <span className="w-10 h-10 rounded-xl bg-primary-container text-primary border border-border-ink flex items-center justify-center shrink-0">
                      <UserRound className="w-5 h-5" />
                    </span>
                    <div className="space-y-1.5">
                      <p className="text-[15px] font-semibold">Sign in required</p>
                      <p className="text-[13px] leading-5 text-on-surface-variant">
                        MCP access is available only for registered Twiggy accounts. Sign in to generate a token linked to your profile, diet lock, and blocked allergens.
                      </p>
                    </div>
                  </div>
                  <Link
                    href="/auth?next=/connect"
                    className="w-full inline-flex items-center justify-center gap-2 py-3 px-4 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold hover:opacity-95"
                  >
                    Sign in to generate token
                    <ArrowRight className="w-4 h-4" />
                  </Link>
                </div>
              ) : (
                <>
                  <div className="rounded-xl bg-surface-low border border-outline-variant p-4 space-y-2.5 text-[12px]">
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
                    <div>
                      <p className="text-[15px] font-semibold truncate">{profile.name}</p>
                      <p className="text-on-surface-variant truncate">{profile.email || "None"}</p>
                    </div>
                    <dl className="pt-2.5 border-t border-outline-variant/60 space-y-2.5">
                      <div className="grid grid-cols-3 gap-2">
                        <div className="space-y-1">
                          <dt className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                            Diet
                          </dt>
                          <dd>
                            <span className="inline-block px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary/50 font-semibold">
                              {DIET_LABEL[profile.diet]}
                            </span>
                          </dd>
                        </div>
                        <div className="space-y-1">
                          <dt className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                            City
                          </dt>
                          <dd>
                            <span className="inline-block px-2.5 py-0.5 rounded-full bg-surface-lowest border border-outline-variant font-mono">
                              {profile.city || "No city"}
                            </span>
                          </dd>
                        </div>
                        <div className="space-y-1">
                          <dt className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                            Budget
                          </dt>
                          <dd>
                            <span className="inline-block px-2.5 py-0.5 rounded-full bg-surface-lowest border border-outline-variant font-mono">
                              {formatPaise(profile.default_budget_paise)}
                            </span>
                          </dd>
                        </div>
                      </div>
                      <div className="space-y-0.5">
                        <dt className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                          Address
                        </dt>
                        <dd className="text-on-surface font-medium leading-5">
                          {profile.address || "None"}
                        </dd>
                      </div>
                      {profile.allergens.length > 0 && (
                        <div className="space-y-0.5">
                          <dt className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                            Blocked allergens
                          </dt>
                          <dd className="text-error font-semibold">
                            {profile.allergens.map(formatAllergenName).join(", ")}
                          </dd>
                        </div>
                      )}
                    </dl>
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

                  <div className="space-y-3 mt-auto">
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
                  </div>
                </>
              )}
            </div>
          </section>

          {/* Card 2: Client configuration */}
          <section className="lg:col-span-7 min-w-0 rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-5 sm:p-6 flex flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-headline font-semibold text-[22px] leading-7">
                  2. Client configuration
                </h2>
                <p className="text-[12px] text-on-surface-variant mt-0.5">
                  Paste directly into your AI assistant settings or test interactively with MCP Inspector.
                </p>
              </div>

              <div
                role="tablist"
                aria-label="Client setup guides"
                className="inline-flex flex-wrap max-w-full p-1 rounded-2xl sm:rounded-full bg-surface-low border border-border-ink gap-1"
              >
                {CLIENTS.map((client) => (
                  <button
                    key={client.id}
                    type="button"
                    role="tab"
                    aria-selected={activeClient === client.id}
                    onClick={() => setActiveClient(client.id)}
                    className={cn(
                      "px-3 py-1 rounded-full text-[12px] font-semibold cursor-pointer transition-colors",
                      activeClient === client.id
                        ? "bg-on-surface text-surface"
                        : "text-on-surface-variant hover:text-on-surface",
                    )}
                  >
                    {client.label}
                  </button>
                ))}
              </div>
            </div>

            {activeClient === "claude" ? (
              <div className="flex-1 flex flex-col gap-3 min-h-0">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12px] font-semibold text-on-surface-variant">
                    Add to <code className="font-mono text-on-surface">mcpServers</code> config
                  </span>
                  <button
                    type="button"
                    onClick={() => copyText("claude", claudeConfig)}
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-low border border-border-ink text-[12px] font-semibold hover:bg-surface-container cursor-pointer"
                  >
                    {copiedKey === "claude" ? (
                      <Check className="w-3.5 h-3.5" />
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                    {copiedKey === "claude" ? "Copied" : "Copy JSON"}
                  </button>
                </div>
                <pre className="flex-1 rounded-xl bg-surface-low border border-outline-variant p-4 font-mono text-[12px] sm:text-[13px] leading-6 overflow-x-auto text-on-surface">
                  {claudeConfigDisplay}
                </pre>
              </div>
            ) : (
              <div className="flex-1 grid sm:grid-cols-2 gap-3 content-start">
                <div className="sm:col-span-2 rounded-xl bg-surface-low border border-outline-variant p-4 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
                      <Terminal className="w-3.5 h-3.5 text-primary" />
                      Launch Inspector
                    </span>
                    <button
                      type="button"
                      onClick={() => copyText("npx", "npx @modelcontextprotocol/inspector")}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-surface-lowest border border-border-ink text-[11px] font-semibold cursor-pointer"
                    >
                      {copiedKey === "npx" ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                      {copiedKey === "npx" ? "Copied" : "Copy"}
                    </button>
                  </div>
                  <code className="block font-mono text-[13px] break-all">
                    npx @modelcontextprotocol/inspector
                  </code>
                </div>

                <div className="rounded-xl bg-surface-low border border-outline-variant p-4 space-y-1">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
                    Transport
                  </span>
                  <p className="text-[14px] font-semibold">Streamable HTTP</p>
                </div>

                <div className="rounded-xl bg-surface-low border border-outline-variant p-4 space-y-1">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
                    Server URL
                  </span>
                  <p className="font-mono text-[13px] break-all">{mcpUrl}</p>
                </div>

                <div className="sm:col-span-2 rounded-xl bg-surface-low border border-outline-variant p-4 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
                      Authorization Header
                    </span>
                    <button
                      type="button"
                      onClick={() => copyText("authHeader", `Bearer ${displayToken}`)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-surface-lowest border border-border-ink text-[11px] font-semibold cursor-pointer"
                    >
                      {copiedKey === "authHeader" ? (
                        <Check className="w-3 h-3" />
                      ) : (
                        <Copy className="w-3 h-3" />
                      )}
                      {copiedKey === "authHeader" ? "Copied" : "Copy"}
                    </button>
                  </div>
                  <code className="block font-mono text-[12px] break-all">
                    Authorization: Bearer {token ? (showToken ? token : maskedToken) : "<YOUR_TOKEN>"}
                  </code>
                </div>
              </div>
            )}
          </section>
        </div>

        {/* Full-width Registered MCP tools grid */}
        <section className="w-full rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-5 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-headline font-semibold text-[22px] leading-7">
                Registered MCP tools
              </h2>
              <p className="text-[12px] text-on-surface-variant">
                Every tool runs under your authenticated account and enforces deterministic safety guardrails.
              </p>
            </div>
            <span className="font-mono text-[11px] font-bold px-3 py-1 rounded-full bg-surface-low border border-border-ink">
              {MCP_TOOLS.length} tools
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {MCP_TOOLS.map((tool) => (
              <article
                key={tool.name}
                className="rounded-xl bg-surface-low border border-outline-variant hover:border-border-ink p-4 flex flex-col justify-between gap-2.5 transition-colors"
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="font-mono text-[13px] font-semibold text-on-surface break-all">
                    {tool.name}
                  </span>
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
                <p className="text-[12px] leading-5 text-on-surface-variant">{tool.desc}</p>
              </article>
            ))}
          </div>
        </section>
    </div>
  );

  // Reuse AppShell navigation once signed in; keep /connect standalone while signed out.
  if (isAuthenticated) {
    return <AppShell fullWidth>{content}</AppShell>;
  }

  return (
    <div className="min-h-screen flex flex-col bg-surface text-on-surface">
      <header className="sticky top-0 z-30 border-b border-outline-variant bg-surface/95 backdrop-blur-sm">
        <div className="w-full px-4 sm:px-6 lg:px-8 h-14 sm:h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <BrandMark href="/" size="sm" />
            <span className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold uppercase tracking-wider shrink-0">
              <Plug className="w-3 h-3" />
              Connect Assistant
            </span>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <Link
              href="/"
              className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] font-semibold hover:bg-surface-low transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back to Home
            </Link>
            <ThemeToggle className="p-0.5 sm:p-1" />
          </div>
        </div>
      </header>

      <main className="flex-1">{content}</main>
    </div>
  );
}
