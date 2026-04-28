import { motion } from 'motion/react';

interface DegradationBannerProps {
  level: 0 | 1 | 2 | 3;
  description: string;
  sparklineData: number[];
}

const LEVEL_CONFIG = {
  0: { label: 'NORMAL', bg: '#0a3d2a', text: 'All systems operating normally' },
  1: { label: 'DEGRADED', bg: '#7a5a0a', text: '1 service in fallback — product-service serving from cache' },
  2: { label: 'CRITICAL', bg: '#8a3a0a', text: '2 services impaired — orders queued to outbox' },
  3: { label: 'EMERGENCY', bg: '#7a1515', text: 'Multi-service failure — accepting writes to Redis only' },
};

export function DegradationBanner({ level, description, sparklineData }: DegradationBannerProps) {
  const config = LEVEL_CONFIG[level];

  return (
    <motion.div
      className="h-[140px] rounded-md p-6 flex items-center justify-between relative overflow-hidden"
      style={{ backgroundColor: config.bg }}
      animate={{
        backgroundColor: config.bg,
        opacity: level === 3 ? [1, 0.95, 1] : 1,
      }}
      transition={{
        backgroundColor: { duration: 0.8 },
        opacity: level === 3 ? { duration: 1.5, repeat: Infinity } : { duration: 0 },
      }}
    >
      <div className="flex items-center gap-8">
        <motion.div
          key={level}
          className="font-mono text-7xl text-[var(--dashboard-text-primary)]"
          initial={{ y: 20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          transition={{ duration: 0.4 }}
        >
          {level}
        </motion.div>
        <div>
          <div className="text-xl font-mono text-[var(--dashboard-text-primary)] mb-1">
            {config.label}
          </div>
          <div className="text-sm text-[var(--dashboard-text-secondary)]">
            {description || config.text}
          </div>
        </div>
      </div>
      <div className="flex flex-col items-end">
        <div className="text-xs font-mono text-[var(--dashboard-text-tertiary)] mb-2">
          Last 5 minutes
        </div>
        <Sparkline data={sparklineData} />
      </div>
    </motion.div>
  );
}

function Sparkline({ data }: { data: number[] }) {
  const max = Math.max(...data, 3);
  const width = 120;
  const height = 40;
  const step = width / (data.length - 1);

  const points = data
    .map((value, i) => {
      const x = i * step;
      const y = height - (value / max) * height;
      return `${x},${y}`;
    })
    .join(' ');

  return (
    <svg width={width} height={height} className="opacity-60">
      <polyline
        points={points}
        fill="none"
        stroke="var(--dashboard-text-primary)"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
