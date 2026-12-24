import Link from "next/link";
import { cn } from "@/lib/utils";

interface BrandMarkProps {
  href?: string;
  size?: "sm" | "md";
  className?: string;
}

export function BrandMark({ href = "/", size = "md", className }: BrandMarkProps) {
  const iconBox = size === "sm" ? "w-8 h-8" : "w-9 h-9";
  const textClass = size === "sm" ? "text-[19px] leading-6" : "text-[22px] leading-7";

  const content = (
    <span className={cn("inline-flex items-center gap-2 shrink-0", className)}>
      <span
        className={cn(
          iconBox,
          "rounded-lg bg-primary text-on-primary border border-border-ink paper-card-sm flex items-center justify-center shrink-0",
        )}
      >
        <svg
          viewBox="0 0 24 24"
          className="w-5 h-5"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M5 12h14l-1.5 6.5a2 2 0 0 1-2 1.5h-7a2 2 0 0 1-2-1.5L5 12Z" />
          <path d="M8 12c0-2.5 1.8-4.5 4-4.5s4 2 4 4.5" />
          <path d="M12 4v3" />
        </svg>
      </span>
      <span className={cn("font-headline font-semibold tracking-tight text-on-surface", textClass)}>
        Twiggy
      </span>
    </span>
  );

  if (!href) return content;
  return (
    <Link href={href} className="inline-flex items-center focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary rounded-lg">
      {content}
    </Link>
  );
}
