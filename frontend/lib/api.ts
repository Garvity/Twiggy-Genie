import { parseErrorEnvelope, ApiError } from "./errors";
import { attachCorrelationHeaders } from "./telemetry";
import type {
  AddressCreate,
  AddressOut,
  AddressUpdate,
  CancelOrderOut,
  CartAddRequest,
  CartOut,
  ChatContextOut,
  ChatFeedbackOut,
  ChatFeedbackRequest,
  ChatSuggestionsOut,
  ChatSuggestionsRequest,
  DishLookupItem,
  GroupOrderItemRequest,
  GroupOrderOut,
  McpTokenResponse,
  MenuOut,
  PlaceResult,
  PlaceSearchResponse,
  OrderOut,
  OrderPreviewOut,
  PlaceOrderRequest,
  ProfileOut,
  ProfileUpdate,
  RestaurantSearchParams,
  RestaurantSearchResponse,
  TokenResponse,
  TranscribeResponse,
  VoiceLanguageHint,
} from "./types";

const TOKEN_STORAGE_KEY = "twiggy_jwt";

/** Matches `DishLookupRequest.dish_ids` max_length on the backend. */
export const DISH_LOOKUP_BATCH_SIZE = 60;

export function getBackendUrl(): string {
  const raw = (process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000").trim();
  const unquoted =
    raw.length >= 2 &&
    ((raw.startsWith('"') && raw.endsWith('"')) || (raw.startsWith("'") && raw.endsWith("'")))
      ? raw.slice(1, -1).trim()
      : raw;
  return unquoted.replace(/,+$/, "").replace(/\/+$/, "");
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors (private browsing / quota).
  }
}

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  token?: string | null;
  skipAuth?: boolean;
}

