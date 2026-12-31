import os
import smtplib
from email.message import EmailMessage

import numpy as np
import pandas as pd
import requests
import yfinance as yf

TICKERS = [x.strip() for x in os.getenv("TICKERS", "MSFT,AAPL,COST,UNH,V,JPM,BRK-B").split(",") if x.strip()]

def main():
    raw = yf.download(TICKERS, period="2y", auto_adjust=True, progress=False, threads=True)
    if raw.empty:
        raise RuntimeError("No market data returned; refusing to send an empty report.")
    close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]].rename(columns={"Close": TICKERS[0]})
    if isinstance(close, pd.Series):
        close = close.to_frame()
    close = close.sort_index().ffill()
    latest_session = pd.Timestamp(close.index[-1]).date()
    new_york_today = pd.Timestamp.now(tz="America/New_York").date()
    if (new_york_today - latest_session).days > 4:
        raise RuntimeError(
            f"Latest market data is stale ({latest_session}); refusing to send an outdated signal."
        )
    rows = []
    for symbol in close.columns:
        p = close[symbol].dropna()
        if len(p) < 130:
            continue
        ret = p.pct_change()
        ma = p.rolling(120).mean().iloc[-1]
        momentum = p.pct_change(120).iloc[-1]
        drawdown = p.iloc[-1] / p.rolling(60).max().iloc[-1] - 1
        vol20 = ret.rolling(20).std() * np.sqrt(252)
        vol_rank = vol20.rolling(252, min_periods=60).apply(lambda x: pd.Series(x).rank(pct=True).iloc[-1]).iloc[-1]
        trend = p.iloc[-1] > ma and momentum > -0.05
        boost = drawdown <= -0.08 or (pd.notna(vol_rank) and vol_rank >= 0.65)
        rows.append({"Ticker": symbol, "Close": p.iloc[-1], "120D momentum": momentum,
                     "60D high drawdown": drawdown, "20D ann. vol": vol20.iloc[-1],
                     "Vol percentile": vol_rank, "Trend": "PASS" if trend else "WAIT",
                     "Enhancement": "TRIGGER" if boost else "NO"})
    if not rows:
        raise RuntimeError("Insufficient valid history for all symbols.")
    table = pd.DataFrame(rows)
    # Research-only candidate scan: 25-50 DTE, roughly 8% OTM, basic liquidity/spread checks.
    put_lines = []
    for row in rows:
        if row["Trend"] != "PASS" or row["Enhancement"] != "TRIGGER":
            continue
        symbol, spot = row["Ticker"], float(row["Close"])
        try:
            chain = yf.Ticker(symbol)
            candidates = []
            for expiry in chain.options:
                dte = (pd.Timestamp(expiry).date() - pd.Timestamp.now(tz="America/New_York").date()).days
                if not 25 <= dte <= 50:
                    continue
                puts = chain.option_chain(expiry).puts.copy()
                if puts.empty:
                    continue
                puts["mid"] = (puts["bid"] + puts["ask"]) / 2
                puts["spread_pct"] = (puts["ask"] - puts["bid"]) / puts["mid"].replace(0, np.nan)
                puts = puts[(puts["strike"] >= spot * 0.90) & (puts["strike"] <= spot * 0.94)]
                puts = puts[(puts["bid"] > 0) & (puts["ask"] >= puts["bid"]) & (puts["spread_pct"] <= 0.25)]
                puts = puts[(puts["volume"].fillna(0) > 0) | (puts["openInterest"].fillna(0) > 0)]
                if not puts.empty:
                    puts["expiry"] = expiry
                    puts["dte"] = dte
                    candidates.append(puts)
            if candidates:
                opts = pd.concat(candidates, ignore_index=True)
                opts["otm_pct"] = (opts["strike"] / spot - 1) * 100
                opts["cash_collateral"] = opts["strike"] * 100
                opts["premium_per_contract"] = opts["mid"] * 100
                opts["gross_annualized_pct"] = opts["mid"] / opts["strike"] * 365 / opts["dte"] * 100
                best = opts.sort_values(["spread_pct", "dte"]).iloc[0]
                put_lines.append(f"{symbol}: exp {best['expiry']}, {int(best['dte'])} DTE, strike ${best['strike']:.2f}, mid ${best['mid']:.2f}, collateral ${best['cash_collateral']:,.0f}, gross simple annualized {best['gross_annualized_pct']:.1f}%")
            else:
                put_lines.append(f"{symbol}: no candidate passed the basic quote/liquidity filters.")
        except Exception as exc:
            put_lines.append(f"{symbol}: option chain unavailable ({type(exc).__name__}).")
    put_section = "\n\nPut candidates (research only; verify live quotes manually):\n" + ("\n".join(put_lines) if put_lines else "No enhanced trend-pass names today.")
    stamp = close.index[-1].date().isoformat()
    body = ("Buffett Quant MVP — Daily Research Brief (" + stamp + ")\n\n"
            "Research signal only; not an order or investment recommendation.\n"
            + table.to_string(index=False, formatters={
                "Close": lambda x: f"${x:,.2f}",
                "120D momentum": lambda x: f"{x:.1%}",
                "60D high drawdown": lambda x: f"{x:.1%}",
                "20D ann. vol": lambda x: f"{x:.1%}",
                "Vol percentile": lambda x: f"{x:.0%}" if pd.notna(x) else "n/a"}) +
            "\n\nRules: close > 120D SMA and 120D momentum > -5%; enhancement at 60D drawdown <= -8% or 20D volatility percentile >= 65%." + put_section + "\n"
            "No broker connection or automated orders. Quotes and signals may be delayed.")
    subject = "Buffett Quant Daily Brief — " + stamp
    sent = []
    user, password, recipient = os.getenv("SMTP_USER"), os.getenv("SMTP_PASS"), os.getenv("RECIPIENT_EMAIL")
    if user and password and recipient:
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, user, recipient
        msg.set_content(body)
        with smtplib.SMTP_SSL(os.getenv("SMTP_HOST", "smtp.qq.com"), int(os.getenv("SMTP_PORT", "465")), timeout=30) as smtp:
            smtp.login(user, password)
            smtp.send_message(msg)
        sent.append("email")
    key = os.getenv("SERVERCHAN_SENDKEY")
    if key:
        response = requests.post(f"https://sctapi.ftqq.com/{key}.send", data={"title": subject, "desp": body}, timeout=30)
        response.raise_for_status()
        if response.json().get("code") != 0:
            raise RuntimeError("ServerChan rejected the notification.")
        sent.append("ServerChan")
    webhook = os.getenv("WECOM_WEBHOOK_URL")
    if webhook:
        response = requests.post(webhook, json={"msgtype": "text", "text": {"content": body[:4000]}}, timeout=30)
        response.raise_for_status()
        if response.json().get("errcode", 0) != 0:
            raise RuntimeError("WeCom rejected the notification.")
        sent.append("WeCom")
    if not sent:
        raise RuntimeError("Configure email or ServerChan/WeCom secrets before running.")
    print(f"Generated report for {stamp}; delivered via {', '.join(sent)}.")

if __name__ == "__main__":
    main()
