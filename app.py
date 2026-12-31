import numpy as np
import os
import uuid
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf
from datetime import date, timedelta

from platform_config import DEFAULT_PROFILE, DEFAULT_RISK_LIMITS
from market_universe import MARKETS, normalize_symbol
from strategy_engine import performance_metrics, run_backtest
from paper_ledger import PaperLedger, make_engine

st.set_page_config(page_title="巴芒内核量化 MVP", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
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
    market_code = st.selectbox(
        "市场范围（单一市场回测）",
        list(MARKETS.keys()),
        index=0,
        format_func=lambda code: f"{MARKETS[code].name} · {MARKETS[code].currency}",
    )
    raw_symbols = [x.strip() for x in st.text_input(
        "股票代码（逗号分隔）",
        DEFAULT if market_code == "US" else "",
        placeholder="例如：7203, 9984（日本）",
        key=f"symbols_{market_code}",
    ).split(",") if x.strip()]
    try:
        tickers = list(dict.fromkeys(normalize_symbol(symbol, market_code) for symbol in raw_symbols))
    except ValueError as exc:
        st.error(str(exc))
        st.stop()
    market_currency = MARKETS[market_code].currency
    start = st.date_input("回测开始", date(2019, 1, 1))
    end = st.date_input("回测结束（不含）", date.today() + timedelta(days=1))
    capital = st.number_input(f"模拟资金（{market_currency}）", 1000, 100000000, int(DEFAULT_PROFILE.initial_capital), 5000)
    frequency = st.selectbox("调仓频率", ["每日", "每周", "每月"], index=1)
    rf = st.slider("现金年化收益假设（%）", 0.0, 6.0, 3.8, 0.1) / 100
    stock_cap = st.slider("单票上限（%）", 5, 40, int(DEFAULT_RISK_LIMITS.max_single_position * 100), 1) / 100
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
prices = prices.dropna(how="any")
if len(prices) < 130:
    st.error("统一交易日历后，完整行情不足 130 个交易日；请减少标的或扩大日期区间。")
    st.stop()

st.caption(f"数据源：Yahoo Finance（非交易所实时行情）｜市场：{MARKETS[market_code].name}｜计价币种：{market_currency}｜最近有效行情：{prices.index.max().date()}｜有效标的：{len(prices.columns)}")
st.info(f"当前仅运行单一市场组合，所有价格和模拟资金均以 {market_currency} 计价；尚未进行跨市场 FX 换汇与汇率风险核算。")
result = run_backtest(
    prices,
    frequency=frequency,
    cash_rate=rf,
    max_single=stock_cap,
    max_gross=total_cap,
    drawdown_trigger=dip,
    volatility_percentile=vol_q,
    enhancement_multiple=boost,
    one_way_cost=cost_bps / 10000,
)
nav = result.strategy_nav
bench_nav = result.benchmark_nav
ret = result.strategy_returns
bench_ret = result.benchmark_returns
cash = result.cash_weights
signals = result.signals
s = performance_metrics(nav, ret, rf)
b = performance_metrics(bench_nav, bench_ret, rf)
st.subheader("策略表现")
cols = st.columns(6)
labels = ["CAGR", "Sharpe", "最大回撤", "年化波动率", "累计净值", "当前股票仓位"]
values = [
    f"{s['cagr']:.2%}", f"{s['sharpe']:.2f}", f"{s['max_drawdown']:.2%}",
    f"{s['annual_volatility']:.2%}", f"{s['ending_nav']:.2f}x", f"{1 - cash.iloc[-1]:.1%}",
]
deltas = [
    f"基准 {b['cagr']:.2%}", f"基准 {b['sharpe']:.2f}", f"基准 {b['max_drawdown']:.2%}",
    f"基准 {b['annual_volatility']:.2%}", f"基准 {b['ending_nav']:.2f}x", "剩余为现金",
]
for c, label, value, delta in zip(cols, labels, values, deltas):
    c.metric(label, value, delta)
st.caption(f"累计模拟交易成本约占初始资金 {result.trading_costs.sum():.2%}；单边成本假设 {cost_bps:.0f} bps。当前版本尚未执行行业/板块集中度限制。")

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
if market_code != "US":
    st.info("当前期权链模块仅针对美国市场；其他市场暂不展示期权合约，避免将不兼容的合约规格或报价误用于测算。")
else:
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


st.divider()
st.header("🧪 模拟投资账户（Paper Trading）")
st.caption("只记录模拟成交，不连接券商、不发送真实订单。模拟成交价由操作者填写。")
try:
    app_password = st.secrets.get("APP_PASSWORD", os.getenv("APP_PASSWORD", ""))
    database_url = st.secrets.get("DATABASE_URL", os.getenv("DATABASE_URL", ""))
    account_base = st.secrets.get("PAPER_ACCOUNT_ID", os.getenv("PAPER_ACCOUNT_ID", "owner"))
except Exception:
    app_password, database_url, account_base = os.getenv("APP_PASSWORD", ""), os.getenv("DATABASE_URL", ""), os.getenv("PAPER_ACCOUNT_ID", "owner")

if not app_password:
    st.warning("模拟账户暂未启用：部署时需配置 APP_PASSWORD 和 DATABASE_URL。未配置持久化数据库前，不开放在线账户写入。")
elif not database_url:
    st.warning("已设置访问密码，但尚未配置 PostgreSQL DATABASE_URL。为避免云端重启后模拟交易记录丢失，在线模拟账户保持关闭。")
else:
    with st.form("paper_login_form"):
        entered_password = st.text_input("模拟账户访问密码", type="password")
        login_clicked = st.form_submit_button("解锁模拟账户")
    if login_clicked:
        st.session_state["paper_unlocked"] = (entered_password == app_password)
    if st.session_state.get("paper_unlocked", False):
        @st.cache_resource
        def load_paper_ledger(url):
            return PaperLedger(make_engine(url))
        try:
            paper_ledger = load_paper_ledger(database_url)
            paper_account_id = f"{account_base}-{market_code}"
            paper_ledger.ensure_account(paper_account_id, market_code, market_currency, float(capital))
            marks = {symbol: float(prices[symbol].iloc[-1]) for symbol in prices.columns}
            paper_snapshot = paper_ledger.snapshot(paper_account_id, marks)
            st.caption(f"账户：{paper_account_id} · 市场：{market_code} · 币种：{market_currency} · 初始资金仅在首次创建账户时生效")
            pc = st.columns(5)
            pc[0].metric("账户净值", f"{paper_snapshot['nav']:,.2f} {market_currency}")
            pc[1].metric("可用现金", f"{paper_snapshot['cash']:,.2f} {market_currency}")
            pc[2].metric("持仓市值", f"{paper_snapshot['market_value']:,.2f} {market_currency}")
            pc[3].metric("已实现盈亏", f"{paper_snapshot['realized_pnl']:,.2f} {market_currency}")
            pc[4].metric("未实现盈亏", f"{paper_snapshot['unrealized_pnl']:,.2f} {market_currency}")
            with st.form("paper_fill_form"):
                fc = st.columns(5)
                fill_side = fc[0].selectbox("方向", ["BUY", "SELL"])
                fill_symbol = fc[1].selectbox("标的", sorted(set(prices.columns.tolist()) | {p["symbol"] for p in paper_snapshot["positions"]}))
                default_fill_price = float(prices[fill_symbol].dropna().iloc[-1]) if fill_symbol in prices.columns else 1.0
                fill_quantity = fc[2].number_input("股数", min_value=0.0001, value=1.0, step=1.0)
                fill_price = fc[3].number_input("模拟成交价", min_value=0.0001, value=max(0.0001, default_fill_price), format="%.4f")
                fill_fee = fc[4].number_input("费用", min_value=0.0, value=0.0, step=0.1)
                fill_note = st.text_input("交易备注（可选）")
                submit_fill = st.form_submit_button("记录模拟成交")
            if submit_fill:
                try:
                    paper_ledger.place_fill(paper_account_id, idempotency_key=str(uuid.uuid4()),
                        symbol=fill_symbol, side=fill_side, quantity=fill_quantity,
                        price=fill_price, fee=fill_fee, note=fill_note)
                    st.success("模拟成交已记入不可变交易流水。")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            holdings = paper_snapshot["positions"]
            if holdings:
                st.markdown("**当前持仓**")
                st.dataframe(pd.DataFrame(holdings), use_container_width=True, hide_index=True)
            recent = paper_ledger.recent_fills(paper_account_id)
            if recent:
                st.markdown("**最近模拟成交（最新在前）**")
                st.dataframe(pd.DataFrame(recent), use_container_width=True, hide_index=True)
            if st.button("锁定模拟账户"):
                st.session_state["paper_unlocked"] = False
                st.rerun()
        except Exception as exc:
            st.error(f"模拟账户暂时不可用，请检查 PostgreSQL 配置：{exc}")
    else:
        st.info("请使用部署配置中的访问密码解锁模拟账户。")
