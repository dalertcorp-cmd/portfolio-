"""Public constituent datasets and matching against Trading 212 instruments."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

import requests
import streamlit as st
from bs4 import BeautifulSoup

SP500 = "S&P 500"
NASDAQ = "Nasdaq-listed equities"
FTSE_ALL_WORLD = "FTSE All-World ETF holdings"
ALL_T212 = "All Trading 212 instruments"
INDEX_UNIVERSES = (SP500, NASDAQ, FTSE_ALL_WORLD)

_SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
_NASDAQ_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
_VANGUARD_GRAPHQL_URL = "https://www.vanguard.co.uk/gpx/graphql"
_VANGUARD_PORT_ID = "9679"
_VANGUARD_CONSUMER_ID = "uk-pro"
_VANGUARD_HOLDINGS_QUERY = """
query FundsHoldingsQuery($portIds: [String!], $securityTypes: [String!], $lastItemKey: String) {
  funds(portIds: $portIds) {
    profile { fundFullName fundCurrency }
  }
  borHoldings(portIds: $portIds) {
    holdings(limit: 1500, securityTypes: $securityTypes, lastItemKey: $lastItemKey) {
      items {
        issuerName
        securityLongDescription
        ticker
        isin
        securityType
        marketValuePercentage
        effectiveDate
      }
      totalHoldings
      lastItemKey
    }
  }
}
"""
_VANGUARD_EQUITY_TYPES = [
    "EQ.DRCPT",
    "EQ.ETF",
    "EQ.FSH",
    "EQ.PREF",
    "EQ.PSH",
    "EQ.REIT",
    "EQ.STOCK",
    "EQ.RIGHT",
    "EQ.WRT",
    "MF.MF",
]


class UniverseDataError(RuntimeError):
    """Raised when an external constituent source cannot provide usable data."""


class ConstituentUniverseClient:
    """Load S&P 500, Nasdaq-listed equity, and FTSE All-World holdings lists."""

    @staticmethod
    @st.cache_data(ttl=86400, show_spinner=False)
    def load_sp500() -> list[dict[str, str]]:
        """Load the current S&P 500 constituents table."""
        response = requests.get(
            _SP500_URL,
            headers={"User-Agent": "PortfolioLab/1.0 (constituent list reader)"},
            timeout=30,
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        table = soup.find("table", id="constituents")
        if table is None:
            raise UniverseDataError("The S&P 500 constituent table was not found in the source page.")
        members: list[dict[str, str]] = []
        for row in table.select("tbody tr"):
            cells = row.find_all("td")
            if len(cells) < 2:
                continue
            ticker = cells[0].get_text(strip=True)
            name = cells[1].get_text(" ", strip=True)
            if ticker and name:
                members.append({"ticker": ticker, "name": name, "isin": ""})
        if not members:
            raise UniverseDataError("The S&P 500 source page returned no constituents.")
        return members

    @staticmethod
    @st.cache_data(ttl=86400, show_spinner=False)
    def load_nasdaq() -> list[dict[str, str]]:
        """Load current Nasdaq-listed equity symbols from Nasdaq Trader."""
        response = requests.get(
            _NASDAQ_URL,
            headers={"User-Agent": "PortfolioLab/1.0"},
            timeout=30,
        )
        response.raise_for_status()
        members: list[dict[str, str]] = []
        reader = csv.DictReader(io.StringIO(response.text), delimiter="|")
        for row in reader:
            ticker = (row.get("Symbol") or "").strip()
            name = (row.get("Security Name") or "").strip()
            security_name = name.casefold()
            if (
                not ticker
                or not name
                or row.get("Test Issue", "").strip().upper() != "N"
                or row.get("ETF", "").strip().upper() == "Y"
                or any(word in security_name for word in ("warrant", "right", "unit"))
            ):
                continue
            members.append({"ticker": ticker, "name": name, "isin": ""})
        if not members:
            raise UniverseDataError("The Nasdaq Trader symbol directory returned no equities.")
        return members

    @staticmethod
    @st.cache_data(ttl=86400, show_spinner=False)
    def load_ftse_all_world() -> list[dict[str, str]]:
        """Load all current equity holdings from Vanguard's public GraphQL service."""
        members: list[dict[str, str]] = []
        cursor: str | None = None
        while True:
            response = requests.post(
                _VANGUARD_GRAPHQL_URL,
                headers={
                    "Content-Type": "application/json",
                    "X-Consumer-ID": _VANGUARD_CONSUMER_ID,
                },
                json={
                    "query": _VANGUARD_HOLDINGS_QUERY,
                    "variables": {
                        "portIds": [_VANGUARD_PORT_ID],
                        "securityTypes": _VANGUARD_EQUITY_TYPES,
                        "lastItemKey": cursor,
                    },
                },
                timeout=30,
            )
            response.raise_for_status()
            payload: dict[str, Any] = response.json()
            if payload.get("errors"):
                raise UniverseDataError(f"Vanguard holdings query failed: {payload['errors']}")
            try:
                page = payload["data"]["borHoldings"][0]["holdings"]
            except (KeyError, IndexError, TypeError) as exc:
                raise UniverseDataError("Vanguard returned an unexpected holdings response.") from exc
            for holding in page.get("items", []):
                ticker = str(holding.get("ticker") or "").strip()
                isin = str(holding.get("isin") or "").strip()
                name = str(
                    holding.get("issuerName")
                    or holding.get("securityLongDescription")
                    or ticker
                    or isin
                ).strip()
                if ticker or isin:
                    members.append({"ticker": ticker, "isin": isin, "name": name})

            next_cursor = page.get("lastItemKey")
            if not next_cursor:
                break
            if next_cursor == cursor or not page.get("items"):
                raise UniverseDataError("Vanguard holdings pagination did not advance.")
            cursor = str(next_cursor)

        if not members:
            raise UniverseDataError("Vanguard returned no FTSE All-World holdings.")
        return members


