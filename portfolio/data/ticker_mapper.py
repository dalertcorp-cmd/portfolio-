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
