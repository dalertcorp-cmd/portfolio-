"""Known-case tests for portfolio simulation math."""

import unittest

import pandas as pd

from analytics.metrics import money_weighted_return
from engine.simulator import (
    AllocationMode,
    ContributionPolicy,
    RebalanceFrequency,
    simulate,
)


class SimulationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dates = pd.to_datetime(["2024-01-02", "2024-02-01", "2024-03-01"])

    def test_buy_and_hold_drift_and_twr(self) -> None:
        prices = pd.DataFrame({"A": [10.0, 20.0, 20.0], "B": [10.0, 10.0, 10.0]}, index=self.dates)
        result = simulate(
            prices, {"A": 0.5, "B": 0.5}, pd.Series([100.0, 100.0, 100.0], index=self.dates),
            100.0, AllocationMode.BUY_AND_HOLD,
        )
        self.assertAlmostEqual(result.portfolio["portfolio_value"].iloc[-1], 150.0)
        self.assertAlmostEqual(result.portfolio.attrs["weights"]["A"], 2 / 3)
        self.assertAlmostEqual(result.portfolio["twr_index"].iloc[-1], 1.5)
        self.assertEqual(result.portfolio["invested_capital"].iloc[-1], 100.0)

    def test_periodic_contribution_is_matched_in_benchmark(self) -> None:
        prices = pd.DataFrame({"A": [10.0, 10.0, 10.0], "B": [10.0, 10.0, 10.0]}, index=self.dates)
        benchmark = pd.Series([100.0, 100.0, 100.0], index=self.dates)
        result = simulate(
            prices, {"A": 0.5, "B": 0.5}, benchmark, 100.0, AllocationMode.PERIODIC,
            frequency=RebalanceFrequency.MONTHLY, contribution=20.0,
        )
        self.assertEqual(len(result.contribution_dates), 2)
        self.assertAlmostEqual(result.portfolio["invested_capital"].iloc[-1], 140.0)
        self.assertAlmostEqual(result.portfolio["portfolio_value"].iloc[-1], 140.0)
        self.assertAlmostEqual(result.benchmark["portfolio_value"].iloc[-1], 140.0)
        self.assertAlmostEqual(result.portfolio["twr_index"].iloc[-1], 1.0)
        self.assertAlmostEqual(result.benchmark["twr_index"].iloc[-1], 1.0)

    def test_full_target_rebalance_restores_weights_after_price_move(self) -> None:
        prices = pd.DataFrame({"A": [10.0, 20.0], "B": [10.0, 10.0]}, index=self.dates[:2])
        result = simulate(
            prices, {"A": 0.5, "B": 0.5}, pd.Series([100.0, 100.0], index=self.dates[:2]),
            100.0, AllocationMode.PERIODIC, frequency=RebalanceFrequency.MONTHLY,
            contribution=0.0, contribution_policy=ContributionPolicy.FULL_TARGET,
        )
        weights = result.portfolio.attrs["weights"]
        self.assertAlmostEqual(weights["A"], 0.5)
        self.assertAlmostEqual(weights["B"], 0.5)
        self.assertAlmostEqual(result.portfolio["portfolio_value"].iloc[-1], 150.0)

    def test_rejects_invalid_weights(self) -> None:
        prices = pd.DataFrame({"A": [10.0, 10.0]}, index=self.dates[:2])
        with self.assertRaisesRegex(ValueError, "sum to 1"):
            simulate(
                prices, {"A": 0.9}, pd.Series([100.0, 100.0], index=self.dates[:2]),
                100.0, AllocationMode.BUY_AND_HOLD,
            )

    def test_single_day_history_has_initial_capital_only(self) -> None:
        prices = pd.DataFrame({"A": [10.0]}, index=self.dates[:1])
        result = simulate(
            prices, {"A": 1.0}, pd.Series([100.0], index=self.dates[:1]), 123.0,
            AllocationMode.PERIODIC, contribution=50.0,
        )
        self.assertEqual(result.portfolio["portfolio_value"].iloc[0], 123.0)
        self.assertEqual(result.portfolio["invested_capital"].iloc[0], 123.0)

    def test_money_weighted_return_accounts_for_late_contribution(self) -> None:
        dates = pd.to_datetime(["2023-01-02", "2024-01-02"])
        ledger = pd.DataFrame(
            {"contribution": [100.0, 20.0], "portfolio_value": [100.0, 120.0]},
            index=dates,
        )
        self.assertAlmostEqual(money_weighted_return(ledger), 0.1, places=7)


if __name__ == "__main__":
    unittest.main()
