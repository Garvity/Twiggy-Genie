import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildExpandableDishes,
  buildTurnDishPlans,
  CHAT_DISH_EXPAND_STEP,
  CHAT_DISH_IMAGE_LIMIT,
  CHAT_DISH_TEN_OPTION,
  ensureSuggestMoreChip,
  expandDishList,
  extractAllDishesFromToolResult,
  extractDishesFromToolResults,
  isSuggestionOrSearchQuery,
  matchDishesMentionedInText,
  sanitizeDishImageUrl,
  selectFeaturedChatDishes,
  SUGGEST_MORE_CHIP,
} from "./chat-dishes.ts";

function makeDish(overrides = {}) {
  const id = overrides.id ?? "D0001";
  return {
    id,
    restaurant_id: overrides.restaurant_id ?? "R001",
    name: overrides.name ?? "Sample Dish",
    diet_class: overrides.diet_class ?? "veg",
    jain_friendly: overrides.jain_friendly ?? true,
    spice_level: overrides.spice_level ?? 1,
    allergens: overrides.allergens ?? [],
    price_inr: overrides.price_inr ?? 200,
    prep_minutes: overrides.prep_minutes ?? 15,
    rating: overrides.rating ?? 4.2,
    available: overrides.available ?? true,
    image_url:
      "image_url" in overrides
        ? overrides.image_url
        : `https://res.cloudinary.com/demo/image/upload/${id.toLowerCase()}.jpg`,
  };
}

function makeSearchPayload(groups) {
  return {
    city: "Bengaluru",
    total: groups.length,
    results: groups.map((g) => ({
      restaurant: {
        id: g.id,
        name: g.name,
        city: "Bengaluru",
        cuisine: g.cuisine ?? "Indian",
        rating: g.rating ?? 4.5,
        is_open: true,
      },
      matching_dishes: g.dishes,
      hidden_for_safety: 0,
    })),
  };
}

describe("sanitizeDishImageUrl", () => {
  it("accepts valid http, https, and relative root paths", () => {
    assert.equal(
      sanitizeDishImageUrl("https://res.cloudinary.com/demo/img.jpg"),
      "https://res.cloudinary.com/demo/img.jpg",
    );
    assert.equal(
      sanitizeDishImageUrl("  http://example.com/a.png  "),
      "http://example.com/a.png",
    );
    assert.equal(sanitizeDishImageUrl("/images/dish.jpg"), "/images/dish.jpg");
  });

  it("rejects empty, whitespace, unsafe, and protocol-relative URLs", () => {
    assert.equal(sanitizeDishImageUrl(null), null);
    assert.equal(sanitizeDishImageUrl(undefined), null);
    assert.equal(sanitizeDishImageUrl(""), null);
    assert.equal(sanitizeDishImageUrl("   "), null);
    assert.equal(sanitizeDishImageUrl("javascript:alert(1)"), null);
    assert.equal(sanitizeDishImageUrl("data:image/png;base64,abc"), null);
    assert.equal(sanitizeDishImageUrl("//evil.example.com/a.jpg"), null);
    assert.equal(sanitizeDishImageUrl("not-a-url"), null);
  });
});

describe("extractAllDishesFromToolResult", () => {
  it("extracts all matching dishes so text alignment can search the full tool output", () => {
    const dishes = Array.from({ length: 12 }, (_, i) =>
      makeDish({ id: `D00${String(i + 1).padStart(2, "0")}`, name: `Jain Dish ${i + 1}` }),
    );
    const payload = makeSearchPayload([{ id: "R001", name: "Test Kitchen", dishes }]);
    const extracted = extractAllDishesFromToolResult("search_restaurants", payload);
    assert.equal(extracted.length, 12);
    assert.equal(extracted[11].id, "D0012");
    assert.equal(extracted[11].restaurant_name, "Test Kitchen");
  });

  it("deduplicates by normalized dish ID and ignores error payloads", () => {
    const payload = {
      restaurant: { id: "R001", name: "Menu Kitchen", rating: 4.4 },
      dishes: [
        makeDish({ id: "D0001", name: "Idli Sambar" }),
        makeDish({ id: "d0001", name: "Idli Sambar" }),
        makeDish({ id: "D0002", name: "Medu Vada", image_url: "javascript:bad()" }),
      ],
    };
    const extracted = extractAllDishesFromToolResult("get_menu", payload);
    assert.equal(extracted.length, 2);
    assert.equal(extracted[1].image_url, null);
    assert.deepEqual(extractAllDishesFromToolResult("get_menu", { error: { code: "NOT_FOUND" } }), []);
  });
});

