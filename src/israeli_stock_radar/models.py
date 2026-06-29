"""Typed data structures used by the screener."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Stock:
    ticker: str
    name: str


@dataclass(frozen=True)
class TechnicalSnapshot:
    ticker: str
    name: str
    test_date: date
    close: float
    ma50: float
    ma100: float
    rsi14: float
    volume: float
    volume_ma20: float
    previous_open: float
    previous_high: float
    data_source: str = "Unknown"


@dataclass(frozen=True)
class ScoreBreakdown:
    check_1: float
    check_2: float
    check_3: float
    check_4: float
    check_5: float
    final_score: float
    status: str
    explanation: str
