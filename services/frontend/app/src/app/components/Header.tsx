import { useState, useEffect } from 'react';

interface HeaderProps {
  lastUpdateSeconds: number;
  onDemoModeChange?: () => void;
  demoMode?: string;
}

export function Header({ lastUpdateSeconds, onDemoModeChange, demoMode }: HeaderProps) {
  const [currentTime, setCurrentTime] = useState(new Date());

  useEffect(() => {
    const timer = setInterval(() => {
      setCurrentTime(new Date());
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  const formatTime = (date: Date) => {
    return date.toLocaleTimeString('en-US', { hour12: false });
  };

  const getUpdateStatus = (seconds: number) => {
    if (seconds < 3) return { color: 'bg-[#3ecf8e]', label: 'green' };
    if (seconds < 10) return { color: 'bg-[#e8b84a]', label: 'amber' };
    return { color: 'bg-[#ef5454]', label: 'red' };
  };

  const status = getUpdateStatus(lastUpdateSeconds);

  return (
    <div className="w-full h-16 bg-[var(--dashboard-surface)] border-b border-[var(--dashboard-border)] px-6 flex items-center justify-between">
      <div className="flex items-center gap-4">
        <div>
          <div className="font-mono text-[var(--dashboard-text-primary)] text-lg">
            AI Graceful Degradation
          </div>
          <div className="font-mono text-xs text-[var(--dashboard-text-secondary)]">
            v0.1 · cluster: agd
          </div>
        </div>
        {onDemoModeChange && (
          <button
            onClick={onDemoModeChange}
            className="px-3 py-1 text-xs font-mono bg-[var(--dashboard-accent-info)] text-white rounded hover:opacity-80 transition-opacity"
          >
            Demo: {demoMode}
          </button>
        )}
      </div>
      <div className="flex items-center gap-4 font-mono text-sm text-[var(--dashboard-text-secondary)]">
        <div className="flex items-center gap-2">
          <div className={`w-2 h-2 rounded-full ${status.color}`}></div>
          <span>last update {lastUpdateSeconds.toFixed(1)}s ago</span>
        </div>
        <div className="text-[var(--dashboard-text-primary)]">
          {formatTime(currentTime)}
        </div>
      </div>
    </div>
  );
}
