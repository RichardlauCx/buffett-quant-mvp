import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf
from auth import require_admin
from datetime import date, timedelta

st.set_page_config(page_title="巴芒内核量化 MVP", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
require_admin()
st.title("📈 巴芒内核 × 现代量化")
st.caption("研究与模拟工具｜趋势过滤、风险预算、现金缓冲与现金担保 Put 观察")
st.markdown("""<style>
.block-container{padding-top:1.2rem;padding-bottom:2rem}
.metric-card{border:1px solid rgba(128,128,128,.25);border-radius:12px;padding:12px;margin:5px 0}
@media(max-width:700px){.block-container{padding-left:.8rem;padding-right:.8rem}[data-testid="stMetricValue"]{font-size:1.35rem}h1{font-size:1.65rem!important}}
</style>""", unsafe_allow_html=True)
with st.expander("🧭 三步使用引导", expanded=False):
    st.markdown("1. 定标的与测算资金：在侧栏选择股票池、回测区间和模拟资金。\n2. 读懂趋势过滤与折价/高波增强：增强信号只是研究权重提示，不代表低风险或估值便宜。\n3. 先模拟盘验证：核对行情日期、期权报价质量和交易假设，再考虑极小规模人工验证。")
try:
    _ua = st.context.headers.get("User-Agent", "").lower()
    _mobile = any(x in _ua for x in ("iphone", "android", "mobile", "ipad"))
except Exception:
    _mobile = False
_view = st.sidebar.radio("展示模式", ["📱 手机精简视图", "🖥️ 桌面完整视图"], index=0 if _mobile else 1)

DEFAULT = "MSFT, AAPL, COST, UNH, V, JPM, BRK-B"
with st.sidebar:
    st.header("策略设置")
    tickers = list(dict.fromkeys(x.strip().upper() for x in st.text_input("股票池", DEFAULT).split(",") if x.strip()))
    start = st.date_input("回测开始", date(2019, 1, 1))
    end = st.date_input("回测结束（不含）", date.today() + timedelta(days=1))
    capital = st.number_input("模拟资金（USD）", 1000, 100000000, 50000, 5000)
    frequency = st.selectbox("调仓频率", ["每日", "每周", "每月"], index=1)
    rf = st.slider("现金年化收益假设（%）", 0.0, 6.0, 3.8, 0.1) / 100
    stock_cap = st.slider("单票上限（%）", 5, 40, 20, 1) / 100
    total_cap = st.slider("总股票仓位上限（%）", 10, 100, 90, 5) / 100
    dip = -st.slider("距 60 日高点回撤触发（%）", 3, 25, 8, 1) / 100
    vol_q = st.slider("20 日波动率历史分位触发（%）", 50, 95, 65, 5) / 100
    boost = st.slider("增强倍数", 1.0, 2.0, 1.5, 0.1)
    cost_bps = st.number_input("单边交易成本（bps）", 0.0, 100.0, 10.0, 1.0)

@st.cache_data(ttl=900, max_entries=16, show_spinner=False)
def get_prices(symbols, start_date, end_date):
    raw = yf.download(list(symbols), start=start_date, end=end_date, auto_adjust=True, progress=False, threads=True)
    if raw.empty:
        return pd.DataFrame()
    close = raw["Close"] if isinstance(raw.columns, pd.MultiIndex) else raw[["Close"]].rename(columns={"Close": symbols[0]})
    if isinstance(close, pd.Series):
        close = close.to_frame(name=symbols[0])
    return close.sort_index().dropna(how="all")

def backtest(prices):
    returns = prices.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).fillna(0)
    ma120 = prices.rolling(120, min_periods=120).mean()
    momentum = prices.pct_change(120)
    trend = (prices > ma120) & (momentum > -0.05)
    drawdown = prices / prices.rolling(60, min_periods=20).max() - 1
    vol20 = returns.rolling(20, min_periods=20).std() * np.sqrt(252)
    vol_rank = vol20.rolling(252, min_periods=60).apply(lambda x: pd.Series(x).rank(pct=True).iloc[-1], raw=True)
    enhanced = (drawdown <= dip) | (vol_rank >= vol_q)
    targets = pd.DataFrame(0.0, index=prices.index, columns=prices.columns)
    if frequency == "每日":
        rebalance = np.ones(len(prices), dtype=bool)
    else:
        periods = prices.index.to_period("W-FRI" if frequency == "每周" else "M")
        rebalance = np.asarray(periods != periods.shift(1))
    current = pd.Series(0.0, index=prices.columns)
    for i, dt in enumerate(prices.index):
        if rebalance[i]:
            eligible = trend.loc[dt].fillna(False)
            names = eligible[eligible].index
            desired = pd.Series(0.0, index=prices.columns)
            if len(names):
                base = min(1 / len(names), stock_cap)
                for symbol in names:
                    desired[symbol] = min(base * (boost if bool(enhanced.loc[dt, symbol]) else 1), stock_cap)
                if desired.sum() > total_cap:
                    desired *= total_cap / desired.sum()
            current = desired
        targets.loc[dt] = current
    weights = targets.shift(1).fillna(0)
    turnover = weights.diff().abs().sum(axis=1)
    turnover.iloc[0] = weights.iloc[0].abs().sum()
    daily_rf = (1 + rf) ** (1 / 252) - 1
    cash = (1 - weights.sum(axis=1)).clip(0, 1)
    strategy_ret = (weights * returns).sum(axis=1) + cash * daily_rf - turnover * cost_bps / 10000
    # True equal-dollar buy-and-hold: fixed share counts established at inception.
    benchmark_nav = prices.div(prices.iloc[0]).mean(axis=1)
    benchmark_ret = benchmark_nav.pct_change().fillna(0.0)
    nav = (1 + strategy_ret).cumprod()
    benchmark_nav = (1 + benchmark_ret).cumprod()
    signals = pd.DataFrame({
        "收盘价": prices.iloc[-1],
        "趋势过滤": trend.iloc[-1].map({True: "通过", False: "观望"}),
        "距60日高点回撤(%)": drawdown.iloc[-1] * 100,
        "20日年化波动率(%)": vol20.iloc[-1] * 100,
        "波动率分位(%)": vol_rank.iloc[-1] * 100,
        "增强触发": enhanced.iloc[-1].map({True: "触发", False: "否"}),
        "目标权重(%)": targets.iloc[-1] * 100,
        "T+1执行权重(%)": weights.iloc[-1] * 100,
    })
    return nav, benchmark_nav, strategy_ret, benchmark_ret, cash, signals

