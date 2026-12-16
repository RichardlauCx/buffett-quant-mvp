"""Product defaults and risk policy for the global paper-trading platform.

These are research/simulation defaults, not personalized investment advice.
"""
from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class ProductProfile:
    strategy: str = "balanced"
    market_scope: str = "global"
    trading_mode: str = "paper"
    risk_profile: str = "moderate"
    broker: str = "none"
    base_currency: str = "USD"
    initial_capital: float = 50_000.0


@dataclass(frozen=True)
class RiskLimits:
    """Guardrails for simulated portfolio construction."""

    max_single_position: float = 0.10
    max_sector_exposure: float = 0.30
    max_gross_exposure: float = 0.90
    max_open_positions: int = 20
    max_daily_turnover: float = 0.25
    max_drawdown_warning: float = 0.10
    max_drawdown_halt: float = 0.20

    def validate(self) -> None:
        for name in (
            "max_single_position", "max_sector_exposure", "max_gross_exposure",
            "max_daily_turnover", "max_drawdown_warning", "max_drawdown_halt",
        ):
            value = getattr(self, name)
            if not 0 < value <= 1:
                raise ValueError(f"{name} must be in the interval (0, 1].")
        if self.max_single_position > self.max_gross_exposure:
            raise ValueError("Single-position cap cannot exceed gross exposure cap.")
        if self.max_drawdown_warning >= self.max_drawdown_halt:
            raise ValueError("Drawdown warning must be below the halt threshold.")
        if self.max_open_positions < 1:
            raise ValueError("max_open_positions must be at least 1.")


DEFAULT_PROFILE: Final = ProductProfile()
DEFAULT_RISK_LIMITS: Final = RiskLimits()
DEFAULT_RISK_LIMITS.validate()