def _normalize_symbol(value: object) -> str:
    """Normalize punctuation and case for ticker-only constituent matching."""
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def filter_t212_instruments(
    instruments: list[dict[str, Any]],
    constituents: dict[str, list[dict[str, str]]],
    selected_universes: list[str],
) -> list[dict[str, Any]]:
    """Return the union of selected universes, limited to available broker instruments."""
    include_all_t212 = ALL_T212 in selected_universes
    has_t212_catalog = any(item.get("source") == "Trading 212" for item in instruments)
    selected = [universe for universe in selected_universes if universe in INDEX_UNIVERSES]
    if not selected and not include_all_t212:
        return []

    membership_keys: dict[str, tuple[set[str], set[str]]] = {}
    for universe in selected:
        universe_isins: set[str] = set()
        universe_symbols: set[str] = set()
        for member in constituents.get(universe, []):
            isin = str(member.get("isin") or "").upper()
            symbol = _normalize_symbol(member.get("ticker", ""))
            if isin:
                universe_isins.add(isin)
            if symbol:
                universe_symbols.add(symbol)
        membership_keys[universe] = (universe_isins, universe_symbols)

    filtered: list[dict[str, Any]] = []
    for instrument in instruments:
        if instrument.get("source") != "Trading 212":
            if include_all_t212 and not has_t212_catalog:
                filtered.append(dict(instrument, universes=[]))
            continue
        isin = str(instrument.get("isin") or "").upper()
        instrument_symbols = {
            _normalize_symbol(instrument.get("symbol", "")),
            _normalize_symbol(instrument.get("ticker", "")),
        }
        instrument_symbols.discard("")
        matched: list[str] = []
        for universe in selected:
            universe_isins, universe_symbols = membership_keys[universe]
            if (isin and isin in universe_isins) or instrument_symbols.intersection(universe_symbols):
                matched.append(universe)
        if matched or include_all_t212:
            filtered.append(dict(instrument, universes=matched))
    return filtered
