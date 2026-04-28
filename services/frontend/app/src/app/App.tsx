import { useState, useEffect, useRef } from 'react';

import { useGatewayStatus } from '@/api/gateway';
import type { GatewayStatus } from '@/api/gateway';
import { useAgentStatus, useAgentDecisions } from '@/api/agent';
import type { AgentStatus, AgentDecision } from '@/api/agent';
import { agentClient } from '@/api/clients';

import { Header } from './components/Header';
import { ServiceHealthGrid } from './components/ServiceHealthGrid';
import { KafkaQueueStrip } from './components/KafkaQueueStrip';
import { AIAgentPanel } from './components/AIAgentPanel';
import type { AIPlan, AIAction, Decision } from './components/AIAgentPanel';
import { FailureSimulator } from './components/FailureSimulator';
import type { ServiceMetrics } from './components/ServiceCard';

// ── Constants ─────────────────────────────────────────────────────────────────

// Maps the service display name to the gateway circuit-breaker key.
// The gateway uses short names ("users") while the grid shows full names ("user-service").
const SERVICE_TO_BREAKER: Record<string, string> = {
  'user-service': 'users',
  'product-service': 'products',
  'order-service': 'orders',
  'payment-service': 'payments',
};

const ALL_SERVICES = [
  'api-gateway',
  'user-service',
  'product-service',
  'order-service',
  'payment-service',
  'ai-agent',
];

// ── Data-mapping helpers ───────────────────────────────────────────────────────
// These are plain functions (no hooks) that convert raw API responses into the
// exact prop shapes each component expects.

// Inverse of SHORT_TO_DEPLOYMENT — needed so we can ask "is the card for
// `product-service` currently in the killedServices Set, which uses short
// labels like `product`?" without re-deriving it on every render.
const DEPLOYMENT_TO_SHORT: Record<string, string> = {
  'user-service': 'user',
  'product-service': 'product',
  'order-service': 'order',
  'payment-service': 'payment',
};

function buildServicesData(
  gatewayStatus: GatewayStatus | undefined,
  agentStatus: AgentStatus | undefined,
  killedServices: Set<string> = new Set(),
): ServiceMetrics[] {
  return ALL_SERVICES.map((name) => {
    const breakerKey = SERVICE_TO_BREAKER[name];
    const breakerInfo = breakerKey ? gatewayStatus?.breakers[breakerKey] : undefined;
    const snapshot = agentStatus?.last_snapshot?.services[name];
    const isFallback = breakerKey
      ? (gatewayStatus?.fallbacks_active ?? []).includes(breakerKey)
      : false;

    // Snapshot now includes api-gateway + ai-agent (the agent's observer set
    // was widened to cover platform deployments). Fall back to the
    // connectivity-derived 1/1 only when the snapshot lacks data (e.g.
    // compose mode where K8s isn't observable).
    let replicas = snapshot?.replicas ?? 0;
    let ready = snapshot?.ready ?? 0;
    if (name === 'api-gateway' && snapshot == null && gatewayStatus !== undefined) {
      replicas = 1;
      ready = 1;
    }
    if (name === 'ai-agent' && snapshot == null && agentStatus !== undefined) {
      replicas = 1;
      ready = 1;
    }
    let degradedReason: string | undefined;
    if (name === 'ai-agent' && agentStatus !== undefined && !agentStatus.redis_connected) {
      degradedReason = 'redis disconnected';
    }

    return {
      name,
      replicas,
      ready,
      p95_ms: snapshot?.p95_ms ?? 0,
      err_rate: snapshot?.err_rate ?? 0,
      // cpu from Prometheus is in cores (e.g. 0.23); render as "% of one core".
      cpu_pct: snapshot?.cpu != null ? Math.round(snapshot.cpu * 100) : 0,
      // mem from Prometheus is bytes; render as % of a 256 MiB reference so
      // a single number works without per-deployment memory limits.
      mem_pct:
        snapshot?.mem_bytes != null
          ? Math.min(100, Math.round((snapshot.mem_bytes / (256 * 1024 * 1024)) * 100))
          : 0,
      // rps sparkline needs Prometheus range queries (not available in compose mode).
      rps_60s: Array(20).fill(0),
      breaker: breakerInfo
        ? {
            state: breakerInfo.state as 'closed' | 'half_open' | 'open',
            failures: breakerInfo.failures ?? 0,
          }
        : undefined,
      fallback: isFallback ? 'cache' : undefined,
      isKilledOptimistic: killedServices.has(DEPLOYMENT_TO_SHORT[name] ?? name),
      degradedReason,
    };
  });
}

function buildBannerDescription(level: number, fallbacksActive: string[]): string {
  if (level === 0) return 'All systems operating normally';
  if (level === 1) return `1 service in fallback — ${fallbacksActive.join(', ')} serving from cache`;
  if (level === 2) return `${fallbacksActive.length} services impaired — orders queued to outbox`;
  return 'Multi-service failure — accepting writes to Redis only';
}

