"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useIsMutating, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  CloudSun,
  Loader2,
  MapPin,
  Mic,
  Minus,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Pencil,
  Play,
  Plus,
  Check,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { ChatDishCards } from "@/components/genie/chat-dish-cards";
import { ChatErrorCard } from "@/components/genie/chat-error-card";
import { FeedbackModal } from "@/components/genie/feedback-modal";
import { LiveOrderTracker } from "@/components/genie/live-order-tracker";
import { OrderPreviewModal } from "@/components/orders/order-preview-modal";
import { useAddToCart, useCart, useRemoveFromCart } from "@/components/hooks/use-cart";
import { useVoiceInput } from "@/components/hooks/use-voice-input";
import { useVoiceOutput } from "@/components/hooks/use-voice-output";
import { useAuth } from "@/components/providers/auth-provider";
import { GenieMarkdown } from "@/components/ui/genie-markdown";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { ProfileRequiredBanner } from "@/components/ui/profile-required-banner";
import { ReplaceCartModal } from "@/components/ui/replace-cart-modal";
import { RequireAuth } from "@/components/ui/require-auth";
import { api } from "@/lib/api";
import {
  buildTurnDishPlans,
  ensureSuggestMoreChip,
  isSuggestionOrSearchQuery,
} from "@/lib/chat-dishes";
import {
  CHAT_MESSAGE_MAX_LENGTH,
  DIET_LABEL,
  formatAllergenName,
  QUICK_PROMPTS,
} from "@/lib/constants";
import { isApiError } from "@/lib/errors";
import { formatPaise, formatRupees } from "@/lib/money";
import { formatRecordingTime } from "@/lib/speech";
import { streamSse } from "@/lib/sse";
import { formatThreadDateTime, groupThreadsByDate } from "@/lib/thread-groups";
import type { CartOut, ChatPreviewEventData, McpPreviewPayload } from "@/lib/types";
import { cn } from "@/lib/utils";

type ChatEntry =
  | {
      id: string;
      kind: "user";
      text: string;
      at: string;
      requestId?: string;
      failed?: boolean;
      errorMessage?: string;
    }
  | {
      id: string;
      kind: "assistant";
      text: string;
      at: string;
      rating?: 1 | -1;
    }
  | {
      id: string;
      kind: "tool";
      callId: string;
      name: string;
      args: Record<string, unknown>;
      result?: unknown;
      isError?: boolean;
      errorCode?: string;
      errorMessage?: string;
      startedAt: number;
      durationMs?: number;
    }
  | {
      id: string;
      kind: "preview";
      preview: McpPreviewPayload;
    }
  | {
      id: string;
      kind: "approval";
      threadId: string;
      message: string;
      args: Record<string, unknown>;
      actionType?: "place_order" | "clear_cart" | "cancel_order";
      actionId?: string;
      requiresHighValueAck: boolean;
      totalInr?: number;
      status: "pending" | "approved" | "declined";
    }
  | {
      id: string;
      kind: "order_status";
      orderId: string;
      restaurantName?: string;
      status: string;
      totalInr?: number;
      etaMinutes?: number;
    }
  | {
      id: string;
      kind: "error";
      code?: string;
      message: string;
      requestId?: string;
      /** Raw retry hint from the API error envelope or the SSE error event. */
      retryInfo?: unknown;
    };

interface SavedThread {
  id: string;
  title: string;
  updatedAt: string;
  entries: ChatEntry[];
}

function storageKeyForUser(userId: string) {
  return `twiggy_genie_threads_${userId}`;
}

function cartOriginKeyForUser(userId: string) {
  return `twiggy_cart_origin_${userId}`;
}

/**
 * Guarantee every entry in a thread has a unique id.
 *
 * Provider tool-call ids are not unique (e.g. Gemini `__thought__` signatures can repeat
 * across turns), and threads persisted to localStorage before ids were made unique can
 * still carry duplicates. Re-keying on load/append keeps React keys stable and unique.
 */
function ensureUniqueEntryIds(entries: ChatEntry[]): ChatEntry[] {
  if (entries.length < 2) return entries;
  const seen = new Set<string>();
  let changed = false;
  const out = entries.map((entry, index) => {
    let id = entry.id;
    if (seen.has(id)) {
      id = `${entry.id}--${index}`;
      changed = true;
    }
    seen.add(id);
    return id === entry.id ? entry : { ...entry, id };
  });
  return changed ? out : entries;
}

function makeThreadId(userId: string) {
  const rand =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${userId}:${rand}`;
}

function makeRequestId() {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function formatArgsSummary(args: Record<string, unknown>): string {
  const pairs = Object.entries(args)
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .slice(0, 3)
    .map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`);
  return pairs.join(", ");
}

function extractToolError(result: unknown): { code?: string; message?: string } | null {
  if (!result || typeof result !== "object") return null;
  if ("error" in result && result.error && typeof result.error === "object") {
    const err = result.error as { code?: unknown; message?: unknown };
    return {
      code: typeof err.code === "string" ? err.code : "ERROR",
      message: typeof err.message === "string" ? err.message : "Tool refused this action.",
    };
  }
  return null;
}

