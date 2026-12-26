"use client";

import { Suspense, useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/components/providers/auth-provider";

interface RequireAuthProps {
  children: React.ReactNode;
  title?: string;
  description?: string;
}

function AuthFallback() {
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

function RequireAuthInner({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { isAuthenticated, isLoading } = useAuth();

  useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      const target =
        pathname && pathname.startsWith("/") && !pathname.startsWith("//")
          ? `/auth?next=${encodeURIComponent(pathname)}`
          : "/auth";
      router.replace(target);
    }
  }, [isAuthenticated, isLoading, pathname, router]);

  if (isLoading || !isAuthenticated) {
    return <AuthFallback />;
  }

  return <>{children}</>;
}

export function RequireAuth({ children }: RequireAuthProps) {
  return (
    <Suspense fallback={<AuthFallback />}>
      <RequireAuthInner>{children}</RequireAuthInner>
    </Suspense>
  );
}
