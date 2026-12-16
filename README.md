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
- Deploy the root `app.py` on Streamlit Community Cloud using this repository and the `main` branch. Streamlit assigns the final app URL during deployment; it cannot be reliably inferred from the repository name.


## Product direction

The confirmed roadmap is a global, balanced research and paper-trading platform with a moderate-risk profile and no broker connection. See [Product Architecture](docs/PRODUCT_ARCHITECTURE.md) for the module plan, rollout sequence, guardrails and current limitations.

The initial global symbol registry includes common Yahoo Finance suffix conventions for the US, Canada, UK, Germany, France, Japan, Hong Kong, Shanghai and Shenzhen. This is symbol normalization only; each market still requires independent validation of price coverage, corporate actions, FX, calendars and data freshness. Run deterministic tests with:

```bash
python -m unittest discover -s tests -v
```


## Administrator access

The Streamlit app uses one administrator account and fails closed until credentials are configured. Credentials must be stored only in Streamlit Community Cloud Secrets, never in Git.

In **App settings → Secrets**, configure:

```toml
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD_HASH = "paste-a-generated-hash-here"
AUTH_SESSION_TTL_SECONDS = "43200"
```

Generate a salted PBKDF2-HMAC-SHA256 hash locally:

```bash
python -c "from getpass import getpass; from auth import hash_password; print(hash_password(getpass('New admin password: ')))"
```

Use a unique password with at least 14 characters. Keep the plaintext password in a password manager; paste only the generated hash into Streamlit Secrets. The app supports one administrator, not multi-user accounts or role management. This app-level login does not replace restricting access to the Streamlit deployment and GitHub repository.