describe("screenshot regression: Jain-friendly recommendation alignment", () => {
  const jainPayload = makeSearchPayload([
    {
      id: "R031",
      name: "Biryani Express 31",
      cuisine: "Desserts",
      rating: 4.7,
      dishes: [
        makeDish({ id: "D0756", restaurant_id: "R031", name: "Peanut Chikki (Special)", price_inr: 124, rating: 4.5 }),
        makeDish({ id: "D0757", restaurant_id: "R031", name: "Fruit Custard (Regular)", price_inr: 124, rating: 4.5 }),
        makeDish({ id: "D0767", restaurant_id: "R031", name: "Rasmalai (Regular)", price_inr: 156, rating: 4.1 }),
        makeDish({ id: "D0763", restaurant_id: "R031", name: "Peanut Chikki (Large)", price_inr: 156, rating: 3.7 }),
        makeDish({ id: "D0774", restaurant_id: "R031", name: "Peanut Chikki (Large)", price_inr: 156, rating: 3.7 }),
      ],
    },
    {
      id: "R001",
      name: "Chaat Hub 1",
      cuisine: "South Indian",
      rating: 4.7,
      dishes: [
        makeDish({ id: "D0003", restaurant_id: "R001", name: "Rava Upma", price_inr: 343, rating: 4.6 }),
      ],
    },
    {
      id: "R085",
      name: "Sweet Corner 85",
      cuisine: "South Indian",
      rating: 4.6,
      dishes: [
        makeDish({ id: "D2115", restaurant_id: "R085", name: "Rava Upma (Combo)", price_inr: 409, rating: 3.6 }),
        makeDish({ id: "D2102", restaurant_id: "R085", name: "Idli Sambar", price_inr: 409, rating: 4.7 }),
        makeDish({ id: "D2107", restaurant_id: "R085", name: "Rava Upma", price_inr: 272, rating: 3.8 }),
        makeDish({ id: "D2106", restaurant_id: "R085", name: "Medu Vada", price_inr: 341, rating: 4.9 }),
        makeDish({ id: "D2104", restaurant_id: "R085", name: "Medu Vada", price_inr: 409, rating: 4.1 }),
      ],
    },
    {
      id: "R073",
      name: "Tadka Cafe 73",
      cuisine: "North Indian",
      rating: 4.6,
      dishes: [
        makeDish({ id: "D1810", restaurant_id: "R073", name: "Jeera Rice (Large)", price_inr: 341, rating: 4.6 }),
        makeDish({ id: "D1817", restaurant_id: "R073", name: "Paneer Butter Masala (Special)", price_inr: 409, rating: 4.7 }),
        makeDish({ id: "D1811", restaurant_id: "R073", name: "Jeera Rice (Large)", price_inr: 341, rating: 4.1 }),
      ],
    },
    {
      id: "R025",
      name: "Dosa Co 25",
      cuisine: "North Indian",
      rating: 3.6,
      dishes: [
        makeDish({ id: "D0606", restaurant_id: "R025", name: "Jeera Rice", price_inr: 272, rating: 4.7 }),
        makeDish({ id: "D0602", restaurant_id: "R025", name: "Paneer Butter Masala", price_inr: 272, rating: 3.6 }),
        makeDish({ id: "D0621", restaurant_id: "R025", name: "Paneer Butter Masala (Regular)", price_inr: 409, rating: 4.8 }),
      ],
    },
  ]);

  const assistantReply = [
    "Here are some great Jain-friendly options nearby in Bengaluru:",
    "1. **Sweet Corner 85** (South Indian • 2.4 km away • 23 mins)",
    "   - Idli Sambar – ₹409 (Rating: 4.7)",
    "   - Medu Vada – ₹341 (Rating: 4.9)",
    "   - Rava Upma – ₹272 (Rating: 3.8)",
    "2. **Dosa Co 25** (North Indian • 3.4 km away • 26 mins)",
    "   - Jeera Rice – ₹272 (Rating: 4.7)",
    "   - Paneer Butter Masala – ₹272 (Rating: 3.6)",
    "3. **Tadka Cafe 73** (North Indian • 6.0 km away • 33 mins)",
    "   - Jeera Rice (Large) – ₹341 (Rating: 4.6)",
    "   - Paneer Butter Masala (Special) – ₹409 (Rating: 4.7)",
    "Would you like to add any of these dishes to your cart?",
  ].join("\n");

  it("caps featured cards at 6 exact comment-matched dishes with matching image URLs", () => {
    const allDishes = extractAllDishesFromToolResult("search_restaurants", jainPayload);
    const { featured, matchedCount } = selectFeaturedChatDishes(
      allDishes,
      [assistantReply],
      CHAT_DISH_IMAGE_LIMIT,
    );

    assert.equal(matchedCount, 7);
    assert.equal(featured.length, 6);
    assert.deepEqual(
      featured.map((d) => [d.id, d.restaurant_name, d.name, d.price_inr, d.rating]),
      [
        ["D2102", "Sweet Corner 85", "Idli Sambar", 409, 4.7],
        ["D2106", "Sweet Corner 85", "Medu Vada", 341, 4.9],
        ["D2107", "Sweet Corner 85", "Rava Upma", 272, 3.8],
        ["D0606", "Dosa Co 25", "Jeera Rice", 272, 4.7],
        ["D0602", "Dosa Co 25", "Paneer Butter Masala", 272, 3.6],
        ["D1810", "Tadka Cafe 73", "Jeera Rice (Large)", 341, 4.6],
      ],
    );
    for (const dish of featured) {
      assert.equal(
        dish.image_url,
        `https://res.cloudinary.com/demo/image/upload/${dish.id.toLowerCase()}.jpg`,
      );
    }
  });

  it("stays identical when dietary filtering reorders the underlying dish array", () => {
    const reversedGroups = [...jainPayload.results].reverse().map((g) => ({
      id: g.restaurant.id,
      name: g.restaurant.name,
      rating: g.restaurant.rating,
      dishes: [...g.matching_dishes].reverse(),
    }));
    const allDishes = extractAllDishesFromToolResult(
      "search_restaurants",
      makeSearchPayload(reversedGroups),
    );
    const { featured } = selectFeaturedChatDishes(allDishes, [assistantReply], 6);
    assert.deepEqual(
      featured.map((d) => d.id),
      ["D2102", "D2106", "D2107", "D0606", "D0602", "D1810"],
    );
  });
});

