from __future__ import annotations

import pandas as pd
import pytest

from israeli_stock_radar.indicators import (
    rsi_for_test_date,
    simple_moving_average_before,
    volume_average_before,
)


def test_moving_average_excludes_test_date() -> None:
    close = pd.Series(range(1, 121))
    test_position = len(close) - 1

    assert simple_moving_average_before(close, test_position, 100) == pytest.approx(69.5)
    assert simple_moving_average_before(close, test_position, 50) == pytest.approx(94.5)


def test_volume_average_excludes_test_date() -> None:
    volume = pd.Series(range(1, 31))
    test_position = len(volume) - 1

    assert volume_average_before(volume, test_position, 20) == pytest.approx(19.5)


def test_rsi_for_test_date_uses_prices_through_test_date() -> None:
    close = pd.Series(range(1, 31))
    test_position = len(close) - 1

    assert rsi_for_test_date(close, test_position, 14) == pytest.approx(100.0)


def test_rsi_flat_prices_returns_neutral_value() -> None:
    close = pd.Series([10.0] * 30)
    test_position = len(close) - 1

    assert rsi_for_test_date(close, test_position, 14) == pytest.approx(50.0)
