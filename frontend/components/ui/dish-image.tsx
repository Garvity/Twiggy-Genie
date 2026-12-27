"use client";

import { useState } from "react";
import Image from "next/image";
import { Utensils } from "lucide-react";
import { sanitizeDishImageUrl } from "@/lib/chat-dishes";
import { cn } from "@/lib/utils";

interface DishImageProps {
  src?: string | null;
  alt: string;
  fallbackLabel?: string;
  className?: string;
  sizes?: string;
  preload?: boolean;
}

export function DishImage({
  src,
  alt,
  fallbackLabel,
  className,
  sizes = "(max-width: 768px) 100vw, 33vw",
  preload = false,
}: DishImageProps) {
  const validSrc = sanitizeDishImageUrl(src);
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const failed = Boolean(validSrc && failedSrc === validSrc);

  if (!validSrc || failed) {
    return (
      <div
        className={cn(
          "relative w-full h-full dot-grid-bg bg-surface-low flex flex-col items-center justify-center gap-1.5 text-on-surface-variant",
          className,
        )}
      >
        <span className="w-10 h-10 rounded-full bg-surface-lowest border border-border-ink paper-card-sm flex items-center justify-center">
          <Utensils className="w-4 h-4 text-primary" strokeWidth={2} />
        </span>
        {fallbackLabel && (
          <span className="text-[11px] font-medium tracking-wide text-on-surface-variant px-2 text-center line-clamp-1">
            {fallbackLabel}
          </span>
        )}
      </div>
    );
  }

  return (
    <Image
      src={validSrc}
      alt={alt}
      fill
      sizes={sizes}
      preload={preload}
      onError={() => setFailedSrc(validSrc)}
      className={cn("object-cover", className)}
    />
  );
}
