# Design prompt — AI Graceful Degradation dashboard

Paste the section below into Claude Design / Figma Make.

---

## Product

Design a **real-time operator dashboard** for a microservices platform whose health is actively managed by an AI agent. The dashboard's job is to answer, at a glance:

1. **Is the system healthy?** (the overall Degradation Level)
2. **What's failing?** (per-service status + circuit breaker state)
3. **What is the AI doing about it?** (live decision log + the plan it's executing)
4. **Let me break it on purpose** (demo/failure-injection controls)

This is an **operator + demo tool**, not an end-user product. Prioritise information density, live data, and clear state changes over marketing polish. Think Datadog, Grafana, or a NASA mission-control console — not Stripe, Linear, or a landing page.

## Target user

- A developer or SRE running a demo to an audience
- A judge/reviewer watching the system react to injected failures in real time
- Expected viewing distance: a laptop screen shared over Zoom or projected on a wall

## Layout

**Single-page dashboard, no navigation, no login.** Desktop-first (min width 1280px). Responsive down to 1024px but not mobile.

Grid (12-column, 24px gutter):

```
┌────────────────────────────────────────────────────────────────────┐
│  HEADER (full width) — title, cluster name, last-update timestamp  │
├──────────────────────────────┬─────────────────────────────────────┤
│                              │                                     │
│  DEGRADATION BANNER          │  AI AGENT PANEL                     │
│  (8 cols, ~140px tall)       │  (4 cols, spans to bottom)          │
│                              │                                     │
├──────────────────────────────┤  - Current plan (card)              │
│                              │  - Decision log (scrolling list)    │
│  SERVICE HEALTH GRID         │  - Plan source: LLM vs rules badge  │
│  (8 cols, fills remaining)   │  - Cooldown timers                  │
│                              │                                     │
│  6 cards in a 3×2 grid       │                                     │
│                              │                                     │
├──────────────────────────────┤                                     │
│                              │                                     │
│  KAFKA / QUEUE STRIP         │                                     │
│  (8 cols, ~120px)            │                                     │
│                              │                                     │
├──────────────────────────────┴─────────────────────────────────────┤
│  FAILURE SIMULATOR (full width, ~80px, sticky to bottom)           │
└────────────────────────────────────────────────────────────────────┘
```

## Components

### 1. Header
- Left: product name "AI Graceful Degradation" in monospace, small "v0.1 · cluster: agd" subtitle
- Right: live clock + "last update 0.8s ago" indicator (green dot when < 3s, amber < 10s, red after)

### 2. Degradation Banner (hero of the page)
A large status bar that dominates the top. **Its colour and content change based on `degradation_level` (0–3):**

| Level | Label | Background | Text example |
|---|---|---|---|
| 0 | NORMAL | Deep green (#0a3d2a) | "All systems operating normally" |
| 1 | DEGRADED | Amber (#7a5a0a) | "1 service in fallback — product-service serving from cache" |
| 2 | CRITICAL | Orange (#8a3a0a) | "2 services impaired — orders queued to outbox" |
| 3 | EMERGENCY | Red (#7a1515), subtle pulsing | "Multi-service failure — accepting writes to Redis only" |

Inside the banner:
- Giant level number (0–3) on the left, 72pt, monospace
- Label + description in the middle
- On the right: small sparkline showing the last 5 minutes of degradation level

Animate transitions between levels (800ms cross-fade on colour, number flip animation).

### 3. Service Health Grid
Six cards, 3 across × 2 down. One card per service: `api-gateway`, `user-service`, `product-service`, `order-service`, `payment-service`, `ai-agent`.

Each card:
```
┌─────────────────────────────────┐
│ ● user-service              3/3 │   ← dot colour = status; ratio = ready/replicas
│                                 │
│  p95   45ms    CPU   34%        │   ← two-up metric row
│  err   0.1%    mem   61%        │
│                                 │
│  ┌─ BREAKER ─────────────────┐  │
│  │ ● CLOSED   0 failures     │  │   ← breaker pill
│  └───────────────────────────┘  │
│                                 │
│  ▂▃▃▄▅▄▃▂▂▃▄▅▇█▇▆▅▄           │   ← 60s request-rate sparkline
└─────────────────────────────────┘
```

Card states:
- **Healthy**: thin 1px border (#2a3040), dot green, everything calm
- **Degraded** (breaker half-open OR fallback active): amber border, small "FALLBACK: cache" tag top-right
- **Failing** (breaker open OR `ready < replicas`): red border, card shakes once on state-change, "FALLBACK: ..." tag red

Breaker pill colours: green (closed), amber (half-open), red (open, with pulsing ring).

### 4. Kafka / Queue Strip
Horizontal strip with two stacked bar charts:
- Top: consumer lag per topic (`orders`, `payments`) over the last 5 min
- Bottom: Redis outbox sizes (`orders:outbox`, `orders:pending`)

Use coloured blocks, not line charts — they read better at a glance on a projector.

### 5. AI Agent Panel (right column, spans the full height)

Three stacked sections:

**a) Current Plan card** (top, ~200px)
```
┌───────────────────────────────────────────────┐
│ 🤖 AI AGENT · tick #142                       │
│                                               │
│ ┌─ PLAN SOURCE ─┐    ┌─ COOLDOWN ──┐          │
│ │  LLM (claude) │    │  scale  23s │          │
│ └───────────────┘    │  degrade 0s │          │
│                      └─────────────┘          │
│                                               │
│ Next tick in 12s                              │
│                                               │
│ [▶ reasoning ▼]  (expandable accordion)       │
└───────────────────────────────────────────────┘
```

Plan-source badge colour: purple for LLM, grey for rules-based fallback. The rules-based badge should have a small "⚠ LLM unavailable" tooltip when active.

**b) Action Queue** (middle, ~160px)
List of actions in the current plan, e.g.:
```
  scale product-service  1 → 3    [executing...]
  scale order-service    2 → 4    [queued]
  set degradation level  1 → 2    [done ✓]
```

**c) Decision Log** (bottom, fills remaining height, scrollable)
Reverse-chronological list of past decisions. Each entry:
```
┌───────────────────────────────────────────────┐
│ 14:32:07 · tick #141 · LLM              ✓     │
│                                               │
│ "product-service p95 latency breached 500ms   │
│  threshold; scaling up to absorb load."       │
│                                               │
│ · scaled product-service 1→2                  │
│ · degradation: 0 (unchanged)                  │
└───────────────────────────────────────────────┘
```
- Successful decisions: left border green
- Rejected-by-validator: left border red, show reason
- LLM fallback to rules: left border amber

Keep the last 20 visible; "Load more" at the bottom.

### 6. Failure Simulator (sticky bottom bar)
A row of buttons for the demo operator. Style as an ops console, not a consumer UI.

```
[ ⚠ KILL: user | product | order | payment | kafka | postgres ]
[ ⟳ RESTORE ALL ]   [ ⚡ LOAD SPIKE (k6) ]   [ ⏸ PAUSE AI AGENT ]
```

- "Kill" buttons: dark background, red border on hover, confirm with a 1-second hold-to-activate (prevent misclicks during demos)
- "Restore all" button: green
- Active kills should show a small red dot next to the button label

## Visual style

- **Dark theme only.** This will be on a projector; light theme washes out.
- **Background**: #0b0f17 (near-black, slight blue)
- **Surface**: #131822 (cards)
- **Border**: #1f2633 default, state colours override
- **Text**: #e6ebf5 primary, #8a94a6 secondary, #4a5366 tertiary
- **Accent**: #5c9cff (info/links), #3ecf8e (ok), #e8b84a (warn), #ef5454 (error), #a78bfa (AI/LLM)
- **Typography**:
  - UI: Inter or system-ui (14px base, 13px dense areas)
  - Numeric + code: JetBrains Mono (14px)
  - Headline numbers in the banner: JetBrains Mono, 72pt
- **Motion**: everything 200ms ease-out. Degradation level transition 800ms. Incoming decision-log entries slide in from top, 300ms.
- **No shadows.** Use borders to separate surfaces. Shadows look soft — this is an ops tool.
- **Rounded corners**: 6px on cards, 4px on pills, 0 on buttons and the banner (keep it sharp).

## Data shapes the design should accommodate

The design should be rendered against realistic data. Include these sample payloads in the mock:

```json
// GET /status (from api-gateway)
{
  "degradation_level": 1,
  "breakers": {
    "users":    {"state": "closed",    "failures": 0},
    "products": {"state": "open",      "failures": 5},
    "orders":   {"state": "half_open", "failures": 2},
    "payments": {"state": "closed",    "failures": 0}
  },
  "fallbacks_active": ["products"]
}
```

```json
// GET /status (from ai-agent)
{
  "tick": 142,
  "last_plan": {
    "source": "llm",
    "reasoning": "product-service p95 breached 500ms threshold...",
    "actions": [
      {"type": "scale", "deployment": "product-service", "from": 1, "to": 3, "status": "executing"},
      {"type": "degrade", "from": 0, "to": 1, "status": "done"}
    ]
  },
  "cooldowns": {"scale": 23, "degrade": 0},
  "next_tick_seconds": 12
}
```

```json
// GET /decisions?limit=20
[
  {
    "ts": "2025-04-24T14:32:07Z",
    "tick": 141,
    "source": "llm",
    "reasoning": "...",
    "actions": [...],
    "outcome": "success"   // "success" | "rejected" | "partial"
  },
  ...
]
```

```json
// Per-service metrics (derived from Prometheus by the frontend)
{
  "name": "user-service",
  "replicas": 3,
  "ready": 3,
  "p95_ms": 45,
  "err_rate": 0.001,
  "cpu_pct": 34,
  "mem_pct": 61,
  "rps_60s": [12, 14, 15, 15, 18, 22, 25, ...]
}
```

## States to design (must include in the output)

Produce the dashboard in **four snapshots** showing how it looks over the course of a demo:

1. **Baseline** — level 0, all services green, decision log mostly idle ticks
2. **Product-service failure** — level 1, product card red, breaker open, AI agent proposing a scale-up, "FALLBACK: cache" tag visible
3. **Load spike mid-response** — level 2, multiple cards amber, HPA scaling the gateway (replicas 2→5 visible on the gateway card), AI agent executing a multi-action plan, Kafka lag spiking
4. **Recovery** — level back to 0 with a faint trail in the sparkline showing the last 5 min of chaos, "recovered 34s ago" toast

## Micro-interactions

- **Hover on a service card** → reveals a "kill" chip in the top-right corner
- **Click a decision-log entry** → expands to show the full observation JSON and plan JSON side-by-side (monospace, syntax-highlighted)
- **Click the degradation banner** → shows a tooltip with the formula ("derived from: 1 open breaker, 0 critical services")
- **Hold-to-activate on Kill buttons** → radial progress ring fills over 1s before firing
- **Plan-source flip (LLM→rules)** → subtle amber pulse on the badge for 3s

## Accessibility

- WCAG AA contrast on all text
- Don't rely on colour alone — state dots always paired with a word ("CLOSED", "OPEN")
- Keyboard navigation for kill buttons; `Esc` cancels hold-to-activate

## Out of scope

- User auth
- Historical views beyond 5 minutes
- Mobile layout
- Charts beyond sparklines + bar strips (no complex Grafana panels — that's Grafana's job; link to Grafana from the header)

## Deliverables requested

1. The four state snapshots above, as high-fidelity screens
2. A component library page showing every atom: buttons, cards, pills, breaker indicators, decision-log entries
3. A short Figma/Design doc note calling out any decisions you made where the brief was ambiguous
