"""Deterministic, provider-independent portfolio backtest engine.

Signals are computed from close[t] and become eligible for the next session.
Daily bars cannot model the exact next-open fill; this is a close-to-next-session
approximation, not a broker execution simulator.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class BacktestResult:
    strategy_nav: pd.Series
    benchmark_nav: pd.Series
    strategy_returns: pd.Series
    benchmark_returns: pd.Series
    cash_weights: pd.Series
    target_weights: pd.DataFrame
    executed_weights: pd.DataFrame
    turnover: pd.Series
    trading_costs: pd.Series
    signals: pd.DataFrame


def _rebalance_mask(index: pd.DatetimeIndex, frequency: str) -> np.ndarray:
    if frequency == "每日":
        return np.ones(len(index), dtype=bool)
    if frequency == "每周":
        periods = index.to_period("W-FRI")
    elif frequency == "每月":
        periods = index.to_period("M")
    else:
        raise ValueError("frequency must be 每日、每周 or 每月")
    return np.asarray(periods != periods.shift(1), dtype=bool)


def run_backtest(
    prices: pd.DataFrame,
    *,
    frequency: str = "每周",
    cash_rate: float = 0.038,
    max_single: float = 0.10,
    max_gross: float = 0.90,
    drawdown_trigger: float = -0.08,
    volatility_percentile: float = 0.65,
    enhancement_multiple: float = 1.5,
    one_way_cost: float = 0.001,
) -> BacktestResult:
    """Run a close-signal / next-session portfolio simulation."""
    if prices.empty or len(prices) < 2:
        raise ValueError("At least two price observations are required.")
    if prices.isna().any().any():
        raise ValueError("Prices must be complete and aligned before backtesting.")
    if (prices <= 0).any().any():
        raise ValueError("Prices must be strictly positive.")
    if not 0 < max_single <= 1 or not 0 < max_gross <= 1:
        raise ValueError("Position and gross exposure caps must be in (0, 1].")
    if max_single > max_gross:
        raise ValueError("Single-name cap cannot exceed gross exposure cap.")
    if cash_rate < -0.99 or one_way_cost < 0:
        raise ValueError("Invalid cash rate or transaction cost.")

    prices = prices.astype(float).sort_index()
    returns = prices.pct_change(fill_method=None).fillna(0.0)
    ma120 = prices.rolling(120, min_periods=120).mean()
    momentum120 = prices.pct_change(120, fill_method=None)
    trend = (prices > ma120) & (momentum120 > -0.05)
    drawdown60 = prices / prices.rolling(60, min_periods=20).max() - 1.0
    volatility20 = returns.rolling(20, min_periods=20).std() * np.sqrt(252)
    volatility_rank = volatility20.rolling(252, min_periods=60).apply(
        lambda values: pd.Series(values).rank(pct=True).iloc[-1], raw=True
    )
    enhanced = (drawdown60 <= drawdown_trigger) | (volatility_rank >= volatility_percentile)

    targets = pd.DataFrame(0.0, index=prices.index, columns=prices.columns)
    rebalance = _rebalance_mask(prices.index, frequency)
    current_target = pd.Series(0.0, index=prices.columns)
    for i, timestamp in enumerate(prices.index):
        if rebalance[i]:
            eligible = trend.loc[timestamp].fillna(False)
            names = eligible[eligible].index
            desired = pd.Series(0.0, index=prices.columns)
            if len(names):
                base_weight = min(1.0 / len(names), max_single)
                for symbol in names:
                    multiplier = enhancement_multiple if bool(enhanced.loc[timestamp, symbol]) else 1.0
                    desired[symbol] = min(base_weight * multiplier, max_single)
                gross = float(desired.sum())
                if gross > max_gross:
                    desired *= max_gross / gross
            current_target = desired
        targets.loc[timestamp] = current_target

    daily_cash_rate = (1.0 + cash_rate) ** (1.0 / 252.0) - 1.0
    executed = pd.DataFrame(0.0, index=prices.index, columns=prices.columns)
    cash_weights = pd.Series(1.0, index=prices.index, dtype=float)
    turnover = pd.Series(0.0, index=prices.index, dtype=float)
    costs = pd.Series(0.0, index=prices.index, dtype=float)
    strategy_returns = pd.Series(0.0, index=prices.index, dtype=float)
    previous_end_weights = pd.Series(0.0, index=prices.columns)
    previous_end_cash = 1.0

    for i, timestamp in enumerate(prices.index):
        # The close[t-1] signal is used for session t; day zero remains in cash.
        desired = targets.iloc[i - 1].copy() if i > 0 else pd.Series(0.0, index=prices.columns)
        trade_turnover = float((desired - previous_end_weights).abs().sum())
        trade_cost = trade_turnover * one_way_cost
        cash_start = max(0.0, 1.0 - float(desired.sum()))
        day_returns = returns.loc[timestamp]
        gross_equity_return = float((desired * day_returns).sum() + cash_start * daily_cash_rate)
        net_return = gross_equity_return - trade_cost
        strategy_returns.iloc[i] = net_return
        executed.loc[timestamp] = desired
        cash_weights.iloc[i] = cash_start
        turnover.iloc[i] = trade_turnover
        costs.iloc[i] = trade_cost

        # Mark holdings to market so the next rebalance trades from drifted weights.
        denominator = 1.0 + net_return
        if denominator <= 0:
            raise ValueError("Portfolio value became non-positive.")
        previous_end_weights = desired * (1.0 + day_returns) / denominator
        previous_end_cash = max(0.0, (cash_start * (1.0 + daily_cash_rate) - trade_cost) / denominator)
        total = float(previous_end_weights.sum() + previous_end_cash)
        if total > 0:
            previous_end_weights /= total
            previous_end_cash /= total

    strategy_nav = (1.0 + strategy_returns).cumprod()

    # Equal-dollar fixed-share buy-and-hold benchmark; dividends are included
    # when input prices are adjusted (Yahoo auto_adjust=True in the app).
    benchmark_nav = prices.div(prices.iloc[0]).mean(axis=1)
    benchmark_returns = benchmark_nav.pct_change(fill_method=None).fillna(0.0)

    signals = pd.DataFrame({
        "收盘价": prices.iloc[-1],
        "趋势过滤": trend.iloc[-1].map({True: "通过", False: "观望"}),
        "距60日高点回撤(%)": drawdown60.iloc[-1] * 100,
        "20日年化波动率(%)": volatility20.iloc[-1] * 100,
        "波动率分位(%)": volatility_rank.iloc[-1] * 100,
        "增强触发": enhanced.iloc[-1].map({True: "触发", False: "否"}),
        "目标权重(%)": targets.iloc[-1] * 100,
        "T+1执行权重(%)": executed.iloc[-1] * 100,
    })
    return BacktestResult(
        strategy_nav=strategy_nav,
        benchmark_nav=benchmark_nav,
        strategy_returns=strategy_returns,
        benchmark_returns=benchmark_returns,
        cash_weights=cash_weights,
        target_weights=targets,
        executed_weights=executed,
        turnover=turnover,
        trading_costs=costs,
        signals=signals,
    )


def performance_metrics(nav: pd.Series, returns: pd.Series, cash_rate: float = 0.0) -> dict[str, float]:
    observations = len(returns)
    if observations == 0:
        raise ValueError("Cannot calculate metrics for an empty return series.")
    years = observations / 252.0
    final_nav = float(nav.iloc[-1])
    cagr = final_nav ** (1.0 / years) - 1.0 if final_nav > 0 else float("nan")
    annual_volatility = float(returns.std() * np.sqrt(252.0))
    daily_rf = (1.0 + cash_rate) ** (1.0 / 252.0) - 1.0
    std = float(returns.std())
    sharpe = float(((returns - daily_rf).mean() / std) * np.sqrt(252.0)) if std > 0 else float("nan")
    max_drawdown = float((nav / nav.cummax() - 1.0).min())
    return {
        "cagr": cagr,
        "annual_volatility": annual_volatility,
        "sharpe": sharpe,
        "max_drawdown": max_drawdown,
        "ending_nav": final_nav,
    }
