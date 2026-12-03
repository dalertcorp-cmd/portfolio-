"""Tests for quote-currency-filtered instrument selection."""

import json
import tempfile
import unittest
from pathlib import Path

from data.ticker_mapper import TickerMapper


class TickerMapperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        mapping_path = Path(self.tempdir.name) / "ticker_map.json"
        mapping_path.write_text(
            json.dumps(
                {
                    "VWCE.DE": {"name": "All-World EUR", "currency": "EUR", "isin": ["IE00BK5BQT80"]},
                    "VWRA.L": {"name": "All-World USD", "currency": "USD", "isin": ["IE00BK5BQT80"]},
                    "SPY": {"name": "S&P 500", "currency": "USD", "isin": ["US78462F1030"]},
                }
            ),
            encoding="utf-8",
        )
        self.mapper = TickerMapper(mapping_path)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_instrument_options_are_filtered_by_currency(self) -> None:
        options = self.mapper.instrument_options("EUR")
        self.assertEqual([option["symbol"] for option in options], ["VWCE.DE"])

    def test_trading212_isin_resolves_to_matching_currency_listing(self) -> None:
        resolved = self.mapper.resolve_instrument("FUND_DE_EQ", "EUR", "IE00BK5BQT80")
        self.assertEqual(resolved, "VWCE.DE")

    def test_t212_catalog_merges_matching_metadata_with_fallback_options(self) -> None:
        options = self.mapper.instrument_options(
            "USD",
            [
                {"ticker": "FUND_US_EQ", "currencyCode": "USD", "isin": "IE00BK5BQT80", "name": "Broker ETF"},
                {"ticker": "FUND_EU_EQ", "currencyCode": "EUR", "isin": "IE00BK5BQT80", "name": "Wrong currency"},
            ],
        )
        by_symbol = {option["symbol"]: option for option in options}
        self.assertIn("VWRA.L", by_symbol)
        self.assertEqual(by_symbol["VWRA.L"]["source"], "Trading 212")
        self.assertNotIn("VWCE.DE", by_symbol)

    def test_unmapped_trading212_instruments_stay_selectable(self) -> None:
        options = self.mapper.instrument_options(
            "USD",
            [
                {"ticker": "NVDA_US_EQ", "currencyCode": "USD", "name": "NVIDIA"},
                {"ticker": "UNLISTED_US_EQ", "currencyCode": "USD", "name": "New Listing"},
                {"ticker": "VWCE_DE_EQ", "currencyCode": "EUR", "name": "Euro Listing"},
            ],
        )
        t212_options = [option for option in options if option["source"] == "Trading 212"]
        by_ticker = {option["ticker"]: option for option in t212_options}
        self.assertEqual(set(by_ticker), {"NVDA_US_EQ", "UNLISTED_US_EQ"})
        self.assertEqual(by_ticker["NVDA_US_EQ"]["symbol"], "NVDA")
        self.assertFalse(by_ticker["NVDA_US_EQ"]["mapped"])
        self.assertEqual(by_ticker["UNLISTED_US_EQ"]["symbol"], "UNLISTED")

    def test_exchange_suffixes_guess_yahoo_symbols(self) -> None:
        self.assertEqual(self.mapper.resolve_instrument("VUSA_GB_EQ", "GBP"), "VUSA.L")
        self.assertEqual(self.mapper.resolve_instrument("ASML_NL_EQ", "EUR"), "ASML.AS")


if __name__ == "__main__":
    unittest.main()
