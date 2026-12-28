import type { ChatDishCardItem } from "./types.ts";

/** Default number of dish cards rendered for a Genie turn before expanding. */
export const CHAT_DISH_IMAGE_LIMIT = 6;

/** How many extra cards the "Show more" control reveals per click. */
export const CHAT_DISH_EXPAND_STEP = 6;

/** Secondary quick-expand option offered alongside "Show more". */
export const CHAT_DISH_TEN_OPTION = 10;

/** Follow-up chip label shown when a turn performs a dish search or recommendation. */
export const SUGGEST_MORE_CHIP = "Suggest more items";

const STRONG_SUGGESTION_QUERY_RE =
  /\b(suggest|recommend|recommendations?|what\s+should\s+i\s+eat|what'?s\s+good|more\s+items|more\s+dishes|more\s+options|aur\s+dikhao|kuch\s+accha)\b/i;

const DISCOVERY_VERB_RE =
  /\b(show\s+me|find|search|batao|dikhao|looking\s+for)\b/i;

const FOOD_DISCOVERY_CONTEXT_RE =
  /\b(food|dish(?:es)?|meal(?:s)?|option(?:s)?|item(?:s)?|restaurant(?:s)?|menu|cuisine|veg|vegan|non[-\s]?veg|jain|eggetarian|spicy|sweet|mild|dessert(?:s)?|drink(?:s)?|breakfast|lunch|dinner|snack(?:s)?|biryani|paneer|dosa|idli|vada|upma|rice|curry|roti|naan|pizza|burger|thali|chai|coffee|khana)\b/i;

export interface ToolResultRecord {
  name: string;
  result: unknown;
}

export interface TurnDishEntryLike {
  kind: string;
  id?: string;
  name?: string;
  result?: unknown;
  isError?: boolean;
  text?: string;
}

export interface TurnDishPlan {
  anchorIndex: number;
  totalCount: number;
  featured: ChatDishCardItem[];
  /** Every dish fetched for this turn, in the same order as ``featured`` leads. */
  allDishes: ChatDishCardItem[];
  matchedCount: number;
  awaitingReply: boolean;
}

export interface ExpandableDishView {
  visible: ChatDishCardItem[];
  total: number;
  remaining: number;
  canShowTen: boolean;
  canShowAll: boolean;
  /** True once the list grew past the default 6-card view, so it can collapse back. */
  canShowLess: boolean;
  nextMoreCount: number;
}

/**
 * Build the full display order for a turn: the matched/featured dishes first (their
 * existing order is preserved) followed by any remaining fetched dishes. Deduplicated
 * by id so expanding can never render the same card twice.
 */
export function buildExpandableDishes(
  featured: ChatDishCardItem[],
  allDishes: ChatDishCardItem[],
): ChatDishCardItem[] {
  return deduplicateDishesById([...featured, ...allDishes]);
}

/**
 * Slice the already-fetched dishes for the current `visibleCount`.
 *
 * Expansion is purely local — it never triggers another LLM or MCP call, and it
 * cannot mix dishes from a different chat turn because the caller passes this
 * turn's own dish list.
 */
export function expandDishList(
  featured: ChatDishCardItem[],
  allDishes: ChatDishCardItem[],
  visibleCount: number,
): ExpandableDishView {
  const combined = buildExpandableDishes(featured, allDishes);
  const total = combined.length;
  const safeVisible = Math.max(1, Math.min(Math.floor(visibleCount) || 1, total || 1));
  const visible = combined.slice(0, safeVisible);
  const remaining = Math.max(0, total - visible.length);
  return {
    visible,
    total,
    remaining,
    canShowTen: remaining > 0 && total > CHAT_DISH_TEN_OPTION && visible.length < CHAT_DISH_TEN_OPTION,
    canShowAll: remaining > 0 && total > visible.length,
    canShowLess: visible.length > CHAT_DISH_IMAGE_LIMIT,
    nextMoreCount: Math.min(total, visible.length + CHAT_DISH_EXPAND_STEP),
  };
}

/**
 * Validate a dish image URL so invalid, empty, or unsafe values fall back to
 * the UI placeholder rather than rendering broken images or throwing in Next/Image.
 */
export function sanitizeDishImageUrl(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (trimmed.startsWith("/")) {
    return trimmed.startsWith("//") ? null : trimmed;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return trimmed;
    }
    return null;
  } catch {
    return null;
  }
}

