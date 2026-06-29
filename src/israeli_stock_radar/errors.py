"""Application-specific exceptions and error payloads."""

from __future__ import annotations

from dataclasses import dataclass


class RadarError(Exception):
    """Base class for expected Israeli Stock Radar errors."""


class StockListError(RadarError):
    """Raised when the stocks CSV cannot be loaded or validated."""


class DataLoadError(RadarError):
    """Raised when a ticker cannot be downloaded or normalized."""


class IndicatorError(RadarError):
    """Raised when technical indicators cannot be calculated."""


@dataclass(frozen=True)
class TickerError:
    """A user-facing per-ticker error collected during a scan."""

    ticker: str
    name: str
    message: str
