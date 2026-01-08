import { useState } from 'react';
import { motion, AnimatePresence } from 'motion/react';

export interface AIAction {
  type: 'scale' | 'degrade';
  deployment?: string;
  from?: number;
  to?: number;
  status: 'queued' | 'executing' | 'done';
}

export interface AIPlan {
  source: 'llm' | 'rules';
  reasoning: string;
  actions: AIAction[];
  tick: number;
  next_tick_seconds: number;
}

export interface Decision {
  ts: string;
  tick: number;
  source: 'llm' | 'rules';
  reasoning: string;
  actions: AIAction[];
  outcome: 'success' | 'rejected' | 'partial';
}

interface AIAgentPanelProps {
  plan: AIPlan;
  cooldowns: { scale: number; degrade: number };
  decisions: Decision[];
}

export function AIAgentPanel({ plan, cooldowns, decisions }: AIAgentPanelProps) {
  return (
    <div className="flex flex-col gap-4 h-full">
      <CurrentPlanCard plan={plan} cooldowns={cooldowns} />
      <ActionQueue actions={plan.actions} />
      <DecisionLog decisions={decisions} />
    </div>
  );
}

function CurrentPlanCard({ plan, cooldowns }: { plan: AIPlan; cooldowns: { scale: number; degrade: number } }) {
  return (
    <div className="bg-[var(--dashboard-surface)] border border-[var(--dashboard-border)] rounded-md p-4">
      <div className="flex items-center gap-2 mb-4">
        <span className="text-lg">🤖</span>
        <span className="font-mono text-sm text-[var(--dashboard-text-primary)]">
          AI AGENT · tick #{plan.tick}
        </span>
      </div>

      <div className="flex gap-3 mb-4">
        <div
          className={`px-3 py-1 rounded text-xs font-mono ${
            plan.source === 'llm'
              ? 'bg-[var(--dashboard-accent-llm)] text-white'
              : 'bg-[var(--dashboard-text-tertiary)] text-white'
          }`}
        >
          {plan.source === 'llm' ? 'LLM (claude)' : '⚠ Rules-based'}
        </div>
        <div className="border border-[var(--dashboard-border)] rounded px-3 py-1">
          <div className="text-xs font-mono text-[var(--dashboard-text-secondary)]">
            scale {cooldowns.scale}s · degrade {cooldowns.degrade}s
          </div>
        </div>
      </div>

      <div className="text-xs font-mono text-[var(--dashboard-text-secondary)] mb-3">
        Next tick in {plan.next_tick_seconds}s
      </div>

      <div className="border-t border-[var(--dashboard-border)] pt-3">
        <div className="text-xs font-mono text-[var(--dashboard-text-tertiary)] mb-1">
          REASONING
        </div>
        <div className="text-xs text-[var(--dashboard-text-primary)] leading-relaxed whitespace-pre-wrap">
          {plan.reasoning || '—'}
        </div>
      </div>
    </div>
  );
}

function ActionQueue({ actions }: { actions: AIAction[] }) {
  return (
    <div className="bg-[var(--dashboard-surface)] border border-[var(--dashboard-border)] rounded-md p-4">
      <div className="text-xs font-mono text-[var(--dashboard-text-tertiary)] mb-3">
        ACTION QUEUE
      </div>
      <div className="space-y-2">
        {actions.map((action, i) => (
          <div
            key={i}
            className="flex items-center justify-between font-mono text-xs text-[var(--dashboard-text-primary)]"
          >
            <span>
              {action.type === 'scale' && action.deployment
                ? `scale ${action.deployment}`
                : `set degradation level`}{' '}
              <span className="text-[var(--dashboard-text-secondary)]">
                {action.from} → {action.to}
              </span>
            </span>
            <span
              className={
                action.status === 'done'
                  ? 'text-[var(--dashboard-accent-ok)]'
                  : action.status === 'executing'
                  ? 'text-[var(--dashboard-accent-info)]'
                  : 'text-[var(--dashboard-text-tertiary)]'
              }
            >
              {action.status === 'done' ? '[done ✓]' : action.status === 'executing' ? '[executing...]' : '[queued]'}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function DecisionLog({ decisions }: { decisions: Decision[] }) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  return (
    <div className="bg-[var(--dashboard-surface)] border border-[var(--dashboard-border)] rounded-md p-4 flex-1 overflow-hidden flex flex-col">
      <div className="text-xs font-mono text-[var(--dashboard-text-tertiary)] mb-3">
        DECISION LOG
      </div>
      <div className="flex-1 overflow-y-auto space-y-2">
        {decisions.map((decision, i) => {
          const id = `${decision.tick}-${i}`;
          const isExpanded = expandedId === id;

          const borderColor =
            decision.outcome === 'success'
              ? 'var(--dashboard-accent-ok)'
              : decision.outcome === 'rejected'
              ? 'var(--dashboard-accent-error)'
              : 'var(--dashboard-accent-warn)';

          return (
            <motion.div
              key={id}
              initial={{ opacity: 0, y: -10 }}
              animate={{ opacity: 1, y: 0 }}
              className="border-l-2 pl-3 py-2 cursor-pointer hover:bg-[var(--dashboard-bg)] transition-colors"
              style={{ borderColor }}
              onClick={() => setExpandedId(isExpanded ? null : id)}
            >
              <div className="flex items-center justify-between mb-1">
                <span className="font-mono text-xs text-[var(--dashboard-text-secondary)]">
                  {new Date(decision.ts).toLocaleTimeString()} · tick #{decision.tick} ·{' '}
                  {decision.source.toUpperCase()}
                </span>
                <span className="font-mono text-xs text-[var(--dashboard-accent-ok)]">
                  {decision.outcome === 'success' ? '✓' : decision.outcome === 'rejected' ? '✗' : '~'}
                </span>
              </div>
              <div className="text-xs text-[var(--dashboard-text-primary)] mb-2">
                "{decision.reasoning.substring(0, 80)}..."
              </div>
              <AnimatePresence>
                {isExpanded && (
                  <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: 'auto', opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    className="overflow-hidden"
                  >
                    <div className="mt-2 space-y-1">
                      {decision.actions.map((action, j) => (
                        <div key={j} className="text-xs font-mono text-[var(--dashboard-text-secondary)]">
                          · {action.type === 'scale' ? `scaled ${action.deployment}` : 'degradation'}{' '}
                          {action.from}→{action.to}
                        </div>
                      ))}
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </motion.div>
          );
        })}
      </div>
    </div>
  );
}