async function requestJson<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, token, skipAuth = false, headers: customHeaders, ...rest } = options;
  const headers = new Headers(customHeaders);

  if (body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (!skipAuth) {
    const jwt = token ?? getStoredToken();
    if (jwt) {
      headers.set("Authorization", `Bearer ${jwt}`);
    }
  }
  attachCorrelationHeaders(headers);

  let response: Response;
  try {
    response = await fetch(`${getBackendUrl()}${path}`, {
      ...rest,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      `Cannot reach the Twiggy API at ${getBackendUrl()}. Is the FastAPI backend running?`,
    );
  }

  const contentType = response.headers.get("content-type") ?? "";
  let parsed: unknown = null;
  if (contentType.includes("application/json")) {
    parsed = await response.json().catch(() => null);
  }

  if (!response.ok) {
    throw parseErrorEnvelope(
      response.status,
      parsed,
      `Request failed with status ${response.status}`,
    );
  }

  return parsed as T;
}

export const api = {
  exchangeFirebaseToken(idToken: string) {
    return requestJson<TokenResponse>("/api/auth/firebase", {
      method: "POST",
      body: { id_token: idToken },
      skipAuth: true,
    });
  },

  mintMcpToken() {
    return requestJson<McpTokenResponse>("/api/auth/mcp-token", {
      method: "POST",
    });
  },

  getProfile(token?: string | null) {
    return requestJson<ProfileOut>("/api/profile", { token });
  },

  updateProfile(payload: ProfileUpdate) {
    return requestJson<ProfileOut>("/api/profile", {
      method: "PATCH",
      body: payload,
    });
  },

  listAddresses() {
    return requestJson<AddressOut[]>("/api/profile/addresses");
  },

  createAddress(payload: AddressCreate) {
    return requestJson<AddressOut>("/api/profile/addresses", {
      method: "POST",
      body: payload,
    });
  },

  updateAddress(addressId: string, payload: AddressUpdate) {
    return requestJson<AddressOut>(
      `/api/profile/addresses/${encodeURIComponent(addressId)}`,
      {
        method: "PATCH",
        body: payload,
      },
    );
  },

  deleteAddress(addressId: string) {
    return requestJson<void>(
      `/api/profile/addresses/${encodeURIComponent(addressId)}`,
      { method: "DELETE" },
    );
  },

  selectAddress(addressId: string) {
    return requestJson<AddressOut>(
      `/api/profile/addresses/${encodeURIComponent(addressId)}/select`,
      { method: "POST" },
    );
  },

  getChatContext() {
    return requestJson<ChatContextOut>("/api/chat/context");
  },

  /** Address autocomplete for the map picker (backend proxies the geocoder key). */
  searchPlaces(q: string, city?: string | null) {
    const search = new URLSearchParams({ q });
    if (city) search.set("city", city);
    return requestJson<PlaceSearchResponse>(`/api/maps/search?${search.toString()}`);
  },

  /** Resolve dropped map coordinates to a readable address (null when unknown). */
  reverseGeocode(lat: number, lng: number) {
    const search = new URLSearchParams({ lat: String(lat), lng: String(lng) });
    return requestJson<PlaceResult | null>(`/api/maps/reverse?${search.toString()}`);
  },

  getChatSuggestions(payload: ChatSuggestionsRequest) {
    return requestJson<ChatSuggestionsOut>("/api/chat/suggestions", {
      method: "POST",
      body: payload,
    });
  },

  startGroupOrder() {
    return requestJson<GroupOrderOut>("/api/group-orders", {
      method: "POST",
    });
  },

  getActiveGroupOrder() {
    return requestJson<GroupOrderOut | null>("/api/group-orders/active");
  },

  getGroupOrder(shareToken: string) {
    return requestJson<GroupOrderOut>(
      `/api/group-orders/${encodeURIComponent(shareToken)}`,
    );
  },

  joinGroupOrder(shareToken: string) {
    return requestJson<GroupOrderOut>(
      `/api/group-orders/${encodeURIComponent(shareToken)}/join`,
      { method: "POST" },
    );
  },

  upsertGroupOrderItem(shareToken: string, payload: GroupOrderItemRequest) {
    return requestJson<GroupOrderOut>(
      `/api/group-orders/${encodeURIComponent(shareToken)}/items`,
      {
        method: "POST",
        body: payload,
      },
    );
  },

  removeGroupOrderItem(shareToken: string, dishId: string, memberUserId?: string) {
    const qs = memberUserId ? `?member_user_id=${encodeURIComponent(memberUserId)}` : "";
    return requestJson<GroupOrderOut>(
      `/api/group-orders/${encodeURIComponent(shareToken)}/items/${encodeURIComponent(dishId)}${qs}`,
      { method: "DELETE" },
    );
  },

  revokeGroupOrder(shareToken: string) {
    return requestJson<GroupOrderOut>(
      `/api/group-orders/${encodeURIComponent(shareToken)}/revoke`,
      { method: "POST" },
    );
  },

  submitChatFeedback(payload: ChatFeedbackRequest) {
    return requestJson<ChatFeedbackOut>("/api/chat/feedback", {
      method: "POST",
      body: payload,
    });
  },

  async transcribeAudio(audioBlob: Blob, filename = "voice.webm"): Promise<TranscribeResponse> {
    const formData = new FormData();
    formData.append("file", audioBlob, filename);
    const headers = new Headers();
    const jwt = getStoredToken();
    if (jwt) {
      headers.set("Authorization", `Bearer ${jwt}`);
    }
    attachCorrelationHeaders(headers);

    let response: Response;
    try {
      response = await fetch(`${getBackendUrl()}/api/chat/transcribe`, {
        method: "POST",
        headers,
        body: formData,
        cache: "no-store",
      });
    } catch {
      throw new ApiError(
        0,
        "NETWORK_ERROR",
        `Cannot reach the Twiggy API at ${getBackendUrl()}. Is the FastAPI backend running?`,
      );
    }

    const contentType = response.headers.get("content-type") ?? "";
    const parsed = contentType.includes("application/json")
      ? await response.json().catch(() => null)
      : null;

    if (!response.ok) {
      throw parseErrorEnvelope(
        response.status,
        parsed,
        `Audio transcription failed with status ${response.status}`,
      );
    }

    return parsed as TranscribeResponse;
  },

  async synthesizeSpeech(
    text: string,
    languageHint?: VoiceLanguageHint,
  ): Promise<Blob> {
    const headers = new Headers({ "Content-Type": "application/json" });
    const jwt = getStoredToken();
    if (jwt) {
      headers.set("Authorization", `Bearer ${jwt}`);
    }
    attachCorrelationHeaders(headers);

    let response: Response;
    try {
      response = await fetch(`${getBackendUrl()}/api/chat/tts`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          text,
          ...(languageHint ? { language_hint: languageHint } : {}),
        }),
        cache: "no-store",
      });
    } catch {
      throw new ApiError(
        0,
        "NETWORK_ERROR",
        `Cannot reach the Twiggy API at ${getBackendUrl()}.`,
      );
    }

    if (!response.ok) {
      const contentType = response.headers.get("content-type") ?? "";
      const parsed = contentType.includes("application/json")
        ? await response.json().catch(() => null)
        : null;
      throw parseErrorEnvelope(
        response.status,
        parsed,
        `Speech synthesis failed with status ${response.status}`,
      );
    }

    return response.blob();
  },

  searchRestaurants(params: RestaurantSearchParams = {}) {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value === undefined || value === null || value === "" || value === false) return;
      search.set(key, String(value));
    });
    const qs = search.toString();
    return requestJson<RestaurantSearchResponse>(`/api/restaurants${qs ? `?${qs}` : ""}`);
  },

  /** Restore dish image URLs/ratings; the API caps `dish_ids` at 60 per request. */
  async lookupDishes(dishIds: string[]): Promise<DishLookupItem[]> {
    const unique: string[] = [];
    const seen = new Set<string>();
    for (const raw of dishIds) {
      const id = String(raw ?? "").trim();
      if (!id || seen.has(id.toUpperCase())) continue;
      seen.add(id.toUpperCase());
      unique.push(id);
    }
    if (unique.length === 0) return [];
    const chunks: string[][] = [];
    for (let i = 0; i < unique.length; i += DISH_LOOKUP_BATCH_SIZE) {
      chunks.push(unique.slice(i, i + DISH_LOOKUP_BATCH_SIZE));
    }
    const results = await Promise.all(
      chunks.map((chunk) =>
        requestJson<DishLookupItem[]>("/api/restaurants/dishes/lookup", {
          method: "POST",
          body: { dish_ids: chunk },
        }),
      ),
    );
    return results.flat();
  },

  getRestaurantMenu(
    restaurantId: string,
    includeUnavailable = false,
    page?: { limit?: number; offset?: number },
  ) {
    const search = new URLSearchParams();
    if (includeUnavailable) search.set("include_unavailable", "true");
    if (page?.limit !== undefined) search.set("limit", String(page.limit));
    if (page?.offset !== undefined) search.set("offset", String(page.offset));
    const qs = search.toString();
    return requestJson<MenuOut>(
      `/api/restaurants/${encodeURIComponent(restaurantId)}/menu${qs ? `?${qs}` : ""}`,
    );
  },

  getCart() {
    return requestJson<CartOut>("/api/cart");
  },

  addCartItem(payload: CartAddRequest) {
    return requestJson<CartOut>("/api/cart/items", {
      method: "POST",
      body: payload,
    });
  },

  removeCartItem(dishId: string) {
    return requestJson<CartOut>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: "DELETE",
    });
  },

  clearCart() {
    return requestJson<CartOut>("/api/cart", {
      method: "DELETE",
    });
  },

  previewOrder() {
    return requestJson<OrderPreviewOut>("/api/orders/preview", {
      method: "POST",
    });
  },

  placeOrder(payload: PlaceOrderRequest) {
    return requestJson<OrderOut>("/api/orders", {
      method: "POST",
      body: payload,
    });
  },

  listOrders(limit = 30) {
    return requestJson<OrderOut[]>(`/api/orders?limit=${limit}`);
  },

  getOrder(orderId: string, signal?: AbortSignal) {
    return requestJson<OrderOut>(`/api/orders/${encodeURIComponent(orderId)}`, { signal });
  },

  cancelOrder(orderId: string) {
    return requestJson<CancelOrderOut>(
      `/api/orders/${encodeURIComponent(orderId)}/cancel`,
      { method: "POST" },
    );
  },
};
