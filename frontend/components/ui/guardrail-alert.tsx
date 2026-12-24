import { AlertTriangle, ShieldAlert, X } from "lucide-react";
import { getErrorTitle } from "@/lib/errors";
import { cn } from "@/lib/utils";

interface GuardrailAlertProps {
  code?: string;
  title?: string;
  message: string;
  tone?: "error" | "warn" | "info";
  onDismiss?: () => void;
  action?: React.ReactNode;
  className?: string;
}

export function GuardrailAlert({
  code,
  title,
  message,
  tone = "error",
  onDismiss,
  action,
  className,
}: GuardrailAlertProps) {
  const heading = title ?? (code ? getErrorTitle(code) : "Notice");

  const palette =
    tone === "warn"
      ? "bg-tertiary-container text-on-tertiary-container border-border-ink"
      : tone === "info"
        ? "bg-surface-low text-on-surface border-border-ink"
        : "bg-error-container text-on-error-container border-error";

  const Icon = tone === "warn" ? AlertTriangle : ShieldAlert;

  return (
    <div
      role="alert"
      className={cn(
        "rounded-2xl border-[1.5px] p-3.5 paper-card-sm flex items-start justify-between gap-3",
        palette,
        className,
      )}
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <Icon className="w-4 h-4 mt-0.5 shrink-0" strokeWidth={2.2} aria-hidden="true" />
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-[14px] font-bold leading-5">{heading}</p>
            {code && (
              <span className="font-mono text-[11px] font-medium px-1.5 py-0.5 rounded bg-surface-lowest/75 border border-current/25">
                {code}
              </span>
            )}
          </div>
          <p className="text-[13px] leading-5 opacity-95 break-words">{message}</p>
          {action && <div className="pt-1.5">{action}</div>}
        </div>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss alert"
          className="p-1 rounded-full hover:bg-black/10 transition-colors shrink-0 cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>
      )}
    </div>
  );
}
