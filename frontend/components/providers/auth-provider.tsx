"use client";

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import {
  createUserWithEmailAndPassword,
  reload,
  sendEmailVerification,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut as firebaseSignOut,
  updateProfile as updateFirebaseProfile,
  type User as FirebaseUser,
} from "firebase/auth";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, getStoredToken, setStoredToken } from "@/lib/api";
import { isApiError } from "@/lib/errors";
import { validateNewPassword } from "@/lib/password";
import {
  createGoogleProvider,
  getAuthActionSettings,
  getFirebaseAuth,
  isFirebaseConfigured,
} from "@/lib/firebase";
import type { ProfileOut, TokenResponse } from "@/lib/types";

export type CredentialAuthResult =
  | { status: "authenticated"; tokenResponse: TokenResponse }
  | { status: "needs_verification"; email: string };

export type VerificationCheckResult =
  | { verified: true; tokenResponse: TokenResponse }
  | { verified: false };

interface AuthContextValue {
  token: string | null;
  profile: ProfileOut | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  firebaseConfigured: boolean;
  pendingVerificationEmail: string | null;
  loginWithEmail: (email: string, password: string) => Promise<CredentialAuthResult>;
  signupWithEmail: (
    name: string,
    email: string,
    password: string,
  ) => Promise<CredentialAuthResult>;
  loginWithGoogle: () => Promise<TokenResponse>;
  checkEmailVerification: () => Promise<VerificationCheckResult>;
  resendVerificationEmail: () => Promise<void>;
  cancelPendingVerification: () => Promise<void>;
  resetPassword: (email: string) => Promise<void>;
  setSessionToken: (token: string | null) => void;
  refreshProfile: () => Promise<void>;
  logout: () => Promise<void>;
}

const tokenListeners = new Set<() => void>();
const hydrationListeners = new Set<() => void>();

function emitTokenChange() {
  for (const listener of tokenListeners) listener();
}

