from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app
from app import _apply_result_filters
from israeli_stock_radar.errors import TickerError


def test_apply_result_filters_searches_by_ticker() -> None:
    filtered = _apply_result_filters(_results_frame(), min_score=0, radar_only=False, search_query="teva")

    assert list(filtered["ticker"]) == ["TEVA.TA"]


def test_apply_result_filters_searches_by_name() -> None:
    filtered = _apply_result_filters(_results_frame(), min_score=0, radar_only=False, search_query="Leumi")

    assert list(filtered["ticker"]) == ["LUMI.TA"]


def test_apply_result_filters_combines_search_and_min_score() -> None:
    filtered = _apply_result_filters(_results_frame(), min_score=3.5, radar_only=False, search_query="Bank")

    assert list(filtered["ticker"]) == ["LUMI.TA"]


def test_apply_result_filters_combines_search_and_radar_only() -> None:
    filtered = _apply_result_filters(_results_frame(), min_score=0, radar_only=True, search_query="bank")

    assert list(filtered["ticker"]) == ["LUMI.TA"]


def test_last_scan_cache_round_trip(tmp_path, monkeypatch) -> None:
    _patch_scan_cache_paths(tmp_path, monkeypatch)
    results = _results_frame()
    errors = [TickerError("BAD.TA", "Bad", "missing data")]

    app._save_last_scan_cache(
        results=results,
        errors=errors,
        summary="3 scanned · 3 valid · 1 errors",
        data_sources=["yfinance"],
    )
    cached = app._load_last_scan_cache()

    assert cached is not None
    assert list(cached["results"]["ticker"]) == ["TEVA.TA", "LUMI.TA", "POLI.TA"]
    assert cached["errors"] == errors
    assert cached["summary"] == "3 scanned · 3 valid · 1 errors"
    assert cached["data_sources"] == ["yfinance"]


def test_last_scan_cache_preserves_empty_results_with_errors(tmp_path, monkeypatch) -> None:
    _patch_scan_cache_paths(tmp_path, monkeypatch)
    errors = [TickerError("BAD.TA", "Bad", "no prices")]

    app._save_last_scan_cache(
        results=pd.DataFrame(),
        errors=errors,
        summary="1 scanned · 0 valid · 1 errors",
        data_sources=[],
    )
    cached = app._load_last_scan_cache()

    assert cached is not None
    assert cached["results"].empty
    assert list(cached["results"].columns) == app.SCAN_RESULT_COLUMNS
    assert cached["errors"] == errors


def _patch_scan_cache_paths(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(app, "SCAN_CACHE_DIR", tmp_path)
    monkeypatch.setattr(app, "SCAN_RESULTS_CACHE_PATH", tmp_path / "results.csv")
    monkeypatch.setattr(app, "SCAN_ERRORS_CACHE_PATH", tmp_path / "errors.json")
    monkeypatch.setattr(app, "SCAN_META_CACHE_PATH", tmp_path / "meta.json")


def _results_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ticker": ["TEVA.TA", "LUMI.TA", "POLI.TA"],
            "name": ["Teva", "Bank Leumi", "Bank Hapoalim"],
            "final_score": [5.0, 3.5, 2.5],
        }
    )
