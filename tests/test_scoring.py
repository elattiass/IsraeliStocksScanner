from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from israeli_stock_radar.models import TechnicalSnapshot
from israeli_stock_radar.scoring import score_snapshot


def _snapshot(**overrides) -> TechnicalSnapshot:
    base = TechnicalSnapshot(
        ticker="TEST.TA",
        name="Test",
        test_date=date(2026, 6, 27),
        close=100.0,
        ma50=95.0,
        ma100=90.0,
        rsi14=55.0,
        volume=120.0,
        volume_ma20=100.0,
        previous_open=90.0,
        previous_high=99.0,
    )
    return replace(base, **overrides)


def test_all_checks_can_score_full_points() -> None:
    score = score_snapshot(_snapshot())

    assert score.final_score == pytest.approx(5.0)
    assert score.status == "עלתה לרדאר לבדיקה"


def test_ma50_three_percent_boundary() -> None:
    assert score_snapshot(_snapshot(close=97.0, ma50=100.0)).check_2 == 0.5
    assert score_snapshot(_snapshot(close=96.99, ma50=100.0)).check_2 == 0.0


@pytest.mark.parametrize(
    ("rsi14", "expected"),
    [
        (50.0, 1.0),
        (65.0, 1.0),
        (45.0, 0.5),
        (49.99, 0.5),
        (65.01, 0.5),
        (70.0, 0.5),
        (44.99, 0.0),
        (70.01, 0.0),
    ],
)
def test_rsi_boundary_precedence(rsi14: float, expected: float) -> None:
    assert score_snapshot(_snapshot(rsi14=rsi14)).check_3 == expected


@pytest.mark.parametrize(
    ("volume", "expected"),
    [
        (120.0, 1.0),
        (119.99, 0.5),
        (100.0, 0.5),
        (99.99, 0.0),
    ],
)
def test_volume_boundaries(volume: float, expected: float) -> None:
    assert score_snapshot(_snapshot(volume=volume, volume_ma20=100.0)).check_4 == expected


def test_previous_day_boundaries() -> None:
    assert score_snapshot(_snapshot(close=101.0, previous_high=100.0)).check_5 == 1.0
    assert score_snapshot(_snapshot(close=95.0, previous_open=90.0, previous_high=100.0)).check_5 == 0.5
    assert score_snapshot(_snapshot(close=90.0, previous_open=90.0, previous_high=100.0)).check_5 == 0.0
