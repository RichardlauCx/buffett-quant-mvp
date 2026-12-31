# Buffett Quant MVP

Research-only Streamlit dashboard for a trend-filtered equity basket, portfolio exposure controls, a cash sleeve, allocation sizing, and an optional cash-secured put chain viewer.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Daily notifications

GitHub Actions runs `daily_notifier.py` on a weekday schedule. The cron is UTC and shifts by one hour relative to New York across daylight-saving transitions. Add repository Actions secrets:

- `SMTP_USER`: sender email address
- `SMTP_PASS`: SMTP authorization code (not mailbox password)
- `RECIPIENT_EMAIL`: destination email
- Optional `SERVERCHAN_SENDKEY` for Server酱
- Optional `WECOM_WEBHOOK_URL` for a WeCom group bot

At least one channel must be configured for delivery. If none are configured, the scheduled workflow skips delivery without reporting a false send failure. Never commit credentials to this repository.

## Strategy outline

- Trend gate: adjusted close above 120-day SMA and 120-day momentum greater than -5%.
- Enhancement trigger: drawdown from 60-day high at or below -8%, OR 20-day annualized realized volatility at/above its trailing percentile threshold.
- Eligible names receive equal-weight base allocations; enhancement is capped by the per-name limit.
- Total equity exposure is capped (default 90%); residual capital is modeled as cash earning the user-entered annual rate.
- Backtest signals are shifted one session (T+1) before returns are applied; turnover incurs the configured one-way cost assumption.
- Benchmark is equal-weight buy-and-hold from inception and does not include strategy turnover costs.

## Limitations

The trend gate is a technical proxy, not a fundamental quality or intrinsic-value model. Backtests are assumption-sensitive and do not guarantee future results. Yahoo Finance data and option quotes may be delayed, incomplete, or unavailable. Put metrics are simple gross estimates and ignore fees, taxes, early assignment, broker rules, and execution quality. The app does not connect to a broker or place orders.


## Data quality and deployment notes

- Market data is sourced from Yahoo Finance and is not guaranteed to be real-time.
- The dashboard does not forward-fill missing daily prices; it excludes symbols with insufficient history/coverage or a latest observation more than seven calendar days behind the latest available date.
- Option-chain candidates are research-only. Bid/ask spread and volume/open-interest checks are basic filters, not proof of executable liquidity.
- The scheduled notifier refuses to send when the latest US market observation is more than four calendar days old; option DTE is computed using the New York calendar date.
- Deploy the root `app.py` on Streamlit Community Cloud using this repository and the `main` branch. Streamlit assigns the final app URL during deployment; it cannot be reliably inferred from the repository name.


## Product direction

The confirmed roadmap is a global, balanced research and paper-trading platform with a moderate-risk profile and no broker connection. See [Product Architecture](docs/PRODUCT_ARCHITECTURE.md) for the module plan, rollout sequence, guardrails and current limitations.

The initial global symbol registry includes common Yahoo Finance suffix conventions for the US, Canada, UK, Germany, France, Japan, Hong Kong, Shanghai and Shenzhen. This is symbol normalization only; each market still requires independent validation of price coverage, corporate actions, FX, calendars and data freshness. Run deterministic tests with:

```bash
python -m unittest discover -s tests -v
```


## Global market selector (current MVP scope)

The dashboard now lets you select one market per backtest and normalizes common Yahoo Finance ticker suffixes for the supported registry. Portfolio prices and the simulated cash balance are denominated in that selected market's local currency. Cross-market portfolios, FX conversion, FX P&L and FX risk are not implemented yet. The options-chain view is currently US-only. A market suffix registry is not evidence that all symbols or feeds are available or sufficiently reliable.

## Backtest engine and validation

Portfolio calculations live in the provider-independent `strategy_engine.py` module. Deterministic tests cover next-session signal application, exposure caps, transaction-cost impact, fixed-share buy-and-hold benchmark construction and incomplete price-panel rejection. GitHub Actions compiles the Python sources and runs the test suite on pushes to the default branch.

## Persistent paper account

The app includes a password-gated simulated trading ledger. It records user-entered simulated fills only; it does not connect to a broker or place live orders.

For a hosted deployment, configure these Streamlit secrets (never commit them to Git):
- `APP_PASSWORD`: private access password for the paper account.
- `DATABASE_URL`: PostgreSQL connection string for durable storage (the driver is psycopg 3).
- `PAPER_ACCOUNT_ID`: optional account namespace; defaults to `owner`. Each market gets a separate account and currency.

The ledger is append-only and enforces idempotency keys, cash sufficiency, no short sales, and immutable market/currency per account. It reports cash, holdings, realized/unrealized P&L and recent fills. Initial cash is set only when an account is first created; changing the sidebar capital later does not reset the account.

**Important:** the app intentionally keeps online paper-account writes disabled unless both `APP_PASSWORD` and a PostgreSQL `DATABASE_URL` are configured. Local SQLite is available to developers, but must not be treated as durable storage on ephemeral cloud hosting. Keep the deployed app private and do not share the access password.