function buildAIPlan(agentStatus: AgentStatus | undefined): AIPlan {
  if (!agentStatus?.last_plan) {
    return {
      source: 'llm',
      reasoning: 'Waiting for first agent tick…',
      actions: [],
      tick: agentStatus?.iterations ?? 0,
      next_tick_seconds: 15,
    };
  }

  const scaleActions: AIAction[] = agentStatus.last_plan.scale.map((s) => ({
    type: 'scale',
    deployment: s.deployment,
    to: s.replicas,
    status: 'done',
  }));

  return {
    source: agentStatus.last_plan_source ?? 'llm',
    reasoning: agentStatus.last_plan.reasoning,
    actions: scaleActions,
    tick: agentStatus.iterations,
    next_tick_seconds: 15,
  };
}

function buildCooldowns(agentStatus: AgentStatus | undefined): { scale: number; degrade: number } {
  const values = Object.values(agentStatus?.cooldowns ?? {});
  const maxScale = values.reduce((max, v) => Math.max(max, v), 0);
  return { scale: Math.round(maxScale), degrade: 0 };
}

// The backend stores outcome as "applied", "partial-failure", "noop", etc.
// Map to the three values the Decision component understands.
function mapOutcome(outcome: string): 'success' | 'rejected' | 'partial' {
  if (outcome === 'partial-failure') return 'partial';
  if (outcome === 'applied' || outcome === 'noop') return 'success';
  return 'rejected';
}

function buildDecisions(decisions: AgentDecision[], currentIteration: number): Decision[] {
  return decisions.map((d, i) => {
    const scaleActions: AIAction[] = d.plan.scale.map((s) => ({
      type: 'scale',
      deployment: s.deployment,
      to: s.replicas,
      status: 'done',
    }));

    // Source is not stored in the DB; infer from the reasoning text as a best effort.
    const source: 'llm' | 'rules' =
      d.plan.reasoning.startsWith('llm-failed') || d.plan.reasoning.startsWith('rules')
        ? 'rules'
        : 'llm';

    return {
      ts: d.ts,
      tick: Math.max(0, currentIteration - i),
      source,
      reasoning: d.plan.reasoning,
      actions: scaleActions,
      outcome: mapOutcome(d.outcome),
    };
  });
}

function buildQueueMetrics(agentStatus: AgentStatus | undefined) {
  // The agent snapshot provides current Kafka lag values (from Prometheus).
  // We only have a single current value, not a time series, so we fill the
  // sparkline array with that value. When Prometheus is available this will
  // show a flat line at the real lag level.
  const ordersLag = agentStatus?.last_snapshot?.kafka_lag.orders ?? 0;
  const paymentsLag = agentStatus?.last_snapshot?.kafka_lag.payments ?? 0;
  const outbox = agentStatus?.last_snapshot?.outbox?.orders_outbox ?? 0;
  const pending = agentStatus?.last_snapshot?.outbox?.orders_pending ?? 0;
  return {
    orders_lag: Array(20).fill(ordersLag),
    payments_lag: Array(20).fill(paymentsLag),
    orders_outbox: Array(20).fill(outbox),
    orders_pending: Array(20).fill(pending),
  };
}

// ── Component ─────────────────────────────────────────────────────────────────

