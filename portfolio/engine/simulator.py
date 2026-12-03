"""Deterministic portfolio simulation with fractional shares and cash-flow-aware TWR."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np
import pandas as pd


class AllocationMode(str, Enum):
    """Supported portfolio execution modes."""

    BUY_AND_HOLD = "Buy & Hold"
    PERIODIC = "Periodic Rebalance"


class RebalanceFrequency(str, Enum):
    """Calendar cadence for rebalance and contribution events."""

    WEEKLY = "Weekly"
    MONTHLY = "Monthly"
    QUARTERLY = "Quarterly"
    ANNUALLY = "Annually"


class ContributionPolicy(str, Enum):
    """How contribution dates allocate cash among portfolio assets."""

    UNDERWEIGHT_FIRST = "underweight_first"
    FULL_TARGET = "full_target"


@dataclass(frozen=True)
class SimulationResult:
    """Daily ledgers and portfolio target weights for both series."""

    portfolio: pd.DataFrame
    benchmark: pd.DataFrame
    target_weights: dict[str, float]
    contribution_dates: tuple[pd.Timestamp, ...]


def _validate_inputs(
    prices: pd.DataFrame,
    weights: dict[str, float],
    benchmark_prices: pd.Series,
    initial_capital: float,
    contribution: float,
) -> tuple[pd.DataFrame, pd.Series]:
    if prices.empty or not len(prices.index):
        raise ValueError("Asset price history is empty.")
    if prices.columns.has_duplicates:
        raise ValueError("Asset price columns must be unique.")
    if set(prices.columns) != set(weights):
        raise ValueError("Weight keys must exactly match asset price columns.")
    if any(not np.isfinite(weight) or weight < 0 for weight in weights.values()):
        raise ValueError("Weights must be finite and non-negative.")
    if not np.isclose(sum(weights.values()), 1.0, atol=1e-8):
        raise ValueError("Target weights must sum to 1.")
    if not np.isfinite(initial_capital) or initial_capital <= 0:
        raise ValueError("Initial capital must be greater than zero.")
    if not np.isfinite(contribution) or contribution < 0:
        raise ValueError("Contribution must be finite and non-negative.")
    assets = prices.sort_index().astype(float)
    benchmark = benchmark_prices.reindex(assets.index).ffill().astype(float)
    if assets.isna().any().any() or benchmark.isna().any():
        raise ValueError("Prices must be aligned and missing values forward-filled after the first observation.")
    if (assets <= 0).any().any() or (benchmark <= 0).any():
        raise ValueError("All prices must be positive.")
    return assets, benchmark


def _event_dates(index: pd.DatetimeIndex, frequency: RebalanceFrequency) -> set[pd.Timestamp]:
    """Select the first observed trading day of each calendar period after inception."""
    if len(index) < 2:
        return set()
    if frequency is RebalanceFrequency.WEEKLY:
        groups = index.to_period("W-SUN")
    elif frequency is RebalanceFrequency.MONTHLY:
        groups = index.to_period("M")
    elif frequency is RebalanceFrequency.QUARTERLY:
        groups = index.to_period("Q")
    else:
        groups = index.to_period("Y")
    dates: set[pd.Timestamp] = set()
    previous = groups[0]
    for position in range(1, len(index)):
        if groups[position] != previous:
            dates.add(index[position])
            previous = groups[position]
    return dates


def _weights_from_value(shares: pd.Series, prices: pd.Series) -> pd.Series:
    values = shares * prices
    total = float(values.sum())
    return values / total if total else values * 0.0


def _allocate_underweight(
    shares: pd.Series, prices: pd.Series, cash: float, target: pd.Series
) -> tuple[pd.Series, float]:
    """Spend contribution cash iteratively on assets below their post-deposit target."""
    if cash <= 0:
        return shares, cash
    updated = shares.copy()
    remaining = cash
    # Each iteration spends on available underweights; the fixed bound makes the
    # process deterministic while supporting fractional shares.
    for _ in range(len(shares) + 1):
        values = updated * prices
        total_after_deposit = float(values.sum()) + remaining
        gaps = (target * total_after_deposit - values).clip(lower=0.0)
        active = gaps[gaps > 1e-10]
        if active.empty or remaining <= 1e-10:
            break
        amounts = active / float(active.sum()) * remaining
        amounts = amounts.clip(upper=active)
        spend = float(amounts.sum())
        for symbol, amount in amounts.items():
            updated[symbol] += amount / prices[symbol]
        remaining -= spend
    return updated, max(remaining, 0.0)


def _run_ledger(
    prices: pd.DataFrame,
    target_weights: dict[str, float],
    initial_capital: float,
    events: set[pd.Timestamp],
    contribution: float,
    policy: ContributionPolicy,
) -> tuple[pd.DataFrame, tuple[pd.Timestamp, ...]]:
    symbols = list(prices.columns)
    target = pd.Series(target_weights, dtype=float).reindex(symbols)
    shares = pd.Series(0.0, index=symbols)
    cash = 0.0
    total_invested = 0.0
    previous_value: float | None = None
    twr_index = 1.0
    ledger: list[dict[str, float]] = []
    actual_contribution_dates: list[pd.Timestamp] = []

    for position, (day, row) in enumerate(prices.iterrows()):
        inflow = 0.0
        if position == 0:
            inflow = initial_capital
            cash += inflow
            total_invested += inflow
            shares = target * (cash / row)
            cash = 0.0
        elif day in events:
            inflow = contribution
            if inflow > 0:
                cash += inflow
                total_invested += inflow
                actual_contribution_dates.append(day)
            if policy is ContributionPolicy.FULL_TARGET:
                equity_value = float((shares * row).sum()) + cash
                shares = target * (equity_value / row)
                cash = 0.0
            else:
                shares, cash = _allocate_underweight(shares, row, cash, target)

        values = shares * row
        portfolio_value = float(values.sum()) + cash
        if previous_value is not None and previous_value > 0:
            daily_return = (portfolio_value - inflow) / previous_value - 1.0
            twr_index *= 1.0 + daily_return
        else:
            daily_return = 0.0
        previous_value = portfolio_value
        item: dict[str, float] = {
            "portfolio_value": portfolio_value,
            "cash": cash,
            "contribution": inflow,
            "invested_capital": total_invested,
            "daily_twr": daily_return,
            "twr_index": twr_index,
        }
        item.update({f"shares:{symbol}": float(shares[symbol]) for symbol in symbols})
        item.update({f"weight:{symbol}": float(values[symbol] / portfolio_value) if portfolio_value else 0.0 for symbol in symbols})
        ledger.append(item)

    output = pd.DataFrame(ledger, index=prices.index)
    output.attrs["weights"] = {symbol: output.iloc[-1][f"weight:{symbol}"] for symbol in symbols}
    return output, tuple(actual_contribution_dates)


def simulate(
    asset_prices: pd.DataFrame,
    target_weights: dict[str, float],
    benchmark_prices: pd.Series,
    initial_capital: float,
    mode: AllocationMode,
    *,
    frequency: RebalanceFrequency = RebalanceFrequency.MONTHLY,
    contribution: float = 0.0,
    contribution_policy: ContributionPolicy = ContributionPolicy.UNDERWEIGHT_FIRST,
) -> SimulationResult:
    """Simulate portfolio and benchmark on the same calendar and external cash flows.

    Contributions occur at the start of each scheduled event day, then assets are
    traded at that day's close. Daily TWR removes the contribution from that day's
    portfolio value before calculating the return, so external cash is not treated
    as investment performance. The benchmark receives identical dated cash flows.
    """
    contribution = contribution if mode is AllocationMode.PERIODIC else 0.0
    assets, benchmark = _validate_inputs(
        asset_prices, target_weights, benchmark_prices, initial_capital, contribution
    )
    if mode is AllocationMode.BUY_AND_HOLD:
        events: set[pd.Timestamp] = set()
        policy = ContributionPolicy.UNDERWEIGHT_FIRST
    else:
        events = _event_dates(assets.index, frequency)
        policy = contribution_policy
    portfolio, contribution_dates = _run_ledger(
        assets, target_weights, initial_capital, events, contribution, policy
    )
    benchmark_frame, benchmark_contributions = _run_ledger(
        benchmark.to_frame(name="benchmark"),
        {"benchmark": 1.0},
        initial_capital,
        events,
        contribution,
        ContributionPolicy.FULL_TARGET,
    )
    if contribution_dates != benchmark_contributions:
        raise RuntimeError("Portfolio and benchmark contribution schedules diverged.")
    benchmark_frame.attrs["weights"] = {"benchmark": 1.0}
    return SimulationResult(portfolio, benchmark_frame, dict(target_weights), contribution_dates)