function ToolTraceRow({
  entry,
}: {
  entry: Extract<ChatEntry, { kind: "tool" }>;
}) {
  const [expanded, setExpanded] = useState(false);
  const finished = entry.result !== undefined;

  return (
    <div className="space-y-1.5">
      <div
        className={cn(
          "rounded-xl border overflow-hidden",
          entry.isError
            ? "bg-error-container/60 border-error"
            : "bg-surface-low border-outline-variant",
        )}
      >
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          className="w-full px-3 py-2 flex items-center justify-between gap-2 text-left cursor-pointer hover:bg-black/5 transition-colors"
        >
          <span className="inline-flex items-center gap-2 min-w-0 font-mono text-[12px]">
            {!finished ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-primary shrink-0" />
            ) : entry.isError ? (
              <span className="w-2 h-2 rounded-full bg-error shrink-0" />
            ) : (
              <span className="w-2 h-2 rounded-full bg-secondary shrink-0" />
            )}
            <span className="font-semibold text-on-surface shrink-0">
              {entry.name}
            </span>
            <span className="text-on-surface-variant truncate text-[11px]">
              ({formatArgsSummary(entry.args)})
            </span>
            {entry.errorCode && (
              <span className="px-1.5 py-0.5 rounded bg-error-container text-on-error-container border border-error/40 text-[10px] font-bold shrink-0">
                {entry.errorCode}
              </span>
            )}
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-on-surface-variant shrink-0">
            {entry.durationMs !== undefined ? `${entry.durationMs} ms` : "running"}
            {expanded ? (
              <ChevronUp className="w-3.5 h-3.5" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5" />
            )}
          </span>
        </button>

        {expanded && (
          <div className="border-t border-outline-variant bg-surface-lowest px-3 py-2.5 space-y-2 font-mono text-[11px]">
            <div>
              <p className="uppercase text-[10px] font-bold text-on-surface-variant mb-1">
                Arguments
              </p>
              <pre className="whitespace-pre-wrap break-all text-on-surface bg-surface-low rounded-lg p-2 max-h-40 overflow-y-auto">
                {JSON.stringify(entry.args, null, 2)}
              </pre>
            </div>
            {finished && (
              <div>
                <p className="uppercase text-[10px] font-bold text-on-surface-variant mb-1">
                  Result
                </p>
                <pre className="whitespace-pre-wrap break-all text-on-surface bg-surface-low rounded-lg p-2 max-h-60 overflow-y-auto">
                  {JSON.stringify(entry.result, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}
      </div>

      {entry.isError && entry.errorMessage && (
        <GuardrailAlert
          code={entry.errorCode}
          message={entry.errorMessage}
        />
      )}
    </div>
  );
}

function GenieContent() {
  const { profile, token } = useAuth();
  const queryClient = useQueryClient();
  const { data: cart } = useCart();
  const contextQuery = useQuery({
    queryKey: ["chat-context", profile?.address ?? "", profile?.city ?? ""],
    queryFn: () => api.getChatContext(),
    enabled: Boolean(profile),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
  const chatContext = contextQuery.data;
  const addToCart = useAddToCart();
  const removeFromCart = useRemoveFromCart();
  const globalCartBusy = useIsMutating({ mutationKey: ["cart-mutate"] }) > 0;

  const [threads, setThreads] = useState<SavedThread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string>("");
  const [cartOrigins, setCartOrigins] = useState<Record<string, string>>({});
  const [mismatchModal, setMismatchModal] = useState<{
    dishId: string;
    dishName: string;
    restaurantName: string;
    currentRestaurant: string;
    threadId: string;
  } | null>(null);
  const [mismatchSubmitting, setMismatchSubmitting] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [mobileThreadsOpen, setMobileThreadsOpen] = useState(false);
  const [mobileCartOpen, setMobileCartOpen] = useState(false);
  const [previewModalOpen, setPreviewModalOpen] = useState(false);

  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [suggestionsByThread, setSuggestionsByThread] = useState<Record<string, string[]>>({});
  const [submittingApprovalId, setSubmittingApprovalId] = useState<string | null>(null);
  const [highValueChecks, setHighValueChecks] = useState<Record<string, boolean>>({});
  const [editingThreadId, setEditingThreadId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [editingMessageId, setEditingMessageId] = useState<string | null>(null);
  const [editingMessageText, setEditingMessageText] = useState("");
  const [submittingEditId, setSubmittingEditId] = useState<string | null>(null);
  const [feedbackTarget, setFeedbackTarget] = useState<{
    messageId: string;
    rating: 1 | -1;
  } | null>(null);
  const [feedbackSubmitting, setFeedbackSubmitting] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const deletedThreadIdsRef = useRef<Set<string>>(new Set());
  const suggestionTurnRef = useRef<Record<string, number>>({});
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const autoPlayRef = useRef(false);

  const voiceOutput = useVoiceOutput();
  const playVoice = voiceOutput.play;
  const stopVoice = voiceOutput.stop;
  useEffect(() => {
    autoPlayRef.current = voiceOutput.autoPlay;
  }, [voiceOutput.autoPlay]);

  const voiceInput = useVoiceInput({
    onBeforeRecord: () => {
      stopVoice();
    },
    onTranscript: ({ text }) => {
      setInput((prev) => {
        const trimmedPrev = prev.trim();
        return trimmedPrev ? `${trimmedPrev} ${text}` : text;
      });
      // Focus the composer so the user can review/edit before sending.
      window.setTimeout(() => {
        inputRef.current?.focus();
      }, 0);
    },
  });

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  // Load saved threads & cart-origin map per user from localStorage
  useEffect(() => {
    if (!profile) return;
    try {
      const originRaw = window.localStorage.getItem(cartOriginKeyForUser(profile.id));
      if (originRaw) {
        const parsedOrigins = JSON.parse(originRaw) as Record<string, string>;
        if (parsedOrigins && typeof parsedOrigins === "object") {
          setCartOrigins(parsedOrigins);
        }
      } else {
        setCartOrigins({});
      }
    } catch {
      setCartOrigins({});
    }
    try {
      const raw = window.localStorage.getItem(storageKeyForUser(profile.id));
      if (raw) {
        const parsed = JSON.parse(raw) as SavedThread[];
        if (Array.isArray(parsed) && parsed.length > 0) {
          const repaired = parsed.map((thread) => ({
            ...thread,
            entries: ensureUniqueEntryIds(thread.entries ?? []),
          }));
          setThreads(repaired);
          setActiveThreadId(repaired[0].id);
          return;
        }
      }
    } catch {
      // ignore corrupted storage
    }
    const freshId = makeThreadId(profile.id);
    setThreads([]);
    setActiveThreadId(freshId);
  }, [profile]);

  const recordCartOrigin = useCallback(
    (cartId: string, threadId: string) => {
      if (!profile || !cartId || !threadId) return;
      setCartOrigins((prev) => {
        const next = { ...prev, [cartId]: threadId };
        try {
          window.localStorage.setItem(
            cartOriginKeyForUser(profile.id),
            JSON.stringify(next),
          );
        } catch {
          // ignore quota errors
        }
        return next;
      });
    },
    [profile],
  );

  const persistThreads = useCallback(
    (next: SavedThread[]) => {
      if (!profile) return;
      try {
        window.localStorage.setItem(
          storageKeyForUser(profile.id),
          JSON.stringify(next.slice(0, 20)),
        );
      } catch {
        // ignore quota errors
      }
    },
    [profile],
  );

  const activeEntries = useMemo(() => {
    return threads.find((t) => t.id === activeThreadId)?.entries ?? [];
  }, [threads, activeThreadId]);

  const groupedThreads = useMemo(() => groupThreadsByDate(threads), [threads]);

  const latestAssistantIndex = useMemo(() => {
    for (let i = activeEntries.length - 1; i >= 0; i--) {
      if (activeEntries[i].kind === "assistant") return i;
    }
    return -1;
  }, [activeEntries]);

  const turnDishPlans = useMemo(
    () => buildTurnDishPlans(activeEntries, streaming),
    [activeEntries, streaming],
  );

  const activeSuggestions = useMemo(() => {
    if (!activeThreadId || streaming) return [];
    return suggestionsByThread[activeThreadId] ?? [];
  }, [activeThreadId, streaming, suggestionsByThread]);

  const activeCartOriginThreadId = useMemo(() => {
    if (!cart?.cart_id) return null;
    return cart.origin_thread_id ?? cartOrigins[cart.cart_id] ?? null;
  }, [cart, cartOrigins]);

  const threadHasCartRestaurant = useMemo(() => {
    const restId = cart?.restaurant_id?.toUpperCase();
    if (!restId) return false;
    return activeEntries.some((entry) => {
      if (entry.kind !== "tool" || !entry.result || typeof entry.result !== "object") {
        return false;
      }
      if (entry.name !== "add_to_cart" && entry.name !== "preview_order") {
        return false;
      }
      const res = entry.result as Record<string, unknown>;
      return typeof res.restaurant_id === "string" && res.restaurant_id.toUpperCase() === restId;
    });
  }, [activeEntries, cart?.restaurant_id]);

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [activeEntries.length, streaming, activeSuggestions.length]);

  const updateThreadEntries = useCallback(
    (
      threadId: string,
      updater: (entries: ChatEntry[]) => ChatEntry[],
      titleHint?: string,
    ) => {
      if (deletedThreadIdsRef.current.has(threadId)) return;
      setThreads((prev) => {
        const idx = prev.findIndex((t) => t.id === threadId);
        let next: SavedThread[];
        const now = new Date().toISOString();
        if (idx === -1) {
          next = [
            {
              id: threadId,
              title: titleHint?.slice(0, 46) || "New craving",
              updatedAt: now,
              entries: ensureUniqueEntryIds(updater([])),
            },
            ...prev,
          ];
        } else {
          const updated: SavedThread = {
            ...prev[idx],
            updatedAt: now,
            title:
              prev[idx].title === "New craving" && titleHint
                ? titleHint.slice(0, 46)
                : prev[idx].title,
            entries: ensureUniqueEntryIds(updater(prev[idx].entries)),
          };
          next = [updated, ...prev.filter((t) => t.id !== threadId)];
        }
        persistThreads(next);
        return next;
      });
    },
    [persistThreads],
  );

  const runChatStream = useCallback(
    async (payload: {
      threadId: string;
      uiThreadId?: string;
      message?: string;
      requestId?: string;
      userEntryId?: string;
      approve?: boolean;
      ack_high_value?: boolean;
      pendingAction?: "place_order" | "clear_cart" | "cancel_order";
      actionId?: string;
      approvalEntryId?: string;
    }) => {
      const displayThreadId = payload.uiThreadId ?? payload.threadId;
      const suggestionTurn = (suggestionTurnRef.current[displayThreadId] ?? 0) + 1;
      suggestionTurnRef.current[displayThreadId] = suggestionTurn;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setStreaming(true);
      setSuggestionsByThread((prev) => ({ ...prev, [displayThreadId]: [] }));
      let sawError = false;
      let sawDone = false;
      let doneStatus = "completed";
      let turnErrorMessage = "";
      let turnHadClearCart = false;
      let turnHadSearchTool = false;
      let turnAssistantText = "";
      let deferredMismatch: {
        dishId: string;
        dishName: string;
        restaurantName: string;
        currentRestaurant: string;
        threadId: string;
      } | null = null;

      const handleEvent = (ev: { event: string; data: string }) => {
        let parsed: Record<string, unknown> = {};
        try {
          parsed = JSON.parse(ev.data) as Record<string, unknown>;
        } catch {
          return;
        }

        if (ev.event === "text") {
          const delta = typeof parsed.delta === "string" ? parsed.delta : "";
          if (!delta) return;
          turnAssistantText = turnAssistantText ? `${turnAssistantText}\n${delta}` : delta;
          const messageId = `asst-${Date.now()}-${Math.random().toString(16).slice(2)}`;
          updateThreadEntries(displayThreadId, (entries) => [
            ...entries,
            {
              id: messageId,
              kind: "assistant",
              text: delta,
              at: new Date().toISOString(),
            },
          ]);
          if (autoPlayRef.current) {
            void playVoice(messageId, delta);
          }
        } else if (ev.event === "tool_call") {
          const callId = String(parsed.id ?? Date.now());
          const name = String(parsed.name ?? "tool");
          const args =
            parsed.args && typeof parsed.args === "object"
              ? (parsed.args as Record<string, unknown>)
              : {};
          updateThreadEntries(displayThreadId, (entries) => [
            ...entries,
            {
              // Provider call ids (e.g. Gemini `__thought__` signatures) are not guaranteed
              // unique across turns; keep a stable per-entry React key.
              id: `tool-${callId}-${Date.now()}-${Math.random().toString(16).slice(2)}`,
              kind: "tool",
              callId,
              name,
              args,
              startedAt: Date.now(),
            },
          ]);
        } else if (ev.event === "tool_result") {
          const callId = String(parsed.id ?? "");
          const name = String(parsed.name ?? "");
          const result = parsed.result;
          const toolErr = extractToolError(result);
          updateThreadEntries(displayThreadId, (entries) =>
            entries.map((item) => {
              if (item.kind === "tool" && item.callId === callId) {
                return {
                  ...item,
                  result,
                  isError: Boolean(toolErr),
                  errorCode: toolErr?.code,
                  errorMessage: toolErr?.message,
                  durationMs: Math.max(1, Date.now() - item.startedAt),
                };
              }
              return item;
            }),
          );
          void queryClient.invalidateQueries({ queryKey: ["cart"] });
          if (name === "add_to_cart" && result && typeof result === "object") {
            const resObj = result as Record<string, unknown>;
            if (typeof resObj.cart_id === "string" && !toolErr) {
              recordCartOrigin(resObj.cart_id, displayThreadId);
            } else if (toolErr?.code === "CART_RESTAURANT_MISMATCH") {
              const errDetails =
                resObj.error &&
                typeof resObj.error === "object" &&
                "details" in resObj.error &&
                resObj.error.details &&
                typeof resObj.error.details === "object"
                  ? (resObj.error.details as Record<string, unknown>)
                  : {};
              const reqDishId =
                typeof errDetails.requested_dish_id === "string"
                  ? errDetails.requested_dish_id
                  : "";
              const reqDishName =
                typeof errDetails.requested_dish_name === "string"
                  ? errDetails.requested_dish_name
                  : "this dish";
              const reqRestName =
                typeof errDetails.requested_restaurant_name === "string"
                  ? errDetails.requested_restaurant_name
                  : "another restaurant";
              const activeRestName =
                typeof errDetails.active_restaurant_name === "string"
                  ? errDetails.active_restaurant_name
                  : cart?.restaurant_name || "your current restaurant";
              if (reqDishId) {
                const payloadMismatch = {
                  dishId: reqDishId,
                  dishName: reqDishName,
                  restaurantName: reqRestName,
                  currentRestaurant: activeRestName,
                  threadId: displayThreadId,
                };
                if (activeCartOriginThreadId === displayThreadId) {
                  // Case 2: existing chat -> wait until Genie's explanation message finishes.
                  deferredMismatch = payloadMismatch;
                } else {
                  // Case 3: new chat -> show replace-cart popup right away.
                  setMismatchModal(payloadMismatch);
                }
              }
            }
          }
          if (name === "place_order" || name === "cancel_order") {
            void queryClient.invalidateQueries({ queryKey: ["orders"] });
            if (name === "place_order" && !toolErr && result && typeof result === "object") {
              const ord = result as Record<string, unknown>;
              const orderId = typeof ord.id === "string" ? ord.id : "";
              if (orderId) {
                const restName =
                  typeof ord.restaurant_name === "string" ? ord.restaurant_name : undefined;
                const ordStatus = typeof ord.status === "string" ? ord.status : "PLACED";
                const ordTotal = typeof ord.total_inr === "number" ? ord.total_inr : undefined;
                const ordEta = typeof ord.eta_minutes === "number" ? ord.eta_minutes : undefined;
                updateThreadEntries(displayThreadId, (entries) => {
                  if (entries.some((e) => e.kind === "order_status" && e.orderId === orderId)) {
                    return entries;
                  }
                  return [
                    ...entries,
                    {
                      id: `ord-${orderId}`,
                      kind: "order_status",
                      orderId,
                      restaurantName: restName,
                      status: ordStatus,
                      totalInr: ordTotal,
                      etaMinutes: ordEta,
                    },
                  ];
                });
              }
            }
          }
          if (name === "clear_cart" && !toolErr) {
            turnHadClearCart = true;
            void queryClient.invalidateQueries({ queryKey: ["cart"] });
            void queryClient.invalidateQueries({ queryKey: ["group-order-active"] });
          }
          if ((name === "search_restaurants" || name === "get_menu") && !toolErr) {
            turnHadSearchTool = true;
          }
        } else if (ev.event === "preview") {
          const data = parsed as unknown as ChatPreviewEventData;
          if (data.approval_required) {
            const rawType = data.payload?.type;
            const actionType: "place_order" | "clear_cart" | "cancel_order" =
              rawType === "clear_cart_approval" || data.payload?.tool === "clear_cart"
                ? "clear_cart"
                : rawType === "cancel_order_approval" || data.payload?.tool === "cancel_order"
                  ? "cancel_order"
                  : "place_order";
            const actionId =
              typeof data.payload?.action_id === "string" ? data.payload.action_id : undefined;
            updateThreadEntries(displayThreadId, (entries) => {
              let latest: McpPreviewPayload | null = null;
              if (actionType === "place_order") {
                for (let i = entries.length - 1; i >= 0; i--) {
                  const candidate = entries[i];
                  if (candidate.kind === "preview") {
                    latest = candidate.preview;
                    break;
                  }
                }
              }
              const totalInr = latest?.total_inr;
              const requiresAck =
                actionType === "place_order" &&
                Boolean(
                  latest?.requires_ack || (typeof totalInr === "number" && totalInr > 2000),
                );
              return [
                ...entries,
                {
                  id: `appr-${Date.now()}-${Math.random().toString(16).slice(2)}`,
                  kind: "approval",
                  threadId: data.thread_id || payload.threadId,
                  message:
                    data.payload?.message ||
                    (actionType === "clear_cart"
                      ? "Clear all items from your cart?"
                      : actionType === "cancel_order"
                        ? "Cancel this order?"
                        : "Confirm placing this order?"),
                  args: data.payload?.args || {},
                  actionType,
                  actionId,
                  requiresHighValueAck: requiresAck,
                  totalInr,
                  status: "pending",
                },
              ];
            });
          } else if (data.preview) {
            updateThreadEntries(displayThreadId, (entries) => [
              ...entries,
              {
                id: `prev-${Date.now()}-${Math.random().toString(16).slice(2)}`,
                kind: "preview",
                preview: data.preview!,
              },
            ]);
          }
        } else if (ev.event === "done") {
          sawDone = true;
          doneStatus = typeof parsed.status === "string" ? parsed.status : "completed";
          if (deferredMismatch) {
            const pending = deferredMismatch;
            deferredMismatch = null;
            setMismatchModal(pending);
          }
        } else if (ev.event === "error") {
          sawError = true;
          const errMsg =
            typeof parsed.message === "string"
              ? parsed.message
              : "Genie ran into an error.";
          turnErrorMessage = errMsg;
          updateThreadEntries(displayThreadId, (entries) => [
            ...entries,
            {
              id: `err-${Date.now()}`,
              kind: "error",
              code: typeof parsed.code === "string" ? parsed.code : "AGENT_ERROR",
              message: errMsg,
              requestId: payload.requestId,
              retryInfo: parsed,
            },
          ]);
        }
      };

      try {
        await streamSse("/api/chat", {
          method: "POST",
          body:
            payload.approve !== undefined
              ? {
                  thread_id: payload.threadId,
                  approve: payload.approve,
                  ...(payload.requestId ? { request_id: payload.requestId } : {}),
                  ...(payload.ack_high_value !== undefined
                    ? { ack_high_value: payload.ack_high_value }
                    : {}),
                  ...(payload.pendingAction ? { pending_action: payload.pendingAction } : {}),
                  ...(payload.actionId ? { action_id: payload.actionId } : {}),
                }
              : {
                  thread_id: payload.threadId,
                  message: payload.message,
                  ...(payload.requestId ? { request_id: payload.requestId } : {}),
                },
          signal: controller.signal,
          onEvent: handleEvent,
        });
        if (
          payload.approvalEntryId &&
          sawDone &&
          !sawError &&
          !controller.signal.aborted
        ) {
          updateThreadEntries(displayThreadId, (entries) =>
            entries.map((entry) =>
              entry.id === payload.approvalEntryId && entry.kind === "approval"
                ? { ...entry, status: payload.approve ? "approved" : "declined" }
                : entry,
            ),
          );
        }
        const turnFailed = sawError || (!sawDone && !controller.signal.aborted);
        if (payload.userEntryId && turnFailed && !deletedThreadIdsRef.current.has(displayThreadId)) {
          updateThreadEntries(displayThreadId, (entries) =>
            entries.map((entry) =>
              entry.id === payload.userEntryId && entry.kind === "user"
                ? {
                    ...entry,
                    failed: true,
                    errorMessage: turnErrorMessage || "Response did not complete.",
                  }
                : entry,
            ),
          );
        } else if (
          sawDone &&
          !sawError &&
          !controller.signal.aborted &&
          doneStatus === "completed" &&
          turnAssistantText.trim() &&
          !deletedThreadIdsRef.current.has(displayThreadId)
        ) {
          if (payload.userEntryId) {
            updateThreadEntries(displayThreadId, (entries) =>
              entries.map((entry) =>
                entry.id === payload.userEntryId && entry.kind === "user"
                  ? { ...entry, failed: false, errorMessage: undefined }
                  : entry,
              ),
            );
          }
          const latestCart = queryClient.getQueryData<CartOut>(["cart"]);
          const hasCartItems = turnHadClearCart
            ? false
            : Boolean(latestCart && latestCart.item_count > 0);
          const recentMessages: Array<{ role: "user" | "assistant"; content: string }> = [];
          if (payload.message) {
            recentMessages.push({ role: "user", content: payload.message });
          }
          recentMessages.push({ role: "assistant", content: turnAssistantText });
          const includeSuggestMore =
            turnHadSearchTool || isSuggestionOrSearchQuery(payload.message);
          void api
            .getChatSuggestions({
              messages: recentMessages,
              has_cart_items: hasCartItems,
              restaurant_name: hasCartItems ? latestCart?.restaurant_name : null,
            })
            .then((res) => {
              if (
                deletedThreadIdsRef.current.has(displayThreadId) ||
                suggestionTurnRef.current[displayThreadId] !== suggestionTurn
              ) {
                return;
              }
              const rawSuggestions = Array.isArray(res.suggestions) ? res.suggestions : [];
              const nextSuggestions = ensureSuggestMoreChip(
                rawSuggestions,
                includeSuggestMore,
                4,
              );
              if (nextSuggestions.length > 0) {
                setSuggestionsByThread((prev) => ({
                  ...prev,
                  [displayThreadId]: nextSuggestions,
                }));
              }
            })
            .catch(() => {
              if (
                deletedThreadIdsRef.current.has(displayThreadId) ||
                suggestionTurnRef.current[displayThreadId] !== suggestionTurn ||
                !includeSuggestMore
              ) {
                return;
              }
              setSuggestionsByThread((prev) => ({
                ...prev,
                [displayThreadId]: ensureSuggestMoreChip([], true, 4),
              }));
            });
        }
      } catch (err) {
        const errMsg = isApiError(err) ? err.message : "Lost connection to Genie stream.";
        if (!deletedThreadIdsRef.current.has(displayThreadId)) {
          updateThreadEntries(displayThreadId, (entries) => [
            ...entries.map((entry) =>
              payload.userEntryId && entry.id === payload.userEntryId && entry.kind === "user"
                ? { ...entry, failed: true, errorMessage: errMsg }
                : entry,
            ),
            {
              id: `err-${Date.now()}`,
              kind: "error",
              code: isApiError(err) ? err.code : "STREAM_ERROR",
              message: errMsg,
              requestId: payload.requestId,
              retryInfo: isApiError(err) ? err.details : undefined,
            },
          ]);
        }
      } finally {
        if (payload.approvalEntryId) {
          setSubmittingApprovalId((curr) =>
            curr === payload.approvalEntryId ? null : curr,
          );
        }
        // Resolve any still-pending tool trace rows without re-creating a deleted thread.
        setThreads((prev) => {
          const idx = prev.findIndex((t) => t.id === displayThreadId);
          if (idx === -1) return prev;
          const current = prev[idx];
          const hasPending = current.entries.some(
            (item) => item.kind === "tool" && item.result === undefined,
          );
          if (!hasPending) return prev;
          const next = [...prev];
          next[idx] = {
            ...current,
            entries: current.entries.map((item) =>
              item.kind === "tool" && item.result === undefined
                ? {
                    ...item,
                    result: { cancelled: true },
                    isError: true,
                    errorCode: controller.signal.aborted ? "CANCELLED" : "INCOMPLETE",
                    errorMessage: controller.signal.aborted
                      ? "Request stopped before this tool finished."
                      : "Stream ended before this tool returned a result.",
                    durationMs: Math.max(1, Date.now() - item.startedAt),
                  }
                : item,
            ),
          };
          persistThreads(next);
          return next;
        });
        if (abortRef.current === controller) {
          setStreaming(false);
          abortRef.current = null;
        }
        void queryClient.invalidateQueries({ queryKey: ["cart"] });
      }
    },
    [
      activeCartOriginThreadId,
      cart?.restaurant_name,
      persistThreads,
      playVoice,
      queryClient,
      recordCartOrigin,
      updateThreadEntries,
    ],
  );

  const handleSend = async (overrideText?: string) => {
    const text = (overrideText ?? input).trim().slice(0, CHAT_MESSAGE_MAX_LENGTH);
    if (!text || streaming || !profile) return;
    if (voiceInput.isRecording) voiceInput.cancelRecording();
    voiceInput.clearError();
    voiceOutput.stop();
    const threadId = activeThreadId || makeThreadId(profile.id);
    if (!activeThreadId) setActiveThreadId(threadId);
    const requestId = makeRequestId();
    const userEntryId = `usr-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    setInput("");
    setSuggestionsByThread((prev) => ({ ...prev, [threadId]: [] }));

    updateThreadEntries(
      threadId,
      (entries) => [
        // Any still-pending approval card is superseded by a new unrelated user message.
        ...entries.map((entry) =>
          entry.kind === "approval" && entry.status === "pending"
            ? { ...entry, status: "declined" as const }
            : entry,
        ),
        {
          id: userEntryId,
          kind: "user",
          text,
          at: new Date().toISOString(),
          requestId,
        },
      ],
      text,
    );

    await runChatStream({ threadId, message: text, requestId, userEntryId });
  };

  const handleRedoMessage = async (entry: Extract<ChatEntry, { kind: "user" }>) => {
    if (streaming || !profile) return;
    const threadId = activeThreadId || makeThreadId(profile.id);
    const requestId = entry.requestId || makeRequestId();
    voiceOutput.stop();
    setSuggestionsByThread((prev) => ({ ...prev, [threadId]: [] }));

    // Clear failed state & previous error cards for this requestId without duplicating the user bubble.
    updateThreadEntries(threadId, (entries) =>
      entries
        .filter((item) => !(item.kind === "error" && item.requestId && item.requestId === requestId))
        .map((item) =>
          item.id === entry.id && item.kind === "user"
            ? { ...item, requestId, failed: false, errorMessage: undefined }
            : item,
        ),
    );

    await runChatStream({
      threadId,
      message: entry.text,
      requestId,
      userEntryId: entry.id,
    });
  };

  const handleApprovalDecision = async (
    entry: Extract<ChatEntry, { kind: "approval" }>,
    approve: boolean,
    ackHighValue: boolean,
  ) => {
    if (submittingApprovalId || streaming || entry.status !== "pending") return;
    setSubmittingApprovalId(entry.id);
    await runChatStream({
      threadId: entry.threadId,
      uiThreadId: activeThreadId || entry.threadId,
      approve,
      requestId: makeRequestId(),
      ack_high_value: approve && entry.actionType === "place_order" ? ackHighValue : undefined,
      pendingAction: entry.actionType ?? "place_order",
      actionId: entry.actionId,
      approvalEntryId: entry.id,
    });
  };

  const handleNewThread = () => {
    if (!profile) return;
    abortRef.current?.abort();
    voiceOutput.stop();
    voiceInput.cancelRecording();
    setEditingMessageId(null);
    setEditingMessageText("");
    setMobileThreadsOpen(false);
    setActiveThreadId(makeThreadId(profile.id));
  };

  const handleSelectThread = (id: string) => {
    setMobileThreadsOpen(false);
    if (id === activeThreadId) return;
    abortRef.current?.abort();
    voiceOutput.stop();
    voiceInput.cancelRecording();
    setEditingMessageId(null);
    setEditingMessageText("");
    setActiveThreadId(id);
  };

  const handleDeleteThread = (id: string) => {
    deletedThreadIdsRef.current.add(id);
    if (activeThreadId === id) {
      abortRef.current?.abort();
      voiceOutput.stop();
      voiceInput.cancelRecording();
      setEditingMessageId(null);
      setEditingMessageText("");
    }
    if (editingThreadId === id) {
      setEditingThreadId(null);
      setEditingTitle("");
    }
    setThreads((prev) => {
      const next = prev.filter((t) => t.id !== id);
      persistThreads(next);
      return next;
    });
    if (activeThreadId === id && profile) {
      setActiveThreadId(makeThreadId(profile.id));
    }
  };

  const handleStartRename = (thread: SavedThread) => {
    setEditingThreadId(thread.id);
    setEditingTitle(thread.title);
  };

  const handleCommitRename = () => {
    if (!editingThreadId) return;
    const trimmed = editingTitle.trim();
    if (trimmed) {
      setThreads((prev) => {
        const next = prev.map((t) =>
          t.id === editingThreadId ? { ...t, title: trimmed.slice(0, 60) } : t,
        );
        persistThreads(next);
        return next;
      });
    }
    setEditingThreadId(null);
    setEditingTitle("");
  };

  const handleCancelRename = () => {
    setEditingThreadId(null);
    setEditingTitle("");
  };

  const handleStartEditMessage = (entry: Extract<ChatEntry, { kind: "user" }>) => {
    if (streaming || submittingEditId) return;
    setEditingMessageId(entry.id);
    setEditingMessageText(entry.text);
  };

  const handleCancelEditMessage = () => {
    if (submittingEditId) return;
    setEditingMessageId(null);
    setEditingMessageText("");
  };

  const handleCommitEditMessage = async (
    entry: Extract<ChatEntry, { kind: "user" }>,
  ) => {
    if (streaming || submittingEditId || !profile) return;
    const trimmed = editingMessageText.trim().slice(0, CHAT_MESSAGE_MAX_LENGTH);
    if (!trimmed) return;
    if (trimmed === entry.text) {
      setEditingMessageId(null);
      setEditingMessageText("");
      return;
    }

    const threadId = activeThreadId || makeThreadId(profile.id);
    const requestId = makeRequestId();
    if (voiceInput.isRecording) voiceInput.cancelRecording();
    voiceInput.clearError();
    voiceOutput.stop();
    setSubmittingEditId(entry.id);
    setSuggestionsByThread((prev) => ({ ...prev, [threadId]: [] }));

    updateThreadEntries(threadId, (entries) =>
      entries.map((item) => {
        if (item.kind === "approval" && item.status === "pending") {
          return { ...item, status: "declined" as const };
        }
        if (item.id === entry.id && item.kind === "user") {
          return {
            ...item,
            text: trimmed,
            requestId,
            failed: false,
            errorMessage: undefined,
          };
        }
        return item;
      }),
    );

    setEditingMessageId(null);
    setEditingMessageText("");
    try {
      await runChatStream({
        threadId,
        message: trimmed,
        requestId,
        userEntryId: entry.id,
      });
    } finally {
      setSubmittingEditId((curr) => (curr === entry.id ? null : curr));
    }
  };

  const handleOpenFeedback = (messageId: string, rating: 1 | -1) => {
    setFeedbackError(null);
    setFeedbackTarget({ messageId, rating });
  };

  const handleSubmitFeedback = async (reason: string) => {
    if (!feedbackTarget || !activeThreadId) return;
    setFeedbackSubmitting(true);
    setFeedbackError(null);
    try {
      await api.submitChatFeedback({
        thread_id: activeThreadId,
        message_id: feedbackTarget.messageId,
        rating: feedbackTarget.rating,
        ...(reason ? { reason } : {}),
      });
      updateThreadEntries(activeThreadId, (entries) =>
        entries.map((item) =>
          item.kind === "assistant" && item.id === feedbackTarget.messageId
            ? { ...item, rating: feedbackTarget.rating }
            : item,
        ),
      );
      setFeedbackTarget(null);
    } catch (err) {
      setFeedbackError(
        isApiError(err) ? err.message : "Could not save your feedback. Please try again.",
      );
    } finally {
      setFeedbackSubmitting(false);
    }
  };

  const safetySummaryCard = profile ? (
    <div className="p-3 border-t border-outline-variant space-y-2 shrink-0">
      <div className="rounded-xl bg-surface-lowest border border-border-ink p-3 space-y-1.5 text-[12px]">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
            Safety &amp; lock
          </span>
          <Link
            href="/profile"
            onClick={() => setMobileThreadsOpen(false)}
            className="text-[11px] font-semibold text-primary hover:underline shrink-0"
          >
            Change
          </Link>
        </div>
        <div className="flex justify-between gap-2">
          <span className="text-on-surface-variant">Diet</span>
          <span className="font-semibold">{DIET_LABEL[profile.diet]}</span>
        </div>
        <div className="flex justify-between gap-2">
          <span className="text-on-surface-variant">Allergens</span>
          <span className="font-semibold text-right truncate">
            {profile.allergens.length
              ? profile.allergens.map(formatAllergenName).join(", ")
              : "None"}
          </span>
        </div>
        <div className="flex justify-between gap-2">
          <span className="text-on-surface-variant">City</span>
          <span className="font-semibold truncate">{profile.city || "None"}</span>
        </div>
      </div>
    </div>
  ) : null;

  const cartPanel = (
    <div className="flex flex-col h-full">
      <div className="p-4 border-b border-outline-variant flex items-center justify-between gap-2">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
            Live cart
          </p>
          <p className="font-headline font-semibold text-[18px] leading-6">
            {cart?.restaurant_name || "No kitchen yet"}
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="px-2.5 py-0.5 rounded-full bg-surface-low border border-outline-variant font-mono text-[11px] font-medium">
            {cart?.item_count ?? 0} item{(cart?.item_count ?? 0) === 1 ? "" : "s"}
          </span>
          <button
            type="button"
            onClick={() => setMobileCartOpen(false)}
            className="lg:hidden p-1 rounded-full hover:bg-surface-low cursor-pointer"
            aria-label="Close cart drawer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Address box */}
      <div className="mx-4 mt-3 rounded-xl bg-surface-low border border-outline-variant p-3 flex items-start justify-between gap-2">
        <div className="flex items-start gap-2 min-w-0">
          <MapPin className="w-4 h-4 text-primary shrink-0 mt-0.5" />
          <div className="min-w-0">
            <p className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
              Delivering to
            </p>
            <p className="text-[12px] font-semibold truncate">
              {profile?.address?.trim() || "None"}
            </p>
          </div>
        </div>
        <Link href="/profile" className="text-[11px] font-semibold text-primary hover:underline shrink-0">
          Change
        </Link>
      </div>

      {/* Cart lines */}
      <div className="flex-1 min-h-0 overflow-y-auto px-4 py-3 space-y-2.5">
        {cart?.reset_reason === "STALE" && (
          <div className="rounded-xl bg-tertiary-container text-on-tertiary-container border border-border-ink p-2.5 text-[11px] font-semibold">
            Your earlier cart had expired. Start a fresh order anytime.
          </div>
        )}
        {!cart || cart.items.length === 0 ? (
          <div className="rounded-xl border border-dashed border-outline-variant p-6 text-center space-y-2 mt-2">
            <ShoppingBag className="w-6 h-6 text-on-surface-variant mx-auto" />
            <p className="text-[13px] font-medium text-on-surface-variant">
              Ask Genie to add dishes, or browse kitchens manually.
            </p>
            <Link
              href="/browse"
              className="inline-block text-[12px] font-semibold text-primary hover:underline"
            >
              Browse restaurants →
            </Link>
          </div>
        ) : (
          <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink p-3 space-y-3 paper-card-sm">
            <div className="flex items-center justify-between gap-2 pb-2 border-b border-surface-container">
              <span className="text-[12px] font-bold truncate">
                {cart.restaurant_name}
              </span>
              {cart.eta_minutes && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-tertiary-container border border-border-ink font-mono text-[10px] shrink-0">
                  <Clock className="w-2.5 h-2.5" />
                  {cart.eta_minutes}m
                </span>
              )}
            </div>

            {cart.items.map((line) => (
              <div key={line.dish_id} className="space-y-1.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-[13px] font-semibold leading-4">{line.name}</p>
                    <p className="text-[11px] font-mono text-on-surface-variant">
                      {formatPaise(line.unit_price_paise)} each
                    </p>
                  </div>
                  <span className="font-mono text-[13px] font-medium tabular-nums shrink-0">
                    {formatPaise(line.line_total_paise)}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <button
                    type="button"
                    disabled={globalCartBusy}
                    onClick={() => removeFromCart.mutate(line.dish_id)}
                    aria-label={`Remove ${line.name}`}
                    className="p-1 text-on-surface-variant hover:text-error cursor-pointer disabled:opacity-50"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                  <div className="inline-flex items-center gap-1 rounded-full bg-surface-low border border-border-ink p-0.5">
                    <button
                      type="button"
                      disabled={globalCartBusy}
                      onClick={() =>
                        line.qty <= 1
                          ? removeFromCart.mutate(line.dish_id)
                          : addToCart.mutate({
                              dish_id: line.dish_id,
                              qty: line.qty - 1,
                              mode: "set",
                            })
                      }
                      aria-label={`Decrease ${line.name}`}
                      className="w-6 h-6 rounded-full hover:bg-surface-container flex items-center justify-center cursor-pointer disabled:opacity-50"
                    >
                      <Minus className="w-3 h-3" />
                    </button>
                    <span className="min-w-[18px] text-center font-mono text-[12px] font-semibold tabular-nums">
                      {line.qty}
                    </span>
                    <button
                      type="button"
                      disabled={globalCartBusy}
                      onClick={() =>
                        addToCart.mutate({
                          dish_id: line.dish_id,
                          qty: line.qty + 1,
                          mode: "set",
                        })
                      }
                      aria-label={`Increase ${line.name}`}
                      className="w-6 h-6 rounded-full bg-primary text-on-primary flex items-center justify-center cursor-pointer disabled:opacity-50"
                    >
                      <Plus className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {cart?.exceeds_budget && (
          <div className="rounded-xl bg-tertiary-container text-on-tertiary-container border border-tertiary p-2.5 text-[11px] font-semibold">
            Above your default budget ({formatPaise(profile?.default_budget_paise ?? 0)}).
          </div>
        )}

        {cart?.requires_high_value_ack && (
          <div className="rounded-xl bg-tertiary-container text-on-tertiary-container border border-border-ink p-2.5 text-[11px] font-semibold flex items-start gap-1.5">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>Cart &gt; ₹2,000 requires explicit confirmation before ordering.</span>
          </div>
        )}
      </div>

      {/* Cart footer */}
      <div className="p-4 [@media(max-height:700px)]:p-3 border-t border-outline-variant bg-surface-lowest space-y-3 [@media(max-height:700px)]:space-y-2 shrink-0">
        <div className="flex items-center justify-between text-[13px] text-on-surface-variant">
          <span>Subtotal</span>
          <span className="font-mono tabular-nums">
            {formatPaise(cart?.subtotal_paise ?? 0)}
          </span>
        </div>
        <div className="flex items-center justify-between">
          <span className="font-semibold text-[15px]">Total</span>
          <span className="font-headline font-bold text-[22px] tabular-nums">
            {formatPaise(cart?.total_paise ?? 0)}
          </span>
        </div>
        <button
          type="button"
          disabled={!cart || cart.item_count === 0}
          onClick={() => {
            setMobileCartOpen(false);
            setPreviewModalOpen(true);
          }}
          className="w-full py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
        >
          Preview order →
        </button>
        <p className="text-[11px] text-center text-on-surface-variant">
          You&apos;ll review everything before your order is placed.
        </p>
      </div>
    </div>
  );

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] sm:h-[calc(100dvh-4rem)] max-w-[1600px] mx-auto overflow-hidden">
      {/* Left Thread Sidebar (desktop) */}
      {sidebarOpen && (
        <aside className="hidden md:flex w-64 shrink-0 flex-col border-r border-outline-variant bg-surface-low">
          <div className="p-3 border-b border-outline-variant flex items-center gap-2">
            <button
              type="button"
              onClick={handleNewThread}
              className="flex-1 inline-flex items-center justify-center gap-1.5 py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-container cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              New craving
            </button>
            <button
              type="button"
              onClick={() => setSidebarOpen(false)}
              title="Collapse sidebar"
              aria-label="Collapse sidebar"
              className="p-2 rounded-full hover:bg-surface-container cursor-pointer"
            >
              <PanelLeftClose className="w-4 h-4" />
            </button>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-3">
            {threads.length === 0 ? (
              <p className="text-[12px] text-on-surface-variant px-2 py-4 text-center">
                Your conversations are saved here per user.
              </p>
            ) : (
              groupedThreads.map((group) => (
                <section key={group.label} className="space-y-1">
                  <h3 className="px-2 pt-1 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                    {group.label}
                  </h3>
                  {group.threads.map((thread) => {
                    const active = thread.id === activeThreadId;
                    const isEditing = editingThreadId === thread.id;
                    return (
                      <div
                        key={thread.id}
                        className={cn(
                          "group rounded-xl border px-2.5 py-2 flex flex-col gap-0.5 transition-colors",
                          active
                            ? "bg-surface-lowest border-border-ink paper-card-sm"
                            : "border-transparent hover:bg-surface-container",
                        )}
                      >
                        {isEditing ? (
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              handleCommitRename();
                            }}
                            className="flex items-center gap-1 min-w-0"
                          >
                            <input
                              type="text"
                              value={editingTitle}
                              onChange={(e) => setEditingTitle(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === "Escape") {
                                  handleCancelRename();
                                }
                              }}
                              autoFocus
                              maxLength={60}
                              aria-label="Rename conversation"
                              className="flex-1 min-w-0 px-2 py-0.5 rounded bg-surface-low border border-border-ink text-[12px] font-semibold focus:outline-none"
                            />
                            <button
                              type="submit"
                              aria-label="Apply conversation name"
                              title="Apply"
                              className="p-1 text-secondary hover:opacity-80 cursor-pointer shrink-0"
                            >
                              <Check className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={handleCancelRename}
                              aria-label="Cancel renaming conversation"
                              title="Cancel"
                              className="p-1 text-on-surface-variant hover:text-error cursor-pointer shrink-0"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          </form>
                        ) : (
                          <>
                            <div className="flex items-center justify-between gap-1.5 min-w-0">
                              <button
                                type="button"
                                onClick={() => handleSelectThread(thread.id)}
                                className="flex-1 text-left min-w-0 cursor-pointer"
                              >
                                <p className="text-[13px] font-semibold truncate">{thread.title}</p>
                              </button>
                              <div
                                className={cn(
                                  "flex items-center gap-0.5 shrink-0 transition-opacity",
                                  active
                                    ? "opacity-100"
                                    : "opacity-0 group-hover:opacity-100 focus-within:opacity-100",
                                )}
                              >
                                <button
                                  type="button"
                                  onClick={() => handleStartRename(thread)}
                                  aria-label={`Rename thread ${thread.title}`}
                                  title="Rename chat"
                                  className="p-1 text-on-surface-variant hover:text-primary cursor-pointer"
                                >
                                  <Pencil className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDeleteThread(thread.id)}
                                  aria-label={`Delete thread ${thread.title}`}
                                  title="Delete chat"
                                  className="p-1 text-on-surface-variant hover:text-error cursor-pointer"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleSelectThread(thread.id)}
                              className="w-full text-left cursor-pointer"
                            >
                              <p className="text-[11px] tabular-nums text-on-surface-variant whitespace-nowrap leading-tight">
                                {formatThreadDateTime(thread.updatedAt)}
                              </p>
                            </button>
                          </>
                        )}
                      </div>
                    );
                  })}
                </section>
              ))
            )}
          </div>

          {/* Safety summary card */}
          {safetySummaryCard}
        </aside>
      )}

      {/* Main Chat Pane */}
      <section className="flex-1 min-w-0 flex flex-col bg-surface">
        {/* Chat top bar */}
        <div className="px-4 py-3 border-b border-outline-variant flex items-center justify-between gap-3 bg-surface/95">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileThreadsOpen(true)}
              title="Open threads"
              aria-label="Open threads"
              className="md:hidden inline-flex p-1.5 rounded-full border border-border-ink bg-surface-lowest hover:bg-surface-low cursor-pointer shrink-0"
            >
              <PanelLeftOpen className="w-4 h-4" />
            </button>
            {!sidebarOpen && (
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                title="Open sidebar"
                aria-label="Open sidebar"
                className="hidden md:inline-flex p-1.5 rounded-full border border-border-ink bg-surface-lowest hover:bg-surface-low cursor-pointer"
              >
                <PanelLeftOpen className="w-4 h-4" />
              </button>
            )}
            <h1 className="font-headline font-semibold text-[22px] leading-7 truncate">
              Feast with Genie
            </h1>
            <span className="hidden sm:inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-tertiary-container text-on-tertiary-container border border-border-ink text-[11px] font-bold">
              <Sparkles className="w-3 h-3" />
              Genie AI Assistant
            </span>
            {chatContext && (
              <>
                <span
                  className="hidden xl:inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-surface-lowest text-on-surface-variant border border-outline-variant text-[11px] font-medium"
                  title={chatContext.meal_hint}
                >
                  <Clock className="w-3 h-3 text-primary" />
                  {chatContext.meal_label}
                </span>
                {chatContext.weather && (
                  <span
                    className="hidden xl:inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-surface-lowest text-on-surface-variant border border-outline-variant text-[11px] font-medium"
                    title={`${chatContext.weather.condition_text} near ${chatContext.weather.location_name} · ${chatContext.weather.food_hint}`}
                  >
                    <CloudSun className="w-3 h-3 text-primary" />
                    {Math.round(chatContext.weather.temp_c)}°C {chatContext.weather.condition_text}{" "}
                    <span className="text-on-surface-variant/70">
                      · {chatContext.weather.location_name}
                    </span>
                  </span>
                )}
              </>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => {
                const next = !voiceOutput.autoPlay;
                voiceOutput.setAutoPlay(next);
                if (!next) voiceOutput.stop();
              }}
              aria-pressed={voiceOutput.autoPlay}
              title={
                voiceOutput.autoPlay
                  ? "Auto-read replies is on (click to turn off)"
                  : "Auto-read replies is off (click to enable)"
              }
              className={cn(
                "inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-full border text-[11px] font-semibold cursor-pointer transition-colors",
                voiceOutput.autoPlay
                  ? "bg-secondary-container text-secondary border-secondary"
                  : "bg-surface-lowest text-on-surface-variant border-outline-variant hover:border-border-ink hover:text-on-surface",
              )}
            >
              {voiceOutput.autoPlay ? (
                <Volume2 className="w-3.5 h-3.5" />
              ) : (
                <VolumeX className="w-3.5 h-3.5" />
              )}
              <span className="hidden sm:inline">
                {voiceOutput.autoPlay ? "Auto-read on" : "Auto-read"}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setMobileCartOpen(true)}
              className="lg:hidden inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] font-semibold cursor-pointer"
            >
              <ShoppingBag className="w-3.5 h-3.5 text-primary" />
              {cart?.item_count ?? 0} · {formatPaise(cart?.total_paise ?? 0)}
            </button>
          </div>
        </div>

        {/* Message Scroll Area */}
        <div
          ref={scrollRef}
          className="flex-1 overflow-y-auto px-4 md:px-6 py-5 space-y-4"
        >
          {profile && profile.profile_complete === false && (
            <div className="max-w-3xl mx-auto">
              <ProfileRequiredBanner missingFields={profile.missing_profile_fields} />
            </div>
          )}

          {activeEntries.length === 0 ? (
            <div className="max-w-xl mx-auto py-10 space-y-6 text-center">
              <span className="w-14 h-14 mx-auto rounded-2xl bg-tertiary-container text-on-tertiary-container border-2 border-border-ink paper-card flex items-center justify-center">
                <Sparkles className="w-7 h-7" />
              </span>
              <div className="space-y-2">
                <h2 className="font-headline font-bold text-[28px] leading-9">
                  What are you craving today?
                </h2>
                <p className="text-[14px] leading-6 text-on-surface-variant">
                  Ask naturally. Genie searches live menus over{" "}
                  <span className="font-mono text-[12px]">/mcp</span>, enforces your{" "}
                  <strong>{profile ? DIET_LABEL[profile.diet] : "veg"}</strong> lock
                  {profile?.allergens.length
                    ? ` and blocks ${profile.allergens.map(formatAllergenName).join(", ")}`
                    : ""}
                  , and always pauses for your confirmation before placing an order.
                </p>
              </div>
              {chatContext && (
                <div className="flex flex-wrap justify-center gap-2">
                  <span
                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-low border border-outline-variant text-[12px] font-medium text-on-surface-variant"
                    title={chatContext.meal_hint}
                  >
                    <Clock className="w-3.5 h-3.5 text-primary" />
                    {chatContext.meal_label} ({chatContext.local_time})
                  </span>
                  {chatContext.weather && (
                    <span
                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-low border border-outline-variant text-[12px] font-medium text-on-surface-variant"
                      title={chatContext.weather.food_hint}
                    >
                      <CloudSun className="w-3.5 h-3.5 text-primary" />
                      {Math.round(chatContext.weather.temp_c)}°C, {chatContext.weather.condition_text}
                      {" "}
                      <span className="text-on-surface-variant/70">
                        · {chatContext.weather.location_name}
                      </span>
                    </span>
                  )}
                </div>
              )}
              <div className="flex flex-wrap justify-center gap-2">
                {QUICK_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => handleSend(prompt)}
                    className="px-4 py-2 rounded-full bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm text-[13px] font-medium hover:bg-surface-low cursor-pointer transition-colors"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="max-w-3xl mx-auto space-y-4">
              {activeEntries.map((entry, entryIndex) => {
                if (entry.kind === "user") {
                  const isEditingMessage = editingMessageId === entry.id;
                  const isSubmittingThisEdit = submittingEditId === entry.id;
                  const textareaRows = Math.min(
                    6,
                    Math.max(2, editingMessageText.split("\n").length),
                  );

                  return (
                    <div
                      key={`${entry.id}-${entryIndex}`}
                      className="group flex flex-col items-end gap-1"
                    >
                      {isEditingMessage ? (
                        <form
                          onSubmit={(e) => {
                            e.preventDefault();
                            void handleCommitEditMessage(entry);
                          }}
                          className="w-full max-w-[92%] sm:max-w-[82%] flex items-end gap-1.5"
                        >
                          <textarea
                            value={editingMessageText}
                            onChange={(e) => setEditingMessageText(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Escape") {
                                handleCancelEditMessage();
                              } else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                                e.preventDefault();
                                void handleCommitEditMessage(entry);
                              }
                            }}
                            rows={textareaRows}
                            maxLength={4000}
                            autoFocus
                            disabled={isSubmittingThisEdit || streaming}
                            aria-label="Edit your message"
                            className="flex-1 min-w-0 rounded-2xl rounded-tr-sm bg-surface-lowest text-on-surface border-2 border-border-ink paper-card-sm px-3.5 py-2 text-[14px] leading-5 resize-y focus:outline-none focus:ring-2 focus:ring-primary/40 disabled:opacity-60"
                          />
                          <div className="flex flex-col sm:flex-row items-center gap-1 shrink-0 pb-0.5">
                            <button
                              type="submit"
                              disabled={
                                isSubmittingThisEdit ||
                                streaming ||
                                !editingMessageText.trim()
                              }
                              aria-label="Apply edited message"
                              title="Apply & resend"
                              className="inline-flex items-center justify-center w-8 h-8 rounded-full bg-secondary text-on-secondary border border-border-ink hover:opacity-90 cursor-pointer disabled:opacity-50"
                            >
                              {isSubmittingThisEdit ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <Check className="w-4 h-4" />
                              )}
                            </button>
                            <button
                              type="button"
                              onClick={handleCancelEditMessage}
                              disabled={isSubmittingThisEdit}
                              aria-label="Discard edited message"
                              title="Discard changes"
                              className="inline-flex items-center justify-center w-8 h-8 rounded-full bg-surface-lowest text-on-surface border border-border-ink hover:bg-surface-low cursor-pointer disabled:opacity-50"
                            >
                              <X className="w-4 h-4" />
                            </button>
                          </div>
                        </form>
                      ) : (
                        <div className="flex items-center justify-end gap-1.5 max-w-[92%] sm:max-w-[85%]">
                          <button
                            type="button"
                            disabled={streaming || submittingEditId !== null}
                            onClick={() => handleStartEditMessage(entry)}
                            aria-label="Edit message"
                            title="Edit message"
                            className="inline-flex items-center justify-center w-7 h-7 rounded-full border border-transparent text-on-surface-variant hover:border-outline-variant hover:bg-surface-low hover:text-primary transition-opacity cursor-pointer shrink-0 opacity-100 md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100 disabled:opacity-30 disabled:cursor-not-allowed"
                          >
                            <Pencil className="w-3.5 h-3.5" />
                          </button>
                          <div className="min-w-0 rounded-2xl rounded-tr-sm bg-primary text-on-primary border-[1.5px] border-border-ink paper-card-sm px-4 py-2.5 text-[14px] leading-5 font-medium whitespace-pre-wrap break-words">
                            {entry.text}
                          </div>
                        </div>
                      )}
                      {entry.failed && !isEditingMessage && (
                        <button
                          type="button"
                          disabled={streaming}
                          onClick={() => void handleRedoMessage(entry)}
                          aria-label={`Redo message: ${entry.text}`}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-error-container text-on-error-container border border-error text-[11px] font-semibold hover:opacity-90 cursor-pointer disabled:opacity-50"
                        >
                          <RotateCcw className="w-3 h-3" />
                          Redo
                        </button>
                      )}
                    </div>
                  );
                }

                if (entry.kind === "assistant") {
                  const isThisActive = voiceOutput.activeMessageId === entry.id;
                  const isLoadingAudio = isThisActive && voiceOutput.status === "loading";
                  const isPlayingAudio = isThisActive && voiceOutput.status === "playing";
                  const isPausedAudio = isThisActive && voiceOutput.status === "paused";
                  const hasTtsError = voiceOutput.errorMessageId === entry.id && voiceOutput.errorText;
                  const showDynamicChips =
                    entryIndex === latestAssistantIndex && activeSuggestions.length > 0;

                  return (
                    <div key={`${entry.id}-${entryIndex}`} className="flex items-start gap-2.5">
                      <span className="w-8 h-8 rounded-full bg-tertiary text-on-tertiary border border-border-ink flex items-center justify-center shrink-0 mt-0.5">
                        <Sparkles className="w-4 h-4" />
                      </span>
                      <div className="max-w-[85%] min-w-0 space-y-1.5">
                        <div className="rounded-2xl rounded-tl-sm bg-surface-lowest border-[1.5px] border-border-ink paper-card-sm px-4 py-3">
                          <GenieMarkdown content={entry.text} />
                        </div>
                        <div className="flex flex-wrap items-center gap-1 pl-1">
                          <button
                            type="button"
                            onClick={() => voiceOutput.toggleMessage(entry.id, entry.text)}
                            aria-label={
                              isPlayingAudio
                                ? "Pause speech"
                                : isPausedAudio
                                  ? "Resume speech"
                                  : "Listen to reply"
                            }
                            title={
                              isPlayingAudio
                                ? "Pause"
                                : isPausedAudio
                                  ? "Resume"
                                  : "Listen"
                            }
                            className={cn(
                              "inline-flex items-center justify-center gap-1 h-7 px-2 rounded-full border text-[11px] font-semibold transition-colors cursor-pointer",
                              isThisActive
                                ? "bg-tertiary-container text-on-tertiary-container border-border-ink"
                                : "border-transparent text-on-surface-variant hover:border-outline-variant hover:bg-surface-low",
                            )}
                          >
                            {isLoadingAudio ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : isPlayingAudio ? (
                              <Pause className="w-3.5 h-3.5" />
                            ) : isPausedAudio ? (
                              <Play className="w-3.5 h-3.5" />
                            ) : (
                              <Volume2 className="w-3.5 h-3.5" />
                            )}
                            {isPlayingAudio ? "Pause" : isPausedAudio ? "Resume" : "Listen"}
                          </button>
                          {isThisActive && (
                            <button
                              type="button"
                              onClick={() => voiceOutput.stop()}
                              aria-label="Stop speech"
                              title="Stop"
                              className="inline-flex items-center justify-center w-7 h-7 rounded-full border border-border-ink bg-surface-lowest text-on-surface hover:bg-surface-low transition-colors cursor-pointer"
                            >
                              <Square className="w-3 h-3 fill-current" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleOpenFeedback(entry.id, 1)}
                            aria-label="Thumbs up"
                            title="Helpful response"
                            className={cn(
                              "inline-flex items-center justify-center w-7 h-7 rounded-full border transition-colors cursor-pointer",
                              entry.rating === 1
                                ? "bg-secondary-container text-secondary border-secondary"
                                : "border-transparent text-on-surface-variant hover:border-outline-variant hover:bg-surface-low",
                            )}
                          >
                            <ThumbsUp className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleOpenFeedback(entry.id, -1)}
                            aria-label="Thumbs down"
                            title="Needs improvement"
                            className={cn(
                              "inline-flex items-center justify-center w-7 h-7 rounded-full border transition-colors cursor-pointer",
                              entry.rating === -1
                                ? "bg-error-container text-error border-error"
                                : "border-transparent text-on-surface-variant hover:border-outline-variant hover:bg-surface-low",
                            )}
                          >
                            <ThumbsDown className="w-3.5 h-3.5" />
                          </button>
                          {hasTtsError && (
                            <span className="text-[11px] text-error ml-1">
                              {voiceOutput.errorText}
                            </span>
                          )}
                        </div>
                        {showDynamicChips && (
                          <div className="flex flex-wrap gap-1.5 pt-1 pl-1">
                            {activeSuggestions.map((chip) => (
                              <button
                                key={chip}
                                type="button"
                                disabled={streaming}
                                onClick={() => void handleSend(chip)}
                                className="px-3 py-1 rounded-full bg-surface-lowest border border-outline-variant text-[12px] font-medium hover:border-border-ink cursor-pointer disabled:opacity-50"
                              >
                                {chip}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  );
                }

                if (entry.kind === "tool") {
                  const turnDishPlan = turnDishPlans.get(entryIndex);
                  return (
                    <div key={`${entry.id}-${entryIndex}`} className="space-y-2.5">
                      <ToolTraceRow entry={entry} />
                      {turnDishPlan &&
                        (turnDishPlan.awaitingReply ? (
                          <div className="pl-0 sm:pl-10">
                            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-surface-low border border-outline-variant text-[12px] text-on-surface-variant">
                              <Loader2 className="w-3.5 h-3.5 animate-spin text-primary shrink-0" />
                              Found {turnDishPlan.totalCount} matching{" "}
                              {turnDishPlan.totalCount === 1 ? "dish" : "dishes"} — matching
                              cards to Genie&apos;s reply…
                            </div>
                          </div>
                        ) : (
                          <ChatDishCards
                            dishes={turnDishPlan.featured}
                            allDishes={turnDishPlan.allDishes}
                            threadId={activeThreadId}
                            cartOriginThreadId={activeCartOriginThreadId}
                            threadHasCartRestaurant={threadHasCartRestaurant}
                            onCartOriginChange={recordCartOrigin}
                            onExplainDifferentRestaurant={(dish, currentRestaurant) => {
                              updateThreadEntries(activeThreadId, (entries) => [
                                ...entries,
                                {
                                  id: `asst-mismatch-${Date.now()}`,
                                  kind: "assistant",
                                  text:
                                    `Only items from one restaurant can be ordered at a time. ` +
                                    `Your cart currently has items from **${currentRestaurant}**. ` +
                                    `Would you like to replace your existing cart with **${dish.name}**` +
                                    `${dish.restaurant_name ? ` from **${dish.restaurant_name}**` : ""}?`,
                                  at: new Date().toISOString(),
                                },
                              ]);
                            }}
                          />
                        ))}
                    </div>
                  );
                }

                if (entry.kind === "preview") {
                  const p = entry.preview;
                  return (
                    <div
                      key={`${entry.id}-${entryIndex}`}
                      className="rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-4 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-outline-variant">
                        <div className="flex items-center gap-2">
                          <ShieldCheck className="w-4 h-4 text-secondary" />
                          <span className="font-semibold text-[14px]">
                            Order Summary · {p.restaurant_name ?? "Twiggy Kitchen"}
                          </span>
                        </div>
                        <span className="px-2 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-semibold">
                          Safety checks passed
                        </span>
                      </div>

                      {p.items && p.items.length > 0 && (
                        <div className="space-y-1 text-[13px]">
                          {p.items.map((item) => (
                            <div key={item.dish_id} className="flex justify-between gap-2">
                              <span>
                                {item.qty} × {item.name}
                              </span>
                              <span className="font-mono tabular-nums">
                                {formatRupees(item.line_total_inr)}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="flex items-center justify-between pt-2 border-t border-surface-container">
                        <span className="text-[12px] font-mono text-on-surface-variant">
                          {p.eta_minutes ? `ETA ${p.eta_minutes} min` : "Ready to confirm"}
                        </span>
                        <span className="font-headline font-bold text-[20px] tabular-nums">
                          {formatRupees(p.total_inr)}
                        </span>
                      </div>
                    </div>
                  );
                }

                if (entry.kind === "approval") {
                  const ackChecked = Boolean(highValueChecks[entry.id]);
                  const canApprove =
                    entry.status === "pending" &&
                    (!entry.requiresHighValueAck || ackChecked) &&
                    !streaming;

                  return (
                    <div
                      key={`${entry.id}-${entryIndex}`}
                      className="rounded-2xl bg-tertiary-container text-on-tertiary-container border-2 border-border-ink paper-card p-4 space-y-3"
                    >
                      <div className="flex items-start gap-2.5">
                        <ShieldAlert className="w-5 h-5 shrink-0 mt-0.5" />
                        <div className="space-y-1">
                          <p className="font-semibold text-[15px]">{entry.message}</p>
                          <p className="text-[12px] opacity-85">
                            {entry.actionType === "clear_cart"
                              ? "Please confirm below before we remove all items from your cart. Sending another message cancels this request."
                              : entry.actionType === "cancel_order"
                                ? "Please confirm below before we cancel this order. Sending another message cancels this request."
                                : "Please review your order summary and confirm below before we place your order."}
                          </p>
                        </div>
                      </div>

                      {entry.requiresHighValueAck && entry.status === "pending" && (
                        <label className="flex items-center gap-2 rounded-xl bg-surface-lowest/80 border border-border-ink px-3 py-2 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={ackChecked}
                            onChange={(e) =>
                              setHighValueChecks((prev) => ({
                                ...prev,
                                [entry.id]: e.target.checked,
                              }))
                            }
                            className="w-4 h-4 accent-primary"
                          />
                          <span className="text-[13px] font-semibold">
                            I confirm this high-value order
                            {entry.totalInr ? ` (${formatRupees(entry.totalInr)})` : ""}
                          </span>
                        </label>
                      )}

                      {entry.status === "pending" ? (
                        <div className="flex flex-wrap items-center gap-2.5 pt-1">
                          <button
                            type="button"
                            disabled={!canApprove || submittingApprovalId === entry.id}
                            onClick={() =>
                              void handleApprovalDecision(entry, true, ackChecked)
                            }
                            className="inline-flex items-center gap-1.5 px-5 py-2 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card-sm text-[13px] font-semibold disabled:opacity-50 cursor-pointer"
                          >
                            {submittingApprovalId === entry.id ? (
                              <Loader2 className="w-4 h-4 animate-spin" />
                            ) : (
                              <CheckCircle2 className="w-4 h-4" />
                            )}
                            {submittingApprovalId === entry.id
                              ? "Submitting..."
                              : entry.actionType === "clear_cart"
                                ? "Clear cart"
                                : entry.actionType === "cancel_order"
                                  ? "Cancel order"
                                  : "Approve & place order"}
                          </button>
                          <button
                            type="button"
                            disabled={streaming || submittingApprovalId === entry.id}
                            onClick={() =>
                              void handleApprovalDecision(entry, false, false)
                            }
                            className="px-4 py-2 rounded-full bg-surface-lowest text-on-surface border border-border-ink text-[13px] font-semibold hover:bg-surface-low cursor-pointer disabled:opacity-50"
                          >
                            {entry.actionType === "clear_cart"
                              ? "Keep cart"
                              : entry.actionType === "cancel_order"
                                ? "Keep order"
                                : "Decline"}
                          </button>
                        </div>
                      ) : (
                        <p className="font-mono text-[12px] font-semibold uppercase">
                          {entry.actionType === "clear_cart"
                            ? entry.status === "approved"
                              ? "✓ Cart clear approved — updating cart"
                              : "✕ Cart kept unchanged"
                            : entry.actionType === "cancel_order"
                              ? entry.status === "approved"
                                ? "✓ Order cancellation approved — resuming agent"
                                : "✕ Cancellation declined"
                              : entry.status === "approved"
                                ? "✓ Order approved — resuming agent"
                                : "✕ Order declined by user"}
                        </p>
                      )}
                    </div>
                  );
                }

                if (entry.kind === "order_status") {
                  return (
                    <LiveOrderTracker
                      key={`${entry.id}-${entryIndex}`}
                      orderId={entry.orderId}
                      token={token}
                      restaurantName={entry.restaurantName}
                      initialStatus={entry.status}
                      totalInr={entry.totalInr}
                      etaMinutes={entry.etaMinutes}
                      onStatusChange={(nextStatus, nextEta) => {
                        updateThreadEntries(activeThreadId, (entries) =>
                          entries.map((item) =>
                            item.id === entry.id && item.kind === "order_status"
                              ? {
                                  ...item,
                                  status: nextStatus,
                                  etaMinutes: nextEta ?? item.etaMinutes,
                                }
                              : item,
                          ),
                        );
                      }}
                    />
                  );
                }

                if (entry.kind === "error") {
                  const retryTarget = entry.requestId
                    ? activeEntries.find(
                        (item) =>
                          item.kind === "user" && item.requestId === entry.requestId,
                      )
                    : undefined;
                  return (
                    <ChatErrorCard
                      key={`${entry.id}-${entryIndex}`}
                      code={entry.code}
                      message={entry.message}
                      requestId={entry.requestId}
                      retryInfo={entry.retryInfo}
                      retrying={streaming}
                      onRetry={
                        retryTarget && retryTarget.kind === "user"
                          ? () => void handleRedoMessage(retryTarget)
                          : undefined
                      }
                    />
                  );
                }

                return null;
              })}

              {streaming && (
                <div className="flex items-center gap-2 text-[12px] font-mono text-on-surface-variant pl-10">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-primary" />
                  Genie is thinking &amp; checking safety tools...
                </div>
              )}
            </div>
          )}
        </div>

        {/* Composer */}
        <div className="px-4 md:px-6 py-3 pb-20 lg:pb-4 border-t border-outline-variant bg-surface">
          <div className="max-w-3xl mx-auto space-y-2">
            {(voiceInput.isRecording || voiceInput.isProcessing || voiceInput.error) && (
              <div
                role="status"
                aria-live="polite"
                className={cn(
                  "flex items-center justify-between gap-2 rounded-xl border px-3 py-2 text-[12px] font-medium",
                  voiceInput.error
                    ? "bg-error-container text-on-error-container border-error"
                    : voiceInput.isRecording
                      ? "bg-tertiary-container text-on-tertiary-container border-border-ink"
                      : "bg-surface-low text-on-surface border-outline-variant",
                )}
              >
                <div className="flex items-center gap-2 min-w-0">
                  {voiceInput.isRecording ? (
                    <>
                      <span className="w-2.5 h-2.5 rounded-full bg-error animate-pulse shrink-0" />
                      <span className="truncate">
                        Listening in English or Hinglish...{" "}
                        <span className="font-mono">
                          {formatRecordingTime(voiceInput.elapsedSeconds)} /{" "}
                          {formatRecordingTime(voiceInput.maxSeconds)}
                        </span>
                      </span>
                    </>
                  ) : voiceInput.isProcessing ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-primary shrink-0" />
                      <span>Transcribing your voice — you can review before sending.</span>
                    </>
                  ) : (
                    <span className="break-words leading-snug">{voiceInput.error}</span>
                  )}
                </div>
                {voiceInput.isRecording ? (
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => voiceInput.cancelRecording()}
                      className="px-2.5 py-1 rounded-full bg-surface-lowest text-on-surface border border-border-ink text-[11px] font-semibold cursor-pointer hover:bg-surface-low"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      onClick={() => voiceInput.stopRecording()}
                      className="px-2.5 py-1 rounded-full bg-primary text-on-primary border border-border-ink text-[11px] font-semibold cursor-pointer hover:opacity-95"
                    >
                      Done
                    </button>
                  </div>
                ) : voiceInput.error ? (
                  <button
                    type="button"
                    onClick={() => voiceInput.clearError()}
                    aria-label="Dismiss voice error"
                    className="p-0.5 rounded hover:bg-black/10 cursor-pointer shrink-0"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                ) : null}
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleSend();
              }}
              className={cn(
                "flex items-center gap-1.5 sm:gap-2 rounded-full bg-surface-lowest border-2 paper-card p-1.5 transition-colors",
                voiceInput.isRecording ? "border-error" : "border-border-ink",
              )}
            >
              <button
                type="button"
                onClick={() => {
                  if (voiceInput.isRecording) {
                    voiceInput.stopRecording();
                  } else {
                    void voiceInput.startRecording();
                  }
                }}
                disabled={streaming || voiceInput.isProcessing}
                aria-label={
                  voiceInput.isRecording
                    ? "Stop voice recording"
                    : voiceInput.isProcessing
                      ? "Processing voice recording"
                      : "Start voice input"
                }
                aria-pressed={voiceInput.isRecording}
                title={
                  voiceInput.isRecording
                    ? "Stop recording"
                    : voiceInput.isProcessing
                      ? "Transcribing..."
                      : "Speak in English or Hinglish"
                }
                className={cn(
                  "inline-flex items-center justify-center w-9 h-9 sm:w-10 sm:h-10 rounded-full border transition-colors cursor-pointer shrink-0 disabled:opacity-50 disabled:cursor-not-allowed",
                  voiceInput.isRecording
                    ? "bg-error text-white border-border-ink animate-pulse"
                    : "bg-surface-low text-on-surface border-outline-variant hover:border-border-ink",
                )}
              >
                {voiceInput.isProcessing ? (
                  <Loader2 className="w-4 h-4 animate-spin text-primary" />
                ) : voiceInput.isRecording ? (
                  <Square className="w-3.5 h-3.5 fill-current" />
                ) : (
                  <Mic className="w-[18px] h-[18px]" />
                )}
              </button>
              <input
                ref={inputRef}
                id="genie-chat-input"
                name="message"
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value.slice(0, CHAT_MESSAGE_MAX_LENGTH))}
                disabled={streaming || voiceInput.isProcessing}
                maxLength={CHAT_MESSAGE_MAX_LENGTH}
                aria-label="Message Genie"
                placeholder="Type or speak in English or Hinglish..."
                className="flex-1 bg-transparent text-[14px] px-1 focus:outline-none min-w-0 disabled:opacity-60"
              />
              {streaming ? (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  aria-label="Stop response"
                  className="inline-flex items-center gap-1.5 px-3 sm:px-4 py-2 rounded-full bg-on-surface text-surface text-[13px] font-semibold cursor-pointer shrink-0"
                >
                  <Square className="w-3.5 h-3.5 fill-current" />
                  <span className="hidden sm:inline">Stop</span>
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!input.trim() || voiceInput.isRecording || voiceInput.isProcessing}
                  aria-label="Send message"
                  className="inline-flex items-center gap-1 px-3 sm:px-4 py-2 rounded-full bg-primary text-on-primary border border-border-ink text-[13px] font-semibold disabled:opacity-50 cursor-pointer shrink-0"
                >
                  <span className="hidden sm:inline">Ask</span>
                  <ArrowUp className="w-3.5 h-3.5" />
                </button>
              )}
            </form>
          </div>
        </div>
      </section>

      {/* Right Live Cart Rail (desktop) */}
      <aside className="hidden lg:flex w-80 shrink-0 flex-col border-l border-outline-variant bg-surface-low">
        {cartPanel}
      </aside>

      {/* Mobile Threads Drawer */}
      {mobileThreadsOpen && (
        <div
          className="fixed inset-0 z-40 md:hidden flex bg-black/50"
          onClick={(e) => {
            if (e.target === e.currentTarget) setMobileThreadsOpen(false);
          }}
        >
          <div className="w-full max-w-xs h-full bg-surface-low border-r-2 border-border-ink flex flex-col">
            <div className="p-3 border-b border-outline-variant flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={handleNewThread}
                className="flex-1 inline-flex items-center justify-center gap-1.5 py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold cursor-pointer"
              >
                <Plus className="w-4 h-4" />
                New craving
              </button>
              <button
                type="button"
                onClick={() => setMobileThreadsOpen(false)}
                aria-label="Close threads drawer"
                className="p-2 rounded-full hover:bg-surface-container cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-3">
              {threads.length === 0 ? (
                <p className="text-[12px] text-on-surface-variant px-2 py-4 text-center">
                  Your conversations are saved here per user.
                </p>
              ) : (
                groupedThreads.map((group) => (
                  <section key={group.label} className="space-y-1">
                    <h3 className="px-2 pt-1 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                      {group.label}
                    </h3>
                    {group.threads.map((thread) => {
                      const active = thread.id === activeThreadId;
                      const isEditing = editingThreadId === thread.id;
                      return (
                        <div
                          key={thread.id}
                          className={cn(
                            "rounded-xl border px-2.5 py-2 flex flex-col gap-0.5",
                            active
                              ? "bg-surface-lowest border-border-ink paper-card-sm"
                              : "border-transparent hover:bg-surface-container",
                          )}
                        >
                          {isEditing ? (
                            <form
                              onSubmit={(e) => {
                                e.preventDefault();
                                handleCommitRename();
                              }}
                              className="flex items-center gap-1 min-w-0"
                            >
                              <input
                                type="text"
                                value={editingTitle}
                                onChange={(e) => setEditingTitle(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === "Escape") {
                                    handleCancelRename();
                                  }
                                }}
                                autoFocus
                                maxLength={60}
                                aria-label="Rename conversation"
                                className="flex-1 min-w-0 px-2 py-0.5 rounded bg-surface-low border border-border-ink text-[12px] font-semibold focus:outline-none"
                              />
                              <button
                                type="submit"
                                aria-label="Apply conversation name"
                                title="Apply"
                                className="p-1 text-secondary hover:opacity-80 cursor-pointer shrink-0"
                              >
                                <Check className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={handleCancelRename}
                                aria-label="Cancel renaming conversation"
                                title="Cancel"
                                className="p-1 text-on-surface-variant hover:text-error cursor-pointer shrink-0"
                              >
                                <X className="w-3.5 h-3.5" />
                              </button>
                            </form>
                          ) : (
                            <>
                              <div className="flex items-center justify-between gap-1.5 min-w-0">
                                <button
                                  type="button"
                                  onClick={() => handleSelectThread(thread.id)}
                                  className="flex-1 text-left min-w-0 cursor-pointer"
                                >
                                  <p className="text-[13px] font-semibold truncate">{thread.title}</p>
                                </button>
                                <div className="flex items-center gap-0.5 shrink-0">
                                  <button
                                    type="button"
                                    onClick={() => handleStartRename(thread)}
                                    aria-label={`Rename thread ${thread.title}`}
                                    className="p-1 text-on-surface-variant hover:text-primary cursor-pointer"
                                  >
                                    <Pencil className="w-3.5 h-3.5" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleDeleteThread(thread.id)}
                                    aria-label={`Delete thread ${thread.title}`}
                                    className="p-1 text-on-surface-variant hover:text-error cursor-pointer"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              </div>
                              <button
                                type="button"
                                onClick={() => handleSelectThread(thread.id)}
                                className="w-full text-left cursor-pointer"
                              >
                                <p className="text-[11px] tabular-nums text-on-surface-variant whitespace-nowrap leading-tight">
                                  {formatThreadDateTime(thread.updatedAt)}
                                </p>
                              </button>
                            </>
                          )}
                        </div>
                      );
                    })}
                  </section>
                ))
              )}
            </div>
            {safetySummaryCard}
          </div>
        </div>
      )}

      {/* Mobile Cart Drawer */}
      {mobileCartOpen && (
        <div
          className="fixed inset-0 z-40 lg:hidden flex justify-end bg-black/50"
          onClick={(e) => {
            if (e.target === e.currentTarget) setMobileCartOpen(false);
          }}
        >
          <div className="w-full max-w-xs h-full bg-surface-low border-l-2 border-border-ink">
            {cartPanel}
          </div>
        </div>
      )}

      <OrderPreviewModal
        open={previewModalOpen}
        onClose={() => setPreviewModalOpen(false)}
      />

      <ReplaceCartModal
        open={Boolean(mismatchModal)}
        mode="replace"
        currentRestaurant={mismatchModal?.currentRestaurant}
        newRestaurant={mismatchModal?.restaurantName}
        dishName={mismatchModal?.dishName}
        isSubmitting={mismatchSubmitting}
        onCancel={() => setMismatchModal(null)}
        onConfirm={() => {
          if (!mismatchModal) return;
          const target = mismatchModal;
          setMismatchSubmitting(true);
          void addToCart
            .mutateAsync({
              dish_id: target.dishId,
              qty: 1,
              mode: "add",
              replace_cart: true,
              thread_id: target.threadId,
            })
            .then((updated) => {
              if (updated.cart_id) {
                recordCartOrigin(updated.cart_id, target.threadId);
              }
              setMismatchModal(null);
            })
            .catch((err: unknown) => {
              setMismatchModal(null);
              updateThreadEntries(target.threadId, (entries) => [
                ...entries,
                {
                  id: `err-replace-${Date.now()}`,
                  kind: "error",
                  code: isApiError(err) ? err.code : "ERROR",
                  message: isApiError(err)
                    ? err.message
                    : "Could not replace your cart. Please try again.",
                },
              ]);
            })
            .finally(() => {
              setMismatchSubmitting(false);
            });
        }}
      />

      <FeedbackModal
        open={Boolean(feedbackTarget)}
        rating={feedbackTarget?.rating ?? null}
        submitting={feedbackSubmitting}
        error={feedbackError}
        onCancel={() => {
          setFeedbackTarget(null);
          setFeedbackError(null);
        }}
        onSubmit={(reason) => {
          void handleSubmitFeedback(reason);
        }}
      />
    </div>
  );
}

export default function GeniePage() {
  return (
    <AppShell fullWidth hideFooterPadding>
      <RequireAuth title="Sign in to chat with Genie">
        <GenieContent />
      </RequireAuth>
    </AppShell>
  );
}
