"""Append-only paper-trading ledger. Simulated fills only; no broker routing."""
from __future__ import annotations
import os
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Column, DateTime, Float, Integer, MetaData, String, Table, UniqueConstraint, create_engine, insert, select
from sqlalchemy.engine import Engine

metadata = MetaData()
accounts = Table("paper_accounts", metadata,
    Column("account_id", String(80), primary_key=True), Column("market", String(12), nullable=False),
    Column("currency", String(8), nullable=False), Column("initial_cash", Float, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False))
fills = Table("paper_fills", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True), Column("account_id", String(80), nullable=False, index=True),
    Column("idempotency_key", String(100), nullable=False), Column("symbol", String(40), nullable=False),
    Column("side", String(4), nullable=False), Column("quantity", Float, nullable=False), Column("price", Float, nullable=False),
    Column("fee", Float, nullable=False), Column("currency", String(8), nullable=False),
    Column("filled_at", DateTime(timezone=True), nullable=False), Column("note", String(500), nullable=False, default=""),
    UniqueConstraint("account_id", "idempotency_key", name="uq_paper_fill_idempotency"))

def make_engine(database_url: Optional[str] = None) -> Engine:
    url = database_url or os.getenv("DATABASE_URL")
    if url:
        if url.startswith("postgres://"): url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"): url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return create_engine(url, pool_pre_ping=True, future=True)
    path = os.getenv("PAPER_LEDGER_SQLITE_PATH", "paper_ledger.db")
    return create_engine(f"sqlite:///{path}", future=True, connect_args={"check_same_thread": False})

class PaperLedger:
    def __init__(self, engine: Engine):
        self.engine = engine
        metadata.create_all(engine)

    def ensure_account(self, account_id: str, market: str, currency: str, initial_cash: float):
        if not account_id or not market or not currency or initial_cash <= 0:
            raise ValueError("Account, market, currency and positive initial cash are required.")
        with self.engine.begin() as conn:
            row = conn.execute(select(accounts).where(accounts.c.account_id == account_id)).mappings().first()
            if row is None:
                conn.execute(insert(accounts).values(account_id=account_id, market=market, currency=currency,
                    initial_cash=float(initial_cash), created_at=datetime.now(timezone.utc)))
            elif row["market"] != market or row["currency"] != currency:
                raise ValueError("An account's market and currency cannot be changed.")
        return self.account(account_id)

    def account(self, account_id: str):
        with self.engine.connect() as conn:
            row = conn.execute(select(accounts).where(accounts.c.account_id == account_id)).mappings().first()
        if row is None: raise KeyError(f"Paper account not found: {account_id}")
        return dict(row)

    def place_fill(self, account_id: str, *, idempotency_key: str, symbol: str, side: str,
                   quantity: float, price: float, fee: float = 0.0, note: str = ""):
        side, symbol = side.upper(), symbol.strip().upper()
        if side not in {"BUY", "SELL"}: raise ValueError("Side must be BUY or SELL.")
        if not symbol or not idempotency_key: raise ValueError("Symbol and idempotency key are required.")
        if quantity <= 0 or price <= 0 or fee < 0: raise ValueError("Quantity and price must be positive; fee cannot be negative.")
        account = self.account(account_id)
        with self.engine.begin() as conn:
            existing = conn.execute(select(fills).where(fills.c.account_id == account_id,
                fills.c.idempotency_key == idempotency_key)).mappings().first()
            if existing: return {"duplicate": True, "fill": dict(existing)}
            history = conn.execute(select(fills).where(fills.c.account_id == account_id).order_by(fills.c.id)).mappings().all()
            cash, held = float(account["initial_cash"]), 0.0
            for item in history:
                signed = float(item["quantity"]) * (1 if item["side"] == "BUY" else -1)
                cash -= signed * float(item["price"]) + float(item["fee"])
                if item["symbol"] == symbol: held += signed
            signed_qty = float(quantity) if side == "BUY" else -float(quantity)
            if cash - signed_qty * float(price) - float(fee) < -1e-8:
                raise ValueError(f"Insufficient cash. Available: {cash:,.2f} {account['currency']}.")
            if side == "SELL" and quantity > held + 1e-9:
                raise ValueError(f"Insufficient position. Available: {held:g} shares.")
            conn.execute(insert(fills).values(account_id=account_id, idempotency_key=idempotency_key,
                symbol=symbol, side=side, quantity=float(quantity), price=float(price), fee=float(fee),
                currency=account["currency"], filled_at=datetime.now(timezone.utc), note=note[:500]))
        return {"duplicate": False, "fill": None}

    def snapshot(self, account_id: str, market_prices: Optional[dict[str, float]] = None):
        account = self.account(account_id)
        with self.engine.connect() as conn:
            history = conn.execute(select(fills).where(fills.c.account_id == account_id).order_by(fills.c.id)).mappings().all()
        cash, realized, positions = float(account["initial_cash"]), 0.0, {}
        for item in history:
            symbol, qty, price, fee = item["symbol"], float(item["quantity"]), float(item["price"]), float(item["fee"])
            pos = positions.setdefault(symbol, {"quantity": 0.0, "average_cost": 0.0})
            if item["side"] == "BUY":
                new_qty = pos["quantity"] + qty
                pos["average_cost"] = (pos["quantity"] * pos["average_cost"] + qty * price + fee) / new_qty
                pos["quantity"] = new_qty
                cash -= qty * price + fee
            else:
                realized += qty * (price - pos["average_cost"]) - fee
                pos["quantity"] -= qty
                cash += qty * price - fee
        holdings, unrealized, market_value = [], 0.0, 0.0
        for symbol, pos in positions.items():
            qty = pos["quantity"]
            if qty <= 1e-9: continue
            mark = float((market_prices or {}).get(symbol, pos["average_cost"]))
            value, pnl = qty * mark, qty * (mark - pos["average_cost"])
            market_value += value; unrealized += pnl
            holdings.append({"symbol": symbol, "quantity": qty, "average_cost": pos["average_cost"],
                "mark_price": mark, "market_value": value, "unrealized_pnl": pnl})
        return {"account": account, "cash": cash, "market_value": market_value, "nav": cash + market_value,
            "realized_pnl": realized, "unrealized_pnl": unrealized, "positions": holdings, "fill_count": len(history)}

    def recent_fills(self, account_id: str, limit: int = 50):
        with self.engine.connect() as conn:
            rows = conn.execute(select(fills).where(fills.c.account_id == account_id).order_by(fills.c.id.desc()).limit(limit)).mappings().all()
        return [dict(row) for row in rows]
