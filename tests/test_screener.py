from __future__ import annotations

import pandas as pd

from israeli_stock_radar.errors import DataLoadError
from israeli_stock_radar.models import Stock
from israeli_stock_radar.screener import scan_stocks


def test_scan_continues_when_one_ticker_fails() -> None:
    stocks = [
        Stock(ticker="GOOD.TA", name="Good"),
        Stock(ticker="BAD.TA", name="Bad"),
    ]

    def fetcher(ticker: str) -> pd.DataFrame:
        if ticker == "BAD.TA":
            raise DataLoadError("bad ticker")
        return _valid_market_data()

    results, errors = scan_stocks(stocks, fetcher=fetcher)

    assert len(results) == 1
    assert results.loc[0, "ticker"] == "GOOD.TA"
    assert len(errors) == 1
    assert errors[0].ticker == "BAD.TA"
    assert errors[0].message == "bad ticker"


def test_scan_uses_latest_positive_volume_row_as_test_date() -> None:
    stocks = [Stock(ticker="GOOD.TA", name="Good")]
    frame = _valid_market_data()
    frame.iloc[-1, frame.columns.get_loc("Volume")] = 0.0

    results, errors = scan_stocks(stocks, fetcher=lambda _: frame)

    assert errors == []
    assert len(results) == 1
    assert str(results.loc[0, "test_date"]) == str(frame.index[-2].date())


def _valid_market_data() -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=121, freq="B")
    close = pd.Series(range(100, 221), dtype=float).to_numpy()
    frame = pd.DataFrame(
        {
            "Open": close - 1,
            "High": close + 1,
            "Close": close,
            "Volume": [100.0] * 120 + [130.0],
        },
        index=dates,
    )
    frame.iloc[-2, frame.columns.get_loc("High")] = 219.0
    return frame