function normalizeDishId(id: string): string {
  return id.trim().toUpperCase();
}

function normalizeText(value: string): string {
  return value.trim().toLowerCase().replace(/\s+/g, " ");
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function parseDish(
  raw: unknown,
  restaurantName?: string,
  restaurantRating?: number | null,
  fallbackRestaurantId?: string,
): ChatDishCardItem | null {
  if (!raw || typeof raw !== "object") return null;
  const d = raw as Record<string, unknown>;
  if (typeof d.id !== "string" || !d.id.trim() || typeof d.name !== "string" || !d.name.trim()) {
    return null;
  }
  const priceInr =
    typeof d.price_inr === "number" && Number.isFinite(d.price_inr)
      ? d.price_inr
      : typeof d.price_paise === "number" && Number.isFinite(d.price_paise)
        ? d.price_paise / 100
        : 0;
  const restaurantId =
    typeof d.restaurant_id === "string" && d.restaurant_id.trim()
      ? d.restaurant_id.trim()
      : fallbackRestaurantId ?? "";
  return {
    id: d.id.trim(),
    restaurant_id: restaurantId,
    restaurant_name: restaurantName,
    restaurant_rating: restaurantRating ?? null,
    name: d.name.trim(),
    diet_class: typeof d.diet_class === "string" ? d.diet_class : "veg",
    jain_friendly: Boolean(d.jain_friendly),
    spice_level: typeof d.spice_level === "number" ? d.spice_level : 0,
    allergens: Array.isArray(d.allergens)
      ? d.allergens.filter((a): a is string => typeof a === "string")
      : [],
    price_inr: priceInr,
    prep_minutes: typeof d.prep_minutes === "number" ? d.prep_minutes : 20,
    rating: typeof d.rating === "number" ? d.rating : 0,
    available: d.available !== false,
    image_url: sanitizeDishImageUrl(d.image_url),
  };
}

export function deduplicateDishesById(dishes: ChatDishCardItem[]): ChatDishCardItem[] {
  const seen = new Set<string>();
  const out: ChatDishCardItem[] = [];
  for (const dish of dishes) {
    const key = normalizeDishId(dish.id);
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push(dish);
  }
  return out;
}

/**
 * Extract ALL valid matching dishes from a single `search_restaurants` or `get_menu`
 * tool result, deduplicated by stable menu-item ID without truncating at the image limit.
 */
export function extractAllDishesFromToolResult(
  toolName: string,
  result: unknown,
): ChatDishCardItem[] {
  if (!result || typeof result !== "object") return [];
  const obj = result as Record<string, unknown>;
  if ("error" in obj) return [];

  const collected: ChatDishCardItem[] = [];

  if (toolName === "search_restaurants" && Array.isArray(obj.results)) {
    for (const item of obj.results) {
      if (!item || typeof item !== "object") continue;
      const entry = item as Record<string, unknown>;
      const rest =
        entry.restaurant && typeof entry.restaurant === "object"
          ? (entry.restaurant as Record<string, unknown>)
          : {};
      const restaurantId = typeof rest.id === "string" ? rest.id.trim() : undefined;
      const restaurantName = typeof rest.name === "string" ? rest.name.trim() : undefined;
      const restaurantRating = typeof rest.rating === "number" ? rest.rating : null;
      const rawDishes = Array.isArray(entry.matching_dishes) ? entry.matching_dishes : [];
      for (const d of rawDishes) {
        const parsed = parseDish(d, restaurantName, restaurantRating, restaurantId);
        if (parsed) collected.push(parsed);
      }
    }
  } else if (toolName === "get_menu" && Array.isArray(obj.dishes)) {
    const rest =
      obj.restaurant && typeof obj.restaurant === "object"
        ? (obj.restaurant as Record<string, unknown>)
        : {};
    const restaurantId = typeof rest.id === "string" ? rest.id.trim() : undefined;
    const restaurantName = typeof rest.name === "string" ? rest.name.trim() : undefined;
    const restaurantRating = typeof rest.rating === "number" ? rest.rating : null;
    for (const d of obj.dishes) {
      const parsed = parseDish(d, restaurantName, restaurantRating, restaurantId);
      if (parsed) collected.push(parsed);
    }
  }

  return deduplicateDishesById(collected);
}

/** Combine dish results across multiple tool calls in a single turn without duplicates. */
export function extractDishesFromToolResults(
  toolResults: ToolResultRecord[],
): ChatDishCardItem[] {
  const combined: ChatDishCardItem[] = [];
  for (const tool of toolResults) {
    combined.push(...extractAllDishesFromToolResult(tool.name, tool.result));
  }
  return deduplicateDishesById(combined);
}

function restaurantKeyForDish(dish: ChatDishCardItem): string {
  if (dish.restaurant_id) return `id:${normalizeDishId(dish.restaurant_id)}`;
  if (dish.restaurant_name) return `name:${normalizeText(dish.restaurant_name)}`;
  return "";
}

function extractLinePriceInr(line: string): number | null {
  const match = line.match(/(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d{1,2})?)/i);
  if (!match) return null;
  const num = Number(match[1].replace(/,/g, ""));
  return Number.isFinite(num) ? num : null;
}

