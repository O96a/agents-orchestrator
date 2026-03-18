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

export type AgentStatus = "running" | "stopped" | "error" | "pending" | "paused";
export type AgentMode = "isolated" | "collaborative";

export interface AgentResponse {
  id: string;
  name: string;
  template: string;
  image: string;
  status: AgentStatus;
  mode: AgentMode;
  container_id: string | null;
  container_url: string | null;
  resources: Record<string, unknown>;
  spawned_by: string | null;
  created_at: string;
  updated_at: string;
  last_heartbeat: string | null;
}

export interface AgentSpawnRequest {
  name: string;
  template: string;
  mode: AgentMode;
  resources: Record<string, unknown>;
}

export interface AgentConfigResponse {
  llm_provider: string;
  llm_model: string;
  llm_context_window: number;
  available_models: string[];
  tools: string[];
  available_tools: string[];
  plugins: string[];
  max_concurrent_tasks: number;
  system_prompt: string;
  memory: string;
  cpu: string;
  network_mode: string;
}

export interface AgentConfigUpdate {
  llm_model?: string;
  system_prompt?: string;
  tools?: string[];
  max_concurrent_tasks?: number;
}

// ── Metric types (Phase 3) ────────────────────────────────────────────────────

export interface CpuMetric {
  total: number;
  cores: number[];
}

export interface MemoryMetric {
  total_gb: number;
  used_gb: number;
  free_gb: number;
  swap_pct: number;
}

export interface DiskMetric {
  total_gb: number;
  used_gb: number;
  free_gb: number;
  read_mbs: number;
  write_mbs: number;
}

export interface NetworkMetric {
  sent_mbs: number;
  recv_mbs: number;
  errors: number;
}

export interface ServerMetric {
  cpu: CpuMetric;
  memory: MemoryMetric;
  disk: DiskMetric;
  network: NetworkMetric;
  agents_running: number;
  agents_max: number;
}

export interface AgentMetricFrame {
  id: string;
  name: string;
  template: string;
  status: string;
  mode: string;
  cpu_pct: number;
  mem_mb: number;
  mem_limit_mb: number;
  net_in_kbs: number;
  net_out_kbs: number;
  last_heartbeat: number | null;
  uptime_seconds: number;
  task_count: number;
  current_task: string | null;
}

export interface MetricFrame {
  type: "metric_frame" | "ping";
  ts: number;
  server: ServerMetric;
  agents: AgentMetricFrame[];
}

export interface TemplateCapacity {
  max_spawnable: number;
  recommended: number;
  reason: string;
}

export interface CapacityResponse {
  server: Record<string, number>;
  running_agents: number;
  max_agents: number;
  recommendations: Record<string, TemplateCapacity>;
}

export interface MetricAggregateResponse {
  id: string;
  bucket_time: string;
  cpu_avg_pct: number;
  ram_used_gb: number;
  disk_free_gb: number;
  net_sent_mbs: number;
  net_recv_mbs: number;
  agents_running: number;
}

// ── Orchestrator types (Phase 4) ──────────────────────────────────────────────

export type IntentType = "deploy" | "query" | "manage" | "chat";

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
}

export interface OrchestratorIntent {
  type: IntentType;
  confidence: number;
}

export interface OrchestratorChatResponse {
  session_id: string;
  message: ChatMessage;
  intent: OrchestratorIntent;
  model_used: string;
  used_fallback: boolean;
}

export interface OrchestratorSessionSummary {
  id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface OrchestratorSessionDetail extends OrchestratorSessionSummary {
  messages: ChatMessage[];
  context: Record<string, unknown>;
}

export interface RecommendationResponse {
  suggestions: string[];
  resource_summary: Record<string, number>;
  runnable_templates: string[];
}

// ── WebSocket streaming token events ─────────────────────────────────────────

export interface WsTokenEvent {
  type: "token";
  token: string;
}

export interface WsDoneEvent {
  type: "done";
  session_id: string;
  intent: IntentType;
  model: string;
  fallback: boolean;
}

export interface WsErrorEvent {
  type: "error";
  detail: string;
}

export type WsOrchestratorEvent = WsTokenEvent | WsDoneEvent | WsErrorEvent;

// ── Audit Log types (Issue #9) ────────────────────────────────────────────────

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  user_id: string | null;
  actor_type: string;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  user_agent: string | null;
  request_id: string | null;
}

export interface AuditLogPage {
  items: AuditLogEntry[];
  total: number;
  limit: number;
  offset: number;
}

