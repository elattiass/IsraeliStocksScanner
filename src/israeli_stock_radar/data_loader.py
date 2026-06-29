"""Stock-list and market-data loading."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import os
from pathlib import Path
import re
from typing import Any

import pandas as pd

from .errors import DataLoadError, StockListError
from .models import Stock

REQUIRED_STOCK_COLUMNS = ("ticker", "name")
REQUIRED_MARKET_COLUMNS = ("Open", "High", "Close", "Volume")
EODHD_API_KEY_ENV = "EODHD_API_KEY"
EODHD_BASE_URL = "https://eodhd.com/api/eod"
EODHD_EXCHANGE_SYMBOL_LIST_URL = "https://eodhd.com/api/exchange-symbol-list"
STOCKANALYSIS_TASE_URL = "https://stockanalysis.com/list/tel-aviv-stock-exchange/"
TASE_EXCHANGE_CODE = "TA"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EODHD_CACHE_DIR = PROJECT_ROOT / "data" / "cache" / "eodhd"
DEFAULT_UNIVERSE_CACHE_DIR = PROJECT_ROOT / "data" / "cache" / "universe"
DEFAULT_TASE_UNIVERSE_CACHE_PATH = DEFAULT_UNIVERSE_CACHE_DIR / "tase_stocks.csv"
DEFAULT_STOCKANALYSIS_TASE_CACHE_PATH = DEFAULT_UNIVERSE_CACHE_DIR / "tase_stockanalysis.csv"
DEFAULT_EODHD_LOOKBACK_DAYS = 460


def load_stock_list(path: str | Path) -> list[Stock]:
    """Load the user-maintained stock universe from CSV."""

    csv_path = Path(path)
    if not csv_path.exists():
        raise StockListError(f"לא נמצא קובץ מניות בנתיב: {csv_path}")

    try:
        frame = pd.read_csv(csv_path)
    except Exception as exc:  # pragma: no cover - pandas-specific text varies
        raise StockListError(f"לא ניתן לקרוא את קובץ המניות: {exc}") from exc

    return stocks_from_frame(frame)


def stocks_from_frame(frame: pd.DataFrame, source_name: str = "קובץ המניות") -> list[Stock]:
    """Validate and convert a stock-list DataFrame into Stock objects."""

    missing = [column for column in REQUIRED_STOCK_COLUMNS if column not in frame.columns]
    if missing:
        joined = ", ".join(missing)
        raise StockListError(f"{source_name} חייב לכלול את העמודות: {joined}")

    frame = frame.loc[:, REQUIRED_STOCK_COLUMNS].copy()
    frame["ticker"] = frame["ticker"].astype(str).str.strip()
    frame["name"] = frame["name"].astype(str).str.strip()
    frame = frame[(frame["ticker"] != "") & (frame["name"] != "")]
    frame = frame.drop_duplicates(subset=["ticker"], keep="first")

    if frame.empty:
        raise StockListError(f"{source_name} ריק או שלא נמצאו בו טיקרים תקינים.")

    return [Stock(ticker=row.ticker, name=row.name) for row in frame.itertuples(index=False)]


def load_tase_universe(
    eodhd_api_key: str | None = None,
    cache_path: str | Path = DEFAULT_TASE_UNIVERSE_CACHE_PATH,
    force_refresh: bool = False,
    session: Any | None = None,
) -> list[Stock]:
    """Load all TASE stock tickers from EODHD, with a local cache fallback."""

    api_key = _resolve_eodhd_api_key(eodhd_api_key)
    universe_cache = Path(cache_path)
    if not force_refresh:
        cached = _load_universe_cache(universe_cache)
        if cached:
            return cached

    if not api_key:
        cached = _load_universe_cache(universe_cache, allow_stale=True)
        if cached:
            return cached
        raise StockListError("כדי לטעון את כל מניות ת״א נדרש מפתח EODHD API או cache קיים.")

    payload = _download_eodhd_exchange_symbols(api_key, session=session)
    stocks = normalize_eodhd_stock_universe(payload)
    if not stocks:
        raise StockListError("לא נמצאו מניות ת״א תקינות בתשובת EODHD.")

    _write_universe_cache(stocks, universe_cache)
    return stocks


def load_stockanalysis_tase_universe(
    cache_path: str | Path = DEFAULT_STOCKANALYSIS_TASE_CACHE_PATH,
    force_refresh: bool = False,
    session: Any | None = None,
) -> list[Stock]:
    """Load TASE stock tickers from StockAnalysis, with a local cache fallback."""

    universe_cache = Path(cache_path)
    if not force_refresh:
        cached = _load_universe_cache(universe_cache)
        if cached:
            return cached

    try:
        html = _download_stockanalysis_tase_page(session=session)
        stocks = normalize_stockanalysis_tase_universe(html)
    except StockListError:
        cached = _load_universe_cache(universe_cache, allow_stale=True)
        if cached:
            return cached
        raise

    if not stocks:
        cached = _load_universe_cache(universe_cache, allow_stale=True)
        if cached:
            return cached
        raise StockListError("לא נמצאו מניות ת״א תקינות ב-StockAnalysis.")

    _write_universe_cache(stocks, universe_cache)
    return stocks


def normalize_stockanalysis_tase_universe(html: str) -> list[Stock]:
    """Normalize the StockAnalysis TASE stock-list table into app Stock objects."""

    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise StockListError("הספרייה beautifulsoup4 אינה מותקנת.") from exc

    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if table is None:
        raise StockListError("לא נמצאה טבלת מניות בעמוד StockAnalysis.")

    headers = [cell.get_text(" ", strip=True).casefold() for cell in table.find_all("th")]
    try:
        symbol_index = headers.index("symbol")
        name_index = headers.index("company name")
    except ValueError as exc:
        raise StockListError("טבלת StockAnalysis לא כוללת עמודות Symbol ו-Company Name.") from exc

    rows: list[dict[str, str]] = []
    for table_row in table.find_all("tr")[1:]:
        cells = [cell.get_text(" ", strip=True) for cell in table_row.find_all("td")]
        if len(cells) <= max(symbol_index, name_index):
            continue

        symbol = cells[symbol_index].strip()
        name = cells[name_index].strip() or symbol
        ticker = _stockanalysis_symbol_to_yfinance_ticker(symbol)
        if ticker:
            rows.append({"ticker": ticker, "name": name})

    frame = pd.DataFrame(rows)
    if frame.empty:
        return []

    frame = frame.drop_duplicates(subset=["ticker"], keep="first")
    frame = frame.sort_values("ticker").reset_index(drop=True)
    return [Stock(ticker=row.ticker, name=row.name) for row in frame.itertuples(index=False)]


def normalize_eodhd_stock_universe(payload: Any) -> list[Stock]:
    """Normalize EODHD exchange-symbol-list payload into app Stock objects."""

    if isinstance(payload, dict):
        message = payload.get("message") or payload.get("error") or payload
        raise StockListError(f"EODHD החזיר שגיאה בטעינת רשימת מניות ת״א: {message}")

    if not isinstance(payload, list) or not payload:
        raise StockListError("EODHD לא החזיר רשימת מניות לת״א.")

    rows: list[dict[str, str]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        code = str(item.get("Code") or item.get("code") or "").strip()
        name = str(item.get("Name") or item.get("name") or code).strip()
        security_type = str(item.get("Type") or item.get("type") or "").strip()
        exchange = str(item.get("Exchange") or item.get("exchange") or "").strip()
        if not code or not name:
            continue
        exchange_normalized = exchange.casefold()
        is_tase_exchange = (
            not exchange
            or exchange.upper() in {TASE_EXCHANGE_CODE, "TLV", "TASE"}
            or "tel aviv" in exchange_normalized
        )
        if not is_tase_exchange:
            continue
        if not _is_stock_security_type(security_type):
            continue

        ticker = code if code.upper().endswith(".TA") else f"{code}.TA"
        rows.append({"ticker": ticker, "name": name})

    frame = pd.DataFrame(rows)
    if frame.empty:
        return []

    frame["ticker"] = frame["ticker"].astype(str).str.strip()
    frame["name"] = frame["name"].astype(str).str.strip()
    frame = frame[(frame["ticker"] != "") & (frame["name"] != "")]
    frame = frame.drop_duplicates(subset=["ticker"], keep="first")
    frame = frame.sort_values("ticker").reset_index(drop=True)
    return [Stock(ticker=row.ticker, name=row.name) for row in frame.itertuples(index=False)]


def fetch_daily_data(ticker: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    """Download raw daily OHLCV data for one ticker using yfinance."""

    try:
        import yfinance as yf
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise DataLoadError("הספרייה yfinance אינה מותקנת.") from exc

    try:
        frame = yf.download(
            tickers=ticker,
            period=period,
            interval=interval,
            auto_adjust=False,
            actions=False,
            progress=False,
            threads=False,
        )
    except Exception as exc:
        raise DataLoadError(f"שגיאה בהורדת נתונים עבור {ticker}: {exc}") from exc

    normalized = normalize_market_data(frame, ticker)
    normalized.attrs["data_source"] = "yfinance"
    return normalized


def fetch_daily_data_with_fallback(
    ticker: str,
    eodhd_api_key: str | None = None,
) -> pd.DataFrame:
    """Fetch daily OHLCV data with EODHD first and yfinance as a fallback."""

    api_key = _resolve_eodhd_api_key(eodhd_api_key)
    if not api_key:
        return fetch_daily_data(ticker)

    try:
        return fetch_eodhd_daily_data(ticker, api_key=api_key)
    except DataLoadError as eodhd_error:
        try:
            frame = fetch_daily_data(ticker)
        except DataLoadError as yfinance_error:
            raise DataLoadError(
                f"EODHD נכשל: {eodhd_error} | yfinance נכשל: {yfinance_error}"
            ) from yfinance_error

        frame.attrs["data_source"] = "yfinance fallback"
        frame.attrs["provider_error"] = str(eodhd_error)
        return frame


def fetch_eodhd_daily_data(
    ticker: str,
    api_key: str,
    cache_dir: str | Path = DEFAULT_EODHD_CACHE_DIR,
    lookback_days: int = DEFAULT_EODHD_LOOKBACK_DAYS,
    session: Any | None = None,
) -> pd.DataFrame:
    """Download raw daily OHLCV data for one ticker using EODHD."""

    cached = _load_fresh_eodhd_cache(ticker, Path(cache_dir))
    if cached is not None:
        cached.attrs["data_source"] = "EODHD cache"
        return cached

    payload = _download_eodhd_payload(
        ticker=ticker,
        api_key=api_key,
        lookback_days=lookback_days,
        session=session,
    )
    normalized = normalize_eodhd_market_data(payload, ticker)
    normalized.attrs["data_source"] = "EODHD"
    _write_eodhd_cache(ticker, normalized, Path(cache_dir))
    return normalized


def normalize_eodhd_market_data(payload: Any, ticker: str) -> pd.DataFrame:
    """Normalize an EODHD JSON payload into raw Open/High/Close/Volume columns."""

    if isinstance(payload, dict):
        message = payload.get("message") or payload.get("error") or payload
        raise DataLoadError(f"EODHD החזיר שגיאה עבור {ticker}: {message}")

    if not isinstance(payload, list) or not payload:
        raise DataLoadError(f"EODHD לא החזיר נתוני מסחר עבור {ticker}.")

    frame = pd.DataFrame(payload)
    required = {
        "date": "date",
        "open": "Open",
        "high": "High",
        "close": "Close",
        "volume": "Volume",
    }
    missing = [column for column in required if column not in frame.columns]
    if missing:
        joined = ", ".join(missing)
        raise DataLoadError(f"חסרות עמודות בתשובת EODHD עבור {ticker}: {joined}")

    frame = frame.loc[:, list(required)].rename(columns=required)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"]).set_index("date")
    return normalize_market_data(frame, ticker)


def normalize_market_data(frame: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Normalize a yfinance frame into raw Open/High/Close/Volume columns."""

    if frame is None or frame.empty:
        raise DataLoadError(f"לא התקבלו נתונים עבור {ticker}.")

    normalized = _flatten_yfinance_columns(frame, ticker)
    missing = [column for column in REQUIRED_MARKET_COLUMNS if column not in normalized.columns]
    if missing:
        joined = ", ".join(missing)
        raise DataLoadError(f"חסרות עמודות נתוני מסחר עבור {ticker}: {joined}")

    normalized = normalized.loc[:, REQUIRED_MARKET_COLUMNS].copy()
    for column in REQUIRED_MARKET_COLUMNS:
        normalized[column] = pd.to_numeric(normalized[column], errors="coerce")

    normalized = normalized.dropna(subset=REQUIRED_MARKET_COLUMNS)
    normalized = normalized.sort_index()

    if normalized.empty:
        raise DataLoadError(f"אין שורות מסחר תקינות עבור {ticker}.")

    return normalized


