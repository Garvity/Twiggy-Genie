"use client";

import { Suspense, useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  MailCheck,
  RefreshCw,
} from "lucide-react";
import { useAuth } from "@/components/providers/auth-provider";
import { BrandMark } from "@/components/ui/brand-mark";
import { GuardrailAlert } from "@/components/ui/guardrail-alert";
import { PasswordRequirements } from "@/components/ui/password-requirements";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { isApiError } from "@/lib/errors";
import { getFirebaseAuth } from "@/lib/firebase";
import { PASSWORD_MAX_LENGTH, validateNewPassword } from "@/lib/password";
import { cn } from "@/lib/utils";

type AuthView = "signup" | "login" | "forgot" | "verify";

const RESEND_COOLDOWN_SECONDS = 60;

function friendlyAuthError(err: unknown): string {
  if (isApiError(err)) return err.message;
  if (err && typeof err === "object" && "code" in err) {
    const code = String((err as { code: unknown }).code);
    switch (code) {
      case "auth/invalid-credential":
      case "auth/wrong-password":
        return "Incorrect email or password.";
      case "auth/invalid-email":
        return "Please enter a valid email address.";
      case "auth/email-already-in-use":
        return "An account already exists for this email. Try logging in instead.";
      case "auth/weak-password":
      case "auth/password-does-not-meet-requirements":
        return "Password must be 8–64 characters with at least 1 uppercase letter, 1 lowercase letter, 1 number, and 1 special character.";
      case "auth/popup-closed-by-user":
        return "Google sign-in popup was closed before completing.";
      case "auth/popup-blocked":
        return "Google sign-in popup was blocked by your browser. Please allow popups for this site.";
      case "auth/user-not-found":
        return "No account found with that email.";
      case "auth/too-many-requests":
        return "Too many attempts right now. Please wait a minute and try again.";
      case "auth/unauthorized-domain":
        return "This domain is not authorized in Firebase Console → Authentication → Settings → Authorized domains.";
      case "auth/operation-not-allowed":
        return "This sign-in method is disabled in Firebase Console → Authentication → Sign-in method.";
      case "auth/network-request-failed":
        return "Network error reaching Firebase. Check your connection and try again.";
      case "auth/invalid-api-key":
        return "Firebase API key is invalid. Check NEXT_PUBLIC_FIREBASE_API_KEY in frontend/.env.";
      default:
        break;
    }
  }
  return err instanceof Error ? err.message : "Authentication failed. Please try again.";
}

function getSafeNextPath(raw: string | null): string | null {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//")) return null;
  return raw;
}

function AuthPageInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const safeNext = getSafeNextPath(searchParams.get("next"));
  const {
    loginWithEmail,
    signupWithEmail,
    loginWithGoogle,
    checkEmailVerification,
    resendVerificationEmail,
    cancelPendingVerification,
    resetPassword,
    pendingVerificationEmail,
    firebaseConfigured,
  } = useAuth();

  const [view, setView] = useState<AuthView>("signup");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [checkingVerify, setCheckingVerify] = useState(false);
  const [resending, setResending] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const effectiveView: AuthView = pendingVerificationEmail ? "verify" : view;

  useEffect(() => {
    if (!firebaseConfigured) return;
    try {
      getFirebaseAuth();
    } catch {
      // Initialization errors surface via the existing alert banner when the user attempts sign-in.
    }
  }, [firebaseConfigured]);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const id = window.setInterval(() => {
      setResendCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(id);
  }, [resendCooldown]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (effectiveView === "signup") {
      const passwordError = validateNewPassword(password);
      if (passwordError) {
        setError(passwordError);
        return;
      }
    }
    setSubmitting(true);
    try {
      const res =
        effectiveView === "signup"
          ? await signupWithEmail(name, email, password)
          : await loginWithEmail(email, password);

      if (res.status === "needs_verification") {
        setView("verify");
        setResendCooldown(effectiveView === "signup" ? RESEND_COOLDOWN_SECONDS : 0);
        setNotice(
          effectiveView === "signup"
            ? `We sent a verification link to ${res.email}. Open it in your inbox, then click "I've verified my email".`
            : `Your email (${res.email}) isn't verified yet. Click the link from your inbox or resend a fresh verification email.`,
        );
        return;
      }

      router.push(res.tokenResponse.is_new_user ? "/onboarding" : safeNext ?? "/genie");
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleGoogle = async () => {
    setError(null);
    setNotice(null);
    setGoogleBusy(true);
    try {
      const res = await loginWithGoogle();
      router.push(res.is_new_user ? "/onboarding" : safeNext ?? "/genie");
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      setGoogleBusy(false);
    }
  };

  const handleCheckVerification = async () => {
    setError(null);
    setNotice(null);
    setCheckingVerify(true);
    try {
      const res = await checkEmailVerification();
      if (!res.verified) {
        setError(
          "Your email is still showing as unverified. Click the verification link in your inbox (check Spam/Promotions too), then try again.",
        );
        return;
      }
      router.push(res.tokenResponse.is_new_user ? "/onboarding" : safeNext ?? "/genie");
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      setCheckingVerify(false);
    }
  };

  const handleResendVerification = async () => {
    setError(null);
    setNotice(null);
    setResending(true);
    try {
      await resendVerificationEmail();
      setResendCooldown(RESEND_COOLDOWN_SECONDS);
      setNotice(
        `A fresh verification link was sent to ${pendingVerificationEmail ?? email.trim()}. Check your inbox and spam folder.`,
      );
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      setResending(false);
    }
  };

  const handleCancelVerification = async () => {
    setError(null);
    setNotice(null);
    await cancelPendingVerification();
    setView("login");
  };

  const handleForgotSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (!email.trim()) {
      setError("Enter your email address so we can send a password reset link.");
      return;
    }
    setSubmitting(true);
    try {
      await resetPassword(email);
      setNotice(
        `If an account exists for ${email.trim()}, a password reset link has been sent. Check your inbox and spam folder.`,
      );
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen grid lg:grid-cols-2 bg-surface text-on-surface">
      {/* Left auth form column */}
      <div className="flex flex-col px-6 py-6 sm:px-10 lg:px-14">
        <div className="flex items-center justify-between gap-4">
          <BrandMark href="/" />
          <ThemeToggle />
        </div>

        <div className="mt-5">
          {effectiveView === "verify" ? (
            <button
              type="button"
              onClick={handleCancelVerification}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] font-semibold hover:bg-surface-low cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back to log in
            </button>
          ) : effectiveView === "forgot" ? (
            <button
              type="button"
              onClick={() => {
                setError(null);
                setNotice(null);
                setView("login");
              }}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] font-semibold hover:bg-surface-low cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back to log in
            </button>
          ) : (
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-surface-lowest border border-border-ink paper-card-sm text-[12px] font-semibold hover:bg-surface-low"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back to homepage
            </Link>
          )}
        </div>

        <div className="flex-1 flex flex-col justify-center max-w-md w-full mx-auto py-10 space-y-6">
          {!firebaseConfigured && (
            <GuardrailAlert
              tone="warn"
              code="AUTH_NOT_CONFIGURED"
              title="Firebase config missing or malformed"
              message="Check NEXT_PUBLIC_FIREBASE_* values in frontend/.env (no quotes or trailing commas) and restart the server."
            />
          )}

          {effectiveView === "verify" ? (
            <div className="space-y-5">
              <div className="w-12 h-12 rounded-xl bg-secondary-container text-secondary border border-secondary paper-card-sm flex items-center justify-center">
                <MailCheck className="w-6 h-6" strokeWidth={2.1} />
              </div>

              <div className="space-y-1.5">
                <h1 className="font-headline font-bold text-[34px] leading-10">
                  Verify your email
                </h1>
                <p className="text-[14px] leading-6 text-on-surface-variant">
                  Firebase sent a verification link to{" "}
                  <strong className="text-on-surface">
                    {pendingVerificationEmail ?? email}
                  </strong>
                  . Open the link from your inbox to prove this email belongs to you, then
                  continue below.
                </p>
              </div>

              <div className="rounded-xl bg-surface-low border border-outline-variant p-3.5 text-[12px] leading-5 text-on-surface-variant">
                <strong className="text-on-surface">Heads up:</strong> Firebase Auth
                verifies email ownership via a one-time link (not a 6-digit numeric OTP).
                Check your Spam or Promotions folder if it takes a moment to arrive.
              </div>

              {error && (
                <GuardrailAlert
                  tone="error"
                  title="Not verified yet"
                  message={error}
                  onDismiss={() => setError(null)}
                />
              )}

              {notice && (
                <GuardrailAlert
                  tone="info"
                  title="Verification email sent"
                  message={notice}
                  onDismiss={() => setNotice(null)}
                />
              )}

              <div className="space-y-3">
                <button
                  type="button"
                  disabled={checkingVerify}
                  onClick={handleCheckVerification}
                  className="w-full inline-flex items-center justify-center gap-2 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold disabled:opacity-60 cursor-pointer"
                >
                  {checkingVerify ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Checking verification status...
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="w-4 h-4" />
                      I&apos;ve verified my email
                    </>
                  )}
                </button>

                <button
                  type="button"
                  disabled={resending || resendCooldown > 0}
                  onClick={handleResendVerification}
                  className="w-full inline-flex items-center justify-center gap-2 py-2.5 rounded-full bg-surface-lowest text-on-surface border-[1.5px] border-border-ink paper-card-sm hover:bg-surface-low text-[13px] font-semibold disabled:opacity-60 cursor-pointer"
                >
                  {resending ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <RefreshCw className="w-4 h-4" />
                  )}
                  {resendCooldown > 0
                    ? `Resend email in ${resendCooldown}s`
                    : "Resend verification email"}
                </button>

                <button
                  type="button"
                  onClick={handleCancelVerification}
                  className="w-full text-center text-[12px] font-semibold text-on-surface-variant hover:text-on-surface py-1 cursor-pointer"
                >
                  Use a different email address
                </button>
              </div>
            </div>
          ) : effectiveView === "forgot" ? (
            <div className="space-y-5">
              <div className="w-12 h-12 rounded-xl bg-tertiary-container text-on-tertiary-container border border-border-ink paper-card-sm flex items-center justify-center">
                <KeyRound className="w-6 h-6" strokeWidth={2.1} />
              </div>

              <div className="space-y-1.5">
                <h1 className="font-headline font-bold text-[34px] leading-10">
                  Reset your password
                </h1>
                <p className="text-[14px] leading-6 text-on-surface-variant">
                  Enter the email linked to your Twiggy account and Firebase will email
                  you a link to choose a new password.
                </p>
              </div>

              {error && (
                <GuardrailAlert
                  tone="error"
                  title="Could not send reset email"
                  message={error}
                  onDismiss={() => setError(null)}
                />
              )}

              {notice && (
                <GuardrailAlert
                  tone="info"
                  title="Check your inbox"
                  message={notice}
                  onDismiss={() => setNotice(null)}
                />
              )}

              <form onSubmit={handleForgotSubmit} className="space-y-4">
                <div className="rounded-lg bg-surface-low border border-outline-variant p-3 text-[12px] leading-5 text-on-surface-variant">
                  When you set your new password from the reset link, use{" "}
                  <strong className="text-on-surface">8–64 characters</strong> with at
                  least <strong className="text-on-surface">1 uppercase letter</strong>,{" "}
                  <strong className="text-on-surface">1 lowercase letter</strong>,{" "}
                  <strong className="text-on-surface">1 number</strong>, and{" "}
                  <strong className="text-on-surface">1 special character</strong>.
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="forgot-email" className="text-[13px] font-semibold block">
                    Email address
                  </label>
                  <input
                    id="forgot-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full px-3.5 py-2.5 rounded-lg bg-surface-lowest border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full inline-flex items-center justify-center gap-2 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold disabled:opacity-60 cursor-pointer"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Sending reset link...
                    </>
                  ) : (
                    <>
                      Send reset link
                      <ArrowRight className="w-4 h-4" />
                    </>
                  )}
                </button>
              </form>
            </div>
          ) : (
            <>
              <div className="space-y-1.5">
                <h1 className="font-headline font-bold text-[34px] leading-10">
                  {effectiveView === "signup" ? "Welcome to your table" : "Welcome back"}
                </h1>
                <p className="text-[14px] leading-5 text-on-surface-variant">
                  {effectiveView === "signup"
                    ? "Save your dietary rules once and order safely across Genie, Claude, and Cursor."
                    : "Log in to access your saved diet lock, cart, and order history."}
                </p>
              </div>

              {/* Pill mode switcher */}
              <div
                role="tablist"
                aria-label="Authentication mode"
                className="grid grid-cols-2 p-1 rounded-full bg-surface-low border border-outline-variant"
              >
                {(["signup", "login"] as const).map((tab) => {
                  const active = effectiveView === tab;
                  return (
                    <button
                      key={tab}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => {
                        setView(tab);
                        setError(null);
                        setNotice(null);
                      }}
                      className={cn(
                        "py-2 rounded-full text-[13px] font-semibold transition-all cursor-pointer",
                        active
                          ? "bg-surface-lowest text-on-surface border-[1.5px] border-border-ink paper-card-sm"
                          : "text-on-surface-variant hover:text-on-surface",
                      )}
                    >
                      {tab === "signup" ? "Sign up" : "Log in"}
                    </button>
                  );
                })}
              </div>

              {error && (
                <GuardrailAlert
                  tone="error"
                  title="Sign-in failed"
                  message={error}
                  onDismiss={() => setError(null)}
                />
              )}

              {notice && (
                <GuardrailAlert
                  tone="info"
                  title="Check your inbox"
                  message={notice}
                  onDismiss={() => setNotice(null)}
                />
              )}

              <form onSubmit={handleSubmit} className="space-y-4">
                {effectiveView === "signup" && (
                  <div className="space-y-1.5">
                    <label htmlFor="auth-name" className="text-[13px] font-semibold block">
                      Full name
                    </label>
                    <input
                      id="auth-name"
                      type="text"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Ananya Rao"
                      className="w-full px-3.5 py-2.5 rounded-lg bg-surface-lowest border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
                    />
                  </div>
                )}

                <div className="space-y-1.5">
                  <label htmlFor="auth-email" className="text-[13px] font-semibold block">
                    Email address
                  </label>
                  <input
                    id="auth-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full px-3.5 py-2.5 rounded-lg bg-surface-lowest border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
                  />
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor="auth-password" className="text-[13px] font-semibold">
                      Password
                    </label>
                    {effectiveView === "login" && (
                      <button
                        type="button"
                        onClick={() => {
                          setError(null);
                          setNotice(null);
                          setView("forgot");
                        }}
                        className="text-[12px] font-semibold text-primary hover:underline cursor-pointer"
                      >
                        Forgot password?
                      </button>
                    )}
                  </div>
                  <div className="relative">
                    <input
                      id="auth-password"
                      type={showPassword ? "text" : "password"}
                      required
                      maxLength={effectiveView === "signup" ? PASSWORD_MAX_LENGTH : undefined}
                      autoComplete={
                        effectiveView === "signup" ? "new-password" : "current-password"
                      }
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder={
                        effectiveView === "signup"
                          ? "8–64 chars (e.g. Twiggy@2026)"
                          : "Enter your password"
                      }
                      className="w-full px-3.5 py-2.5 pr-11 rounded-lg bg-surface-lowest border-[1.5px] border-border-ink text-[14px] focus:outline-none focus:ring-2 focus:ring-primary/40"
                    />
                    <button
                      type="button"
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      onClick={() => setShowPassword((prev) => !prev)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-on-surface-variant hover:text-on-surface cursor-pointer"
                    >
                      {showPassword ? (
                        <EyeOff className="w-4 h-4" />
                      ) : (
                        <Eye className="w-4 h-4" />
                      )}
                    </button>
                  </div>
                  {effectiveView === "signup" && (
                    <PasswordRequirements password={password} />
                  )}
                </div>

                <button
                  type="submit"
                  disabled={submitting || googleBusy}
                  className="w-full inline-flex items-center justify-center gap-2 py-3 rounded-full bg-primary text-on-primary border-2 border-border-ink paper-card paper-card-press text-[14px] font-semibold disabled:opacity-60 cursor-pointer"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      {effectiveView === "signup"
                        ? "Creating account & sending email..."
                        : "Signing in..."}
                    </>
                  ) : (
                    <>
                      {effectiveView === "signup" ? "Create account" : "Log in to Genie"}
                      <ArrowRight className="w-4 h-4" />
                    </>
                  )}
                </button>
              </form>

              <div className="relative flex items-center gap-3">
                <span className="h-px flex-1 bg-outline-variant" />
                <span className="text-[11px] font-bold tracking-wider uppercase text-on-surface-variant">
                  OR
                </span>
                <span className="h-px flex-1 bg-outline-variant" />
              </div>

              <button
                type="button"
                onClick={handleGoogle}
                disabled={submitting || googleBusy}
                className="w-full inline-flex items-center justify-center gap-2.5 py-2.5 rounded-full bg-surface-lowest text-on-surface border-[1.5px] border-border-ink paper-card-sm hover:bg-surface-low text-[14px] font-semibold disabled:opacity-60 cursor-pointer"
              >
                {googleBusy ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <svg viewBox="0 0 24 24" className="w-4 h-4" aria-hidden="true">
                    <path
                      fill="#4285F4"
                      d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                    />
                    <path
                      fill="#34A853"
                      d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                    />
                    <path
                      fill="#FBBC05"
                      d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z"
                    />
                    <path
                      fill="#EA4335"
                      d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                    />
                  </svg>
                )}
                {effectiveView === "signup"
                  ? "Sign up with Google"
                  : "Log in with Google"}
              </button>
            </>
          )}
        </div>
      </div>

      {/* Right editorial visual column */}
      <div className="hidden lg:block lg:sticky lg:top-0 lg:h-screen border-l border-border-ink overflow-hidden">
        <div className="relative h-full w-full">
          <Image
            src="/editorial/auth-paneer-biryani.jpg"
            alt="Freshly cooked Paneer Biryani in clay handi"
            fill
            sizes="50vw"
            preload
            className="object-cover"
          />
          <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/25 to-black/20" />
          <div className="absolute top-6 inset-x-6 flex items-center justify-between">
            <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-cream-paper/95 text-ink-black border border-ink-black text-[11px] font-bold tracking-wider uppercase">
              <span className="w-2 h-2 rounded-full bg-primary" />
              Twiggy · Genie AI
            </span>
            <span className="px-3 py-1 rounded-full bg-black/55 text-cream-paper border border-white/25 text-[12px] font-medium">
              6 Indian cities
            </span>
          </div>
          <div className="absolute bottom-10 inset-x-10 text-cream-paper space-y-3">
            <p className="inline-flex items-center gap-2 text-[12px] font-mono text-turmeric">
              Freshly filtered for your plate
            </p>
            <h2 className="font-headline font-bold text-[42px] leading-[46px] tracking-tight">
              Crave it in plain words. Ordered safe to your plate.
            </h2>
            <p className="text-[15px] leading-6 text-cream-paper/85 max-w-md">
              Say what you&apos;re hungry for — spicy, Jain, or peanut-free — and
              Genie builds a verified cart in seconds.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function AuthPage() {
  return (
    <Suspense fallback={null}>
      <AuthPageInner />
    </Suspense>
  );
}
