"""Ticker alias resolution and currency-alignment helpers."""

from __future__ import annotations

import json
from pathlib import Path


class TickerMapper:
    """Resolve Trading 212 symbols/ISINs to Yahoo Finance symbols."""

    def __init__(self, mapping_path: Path) -> None:
        if mapping_path.exists():
            self.mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        else:
            self.mapping = {}
        self._aliases: dict[str, str] = {}
        for yahoo_symbol, metadata in self.mapping.items():
            for alias in [yahoo_symbol, *metadata.get("aliases", []), *metadata.get("isin", [])]:
                self._aliases[str(alias).upper()] = yahoo_symbol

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
        """Resolve a Trading 212 instrument to a Yahoo symbol in the same currency."""
        normalized_ticker = ticker.strip().upper()
        direct_match = self._aliases.get(normalized_ticker)
        if direct_match and self.currency_for_yahoo(direct_match) == currency.upper():
            return direct_match

        if isin:
            matches = [
                symbol
                for symbol, metadata in self.mapping.items()
                if currency.upper() == str(metadata.get("currency", "")).upper()
                and isin.upper() in {str(value).upper() for value in metadata.get("isin", [])}
            ]
            if len(matches) == 1:
                return matches[0]

        if self.currency_for_yahoo(normalized_ticker) == currency.upper():
            return normalized_ticker
        raise ValueError(f"No Yahoo Finance mapping for Trading 212 instrument {ticker} ({currency}).")

    def instrument_options(
        self,
        currency: str,
        trading212_instruments: list[dict[str, object]] | None = None,
    ) -> list[dict[str, str]]:
        """Build selectable same-currency options from T212 metadata and local mappings."""
        normalized_currency = currency.upper()
        options: dict[str, dict[str, str]] = {}
        for symbol, metadata in self.mapping.items():
            if str(metadata.get("currency", "")).upper() == normalized_currency:
                options[symbol] = {
                    "symbol": symbol,
                    "name": str(metadata.get("name", symbol)),
                    "currency": normalized_currency,
                    "source": "Ticker map",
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
            isin_value = instrument.get("isin")
            isin = str(isin_value) if isin_value else None
            try:
                yahoo_symbol = self.resolve_instrument(ticker, instrument_currency, isin)
            except ValueError:
                continue
            options[yahoo_symbol] = {
                "symbol": yahoo_symbol,
                "name": str(instrument.get("name") or yahoo_symbol),
                "currency": normalized_currency,
                "source": "Trading 212",
            }

        return sorted(options.values(), key=lambda item: (item["name"].casefold(), item["symbol"]))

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