function extractLineRating(line: string): number | null {
  const match = line.match(/(?:rating\s*[:=-]?\s*|★\s*|⭐\s*)(\d(?:\.\d{1,2})?)/i);
  if (!match) return null;
  const num = Number(match[1]);
  return Number.isFinite(num) && num >= 0 && num <= 5 ? num : null;
}

function stripMarkdownInline(line: string): string {
  return line.replace(/[*_`~]+/g, "");
}

function pickBestCandidate(
  candidates: ChatDishCardItem[],
  linePrice: number | null,
  lineRating: number | null,
  usedIds: Set<string>,
): ChatDishCardItem | null {
  if (candidates.length === 0) return null;
  let best: ChatDishCardItem | null = null;
  let bestScore = -1;

  for (const candidate of candidates) {
    const idKey = normalizeDishId(candidate.id);
    if (usedIds.has(idKey)) continue;
    let score = 0;
    if (
      linePrice !== null &&
      Math.round(candidate.price_inr * 100) === Math.round(linePrice * 100)
    ) {
      score += 4;
    }
    if (lineRating !== null && Math.abs(candidate.rating - lineRating) < 0.05) {
      score += 2;
    }
    if (score > bestScore) {
      best = candidate;
      bestScore = score;
    }
  }

  return best;
}

/**
 * Identify the exact tool-returned dishes referenced in Genie's assistant prose,
 * preserving mention order and resolving every match to its stable `dish.id`.
 *
 * Resolution priority:
 *   1. Exact `dish.id` match (globally unique)
 *   2. Exact `(restaurant_name, dish.name)` match scoped to the active restaurant
 *      section, disambiguated by exact price and rating when variants share a name
 *   3. Exact dish name match only when single-restaurant context applies or when
 *      exactly one dish in the pool matches (with optional price disambiguation)
 */
export function matchDishesMentionedInText(
  allDishes: ChatDishCardItem[],
  assistantTexts: string[],
): ChatDishCardItem[] {
  const uniqueAll = deduplicateDishesById(allDishes);
  if (uniqueAll.length === 0 || assistantTexts.length === 0) return [];

  const byId = new Map<string, ChatDishCardItem>();
  const byRestaurantKey = new Map<string, ChatDishCardItem[]>();
  const restaurantNameToKey = new Map<string, string>();

  for (const dish of uniqueAll) {
    byId.set(normalizeDishId(dish.id), dish);
    const rKey = restaurantKeyForDish(dish);
    if (rKey) {
      const list = byRestaurantKey.get(rKey) ?? [];
      list.push(dish);
      byRestaurantKey.set(rKey, list);
      if (dish.restaurant_name) {
        const normName = normalizeText(dish.restaurant_name);
        if (normName && !restaurantNameToKey.has(normName)) {
          restaurantNameToKey.set(normName, rKey);
        }
      }
    }
  }

  const sortedRestNames = Array.from(restaurantNameToKey.keys()).sort(
    (a, b) => b.length - a.length,
  );
  const restRegexes = sortedRestNames.map((name) => ({
    name,
    key: restaurantNameToKey.get(name)!,
    regex: new RegExp(`(?<![a-z0-9])${escapeRegExp(name)}(?![a-z0-9])`, "gi"),
  }));

  const sortedIds = Array.from(byId.keys()).sort((a, b) => b.length - a.length);
  const idPattern =
    sortedIds.length > 0
      ? new RegExp(`(?<![a-z0-9])(${sortedIds.map(escapeRegExp).join("|")})(?![a-z0-9])`, "gi")
      : null;

  const singleRestaurantKey =
    byRestaurantKey.size === 1 ? Array.from(byRestaurantKey.keys())[0] : null;

  const usedIds = new Set<string>();
  const matched: ChatDishCardItem[] = [];
  let currentRestaurantKey: string | null = singleRestaurantKey;
  let inUnknownRestaurantSection = false;

  const pushDish = (dish: ChatDishCardItem | null) => {
    if (!dish) return;
    const key = normalizeDishId(dish.id);
    if (usedIds.has(key)) return;
    usedIds.add(key);
    matched.push(dish);
  };

  for (const rawText of assistantTexts) {
    const lines = rawText.split(/\r?\n/);
    for (const rawLine of lines) {
      const line = stripMarkdownInline(rawLine);
      if (!line.trim()) continue;

      const lineLower = line.toLowerCase();
      const linePrice = extractLinePriceInr(line);
      const lineRating = extractLineRating(line);

      // 1. Check explicit dish_id mentions first (globally unambiguous).
      let masked = lineLower;
      if (idPattern) {
        idPattern.lastIndex = 0;
        let idMatch: RegExpExecArray | null;
        while ((idMatch = idPattern.exec(lineLower)) !== null) {
          const hit = byId.get(normalizeDishId(idMatch[1]));
          if (hit) {
            pushDish(hit);
            currentRestaurantKey = restaurantKeyForDish(hit) || currentRestaurantKey;
            inUnknownRestaurantSection = false;
            masked =
              masked.slice(0, idMatch.index) +
              " ".repeat(idMatch[0].length) +
              masked.slice(idMatch.index + idMatch[0].length);
          }
        }
      }

      // 2. Detect restaurant names mentioned on this line (longest name first).
      let lineRestaurantKey: string | null = null;
      for (const entry of restRegexes) {
        entry.regex.lastIndex = 0;
        const hit = entry.regex.exec(masked);
        if (hit) {
          if (!lineRestaurantKey) {
            lineRestaurantKey = entry.key;
            currentRestaurantKey = entry.key;
            inUnknownRestaurantSection = false;
          }
          masked =
            masked.slice(0, hit.index) +
            " ".repeat(hit[0].length) +
            masked.slice(hit.index + hit[0].length);
        }
      }

      // A numbered list header mentioning an unknown restaurant resets section scope
      // so dishes under it are never misattributed to the previous or another restaurant.
      if (!lineRestaurantKey && !singleRestaurantKey && /^\s*\d+[.)]\s+/.test(line)) {
        currentRestaurantKey = null;
        inUnknownRestaurantSection = true;
        continue;
      }

      if (inUnknownRestaurantSection && !lineRestaurantKey) {
        continue;
      }

      const activeScopeKey = lineRestaurantKey ?? currentRestaurantKey ?? singleRestaurantKey;
      const scopeDishes = activeScopeKey ? byRestaurantKey.get(activeScopeKey) ?? [] : uniqueAll;

      // Group scoped candidates by normalized dish name, longest name first so
      // "Paneer Butter Masala (Special)" claims its span before "Paneer Butter Masala".
      const byName = new Map<string, ChatDishCardItem[]>();
      for (const dish of scopeDishes) {
        const normName = normalizeText(dish.name);
        if (!normName) continue;
        const list = byName.get(normName) ?? [];
        list.push(dish);
        byName.set(normName, list);
      }

      const sortedNames = Array.from(byName.keys()).sort((a, b) => b.length - a.length);
      const foundOnLine: Array<{ index: number; dish: ChatDishCardItem }> = [];

      for (const normName of sortedNames) {
        const nameRegex = new RegExp(
          `(?<![a-z0-9])${escapeRegExp(normName)}(?![a-z0-9])`,
          "gi",
        );
        let match: RegExpExecArray | null;
        while ((match = nameRegex.exec(masked)) !== null) {
          const allNamedCandidates = byName.get(normName) ?? [];
          const rawCandidates = allNamedCandidates.filter(
            (d) => !usedIds.has(normalizeDishId(d.id)),
          );
          if (rawCandidates.length === 0) continue;

          // Without a restaurant scope, only accept an unambiguous match across
          // restaurants (exact single candidate total, or narrowed to one by exact price).
          let eligible = rawCandidates;
          if (!activeScopeKey && allNamedCandidates.length > 1) {
            if (linePrice !== null) {
              const priceMatches = allNamedCandidates.filter(
                (d) => Math.round(d.price_inr * 100) === Math.round(linePrice * 100),
              );
              eligible =
                priceMatches.length === 1 && !usedIds.has(normalizeDishId(priceMatches[0].id))
                  ? priceMatches
                  : [];
            } else {
              eligible = [];
            }
          }

          const picked = pickBestCandidate(eligible, linePrice, lineRating, usedIds);
          if (picked) {
            foundOnLine.push({ index: match.index, dish: picked });
            usedIds.add(normalizeDishId(picked.id));
            masked =
              masked.slice(0, match.index) +
              " ".repeat(match[0].length) +
              masked.slice(match.index + match[0].length);
          }
        }
      }

      foundOnLine.sort((a, b) => a.index - b.index);
      for (const item of foundOnLine) {
        matched.push(item.dish);
      }
    }
  }

  return matched;
}

/**
 * Select at most `imageLimit` best matching dishes for display with images.
 *
 * When Genie's reply names specific tool-returned dishes, only those exact
 * resolved dishes are returned (capped at `imageLimit`) so every card matches
 * the text reply. When no specific dishes are matched in prose, falls back to
 * the top `imageLimit` ranked dishes from the tool results.
 */
export function selectFeaturedChatDishes(
  allDishes: ChatDishCardItem[],
  assistantTexts: string[] = [],
  imageLimit: number = CHAT_DISH_IMAGE_LIMIT,
): { featured: ChatDishCardItem[]; matchedCount: number } {
  const uniqueAll = deduplicateDishesById(allDishes);
  const safeLimit = Math.max(0, Math.floor(imageLimit));
  const matched = matchDishesMentionedInText(uniqueAll, assistantTexts);

  if (matched.length > 0) {
    return {
      featured: matched.slice(0, safeLimit),
      matchedCount: matched.length,
    };
  }

  return {
    featured: uniqueAll.slice(0, safeLimit),
    matchedCount: 0,
  };
}

/** Return true when the user prompt looks like a food search or suggestion request. */
export function isSuggestionOrSearchQuery(message: string | undefined | null): boolean {
  if (!message) return false;
  return (
    STRONG_SUGGESTION_QUERY_RE.test(message) ||
    (DISCOVERY_VERB_RE.test(message) && FOOD_DISCOVERY_CONTEXT_RE.test(message))
  );
}

/**
 * Ensure `"Suggest more items"` is included among follow-up chips for search
 * or suggestion turns, without exceeding `maxChips` or duplicating the chip.
 */
export function ensureSuggestMoreChip(
  suggestions: string[],
  shouldInclude: boolean,
  maxChips: number = 4,
): string[] {
  const safeMax = Math.max(1, Math.floor(maxChips));
  const cleaned: string[] = [];
  const seen = new Set<string>();
  const targetNorm = SUGGEST_MORE_CHIP.toLowerCase();

  for (const raw of suggestions) {
    if (typeof raw !== "string") continue;
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const norm = trimmed.toLowerCase();
    if (seen.has(norm)) continue;
    seen.add(norm);
    cleaned.push(trimmed);
  }

  if (!shouldInclude) {
    return cleaned.slice(0, safeMax);
  }

  if (seen.has(targetNorm)) {
    const capped = cleaned.slice(0, safeMax);
    if (capped.some((chip) => chip.toLowerCase() === targetNorm)) {
      return capped;
    }
    return [...cleaned.filter((chip) => chip.toLowerCase() !== targetNorm).slice(0, safeMax - 1), SUGGEST_MORE_CHIP];
  }

  return [...cleaned.slice(0, safeMax - 1), SUGGEST_MORE_CHIP];
}

/**
 * Group flat chat entries into user-delimited turns and compute one aligned,
 * deduplicated dish-card plan per turn anchored at the turn's dish-search tool
 * entry so cards render ABOVE the assistant comment and suggestion chips stay last.
 *
 * When the final turn is still actively streaming, `awaitingReply` is true so
 * the UI does not flash unaligned raw tool-result cards before Genie's reply lands.
 */
export function buildTurnDishPlans(
  entries: TurnDishEntryLike[],
  isStreaming: boolean,
  imageLimit: number = CHAT_DISH_IMAGE_LIMIT,
): Map<number, TurnDishPlan> {
  const plans = new Map<number, TurnDishPlan>();
  if (entries.length === 0) return plans;

  let turnStart = 0;
  while (turnStart < entries.length) {
    let turnEnd = turnStart + 1;
    while (turnEnd < entries.length && entries[turnEnd].kind !== "user") {
      turnEnd += 1;
    }

    const toolResults: ToolResultRecord[] = [];
    const assistantTexts: string[] = [];
    let lastDishToolIndex = -1;

    for (let i = turnStart; i < turnEnd; i++) {
      const entry = entries[i];
      if (
        entry.kind === "tool" &&
        !entry.isError &&
        entry.result !== undefined &&
        (entry.name === "search_restaurants" || entry.name === "get_menu")
      ) {
        toolResults.push({ name: entry.name, result: entry.result });
        lastDishToolIndex = i;
      } else if (
        entry.kind === "assistant" &&
        typeof entry.text === "string" &&
        entry.text.trim() &&
        !(typeof entry.id === "string" && entry.id.startsWith("asst-mismatch-"))
      ) {
        assistantTexts.push(entry.text);
      }
    }

    if (toolResults.length > 0 && lastDishToolIndex !== -1) {
      const allDishes = extractDishesFromToolResults(toolResults);
      if (allDishes.length > 0) {
        const isLastTurn = turnEnd === entries.length;
        const awaitingReply = isStreaming && isLastTurn;
        const { featured, matchedCount } = selectFeaturedChatDishes(
          allDishes,
          assistantTexts,
          imageLimit,
        );
        plans.set(lastDishToolIndex, {
          anchorIndex: lastDishToolIndex,
          totalCount: allDishes.length,
          featured,
          allDishes,
          matchedCount,
          awaitingReply,
        });
      }
    }

    turnStart = turnEnd;
  }

  return plans;
}