def stats(nav, ret):
    years = max(len(ret) / 252, 0.01)
    cagr = nav.iloc[-1] ** (1 / years) - 1
    vol = ret.std() * np.sqrt(252)
    daily_rf = (1 + rf) ** (1 / 252) - 1
    sharpe = ((ret - daily_rf).mean() / ret.std() * np.sqrt(252)) if ret.std() else np.nan
    mdd = (nav / nav.cummax() - 1).min()
    return cagr, vol, sharpe, mdd, nav.iloc[-1]

if not tickers:
    st.error("请输入至少一个股票代码。")
    st.stop()
if start >= end:
    st.error("开始日期必须早于结束日期。")
    st.stop()
with st.spinner("正在获取行情并计算回测…"):
    prices = get_prices(tuple(tickers), str(start), str(end))
if prices.empty or len(prices) < 130:
    st.error("有效行情不足 130 个交易日，请检查代码或扩大日期范围。")
    st.stop()
short = prices.count()
coverage = prices.notna().mean()
dropped = sorted(set(short[short < 130].index.tolist()) | set(coverage[coverage < 0.90].index.tolist()))
prices = prices.loc[:, (short >= 130) & (coverage >= 0.90)]
if not prices.empty:
    latest_common_date = prices.index.max()
    stale = [symbol for symbol in prices.columns
             if (latest_common_date - prices[symbol].last_valid_index()).days > 7]
    if stale:
        dropped.extend(stale)
        prices = prices.drop(columns=stale)