describe("dish matching disambiguation & 6-dish cap", () => {
  it("prefers explicit dish IDs when present and avoids ambiguous cross-restaurant guesses", () => {
    const allDishes = extractAllDishesFromToolResult(
      "search_restaurants",
      makeSearchPayload([
        {
          id: "R001",
          name: "Spice A",
          dishes: [makeDish({ id: "D0101", restaurant_id: "R001", name: "Paneer Tikka", price_inr: 250 })],
        },
        {
          id: "R002",
          name: "Spice B",
          dishes: [makeDish({ id: "D0202", restaurant_id: "R002", name: "Paneer Tikka", price_inr: 320 })],
        },
      ]),
    );

    assert.deepEqual(
      matchDishesMentionedInText(allDishes, ["Try Paneer Tikka today!"]),
      [],
    );
    assert.deepEqual(
      matchDishesMentionedInText(allDishes, ["Try Paneer Tikka — ₹320"]).map((d) => d.id),
      ["D0202"],
    );
    assert.deepEqual(
      matchDishesMentionedInText(allDishes, ["I recommend D0101 for you."]).map((d) => d.id),
      ["D0101"],
    );
  });

  it("resets restaurant scope when a numbered heading names an unknown restaurant", () => {
    const allDishes = extractAllDishesFromToolResult(
      "search_restaurants",
      makeSearchPayload([
        {
          id: "R001",
          name: "Alpha Kitchen",
          dishes: [makeDish({ id: "D0011", restaurant_id: "R001", name: "Masala Dosa", price_inr: 150 })],
        },
        {
          id: "R002",
          name: "Beta Kitchen",
          dishes: [makeDish({ id: "D0022", restaurant_id: "R002", name: "Masala Dosa", price_inr: 150 })],
        },
      ]),
    );
    const text = [
      "1. **Alpha Kitchen**",
      "   - Masala Dosa – ₹150",
      "2. **Unknown Spot 99**",
      "   - Masala Dosa – ₹150",
    ].join("\n");
    const matched = matchDishesMentionedInText(allDishes, [text]);
    assert.deepEqual(
      matched.map((d) => d.id),
      ["D0011"],
    );
  });

  it("shows fewer matched dishes without padding unmentioned ones, and caps fallback at 6", () => {
    const pool = Array.from({ length: 12 }, (_, i) =>
      makeDish({ id: `D1${String(i).padStart(3, "0")}`, name: `Dish ${i + 1}`, price_inr: 100 + i }),
    );

    const matchedTwo = selectFeaturedChatDishes(pool, ["Try Dish 1 and Dish 2"], 6);
    assert.deepEqual(matchedTwo.featured.map((d) => d.id), ["D1000", "D1001"]);

    const fallbackThree = selectFeaturedChatDishes(pool.slice(0, 3), [], 6);
    assert.equal(fallbackThree.featured.length, 3);

    const fallbackSix = selectFeaturedChatDishes(pool.slice(0, 6), [], 6);
    assert.equal(fallbackSix.featured.length, 6);

    const fallbackTwelve = selectFeaturedChatDishes(pool, [], 6);
    assert.equal(fallbackTwelve.featured.length, 6);
  });

  it("handles vegan, vegetarian, and non-veg dishes with allergen checks intact", () => {
    const combined = extractDishesFromToolResults([
      {
        name: "search_restaurants",
        result: makeSearchPayload([
          {
            id: "R010",
            name: "Green Bowl",
            dishes: [
              makeDish({ id: "D0301", restaurant_id: "R010", name: "Vegan Tofu Curry", diet_class: "veg", jain_friendly: false, allergens: ["soy"] }),
              makeDish({ id: "D0302", restaurant_id: "R010", name: "Veg Pulao", diet_class: "veg", jain_friendly: true, allergens: [] }),
            ],
          },
        ]),
      },
      {
        name: "get_menu",
        result: {
          restaurant: { id: "R011", name: "Grill House", rating: 4.5 },
          dishes: [
            makeDish({ id: "D0401", restaurant_id: "R011", name: "Chicken Tikka", diet_class: "nonveg", jain_friendly: false, allergens: ["dairy"] }),
            makeDish({ id: "D0302", restaurant_id: "R010", name: "Veg Pulao", diet_class: "veg", jain_friendly: true, allergens: [] }),
          ],
        },
      },
    ]);
    assert.equal(combined.length, 3);
    assert.deepEqual(
      combined.map((d) => [d.id, d.diet_class, d.allergens]),
      [
        ["D0301", "veg", ["soy"]],
        ["D0302", "veg", []],
        ["D0401", "nonveg", ["dairy"]],
      ],
    );
  });
});

