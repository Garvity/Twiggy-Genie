"use client";

import { CheckCircle2, Circle } from "lucide-react";
import { evaluatePassword } from "@/lib/password";
import { cn } from "@/lib/utils";

interface PasswordRequirementsProps {
  password: string;
}

export function PasswordRequirements({ password }: PasswordRequirementsProps) {
  const { checks } = evaluatePassword(password);
  const started = password.length > 0;

  return (
    <ul
      aria-label="Password requirements"
      className="rounded-lg bg-surface-low border border-outline-variant px-3 py-2.5 space-y-1.5 text-[12px]"
    >
      {checks.map((rule) => (
        <li
          key={rule.id}
          className={cn(
            "flex items-center gap-2 transition-colors",
            rule.passed
              ? "text-secondary font-medium"
              : started
                ? "text-error"
                : "text-on-surface-variant",
          )}
        >
          {rule.passed ? (
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
          ) : (
            <Circle className="w-3.5 h-3.5 shrink-0" />
          )}
          <span>{rule.label}</span>
        </li>
      ))}
    </ul>
  );
}
