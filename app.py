import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

st.set_page_config(
    page_title="巴芒内核量化 MVP 看板",
    page_icon="📈",
    layout="wide",
)

st.title("📈 巴芒内核 × 现代量化 MVP 线上看板")
st.caption("高质量标的筛选 · 折价/高波动窗口增强 · 现金/短债缓冲闭环")

# --- 侧边栏参数配置 ---
with st.sidebar:
    st.header("⚙️ 策略参数设置")
    default_tickers = "MSFT, AAPL, COST, UNH, V, JPM, BRK-B"
    tickers_input = st.text_input("观察股票池（英文逗号分隔）", value=default_tickers)
    tickers = [t.strip().upper() for t in tickers_input.split(",") if t.strip()]

    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("回测起始日期", value=pd.to_datetime("2019-01-01"))
    with col2:
        end_date = st.date_input("回测结束日期", value=pd.to_datetime("today"))

    risk_free_annual = st.slider("闲置资金年化无风险利率 (%)", 0.0, 6.0, 3.8, 0.1) / 100.0
    max_weight_per_stock = st.slider("单只股票最大仓位上限 (%)", 10, 50, 20, 5) / 100.0
    dip_threshold = -st.slider("折价触发阈值：距60日高点回撤 (%)", 3, 25, 8, 1) / 100.0
    vol_high_percentile = st.slider("高波动触发分位（近1年分位数）", 50, 95, 65, 5) / 100.0
    transaction_cost_bps = st.number_input("单边交易磨损（bps，10=0.1%）", 0.0, 50.0, 10.0, 1.0)

    run_btn = st.button("🚀 运行回测与生成最新信号", type="primary", width="stretch")


@st.cache_data(ttl=3600)
def load_market_data(ticker_list: list[str], start: str, end: str) -> pd.DataFrame:
    raw = yf.download(ticker_list, start=start, end=end, auto_adjust=True, progress=False)
    if raw.empty:
        return pd.DataFrame()
    if isinstance(raw.columns, pd.MultiIndex):
        close = raw["Close"]
    else:
        close = raw[["Close"]]
        close.columns = ticker_list[:1]
    return close.dropna(how="all").ffill()


def run_strategy(prices: pd.DataFrame):
    returns = prices.pct_change().fillna(0.0)
    daily_rf = (1 + risk_free_annual) ** (1 / 252) - 1

    # 1. 长期质量/趋势过滤（120日均线之上且120日动量未大幅走坏）
    ma_120 = prices.rolling(120).mean()
    mom_120 = prices.pct_change(120)
    quality_trend_ok = (prices > ma_120) & (mom_120 > -0.05)

    # 2. 安全边际折价 & 高波动溢价窗口
    rolling_high_60 = prices.rolling(60).max()
    drawdown_60 = (prices / rolling_high_60) - 1.0

    hist_vol_20 = returns.rolling(20).std() * np.sqrt(252)
    vol_pct_252 = hist_vol_20.rolling(252).apply(
        lambda x: pd.Series(x).rank(pct=True).iloc[-1], raw=False
    )

    dip_or_vol_boost = (drawdown_60 <= dip_threshold) | (vol_pct_252 >= vol_high_percentile)

    target_weights = pd.DataFrame(0.0, index=prices.index, columns=prices.columns)

    for dt in prices.index:
        ok_row = quality_trend_ok.loc[dt].fillna(False)
        boost_row = dip_or_vol_boost.loc[dt].fillna(False)

        active_stocks = ok_row[ok_row].index.tolist()
        if not active_stocks:
            continue

        base_w = min(1.0 / len(active_stocks), max_weight_per_stock)
        for s in active_stocks:
            w = base_w
            if boost_row.get(s, False):
                w = min(w * 1.5, max_weight_per_stock)
            target_weights.loc[dt, s] = w

        total_w = target_weights.loc[dt].sum()
        if total_w > 0.90:
            target_weights.loc[dt] = target_weights.loc[dt] * (0.90 / total_w)

    # 严格 T+1 执行，杜绝未来函数
    exec_weights = target_weights.shift(1).fillna(0.0)
    turnover = (exec_weights - exec_weights.shift(1).fillna(0.0)).abs().sum(axis=1)
    costs = turnover * (transaction_cost_bps / 10000.0)

    cash_weight = (1.0 - exec_weights.sum(axis=1)).clip(lower=0.0)
    strat_ret = (exec_weights * returns).sum(axis=1) + cash_weight * daily_rf - costs

    # 基准：等权买入持有
    bh_weights = pd.DataFrame(1.0 / len(prices.columns), index=prices.index, columns=prices.columns)
    bench_ret = (bh_weights * returns).sum(axis=1)

    nav_strat = (1 + strat_ret).cumprod()
    nav_bench = (1 + bench_ret).cumprod()

    latest_signals = pd.DataFrame({
        "最新收盘价": prices.iloc[-1].round(2),
        "距离60日高点回撤": (drawdown_60.iloc[-1] * 100).round(2).astype(str) + "%",
        "20日年化波动率": (hist_vol_20.iloc[-1] * 100).round(2).astype(str) + "%",
        "是否满足趋势/质量过滤": quality_trend_ok.iloc[-1].map({True: "✅ 通过", False: "⏸️ 观望"}),
        "触发折价/高波增强(可卖Put)": dip_or_vol_boost.iloc[-1].map({True: "🔥 触发", False: "常规"}),
        "建议目标仓位": (target_weights.iloc[-1] * 100).round(1).astype(str) + "%",
    })

    return nav_strat, nav_bench, strat_ret, bench_ret, cash_weight, latest_signals, daily_rf


