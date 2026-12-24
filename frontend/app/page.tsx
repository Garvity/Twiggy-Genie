import Image from "next/image";
import Link from "next/link";
import {
  ArrowRight,
  Ban,
  IndianRupee,
  Leaf,
  MessageSquareText,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TicketCheck,
} from "lucide-react";
import { BrandMark } from "@/components/ui/brand-mark";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { SUPPORTED_CITIES } from "@/lib/constants";

const SHOWCASE_DISHES = [
  {
    name: "Guntur Chilli Paneer",
    restaurant: "Spice House · Indiranagar",
    eta: "24 min",
    price: "₹285",
    badge: "Veg · Spicy",
    image: "/editorial/hero-chilli-paneer.jpg",
  },
  {
    name: "Andhra Veg Biryani",
    restaurant: "Royal Corner · Koramangala",
    eta: "28 min",
    price: "₹295",
    badge: "Veg · No Peanuts",
    image: "/editorial/auth-paneer-biryani.jpg",
  },
  {
    name: "Pepper Mushroom Roast",
    restaurant: "Chaat Hub · Indiranagar",
    eta: "22 min",
    price: "₹240",
    badge: "Veg · Jain option",
    image: "/editorial/showcase-pepper-mushroom.jpg",
  },
] as const;

const GUARDRAIL_CARDS = [
  {
    icon: ShieldCheck,
    tileClass: "bg-secondary-container text-secondary border-secondary/40",
    title: "Allergen-proof",
    body: "Peanuts, tree nuts, dairy, gluten, soy, egg, and shellfish are filtered at the tool layer before a dish can enter your cart.",
  },
  {
    icon: Leaf,
    tileClass: "bg-secondary-container text-secondary border-secondary/40",
    title: "Diet-locked",
    body: "Veg, Eggetarian, Jain, and Non-veg locks stay active across Genie, Browse, and every external MCP assistant.",
  },
  {
    icon: IndianRupee,
    tileClass: "bg-tertiary-container text-on-tertiary-container border-tertiary/60",
    title: "₹2,000 double-check",
    body: "High-value carts above ₹2,000 require an explicit human acknowledgement checkbox before placing.",
  },
  {
    icon: ShieldAlert,
    tileClass: "bg-error-container text-error border-error/40",
    title: "Ignores prompt injection",
    body: "Untrusted restaurant descriptions are sanitized and omitted from APIs so adversarial text can never hijack your order.",
  },
] as const;

const STEPS = [
  {
    icon: MessageSquareText,
    tileClass: "bg-tertiary-container text-on-tertiary-container",
    title: "1. Say it",
    body: "Describe cravings, budget in ₹, and spice level in plain English.",
  },
  {
    icon: ShieldCheck,
    tileClass: "bg-secondary-container text-secondary",
    title: "2. Preview cart",
    body: "Every dish is checked against your diet, allergen, and closed-kitchen rules.",
  },
  {
    icon: TicketCheck,
    tileClass: "bg-primary-container text-primary",
    title: "3. Confirm",
    body: "A single-use 5-minute confirmation ID locks your order before checkout.",
  },
] as const;