if dropped:
    st.warning("历史覆盖不足或最新行情滞后超过7天，已排除：" + ", ".join(sorted(set(dropped))))
if prices.empty:
    st.error("没有可回测的有效标的。")
    st.stop()

st.caption(f"数据源：Yahoo Finance（非交易所实时行情）｜最近有效行情：{prices.index.max().date()}｜有效标的：{len(prices.columns)}")
nav, bench_nav, ret, bench_ret, cash, signals = backtest(prices)
s, b = stats(nav, ret), stats(bench_nav, bench_ret)
st.subheader("策略表现")
cols = st.columns(5)
labels = ["CAGR", "Sharpe", "最大回撤", "累计净值", "当前现金权重"]
values = [f"{s[0]:.2%}", f"{s[2]:.2f}", f"{s[3]:.2%}", f"{s[4]:.2f}x", f"{cash.iloc[-1]:.1%}"]
deltas = [f"基准 {b[0]:.2%}", f"基准 {b[2]:.2f}", f"基准 {b[3]:.2%}", f"基准 {b[4]:.2f}x", "现金收益按侧栏假设"]
for c, label, value, delta in zip(cols, labels, values, deltas):
    c.metric(label, value, delta)

fig = go.Figure()
fig.add_trace(go.Scatter(x=nav.index, y=nav, name="策略", line=dict(width=2.5)))
fig.add_trace(go.Scatter(x=bench_nav.index, y=bench_nav, name="等权买入持有", line=dict(dash="dot")))
fig.update_layout(height=380, hovermode="x unified", yaxis_title="累计净值", margin=dict(l=10, r=10, t=20, b=10))
st.plotly_chart(fig, use_container_width=True)

st.subheader("最新信号")
st.caption(f"最近行情日期：{prices.index[-1].date()}。收盘后生成信号，回测按下一交易日执行。")
if _view.startswith("📱"):
    for _symbol, _row in signals.iterrows():
        with st.container(border=True):
            st.markdown(f"**{_symbol}** · 趋势：{_row['趋势过滤']} · 增强：{_row['增强触发']}")
            st.metric("目标权重", f"{_row['目标权重(%)']:.1f}%")
            st.caption(f"收盘 ${_row['收盘价']:,.2f} · 60日回撤 {_row['距60日高点回撤(%)']:.1f}% · 波动率分位 {_row['波动率分位(%)']:.0f}%")
else:
    st.dataframe(signals.style.format({
        "收盘价": "${:,.2f}", "距60日高点回撤(%)": "{:.1f}", "20日年化波动率(%)": "{:.1f}",
        "波动率分位(%)": "{:.0f}", "目标权重(%)": "{:.1f}", "T+1执行权重(%)": "{:.1f}"
    }), use_container_width=True)

st.subheader("资金与整数股数测算")
allocation = signals[["收盘价", "目标权重(%)"]].copy()
allocation["目标金额"] = allocation["目标权重(%)"] / 100 * capital
allocation["整数股数"] = np.floor(allocation["目标金额"] / allocation["收盘价"].replace(0, np.nan)).fillna(0).astype(int)
allocation["预计占用"] = allocation["整数股数"] * allocation["收盘价"]
if _view.startswith("📱"):
    for _symbol, _row in allocation.iterrows():
        with st.container(border=True):
            st.markdown(f"**{_symbol}** · 目标金额 ${_row['目标金额']:,.0f}")
            st.metric("参考整数股数", f"{_row['整数股数']} 股")
            st.caption(f"预计占用 ${_row['预计占用']:,.2f} · 收盘价 ${_row['收盘价']:,.2f}")