def compute_stats(nav: pd.Series, ret: pd.Series, daily_rf: float) -> dict:
    years = max(len(nav) / 252.0, 0.01)
    cagr = nav.iloc[-1] ** (1 / years) - 1
    ann_vol = ret.std() * np.sqrt(252)
    sharpe = ((ret.mean() - daily_rf) * 252) / ann_vol if ann_vol > 0 else 0.0
    max_dd = (nav / nav.cummax() - 1.0).min()
    return {
        "累计净值": f"{nav.iloc[-1]:.2f}x",
        "年化收益 (CAGR)": f"{cagr * 100:.2f}%",
        "年化波动率": f"{ann_vol * 100:.2f}%",
        "夏普比率": f"{sharpe:.2f}",
        "最大回撤": f"{max_dd * 100:.2f}%",
    }


if not tickers:
    st.warning("请在左侧输入至少一个有效的股票代码。")
    st.stop()

with st.spinner("正在拉取最新市场行情并执行量化计算..."):
    prices_df = load_market_data(tickers, str(start_date), str(end_date))

if prices_df.empty or len(prices_df) < 130:
    st.error("获取到的有效历史数据不足（需至少 130 个交易日），请检查股票代码或扩大日期范围。")
    st.stop()

nav_s, nav_b, ret_s, ret_b, cash_w, signals_df, daily_rf = run_strategy(prices_df)
stats_s = compute_stats(nav_s, ret_s, daily_rf)
stats_b = compute_stats(nav_b, ret_b, daily_rf)

# --- 核心绩效指标卡片 ---
st.subheader("📊 策略绩效对比（策略 vs 等权买入持有）")
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("策略年化收益", stats_s["年化收益 (CAGR)"], f"基准: {stats_b['年化收益 (CAGR)']}")
c2.metric("策略夏普比率", stats_s["夏普比率"], f"基准: {stats_b['夏普比率']}")
c3.metric("策略最大回撤", stats_s["最大回撤"], f"基准: {stats_b['最大回撤']}")
c4.metric("策略累计净值", stats_s["累计净值"], f"基准: {stats_b['累计净值']}")
c5.metric("当前短债/现金底仓", f"{cash_w.iloc[-1] * 100:.1f}%", "闲置资金生息缓冲")

# --- 净值曲线图 ---
fig = go.Figure()
fig.add_trace(go.Scatter(x=nav_s.index, y=nav_s, mode="lines", name="巴芒量化 MVP 策略", line=dict(width=2.5, color="#1f77b4")))
fig.add_trace(go.Scatter(x=nav_b.index, y=nav_b, mode="lines", name="等权买入持有基准", line=dict(width=1.8, dash="dot", color="#888888")))
fig.update_layout(
    height=420,
    margin=dict(l=20, r=20, t=30, b=20),
    hovermode="x unified",
    yaxis_title="累计净值",
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
)
st.plotly_chart(fig, width="stretch")

# --- 最新交易信号表 ---
st.subheader("🎯 最新交易日实盘/模拟盘执行信号表")
st.dataframe(signals_df, width="stretch")

st.info(
    "💡 **实盘落地提示**：当某只通过质量过滤的标的显示 **「🔥 触发」** 时，除了按建议权重分批买入正股外，"
    "若你开通了美股期权权限，也可改为卖出 30~45 天到期、Delta 约 -0.25 的现金担保看跌期权（Cash-Secured Put），"
    "赚取高波动权利金或以更低安全边际接货。"
)
