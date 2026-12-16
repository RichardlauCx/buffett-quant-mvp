"""Global market registry for Yahoo Finance-compatible symbols.

Common suffix conventions only; this does not guarantee data availability,
liquidity, timeliness, or licensing for a given use.
"""
from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class MarketSpec:
    code: str
    name: str
    currency: str
    suffix: str
    timezone: str
    region: str


MARKETS: Final[dict[str, MarketSpec]] = {
    "US": MarketSpec("US", "United States", "USD", "", "America/New_York", "Americas"),
    "CA": MarketSpec("CA", "Canada", "CAD", ".TO", "America/Toronto", "Americas"),
    "UK": MarketSpec("UK", "United Kingdom", "GBP", ".L", "Europe/London", "Europe"),
    "DE": MarketSpec("DE", "Germany", "EUR", ".DE", "Europe/Berlin", "Europe"),
    "FR": MarketSpec("FR", "France", "EUR", ".PA", "Europe/Paris", "Europe"),
    "JP": MarketSpec("JP", "Japan", "JPY", ".T", "Asia/Tokyo", "Asia-Pacific"),
    "HK": MarketSpec("HK", "Hong Kong", "HKD", ".HK", "Asia/Hong_Kong", "Asia-Pacific"),
    "CN-SH": MarketSpec("CN-SH", "China Shanghai", "CNY", ".SS", "Asia/Shanghai", "Asia-Pacific"),
    "CN-SZ": MarketSpec("CN-SZ", "China Shenzhen", "CNY", ".SZ", "Asia/Shanghai", "Asia-Pacific"),
}

_SUFFIX_TO_MARKET: Final = {
    spec.suffix: spec for spec in MARKETS.values() if spec.suffix
}


def normalize_symbol(symbol: str, market_code: str = "US") -> str:
    """Return a provider symbol, adding the selected market suffix if needed."""
    clean = symbol.strip().upper()
    if not clean:
        raise ValueError("Symbol cannot be empty.")
    if market_code not in MARKETS:
        raise ValueError(f"Unsupported market code: {market_code}")
    selected = MARKETS[market_code]
    if "." in clean:
        inferred = infer_market(clean)
        if inferred is None:
            raise ValueError(f"Unrecognized exchange suffix in symbol: {clean}")
        if inferred.code != selected.code:
            raise ValueError(f"{clean} belongs to {inferred.code}, not {market_code}.")
        return clean
    return f"{clean}{selected.suffix}"


def infer_market(symbol: str) -> MarketSpec | None:
    """Infer a market from a known suffix; bare symbols default to US convention."""
    clean = symbol.strip().upper()
    for suffix, spec in _SUFFIX_TO_MARKET.items():
        if clean.endswith(suffix):
            return spec
    if clean and "." not in clean:
        return MARKETS["US"]
    return None


def market_currency(symbol: str, market_code: str | None = None) -> str:
    spec = MARKETS.get(market_code) if market_code else infer_market(symbol)
    if spec is None:
        raise ValueError(f"Cannot infer currency for symbol: {symbol}")
    return spec.currency


def available_markets() -> list[MarketSpec]:
    return list(MARKETS.values())
