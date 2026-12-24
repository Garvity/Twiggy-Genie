"use client";

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useSyncExternalStore,
} from "react";
import {
  createUserWithEmailAndPassword,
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
import { createGoogleProvider, getFirebaseAuth, isFirebaseConfigured } from "@/lib/firebase";
import type { ProfileOut, TokenResponse } from "@/lib/types";

interface AuthContextValue {
  token: string | null;
  profile: ProfileOut | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  firebaseConfigured: boolean;
  loginWithEmail: (email: string, password: string) => Promise<TokenResponse>;
  signupWithEmail: (
    name: string,
    email: string,
    password: string,
  ) => Promise<TokenResponse>;
  loginWithGoogle: () => Promise<TokenResponse>;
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
      setSessionToken(res.token);
      await queryClient.invalidateQueries({ queryKey: ["profile"] });
      await queryClient.invalidateQueries({ queryKey: ["cart"] });
      return res;
    },
    [queryClient, setSessionToken],
  );

  const loginWithEmail = useCallback(
    async (email: string, password: string) => {
      const auth = getFirebaseAuth();
      const cred = await signInWithEmailAndPassword(auth, email.trim(), password);
      return exchangeAndStore(cred.user);
    },
    [exchangeAndStore],
  );

  const signupWithEmail = useCallback(
    async (name: string, email: string, password: string) => {
      const auth = getFirebaseAuth();
      const cred = await createUserWithEmailAndPassword(auth, email.trim(), password);
      const trimmedName = name.trim();
      if (trimmedName) {
        await updateFirebaseProfile(cred.user, { displayName: trimmedName }).catch(() => {
          // Non-fatal: backend profile update will also save the name.
        });
      }
      const res = await exchangeAndStore(cred.user);
      if (trimmedName) {
        await api.updateProfile({ name: trimmedName }).catch(() => {
          // User can also update name on onboarding step.
        });
        await queryClient.invalidateQueries({ queryKey: ["profile"] });
      }
      return res;
    },
    [exchangeAndStore, queryClient],
  );

  const loginWithGoogle = useCallback(async () => {
    const auth = getFirebaseAuth();
    const provider = createGoogleProvider();
    const cred = await signInWithPopup(auth, provider);
    return exchangeAndStore(cred.user);
  }, [exchangeAndStore]);

  const resetPassword = useCallback(async (email: string) => {
    const auth = getFirebaseAuth();
    await sendPasswordResetEmail(auth, email.trim());
  }, []);

  const refreshProfile = useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: ["profile"] });
    await queryClient.invalidateQueries({ queryKey: ["restaurants"] });
    await queryClient.invalidateQueries({ queryKey: ["menu"] });
    await queryClient.invalidateQueries({ queryKey: ["cart"] });
  }, [queryClient]);

  const logout = useCallback(async () => {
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
      loginWithEmail,
      signupWithEmail,
      loginWithGoogle,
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
      loginWithEmail,
      signupWithEmail,
      loginWithGoogle,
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
