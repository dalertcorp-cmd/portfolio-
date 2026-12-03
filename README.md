# Portfolio Lab (Phase 1 MVP)

A modular Streamlit app for researching portfolio allocations using Yahoo Finance prices, with optional Trading 212 account/instrument API access.

The portfolio builder filters the instrument list by USD or EUR quote currency. With Trading 212 credentials it presents every matching instrument returned by the broker's metadata endpoint, including companies and ETFs; without credentials it offers the included sample map. **Trading 212 tickers are the portfolio, benchmark, and ledger identifiers.** The data layer maps each selected Trading 212 ticker to a Yahoo Finance ticker only when requesting prices and fundamentals. Select portfolio constituents, choose a benchmark, then optionally include that benchmark in the portfolio and assign its target weight. The selected quote currency is a filter, not an FX conversion setting. Trading 212 supplies the instrument catalogue/account data; Yahoo Finance supplies historical adjusted-close prices and asset quotes. Some new or unusual listings may not have Yahoo history; those remain selectable but the simulation will report a data error until an explicit Yahoo symbol mapping is added.

## Structure

```text
app.py                    Streamlit UI: portfolio setup, charts, asset explorer
data/
  t212_client.py          Trading 212 API adapter
  yf_client.py            Cached Yahoo Finance prices, quotes, and metadata
  ticker_mapper.py        Ticker aliases and currency checks
  ticker_map.json         Example symbol/ISIN mappings
engine/simulator.py       UI-independent fractional-share simulation engine
analytics/                 Summary metrics and future risk/strategy extension hooks
tests/test_simulator.py   Deterministic known-case tests
```

## Simulation conventions

All asset and benchmark prices are evaluated on a common observed date index. The UI forward-fills missing values only after a symbol's first observed price; it does not backfill, so a later first observation is never used to manufacture an earlier price. Trades use each event day's available close, and fractional shares are allowed.

**Buy & Hold:** On the first date, initial capital is divided by target weights and invested at that date's close. No later trades or contributions occur. Shares remain constant and weights drift with relative prices.

**Periodic Rebalance:** Rebalance dates are the first available trading dates of subsequent calendar weeks/months/quarters/years. An optional cash contribution is added at the start of each event date, then:

- **Buy underweight assets first:** contribution cash is allocated to assets below target weights, with fractional shares. With zero contribution, existing holdings are unchanged (no implicit rebalance).
- **Full target-weight rebalance:** existing equity plus the contribution is traded back to target weights at that date's close. A zero contribution therefore performs calendar rebalancing of existing equity.

For either periodic policy, **the benchmark receives the exact same initial capital and dated contribution amounts** and is invested in the benchmark at each event date. Its ending value is therefore directly comparable under identical external cash flows.

Simulation uses Yahoo Finance's adjusted-close series to include split/dividend adjustments in historical returns; the Asset Explorer separately shows raw OHLC and adjusted close under the selected Trading 212 ticker. Simulated fractional share counts are adjusted-price units, not a broker-grade transaction ledger. Daily TWR excludes external deposits: for a contribution at the beginning of a date, daily return is `(ending value - contribution) / prior ending value - 1`; daily returns are geometrically linked. Gain divided by total invested capital is shown separately from money-weighted return. Annualized money-weighted return (XIRR) solves `sum(CF_i / (1 + r) ** ((date_i - date_0) / 365)) = 0`, where each deposit is a negative cash flow and ending portfolio value is the terminal positive cash flow. These metrics differ when deposits occur at changing prices. Outperformance is reported as the portfolio metric minus the corresponding matched-flow benchmark metric.

> MVP quote currency caveat: the builder only offers instruments mapped to the selected quote currency. The engine does not convert currencies; add mappings with accurate currency metadata before selecting additional instruments.

## Setup and run (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python -m unittest discover -s tests -v
streamlit run app.py
```

Trading 212 credentials are optional. Put `T212_API_KEY` and `T212_API_SECRET` in `.env`, or in `.streamlit/secrets.toml`, to enable account positions. The app can run without them. Yahoo Finance calls require internet access and may be subject to upstream rate limits.

## MVP scope and extension points

`analytics/metrics.py` and `analytics/risk.py` provide clear extension locations for Sharpe/Sortino, drawdown, beta/alpha, rolling volatility, transaction costs/slippage, threshold rebalancing, and factor/signal overlays. Trading 212 endpoints require an API-enabled account and may vary by account or product; API failures are surfaced in the UI rather than silently replaced with mock data.
