import { useQuery } from '@tanstack/react-query';
import { agentClient } from './clients';

// ── Types matching GET /status from ai-agent ──────────────────────────────────

interface ScaleAction {
  deployment: string;
  replicas: number;
}

interface AgentPlan {
  degradation_level: number;
  scale: ScaleAction[];
  reasoning: string;
  cooldown_seconds: number;
}

export interface ServiceSnapshot {
  replicas: number;
  ready: number;
  p95_ms: number | null;
  err_rate: number | null;
  cpu: number | null;
  mem_bytes: number | null;
}

export interface AgentSnapshot {
  ts: string;
  services: Record<string, ServiceSnapshot>;
  kafka_lag: { orders: number | null; payments: number | null };
  outbox?: { orders_outbox: number; orders_pending: number };
  degradation_level: number;
}

export interface AgentStatus {
  service: string;
  provider: string;
  k8s_available: boolean;
  redis_connected: boolean;
  iterations: number;
  counters: Record<string, number>;
  consecutive_llm_failures: number;
  last_llm_latency_seconds: number | null;
  last_plan_source: 'llm' | 'rules' | null;
  last_plan: AgentPlan | null;
  last_snapshot: AgentSnapshot | null;
  last_validation_error: string | null;
  cooldowns: Record<string, number>;
  last_db_log_id: string | null;
}

// ── Types matching GET /decisions from ai-agent ───────────────────────────────

export interface AgentDecision {
  id: string;
  ts: string;
  snapshot: AgentSnapshot | null;
  plan: AgentPlan;
  degradation_level: string | null;
  executed: boolean;
  outcome: string;
}

interface DecisionsResponse {
  count: number;
  decisions: AgentDecision[];
}

// ── Fetchers ──────────────────────────────────────────────────────────────────

async function fetchAgentStatus(): Promise<AgentStatus> {
  const { data } = await agentClient.get<AgentStatus>('/status');
  return data;
}

async function fetchAgentDecisions(limit: number): Promise<AgentDecision[]> {
  const { data } = await agentClient.get<DecisionsResponse>('/decisions', {
    params: { limit },
  });
  return data.decisions;
}

// ── Hooks ─────────────────────────────────────────────────────────────────────

export function useAgentStatus() {
  return useQuery({
    queryKey: ['agent', 'status'],
    queryFn: fetchAgentStatus,
    refetchInterval: 2000,
    retry: 2,
  });
}

export function useAgentDecisions(limit = 20) {
  return useQuery({
    queryKey: ['agent', 'decisions', limit],
    queryFn: () => fetchAgentDecisions(limit),
    refetchInterval: 15000,
    retry: 2,
  });
}
