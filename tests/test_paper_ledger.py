import unittest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from paper_ledger import PaperLedger

class PaperLedgerTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        self.ledger = PaperLedger(engine)
        self.ledger.ensure_account("test", "US", "USD", 10_000)

    def test_buy_sell_cash_and_pnl(self):
        self.ledger.place_fill("test", idempotency_key="b1", symbol="AAPL", side="BUY", quantity=10, price=100, fee=1)
        self.ledger.place_fill("test", idempotency_key="s1", symbol="AAPL", side="SELL", quantity=4, price=120, fee=1)
        snap = self.ledger.snapshot("test", {"AAPL": 110})
        self.assertAlmostEqual(snap["cash"], 9_279)
        self.assertAlmostEqual(snap["realized_pnl"], 78.6)
        self.assertAlmostEqual(snap["unrealized_pnl"], 39.6)
        self.assertAlmostEqual(snap["nav"], 9_978.6)

    def test_idempotency(self):
        self.ledger.place_fill("test", idempotency_key="same", symbol="AAPL", side="BUY", quantity=1, price=100)
        result = self.ledger.place_fill("test", idempotency_key="same", symbol="AAPL", side="BUY", quantity=1, price=100)
        self.assertTrue(result["duplicate"])
        self.assertEqual(self.ledger.snapshot("test")["fill_count"], 1)

    def test_insufficient_cash(self):
        with self.assertRaisesRegex(ValueError, "Insufficient cash"):
            self.ledger.place_fill("test", idempotency_key="big", symbol="NVDA", side="BUY", quantity=1000, price=100)

    def test_cannot_short_or_oversell(self):
        with self.assertRaisesRegex(ValueError, "Insufficient position"):
            self.ledger.place_fill("test", idempotency_key="sell", symbol="MSFT", side="SELL", quantity=1, price=100)

    def test_currency_and_market_are_immutable(self):
        with self.assertRaisesRegex(ValueError, "cannot be changed"):
            self.ledger.ensure_account("test", "JP", "JPY", 100_000)

if __name__ == "__main__": unittest.main()