else:
    st.dataframe(allocation.style.format({"收盘价": "${:,.2f}", "目标权重(%)": "{:.1f}", "目标金额": "${:,.0f}", "预计占用": "${:,.2f}"}), use_container_width=True)
st.caption("整数股数按最新收盘价估算，不含费用、滑点、税费及盘中价格变化。")

st.subheader("现金担保 Put 期权观察")
symbol = st.selectbox("标的", prices.columns.tolist())
spot = float(prices[symbol].dropna().iloc[-1])
st.write(f"{symbol} 参考现价：${spot:,.2f}。筛选 20–60 DTE、行权价为现价 85%–97% 的 Put。")
if st.button("加载期权链"):
    rows = []
    try:
        option_ticker = yf.Ticker(symbol)
        from datetime import datetime
        today = date.today()
        for expiry in option_ticker.options:
            exp = datetime.strptime(expiry, "%Y-%m-%d").date()
            dte = (exp - today).days
            if not 20 <= dte <= 60:
                continue
            puts = option_ticker.option_chain(expiry).puts.copy()
            if puts.empty:
                continue
            puts["到期日"], puts["DTE"] = expiry, dte
            puts = puts[(puts["strike"] >= spot * .85) & (puts["strike"] <= spot * .97)]
            puts["spread_pct"] = (puts["ask"] - puts["bid"]) / ((puts["ask"] + puts["bid"]) / 2).replace(0, np.nan)
            puts = puts[(puts["bid"] > 0) & (puts["ask"] >= puts["bid"]) & ((puts["volume"].fillna(0) > 0) | (puts["openInterest"].fillna(0) > 0)) & (puts["spread_pct"] <= 0.25)]
            if puts.empty:
                continue
            puts["中间价"] = (puts["bid"] + puts["ask"]) / 2
            puts["折价(%)"] = (puts["strike"] / spot - 1) * 100
            puts["权利金/张"] = puts["中间价"] * 100
            puts["现金担保额"] = puts["strike"] * 100
            puts["毛年化权利金率(%)"] = puts["中间价"] / puts["strike"] * 365 / dte * 100
            rows.append(puts)
        if rows:
            options = pd.concat(rows, ignore_index=True)
            view = options[["到期日", "DTE", "strike", "bid", "ask", "中间价", "impliedVolatility", "折价(%)", "权利金/张", "现金担保额", "毛年化权利金率(%)", "volume", "openInterest"]]
            st.dataframe(view.rename(columns={"strike":"行权价","bid":"Bid","ask":"Ask","impliedVolatility":"IV","volume":"成交量","openInterest":"未平仓量"}), use_container_width=True)
            st.caption("年化为简单毛估算，未扣费用/税费/滑点，不代表可成交报价或预期回报。")
        else:
            st.info("未取得符合条件且通过基础流动性过滤的合约（需有成交量或未平仓量）。")
    except Exception as exc:
        st.warning(f"期权链暂时不可用：{exc}")

with st.expander("策略定义、假设与风险提示"):
    st.markdown("""
- 趋势过滤：收盘价高于 120 日均线，且 120 日动量高于 -5%。这是技术趋势代理，不是企业基本面质量或内在价值判断。
- 增强触发：距 60 日高点回撤达到阈值，或 20 日年化波动率处于近一年滚动分位高位。
- 仓位按合格标的等权，增强倍数受单票上限约束，总股票仓位不超过设定值，剩余为现金。
- 回测信号滞后一交易日执行（T+1），按换手率扣除单边成本假设。
- 基准为股票池等权买入持有，不计策略调仓成本；策略含现金收益假设，两者定义不同。
- 期权报价可能延迟、缺失或不可成交；现金担保 Put 仍承担标的下跌风险并可能提前指派。
- 本工具仅用于研究与模拟，不连接券商、不自动下单，不构成投资建议。
""")
