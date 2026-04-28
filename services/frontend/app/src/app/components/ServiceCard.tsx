import { useState } from 'react';
import { motion } from 'motion/react';

export interface ServiceMetrics {
  name: string;
  replicas: number;
  ready: number;
  p95_ms: number;
  err_rate: number;
  cpu_pct: number;
  mem_pct: number;
  rps_60s: number[];
  breaker?: {
    state: 'closed' | 'half_open' | 'open';
    failures: number;
  } | null;
  fallback?: string;
  // Optimistic UX flag: true when the user clicked the kill button but the
  // agent's snapshot hasn't yet reflected `replicas === 0`. Drawn as a
  // "STOPPING…" badge so the user gets immediate feedback.
  isKilledOptimistic?: boolean;
  // The service itself is up, but one of its dependencies is unhealthy
  // (e.g. ai-agent running fine with Redis disconnected). Drawn as an amber
  // "DEGRADED: <reason>" badge — distinct from DOWN.
  degradedReason?: string;
}

interface ServiceCardProps {
  service: ServiceMetrics;
  onKill?: (serviceName: string) => void;
}

export function ServiceCard({ service, onKill }: ServiceCardProps) {
  const [isHovered, setIsHovered] = useState(false);

  const breaker = service.breaker ?? undefined;
  const hasBreaker = breaker != null;

  // `isDown` covers both "killed via simulator (0/0)" and "pod not ready"
  // (ready < replicas). Treat replicas === 0 as a deliberate down state.
  const isDown = service.replicas === 0 || service.ready < service.replicas;
  const isPending = !isDown && (service.isKilledOptimistic ?? false);
  // Dependency-degraded (service itself is up). Lower priority than down.
  const isDepDegraded = !isDown && !!service.degradedReason;

  const getStatusColor = () => {
    if (breaker?.state === 'open' || isDown) return '#ef5454';
    if (breaker?.state === 'half_open' || service.fallback || isPending || isDepDegraded) return '#e8b84a';
    return '#3ecf8e';
  };

  const getBreakerColor = () => {
    if (breaker?.state === 'open') return '#ef5454';
    if (breaker?.state === 'half_open') return '#e8b84a';
    return '#3ecf8e';
  };

  const getCardStyle = () => {
    if (breaker?.state === 'open' || isDown) return 'border-[#ef5454]';
    if (breaker?.state === 'half_open' || service.fallback || isPending || isDepDegraded)
      return 'border-[#e8b84a]';
    return 'border-[var(--dashboard-border)]';
  };

  const isDegraded = breaker?.state === 'open' || isDown;

  return (
    <motion.div
      className={`bg-[var(--dashboard-surface)] border ${getCardStyle()} rounded-md p-4 relative`}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      animate={isDegraded ? { x: [0, -2, 2, -2, 2, 0] } : {}}
      transition={{ duration: 0.4 }}
    >
      {isHovered && onKill && (
        <motion.button
          initial={{ opacity: 0, scale: 0.8 }}
          animate={{ opacity: 1, scale: 1 }}
          className="absolute top-2 right-2 text-xs px-2 py-1 bg-[#ef5454] text-white rounded"
          onClick={() => onKill(service.name)}
        >
          kill
        </motion.button>
      )}

      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <div
            className="w-2 h-2 rounded-full"
            style={{ backgroundColor: getStatusColor() }}
          />
          <span className="font-mono text-sm text-[var(--dashboard-text-primary)]">
            {service.name}
          </span>
        </div>
        <div className="font-mono text-xs text-[var(--dashboard-text-secondary)]">
          {service.ready}/{service.replicas}
        </div>
      </div>

      {isDown && (
        <div className="absolute top-2 right-2 text-xs px-2 py-0.5 rounded bg-[#ef5454] text-white font-mono">
          DOWN
        </div>
      )}
      {!isDown && isPending && (
        <div className="absolute top-2 right-2 text-xs px-2 py-0.5 rounded bg-[#e8b84a] text-white font-mono">
          STOPPING…
        </div>
      )}
      {!isDown && !isPending && isDepDegraded && (
        <div className="absolute top-2 right-2 text-xs px-2 py-0.5 rounded bg-[#e8b84a] text-white font-mono">
          DEGRADED: {service.degradedReason}
        </div>
      )}
      {!isDown && !isPending && !isDepDegraded && service.fallback && (
        <div className="absolute top-2 right-2 text-xs px-2 py-0.5 rounded bg-[#e8b84a] text-white font-mono">
          FALLBACK: {service.fallback}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 mb-3 font-mono text-xs">
        <div>
          <span className="text-[var(--dashboard-text-tertiary)]">p95 </span>
          <span className="text-[var(--dashboard-text-primary)]">{service.p95_ms}ms</span>
        </div>
        <div>
          <span className="text-[var(--dashboard-text-tertiary)]">CPU </span>
          <span className="text-[var(--dashboard-text-primary)]">{service.cpu_pct}%</span>
        </div>
        <div>
          <span className="text-[var(--dashboard-text-tertiary)]">err </span>
          <span className="text-[var(--dashboard-text-primary)]">
            {(service.err_rate * 100).toFixed(1)}%
          </span>
        </div>
        <div>
          <span className="text-[var(--dashboard-text-tertiary)]">mem </span>
          <span className="text-[var(--dashboard-text-primary)]">{service.mem_pct}%</span>
        </div>
      </div>

      {hasBreaker ? (
        <div
          className="border rounded px-3 py-2 mb-3"
          style={{ borderColor: getBreakerColor() }}
        >
          <div className="flex items-center justify-between font-mono text-xs">
            <div className="flex items-center gap-2">
              <div
                className="w-1.5 h-1.5 rounded-full relative"
                style={{ backgroundColor: getBreakerColor() }}
              >
                {breaker!.state === 'open' && (
                  <motion.div
                    className="absolute inset-0 rounded-full"
                    style={{ backgroundColor: getBreakerColor() }}
                    animate={{ scale: [1, 1.5], opacity: [0.6, 0] }}
                    transition={{ duration: 1, repeat: Infinity }}
                  />
                )}
              </div>
              <span className="text-[var(--dashboard-text-primary)] uppercase">
                {breaker!.state === 'half_open' ? 'HALF OPEN' : breaker!.state}
              </span>
            </div>
            <span className="text-[var(--dashboard-text-secondary)]">
              {breaker!.failures} failures
            </span>
          </div>
        </div>
      ) : (
        <div className="border border-dashed border-[var(--dashboard-border)] rounded px-3 py-2 mb-3">
          <div className="flex items-center justify-between font-mono text-xs">
            <div className="flex items-center gap-2">
              <div
                className="w-1.5 h-1.5 rounded-full"
                style={{ backgroundColor: 'var(--dashboard-text-tertiary)' }}
              />
              <span className="text-[var(--dashboard-text-tertiary)] uppercase">
                no breaker
              </span>
            </div>
            <span className="text-[var(--dashboard-text-tertiary)]">n/a</span>
          </div>
        </div>
      )}

      <MiniSparkline data={service.rps_60s} />
    </motion.div>
  );
}

function MiniSparkline({ data }: { data: number[] }) {
  const max = Math.max(...data, 1);
  const width = 100;
  const barWidth = width / data.length;

  return (
    <div className="flex items-end h-6 gap-px">
      {data.slice(-20).map((value, i) => (
        <div
          key={i}
          className="bg-[var(--dashboard-accent-info)] opacity-60"
          style={{
            width: `${barWidth}%`,
            height: `${(value / max) * 100}%`,
            minHeight: '2px',
          }}
        />
      ))}
    </div>
  );
}