def _resolve_eodhd_api_key(api_key: str | None = None) -> str | None:
    candidate = (api_key or "").strip()
    if candidate:
        return candidate

    candidate = os.getenv(EODHD_API_KEY_ENV, "").strip()
    if candidate:
        return candidate

    return None


def _download_eodhd_payload(
    ticker: str,
    api_key: str,
    lookback_days: int,
    session: Any | None = None,
) -> Any:
    try:
        import requests
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise DataLoadError("הספרייה requests אינה מותקנת.") from exc

    client = session or requests
    start_date = date.today() - timedelta(days=lookback_days)
    params = {
        "api_token": api_key,
        "fmt": "json",
        "from": start_date.isoformat(),
    }

    try:
        response = client.get(
            f"{EODHD_BASE_URL}/{ticker}",
            params=params,
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        raise DataLoadError(f"שגיאה בהורדת נתונים מ-EODHD עבור {ticker}: {exc}") from exc

    return payload


def _download_eodhd_exchange_symbols(api_key: str, session: Any | None = None) -> Any:
    try:
        import requests
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise StockListError("הספרייה requests אינה מותקנת.") from exc

    client = session or requests
    params = {
        "api_token": api_key,
        "fmt": "json",
    }

    try:
        response = client.get(
            f"{EODHD_EXCHANGE_SYMBOL_LIST_URL}/{TASE_EXCHANGE_CODE}",
            params=params,
            timeout=30,
        )
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        raise StockListError(f"שגיאה בטעינת רשימת מניות ת״א מ-EODHD: {exc}") from exc


def _download_stockanalysis_tase_page(session: Any | None = None) -> str:
    try:
        import requests
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise StockListError("הספרייה requests אינה מותקנת.") from exc

    client = session or requests
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; IsraeliStockRadar/1.0; personal-use)",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    try:
        response = client.get(STOCKANALYSIS_TASE_URL, headers=headers, timeout=30)
        response.raise_for_status()
        return response.text
    except Exception as exc:
        raise StockListError(f"שגיאה בטעינת רשימת מניות ת״א מ-StockAnalysis: {exc}") from exc


