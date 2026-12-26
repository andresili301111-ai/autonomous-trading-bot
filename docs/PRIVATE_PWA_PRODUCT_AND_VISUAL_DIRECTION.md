# Private PWA Product & Visual Direction

Status: approved product direction; initial interface implementation is in progress.

## Product decision

- Replace Telegram as the product interface with one installable, responsive PWA.
- Supported form factors: iPhone, Android, desktop browsers.
- Single-user private access only; no public registration or guest mode.
- Telegram is not part of the target product.
- Keep the Python research/trading core separate from the web presentation layer.

## Visual direction

The approved visual reference is the dark, compact trading dashboard concept selected by the owner:
- near-black and graphite surfaces;
- restrained antique-gold accents on black and graphite surfaces;
- high information density with clear hierarchy;
- precise typography, thin separators, carefully tuned spacing;
- original cosmic/space atmosphere used as a subtle environmental layer, not as decoration competing with market information;
- animated data streams, particles, and telemetry paths that imply live system activity without pretending that illustrative motion is real market data.

This is a bespoke design brief, not permission to install or imitate a generic dashboard template.

## Non-negotiable design rules

1. Do not start from a purchased dashboard template, generic admin kit, boilerplate visual system, or AI-looking stock layout.
2. Do not copy another trading product's screen composition. Build a distinct visual language and bespoke layouts for this product.
3. Do not add decorative metrics, fabricated prices, fake uptime, or sample trading activity to production views. Empty, disconnected, stale, and unavailable states must be explicit.
4. Prioritize legibility, keyboard access, responsive behavior, and fast scanning over visual spectacle.
5. Motion must communicate state or data flow. Avoid continuous distracting movement, flashing, and excessive parallax.
6. Respect prefers-reduced-motion; provide a low-motion/static presentation.
7. Do not render live-like animated market data unless it is backed by an actual timestamped data stream.
8. Keep mobile layouts purpose-designed, not merely a squeezed desktop grid.

## Core visual language

- Base: deep black / graphite with layered tonal surfaces, not bright cards on a white canvas.
- Accent: muted gold for navigation, selection and primary highlights; neutral gray for secondary states; warning and danger colors only for actual faults and risk events.
- Warning and danger colors reserved for actual risk states and system faults.
- Cosmic atmosphere: restrained starfield/depth gradient and subtle orbital/data-flow motifs, ideally canvas/WebGL only if performance and accessibility budgets permit.
- Data motion: custom SVG/canvas paths, low-amplitude particle drift, signal pulses, and state transitions. Motion should stop or simplify when the relevant view is inactive.
- Components should be purpose-designed from the product's actual workflows, not assembled from a generic component gallery.

## Information architecture

1. Overview: engine health, data freshness, account/equity only when connected, active strategy version, positions, orders, risk state, recent events.
2. Market: selected instruments, price/market data, charting and feed health.
3. Strategies: immutable version history, configuration provenance, research status, approval state.
4. Risk: independent risk service state, limits, utilization, drawdown, kill switch, audit trail.
5. Execution: order lifecycle, acknowledgements, partial fills, rejects, reconciliation.
6. Research: backtests, walk-forward results, out-of-sample reports, comparisons.
7. Logs & diagnostics: timestamped events, connectivity, errors, service health.
8. Settings & security: single-user identity, sessions/devices, MFA, revocation.

Navigation may adapt by viewport, but information architecture and terminology must remain consistent.

## Data integrity and safety

- Clearly distinguish LIVE, PAPER, BACKTEST, DISCONNECTED, STALE, and NOT CONFIGURED states.
- Display timestamps and source/venue context for market data.
- Never imply that a visual animation is evidence of a connected feed.
- All control actions require server-side authorization and deterministic validation.
- Browser code must never receive exchange API secrets.
- Risk controls remain independent of strategy/LLM behavior.
- Kill switch and critical controls must be accessible, confirmed appropriately, and fully audited.

## Motion and performance acceptance

- Use transform/opacity animation where possible.
- Avoid expensive full-screen blur, heavy WebGL, or particle effects on low-power mobile devices.
- Pause decorative animation when the app is backgrounded.
- Support reduced motion and a static fallback.
- Maintain responsive interaction and readable chart labels at mobile widths.
- Animation must never obscure values, alerts, order state, or risk controls.

## Implementation boundary

The current repository is a Python-first research/backtesting framework. The README and architecture documentation explicitly state that there is no broker connection or live order routing. Therefore this document establishes the approved product and visual direction only; it does not claim that a PWA, authentication, backend API, exchange execution, or deployment already exists.

Before implementing the frontend, audit the repository and deployment state, then choose a frontend/backend integration boundary that preserves the existing Python core and its safety constraints.
