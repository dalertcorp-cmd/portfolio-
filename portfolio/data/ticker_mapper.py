"""Ticker alias resolution and currency-alignment helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


class TickerMapper:
    """Resolve Trading 212 symbols/ISINs to Yahoo Finance symbols."""

    def __init__(self, mapping_path: Path) -> None:
        if mapping_path.exists():
            self.mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        else:
            self.mapping = {}
        self._aliases: dict[str, str] = {}
        for yahoo_symbol, metadata in self.mapping.items():
            for alias in [
                yahoo_symbol,
                *metadata.get("aliases", []),
                *self._isin_values(metadata.get("isin")),
            ]:
                self._aliases[str(alias).upper()] = yahoo_symbol

    @staticmethod
    def _isin_values(value: object) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [str(item) for item in value]
        return []

    def to_yahoo(self, symbol: str) -> str:
        """Return canonical Yahoo Finance ticker for a known alias, otherwise unchanged."""
        clean = symbol.strip()
        if not clean:
            raise ValueError("Ticker cannot be empty.")
        return self._aliases.get(clean.upper(), clean.upper())

    def currency_for_yahoo(self, symbol: str) -> str | None:
        """Return configured quote currency for a Yahoo Finance symbol, if known."""
        metadata = self.mapping.get(symbol.upper(), {})
        currency = metadata.get("currency")
        return str(currency).upper() if currency else None

    def resolve_instrument(
        self, ticker: str, currency: str, isin: str | None = None
    ) -> str:
        """Resolve a Trading 212 instrument, guessing a Yahoo ticker if unmapped."""
        mapped = self._mapped_instrument(ticker, currency, isin)
        if mapped:
            return mapped
        return self._guess_yahoo_symbol(ticker)

    def _mapped_instrument(
        self, ticker: str, currency: str, isin: str | None = None
    ) -> str | None:
        normalized_ticker = ticker.strip().upper()
        direct_match = self._aliases.get(normalized_ticker)
        if direct_match and self.currency_for_yahoo(direct_match) == currency.upper():
            return direct_match

        if isin:
            matches = [
                symbol
                for symbol, metadata in self.mapping.items()
                if currency.upper() == str(metadata.get("currency", "")).upper()
                and isin.upper()
                in {value.upper() for value in self._isin_values(metadata.get("isin"))}
            ]
            if len(matches) == 1:
                return matches[0]

        if self.currency_for_yahoo(normalized_ticker) == currency.upper():
            return normalized_ticker
        return None

    @staticmethod
    def _guess_yahoo_symbol(ticker: str) -> str:
        """Translate common Trading 212 exchange suffixes to Yahoo ticker suffixes."""
        normalized = ticker.strip().upper()
        match = re.fullmatch(r"(.+)_([A-Z]{2})_EQ", normalized)
        if not match:
            return normalized
        base, exchange = match.groups()
        suffixes = {
            "US": "",
            "GB": ".L",
            "DE": ".DE",
            "NL": ".AS",
            "FR": ".PA",
            "IT": ".MI",
            "CH": ".SW",
            "ES": ".MC",
            "AT": ".VI",
            "BE": ".BR",
            "PL": ".WA",
            "SE": ".ST",
            "DK": ".CO",
            "FI": ".HE",
            "NO": ".OL",
            "CA": ".TO",
            "AU": ".AX",
            "HK": ".HK",
            "SG": ".SI",
        }
        return f"{base}{suffixes[exchange]}" if exchange in suffixes else base

    def instrument_options(
        self,
        currency: str,
        trading212_instruments: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """List every same-currency T212 instrument plus unmapped benchmark fallbacks."""
        normalized_currency = currency.upper()
        options: dict[str, dict[str, Any]] = {}
        for symbol, metadata in self.mapping.items():
            if str(metadata.get("currency", "")).upper() == normalized_currency:
                options[f"map:{symbol}"] = {
                    "id": f"map:{symbol}",
                    "symbol": symbol,
                    "ticker": symbol,
                    "name": str(metadata.get("name", symbol)),
                    "currency": normalized_currency,
                    "source": "Ticker map",
                    "instrument_type": "Benchmark / mapped instrument",
                    "mapped": True,
                }

        for instrument in trading212_instruments or []:
            ticker = str(instrument.get("ticker", "")).strip()
            instrument_currency = str(
                instrument.get("currencyCode")
                or instrument.get("currency")
                or instrument.get("instrumentCurrency")
                or ""
            ).upper()
            if not ticker or instrument_currency != normalized_currency:
                continue
            isin_values = self._isin_values(instrument.get("isin"))
            isin = isin_values[0] if isin_values else None
            mapped_symbol = self._mapped_instrument(ticker, instrument_currency, isin)
            yahoo_symbol = mapped_symbol or self._guess_yahoo_symbol(ticker)
            option_id = f"t212:{ticker}"
            options[option_id] = {
                "id": option_id,
                "symbol": yahoo_symbol,
                "ticker": ticker,
                "name": str(instrument.get("name") or instrument.get("shortName") or ticker),
                "currency": normalized_currency,
                "source": "Trading 212",
                "instrument_type": str(instrument.get("type") or "Equity"),
                "isin": isin or "",
                "mapped": mapped_symbol is not None,
            }

        represented_symbols = {
            option["symbol"]
            for option in options.values()
            if option["source"] == "Trading 212"
        }
        return sorted(
            [
                option
                for option in options.values()
                if option["source"] == "Trading 212"
                or option["symbol"].startswith("^")
                or option["symbol"] not in represented_symbols
            ],
            key=lambda item: (item["name"].casefold(), item["ticker"]),
        )

    def currencies_match(self, currencies: list[str | None]) -> bool:
        """Check that every known currency in a set matches the first known currency."""
        known = {currency.upper() for currency in currencies if currency}
        return len(known) <= 1

    def currency_warning(self, currencies: dict[str, str | None]) -> str | None:
        """Describe currencies that need conversion before comparing instrument prices."""
        known = {currency.upper() for currency in currencies.values() if currency}
        if len(known) <= 1:
            return None
        return "Mixed quote currencies detected ({}). Normalize prices to one base currency before simulation.".format(
            ", ".join(sorted(known))
        )
