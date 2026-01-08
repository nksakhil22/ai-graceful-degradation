
interface FailureSimulatorProps {
  killedServices: Set<string>;
  onKill: (service: string) => void;
  onRestoreAll: () => void;
  onLoadSpike: () => void;
  onFloodOrders: () => void;
  onToggleAI: () => void;
  aiPaused: boolean;
}

export function FailureSimulator({
  killedServices,
  onKill,
  onRestoreAll,
  onLoadSpike,
  onFloodOrders,
  onToggleAI,
  aiPaused,
}: FailureSimulatorProps) {
  const services = ['user', 'product', 'order', 'payment', 'kafka', 'postgres'];

  return (
    <div className="fixed bottom-0 left-0 right-0 bg-[var(--dashboard-surface)] border-t border-[var(--dashboard-border)] px-6 py-3">
      <div className="flex items-center gap-3 justify-center flex-wrap">
        <div className="flex items-center gap-2">
          <span className="text-xs font-mono text-[var(--dashboard-text-tertiary)]">⚠ KILL:</span>
          {services.map((service) => (
            <HoldButton
              key={service}
              label={service}
              isActive={killedServices.has(service)}
              onActivate={() => onKill(service)}
            />
          ))}
        </div>
        <div className="w-px h-6 bg-[var(--dashboard-border)]" />
        <button
          onClick={onRestoreAll}
          className="px-4 py-1.5 text-xs font-mono bg-[var(--dashboard-accent-ok)] text-white rounded hover:opacity-80 transition-opacity"
        >
          ⟳ RESTORE ALL
        </button>
        <button
          onClick={onLoadSpike}
          className="px-4 py-1.5 text-xs font-mono bg-[var(--dashboard-accent-info)] text-white rounded hover:opacity-80 transition-opacity"
        >
          ⚡ LOAD SPIKE (k6)
        </button>
        <button
          onClick={onFloodOrders}
          className="px-4 py-1.5 text-xs font-mono bg-[var(--dashboard-accent-warn)] text-white rounded hover:opacity-80 transition-opacity"
          title="POSTs 200 orders over ~30s — populates kafka, exercises outbox if kafka is down"
        >
          📦 FLOOD ORDERS
        </button>
        <button
          onClick={onToggleAI}
          className={`px-4 py-1.5 text-xs font-mono rounded hover:opacity-80 transition-opacity ${
            aiPaused
              ? 'bg-[var(--dashboard-accent-ok)] text-white'
              : 'bg-[var(--dashboard-accent-warn)] text-white'
          }`}
        >
          {aiPaused ? '▶ RESUME AI AGENT' : '⏸ PAUSE AI AGENT'}
        </button>
      </div>
    </div>
  );
}

function HoldButton({
  label,
  isActive,
  onActivate,
}: {
  label: string;
  isActive: boolean;
  onActivate: () => void;
}) {
  // Plain click — fires onActivate immediately. (Previously a hold-to-activate
  // button; reverted because click is more intuitive during live demos.)
  return (
    <button
      onClick={onActivate}
      className="relative px-3 py-1.5 text-xs font-mono bg-[var(--dashboard-bg)] text-[var(--dashboard-text-primary)] border border-[var(--dashboard-accent-error)] rounded hover:bg-[var(--dashboard-accent-error)] hover:bg-opacity-20 transition-colors overflow-hidden"
    >
      {isActive && (
        <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-[var(--dashboard-accent-error)]" />
      )}
      <span className="relative z-10">{label}</span>
    </button>
  );
}