def _stockanalysis_symbol_to_yfinance_ticker(symbol: str) -> str:
    raw_symbol = symbol.strip().upper()
    if not raw_symbol:
        return ""

    if raw_symbol.endswith(".TA"):
        return raw_symbol

    normalized = raw_symbol.replace(".", "-")
    return f"{normalized}.TA"


def _load_universe_cache(cache_path: Path, allow_stale: bool = False) -> list[Stock]:
    if not cache_path.exists():
        return []

    if not allow_stale:
        modified_date = datetime.fromtimestamp(cache_path.stat().st_mtime).date()
        if modified_date != date.today():
            return []

    try:
        return load_stock_list(cache_path)
    except StockListError:
        return []


def _write_universe_cache(stocks: list[Stock], cache_path: Path) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(
        [{"ticker": stock.ticker, "name": stock.name} for stock in stocks],
        columns=list(REQUIRED_STOCK_COLUMNS),
    )
    frame.to_csv(cache_path, index=False)


def _is_stock_security_type(security_type: str) -> bool:
    normalized = security_type.casefold()
    if not normalized:
        return True

    excluded = [
        "bond",
        "fund",
        "etf",
        "etn",
        "index",
        "warrant",
        "option",
        "right",
        "unit",
    ]
    if any(word in normalized for word in excluded):
        return False

    included = ["stock", "share", "equity", "common"]
    return any(word in normalized for word in included)


