interface QueueMetrics {
  orders_lag: number[];
  payments_lag: number[];
  orders_outbox: number[];
  orders_pending: number[];
}

interface KafkaQueueStripProps {
  metrics: QueueMetrics;
}

export function KafkaQueueStrip({ metrics }: KafkaQueueStripProps) {
  return (
    <div className="bg-[var(--dashboard-surface)] border border-[var(--dashboard-border)] rounded-md p-4">
      <div className="grid grid-cols-2 gap-6">
        <div>
          <div className="text-xs font-mono text-[var(--dashboard-text-tertiary)] mb-2">
            Consumer Lag (last 5 min)
          </div>
          <div className="space-y-2">
            <LagBar label="orders" data={metrics.orders_lag} color="#5c9cff" />
            <LagBar label="payments" data={metrics.payments_lag} color="#a78bfa" />
          </div>
        </div>
        <div>
          <div className="text-xs font-mono text-[var(--dashboard-text-tertiary)] mb-2">
            Redis Outbox
          </div>
          <div className="space-y-2">
            <LagBar label="orders:outbox" data={metrics.orders_outbox} color="#e8b84a" />
            <LagBar label="orders:pending" data={metrics.orders_pending} color="#ef5454" />
          </div>
        </div>
      </div>
    </div>
  );
}

function LagBar({ label, data, color }: { label: string; data: number[]; color: string }) {
  const max = Math.max(...data, 1);
  const latest = data[data.length - 1] || 0;

  return (
    <div>
      <div className="flex items-center justify-between mb-1">
        <span className="text-xs font-mono text-[var(--dashboard-text-secondary)]">{label}</span>
        <span className="text-xs font-mono text-[var(--dashboard-text-primary)]">{latest}</span>
      </div>
      <div className="flex items-end h-8 gap-0.5">
        {data.map((value, i) => (
          <div
            key={i}
            className="flex-1"
            style={{
              backgroundColor: color,
              height: `${(value / max) * 100}%`,
              minHeight: '2px',
              opacity: 0.8,
            }}
          />
        ))}
      </div>
    </div>
  );
}
