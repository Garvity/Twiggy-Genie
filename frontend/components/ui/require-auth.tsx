"use client";

import Link from "next/link";
import { Lock, Plug, Sparkles } from "lucide-react";
import { useAuth } from "@/components/providers/auth-provider";

interface RequireAuthProps {
  children: React.ReactNode;
  title?: string;
  description?: string;
}

export function RequireAuth({
  children,
  title = "Sign in to continue",
  description = "Your diet lock, allergen blocks, cart, and order history are private to your account.",
}: RequireAuthProps) {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="max-w-4xl mx-auto px-4 py-16">
        <div className="rounded-2xl bg-surface-lowest border-[1.5px] border-outline-variant p-8 animate-pulse space-y-4">
          <div className="h-7 w-48 rounded bg-surface-container" />
          <div className="h-4 w-80 max-w-full rounded bg-surface-container" />
          <div className="h-24 w-full rounded-xl bg-surface-low" />
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="max-w-lg mx-auto px-4 py-16">
        <div className="rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-8 text-center space-y-5">
          <div className="w-12 h-12 mx-auto rounded-xl bg-primary-container text-primary border border-border-ink paper-card-sm flex items-center justify-center">
            <Lock className="w-6 h-6" strokeWidth={2.2} />
          </div>
          <div className="space-y-2">
            <h1 className="font-headline text-[28px] leading-9 font-semibold">{title}</h1>
            <p className="text-[14px] leading-6 text-on-surface-variant">{description}</p>
          </div>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-1">
            <Link
              href="/auth"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold"
            >
              <Sparkles className="w-4 h-4" />
              Sign in or create account
            </Link>
            <Link
              href="/connect"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full bg-surface-lowest text-on-surface border border-border-ink paper-card-sm hover:bg-surface-low text-[14px] font-semibold"
            >
              <Plug className="w-4 h-4" />
              Get MCP token
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
