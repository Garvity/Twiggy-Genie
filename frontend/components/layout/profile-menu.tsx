"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Mail, Phone, UserRound } from "lucide-react";
import { useAuth } from "@/components/providers/auth-provider";
import { api } from "@/lib/api";
import { getFirebaseAuth, isFirebaseConfigured } from "@/lib/firebase";

function getFirebaseUserFallback(): {
  displayName: string | null;
  email: string | null;
  phoneNumber: string | null;
} {
  if (typeof window === "undefined" || !isFirebaseConfigured()) {
    return { displayName: null, email: null, phoneNumber: null };
  }
  try {
    const user = getFirebaseAuth().currentUser;
    return {
      displayName: user?.displayName ?? null,
      email: user?.email ?? null,
      phoneNumber: user?.phoneNumber ?? null,
    };
  } catch {
    return { displayName: null, email: null, phoneNumber: null };
  }
}

export function ProfileMenu() {
  const pathname = usePathname();
  const { profile, token, isAuthenticated } = useAuth();
  const [openPath, setOpenPath] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  // Derived open state automatically closes on any route navigation without setState-in-effect.
  const isOpen = openPath === pathname;

  const addressesQuery = useQuery({
    queryKey: ["addresses", token],
    queryFn: () => api.listAddresses(),
    enabled: Boolean(token && isAuthenticated),
    staleTime: 60 * 1000,
    retry: false,
  });

  useEffect(() => {
    if (!isOpen) return;

    const handlePointerDown = (event: PointerEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpenPath(null);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenPath(null);
      }
    };

    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);

  if (!isAuthenticated) return null;

  const fb = getFirebaseUserFallback();
  const fullName =
    (profile?.name && profile.name.trim()) ||
    (fb.displayName && fb.displayName.trim()) ||
    "Twiggy User";
  const email =
    (profile?.email && profile.email.trim()) ||
    (fb.email && fb.email.trim()) ||
    "None";

  const addresses = addressesQuery.data ?? [];
  const defaultAddress = addresses.find((a) => a.is_default) ?? addresses[0];
  const phone =
    (defaultAddress?.phone && defaultAddress.phone.trim()) ||
    (fb.phoneNumber && fb.phoneNumber.trim()) ||
    "None";

  const initialSource =
    (profile?.name && profile.name.trim()) ||
    (fb.displayName && fb.displayName.trim()) ||
    (profile?.email && profile.email.trim()) ||
    (fb.email && fb.email.trim()) ||
    "U";
  const initial = initialSource.charAt(0).toUpperCase();

  return (
    <div ref={containerRef} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpenPath((prev) => (prev === pathname ? null : pathname))}
        aria-expanded={isOpen}
        aria-haspopup="dialog"
        aria-label={`Open profile menu for ${fullName}`}
        title={fullName}
        className="w-8 h-8 sm:w-9 sm:h-9 rounded-full bg-primary text-on-primary border-[1.5px] border-border-ink paper-card-sm inline-flex items-center justify-center font-headline font-bold text-[14px] sm:text-[15px] hover:opacity-95 transition-opacity cursor-pointer shrink-0"
      >
        {initial}
      </button>

      {isOpen && (
        <div
          role="dialog"
          aria-label="Account profile summary"
          className="absolute right-0 mt-2 w-72 max-w-[calc(100vw-1.5rem)] rounded-2xl bg-surface-lowest border-2 border-border-ink paper-card p-4 space-y-3.5 z-50"
        >
          <div className="flex items-center gap-3 pb-3 border-b border-outline-variant min-w-0">
            <span className="w-10 h-10 rounded-full bg-primary text-on-primary border border-border-ink flex items-center justify-center font-headline font-bold text-[17px] shrink-0">
              {initial}
            </span>
            <div className="min-w-0">
              <p className="text-[14px] font-semibold truncate">{fullName}</p>
              <p className="text-[11px] font-medium text-on-surface-variant">
                Twiggy account
              </p>
            </div>
          </div>

          <div className="space-y-2.5 text-[12px]">
            <div className="flex items-start gap-2.5 min-w-0">
              <UserRound className="w-3.5 h-3.5 text-primary mt-0.5 shrink-0" />
              <div className="min-w-0">
                <p className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                  Full name
                </p>
                <p className="font-semibold break-words">{fullName}</p>
              </div>
            </div>

            <div className="flex items-start gap-2.5 min-w-0">
              <Mail className="w-3.5 h-3.5 text-primary mt-0.5 shrink-0" />
              <div className="min-w-0">
                <p className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                  Email address
                </p>
                <p className="font-semibold break-all">{email}</p>
              </div>
            </div>

            <div className="flex items-start gap-2.5 min-w-0">
              <Phone className="w-3.5 h-3.5 text-primary mt-0.5 shrink-0" />
              <div className="min-w-0">
                <p className="text-[10px] font-bold uppercase tracking-wider text-on-surface-variant">
                  Phone number
                </p>
                <p className="font-semibold font-mono">{phone}</p>
              </div>
            </div>
          </div>

          <Link
            href="/profile"
            onClick={() => setOpenPath(null)}
            className="w-full inline-flex items-center justify-center gap-1.5 py-2 px-4 rounded-full bg-primary text-on-primary border border-border-ink paper-card-sm text-[13px] font-semibold hover:opacity-95"
          >
            View Complete Profile
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      )}
    </div>
  );
}
