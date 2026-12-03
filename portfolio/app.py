"""Streamlit entry point for the portfolio performance and benchmark app."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analytics.metrics import summary_metrics
from data.ticker_mapper import TickerMapper
from data.t212_client import Trading212Client
from data.yf_client import YahooFinanceClient
from engine.simulator import AllocationMode, ContributionPolicy, RebalanceFrequency, simulate

st.set_page_config(page_title="Portfolio Lab", page_icon="📈", layout="wide")
st.title("Portfolio Performance & Benchmark Lab")
st.caption("Research-grade portfolio simulations with transparent cash-flow treatment.")

mapper = TickerMapper(Path(__file__).parent / "data" / "ticker_map.json")
yahoo = YahooFinanceClient()
t212 = Trading212Client.from_environment()

if t212.enabled and "t212_instruments" not in st.session_state:
    try:
        st.session_state.t212_instruments = t212.get_instruments()
        st.session_state.t212_instrument_error = None
    except Exception as exc:
        st.session_state.t212_instruments = []
        st.session_state.t212_instrument_error = str(exc)
else:
    st.session_state.setdefault("t212_instruments", [])
    st.session_state.setdefault("t212_instrument_error", None)

with st.sidebar:
    st.header("Simulation")
    default_end = date.today()
    default_start = default_end - timedelta(days=365 * 5)
    start_date = st.date_input("Start date", default_start)
    end_date = st.date_input("End date", default_end)
    currency = st.selectbox("Trading 212 / portfolio quote currency", ["USD", "EUR"], index=0)
    mode_label = st.radio("Allocation mode", ["Buy & Hold", "Periodic Rebalance"])
    mode = AllocationMode.BUY_AND_HOLD if mode_label == "Buy & Hold" else AllocationMode.PERIODIC
    capital = st.number_input(f"Initial capital ({currency})", min_value=0.01, value=10_000.0, step=500.0)
    frequency = RebalanceFrequency.MONTHLY
    contribution = 0.0
    policy = ContributionPolicy.UNDERWEIGHT_FIRST
    if mode is AllocationMode.PERIODIC:
        frequency = RebalanceFrequency(
            st.selectbox("Rebalance frequency", [item.value for item in RebalanceFrequency], index=1)
        )
        contribution = st.number_input(
            f"Contribution on each rebalance date ({currency})", min_value=0.0, value=0.0, step=100.0
        )
        policy = ContributionPolicy(
            st.selectbox(
                "Rebalance/contribution method",
                [item.value for item in ContributionPolicy],
                format_func=lambda value: {
                    ContributionPolicy.UNDERWEIGHT_FIRST.value: "Buy underweight assets first",
                    ContributionPolicy.FULL_TARGET.value: "Full target-weight rebalance",
                }[value],
            )
        )

if start_date >= end_date:
    st.error("Start date must be earlier than end date.")
    st.stop()

st.subheader("Portfolio and benchmark")
st.caption(
    f"The {currency} setting filters instruments by their quote currency and labels cash amounts. "
    "Historical prices are downloaded from Yahoo Finance in each instrument's listed currency; "
    "the app does not perform FX conversion."
)
if st.session_state.t212_instrument_error:
    st.warning(f"Could not load the Trading 212 instrument list: {st.session_state.t212_instrument_error}")
if t212.enabled and st.button("Reload Trading 212 instrument list"):
    try:
        st.session_state.t212_instruments = t212.get_instruments()
        st.session_state.t212_instrument_error = None
        st.rerun()
    except Exception as exc:
        st.session_state.t212_instrument_error = str(exc)
        st.error(f"Could not reload Trading 212 instruments: {exc}")
instrument_options = mapper.instrument_options(
    currency, st.session_state.t212_instruments
)
if not instrument_options:
    st.error(f"No instruments are available in {currency}.")
    st.stop()

options_by_id = {option["id"]: option for option in instrument_options}
instrument_ids = list(options_by_id)
portfolio_defaults = [
    option["id"]
    for option in instrument_options
    if (
        option["ticker"] in (["AAPL", "MSFT"] if currency == "USD" else ["VWCE.DE"])
        or option["symbol"] in (["AAPL", "MSFT"] if currency == "USD" else ["VWCE.DE"])
    )
]
if not portfolio_defaults:
    portfolio_defaults = [instrument_ids[0]]
if t212.enabled and st.session_state.t212_instruments:
    t212_count = sum(option["source"] == "Trading 212" for option in instrument_options)
    guessed_count = sum(
        option["source"] == "Trading 212" and not option["mapped"]
        for option in instrument_options
    )
    st.caption(
        f"Loaded {t212_count} Trading 212 instruments quoted in {currency}. "
        f"{guessed_count} use a guessed Yahoo ticker. All listed instruments remain selectable; "
        "Yahoo price availability is checked when you run the analysis."
    )
elif not t212.enabled:
    st.info("The complete Trading 212 catalogue requires API credentials. Showing the included sample instruments.")

selected_assets = st.multiselect(
    "Choose portfolio assets",
    options=instrument_ids,
    default=portfolio_defaults,
    format_func=lambda option_id: (
        f"{options_by_id[option_id]['name']} "
        f"({options_by_id[option_id]['ticker']}) · {options_by_id[option_id]['currency']} · "
        f"{options_by_id[option_id]['source']}"
        + ("" if options_by_id[option_id]["mapped"] else " · Yahoo ticker guessed")
    ),
)
benchmark_default_ticker = "SPY" if currency == "USD" else "VWCE.DE"
benchmark_default = next(
    (
        option["id"]
        for option in instrument_options
        if option["ticker"] == benchmark_default_ticker or option["symbol"] == benchmark_default_ticker
    ),
    instrument_ids[0],
)
benchmark = st.selectbox(
    "Benchmark",
    options=instrument_ids,
    index=instrument_ids.index(benchmark_default),
    format_func=lambda option_id: (
        f"{options_by_id[option_id]['name']} "
        f"({options_by_id[option_id]['ticker']}) · {options_by_id[option_id]['currency']}"
        + ("" if options_by_id[option_id]["mapped"] else " · Yahoo ticker guessed")
    ),
)
include_benchmark = st.checkbox(
    "Include the benchmark as one of my portfolio assets",
    value=benchmark in selected_assets,
)
portfolio_option_ids = list(selected_assets)
if include_benchmark and benchmark not in portfolio_option_ids:
    portfolio_option_ids.append(benchmark)
if portfolio_option_ids:
    st.caption("Enter each portfolio target weight. The total must equal 100%.")
    weight_columns = st.columns(min(len(portfolio_option_ids), 4))
    target_percentages: dict[str, float] = {}
    equal_weight = 100.0 / len(portfolio_option_ids)
    for position, option_id in enumerate(portfolio_option_ids):
        option = options_by_id[option_id]
        with weight_columns[position % len(weight_columns)]:
            target_percentages[option_id] = st.number_input(
                f"{option['ticker']} target weight (%)",
                min_value=0.0,
                max_value=100.0,
                value=round(equal_weight, 2),
                step=1.0,
                key=f"weight_{currency}_{option_id}",
            )
    weight_total = sum(target_percentages.values())
    st.caption(f"Target weight total: {weight_total:.2f}%")
else:
    target_percentages = {}
    st.info("Select at least one asset, or enable benchmark inclusion.")

st.subheader("Data providers")
provider_col, refresh_col = st.columns([4, 1])
with provider_col:
    st.write(
        "Yahoo Finance supplies prices and fundamentals. "
        + ("Trading 212 API access is configured." if t212.enabled else "Trading 212 API key is not configured; Yahoo Finance remains available.")
    )
with refresh_col:
    if st.button("Refresh quotes"):
        st.cache_data.clear()
        st.rerun()

with st.expander("Trading 212 account and instrument data"):
    if not t212.enabled:
        st.info("Set T212_API_KEY and T212_API_SECRET in .env or Streamlit secrets to enable account data.")
    else:
        if st.button("Load Trading 212 positions"):
            try:
                st.dataframe(pd.DataFrame(t212.get_positions()), use_container_width=True)
            except Exception as exc:
                st.error(f"Trading 212 request failed: {exc}")

run = st.button("Run performance analysis", type="primary")
if run:
    try:
        if not portfolio_option_ids:
            raise ValueError("Select at least one portfolio asset.")
        holdings: dict[str, float] = {}
        for option_id, weight in target_percentages.items():
            option = options_by_id[option_id]
            symbol = option["symbol"]
            if not symbol:
                raise ValueError(
                    f"No Yahoo Finance ticker could be inferred for {option['ticker']}; "
                    "add an explicit mapping in data/ticker_map.json."
                )
            if symbol in holdings:
                raise ValueError(
                    f"Multiple selected instruments map to Yahoo ticker {symbol}; select only one listing."
                )
            holdings[symbol] = weight / 100.0
        if not holdings:
            raise ValueError("Add at least one portfolio asset.")
        if abs(sum(holdings.values()) - 1.0) > 1e-6:
            raise ValueError(f"Target weights must sum to 100% (currently {sum(target_percentages.values()):.2f}%).")
        benchmark_option = options_by_id[benchmark]
        benchmark_symbol = benchmark_option["symbol"]
        if not benchmark_symbol:
            raise ValueError(
                f"No Yahoo Finance ticker could be inferred for benchmark {benchmark_option['ticker']}."
            )
        symbols = list(dict.fromkeys([*holdings.keys(), benchmark_symbol]))
        currencies = {symbol: mapper.currency_for_yahoo(symbol) for symbol in symbols}
        wrong_currency = [
            symbol for symbol, quote_currency in currencies.items()
            if quote_currency and quote_currency != currency
        ]
        if wrong_currency:
            raise ValueError(
                f"Selected instruments must be quoted in {currency}: {', '.join(wrong_currency)}."
            )
        for symbol in symbols:
            if currencies[symbol] is None:
                quote_currency = yahoo.get_asset_info(symbol).get("currency")
                if quote_currency and str(quote_currency).upper() != currency:
                    raise ValueError(
                        f"Yahoo Finance reports {symbol} in {quote_currency}, not selected currency {currency}."
                    )
        raw = yahoo.download_history(
            symbols,
            pd.Timestamp(start_date),
            pd.Timestamp(end_date) + pd.Timedelta(days=1),
        )
        if "Adj Close" not in raw.columns.get_level_values(0):
            raise ValueError("Yahoo Finance did not return adjusted close prices for this selection.")
        close = raw["Adj Close"].copy()
        if isinstance(close, pd.Series):
            close = close.to_frame()
        missing = [symbol for symbol in symbols if symbol not in close.columns or close[symbol].dropna().empty]
        if missing:
            raise ValueError(f"No historical close data returned for: {', '.join(missing)}.")
        close = close[symbols].sort_index().ffill().dropna()
        if close.empty:
            raise ValueError("No overlapping valid prices in the selected date range.")
        result = simulate(
            close.loc[:, list(holdings)],
            holdings,
            close[benchmark_symbol],
            capital,
            mode,
            frequency=frequency,
            contribution=contribution,
            contribution_policy=policy,
        )
        st.session_state.simulation_result = result
        st.session_state.simulation_assets = list(holdings)
        st.session_state.simulation_benchmark = benchmark_symbol
    except Exception as exc:
        st.error(f"Unable to run analysis: {exc}")

if "simulation_result" in st.session_state:
    result = st.session_state.simulation_result
    portfolio = result.portfolio
    benchmark_series = result.benchmark
    metric_data = summary_metrics(result, st.session_state.simulation_benchmark)
    st.subheader("Performance")
    value_tab, return_tab = st.tabs(["Portfolio value", "Time-weighted return"])
    with value_tab:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=portfolio.index, y=portfolio["portfolio_value"], name="Portfolio"))
        fig.add_trace(go.Scatter(x=benchmark_series.index, y=benchmark_series["portfolio_value"], name="Benchmark (matched cash flows)"))
        fig.update_layout(yaxis_title="Portfolio value", hovermode="x unified")
        st.plotly_chart(fig, use_container_width=True)
    with return_tab:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=portfolio.index, y=(portfolio["twr_index"] - 1) * 100, name="Portfolio TWR"))
        fig.add_trace(go.Scatter(x=benchmark_series.index, y=(benchmark_series["twr_index"] - 1) * 100, name="Benchmark TWR"))
        fig.update_layout(yaxis_title="Cumulative return (%)", hovermode="x unified")
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("Summary metrics")
    metric_rows = [
        {"Metric": "Gain / total invested", "Portfolio": f"{metric_data['Total Return']:.2%}", "Benchmark": f"{metric_data['Benchmark Total Return']:.2%}"},
        {"Metric": "Time-weighted return", "Portfolio": f"{metric_data['Time-Weighted Return']:.2%}", "Benchmark": f"{metric_data['Benchmark Time-Weighted Return']:.2%}"},
        {"Metric": "Money-weighted return (annualized)", "Portfolio": f"{metric_data['Money-Weighted Return']:.2%}", "Benchmark": f"{metric_data['Benchmark Money-Weighted Return']:.2%}"},
        {"Metric": "Invested capital", "Portfolio": f"{metric_data['Invested Capital']:,.2f}", "Benchmark": f"{metric_data['Benchmark Invested Capital']:,.2f}"},
        {"Metric": "Ending value", "Portfolio": f"{metric_data['Ending Value']:,.2f}", "Benchmark": f"{metric_data['Benchmark Ending Value']:,.2f}"},
        {"Metric": "Outperformance vs. benchmark (TWR)", "Portfolio": f"{metric_data['Outperformance vs Benchmark (TWR)']:.2%}", "Benchmark": "N/A"},
        {"Metric": "Outperformance vs. benchmark (MWR)", "Portfolio": f"{metric_data['Outperformance vs Benchmark (MWR)']:.2%}", "Benchmark": "N/A"},
    ]
    st.dataframe(pd.DataFrame(metric_rows), hide_index=True, use_container_width=True)
    last_weights = portfolio.attrs.get("weights", {})
    if last_weights:
        st.subheader("Ending asset weights")
        st.dataframe(
            pd.DataFrame(
                [{"Asset": symbol, "Target weight": result.target_weights[symbol], "Ending weight": weight}
                 for symbol, weight in last_weights.items()]
            ),
            hide_index=True,
            use_container_width=True,
        )
    with st.expander("Daily simulation ledger"):
        st.dataframe(portfolio, use_container_width=True)

st.divider()
st.header("Asset Explorer")
asset_symbol = st.text_input("Explore a Yahoo Finance ticker", "AAPL").strip().upper()
if st.button("Load asset details"):
    try:
        resolved = mapper.to_yahoo(asset_symbol)
        info = yahoo.get_asset_info(resolved)
        quote = yahoo.get_latest_quote(resolved)
        st.metric(f"{resolved} latest price", f"{quote.price:,.4f} {quote.currency or ''}")
        st.json(info)
        chart = yahoo.download_history([resolved], pd.Timestamp(end_date) - pd.Timedelta(days=365), pd.Timestamp(end_date) + pd.Timedelta(days=1))
        raw_tab, adjusted_tab = st.tabs(["Raw OHLC", "Adjusted Close"])
        with raw_tab:
            st.plotly_chart(
                go.Figure(go.Candlestick(
                    x=chart.index, open=chart["Open"][resolved], high=chart["High"][resolved],
                    low=chart["Low"][resolved], close=chart["Close"][resolved], name=resolved,
                )).update_layout(xaxis_rangeslider_visible=False),
                use_container_width=True,
            )
        with adjusted_tab:
            st.plotly_chart(
                go.Figure(go.Scatter(x=chart.index, y=chart["Adj Close"][resolved], name=f"{resolved} adjusted close"))
                .update_layout(yaxis_title="Adjusted close", hovermode="x unified"),
                use_container_width=True,
            )
        st.dataframe(chart.tail(20), use_container_width=True)
    except Exception as exc:
        st.error(f"Unable to load asset data: {exc}")
