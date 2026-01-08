import { useQuery } from '@tanstack/react-query';
import { gatewayClient } from './clients';

// ── Types matching the GET /status response from api-gateway ──────────────────

export type BreakerState = 'closed' | 'half_open' | 'open';

export interface BreakerInfo {
  state: BreakerState;
  failures: number;
}

export interface GatewayStatus {
  degradation_level: 0 | 1 | 2 | 3;
  breakers: Record<string, BreakerInfo>;
  fallbacks_active: string[];
}

// ── Fetcher ───────────────────────────────────────────────────────────────────

async function fetchGatewayStatus(): Promise<GatewayStatus> {
  const { data } = await gatewayClient.get<GatewayStatus>('/status');
  return data;
}

// ── Hook ──────────────────────────────────────────────────────────────────────

export function useGatewayStatus() {
  return useQuery({
    queryKey: ['gateway', 'status'],
    queryFn: fetchGatewayStatus,
    refetchInterval: 2000,
    retry: 2,
  });
}
