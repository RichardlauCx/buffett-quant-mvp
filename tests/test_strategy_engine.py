import unittest

import numpy as np
import pandas as pd

from strategy_engine import performance_metrics, run_backtest


class StrategyEngineTests(unittest.TestCase):
    def make_prices(self, rows=320):
        index = pd.bdate_range("2024-01-02", periods=rows)
        # Smooth deterministic uptrend with a second asset to test portfolio caps.
        a = 100 * (1.0015 ** np.arange(rows))
        b = 80 * (1.0008 ** np.arange(rows))
        return pd.DataFrame({"AAA": a, "BBB": b}, index=index)

    def test_signal_is_not_applied_to_same_session(self):
        prices = self.make_prices()
        result = run_backtest(prices, frequency="每日", max_single=0.2, max_gross=0.9)
        self.assertEqual(float(result.executed_weights.iloc[0].sum()), 0.0)
        self.assertAlmostEqual(float(result.executed_weights.iloc[1].sum()), 0.0)
        # 120-day trend cannot be known before enough history; it starts after warm-up.
        self.assertGreater(float(result.executed_weights.iloc[122].sum()), 0.0)

    def test_exposure_caps_are_never_breached(self):
        prices = self.make_prices()
        result = run_backtest(prices, max_single=0.10, max_gross=0.60, enhancement_multiple=2.0)
        self.assertLessEqual(float(result.target_weights.max().max()), 0.1000001)
        self.assertLessEqual(float(result.target_weights.sum(axis=1).max()), 0.6000001)

    def test_transaction_costs_reduce_nav(self):
        prices = self.make_prices()
        free = run_backtest(prices, frequency="每日", one_way_cost=0.0)
        charged = run_backtest(prices, frequency="每日", one_way_cost=0.002)
        self.assertLessEqual(float(charged.strategy_nav.iloc[-1]), float(free.strategy_nav.iloc[-1]))

    def test_benchmark_is_fixed_share_buy_and_hold(self):
        prices = self.make_prices()
        result = run_backtest(prices)
        expected = prices.div(prices.iloc[0]).mean(axis=1)
        pd.testing.assert_series_equal(result.benchmark_nav, expected, check_names=False)

    def test_metrics_have_expected_fields(self):
        prices = self.make_prices()
        result = run_backtest(prices)
        metrics = performance_metrics(result.strategy_nav, result.strategy_returns, 0.02)
        self.assertEqual(set(metrics), {"cagr", "annual_volatility", "sharpe", "max_drawdown", "ending_nav"})
        self.assertGreater(metrics["ending_nav"], 0)

    def test_incomplete_price_panel_rejected(self):
        prices = self.make_prices()
        prices.iloc[10, 0] = np.nan
        with self.assertRaises(ValueError):
            run_backtest(prices)


if __name__ == "__main__":
    unittest.main()
