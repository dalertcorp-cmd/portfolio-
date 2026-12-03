"""Tests for intersecting index constituents with broker instruments."""

import unittest

from data.universe_client import (
    ALL_T212,
    FTSE_ALL_WORLD,
    NASDAQ,
    SP500,
    filter_t212_instruments,
)


class UniverseFilterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.instruments = [
            {
                "id": "t212:AAPL_US_EQ",
                "ticker": "AAPL_US_EQ",
                "symbol": "AAPL",
                "isin": "US0378331005",
                "source": "Trading 212",
            },
            {
                "id": "t212:VUSA_GB_EQ",
                "ticker": "VUSA_GB_EQ",
                "symbol": "VUSA.L",
                "isin": "IE00B3XXRP09",
                "source": "Trading 212",
            },
            {
                "id": "map:MSFT",
                "ticker": "MSFT",
                "symbol": "MSFT",
                "isin": "US5949181045",
                "source": "Ticker map",
            },
        ]
        self.constituents = {
            SP500: [{"ticker": "AAPL", "isin": ""}],
            NASDAQ: [{"ticker": "AAPL", "isin": ""}],
            FTSE_ALL_WORLD: [{"ticker": "VUSA", "isin": "IE00B3XXRP09"}],
        }

    def test_selected_index_universes_include_only_matching_t212_listings(self) -> None:
        result = filter_t212_instruments(
            self.instruments,
            self.constituents,
            [SP500, FTSE_ALL_WORLD],
        )
        self.assertEqual({item["ticker"] for item in result}, {"AAPL_US_EQ", "VUSA_GB_EQ"})
        memberships = {item["ticker"]: item["universes"] for item in result}
        self.assertEqual(memberships["AAPL_US_EQ"], [SP500])
        self.assertEqual(memberships["VUSA_GB_EQ"], [FTSE_ALL_WORLD])

    def test_all_t212_mode_does_not_apply_constituent_matching(self) -> None:
        result = filter_t212_instruments(self.instruments, self.constituents, [ALL_T212])
        self.assertEqual(
            {item["id"] for item in result},
            {"t212:AAPL_US_EQ", "t212:VUSA_GB_EQ"},
        )

    def test_selected_index_and_all_t212_are_combined_as_a_union(self) -> None:
        result = filter_t212_instruments(
            self.instruments,
            self.constituents,
            [SP500, FTSE_ALL_WORLD, ALL_T212],
        )
        self.assertEqual(
            {item["id"] for item in result},
            {"t212:AAPL_US_EQ", "t212:VUSA_GB_EQ"},
        )
        memberships = {item["ticker"]: item["universes"] for item in result}
        self.assertEqual(memberships["AAPL_US_EQ"], [SP500])
        self.assertEqual(memberships["VUSA_GB_EQ"], [FTSE_ALL_WORLD])

    def test_no_selected_universe_returns_no_index_matches(self) -> None:
        self.assertEqual(filter_t212_instruments(self.instruments, self.constituents, []), [])


if __name__ == "__main__":
    unittest.main()
