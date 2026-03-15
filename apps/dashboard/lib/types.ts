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

// ── Template types ────────────────────────────────────────────────────────────

export interface TemplateResponse {
  name: string;
  displayName: string;
  description: string;
  icon: string;
  category: string;
  version: string;
  author: string;
  tags: string[];
  network_mode: string;
  memory: string;
  cpu: string;
}

export interface TemplateDetailResponse extends TemplateResponse {
  raw: Record<string, unknown>;
}

// ── Agent types ───────────────────────────────────────────────────────────────

export type AgentStatus = "running" | "stopped" | "paused" | "error" | "pending";
export type AgentMode = "isolated" | "collaborative";

export interface AgentResponse {
  id: string;
  name: string;
  template_name: string;
  template_version: string;
  status: AgentStatus;
  mode: AgentMode;
  container_id: string | null;
  config_override: Record<string, unknown>;
  persistence: string;
  version: number;
  spawned_by: string | null;
  created_at: string;
  updated_at: string;
  last_heartbeat: string | null;
  task_count: number;
}

export interface AgentVersionResponse {
  id: string;
  agent_id: string;
  version: number;
  template_name: string;
  template_version: string;
  config_override: Record<string, unknown>;
  change_reason: string | null;
  created_at: string;
}

export interface AgentSpawnRequest {
  name: string;
  template_name: string;
  mode: AgentMode;
  count: number;
  config_override: Record<string, unknown>;
}

