"use client";

import { Suspense } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  LogOut,
  Plug,
  ReceiptText,
  ShoppingBag,
  Sparkles,
  UserRound,
  UtensilsCrossed,
} from "lucide-react";
import { useAuth } from "@/components/providers/auth-provider";
import { useCart } from "@/components/hooks/use-cart";
import { BrandMark } from "@/components/ui/brand-mark";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { formatPaise } from "@/lib/money";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/genie", label: "Genie", icon: Sparkles },
  { href: "/browse", label: "Browse", icon: UtensilsCrossed },
  { href: "/orders", label: "Orders", icon: ReceiptText },
  { href: "/profile", label: "Profile", icon: UserRound },
] as const;

function matchesPath(pathname: string, href: string) {
  return (
    pathname === href ||
    pathname.startsWith(`${href}/`) ||
    (href === "/browse" && pathname.startsWith("/restaurants/"))
  );
}

function DesktopNavLinks({ pathname }: { pathname: string }) {
  return (
    <nav aria-label="Primary navigation" className="hidden md:flex items-center gap-1">
      {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
        const active = matchesPath(pathname, href);
        return (
          <Link
            key={href}
            href={href}
            className={cn(
              "inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-[14px] font-semibold transition-colors",
              active
                ? "bg-primary-container text-on-primary-container border border-border-ink paper-card-sm"
                : "text-on-surface-variant hover:text-on-surface hover:bg-surface-container",
            )}
          >
            <Icon className="w-4 h-4" strokeWidth={2.1} />
            {label}
          </Link>
        );
      })}
      <Link
        href="/connect"
        className={cn(
          "inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[13px] font-semibold transition-colors",
          matchesPath(pathname, "/connect")
            ? "bg-secondary-container text-on-secondary-container border border-border-ink paper-card-sm"
            : "text-on-surface-variant hover:text-on-surface hover:bg-surface-container",
        )}
      >
        <Plug className="w-3.5 h-3.5" strokeWidth={2.2} />
        MCP
      </Link>
    </nav>
  );
}

function ActiveDesktopNav() {
  const pathname = usePathname();
  return <DesktopNavLinks pathname={pathname} />;
}

function MobileNavLinks({ pathname }: { pathname: string }) {
  return (
    <nav
      aria-label="Mobile navigation"
      className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-border-ink bg-surface/98 backdrop-blur-sm"
    >
      <div className="grid grid-cols-4 h-16">
        {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
          const active = matchesPath(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                "flex flex-col items-center justify-center gap-0.5 text-[11px] font-semibold transition-colors",
                active ? "text-primary" : "text-on-surface-variant",
              )}
            >
              <Icon className="w-5 h-5" strokeWidth={active ? 2.4 : 1.9} />
              <span>{label}</span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}

function ActiveMobileNav() {
  const pathname = usePathname();
  return <MobileNavLinks pathname={pathname} />;
}

interface AppShellProps {
  children: React.ReactNode;
  fullWidth?: boolean;
  hideFooterPadding?: boolean;
}

export function AppShell({
  children,
  fullWidth = false,
  hideFooterPadding = false,
}: AppShellProps) {
  const router = useRouter();
  const { isAuthenticated, logout } = useAuth();
  const { data: cart } = useCart();

  const itemCount = cart?.item_count ?? 0;
  const cartTotal = cart?.total_paise ?? 0;

  const handleLogout = async () => {
    await logout();
    router.push("/");
  };

  return (
    <div className="min-h-screen flex flex-col bg-surface text-on-surface">
      <header className="sticky top-0 z-30 border-b border-outline-variant bg-surface/95 backdrop-blur-sm">
        <div
          className={cn(
            "mx-auto px-4 md:px-6 h-16 flex items-center justify-between gap-3",
            fullWidth ? "max-w-[1600px]" : "max-w-6xl",
          )}
        >
          <BrandMark href="/" />

          <Suspense fallback={<DesktopNavLinks pathname="" />}>
            <ActiveDesktopNav />
          </Suspense>

          <div className="flex items-center gap-2 shrink-0">
            <Link
              href="/cart"
              aria-label={`View cart, ${itemCount} items`}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low transition-colors"
            >
              <ShoppingBag className="w-4 h-4 text-primary" strokeWidth={2.2} />
              <span className="inline-flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded-full bg-primary text-on-primary text-[11px] font-bold font-mono tabular-nums">
                {itemCount}
              </span>
              {itemCount > 0 && (
                <span className="hidden sm:inline font-mono tabular-nums text-[12px]">
                  {formatPaise(cartTotal)}
                </span>
              )}
            </Link>

            <ThemeToggle />

            {isAuthenticated ? (
              <button
                type="button"
                onClick={handleLogout}
                title="Sign out"
                aria-label="Sign out"
                className="hidden sm:inline-flex w-9 h-9 rounded-full bg-surface-lowest border border-border-ink paper-card-sm items-center justify-center text-on-surface hover:bg-surface-low transition-colors cursor-pointer"
              >
                <LogOut className="w-4 h-4" strokeWidth={2.1} />
              </button>
            ) : (
              <Link
                href="/auth"
                className="hidden sm:inline-flex px-4 py-1.5 rounded-full bg-primary text-on-primary border border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95"
              >
                Sign in
              </Link>
            )}
          </div>
        </div>
      </header>

      <main className={cn("flex-1", !hideFooterPadding && "pb-20 md:pb-8")}>
        {children}
      </main>

      <Suspense fallback={<MobileNavLinks pathname="" />}>
        <ActiveMobileNav />
      </Suspense>
    </div>
  );
}
