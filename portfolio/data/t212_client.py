"""Small authenticated wrapper for the Trading 212 public API."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import requests
from dotenv import load_dotenv


class Trading212Error(RuntimeError):
    """Raised when Trading 212 returns an API or transport error."""


@dataclass
class Trading212Client:
    """Trading 212 adapter; disabled until both API credentials are configured."""

    api_key: str | None = None
    api_secret: str | None = None
    environment: str = "live"
    timeout: float = 20.0

    @classmethod
    def from_environment(cls) -> "Trading212Client":
        """Load API credentials from environment or Streamlit secrets."""
        load_dotenv()
        key = os.getenv("T212_API_KEY")
        secret = os.getenv("T212_API_SECRET")
        environment = os.getenv("T212_ENVIRONMENT", "live")
        try:
            import streamlit as st
            from streamlit.errors import StreamlitSecretNotFoundError

            try:
                secrets = st.secrets
                key = key or secrets.get("T212_API_KEY")
                secret = secret or secrets.get("T212_API_SECRET")
                environment = secrets.get("T212_ENVIRONMENT", environment)
            except StreamlitSecretNotFoundError:
                pass
        except ImportError:
            pass
        return cls(key, secret, environment)

    @property
    def enabled(self) -> bool:
        """Whether API requests can be authenticated."""
        return bool(self.api_key and self.api_secret)

    @property
    def base_url(self) -> str:
        """Return API base URL for live or demo account."""
        if self.environment not in {"live", "demo"}:
            raise ValueError("T212_ENVIRONMENT must be 'live' or 'demo'.")
        host = "live" if self.environment == "live" else "demo"
        return f"https://{host}.trading212.com/api/v0"

    def _get(self, path: str) -> Any:
        if not self.enabled:
            raise Trading212Error("Trading 212 API credentials are not configured.")
        response = requests.get(
            f"{self.base_url}{path}",
            auth=(self.api_key, self.api_secret),
            timeout=self.timeout,
        )
        if not response.ok:
            raise Trading212Error(f"Trading 212 returned HTTP {response.status_code}: {response.text[:300]}")
        return response.json()

    def get_instruments(self) -> list[dict[str, Any]]:
        """Fetch available instrument metadata."""
        return self._get("/equity/metadata/instruments")

    def get_positions(self) -> list[dict[str, Any]]:
        """Fetch current account equity positions."""
        return self._get("/equity/account/portfolio")

    def get_account_info(self) -> dict[str, Any]:
        """Fetch account cash and account metadata."""
        return self._get("/equity/account/summary")

    def get_pies(self) -> list[dict[str, Any]]:
        """Fetch pies available on the account."""
        return self._get("/equity/pies")