describe("buildTurnDishPlans (images-first order, streaming & multi-turn isolation)", () => {
  const turn1Payload = makeSearchPayload([
    {
      id: "R001",
      name: "Turn One Kitchen",
      dishes: [makeDish({ id: "D0001", restaurant_id: "R001", name: "Idli Sambar", price_inr: 120 })],
    },
  ]);
  const turn2Payload = makeSearchPayload([
    {
      id: "R002",
      name: "Turn Two Kitchen",
      dishes: [
        makeDish({ id: "D0002", restaurant_id: "R002", name: "Wrong First Dish", price_inr: 110 }),
        makeDish({ id: "D0003", restaurant_id: "R002", name: "Palak Paneer", price_inr: 280 }),
      ],
    },
  ]);

  it("anchors matched cards at the tool entry (above the comment) and defers while streaming", () => {
    const entries = [
      { kind: "user", id: "u1", text: "idli" },
      { kind: "tool", id: "t1", name: "search_restaurants", result: turn1Payload },
      { kind: "assistant", id: "a1", text: "1. Turn One Kitchen\n- Idli Sambar – ₹120" },
      { kind: "assistant", id: "asst-mismatch-1", text: "Replace cart with Wrong First Dish?" },
      { kind: "user", id: "u2", text: "palak paneer" },
      { kind: "tool", id: "t2", name: "search_restaurants", result: turn2Payload },
    ];

    const streamingPlans = buildTurnDishPlans(entries, true);
    assert.equal(streamingPlans.get(1)?.awaitingReply, false);
    assert.deepEqual(streamingPlans.get(1)?.featured.map((d) => d.id), ["D0001"]);
    assert.equal(streamingPlans.get(5)?.awaitingReply, true);
    assert.equal(streamingPlans.get(5)?.totalCount, 2);

    const doneEntries = [
      ...entries,
      { kind: "assistant", id: "a2", text: "1. Turn Two Kitchen\n- Palak Paneer – ₹280" },
    ];
    const donePlans = buildTurnDishPlans(doneEntries, false);
    // Anchored at tool index 5 (above assistant reply at index 6) and matched to Palak Paneer.
    assert.deepEqual(donePlans.get(5)?.featured.map((d) => d.id), ["D0003"]);
    assert.equal(donePlans.get(5)?.awaitingReply, false);
    assert.equal(donePlans.get(6), undefined);
  });
});