export default function App() {
  const [killedServices, setKilledServices] = useState<Set<string>>(new Set());
  const [aiPaused, setAiPaused] = useState(false);

  // Tick every 100ms so the "last update X.Xs ago" counter in the Header stays live.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(timer);
  }, []);

  // ── API data ────────────────────────────────────────────────────────────────
  const { data: gatewayStatus, dataUpdatedAt: gatewayUpdatedAt } = useGatewayStatus();
  const { data: agentStatus } = useAgentStatus();
  const { data: agentDecisions } = useAgentDecisions(20);

  // dataUpdatedAt is 0 until the first successful fetch.
  const lastUpdateSeconds = gatewayUpdatedAt > 0 ? (now - gatewayUpdatedAt) / 1000 : 0;
  const degradationLevel = (gatewayStatus?.degradation_level ?? 0) as 0 | 1 | 2 | 3;

  // ── Handlers ────────────────────────────────────────────────────────────────
  // Map short simulator labels ("user", "product") to deployment names. The
  // ServiceHealthGrid already emits full names like "user-service", so they
  // pass through unchanged.
  const SHORT_TO_DEPLOYMENT: Record<string, string> = {
    user: 'user-service',
    product: 'product-service',
    order: 'order-service',
    payment: 'payment-service',
    kafka: 'kafka',
    postgres: 'postgres',
  };
  const toDeployment = (service: string): string =>
    SHORT_TO_DEPLOYMENT[service] ?? service;

  const toggleLocal = (service: string) => {
    setKilledServices((prev) => {
      const next = new Set(prev);
      if (next.has(service)) next.delete(service);
      else next.add(service);
      return next;
    });
  };

  const handleKillService = (service: string) => {
    const deployment = toDeployment(service);
    const isKilling = !killedServices.has(service);
    const replicas = isKilling ? 0 : 1;
    agentClient
      .post(`/sim/scale/${deployment}`, null, { params: { replicas } })
      .catch((err) => {
        // eslint-disable-next-line no-console
        console.error('sim/scale failed', deployment, replicas, err);
      });
    // Flip local state immediately so the demo stays responsive even if the
    // backend call fails.
    toggleLocal(service);
  };

  const handleRestoreAll = () => {
    // Build the union of services to restore:
    //   - anything in our local killedServices Set (clicked in this session)
    //   - anything the agent's snapshot reports as replicas === 0 (killed
    //     externally, killed before page reload, or just observed down)
    // This way the button works even if the dashboard's local state is
    // empty (e.g. after a refresh) but services are still scaled to 0.
    const deployments = new Set<string>();
    for (const service of killedServices) deployments.add(toDeployment(service));
    const snapshot = agentStatus?.last_snapshot?.services ?? {};
    for (const [name, m] of Object.entries(snapshot)) {
      if (m && m.replicas === 0) deployments.add(name);
    }
    if (deployments.size === 0) {
      // eslint-disable-next-line no-console
      console.info('restore all: nothing to restore');
      return;
    }
    for (const deployment of deployments) {
      agentClient
        .post(`/sim/scale/${deployment}`, null, { params: { replicas: 1 } })
        .catch((err) => {
          // eslint-disable-next-line no-console
          console.error('sim/scale restore failed', deployment, err);
        });
    }
    setKilledServices(new Set());
  };
  const loadSpikeRunning = useRef(false);
  const handleLoadSpike = () => {
    // Fire-and-forget burst from the browser: ~50 reqs/s for 30s mixed across
    // the read endpoints. Browsers cap concurrent connections per origin
    // (~6), so the actual in-flight number stays modest while still pushing
    // the gateway hard enough to move HPA + ai-agent decisions.
    if (loadSpikeRunning.current) return;
    loadSpikeRunning.current = true;
    const gateway = (window as Window & { __CONFIG__?: { GATEWAY_URL: string } })
      .__CONFIG__?.GATEWAY_URL ?? 'http://localhost:8080';
    const endpoints = ['/products/', '/users/1', '/users/2', '/products/p-1'];
    const durationMs = 30_000;
    const intervalMs = 20; // 50 rps
    const start = performance.now();
    const tick = () => {
      if (performance.now() - start > durationMs) {
        loadSpikeRunning.current = false;
        return;
      }
      const url = gateway + endpoints[Math.floor(Math.random() * endpoints.length)];
      fetch(url, { method: 'GET', cache: 'no-store' }).catch(() => {});
      setTimeout(tick, intervalMs);
    };
    tick();
  };
  const floodOrdersRunning = useRef(false);
  const handleFloodOrders = () => {
    // POSTs ~200 orders over ~30s. Goes through the gateway → order-service
    // → kafka producer (or outbox spill if kafka is down). Builds Kafka lag
    // (slow consumer + slowdown env var) or fills orders:outbox visibly.
    if (floodOrdersRunning.current) return;
    floodOrdersRunning.current = true;
    const gateway = (window as Window & { __CONFIG__?: { GATEWAY_URL: string } })
      .__CONFIG__?.GATEWAY_URL ?? 'http://localhost:8080';
    const body = JSON.stringify({
      user_id: '1',
      items: [{ product_id: 'p-1', qty: 1 }],
    });
    const durationMs = 30_000;
    const intervalMs = 150; // ~7 rps, 30s → ~200 orders
    const start = performance.now();
    const tick = () => {
      if (performance.now() - start > durationMs) {
        floodOrdersRunning.current = false;
        return;
      }
      fetch(`${gateway}/orders/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body,
        cache: 'no-store',
      }).catch(() => {});
      setTimeout(tick, intervalMs);
    };
    tick();
  };
  const handleToggleAI = () => setAiPaused((p) => !p);

  // ── Render ──────────────────────────────────────────────────────────────────
  return (
    <div className="min-h-screen bg-[var(--dashboard-bg)] text-[var(--dashboard-text-primary)] pb-20">
      <Header lastUpdateSeconds={lastUpdateSeconds} />

      <div className="p-6 grid grid-cols-12 gap-6">
        <div className="col-span-8 space-y-6">
          <ServiceHealthGrid
            services={buildServicesData(gatewayStatus, agentStatus, killedServices)}
            onKill={handleKillService}
          />

          <KafkaQueueStrip metrics={buildQueueMetrics(agentStatus)} />
        </div>

        <div className="col-span-4">
          <AIAgentPanel
            plan={buildAIPlan(agentStatus)}
            cooldowns={buildCooldowns(agentStatus)}
            decisions={buildDecisions(agentDecisions ?? [], agentStatus?.iterations ?? 0)}
          />
        </div>
      </div>

      <FailureSimulator
        killedServices={killedServices}
        onKill={handleKillService}
        onRestoreAll={handleRestoreAll}
        onLoadSpike={handleLoadSpike}
        onFloodOrders={handleFloodOrders}
        onToggleAI={handleToggleAI}
        aiPaused={aiPaused}
      />
    </div>
  );
}