function subscribeToken(listener: () => void) {
  tokenListeners.add(listener);
  const onStorage = () => listener();
  window.addEventListener("storage", onStorage);
  return () => {
    tokenListeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

function subscribeHydration(listener: () => void) {
  hydrationListeners.add(listener);
  return () => {
    hydrationListeners.delete(listener);
  };
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [pendingVerificationEmail, setPendingVerificationEmail] = useState<string | null>(
    null,
  );

  const hydrated = useSyncExternalStore(
    subscribeHydration,
    () => true,
    () => false,
  );
  const token = useSyncExternalStore(
    subscribeToken,
    getStoredToken,
    () => null,
  );

  const setSessionToken = useCallback(
    (nextToken: string | null) => {
      setStoredToken(nextToken);
      emitTokenChange();
      if (!nextToken) {
        queryClient.removeQueries({ queryKey: ["profile"] });
        queryClient.removeQueries({ queryKey: ["cart"] });
        queryClient.removeQueries({ queryKey: ["orders"] });
      }
    },
    [queryClient],
  );

  const profileQuery = useQuery({
    queryKey: ["profile", token],
    queryFn: async () => {
      try {
        return await api.getProfile(token);
      } catch (err) {
        if (isApiError(err) && err.status === 401) {
          setSessionToken(null);
        }
        throw err;
      }
    },
    enabled: hydrated && Boolean(token),
    retry: (failureCount, error) => {
      if (isApiError(error) && (error.status === 401 || error.status === 403)) {
        return false;
      }
      return failureCount < 1;
    },
  });

  const exchangeAndStore = useCallback(
    async (user: FirebaseUser): Promise<TokenResponse> => {
      const idToken = await user.getIdToken(true);
      const res = await api.exchangeFirebaseToken(idToken);
      setPendingVerificationEmail(null);
      setSessionToken(res.token);
      await queryClient.invalidateQueries({ queryKey: ["profile"] });
      await queryClient.invalidateQueries({ queryKey: ["cart"] });
      return res;
    },
    [queryClient, setSessionToken],
  );

  const loginWithEmail = useCallback(
    async (email: string, password: string): Promise<CredentialAuthResult> => {
      const auth = getFirebaseAuth();
      const cred = await signInWithEmailAndPassword(auth, email.trim(), password);
      await reload(cred.user);
      if (!cred.user.emailVerified) {
        setPendingVerificationEmail(cred.user.email ?? email.trim());
        return {
          status: "needs_verification",
          email: cred.user.email ?? email.trim(),
        };
      }
      const tokenResponse = await exchangeAndStore(cred.user);
      return { status: "authenticated", tokenResponse };
    },
    [exchangeAndStore],
  );

  const signupWithEmail = useCallback(
    async (
      name: string,
      email: string,
      password: string,
    ): Promise<CredentialAuthResult> => {
      const passwordError = validateNewPassword(password);
      if (passwordError) {
        throw new Error(passwordError);
      }
      const auth = getFirebaseAuth();
      const normalizedEmail = email.trim();
      const cred = await createUserWithEmailAndPassword(auth, normalizedEmail, password);
      const trimmedName = name.trim();
      if (trimmedName) {
        await updateFirebaseProfile(cred.user, { displayName: trimmedName }).catch(() => {
          // Non-fatal: user can also update their name during onboarding.
        });
      }
      setPendingVerificationEmail(cred.user.email ?? normalizedEmail);
      await sendEmailVerification(cred.user, getAuthActionSettings());
      return {
        status: "needs_verification",
        email: cred.user.email ?? normalizedEmail,
      };
    },
    [],
  );

  const checkEmailVerification = useCallback(async (): Promise<VerificationCheckResult> => {
    const auth = getFirebaseAuth();
    const user = auth.currentUser;
    if (!user) {
      throw new Error("No pending sign-in session found. Please log in again.");
    }
    await reload(user);
    if (!user.emailVerified) {
      return { verified: false };
    }
    const tokenResponse = await exchangeAndStore(user);
    if (user.displayName?.trim()) {
      await api.updateProfile({ name: user.displayName.trim() }).catch(() => {
        // Non-fatal: user can update name on onboarding.
      });
      await queryClient.invalidateQueries({ queryKey: ["profile"] });
    }
    return { verified: true, tokenResponse };
  }, [exchangeAndStore, queryClient]);

  const resendVerificationEmail = useCallback(async () => {
    const auth = getFirebaseAuth();
    const user = auth.currentUser;
    if (!user) {
      throw new Error("Please log in again before resending the verification email.");
    }
    await sendEmailVerification(user, getAuthActionSettings());
  }, []);

  const cancelPendingVerification = useCallback(async () => {
    setPendingVerificationEmail(null);
    if (isFirebaseConfigured()) {
      try {
        await firebaseSignOut(getFirebaseAuth());
      } catch {
        // Ignore sign-out errors.
      }
    }
  }, []);

  const loginWithGoogle = useCallback(async () => {
    const auth = getFirebaseAuth();
    const provider = createGoogleProvider();
    const cred = await signInWithPopup(auth, provider);
    return exchangeAndStore(cred.user);
  }, [exchangeAndStore]);

  const resetPassword = useCallback(async (email: string) => {
    const auth = getFirebaseAuth();
    await sendPasswordResetEmail(auth, email.trim(), getAuthActionSettings());
  }, []);

  const refreshProfile = useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: ["profile"] });
    // Mark downstream safety-filtered caches stale without blocking the active screen.
    void queryClient.invalidateQueries({ queryKey: ["restaurants"] });
    void queryClient.invalidateQueries({ queryKey: ["menu"] });
    void queryClient.invalidateQueries({ queryKey: ["cart"] });
  }, [queryClient]);

  const logout = useCallback(async () => {
    setPendingVerificationEmail(null);
    setSessionToken(null);
    queryClient.clear();
    if (isFirebaseConfigured()) {
      try {
        await firebaseSignOut(getFirebaseAuth());
      } catch {
        // Ignore Firebase sign-out error if user used an eval token.
      }
    }
  }, [queryClient, setSessionToken]);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      profile: profileQuery.data ?? null,
      isLoading: !hydrated || (Boolean(token) && profileQuery.isLoading),
      isAuthenticated: Boolean(token && profileQuery.data),
      firebaseConfigured: isFirebaseConfigured(),
      pendingVerificationEmail,
      loginWithEmail,
      signupWithEmail,
      loginWithGoogle,
      checkEmailVerification,
      resendVerificationEmail,
      cancelPendingVerification,
      resetPassword,
      setSessionToken,
      refreshProfile,
      logout,
    }),
    [
      token,
      profileQuery.data,
      profileQuery.isLoading,
      hydrated,
      pendingVerificationEmail,
      loginWithEmail,
      signupWithEmail,
      loginWithGoogle,
      checkEmailVerification,
      resendVerificationEmail,
      cancelPendingVerification,
      resetPassword,
      setSessionToken,
      refreshProfile,
      logout,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
