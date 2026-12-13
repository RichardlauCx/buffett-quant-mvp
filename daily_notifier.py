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
    stamp = close.index[-1].date().isoformat()
    body = ("Buffett Quant MVP — Daily Research Brief (" + stamp + ")\n\n"
            "Research signal only; not an order or investment recommendation.\n"
            + table.to_string(index=False, formatters={
                "Close": lambda x: f"${x:,.2f}",
                "120D momentum": lambda x: f"{x:.1%}",
                "60D high drawdown": lambda x: f"{x:.1%}",
                "20D ann. vol": lambda x: f"{x:.1%}",
                "Vol percentile": lambda x: f"{x:.0%}" if pd.notna(x) else "n/a"}) +
            "\n\nRules: close > 120D SMA and 120D momentum > -5%; enhancement at 60D drawdown <= -8% or 20D volatility percentile >= 65%.\n"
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
