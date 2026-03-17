"use client";

/**
 * hooks/AuthContext.tsx — Singleton auth state via React Context.
 *
 * Provides one /auth/me fetch per browser session instead of one per component
 * mount. AppShell, Sidebar, and any hook that calls useAuth() all share the
 * same state, eliminating duplicate HTTP round trips on every page navigation.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { apiFetch } from "@/lib/api";
import type { TokenResponse, UserProfile } from "@/lib/types";

interface AuthState {
  user: UserProfile | null;
  loading: boolean;
  error: string | null;
}

interface AuthContextValue extends AuthState {
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  refetchProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({
    user: null,
    loading: true,
    error: null,
  });

  const fetchProfile = useCallback(async () => {
    try {
      const user = await apiFetch<UserProfile>("/auth/me");
      setState({ user, loading: false, error: null });
    } catch {
      setState({ user: null, loading: false, error: null });
    }
  }, []);

  useEffect(() => {
    const token =
      typeof window !== "undefined"
        ? localStorage.getItem("access_token")
        : null;
    if (token) {
      fetchProfile();
    } else {
      setState({ user: null, loading: false, error: null });
    }
  }, [fetchProfile]);

  const login = useCallback(
    async (email: string, password: string): Promise<void> => {
      setState((s) => ({ ...s, loading: true, error: null }));
      try {
        const resp = await apiFetch<TokenResponse>("/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
          skipAuth: true,
        });
        localStorage.setItem("access_token", resp.access_token);
        await fetchProfile();
      } catch (err) {
        setState((s) => ({
          ...s,
          loading: false,
          error: err instanceof Error ? err.message : "Login failed",
        }));
        throw err;
      }
    },
    [fetchProfile]
  );

  const logout = useCallback(() => {
    localStorage.removeItem("access_token");
    setState({ user: null, loading: false, error: null });
    window.location.href = "/login";
  }, []);

  return (
    <AuthContext.Provider
      value={{ ...state, login, logout, refetchProfile: fetchProfile }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuthContext(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuthContext must be used within <AuthProvider>");
  }
  return ctx;
}
