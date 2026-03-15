"use client";

/**
 * hooks/useAuth.ts — JWT auth state: login, logout, profile, redirect on 401.
 * Task 1.12
 */

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { TokenResponse, UserProfile } from "@/lib/types";

interface AuthState {
  user: UserProfile | null;
  loading: boolean;
  error: string | null;
}

export function useAuth() {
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
    const token = localStorage.getItem("access_token");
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

  return { ...state, login, logout };
}
