/**
 * lib/types.ts — Shared TypeScript types matching the API schema.
 */

export type UserRole = "admin" | "operator" | "user";
export type UserStatus = "active" | "suspended" | "deactivated";

export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  status: UserStatus;
  permissions: Record<string, unknown>;
  last_login_at: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface HealthResponse {
  status: string;
  version: string;
  services: Record<string, string>;
}

export interface ApiError {
  detail: string;
}
