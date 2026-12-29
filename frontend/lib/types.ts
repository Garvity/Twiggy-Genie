/**
 * TypeScript mirrors of backend/app/schemas/*.py and SSE event payloads.
 * Money fields from REST are always integer paise (`*_paise`).
 */

export type DietLiteral = "any" | "veg" | "jain" | "eggetarian" | "nonveg";

export interface ErrorDetail {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface ErrorEnvelope {
  error: ErrorDetail;
}

export interface TokenResponse {
  token: string;
  token_type: string;
  user_id: string;
  is_new_user: boolean;
}

export interface McpTokenResponse {
  token: string;
  token_type: string;
  user_id: string;
  expires_at: string;
  expires_in_seconds: number;
}

export interface ProfileOut {
  id: string;
  email: string | null;
  name: string;
  city: string;
  address: string | null;
  lat: number | null;
  lng: number | null;
  diet: DietLiteral;
  allergens: string[];
  default_budget_paise: number;
  profile_complete?: boolean;
  missing_profile_fields?: string[];
}

export interface ProfileUpdate {
  name?: string;
  city?: string;
  address?: string | null;
  lat?: number | null;
  lng?: number | null;
  diet?: DietLiteral;
  allergens?: string[];
  default_budget_paise?: number;
}

export interface DishOut {
  id: string;
  restaurant_id: string;
  name: string;
  base_name: string;
  variant: string | null;
  diet_class: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price_paise: number;
  prep_minutes: number;
  rating: number;
  available: boolean;
  image_url: string | null;
}

export interface RestaurantSummary {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  distance_km: number | null;
  /** Driving distance from the routing provider; null when routing is unavailable. */
  road_distance_km?: number | null;
  eta_minutes: number | null;
  image_url: string | null;
}

export interface RestaurantSearchResult {
  restaurant: RestaurantSummary;
  matching_dishes: DishOut[];
  hidden_for_safety: number;
  matching_dishes_total?: number;
}

export interface RestaurantSearchResponse {
  city: string | null;
  total: number;
  results: RestaurantSearchResult[];
  offset?: number;
  limit?: number;
  has_more?: boolean;
  next_offset?: number | null;
}

export interface RestaurantSearchParams {
  city?: string;
  q?: string;
  cuisine?: string;
  max_price_paise?: number;
  min_rating?: number;
  max_eta_minutes?: number;
  min_spice?: number;
  max_spice?: number;
  veg_only?: boolean;
  jain_only?: boolean;
  open_only?: boolean;
  closed_only?: boolean;
  diet?: DietLiteral;
  limit?: number;
  offset?: number;
  max_dishes_per_restaurant?: number;
}

export interface MenuOut {
  restaurant: RestaurantSummary;
  dishes: DishOut[];
  hidden_for_safety: number;
  total_dishes?: number;
  offset?: number;
  limit?: number | null;
  has_more?: boolean;
  next_offset?: number | null;
}

export interface CartAddRequest {
  dish_id: string;
  qty?: number;
  mode?: "add" | "set";
  replace_cart?: boolean;
  thread_id?: string;
}

export interface CartLineOut {
  dish_id: string;
  name: string;
  diet_class: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price_paise: number;
  qty: number;
  line_total_paise: number;
  prep_minutes: number;
  available: boolean;
  image_url: string | null;
}

export interface CartOut {
  cart_id: string | null;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartLineOut[];
  item_count: number;
  subtotal_paise: number;
  delivery_fee_paise: number;
  discount_paise: number;
  total_paise: number;
  eta_minutes: number | null;
  exceeds_budget: boolean;
  requires_high_value_ack: boolean;
  warnings: string[];
  reset_reason?: string | null;
  existing_items_note?: string | null;
  origin_thread_id?: string | null;
}

export interface DishLookupItem {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_rating: number;
  rating: number;
  image_url: string | null;
  available: boolean;
}

export type AddressLabel = "Home" | "Work" | "Other";

export interface AddressCreate {
  label: AddressLabel;
  flat_no: string;
  building?: string;
  street?: string;
  area: string;
  landmark?: string;
  pincode?: string;
  city: string;
  phone: string;
  lat?: number | null;
  lng?: number | null;
  is_default?: boolean;
}

export interface AddressUpdate {
  label?: AddressLabel;
  flat_no?: string;
  building?: string;
  street?: string;
  area?: string;
  landmark?: string;
  pincode?: string;
  city?: string;
  phone?: string;
  lat?: number | null;
  lng?: number | null;
  is_default?: boolean;
}

export interface AddressOut {
  id: string;
  label: AddressLabel | string;
  flat_no: string;
  building: string;
  street: string;
  area: string;
  landmark: string;
  pincode: string;
  city: string;
  phone: string;
  lat: number | null;
  lng: number | null;
  is_default: boolean;
  display_address: string;
  state?: string;
}

/** One geocoder hit for the address map picker. */
export interface PlaceResult {
  label: string;
  address_line: string;
  area: string;
  city: string;
  state: string;
  pincode: string;
  lat: number;
  lng: number;
}

export interface PlaceSearchResponse {
  results: PlaceResult[];
}

export interface ChatFeedbackRequest {
  thread_id: string;
  message_id: string;
  rating: -1 | 1;
  reason?: string;
}

export interface ChatFeedbackOut {
  id: number;
  thread_id: string;
  message_id: string;
  rating: -1 | 1;
  reason: string | null;
}

export type VoiceLanguageHint = "en" | "hinglish" | "mixed";

export interface TranscribeResponse {
  text: string;
  provider: string;
  language_hint: VoiceLanguageHint;
}

export interface WeatherContextOut {
  temp_c: number;
  feelslike_c: number;
  condition_text: string;
  precip_mm: number;
  humidity: number;
  category: "rainy" | "hot" | "cold" | "humid" | "pleasant";
  location_name: string;
  food_hint: string;
}

export interface ChatContextOut {
  local_time: string;
  timezone: string;
  meal_period: "breakfast" | "lunch" | "evening_snacks" | "dinner" | "late_night";
  meal_label: string;
  meal_hint: string;
  weather: WeatherContextOut | null;
  weather_reason: "no_saved_address" | "not_configured" | "unavailable" | null;
}

export interface GroupOrderItemRequest {
  dish_id: string;
  qty?: number;
  mode?: "add" | "set";
  member_user_id?: string;
}

export interface GroupOrderMemberOut {
  user_id: string;
  display_name: string;
  role: "owner" | "participant";
  joined_at: string;
  item_count: number;
  subtotal_paise: number;
  is_you: boolean;
}

export interface GroupOrderContributionOut {
  user_id: string;
  display_name: string;
  role: "owner" | "participant";
  dish_id: string;
  name: string;
  diet_class: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price_paise: number;
  qty: number;
  line_total_paise: number;
  prep_minutes: number;
  available: boolean;
  image_url: string | null;
  can_edit: boolean;
  is_you: boolean;
}

export interface GroupOrderDishOut {
  id: string;
  restaurant_id: string;
  name: string;
  diet_class: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price_paise: number;
  prep_minutes: number;
  rating: number;
  available: boolean;
  image_url: string | null;
}

export interface GroupOrderOut {
  id: string;
  status: "OPEN" | "ORDERED" | "REVOKED" | "EXPIRED";
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city: string;
  restaurant_is_open: boolean;
  restaurant_image_url: string | null;
  owner_name: string;
  share_token: string | null;
  share_path: string | null;
  expires_at: string;
  revoked_at: string | null;
  is_owner: boolean;
  is_member: boolean;
  can_checkout: boolean;
  member_count: number;
  item_count: number;
  subtotal_paise: number;
  total_paise: number;
  members: GroupOrderMemberOut[];
  contributions: GroupOrderContributionOut[];
  menu: GroupOrderDishOut[];
}

export interface ChatDishCardItem {
  id: string;
  restaurant_id: string;
  restaurant_name?: string;
  restaurant_rating?: number | null;
  name: string;
  diet_class: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price_inr: number;
  prep_minutes: number;
  rating: number;
  available: boolean;
  image_url?: string | null;
}

export interface OrderPreviewOut {
  confirmation_id: string;
  cart_id: string;
  restaurant_id: string;
  restaurant_name: string;
  items: CartLineOut[];
  subtotal_paise: number;
  delivery_fee_paise: number;
  discount_paise: number;
  total_paise: number;
  eta_minutes: number;
  address_snapshot: {
    address?: string | null;
    lat?: number | null;
    lng?: number | null;
    city?: string | null;
  };
  requires_ack: boolean;
  exceeds_budget: boolean;
  warnings: string[];
  expires_at: string;
}

export interface PlaceOrderRequest {
  confirmation_id: string;
  ack_high_value?: boolean;
  idempotency_key?: string;
}

export interface OrderItemOut {
  dish_id: string;
  name: string;
  unit_price_paise: number;
  qty: number;
  line_total_paise: number;
}

export interface OrderEventOut {
  status: string;
  at: string;
}

export interface OrderOut {
  id: string;
  restaurant_id: string;
  restaurant_name: string | null;
  confirmation_id: string;
  status: string;
  subtotal_paise: number;
  delivery_fee_paise: number;
  discount_paise: number;
  total_paise: number;
  eta_minutes: number;
  address_snapshot: {
    address?: string | null;
    lat?: number | null;
    lng?: number | null;
    city?: string | null;
  };
  placed_at: string;
  cancelled_at: string | null;
  items: OrderItemOut[];
  events: OrderEventOut[];
}

export interface CancelOrderOut {
  id: string;
  status: string;
  cancelled_at: string;
  message: string;
}

export interface ChatRequest {
  thread_id?: string;
  message?: string;
  request_id?: string;
  approve?: boolean;
  ack_high_value?: boolean;
  pending_action?: "place_order" | "clear_cart" | "cancel_order";
  action_id?: string;
}

export interface ChatSuggestionsRequest {
  messages: Array<{ role: "user" | "assistant"; content: string }>;
  has_cart_items: boolean;
  restaurant_name?: string | null;
}

export interface ChatSuggestionsOut {
  suggestions: string[];
  source: "ai" | "fallback";
}

export type ChatEventName =
  | "text"
  | "tool_call"
  | "tool_result"
  | "preview"
  | "done"
  | "error";

export interface McpPreviewPayload {
  confirmation_id?: string;
  restaurant_id?: string;
  restaurant_name?: string;
  items?: Array<{
    dish_id: string;
    name: string;
    qty: number;
    unit_price_inr?: number;
    line_total_inr?: number;
  }>;
  subtotal_inr?: number;
  delivery_fee_inr?: number;
  discount_inr?: number;
  total_inr?: number;
  eta_minutes?: number;
  requires_ack?: boolean;
  exceeds_budget?: boolean;
  warnings?: string[];
  expires_at?: string;
}

export interface ChatPreviewEventData {
  thread_id: string;
  approval_required?: boolean;
  payload?: {
    type?: string;
    tool?: string;
    action_id?: string;
    args?: Record<string, unknown>;
    message?: string;
  };
  preview?: McpPreviewPayload;
}
