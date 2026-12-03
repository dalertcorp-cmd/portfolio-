"""Yahoo Finance data adapter with Streamlit TTL caching."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st
import yfinance as yf


@dataclass(frozen=True)
class Quote:
    """A normalized latest-quote record."""

    symbol: str
    price: float
    currency: str | None
    as_of: datetime | None


class YahooFinanceClient:
    """Fetch historical data, latest prices, and Yahoo Finance metadata."""

    @staticmethod
    @st.cache_data(ttl=900, show_spinner=False)
    def _history(symbols: tuple[str, ...], start: str, end: str) -> pd.DataFrame:
        """Cached multi-symbol download; end is exclusive per yfinance."""
        return yf.download(
            tickers=list(symbols),
            start=start,
            end=end,
            auto_adjust=False,
            actions=True,
            group_by="column",
            progress=False,
            threads=True,
        )

    def download_history(self, symbols: list[str], start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        """Return OHLCV and adjusted-close columns for requested symbols."""
        if not symbols:
            raise ValueError("At least one symbol is required.")
        data = self._history(tuple(symbols), start.date().isoformat(), end.date().isoformat())
        if data.empty:
            raise ValueError(f"Yahoo Finance returned no data for {', '.join(symbols)}.")
        if isinstance(data.columns, pd.MultiIndex):
            data.columns.names = ["Price", "Ticker"]
            return data
        # yfinance returns flat columns for a single ticker; normalize to the multi-ticker shape.
        data.columns = pd.MultiIndex.from_product([data.columns, [symbols[0]]], names=["Price", "Ticker"])
        return data

    @staticmethod
    @st.cache_data(ttl=900, show_spinner=False)
    def _info(symbol: str) -> dict[str, Any]:
        """Fetch ticker metadata for a symbol."""
        return dict(yf.Ticker(symbol).info)

    def get_asset_info(self, symbol: str) -> dict[str, Any]:
        """Return Yahoo Finance fundamentals and descriptive metadata."""
        info = self._info(symbol)
        if not info:
            raise ValueError(f"No metadata found for {symbol}.")
        return info

    def get_latest_quote(self, symbol: str) -> Quote:
        """Get the most recent available quote from a short cached history window."""
        end = pd.Timestamp.now().normalize() + pd.Timedelta(days=1)
        history = self.download_history([symbol], end - pd.Timedelta(days=14), end)
        close = history["Close"]
        series = close[symbol] if isinstance(close, pd.DataFrame) else close
        valid = series.dropna()
        if valid.empty:
            raise ValueError(f"No recent quote found for {symbol}.")
        info = self._info(symbol)
        return Quote(symbol, float(valid.iloc[-1]), info.get("currency"), valid.index[-1].to_pydatetime())