describe("Suggest more items chip helpers", () => {
  it("detects search and suggestion prompts in English and Hinglish", () => {
    assert.equal(isSuggestionOrSearchQuery("Show me Jain-friendly options nearby"), true);
    assert.equal(isSuggestionOrSearchQuery("Suggest something spicy under 300"), true);
    assert.equal(isSuggestionOrSearchQuery("Jain options dikhao"), true);
    assert.equal(isSuggestionOrSearchQuery("Find veg dinner"), true);
    assert.equal(isSuggestionOrSearchQuery("aur dikhao"), true);
    assert.equal(isSuggestionOrSearchQuery("Cancel my last order"), false);
    assert.equal(isSuggestionOrSearchQuery("Preview my cart"), false);
    assert.equal(isSuggestionOrSearchQuery("Show me my cart"), false);
    assert.equal(isSuggestionOrSearchQuery("Mera bill dikhao"), false);
    assert.equal(isSuggestionOrSearchQuery("Preview dikhao"), false);
    assert.equal(isSuggestionOrSearchQuery("Find my last order"), false);
  });

  it("includes Suggest more items without exceeding 4 chips or duplicating", () => {
    assert.deepEqual(
      ensureSuggestMoreChip(["Order Idli Sambar", "Show more restaurants", "Filter by rating"], true),
      ["Order Idli Sambar", "Show more restaurants", "Filter by rating", SUGGEST_MORE_CHIP],
    );
    assert.deepEqual(
      ensureSuggestMoreChip(["A", "B", "C", "D"], true),
      ["A", "B", "C", SUGGEST_MORE_CHIP],
    );
    assert.deepEqual(
      ensureSuggestMoreChip(["A", "suggest more items", "B"], true),
      ["A", "suggest more items", "B"],
    );
    assert.deepEqual(
      ensureSuggestMoreChip(["A", "B", "C", "D", SUGGEST_MORE_CHIP], true),
      ["A", "B", "C", SUGGEST_MORE_CHIP],
    );
    assert.deepEqual(ensureSuggestMoreChip([], true), [SUGGEST_MORE_CHIP]);
    assert.deepEqual(
      ensureSuggestMoreChip(["Preview my order", "Clear my cart"], false),
      ["Preview my order", "Clear my cart"],
    );
  });
});


