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

At least one channel must be configured. Never commit credentials to this repository.

## Strategy outline

- Trend gate: adjusted close above 120-day SMA and 120-day momentum greater than -5%.
- Enhancement trigger: drawdown from 60-day high at or below -8%, OR 20-day annualized realized volatility at/above its trailing percentile threshold.
- Eligible names receive equal-weight base allocations; enhancement is capped by the per-name limit.
- Total equity exposure is capped (default 90%); residual capital is modeled as cash earning the user-entered annual rate.
- Backtest signals are shifted one session (T+1) before returns are applied; turnover incurs the configured one-way cost assumption.
- Benchmark is equal-weight buy-and-hold from inception and does not include strategy turnover costs.

## Limitations

The trend gate is a technical proxy, not a fundamental quality or intrinsic-value model. Backtests are assumption-sensitive and do not guarantee future results. Yahoo Finance data and option quotes may be delayed, incomplete, or unavailable. Put metrics are simple gross estimates and ignore fees, taxes, early assignment, broker rules, and execution quality. The app does not connect to a broker or place orders.