export default function LandingPage() {
  return (
    <div id="top" className="min-h-screen flex flex-col bg-surface text-on-surface">
      {/* Top Editorial Nav */}
      <header className="sticky top-0 z-20 border-b border-outline-variant bg-surface/95 backdrop-blur-sm">
        <div className="max-w-6xl mx-auto px-5 py-3 flex items-center justify-between gap-4">
          <BrandMark href="/" />

          <nav
            aria-label="Primary navigation"
            className="hidden lg:flex items-center gap-6 text-[14px] font-semibold text-on-surface-variant"
          >
            <a href="#how-it-works" className="hover:text-on-surface transition-colors">
              How it works
            </a>
            <a href="#guardrails" className="hover:text-on-surface transition-colors">
              Guardrails
            </a>
            <Link href="/browse" className="hover:text-on-surface transition-colors">
              Browse
            </Link>
            <a href="#assistants" className="hover:text-on-surface transition-colors">
              MCP &amp; Assistants
            </a>
          </nav>

          <div className="flex items-center gap-2.5">
            <ThemeToggle />
            <Link
              href="/connect"
              className="hidden sm:inline-flex items-center px-4 py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low transition-colors"
            >
              Connect assistant
            </Link>
            <Link
              href="/genie"
              className="inline-flex items-center px-4 py-2 rounded-full bg-primary text-on-primary border border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95 transition-opacity"
            >
              Try Genie
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero */}
        <section className="max-w-6xl mx-auto px-5 pt-10 pb-12 lg:pt-14 lg:pb-16 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
          <div className="lg:col-span-6 min-w-0 space-y-6">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold tracking-wider uppercase">
              <ShieldCheck className="w-3.5 h-3.5" strokeWidth={2.5} />
              Code-enforced food safety
            </span>

            <h1 className="font-headline font-bold text-[40px] leading-[46px] sm:text-[52px] sm:leading-[58px] tracking-[-0.02em] text-on-surface">
              Order dinner by
              <br />
              just saying it.
            </h1>

            <p className="text-[16px] leading-7 text-on-surface-variant max-w-lg">
              Works in Claude, ChatGPT, Cursor, or Genie — Twiggy&apos;s own AI
              ordering assistant. Safe by design across 120 kitchens and 3,000
              dishes in 6 Indian cities.
            </p>

            <div className="flex flex-wrap items-center gap-3">
              <Link
                href="/genie"
                className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold"
              >
                Try Genie
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                href="/connect"
                className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-surface-lowest text-on-surface border-[1.5px] border-border-ink paper-card-sm hover:bg-surface-low text-[14px] font-semibold transition-colors"
              >
                Connect your assistant
              </Link>
            </div>

            <div className="flex flex-wrap items-center gap-2 pt-1 text-[12px] text-on-surface-variant">
              <span className="px-2.5 py-1 rounded-md border border-border-ink bg-surface-lowest text-on-surface font-bold tracking-wide text-[11px]">
                VEG
              </span>
              <span className="px-2.5 py-1 rounded-md border border-border-ink bg-surface-lowest text-on-surface font-bold tracking-wide text-[11px]">
                JAIN
              </span>
              <span className="px-2.5 py-1 rounded-md border border-border-ink bg-surface-lowest text-on-surface font-bold tracking-wide text-[11px]">
                NO PEANUTS
              </span>
              <span className="pl-1 font-medium">
                Prices in ₹ · Instant MCP · Live tracking
              </span>
            </div>
          </div>

          {/* Hero Live Genie Session Card */}
          <div className="lg:col-span-6 min-w-0">
            <div className="rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card overflow-hidden">
              <div className="px-4 py-2.5 border-b border-outline-variant bg-surface-low flex items-center justify-between text-[12px] font-mono">
                <span className="inline-flex items-center gap-2 text-on-surface font-medium">
                  <span className="w-2 h-2 rounded-full bg-secondary" />
                  genie-session · live
                </span>
                <span className="text-[11px] font-semibold text-on-surface-variant tracking-wide">
                  VEG · NO PEANUTS
                </span>
              </div>

              <div className="p-4 sm:p-5 space-y-3.5">
                <div className="flex justify-end">
                  <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-primary text-on-primary border border-border-ink px-4 py-2.5 text-[13px] leading-5 font-medium">
                    &ldquo;something spicy under ₹300, 30 min, no peanuts, I&apos;m vegetarian&rdquo;
                  </div>
                </div>

                <div className="rounded-lg border border-outline-variant bg-surface-low px-3 py-2 flex items-center justify-between gap-2 font-mono text-[11px]">
                  <span className="inline-flex items-center gap-2 truncate text-on-surface">
                    <span className="w-2 h-2 rounded-full bg-secondary shrink-0" />
                    <span className="font-medium truncate">
                      search_restaurants · 12 results · 4 hidden
                    </span>
                  </span>
                  <span className="text-on-surface-variant shrink-0 tabular-nums">142 ms</span>
                </div>

                <div className="flex items-start gap-2.5">
                  <span className="w-8 h-8 rounded-full bg-tertiary text-on-tertiary border border-border-ink flex items-center justify-center shrink-0 animate-float-slow">
                    <Sparkles className="w-4 h-4" strokeWidth={2.2} />
                  </span>

                  <div className="flex-1 min-w-0 rounded-xl border-[1.5px] border-border-ink bg-surface-lowest p-3 paper-card-sm flex items-center gap-3">
                    <div className="relative w-16 h-16 sm:w-20 sm:h-20 rounded-lg overflow-hidden border border-border-ink shrink-0">
                      <Image
                        src="/editorial/hero-chilli-paneer.jpg"
                        alt="Guntur Chilli Paneer"
                        fill
                        sizes="80px"
                        preload
                        className="object-cover"
                      />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-semibold text-[15px] leading-5 truncate">
                            Guntur Chilli Paneer
                          </p>
                          <p className="text-[12px] text-on-surface-variant truncate mt-0.5">
                            Bengaluru · 24 min · Spicy
                          </p>
                        </div>
                        <span className="font-mono font-medium text-[14px] tabular-nums shrink-0">
                          ₹285
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2 mt-2.5">
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary text-[11px] font-bold">
                          <ShieldCheck className="w-3 h-3" />
                          Safe for you
                        </span>
                        <Link
                          href="/genie"
                          className="inline-flex items-center px-3 py-1 rounded-full bg-primary text-on-primary border border-border-ink text-[12px] font-semibold hover:opacity-95"
                        >
                          + Add
                        </Link>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Showcase dishes strip */}
        <section className="max-w-6xl mx-auto px-5 pb-12">
          <div className="flex flex-wrap items-end justify-between gap-3 mb-5">
            <div>
              <h2 className="font-headline font-semibold text-[26px] leading-8">
                Fresh from kitchens near you
              </h2>
              <p className="text-[14px] text-on-surface-variant mt-1">
                Every dish checked against your diet lock and blocked allergens.
              </p>
            </div>
            <Link
              href="/browse"
              className="inline-flex items-center gap-1 text-[14px] font-semibold text-primary hover:underline"
            >
              Browse all restaurants &amp; dishes
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>

          <div className="grid md:grid-cols-3 gap-5">
            {SHOWCASE_DISHES.map((dish) => (
              <div
                key={dish.name}
                className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card overflow-hidden flex flex-col"
              >
                <div className="relative aspect-[16/10] w-full border-b border-outline-variant">
                  <Image
                    src={dish.image}
                    alt={dish.name}
                    fill
                    sizes="(max-width: 768px) 100vw, 33vw"
                    className="object-cover"
                  />
                </div>
                <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="font-headline font-semibold text-[18px] leading-6">
                        {dish.name}
                      </h3>
                      <p className="text-[12px] text-on-surface-variant mt-0.5">
                        {dish.restaurant} · {dish.eta}
                      </p>
                    </div>
                    <span className="font-mono font-medium text-[15px] tabular-nums">
                      {dish.price}
                    </span>
                  </div>
                  <div className="flex items-center justify-between pt-1">
                    <span className="px-2.5 py-0.5 rounded-full bg-secondary-container text-on-secondary-container border border-secondary/60 text-[11px] font-bold">
                      {dish.badge}
                    </span>
                    <Link
                      href="/browse"
                      className="text-[13px] font-semibold text-primary hover:underline inline-flex items-center gap-1"
                    >
                      View menu
                      <ArrowRight className="w-3.5 h-3.5" />
                    </Link>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* How it works */}
        <section id="how-it-works" className="max-w-6xl mx-auto px-5 py-8">
          <div className="grid md:grid-cols-3 gap-5">
            {STEPS.map(({ icon: Icon, tileClass, title, body }) => (
              <div
                key={title}
                className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 flex items-start gap-3.5"
              >
                <span
                  className={`w-10 h-10 rounded-full border border-border-ink flex items-center justify-center shrink-0 ${tileClass}`}
                >
                  <Icon className="w-5 h-5" strokeWidth={2} />
                </span>
                <div>
                  <h3 className="font-semibold text-[16px] leading-6">{title}</h3>
                  <p className="text-[13px] leading-5 text-on-surface-variant mt-1">{body}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Guardrails */}
        <section id="guardrails" className="max-w-6xl mx-auto px-5 py-10">
          <div className="max-w-xl mb-6">
            <h2 className="font-headline font-semibold text-[28px] sm:text-[32px] leading-tight">
              Guardrails enforced in code, not just prompts
            </h2>
            <p className="text-[14px] leading-6 text-on-surface-variant mt-2">
              Even if a restaurant menu is ambiguous or a prompt tries to trick
              the model, Twiggy&apos;s deterministic service layer never bends.
            </p>
          </div>

          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {GUARDRAIL_CARDS.map(({ icon: Icon, tileClass, title, body }) => (
              <article
                key={title}
                className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card p-5 space-y-3"
              >
                <span
                  className={`w-10 h-10 rounded-xl border flex items-center justify-center ${tileClass}`}
                >
                  <Icon className="w-5 h-5" strokeWidth={2.1} />
                </span>
                <h3 className="font-semibold text-[16px] leading-6">{title}</h3>
                <p className="text-[13px] leading-5 text-on-surface-variant">{body}</p>
              </article>
            ))}
          </div>
        </section>

        {/* MCP Banner */}
        <section id="assistants" className="max-w-6xl mx-auto px-5 py-6">
          <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-border-ink paper-card px-6 py-5 flex flex-col md:flex-row md:items-center md:justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="font-headline font-semibold text-[22px] leading-7">
                  Works with any AI assistant
                </h2>
                <span className="font-mono text-[11px] font-bold px-2 py-0.5 rounded bg-primary text-on-primary border border-border-ink">
                  MCP
                </span>
              </div>
              <p className="text-[13px] text-on-surface-variant">
                One-click Model Context Protocol setup with 8 audited ordering tools over Streamable HTTP.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {["Claude", "Cursor", "ChatGPT", "Inspector"].map((tool) => (
                <Link
                  key={tool}
                  href="/connect"
                  className="px-4 py-1.5 rounded-full bg-surface-low border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-container transition-colors"
                >
                  {tool}
                </Link>
              ))}
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-outline-variant bg-surface mt-8">
        <div className="max-w-6xl mx-auto px-5 py-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div>
            <p className="font-headline font-semibold text-[18px]">Twiggy</p>
            <p className="text-[12px] text-on-surface-variant flex items-center gap-1.5 mt-0.5">
              <Ban className="w-3.5 h-3.5 text-secondary" />
              Safe conversational food ordering across India.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {SUPPORTED_CITIES.map((city) => (
              <span
                key={city.name}
                className="px-3 py-1 rounded-full bg-surface-lowest border border-outline-variant text-[12px] font-medium text-on-surface-variant"
              >
                {city.label}
              </span>
            ))}
          </div>
        </div>
      </footer>
    </div>
  );
}