describe("local dish expansion (no extra LLM/MCP call)", () => {
  const all = Array.from({ length: 19 }, (_, i) =>
    makeDish({ id: `D${String(i + 1).padStart(4, "0")}`, name: `Dish ${i + 1}` }),
  );
  const featured = all.slice(0, CHAT_DISH_IMAGE_LIMIT);

  it("keeps 6 cards by default and reports the remaining count", () => {
    const view = expandDishList(featured, all, CHAT_DISH_IMAGE_LIMIT);
    assert.equal(view.visible.length, 6);
    assert.equal(view.total, 19);
    assert.equal(view.remaining, 13);
    assert.equal(view.canShowAll, true);
    assert.equal(view.canShowTen, true);
    assert.equal(view.nextMoreCount, 12);
  });

  it("expands in steps without duplicating a dish", () => {
    const view = expandDishList(featured, all, CHAT_DISH_IMAGE_LIMIT + CHAT_DISH_EXPAND_STEP);
    assert.equal(view.visible.length, 12);
    const ids = view.visible.map((d) => d.id);
    assert.equal(new Set(ids).size, ids.length);
    // Featured order is preserved at the head of the list.
    assert.deepEqual(ids.slice(0, 6), featured.map((d) => d.id));
  });

  it("offers Show 10 only while under 10 are visible and Show all only when more remain", () => {
    const under = expandDishList(featured, all, 6);
    assert.equal(under.canShowTen, true);

    const atTen = expandDishList(featured, all, CHAT_DISH_TEN_OPTION);
    assert.equal(atTen.canShowTen, false);

    const everything = expandDishList(featured, all, all.length);
    assert.equal(everything.remaining, 0);
    assert.equal(everything.canShowAll, false);
    assert.equal(everything.canShowTen, false);
  });

  it("offers Show less from any expanded state and hides it at the default 6", () => {
    // Default view: nothing to collapse back to.
    assert.equal(expandDishList(featured, all, CHAT_DISH_IMAGE_LIMIT).canShowLess, false);

    // Any expansion past 6 (Show more, Show 10, Show all) is collapsible.
    assert.equal(expandDishList(featured, all, 12).canShowLess, true);
    assert.equal(expandDishList(featured, all, CHAT_DISH_TEN_OPTION).canShowLess, true);
    // Still collapsible after "Show all" leaves zero remaining.
    const everything = expandDishList(featured, all, all.length);
    assert.equal(everything.remaining, 0);
    assert.equal(everything.canShowLess, true);

    // Collapsing returns exactly the default 6 cards.
    const collapsed = expandDishList(featured, all, CHAT_DISH_IMAGE_LIMIT);
    assert.deepEqual(collapsed.visible.map((d) => d.id), featured.map((d) => d.id));
  });

  it("never offers Show less when fewer than 6 dishes were fetched", () => {
    const tiny = all.slice(0, 4);
    const view = expandDishList(tiny, tiny, 4);
    assert.equal(view.canShowLess, false);
    assert.equal(view.remaining, 0);
  });

  it("matches prose-referenced dishes first, then appends the rest of the fetched set", () => {
    const matched = [all[10], all[3]];
    const combined = buildExpandableDishes(matched, all);
    assert.equal(combined.length, 19);
    assert.deepEqual(combined.slice(0, 2).map((d) => d.id), [all[10].id, all[3].id]);

    // Expanding from the matched head must never re-show those dishes later.
    const view = expandDishList(matched, all, 8);
    const ids = view.visible.map((d) => d.id);
    assert.equal(new Set(ids).size, ids.length);
  });

  it("never leaks dishes from another turn (isolation comes from per-turn input)", () => {
    const turn2 = [makeDish({ id: "D9999", name: "Other Turn Dish" })];
    const view = expandDishList(turn2, turn2, 6);
    assert.deepEqual(view.visible.map((d) => d.id), ["D9999"]);
    assert.equal(view.remaining, 0);
  });

  it("exposes per-turn allDishes on the dish plan", () => {
    const payload = makeSearchPayload([
      { id: "R001", name: "Big Kitchen", dishes: all },
    ]);
    const entries = [
      { kind: "user", id: "u1", text: "show 19 dishes" },
      { kind: "tool", id: "t1", name: "search_restaurants", result: payload },
      { kind: "assistant", id: "a1", text: "Here are some dishes." },
    ];
    const plans = buildTurnDishPlans(entries, false);
    const plan = Array.from(plans.values())[0];
    assert.equal(plan.featured.length, CHAT_DISH_IMAGE_LIMIT);
    assert.equal(plan.allDishes.length, 19);
    assert.equal(plan.totalCount, 19);
  });
});
