"use client";

/**
 * hooks/useAuth.ts — Thin wrapper around AuthContext.
 *
 * All components that previously imported useAuth continue to work unchanged.
 * Auth state is now fetched once per session via the AuthProvider in the root
 * layout, so /auth/me is NOT called on every page navigation.
 */

export { useAuthContext as useAuth } from "@/hooks/AuthContext";

