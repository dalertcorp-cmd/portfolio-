"""Performance metrics operating on simulation ledgers."""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

from engine.simulator import SimulationResult


def money_weighted_return(ledger: pd.DataFrame) -> float:
    """Calculate annualized XIRR from dated contributions and ending value."""
    outflows = [
        (pd.Timestamp(day).date(), -float(amount))
        for day, amount in ledger["contribution"].items()
        if amount > 0
    ]
    if not outflows:
        raise ValueError("The ledger contains no invested capital.")
    ending_date = pd.Timestamp(ledger.index[-1]).date()
    cash_flows = [*outflows, (ending_date, float(ledger["portfolio_value"].iloc[-1]))]
    start_date: date = min(day for day, _ in cash_flows)
    year_fractions = [(day - start_date).days / 365.0 for day, _ in cash_flows]

    def npv(rate: float) -> float:
        return sum(
            amount / (1.0 + rate) ** years
            for (_, amount), years in zip(cash_flows, year_fractions)
        )

    lower, upper = -0.999999, 1.0
    lower_value, upper_value = npv(lower), npv(upper)
    while lower_value * upper_value > 0 and upper < 1_000_000:
        upper = upper * 2.0 + 1.0
        upper_value = npv(upper)
    if lower_value * upper_value > 0:
        raise ValueError("Could not bracket an annualized money-weighted return for these cash flows.")
    for _ in range(200):
        middle = (lower + upper) / 2.0
        middle_value = npv(middle)
        if abs(middle_value) < 1e-10:
            return middle
        if lower_value * middle_value <= 0:
            upper, upper_value = middle, middle_value
        else:
            lower, lower_value = middle, middle_value
    return (lower + upper) / 2.0


def summary_metrics(result: SimulationResult, benchmark_name: str = "Benchmark") -> dict[str, Any]:
    """Calculate total return, TWR, capital invested, and benchmark excess returns."""
    portfolio = result.portfolio
    benchmark = result.benchmark
    ending = float(portfolio["portfolio_value"].iloc[-1])
    invested = float(portfolio["invested_capital"].iloc[-1])
    benchmark_ending = float(benchmark["portfolio_value"].iloc[-1])
    benchmark_invested = float(benchmark["invested_capital"].iloc[-1])
    total_return = ending / invested - 1.0
    benchmark_total_return = benchmark_ending / benchmark_invested - 1.0
    twr = float(portfolio["twr_index"].iloc[-1] - 1.0)
    benchmark_twr = float(benchmark["twr_index"].iloc[-1] - 1.0)
    money_weighted = money_weighted_return(portfolio)
    benchmark_money_weighted = money_weighted_return(benchmark)
    return {
        "Metric": "Results",
        "Total Return": total_return,
        "Benchmark Total Return": benchmark_total_return,
        "Time-Weighted Return": twr,
        "Benchmark Time-Weighted Return": benchmark_twr,
        "Money-Weighted Return": money_weighted,
        "Benchmark Money-Weighted Return": benchmark_money_weighted,
        "Invested Capital": invested,
        "Benchmark Invested Capital": benchmark_invested,
        "Ending Value": ending,
        f"{benchmark_name} Ending Value": benchmark_ending,
        "Outperformance vs Benchmark (TWR)": twr - benchmark_twr,
        "Outperformance vs Benchmark (MWR)": money_weighted - benchmark_money_weighted,
        "Outperformance vs Benchmark (Total Return)": total_return - benchmark_total_return,
    }


def max_drawdown(*args: Any, **kwargs: Any) -> None:
    """Extension hook for future drawdown analytics."""
    raise NotImplementedError("Max drawdown analytics are planned for a future phase.")


def sharpe_ratio(*args: Any, **kwargs: Any) -> None:
    """Extension hook for future risk-adjusted return analytics."""
    raise NotImplementedError("Sharpe ratio analytics are planned for a future phase.")
