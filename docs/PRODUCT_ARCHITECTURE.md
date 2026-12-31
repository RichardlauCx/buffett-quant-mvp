# Global Balanced Paper Platform — Product Architecture

## Confirmed product profile

| Dimension | Decision |
|---|---|
| Strategy | Balanced: business quality + valuation + quantitative signals + options research |
| Market scope | Global |
| Trading mode | Paper trading only |
| Risk profile | Moderate |
| Broker | None |
| Base currency | USD initially; local-currency accounting must be preserved |

## Product principles

1. Research before execution: no live brokerage connection or real order routing.
2. Evidence before scores: missing, stale, or incomparable fundamentals remain unavailable, never silently converted to zero.
3. Point-in-time correctness: backtests cannot use financial statements before their public release dates.
4. Currency awareness: local prices and base-currency valuation are separate; FX observations require timestamps and source labels.
5. Risk before return: position, sector, gross exposure, turnover and drawdown controls are first-class rules.
6. Provider independence: data providers sit behind adapters so providers can be replaced without rewriting strategy logic.

## Application modules

- Portfolio: paper NAV, cash, positions, realized/unrealized P&L, currency exposure and benchmark.
- Research: quality, profitability, balance-sheet strength, cash-flow conversion, dilution, valuation and business notes.
- Strategy Lab: factor weights, universe filters, rebalance rules, walk-forward and out-of-sample tests.
- Paper Trading: order intents, simulated fills, cash/position ledger, trade journal and reproducible snapshots.
- Options Lab: chain observations, spread/liquidity checks, collateral, assignment and downside scenarios.
- Risk & Intelligence: concentration, correlation, volatility, drawdown, exposure and daily research brief.

## Global market rollout

The initial symbol registry covers common Yahoo Finance suffix conventions for US, Canada, UK, Germany, France, Japan, Hong Kong, Shanghai and Shenzhen listings. This is a symbol-format registry, not a guarantee of data coverage. Each instrument must retain exchange, local currency, timezone, provider symbol and last-observed timestamp.

Rollout order:
1. US equities as the first fully validated end-to-end market.
2. Canada, UK, Germany, France, Japan and Hong Kong after per-market data-quality checks.
3. Shanghai and Shenzhen listings after validating ticker mapping, corporate actions, calendars and data availability.
4. Additional asset classes only after equity accounting and FX conversion are tested.

## Moderate-risk simulation defaults

Initial guardrails in `platform_config.py` are policy defaults, not optimized trading parameters:
- maximum single position: 10% of NAV;
- maximum sector exposure: 30%;
- maximum gross exposure: 90%;
- maximum open positions: 20;
- maximum daily turnover: 25%;
- drawdown warning: 10%; halt new simulated entries at 20%.

The platform must display breaches and block simulated orders that violate hard limits. Users can later change policy through an explicit settings workflow with an audit trail.

## Critical engineering requirements before production claims

- Persistent paper ledger with immutable order/fill events and restart-safe storage.
- FX conversion and multi-currency cash accounting.
- Exchange calendars, local holidays and timezone-aware market sessions.
- Corporate actions, dividends, splits, delistings and symbol changes.
- Point-in-time fundamentals and survivorship-bias controls.
- Benchmark methodology consistent with dividends, currency and trading calendar.
- Unit tests plus deterministic integration tests; no network-dependent tests in CI.
- Data provider provenance, timestamp, coverage and staleness surfaced in the UI.

## Current limitations

The Streamlit research MVP now exposes a single-market selector using the common Yahoo Finance suffix registry. Each run is denominated in the selected market's local currency; cross-market portfolios and FX conversion/risk are not implemented. The options-chain view remains US-only. The data feed is still Yahoo Finance and market coverage has not been independently validated. The deterministic portfolio engine is separated from the UI and covered by CI tests. An append-only simulated fill ledger now supports SQLite for local development and PostgreSQL through DATABASE_URL for durable hosting. Hosted paper-account writes remain disabled until both APP_PASSWORD and a persistent PostgreSQL DATABASE_URL are configured. Fundamental scoring, point-in-time data and broker execution remain unimplemented. Broker remains `none`.