def _load_fresh_eodhd_cache(ticker: str, cache_dir: Path) -> pd.DataFrame | None:
    cache_path = _eodhd_cache_path(ticker, cache_dir)
    if not cache_path.exists():
        return None

    modified_date = datetime.fromtimestamp(cache_path.stat().st_mtime).date()
    if modified_date != date.today():
        return None

    try:
        frame = pd.read_csv(cache_path, parse_dates=["date"]).set_index("date")
        return normalize_market_data(frame, ticker)
    except Exception:
        return None


def _write_eodhd_cache(ticker: str, frame: pd.DataFrame, cache_dir: Path) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = _eodhd_cache_path(ticker, cache_dir)
    cache_frame = frame.loc[:, REQUIRED_MARKET_COLUMNS].copy()
    cache_frame.index.name = "date"
    cache_frame.to_csv(cache_path)


def _eodhd_cache_path(ticker: str, cache_dir: Path) -> Path:
    safe_ticker = re.sub(r"[^A-Za-z0-9_.-]+", "_", ticker)
    return cache_dir / f"{safe_ticker}.csv"


def _flatten_yfinance_columns(frame: pd.DataFrame, ticker: str) -> pd.DataFrame:
    if not isinstance(frame.columns, pd.MultiIndex):
        return frame

    if ticker in frame.columns.get_level_values(-1):
        return frame.xs(ticker, axis=1, level=-1, drop_level=True)

    if ticker in frame.columns.get_level_values(0):
        return frame.xs(ticker, axis=1, level=0, drop_level=True)

    first_key = frame.columns.get_level_values(-1)[0]
    return frame.xs(first_key, axis=1, level=-1, drop_level=True)
