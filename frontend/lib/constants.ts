import type { DietLiteral } from "./types";

export interface CityInfo {
  name: string;
  label: string;
  lat: number;
  lng: number;
}

export const SUPPORTED_CITIES: CityInfo[] = [
  { name: "Bengaluru", label: "Bengaluru", lat: 12.9716, lng: 77.5946 },
  { name: "Mumbai", label: "Mumbai", lat: 19.076, lng: 72.8777 },
  { name: "Delhi", label: "Delhi", lat: 28.6139, lng: 77.209 },
  { name: "Hyderabad", label: "Hyderabad", lat: 17.385, lng: 78.4867 },
  { name: "Chennai", label: "Chennai", lat: 13.0827, lng: 80.2707 },
  { name: "Pune", label: "Pune", lat: 18.5204, lng: 73.8567 },
];

export const CITY_BY_NAME = Object.fromEntries(
  SUPPORTED_CITIES.map((city) => [city.name, city]),
) as Record<string, CityInfo>;

export interface AllergenOption {
  id: string;
  label: string;
  examples: string;
}

/** Exact 7 canonical allergen tokens enforced by backend/app/guardrails/allergens.py */
export const CANONICAL_ALLERGENS: AllergenOption[] = [
  { id: "peanut", label: "Peanuts", examples: "Groundnuts, peanut chutney" },
  { id: "tree_nut", label: "Tree nuts", examples: "Cashew, almond, pistachio" },
  { id: "dairy", label: "Dairy", examples: "Paneer, ghee, cream, curd" },
  { id: "gluten", label: "Gluten", examples: "Wheat, naan, maida" },
  { id: "soy", label: "Soy", examples: "Tofu, soya sauce" },
  { id: "shellfish", label: "Shellfish", examples: "Prawn, shrimp, crab" },
  { id: "egg", label: "Egg", examples: "Egg curry, omelette, mayo" },
];

export const ALLERGEN_LABEL: Record<string, string> = Object.fromEntries(
  CANONICAL_ALLERGENS.map((a) => [a.id, a.label]),
);

export interface DietOption {
  id: DietLiteral;
  label: string;
  shortLabel: string;
  description: string;
}

export const DIET_OPTIONS: DietOption[] = [
  {
    id: "any",
    label: "Any",
    shortLabel: "Any",
    description: "No dietary restriction. Blocked allergens still apply independently.",
  },
  {
    id: "veg",
    label: "Veg",
    shortLabel: "Veg",
    description: "100% plant & dairy. Zero meat, fish, or eggs.",
  },
  {
    id: "eggetarian",
    label: "Eggetarian",
    shortLabel: "Egg",
    description: "Vegetarian dishes plus egg-based bakes & curries.",
  },
  {
    id: "jain",
    label: "Jain",
    shortLabel: "Jain",
    description: "Strictly Jain-friendly veg dishes only.",
  },
  {
    id: "nonveg",
    label: "Non-veg",
    shortLabel: "Non-veg",
    description: "All cuisines including poultry, meat, and seafood.",
  },
];

export const DIET_LABEL: Record<DietLiteral, string> = {
  any: "Any",
  veg: "Veg",
  eggetarian: "Eggetarian",
  jain: "Jain",
  nonveg: "Non-veg",
};

/** Exact dataset spice_level values (0-5) from data/dishes.json. */
export const SPICE_LEVELS = [
  { value: 0, label: "0 · No spice" },
  { value: 1, label: "1 · Mild" },
  { value: 2, label: "2 · Light-Med" },
  { value: 3, label: "3 · Medium" },
  { value: 4, label: "4 · Hot" },
  { value: 5, label: "5 · Extra hot" },
] as const;

export const CUISINE_OPTIONS = [
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Street Food",
  "Coastal",
  "Desserts",
  "Cafe",
];

export const ORDER_STATUS_STEPS = [
  { status: "PLACED", label: "Placed", hint: "Order confirmed & ticket consumed" },
  { status: "ACCEPTED", label: "Accepted", hint: "Kitchen accepted your order" },
  { status: "PREPARING", label: "Preparing", hint: "Cooking fresh right now" },
  { status: "OUT_FOR_DELIVERY", label: "On the way", hint: "Rider heading to your pin" },
  { status: "DELIVERED", label: "Delivered", hint: "Enjoy your meal!" },
] as const;

export const CANCELLABLE_STATUSES = new Set(["PLACED", "ACCEPTED", "PREPARING"]);

export const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED"]);

export const QUICK_PROMPTS = [
  "Something spicy under ₹300 that arrives in 30 min",
  "300 ke andar kuch spicy suggest karo",
  "Show me Jain-friendly options nearby",
  "Order paneer tikka and garlic naan",
  "I want prawn curry",
];

export function formatAllergenName(code: string): string {
  return ALLERGEN_LABEL[code] ?? code.replaceAll("_", " ");
}

const CITY_ALIASES: Record<string, string> = {
  bengaluru: "Bengaluru",
  bangalore: "Bengaluru",
  blr: "Bengaluru",
  mumbai: "Mumbai",
  bombay: "Mumbai",
  bom: "Mumbai",
  delhi: "Delhi",
  "new delhi": "Delhi",
  ncr: "Delhi",
  hyderabad: "Hyderabad",
  hyd: "Hyderabad",
  chennai: "Chennai",
  madras: "Chennai",
  maa: "Chennai",
  pune: "Pune",
  poona: "Pune",
  pnq: "Pune",
};

export function normalizeCityName(raw?: string | null): string {
  if (!raw) return "";
  const cleaned = raw.trim();
  if (!cleaned) return "";
  return CITY_ALIASES[cleaned.toLowerCase()] ?? cleaned;
}

export function isSameCity(a?: string | null, b?: string | null): boolean {
  const normA = normalizeCityName(a);
  const normB = normalizeCityName(b);
  if (!normA || !normB) return true;
  return normA.toLowerCase() === normB.toLowerCase();
}

/** Matches `ChatRequest.message` max_length on the backend. */
export const CHAT_MESSAGE_MAX_LENGTH = 4000;
