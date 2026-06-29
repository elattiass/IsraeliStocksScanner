from __future__ import annotations

import pandas as pd
import pytest

from israeli_stock_radar import data_loader
from israeli_stock_radar.data_loader import (
    fetch_daily_data_with_fallback,
    fetch_eodhd_daily_data,
    load_stockanalysis_tase_universe,
    load_tase_universe,
    normalize_eodhd_market_data,
    normalize_eodhd_stock_universe,
    normalize_stockanalysis_tase_universe,
    stocks_from_frame,
)
from israeli_stock_radar.errors import DataLoadError, StockListError


def test_normalize_eodhd_market_data_maps_ohlcv_columns() -> None:
    payload = [
        {"date": "2026-06-24", "open": 100, "high": 108, "low": 99, "close": 106, "volume": 1200},
        {"date": "2026-06-25", "open": 106, "high": 111, "low": 105, "close": 110, "volume": 1500},
    ]

    frame = normalize_eodhd_market_data(payload, "TEST.TA")

    assert list(frame.columns) == ["Open", "High", "Close", "Volume"]
    assert frame.index[0] == pd.Timestamp("2026-06-24")
    assert frame.loc[pd.Timestamp("2026-06-25"), "Close"] == pytest.approx(110.0)


def test_stocks_from_frame_validates_uploaded_stock_list() -> None:
    frame = pd.DataFrame(
        {
            "ticker": [" TEVA.TA ", "NICE.TA", "TEVA.TA", ""],
            "name": [" Teva ", "NICE", "Duplicate", "Empty"],
        }
    )

    stocks = stocks_from_frame(frame, source_name="uploaded")

    assert [stock.ticker for stock in stocks] == ["TEVA.TA", "NICE.TA"]
    assert [stock.name for stock in stocks] == ["Teva", "NICE"]


def test_fetch_with_fallback_uses_yfinance_when_eodhd_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_eodhd(*args, **kwargs) -> pd.DataFrame:
        raise DataLoadError("eodhd down")

    def succeed_yfinance(ticker: str) -> pd.DataFrame:
        frame = _market_frame()
        frame.attrs["data_source"] = "yfinance"
        return frame

    monkeypatch.setattr(data_loader, "fetch_eodhd_daily_data", fail_eodhd)
    monkeypatch.setattr(data_loader, "fetch_daily_data", succeed_yfinance)

    frame = fetch_daily_data_with_fallback("TEST.TA", eodhd_api_key="key")

    assert frame.attrs["data_source"] == "yfinance fallback"
    assert frame.attrs["provider_error"] == "eodhd down"


def test_fetch_with_fallback_reports_both_provider_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        data_loader,
        "fetch_eodhd_daily_data",
        lambda *args, **kwargs: (_ for _ in ()).throw(DataLoadError("eodhd down")),
    )
    monkeypatch.setattr(
        data_loader,
        "fetch_daily_data",
        lambda ticker: (_ for _ in ()).throw(DataLoadError("yf down")),
    )

    with pytest.raises(DataLoadError, match="EODHD נכשל: eodhd down"):
        fetch_daily_data_with_fallback("TEST.TA", eodhd_api_key="key")


def test_fetch_eodhd_daily_data_reuses_same_day_cache(tmp_path) -> None:
    session = _FakeSession(
        [
            {"date": "2026-06-24", "open": 100, "high": 108, "close": 106, "volume": 1200},
            {"date": "2026-06-25", "open": 106, "high": 111, "close": 110, "volume": 1500},
        ]
    )

    fresh = fetch_eodhd_daily_data("TEST.TA", api_key="key", cache_dir=tmp_path, session=session)
    cached = fetch_eodhd_daily_data("TEST.TA", api_key="key", cache_dir=tmp_path, session=session)

    assert session.calls == 1
    assert fresh.attrs["data_source"] == "EODHD"
    assert cached.attrs["data_source"] == "EODHD cache"
    assert cached.loc[pd.Timestamp("2026-06-25"), "Volume"] == pytest.approx(1500.0)


def test_normalize_eodhd_stock_universe_keeps_tase_stocks_only() -> None:
    payload = [
        {"Code": "TEVA", "Name": "Teva", "Exchange": "TA", "Type": "Common Stock"},
        {"Code": "NICE.TA", "Name": "NICE", "Exchange": "TA", "Type": "Common Stock"},
        {"Code": "ETF1", "Name": "ETF", "Exchange": "TA", "Type": "ETF"},
        {"Code": "BOND1", "Name": "Bond", "Exchange": "TA", "Type": "Bond"},
        {"Code": "AAPL", "Name": "Apple", "Exchange": "US", "Type": "Common Stock"},
    ]

    stocks = normalize_eodhd_stock_universe(payload)

    assert [stock.ticker for stock in stocks] == ["NICE.TA", "TEVA.TA"]
    assert [stock.name for stock in stocks] == ["NICE", "Teva"]


