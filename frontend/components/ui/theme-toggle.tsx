"use client";

import { Moon, Sun } from "lucide-react";
import { useTheme } from "@/components/providers/theme-provider";
import { cn } from "@/lib/utils";

export function ThemeToggle({ className }: { className?: string }) {
  const { theme, toggleTheme } = useTheme();
  const isDark = theme === "dark";

  return (
    <button
      type="button"
      role="switch"
      aria-checked={isDark}
      aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
      onClick={toggleTheme}
      className={cn(
        "inline-flex items-center gap-0.5 p-1 rounded-full bg-surface-lowest border border-border-ink paper-card-sm hover:bg-surface-low transition-colors shrink-0 cursor-pointer",
        className,
      )}
    >
      <span
        className={cn(
          "w-6 h-6 sm:w-7 sm:h-7 rounded-full inline-flex items-center justify-center transition-colors",
          !isDark ? "bg-primary text-on-primary" : "text-on-surface-variant",
        )}
        aria-hidden="true"
      >
        <Sun className="w-3.5 h-3.5 sm:w-4 sm:h-4" strokeWidth={2.2} />
      </span>
      <span
        className={cn(
          "w-6 h-6 sm:w-7 sm:h-7 rounded-full inline-flex items-center justify-center transition-colors",
          isDark ? "bg-primary text-on-primary" : "text-on-surface-variant",
        )}
        aria-hidden="true"
      >
        <Moon className="w-3.5 h-3.5 sm:w-4 sm:h-4" strokeWidth={2.2} />
      </span>
    </button>
  );
}
