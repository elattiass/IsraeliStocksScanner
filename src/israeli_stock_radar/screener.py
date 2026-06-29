"""Screening orchestration for stock lists."""

from __future__ import annotations

from collections.abc import Callable, Iterable

import pandas as pd

from .data_loader import REQUIRED_MARKET_COLUMNS, fetch_daily_data_with_fallback
from .errors import DataLoadError, IndicatorError, TickerError
from .indicators import rsi_for_test_date, simple_moving_average_before, volume_average_before
from .models import Stock, TechnicalSnapshot
from .scoring import score_snapshot

MarketDataFetcher = Callable[[str], pd.DataFrame]


def scan_stocks(
    stocks: Iterable[Stock],
    fetcher: MarketDataFetcher = fetch_daily_data_with_fallback,
    progress_callback: Callable[[int, int, Stock], None] | None = None,
) -> tuple[pd.DataFrame, list[TickerError]]:
    """Scan all stocks and collect per-ticker failures instead of stopping."""

    stock_list = list(stocks)
    rows: list[dict[str, object]] = []
    errors: list[TickerError] = []

    for index, stock in enumerate(stock_list, start=1):
        if progress_callback:
            progress_callback(index, len(stock_list), stock)

        try:
            market_data = fetcher(stock.ticker)
            snapshot = build_snapshot(stock, market_data)
            score = score_snapshot(snapshot)
            rows.append(_to_row(snapshot, score))
        except (DataLoadError, IndicatorError, ValueError) as exc:
            errors.append(TickerError(stock.ticker, stock.name, str(exc)))
        except Exception as exc:  # pragma: no cover - defensive safety net
            errors.append(TickerError(stock.ticker, stock.name, f"שגיאה לא צפויה: {exc}"))

    results = pd.DataFrame(rows)
    if not results.empty:
        results = results.sort_values(
            by=["final_score", "ticker"],
            ascending=[False, True],
        ).reset_index(drop=True)

    return results, errors


def build_snapshot(stock: Stock, market_data: pd.DataFrame) -> TechnicalSnapshot:
    """Build the latest technical snapshot for one stock."""

    data_source = str(getattr(market_data, "attrs", {}).get("data_source", "Unknown"))
    frame = _validate_market_data(stock, market_data)
    if len(frame) < 101:
        raise IndicatorError("אין מספיק היסטוריה לחישוב MA100 לפני תאריך הבדיקה.")

    test_position = len(frame) - 1
    previous_position = len(frame) - 2
    if previous_position < 0:
        raise IndicatorError("אין יום מסחר קודם עבור בדיקה 5.")

    test_row = frame.iloc[test_position]
    previous_row = frame.iloc[previous_position]
    close = float(test_row["Close"])
    volume = float(test_row["Volume"])

    if volume <= 0:
        raise IndicatorError("נפח המסחר בתאריך הבדיקה חסר או אינו חיובי.")

    test_date = frame.index[test_position]
    if hasattr(test_date, "date"):
        test_date = test_date.date()

    return TechnicalSnapshot(
        ticker=stock.ticker,
        name=stock.name,
        test_date=test_date,
        close=close,
        ma50=simple_moving_average_before(frame["Close"], test_position, 50),
        ma100=simple_moving_average_before(frame["Close"], test_position, 100),
        rsi14=rsi_for_test_date(frame["Close"], test_position, 14),
        volume=volume,
        volume_ma20=volume_average_before(frame["Volume"], test_position, 20),
        previous_open=float(previous_row["Open"]),
        previous_high=float(previous_row["High"]),
        data_source=data_source,
    )


def _validate_market_data(stock: Stock, market_data: pd.DataFrame) -> pd.DataFrame:
    if market_data is None or market_data.empty:
        raise DataLoadError(f"לא התקבלו נתוני מסחר עבור {stock.ticker}.")

    missing = [column for column in REQUIRED_MARKET_COLUMNS if column not in market_data.columns]
    if missing:
        joined = ", ".join(missing)
        raise DataLoadError(f"חסרות עמודות עבור {stock.ticker}: {joined}")

    frame = market_data.loc[:, REQUIRED_MARKET_COLUMNS].copy()
    for column in REQUIRED_MARKET_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    frame = frame.dropna(subset=REQUIRED_MARKET_COLUMNS).sort_index()
    frame = frame[
        (frame["Open"] > 0)
        & (frame["High"] > 0)
        & (frame["Close"] > 0)
        & (frame["Volume"] > 0)
    ]
    if frame.empty:
        raise DataLoadError(f"אין שורות מסחר עם מחירים ונפח חיוביים עבור {stock.ticker}.")

    return frame


def _to_row(snapshot: TechnicalSnapshot, score) -> dict[str, object]:
    return {
        "name": snapshot.name,
        "ticker": snapshot.ticker,
        "test_date": snapshot.test_date,
        "close": round(snapshot.close, 4),
        "ma50": round(snapshot.ma50, 4),
        "ma100": round(snapshot.ma100, 4),
        "rsi14": round(snapshot.rsi14, 2),
        "volume": round(snapshot.volume, 2),
        "volume_ma20": round(snapshot.volume_ma20, 2),
        "check_1": score.check_1,
        "check_2": score.check_2,
        "check_3": score.check_3,
        "check_4": score.check_4,
        "check_5": score.check_5,
        "final_score": score.final_score,
        "status": score.status,
        "explanation": score.explanation,
        "data_source": snapshot.data_source,
    }
