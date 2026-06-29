"""Technical indicator calculations."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .errors import IndicatorError


def simple_moving_average_before(series: pd.Series, test_position: int, window: int) -> float:
    """Return the average of the exact trading window before the test date."""

    values = _window_before(series, test_position, window, positive=False)
    return float(values.mean())


def volume_average_before(series: pd.Series, test_position: int, window: int = 20) -> float:
    """Return the average trading volume before the test date."""

    values = _window_before(series, test_position, window, positive=True)
    average = float(values.mean())
    if average <= 0:
        raise IndicatorError("ממוצע נפח המסחר אינו תקין.")
    return average


def rsi_wilder(close: pd.Series, period: int = 14) -> pd.Series:
    """Calculate Wilder's RSI for a close-price series."""

    close = pd.to_numeric(close, errors="coerce")
    if close.isna().any():
        raise IndicatorError("לא ניתן לחשב RSI כאשר חסרים שערי סגירה.")
    if len(close) < period + 1:
        raise IndicatorError(f"נדרשים לפחות {period + 1} שערי סגירה לחישוב RSI.")

    deltas = close.diff()
    gains = deltas.clip(lower=0).to_numpy(dtype=float)
    losses = (-deltas.clip(upper=0)).to_numpy(dtype=float)
    rsi_values = np.full(len(close), np.nan, dtype=float)

    average_gain = float(np.mean(gains[1 : period + 1]))
    average_loss = float(np.mean(losses[1 : period + 1]))
    rsi_values[period] = _rsi_from_averages(average_gain, average_loss)

    for index in range(period + 1, len(close)):
        average_gain = ((average_gain * (period - 1)) + gains[index]) / period
        average_loss = ((average_loss * (period - 1)) + losses[index]) / period
        rsi_values[index] = _rsi_from_averages(average_gain, average_loss)

    return pd.Series(rsi_values, index=close.index, name=f"RSI{period}")


def rsi_for_test_date(close: pd.Series, test_position: int, period: int = 14) -> float:
    """Return RSI for the test date, using prices through that date."""

    if test_position < period:
        raise IndicatorError(f"אין מספיק היסטוריה לחישוב RSI{period}.")

    through_test_date = close.iloc[: test_position + 1]
    rsi_series = rsi_wilder(through_test_date, period=period)
    value = rsi_series.iloc[-1]
    if pd.isna(value):
        raise IndicatorError(f"לא ניתן לחשב RSI{period} לתאריך הבדיקה.")
    return float(value)


def _window_before(series: pd.Series, test_position: int, window: int, positive: bool) -> pd.Series:
    if test_position < window:
        raise IndicatorError(f"אין מספיק ימי מסחר לחישוב ממוצע {window}.")

    values = pd.to_numeric(series.iloc[test_position - window : test_position], errors="coerce")
    if len(values) != window or values.isna().any():
        raise IndicatorError(f"חסרים נתונים בחלון {window} הימים שלפני תאריך הבדיקה.")
    if positive and (values <= 0).any():
        raise IndicatorError(f"נפח המסחר בחלון {window} הימים אינו תקין.")
    return values


def _rsi_from_averages(average_gain: float, average_loss: float) -> float:
    if average_loss == 0 and average_gain == 0:
        return 50.0
    if average_loss == 0:
        return 100.0
    if average_gain == 0:
        return 0.0
    relative_strength = average_gain / average_loss
    return 100.0 - (100.0 / (1.0 + relative_strength))
