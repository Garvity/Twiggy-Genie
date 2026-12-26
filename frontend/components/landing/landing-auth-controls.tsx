"use client";

import { Suspense } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, LogOut } from "lucide-react";
import { ProfileMenu } from "@/components/layout/profile-menu";
import { useAuth } from "@/components/providers/auth-provider";

export function LandingHeaderActions() {
  const router = useRouter();
  const { isAuthenticated, isLoading, token, logout } = useAuth();

  const handleLogout = async () => {
    await logout();
    router.refresh();
  };

  if (isLoading && token) {
    return (
      <div
        aria-hidden="true"
        className="w-20 h-9 rounded-full bg-surface-container border border-outline-variant animate-pulse shrink-0"
      />
    );
  }

  if (isAuthenticated) {
    return (
      <>
        <Suspense fallback={null}>
          <ProfileMenu />
        </Suspense>
        <button
          type="button"
          onClick={handleLogout}
          title="Sign out"
          aria-label="Sign out"
          className="inline-flex w-8 h-8 sm:w-9 sm:h-9 rounded-full bg-surface-lowest border border-border-ink paper-card-sm items-center justify-center text-on-surface hover:bg-surface-low transition-colors cursor-pointer shrink-0"
        >
          <LogOut className="w-4 h-4" strokeWidth={2.1} />
        </button>
      </>
    );
  }

  return (
    <>
      <Link
        href="/connect"
        className="hidden sm:inline-flex items-center px-4 py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low transition-colors"
      >
        Connect assistant
      </Link>
      <Link
        href="/auth"
        className="inline-flex items-center px-4 py-2 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[13px] font-semibold hover:bg-surface-low transition-colors"
      >
        Login
      </Link>
      <Link
        href="/genie"
        className="inline-flex items-center px-4 py-2 rounded-full bg-primary text-on-primary border border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95 transition-opacity"
      >
        Try Genie
      </Link>
    </>
  );
}

export function LandingHeroActions() {
  const { isAuthenticated, isLoading, token } = useAuth();

  if (isLoading && token) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <div
          aria-hidden="true"
          className="w-36 h-12 rounded-full bg-surface-container border border-outline-variant animate-pulse"
        />
        <div
          aria-hidden="true"
          className="w-44 h-12 rounded-full bg-surface-container border border-outline-variant animate-pulse"
        />
      </div>
    );
  }

  if (isAuthenticated) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <Link
          href="/genie"
          className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold"
        >
          Open Genie
          <ArrowRight className="w-4 h-4" />
        </Link>
        <Link
          href="/browse"
          className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-surface-lowest text-on-surface border-[1.5px] border-border-ink paper-card-sm hover:bg-surface-low text-[14px] font-semibold transition-colors"
        >
          Browse restaurants
        </Link>
      </div>
    );
  }

  return (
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
  );
}