def test_load_tase_universe_writes_and_reuses_cache_without_key(tmp_path) -> None:
    cache_path = tmp_path / "tase_stocks.csv"
    session = _FakeSession(
        [
            {"Code": "TEVA", "Name": "Teva", "Exchange": "TA", "Type": "Common Stock"},
            {"Code": "NICE", "Name": "NICE", "Exchange": "TA", "Type": "Common Stock"},
        ]
    )

    fresh = load_tase_universe(eodhd_api_key="key", cache_path=cache_path, session=session)
    cached = load_tase_universe(eodhd_api_key=None, cache_path=cache_path)

    assert session.calls == 1
    assert [stock.ticker for stock in fresh] == ["NICE.TA", "TEVA.TA"]
    assert [stock.ticker for stock in cached] == ["NICE.TA", "TEVA.TA"]


def test_load_tase_universe_without_key_or_cache_has_clear_error(tmp_path) -> None:
    with pytest.raises(StockListError, match="נדרש מפתח EODHD API"):
        load_tase_universe(eodhd_api_key=None, cache_path=tmp_path / "missing.csv")


def test_normalize_stockanalysis_tase_universe_maps_symbols_to_yfinance_tickers() -> None:
    html = """
    <html>
      <body>
        <table>
          <thead>
            <tr><th>No.</th><th>Symbol</th><th>Company Name</th></tr>
          </thead>
          <tbody>
            <tr><td>1</td><td>TEVA</td><td>Teva</td></tr>
            <tr><td>2</td><td>NICE.TA</td><td>NICE</td></tr>
            <tr><td>3</td><td>ABC.DEF</td><td>Dot Symbol</td></tr>
          </tbody>
        </table>
      </body>
    </html>
    """

    stocks = normalize_stockanalysis_tase_universe(html)

    assert [stock.ticker for stock in stocks] == ["ABC-DEF.TA", "NICE.TA", "TEVA.TA"]
    assert [stock.name for stock in stocks] == ["Dot Symbol", "NICE", "Teva"]


def test_load_stockanalysis_tase_universe_writes_cache(tmp_path) -> None:
    cache_path = tmp_path / "stockanalysis.csv"
    session = _FakeHtmlSession(
        """
        <table>
          <tr><th>No.</th><th>Symbol</th><th>Company Name</th></tr>
          <tr><td>1</td><td>TEVA</td><td>Teva</td></tr>
          <tr><td>2</td><td>NICE</td><td>NICE</td></tr>
        </table>
        """
    )

    stocks = load_stockanalysis_tase_universe(cache_path=cache_path, session=session)
    cached = load_stockanalysis_tase_universe(cache_path=cache_path)

    assert session.calls == 1
    assert [stock.ticker for stock in stocks] == ["NICE.TA", "TEVA.TA"]
    assert [stock.ticker for stock in cached] == ["NICE.TA", "TEVA.TA"]


def test_load_stockanalysis_tase_universe_falls_back_to_stale_cache(tmp_path) -> None:
    cache_path = tmp_path / "stockanalysis.csv"
    cache_path.write_text("ticker,name\nTEVA.TA,Teva\n", encoding="utf-8")

    stocks = load_stockanalysis_tase_universe(
        cache_path=cache_path,
        force_refresh=True,
        session=_FailingSession(),
    )

    assert [stock.ticker for stock in stocks] == ["TEVA.TA"]


def _market_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Open": [100.0, 106.0],
            "High": [108.0, 111.0],
            "Close": [106.0, 110.0],
            "Volume": [1200.0, 1500.0],
        },
        index=pd.date_range("2026-06-24", periods=2, freq="B"),
    )


class _FakeSession:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        return _FakeResponse(self.payload)


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self.payload


class _FakeHtmlSession:
    def __init__(self, html: str):
        self.html = html
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        return _FakeHtmlResponse(self.html)


class _FakeHtmlResponse:
    def __init__(self, html: str):
        self.text = html

    def raise_for_status(self) -> None:
        return None


class _FailingSession:
    def get(self, *args, **kwargs):
        raise RuntimeError("offline")
