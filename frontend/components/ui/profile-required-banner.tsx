import Link from "next/link";
import { ArrowRight, MapPin } from "lucide-react";

interface ProfileRequiredBannerProps {
  missingFields?: string[];
  className?: string;
}

const FIELD_LABELS: Record<string, string> = {
  name: "full name",
  city: "city",
  address: "delivery address",
  diet: "dietary preference",
};

export function ProfileRequiredBanner({
  missingFields = [],
  className = "",
}: ProfileRequiredBannerProps) {
  const readable =
    missingFields.length > 0
      ? missingFields.map((f) => FIELD_LABELS[f] ?? f).join(", ")
      : "delivery address and required details";

  return (
    <div
      className={`rounded-3xl bg-tertiary-container text-on-tertiary-container border-2 border-border-ink paper-card p-6 sm:p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4 ${className}`}
    >
      <div className="flex items-start gap-3.5">
        <span className="w-10 h-10 rounded-xl bg-surface-lowest border border-border-ink flex items-center justify-center shrink-0">
          <MapPin className="w-5 h-5 text-primary" />
        </span>
        <div className="space-y-1">
          <h2 className="font-headline font-bold text-[22px] leading-7">
            Complete your profile to continue
          </h2>
          <p className="text-[14px] leading-5 opacity-90">
            Add your <strong>{readable}</strong> before browsing nearby restaurant
            recommendations, adding dishes, or placing an order.
          </p>
        </div>
      </div>
      <Link
        href="/profile"
        className="inline-flex items-center justify-center gap-1.5 px-5 py-2.5 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card-sm text-[14px] font-semibold shrink-0 hover:opacity-95"
      >
        Complete profile
        <ArrowRight className="w-4 h-4" />
      </Link>
    </div>
  );
}
