"""Reserved extension hooks for risk, factor, and trading-cost analytics."""

from __future__ import annotations

from typing import Any


def sortino_ratio(*args: Any, **kwargs: Any) -> None:
    """Future Sortino ratio implementation."""
    raise NotImplementedError("Sortino ratio analytics are not implemented in the MVP.")


def beta_alpha(*args: Any, **kwargs: Any) -> None:
    """Future benchmark beta and alpha implementation."""
    raise NotImplementedError("Beta and alpha analytics are not implemented in the MVP.")


def rolling_volatility(*args: Any, **kwargs: Any) -> None:
    """Future rolling volatility implementation."""
    raise NotImplementedError("Rolling volatility analytics are not implemented in the MVP.")


def transaction_costs(*args: Any, **kwargs: Any) -> None:
    """Future transaction costs and slippage model."""
    raise NotImplementedError("Transaction cost modeling is not implemented in the MVP.")


def threshold_rebalancing(*args: Any, **kwargs: Any) -> None:
    """Future threshold-triggered rebalancing strategy."""
    raise NotImplementedError("Threshold rebalancing is not implemented in the MVP.")


def factor_overlay(*args: Any, **kwargs: Any) -> None:
    """Future custom factor or signal overlay."""
    raise NotImplementedError("Factor overlays are not implemented in the MVP.")
