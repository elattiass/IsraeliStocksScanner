from __future__ import annotations

from datetime import datetime
from html import escape
import json
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from israeli_stock_radar.data_loader import (
    EODHD_API_KEY_ENV,
    fetch_daily_data,
    fetch_daily_data_with_fallback,
    load_stock_list,
    load_stockanalysis_tase_universe,
    load_tase_universe,
    stocks_from_frame,
)
from israeli_stock_radar.errors import StockListError, TickerError
from israeli_stock_radar.export import to_csv_bytes, to_excel_bytes
from israeli_stock_radar.models import Stock
from israeli_stock_radar.screener import scan_stocks

STOCKS_PATH = ROOT / "data" / "stocks.csv"
SCAN_CACHE_DIR = ROOT / "data" / "cache" / "latest_scan"
SCAN_RESULTS_CACHE_PATH = SCAN_CACHE_DIR / "results.csv"
SCAN_ERRORS_CACHE_PATH = SCAN_CACHE_DIR / "errors.json"
SCAN_META_CACHE_PATH = SCAN_CACHE_DIR / "meta.json"

SCAN_RESULT_COLUMNS = [
    "name",
    "ticker",
    "test_date",
    "close",
    "ma50",
    "ma100",
    "rsi14",
    "volume",
    "volume_ma20",
    "check_1",
    "check_2",
    "check_3",
    "check_4",
    "check_5",
    "final_score",
    "status",
    "explanation",
    "data_source",
]

DISPLAY_COLUMNS = {
    "name": "שם מניה",
    "ticker": "טיקר",
    "test_date": "תאריך בדיקה",
    "close": "שער סגירה",
    "ma50": "MA50",
    "ma100": "MA100",
    "rsi14": "RSI14",
    "volume": "נפח מסחר",
    "volume_ma20": "ממוצע נפח 20",
    "check_1": "בדיקה 1",
    "check_2": "בדיקה 2",
    "check_3": "בדיקה 3",
    "check_4": "בדיקה 4",
    "check_5": "בדיקה 5",
    "final_score": "ציון סופי",
    "status": "סטטוס",
    "explanation": "הסבר קצר",
    "data_source": "מקור נתונים",
}


def main() -> None:
    st.set_page_config(page_title="Israeli Stock Radar", layout="wide")
    _ensure_theme_state()
    _inject_rtl_css()

    try:
        stocks = load_stock_list(STOCKS_PATH)
    except StockListError as exc:
        st.error(str(exc))
        st.stop()

    _hydrate_last_scan_from_cache()
    _render_header(stocks)
    _render_scan_panel(stocks)

    if "scan_results" not in st.session_state:
        _render_empty_start_state()
        return

    results: pd.DataFrame = st.session_state["scan_results"]
    errors = st.session_state.get("scan_errors", [])
    _render_results(results)
    _render_errors(errors)


def _render_header(stocks: list[Stock]) -> None:
    last_scan = st.session_state.get("last_scan_summary", "No scan yet")
    provider_label = _provider_status_label()
    universe_label = _active_universe_label(stocks)
    universe_count = _active_universe_count(stocks)
    st.markdown(
        f"""
        <nav class="topbar">
            <div class="brand">
                <div class="brand-mark">ISR</div>
                <div>
                    <div class="brand-title">Israeli Stock Radar</div>
                    <div class="brand-subtitle">Technical screener for Israeli stocks</div>
                </div>
            </div>
            <div class="topbar-meta">
                <span class="live-dot"></span>
                <span>Daily scan</span>
                <span>Data: {escape(provider_label)}</span>
                <span>{escape(universe_count)}</span>
                <span>{escape(universe_label)}</span>
                <span>{escape(last_scan)}</span>
            </div>
        </nav>
        """,
        unsafe_allow_html=True,
    )
    _render_theme_control()


def _ensure_theme_state() -> None:
    if "theme_mode" not in st.session_state:
        st.session_state["theme_mode"] = "light"


def _current_theme() -> str:
    theme = str(st.session_state.get("theme_mode", "light")).lower()
    return "dark" if theme == "dark" else "light"


def _render_theme_control() -> None:
    st.markdown('<div class="theme-control-shell">', unsafe_allow_html=True)
    st.radio(
        "מצב תצוגה",
        options=["light", "dark"],
        format_func=lambda value: "Light" if value == "light" else "Dark",
        horizontal=True,
        key="theme_mode",
    )
    st.markdown("</div>", unsafe_allow_html=True)


def _render_scan_panel(stocks: list[Stock]) -> None:
    provider_label = _provider_status_label()
    universe_label = _active_universe_label(stocks)
    universe_count = _active_universe_count(stocks)
    last_scan = st.session_state.get("last_scan_summary")
    summary_text = (
        f"Last scan: {last_scan}"
        if last_scan
        else f"רשימת מניות נוכחית: {universe_label}."
    )
    results = st.session_state.get("scan_results")
    errors = st.session_state.get("scan_errors", [])
    top_ticker = "—"
    top_score = "—"
    radar_count = "—"
    if isinstance(results, pd.DataFrame) and not results.empty:
        top_ticker = str(results.iloc[0]["ticker"])
        top_score = f'{float(results.iloc[0]["final_score"]):.1f}'
        radar_count = str(int((results["final_score"] >= 4.5).sum()))

    preview_col, hero_col = st.columns([0.85, 1.15], gap="large")
    with preview_col:
        st.markdown(
            f"""
            <section class="scanner-preview">
                <div class="preview-head">
                    <div>
                        <span class="panel-label">SCAN RESULTS</span>
                        <h2>Radar overview</h2>
                    </div>
                    <span class="api-badge">{escape(provider_label)}</span>
                </div>
                <div class="mini-metrics">
                    <div>
                        <span>Total scanned</span>
                        <strong>{escape(universe_count)}</strong>
                    </div>
                    <div>
                        <span>Radar matches</span>
                        <strong>{radar_count}</strong>
                    </div>
                    <div>
                        <span>Top score</span>
                        <strong>{top_score}</strong>
                    </div>
                </div>
                <div class="top-match">
                    <span>Top match</span>
                    <strong>{escape(top_ticker)}</strong>
                    <small>{len(errors)} per-ticker errors</small>
                </div>
            </section>
            """,
            unsafe_allow_html=True,
        )
    with hero_col:
        st.markdown(
            f"""
            <section class="hero">
                <div class="hero-pill"><span class="live-dot"></span> DAILY TECHNICAL RADAR</div>
                <h1>Scan smarter.<br><span>Find radar stocks faster.</span></h1>
                <p class="hero-copy">
                    מערכת סקירה למניות ישראליות לפי שיטת ניתוח טכני מוגדרת:
                    MA100, MA50, RSI14, נפח מסחר והשוואה ליום המסחר הקודם.
                </p>
                <div class="hero-disclaimer">
                    כלי עזר לבדיקה אנושית בלבד. אין לראות במידע המלצה או ייעוץ השקעות.
                </div>
            </section>
            """,
            unsafe_allow_html=True,
        )
        button_left, button_right = st.columns([0.42, 0.58])
        _render_universe_control(stocks)
        _render_api_key_control()
        with button_left:
            if st.button("סרוק מניות", type="primary", use_container_width=True):
                _run_scan(stocks)
        with button_right:
            st.markdown(f'<div class="scan-note">{escape(summary_text)}</div>', unsafe_allow_html=True)


def _render_legacy_header() -> None:
    st.markdown(
        """
        <section class="legacy-hero">
            <div>
                <p class="eyebrow">Israeli market technical screener</p>
                <h1>Israeli Stock Radar</h1>
                <p class="hero-copy">
                    מערכת סקירה פשוטה למניות ישראליות, שמזהה מניות שעלו לרדאר לבדיקה נוספת
                    לפי שיטת ניתוח טכני מוגדרת. התוצאה היא כלי עזר לסקירה אנושית, לא המלצה ולא ייעוץ השקעות.
                </p>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _sidebar_controls(stocks: list[Stock]) -> None:
    with st.sidebar:
        st.header("הגדרות סריקה")
        st.write(f"מספר מניות בקובץ: {len(stocks)}")
        st.caption("רשימת המניות נטענת מהקובץ data/stocks.csv")


def _render_universe_control(stocks: list[Stock]) -> None:
    uploaded_stocks = _uploaded_stock_list()
    uploaded_count = len(uploaded_stocks) if uploaded_stocks else 0
    universe_options = ["local", "stockanalysis_tase", "eodhd_tase"]
    if uploaded_stocks:
        universe_options.insert(1, "uploaded")
    elif st.session_state.get("stock_universe_mode") == "uploaded":
        st.session_state["stock_universe_mode"] = "local"

    with st.container(border=True):
        st.markdown(
            """
            <div class="control-panel-head">
                <div class="panel-kicker">DATA INPUT</div>
                <div class="panel-heading">ייבוא נתונים ובחירת רשימת מניות</div>
                <div class="panel-copy">בחרו אם לסרוק קובץ מקומי, מקור חינמי אישי, או רשימת EODHD.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.file_uploader(
            "ייבוא קובץ מניות",
            type=["csv", "xlsx"],
            key="uploaded_stock_file",
            help="הקובץ צריך לכלול עמודות ticker,name. הקובץ נשאר מקומי במחשב שמריץ את האפליקציה.",
        )
        if st.session_state.get("uploaded_stock_error"):
            st.warning(st.session_state["uploaded_stock_error"])
        st.radio(
            "מקור רשימת המניות",
            options=universe_options,
            format_func=lambda value: (
                f"קובץ מקומי ({len(stocks)} מניות)"
                if value == "local"
                else f"קובץ שהועלה ({uploaded_count} מניות)"
                if value == "uploaded"
                else "כל מניות ת״א - חינמי אישי (StockAnalysis + cache)"
                if value == "stockanalysis_tase"
                else "כל מניות ת״א (EODHD + cache)"
            ),
            horizontal=False,
            key="stock_universe_mode",
        )
        if st.session_state.get("stock_universe_mode") in {"stockanalysis_tase", "eodhd_tase"}:
            st.toggle(
                "רענן את רשימת מניות ת״א לפני הסריקה",
                value=False,
                key="force_refresh_tase_universe",
                help="במקור החינמי זה מוריד מחדש את עמוד StockAnalysis. ב-EODHD זה צורך קריאת API אחת.",
            )
        if st.session_state.get("stock_universe_mode") == "eodhd_tase":
            st.toggle(
                "השתמש ב-EODHD גם למחירי המניות בסריקה רחבה",
                value=False,
                key="use_eodhd_prices_for_full_universe",
                help="לא מומלץ בתוכנית החינמית אם סורקים מאות מניות, כי כל טיקר צורך קריאת API.",
            )


def _uploaded_stock_list() -> list[Stock] | None:
    uploaded_file = st.session_state.get("uploaded_stock_file")
    if uploaded_file is None:
        st.session_state.pop("uploaded_stock_error", None)
        return None

    try:
        uploaded_file.seek(0)
        filename = str(uploaded_file.name).lower()
        if filename.endswith(".xlsx"):
            frame = pd.read_excel(uploaded_file)
        else:
            frame = pd.read_csv(uploaded_file)
        stocks = stocks_from_frame(frame, source_name="הקובץ שהועלה")
        st.session_state.pop("uploaded_stock_error", None)
        return stocks
    except Exception as exc:
        st.session_state["uploaded_stock_error"] = f"לא ניתן לייבא את קובץ המניות: {exc}"
        return None


def _render_api_key_control() -> None:
    env_key_available = bool(os.getenv(EODHD_API_KEY_ENV, "").strip())
    placeholder = (
        "מפתח קיים ממשתנה הסביבה EODHD_API_KEY"
        if env_key_available
        else "הדביקו מפתח EODHD כדי להשתמש בנתוני API"
    )
    with st.container(border=True):
        st.markdown(
            """
            <div class="control-panel-head">
                <div class="panel-kicker">DATA SOURCE</div>
                <div class="panel-heading">מקור נתוני מחיר</div>
                <div class="panel-copy">לשימוש אישי אפשר לסרוק את כל ת״א דרך StockAnalysis ללא מפתח. EODHD נשאר אופציה למי שיש לו מפתח API.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.text_input(
            "מפתח EODHD API",
            value="",
            type="password",
            key="eodhd_api_key_input",
            placeholder=placeholder,
            help="אפשר גם להגדיר את משתנה הסביבה EODHD_API_KEY במקום להקליד מפתח במסך.",
        )


def _active_eodhd_api_key() -> str | None:
    typed_key = str(st.session_state.get("eodhd_api_key_input", "")).strip()
    if typed_key:
        return typed_key

    env_key = os.getenv(EODHD_API_KEY_ENV, "").strip()
    if env_key:
        return env_key

    return None


def _provider_status_label() -> str:
    sources = st.session_state.get("last_data_sources")
    if sources:
        return " / ".join(str(source) for source in sources)

    if _use_eodhd_market_data():
        return "EODHD primary"

    return "yfinance only"


def _active_universe_label(stocks: list[Stock]) -> str:
    mode = st.session_state.get("stock_universe_mode", "local")
    if mode == "uploaded":
        uploaded = _uploaded_stock_list()
        count = len(uploaded) if uploaded else 0
        return f"קובץ שהועלה ({count})"
    if mode == "stockanalysis_tase":
        count = st.session_state.get("last_universe_count")
        if count:
            return f"כל מניות ת״א - חינמי אישי ({count})"
        return "כל מניות ת״א - חינמי אישי"
    if mode == "eodhd_tase":
        count = st.session_state.get("last_universe_count")
        if count:
            return f"כל מניות ת״א - EODHD ({count})"
        return "כל מניות ת״א - EODHD"
    return f"data/stocks.csv ({len(stocks)})"


def _active_universe_count(stocks: list[Stock]) -> str:
    mode = st.session_state.get("stock_universe_mode", "local")
    if mode == "uploaded":
        uploaded = _uploaded_stock_list()
        return str(len(uploaded)) if uploaded else "0"
    if mode in {"stockanalysis_tase", "eodhd_tase"}:
        count = st.session_state.get("last_universe_count")
        return str(count) if count else "All TASE"
    return str(len(stocks))


def _use_eodhd_market_data() -> bool:
    api_key_available = bool(_active_eodhd_api_key())
    mode = st.session_state.get("stock_universe_mode", "local")
    if mode in {"stockanalysis_tase", "eodhd_tase"}:
        return api_key_available and bool(st.session_state.get("use_eodhd_prices_for_full_universe", False))
    return api_key_available


def _summarize_data_sources(results: pd.DataFrame) -> list[str]:
    if results.empty or "data_source" not in results.columns:
        return []

    return sorted(str(source) for source in results["data_source"].dropna().unique())


def _resolve_scan_universe(local_stocks: list[Stock]) -> list[Stock]:
    mode = st.session_state.get("stock_universe_mode", "local")
    if mode == "local":
        st.session_state["last_universe_count"] = len(local_stocks)
        st.session_state["last_universe_label"] = "data/stocks.csv"
        return local_stocks

    if mode == "uploaded":
        uploaded = _uploaded_stock_list()
        if not uploaded:
            raise StockListError("לא נמצא קובץ מניות תקין לייבוא.")
        st.session_state["last_universe_count"] = len(uploaded)
        st.session_state["last_universe_label"] = "קובץ שהועלה"
        return uploaded

    force_refresh = bool(st.session_state.get("force_refresh_tase_universe", False))
    if mode == "stockanalysis_tase":
        stocks = load_stockanalysis_tase_universe(force_refresh=force_refresh)
        st.session_state["last_universe_label"] = "כל מניות ת״א - StockAnalysis"
    else:
        stocks = load_tase_universe(
            eodhd_api_key=_active_eodhd_api_key(),
            force_refresh=force_refresh,
        )
        st.session_state["last_universe_label"] = "כל מניות ת״א - EODHD"

    st.session_state["last_universe_count"] = len(stocks)
    return stocks


def _run_scan(stocks: list[Stock]) -> None:
    try:
        scan_universe = _resolve_scan_universe(stocks)
    except StockListError as exc:
        st.error(str(exc))
        return

    progress_bar = st.progress(0)
    progress_text = st.empty()

    def progress_callback(index: int, total: int, stock: Stock) -> None:
        previous_progress = 0 if total == 0 else (index - 1) / total
        progress_bar.progress(previous_progress)
        progress_text.write(f"בודק {stock.ticker} ({index}/{total})")

    with st.spinner("מוריד נתונים ומחשב ציונים..."):
        api_key = _active_eodhd_api_key()
        use_eodhd_market_data = _use_eodhd_market_data()

        def fetcher(ticker: str) -> pd.DataFrame:
            if use_eodhd_market_data:
                return fetch_daily_data_with_fallback(ticker, eodhd_api_key=api_key)
            return fetch_daily_data(ticker)

        results, errors = scan_stocks(scan_universe, fetcher=fetcher, progress_callback=progress_callback)

    progress_bar.progress(1.0)
    progress_text.write("הסריקה הסתיימה.")
    st.session_state["scan_results"] = results
    st.session_state["scan_errors"] = errors
    st.session_state["last_scan_summary"] = f"{len(scan_universe)} scanned · {len(results)} valid · {len(errors)} errors"
    st.session_state["last_data_sources"] = _summarize_data_sources(results)
    _save_last_scan_cache(
        results=results,
        errors=errors,
        summary=st.session_state["last_scan_summary"],
        data_sources=st.session_state["last_data_sources"],
    )
    st.rerun()


def _hydrate_last_scan_from_cache() -> None:
    if "scan_results" in st.session_state:
        return

    cached = _load_last_scan_cache()
    if cached is None:
        return

    st.session_state["scan_results"] = cached["results"]
    st.session_state["scan_errors"] = cached["errors"]
    st.session_state["last_scan_summary"] = cached["summary"]
    st.session_state["last_data_sources"] = cached["data_sources"]
    st.session_state["last_scan_loaded_from_cache"] = True


def _save_last_scan_cache(
    *,
    results: pd.DataFrame,
    errors: list[TickerError],
    summary: str,
    data_sources: list[str],
) -> None:
    SCAN_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    results_to_save = results.copy()
    if results_to_save.empty:
        results_to_save = results_to_save.reindex(columns=SCAN_RESULT_COLUMNS)
    results_to_save.to_csv(SCAN_RESULTS_CACHE_PATH, index=False)

    error_payload = [
        {"ticker": error.ticker, "name": error.name, "message": error.message}
        for error in errors
    ]
    SCAN_ERRORS_CACHE_PATH.write_text(
        json.dumps(error_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    meta = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "summary": summary,
        "data_sources": data_sources,
    }
    SCAN_META_CACHE_PATH.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _load_last_scan_cache() -> dict[str, object] | None:
    if not SCAN_RESULTS_CACHE_PATH.exists():
        return None

    try:
        results = pd.read_csv(SCAN_RESULTS_CACHE_PATH)
    except (OSError, pd.errors.EmptyDataError, pd.errors.ParserError):
        return None

    for column in SCAN_RESULT_COLUMNS:
        if column not in results.columns:
            results[column] = pd.NA
    results = results.loc[:, SCAN_RESULT_COLUMNS]

    errors = _load_cached_scan_errors()
    meta = _load_cached_scan_meta()
    summary = str(meta.get("summary") or f"Loaded last scan · {len(results)} valid · {len(errors)} errors")
    data_sources = meta.get("data_sources")
    if not isinstance(data_sources, list):
        data_sources = _summarize_data_sources(results)

    return {
        "results": results,
        "errors": errors,
        "summary": summary,
        "data_sources": [str(source) for source in data_sources],
    }


def _load_cached_scan_errors() -> list[TickerError]:
    if not SCAN_ERRORS_CACHE_PATH.exists():
        return []

    try:
        payload = json.loads(SCAN_ERRORS_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    if not isinstance(payload, list):
        return []

    errors: list[TickerError] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        errors.append(
            TickerError(
                ticker=str(item.get("ticker", "")),
                name=str(item.get("name", "")),
                message=str(item.get("message", "")),
            )
        )
    return errors


def _load_cached_scan_meta() -> dict[str, object]:
    if not SCAN_META_CACHE_PATH.exists():
        return {}

    try:
        payload = json.loads(SCAN_META_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    return payload if isinstance(payload, dict) else {}


def _render_empty_start_state() -> None:
    st.markdown(
        """
        <section class="empty-state">
            <h2>עדיין לא בוצעה סריקה</h2>
            <p>לחצו על כפתור הסריקה כדי להוריד נתונים, לחשב אינדיקטורים ולהציג את הטבלה.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_results(results: pd.DataFrame) -> None:
    st.markdown('<h2 class="section-title">תוצאות הסריקה</h2>', unsafe_allow_html=True)

    if results.empty:
        st.markdown(
            """
            <section class="empty-state warning-state">
                <h2>לא נמצאו תוצאות תקינות</h2>
                <p>כדאי לבדוק שהטיקרים בקובץ תקינים, שיש מספיק היסטוריית מסחר, ושקיימים נתוני נפח מסחר.</p>
            </section>
            """,
            unsafe_allow_html=True,
        )
        return

    _render_summary(results)
    min_score, radar_only, show_metric_scores, search_query = _result_filter_controls()
    filtered = _apply_result_filters(
        results,
        min_score=min_score,
        radar_only=radar_only,
        search_query=search_query,
    )

    if filtered.empty:
        st.markdown(
            """
            <section class="empty-state">
                <h2>אין מניות שעומדות במסנן הנוכחי</h2>
                <p>נסו לשנות את החיפוש, להוריד את ציון הסף או לבטל את סינון מניות הרדאר.</p>
            </section>
            """,
            unsafe_allow_html=True,
        )
        return

    _render_radar_table(filtered, show_metric_scores=show_metric_scores)
    display_frame = _to_display_frame(filtered)
    csv_bytes = to_csv_bytes(display_frame)
    excel_bytes = to_excel_bytes(display_frame)
    left, right = st.columns([1, 1])
    with left:
        st.download_button(
            "הורד CSV",
            data=csv_bytes,
            file_name="israeli_stock_radar.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with right:
        st.download_button(
            "הורד Excel",
            data=excel_bytes,
            file_name="israeli_stock_radar.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )


def _render_summary(results: pd.DataFrame) -> None:
    radar_count = int((results["final_score"] >= 4.5).sum())
    secondary_count = int(((results["final_score"] >= 3.5) & (results["final_score"] < 4.5)).sum())
    average_score = float(results["final_score"].mean()) if not results.empty else 0.0
    best_row = results.iloc[0]
    st.markdown(
        f"""
        <section class="summary-grid">
            <div class="summary-tile">
                <span>תוצאות תקינות</span>
                <strong>{len(results)}</strong>
            </div>
            <div class="summary-tile is-green">
                <span>עלו לרדאר</span>
                <strong>{radar_count}</strong>
            </div>
            <div class="summary-tile is-yellow">
                <span>בדיקה משנית</span>
                <strong>{secondary_count}</strong>
            </div>
            <div class="summary-tile">
                <span>ציון ממוצע</span>
                <strong>{average_score:.1f}</strong>
            </div>
            <div class="summary-tile">
                <span>הציון הגבוה ביותר</span>
                <strong>{escape(str(best_row["ticker"]))} · {float(best_row["final_score"]):.1f}</strong>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _result_filter_controls() -> tuple[float, bool, bool, str]:
    score_options = [step * 0.5 for step in range(11)]
    with st.container(border=True):
        st.markdown(
            """
            <div class="filters-head">
                <div class="panel-kicker">FILTERS</div>
                <div class="panel-heading">סינון תוצאות</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        search_col, score_col, radar_col, metrics_col = st.columns([1.45, 0.85, 0.85, 0.85], gap="large")
        with search_col:
            search_query = st.text_input(
                "חיפוש מניה (Enter להפעלה)",
                value="",
                key="stock_search_filter",
                placeholder="לדוגמה: TEVA או טבע",
                help="חיפוש בתוך התוצאות שכבר נסרקו לפי טיקר או שם מניה.",
            )
        with score_col:
            min_score = st.selectbox(
                "ציון מינימלי",
                options=score_options,
                index=0,
                format_func=lambda value: f"{value:.1f}",
                key="minimum_score_filter",
            )
        with radar_col:
            radar_only = st.toggle(
                "רק מניות רדאר",
                value=False,
                key="radar_only_filter",
                help="מציג רק מניות שעלו לרדאר או לבדיקה משנית לפי השיטה.",
            )
        with metrics_col:
            show_metric_scores = st.toggle(
                "הצג ציוני מדדים",
                value=False,
                key="metric_score_columns",
                help="פותח עמודות נפרדות עם הציון של כל אחד מחמשת המדדים.",
            )
    return float(min_score), bool(radar_only), bool(show_metric_scores), str(search_query)


def _apply_result_filters(
    results: pd.DataFrame,
    min_score: float,
    radar_only: bool,
    search_query: str = "",
) -> pd.DataFrame:
    filtered = results[results["final_score"].astype(float) >= float(min_score)].copy()
    if radar_only:
        filtered = filtered[filtered["final_score"].astype(float) >= 3.5]

    query = str(search_query).strip().casefold()
    if query:
        ticker_match = filtered["ticker"].astype(str).str.casefold().str.contains(query, regex=False, na=False)
        name_match = filtered["name"].astype(str).str.casefold().str.contains(query, regex=False, na=False)
        filtered = filtered[ticker_match | name_match].copy()

    return filtered.reset_index(drop=True)


def _render_radar_table(results: pd.DataFrame, show_metric_scores: bool = False) -> None:
    table_html = _build_table_html(
        results,
        show_metric_scores=show_metric_scores,
        theme=_current_theme(),
    )
    row_height = 88 if show_metric_scores else 74
    height = min(860, 154 + (len(results) * row_height))
    components.html(table_html, height=height, scrolling=True)


def _table_palette(theme: str) -> dict[str, str]:
    if theme == "dark":
        return {
            "panel": "linear-gradient(180deg, rgba(10, 18, 42, 0.98), rgba(5, 10, 26, 0.98))",
            "text": "#f8fbff",
            "text_soft": "#d8e0f3",
            "muted": "#aab4ca",
            "line": "rgba(139, 92, 246, 0.34)",
            "line_soft": "rgba(255, 255, 255, 0.08)",
            "shadow": "inset 0 1px 0 rgba(255,255,255,0.06), 0 24px 70px rgba(0,0,0,0.32)",
            "accent": "#a78bfa",
            "head_bg": "rgba(255,255,255,0.035)",
            "row_hover": "rgba(124, 58, 237, 0.10)",
            "score_track": "rgba(255,255,255,0.12)",
            "green": "#4ade80",
            "green_bg": "rgba(34, 197, 94, 0.14)",
            "green_border": "rgba(74, 222, 128, 0.26)",
            "yellow": "#facc15",
            "yellow_bg": "rgba(250, 204, 21, 0.14)",
            "yellow_border": "rgba(250, 204, 21, 0.28)",
            "red": "#f87171",
            "red_bg": "rgba(248, 113, 113, 0.13)",
            "red_border": "rgba(248, 113, 113, 0.24)",
            "low_bg": "rgba(255, 255, 255, 0.07)",
            "source_text": "#c7d2fe",
            "source_bg": "rgba(129, 140, 248, 0.13)",
            "source_border": "rgba(165, 180, 252, 0.20)",
        }

    return {
        "panel": "#ffffff",
        "text": "#122033",
        "text_soft": "#24344d",
        "muted": "#64748b",
        "line": "#d8e0ef",
        "line_soft": "#e8edf5",
        "shadow": "0 18px 48px rgba(15, 23, 42, 0.10)",
        "accent": "#5b35d5",
        "head_bg": "#f6f8fc",
        "row_hover": "#f7f3ff",
        "score_track": "#e7ecf5",
        "green": "#047857",
        "green_bg": "#e8f8ef",
        "green_border": "#b7ebcb",
        "yellow": "#a16207",
        "yellow_bg": "#fff7d6",
        "yellow_border": "#fde68a",
        "red": "#b91c1c",
        "red_bg": "#feecec",
        "red_border": "#fecaca",
        "low_bg": "#f3f6fb",
        "source_text": "#4338ca",
        "source_bg": "#eef2ff",
        "source_border": "#c7d2fe",
    }


def _build_table_html(
    results: pd.DataFrame,
    show_metric_scores: bool = False,
    theme: str = "light",
) -> str:
    palette = _table_palette(theme)
    rows = "\n".join(
        _table_row(index + 1, row, show_metric_scores=show_metric_scores)
        for index, (_, row) in enumerate(results.iterrows())
    )
    table_head = _expanded_table_head() if show_metric_scores else _compact_table_head()
    return f"""
    <!doctype html>
    <html lang="he" dir="rtl">
    <head>
        <meta charset="utf-8" />
        <style>
            * {{ box-sizing: border-box; }}
            body {{
                margin: 0;
                background: transparent;
                color: {palette["text"]};
                font-family: Inter, "Segoe UI", Arial, sans-serif;
            }}
            .table-shell {{
                border: 1px solid {palette["line"]};
                border-radius: 14px;
                overflow: hidden;
                background: {palette["panel"]};
                box-shadow: {palette["shadow"]};
            }}
            .table-header {{
                display: flex;
                justify-content: space-between;
                gap: 16px;
                align-items: center;
                padding: 18px 22px;
                border-bottom: 1px solid {palette["line_soft"]};
            }}
            .table-header span {{
                display: block;
                color: {palette["accent"]};
                font-size: 12px;
                font-weight: 800;
                letter-spacing: 1.6px;
                text-transform: uppercase;
                margin-bottom: 6px;
            }}
            .table-header h3 {{
                margin: 0;
                font-size: 22px;
                color: {palette["text"]};
                letter-spacing: 0;
            }}
            .auto-badge {{
                direction: ltr;
                color: {palette["green"]};
                background: {palette["green_bg"]};
                border: 1px solid {palette["green_border"]};
                border-radius: 999px;
                padding: 7px 11px;
                font-size: 13px;
                font-weight: 800;
                white-space: nowrap;
            }}
            .source-pill {{
                direction: ltr;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                color: {palette["source_text"]};
                background: {palette["source_bg"]};
                border: 1px solid {palette["source_border"]};
                border-radius: 999px;
                padding: 6px 9px;
                font-size: 12px;
                font-weight: 850;
                white-space: nowrap;
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                table-layout: fixed;
                direction: rtl;
            }}
            th {{
                color: {palette["muted"]};
                font-size: 12px;
                font-weight: 800;
                text-transform: uppercase;
                padding: 13px 14px;
                border-bottom: 1px solid {palette["line_soft"]};
                background: {palette["head_bg"]};
                text-align: right;
                white-space: nowrap;
            }}
            td {{
                padding: 15px 14px;
                border-bottom: 1px solid {palette["line_soft"]};
                vertical-align: middle;
                font-size: 14px;
                color: {palette["text_soft"]};
            }}
            tr:hover td {{ background: {palette["row_hover"]}; }}
            tr:last-child td {{ border-bottom: 0; }}
            .rank {{ width: 42px; color: {palette["muted"]}; text-align: center; }}
            .ticker {{
                direction: ltr;
                display: block;
                color: {palette["text"]};
                font-weight: 900;
                font-size: 14px;
                text-align: left;
            }}
            .company {{
                display: block;
                color: {palette["muted"]};
                margin-top: 4px;
                font-size: 13px;
            }}
            .num {{
                direction: ltr;
                unicode-bidi: plaintext;
                text-align: left;
                font-variant-numeric: tabular-nums;
                color: {palette["text"]};
                font-weight: 760;
            }}
            .muted {{ color: {palette["muted"]}; }}
            .score-cell {{ min-width: 104px; }}
            .score-top {{
                direction: ltr;
                display: flex;
                justify-content: space-between;
                align-items: center;
                gap: 8px;
                margin-bottom: 7px;
            }}
            .score-value {{
                color: {palette["green"]};
                font-weight: 900;
                font-size: 16px;
            }}
            .score-track {{
                direction: ltr;
                height: 8px;
                border-radius: 999px;
                overflow: hidden;
                background: {palette["score_track"]};
            }}
            .score-bar {{
                height: 100%;
                border-radius: 999px;
                background: linear-gradient(90deg, #13d7c4, #37e084);
            }}
            .signal {{
                display: inline-flex;
                align-items: center;
                justify-content: center;
                min-height: 28px;
                padding: 6px 10px;
                border-radius: 8px;
                font-size: 13px;
                font-weight: 850;
                white-space: nowrap;
            }}
            .signal.strong {{
                color: {palette["green"]};
                background: {palette["green_bg"]};
                border: 1px solid {palette["green_border"]};
            }}
            .signal.secondary {{
                color: {palette["yellow"]};
                background: {palette["yellow_bg"]};
                border: 1px solid {palette["yellow_border"]};
            }}
            .signal.low {{
                color: {palette["muted"]};
                background: {palette["low_bg"]};
                border: 1px solid {palette["line_soft"]};
            }}
            .checks {{
                display: flex;
                flex-wrap: wrap;
                gap: 6px;
            }}
            .chip {{
                border-radius: 7px;
                padding: 6px 8px;
                font-size: 12px;
                font-weight: 800;
                white-space: nowrap;
            }}
            .chip.pass {{ color: {palette["green"]}; background: {palette["green_bg"]}; }}
            .chip.partial {{ color: {palette["yellow"]}; background: {palette["yellow_bg"]}; }}
            .chip.fail {{ color: {palette["red"]}; background: {palette["red_bg"]}; }}
            .metric-score {{
                display: inline-flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
                gap: 3px;
                min-width: 58px;
                min-height: 46px;
                border-radius: 10px;
                border: 1px solid {palette["line_soft"]};
            }}
            .metric-score strong {{
                direction: ltr;
                color: {palette["text"]};
                font-size: 16px;
                line-height: 1;
            }}
            .metric-score span {{
                font-size: 12px;
                font-weight: 800;
                white-space: nowrap;
            }}
            .metric-score.pass {{
                color: {palette["green"]};
                background: {palette["green_bg"]};
                border-color: {palette["green_border"]};
            }}
            .metric-score.partial {{
                color: {palette["yellow"]};
                background: {palette["yellow_bg"]};
                border-color: {palette["yellow_border"]};
            }}
            .metric-score.fail {{
                color: {palette["red"]};
                background: {palette["red_bg"]};
                border-color: {palette["red_border"]};
            }}
            .metric-data {{
                direction: ltr;
                display: flex;
                justify-content: space-between;
                gap: 10px;
                color: {palette["muted"]};
                font-size: 13px;
                line-height: 1.5;
            }}
            .metric-data span {{
                color: {palette["text"]};
                font-weight: 800;
                font-variant-numeric: tabular-nums;
            }}
            @media (max-width: 900px) {{
                .table-shell {{ min-width: 1050px; }}
            }}
        </style>
    </head>
    <body>
        <section class="table-shell">
            <div class="table-header">
                <div>
                    <span>Preview results</span>
                    <h3>Top radar opportunities</h3>
                </div>
                <div class="auto-badge">Auto-scan ON</div>
            </div>
            <table>
                {table_head}
                <tbody>
                    {rows}
                </tbody>
            </table>
        </section>
    </body>
    </html>
    """


def _compact_table_head() -> str:
    return """
    <thead>
        <tr>
            <th class="rank">#</th>
            <th style="width: 12%;">טיקר</th>
            <th style="width: 8%;">תאריך</th>
            <th style="width: 8%;">מקור</th>
            <th style="width: 8%;">סגירה</th>
            <th style="width: 7%;">RSI</th>
            <th style="width: 11%;">נפח</th>
            <th style="width: 12%;">ציון</th>
            <th style="width: 13%;">סטטוס</th>
            <th style="width: 15%;">ציוני מדדים</th>
            <th style="width: 6%;">MA</th>
        </tr>
    </thead>
    """


def _expanded_table_head() -> str:
    return """
    <thead>
        <tr>
            <th class="rank">#</th>
            <th style="width: 10%;">טיקר</th>
            <th style="width: 8%;">תאריך</th>
            <th style="width: 8%;">מקור</th>
            <th style="width: 10%;">ציון סופי</th>
            <th style="width: 11%;">סטטוס</th>
            <th style="width: 8%;">MA100</th>
            <th style="width: 8%;">MA50</th>
            <th style="width: 8%;">RSI14</th>
            <th style="width: 8%;">נפח</th>
            <th style="width: 8%;">יום קודם</th>
            <th style="width: 13%;">נתונים</th>
        </tr>
    </thead>
    """


def _table_row(rank: int, row: pd.Series, show_metric_scores: bool = False) -> str:
    score = float(row["final_score"])
    status_class = _status_class(score)
    score_width = min(100, max(0, score / 5 * 100))
    if show_metric_scores:
        return _expanded_table_row(rank, row, score, score_width, status_class)

    checks = "".join(
        _check_chip(label, float(row[column]))
        for label, column in [
            ("MA100", "check_1"),
            ("MA50", "check_2"),
            ("RSI", "check_3"),
            ("נפח", "check_4"),
            ("יום", "check_5"),
        ]
    )
    return f"""
    <tr>
        <td class="rank">{rank}</td>
        <td>
            <span class="ticker">{escape(str(row["ticker"]))}</span>
            <span class="company">{escape(str(row["name"]))}</span>
        </td>
        <td class="muted">{escape(str(row["test_date"]))}</td>
        <td><span class="source-pill">{escape(_data_source_label(row))}</span></td>
        <td>
            <div class="num">{_format_decimal(row["close"], 2)}</div>
            <div class="muted">Close</div>
        </td>
        <td>
            <div class="num">{_format_decimal(row["rsi14"], 1)}</div>
            <div class="muted">RSI14</div>
        </td>
        <td>
            <div class="num">{_format_number(row["volume"])}</div>
            <div class="muted">Avg {_format_number(row["volume_ma20"])}</div>
        </td>
        <td class="score-cell">
            <div class="score-top"><span class="score-value">{score:.1f}</span><span class="muted">/ 5</span></div>
            <div class="score-track"><div class="score-bar" style="width:{score_width:.0f}%"></div></div>
        </td>
        <td><span class="signal {status_class}">{escape(str(row["status"]))}</span></td>
        <td><div class="checks">{checks}</div></td>
        <td>
            <div class="muted">50: <span class="num">{_format_decimal(row["ma50"], 0)}</span></div>
            <div class="muted">100: <span class="num">{_format_decimal(row["ma100"], 0)}</span></div>
        </td>
    </tr>
    """


def _check_chip(label: str, score: float) -> str:
    value = _score_value(score)
    if score == 1:
        class_name = "pass"
        status = "עבר"
    elif score == 0.5:
        class_name = "partial"
        status = "חלקי"
    else:
        class_name = "fail"
        status = "לא"
    return f'<span class="chip {class_name}">{label}: {value} · {status}</span>'


def _expanded_table_row(
    rank: int,
    row: pd.Series,
    score: float,
    score_width: float,
    status_class: str,
) -> str:
    return f"""
    <tr>
        <td class="rank">{rank}</td>
        <td>
            <span class="ticker">{escape(str(row["ticker"]))}</span>
            <span class="company">{escape(str(row["name"]))}</span>
        </td>
        <td class="muted">{escape(str(row["test_date"]))}</td>
        <td><span class="source-pill">{escape(_data_source_label(row))}</span></td>
        <td class="score-cell">
            <div class="score-top"><span class="score-value">{score:.1f}</span><span class="muted">/ 5</span></div>
            <div class="score-track"><div class="score-bar" style="width:{score_width:.0f}%"></div></div>
        </td>
        <td><span class="signal {status_class}">{escape(str(row["status"]))}</span></td>
        <td>{_metric_score_cell(row["check_1"])}</td>
        <td>{_metric_score_cell(row["check_2"])}</td>
        <td>{_metric_score_cell(row["check_3"])}</td>
        <td>{_metric_score_cell(row["check_4"])}</td>
        <td>{_metric_score_cell(row["check_5"])}</td>
        <td>
            <div class="metric-data">Close <span>{_format_decimal(row["close"], 0)}</span></div>
            <div class="metric-data">RSI <span>{_format_decimal(row["rsi14"], 1)}</span></div>
            <div class="metric-data">Vol <span>{_format_number(row["volume"])}</span></div>
        </td>
    </tr>
    """


def _metric_score_cell(score: float) -> str:
    score = float(score)
    if score == 1:
        class_name = "pass"
        label = "עבר"
    elif score == 0.5:
        class_name = "partial"
        label = "חלקי"
    else:
        class_name = "fail"
        label = "לא עבר"
    return f"""
    <div class="metric-score {class_name}">
        <strong>{_score_value(score)}</strong>
        <span>{label}</span>
    </div>
    """


def _data_source_label(row: pd.Series) -> str:
    source = str(row.get("data_source", "Unknown")).strip()
    return source if source else "Unknown"


def _score_value(score: float) -> str:
    score = float(score)
    if score.is_integer():
        return str(int(score))
    return f"{score:.1f}"


def _status_class(score: float) -> str:
    if score >= 4.5:
        return "strong"
    if score >= 3.5:
        return "secondary"
    return "low"


def _render_errors(errors) -> None:
    if not errors:
        return

    st.markdown('<h2 class="section-title">שגיאות לפי טיקר</h2>', unsafe_allow_html=True)
    st.caption("טיקרים עם שגיאה אינם עוצרים את הסריקה.")
    error_frame = pd.DataFrame(
        [
            {"טיקר": error.ticker, "שם מניה": error.name, "הודעה": error.message}
            for error in errors
        ]
    )
    with st.expander("הצג פירוט שגיאות", expanded=True):
        st.dataframe(error_frame, use_container_width=True, hide_index=True)


def _to_display_frame(results: pd.DataFrame) -> pd.DataFrame:
    display = results.rename(columns=DISPLAY_COLUMNS).copy()
    ordered_columns = [label for label in DISPLAY_COLUMNS.values() if label in display.columns]
    display = display.loc[:, ordered_columns]
    if "תאריך בדיקה" in display.columns:
        display["תאריך בדיקה"] = display["תאריך בדיקה"].astype(str)
    return display


def _to_table_frame(results: pd.DataFrame) -> pd.DataFrame:
    table = pd.DataFrame(
        {
            "טיקר": results["ticker"],
            "שם מניה": results["name"],
            "תאריך בדיקה": results["test_date"].astype(str),
            "ציון": results["final_score"].astype(float),
            "סטטוס": results["status"],
            "סגירה": results["close"].astype(float),
            "MA50": results["ma50"].astype(float),
            "MA100": results["ma100"].astype(float),
            "RSI14": results["rsi14"].astype(float),
            "נפח": results["volume"].astype(float),
            "ממוצע נפח 20": results["volume_ma20"].astype(float),
            "בדיקת MA100": results["check_1"].map(_score_label),
            "בדיקת MA50": results["check_2"].map(_score_label),
            "בדיקת RSI": results["check_3"].map(_score_label),
            "בדיקת נפח": results["check_4"].map(_score_label),
            "בדיקת יום קודם": results["check_5"].map(_score_label),
            "הסבר": results["explanation"],
            "מקור נתונים": results.get("data_source", "Unknown"),
        }
    )
    return table


def _score_label(score: float) -> str:
    if score == 1:
        return "עבר"
    if score == 0.5:
        return "חלקי"
    return "לא עבר"


def _format_decimal(value: object, digits: int = 2) -> str:
    return f"{float(value):,.{digits}f}"


def _format_number(value: object) -> str:
    return f"{float(value):,.0f}"


def _inject_rtl_css() -> None:
    st.markdown(
        """
        <style>
        :root {
            --bg: #030713;
            --panel: rgba(10, 17, 38, 0.84);
            --panel-strong: rgba(13, 22, 48, 0.96);
            --line: rgba(150, 116, 255, 0.24);
            --line-soft: rgba(255, 255, 255, 0.08);
            --text: #f7f8ff;
            --muted: #98a2bc;
            --purple: #8b5cf6;
            --purple-2: #6d5dfc;
            --cyan: #17d7d0;
            --green: #37e084;
            --yellow: #ffd456;
            --red: #ef8c92;
        }
        #MainMenu, header, footer {
            visibility: hidden;
            height: 0;
        }
        html, body, [class*="css"], .stApp {
            direction: rtl;
            text-align: right;
            color: var(--text);
        }
        .stApp {
            background:
                linear-gradient(180deg, rgba(9, 13, 34, 0.18), rgba(3, 7, 19, 0.92)),
                radial-gradient(circle at 82% 16%, rgba(121, 75, 255, 0.22), transparent 28%),
                radial-gradient(circle at 13% 48%, rgba(23, 215, 208, 0.08), transparent 26%),
                var(--bg);
        }
        .main .block-container {
            max-width: 1500px;
            padding-top: 1.35rem;
            padding-bottom: 3rem;
        }
        .topbar {
            direction: ltr;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 20px;
            margin-bottom: 34px;
        }
        .brand {
            display: flex;
            align-items: center;
            gap: 14px;
        }
        .brand-mark {
            display: flex;
            align-items: center;
            justify-content: center;
            width: 46px;
            height: 46px;
            border-radius: 12px;
            color: #ffffff;
            font-weight: 950;
            letter-spacing: 0;
            background: linear-gradient(135deg, var(--purple), var(--purple-2));
            box-shadow: 0 16px 38px rgba(125, 83, 255, 0.36);
        }
        .brand-title {
            color: #ffffff;
            font-weight: 900;
            font-size: 1.2rem;
            line-height: 1.1;
        }
        .brand-subtitle {
            color: var(--muted);
            font-size: 0.82rem;
            margin-top: 3px;
        }
        .topbar-meta {
            direction: ltr;
            display: flex;
            align-items: center;
            gap: 10px;
            color: #cdd4e7;
            font-size: 0.86rem;
        }
        .topbar-meta span:not(.live-dot) {
            border: 1px solid var(--line-soft);
            border-radius: 999px;
            padding: 7px 10px;
            background: rgba(255,255,255,0.035);
        }
        .live-dot {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--green);
            box-shadow: 0 0 16px rgba(55, 224, 132, 0.85);
        }
        .hero {
            min-height: 382px;
            border: 1px solid var(--line);
            background:
                linear-gradient(135deg, rgba(11, 18, 42, 0.98), rgba(5, 9, 24, 0.96)),
                linear-gradient(90deg, rgba(139, 92, 246, 0.08), transparent);
            border-radius: 18px;
            padding: 34px 38px;
            margin-bottom: 16px;
            box-shadow: inset 0 1px 0 rgba(255,255,255,0.08), 0 26px 70px rgba(0,0,0,0.34);
        }
        .hero h1 {
            direction: ltr;
            text-align: left;
            font-size: clamp(3.1rem, 6vw, 5.8rem);
            line-height: 1.02;
            letter-spacing: 0;
            margin: 22px 0 22px;
            color: #ffffff;
        }
        .hero h1 span {
            color: var(--purple);
        }
        .hero-pill {
            direction: ltr;
            display: inline-flex;
            align-items: center;
            gap: 9px;
            color: #d9d6ff;
            border: 1px solid var(--line-soft);
            background: rgba(255,255,255,0.035);
            border-radius: 999px;
            padding: 8px 12px;
            font-size: 0.76rem;
            font-weight: 850;
            letter-spacing: 2px;
        }
        .hero-copy {
            max-width: 760px;
            color: var(--muted);
            font-size: 1.08rem;
            line-height: 1.8;
            margin: 0;
        }
        .hero-disclaimer {
            display: inline-block;
            color: #d1d7e9;
            border: 1px solid rgba(255,255,255,0.09);
            background: rgba(255,255,255,0.035);
            border-radius: 12px;
            padding: 10px 12px;
            margin-top: 24px;
            font-size: 0.92rem;
        }
        .scan-note {
            color: var(--muted);
            font-size: 0.94rem;
            line-height: 1.7;
            padding-top: 8px;
        }
        .api-control-title {
            color: #ffffff;
            font-size: 0.88rem;
            font-weight: 850;
            margin: 4px 0 4px;
        }
        .api-control-copy {
            color: var(--muted);
            font-size: 0.86rem;
            line-height: 1.65;
            margin-bottom: 8px;
        }
        .scanner-preview {
            min-height: 382px;
            border: 1px solid var(--line);
            border-radius: 18px;
            background: linear-gradient(180deg, rgba(10, 18, 42, 0.94), rgba(5, 10, 26, 0.96));
            box-shadow: inset 0 1px 0 rgba(255,255,255,0.08), 0 26px 70px rgba(0,0,0,0.34);
            padding: 24px;
        }
        .preview-head {
            direction: ltr;
            display: flex;
            justify-content: space-between;
            align-items: start;
            gap: 14px;
            margin-bottom: 22px;
        }
        .panel-label {
            color: #a78bfa;
            display: block;
            font-size: 0.72rem;
            font-weight: 850;
            letter-spacing: 2px;
            margin-bottom: 8px;
            text-transform: uppercase;
        }
        .preview-head h2 {
            direction: ltr;
            color: #ffffff;
            margin: 0;
            font-size: 1.42rem;
        }
        .api-badge {
            direction: ltr;
            color: var(--green);
            background: rgba(30, 185, 103, 0.12);
            border: 1px solid rgba(53, 227, 139, 0.24);
            border-radius: 999px;
            padding: 7px 10px;
            font-size: 0.72rem;
            font-weight: 850;
            white-space: nowrap;
        }
        .mini-metrics {
            direction: ltr;
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 12px;
            margin-bottom: 14px;
        }
        .mini-metrics div, .top-match {
            border: 1px solid var(--line-soft);
            border-radius: 14px;
            background: rgba(255,255,255,0.035);
            padding: 14px;
        }
        .mini-metrics span, .top-match span {
            display: block;
            color: var(--muted);
            font-size: 0.76rem;
            margin-bottom: 8px;
        }
        .mini-metrics strong, .top-match strong {
            direction: ltr;
            display: block;
            color: #ffffff;
            font-size: 1.55rem;
            line-height: 1;
        }
        .top-match {
            direction: ltr;
            min-height: 118px;
        }
        .top-match small {
            display: block;
            color: var(--muted);
            margin-top: 12px;
        }
        .section-title {
            direction: ltr;
            text-align: left;
            color: #ffffff;
            font-size: 1.65rem;
            margin: 30px 0 14px;
        }
        .empty-state {
            border: 1px dashed var(--line);
            background: rgba(10, 18, 42, 0.64);
            border-radius: 18px;
            padding: 24px;
            margin-top: 14px;
        }
        .empty-state h2 {
            color: #ffffff;
            font-size: 1.25rem;
            margin: 0 0 6px;
        }
        .empty-state p {
            color: var(--muted);
            margin: 0;
        }
        .warning-state {
            background: rgba(255, 193, 7, 0.08);
            border-color: rgba(255, 212, 86, 0.2);
        }
        .summary-grid {
            display: grid;
            grid-template-columns: repeat(5, minmax(150px, 1fr));
            gap: 12px;
            margin-bottom: 18px;
        }
        .summary-tile {
            border: 1px solid var(--line-soft);
            background: rgba(10, 18, 42, 0.82);
            border-radius: 16px;
            padding: 14px 16px;
        }
        .summary-tile span {
            display: block;
            color: var(--muted);
            font-size: 0.86rem;
            margin-bottom: 8px;
        }
        .summary-tile strong {
            direction: ltr;
            display: block;
            color: #ffffff;
            font-size: 1.6rem;
            line-height: 1.1;
        }
        .summary-tile.is-green {
            border-color: rgba(55, 224, 132, 0.22);
            background: rgba(30, 185, 103, 0.10);
        }
        .summary-tile.is-yellow {
            border-color: rgba(255, 212, 86, 0.22);
            background: rgba(255, 193, 7, 0.10);
        }
        .filter-title {
            color: #cdd4e7;
            font-weight: 700;
            margin: 6px 0 4px;
        }
        .control-label {
            color: #f7f8ff;
            font-size: 0.88rem;
            font-weight: 800;
            margin: 0 0 8px;
        }
        .stButton > button {
            min-height: 58px;
            border-radius: 12px;
            font-weight: 800;
            background: linear-gradient(135deg, #8b5cf6, #6d5dfc);
            border: 1px solid rgba(255,255,255,0.14);
            color: #ffffff;
            box-shadow: 0 18px 38px rgba(110, 88, 255, 0.34);
        }
        .stButton > button:focus,
        .stButton > button:active,
        .stDownloadButton > button:focus,
        .stDownloadButton > button:active {
            outline: none;
            box-shadow: 0 18px 38px rgba(110, 88, 255, 0.34);
            border-color: rgba(255,255,255,0.18);
        }
        .stButton > button:hover {
            border-color: rgba(255,255,255,0.28);
            filter: brightness(1.08);
        }
        .stDownloadButton > button {
            min-height: 46px;
            border-radius: 12px;
            font-weight: 800;
            background: rgba(255,255,255,0.04);
            border: 1px solid var(--line-soft);
            color: #ffffff;
        }
        .stButton > button, .stDownloadButton > button {
            width: 100%;
        }
        label, .stSlider, .stSelectSlider, .stToggle {
            color: #dce3f5 !important;
        }
        div[data-testid="stToggle"] label,
        div[data-testid="stToggle"] p,
        div[data-testid="stSelectbox"] label,
        div[data-testid="stSelectbox"] p {
            color: #dce3f5 !important;
            opacity: 1 !important;
        }
        div[data-baseweb="select"] > div {
            background: rgba(10, 18, 42, 0.88);
            border-color: var(--line-soft);
            color: #ffffff;
        }
        div[data-baseweb="select"] span {
            color: #ffffff;
        }
        div[data-testid="stTextInput"] input {
            direction: ltr;
            background: rgba(10, 18, 42, 0.88);
            border: 1px solid var(--line-soft);
            color: #ffffff;
            border-radius: 12px;
        }
        div[data-testid="stTextInput"] input::placeholder {
            color: #8f9ab4;
        }
        @media (max-width: 900px) {
            .summary-grid {
                grid-template-columns: repeat(2, minmax(140px, 1fr));
            }
            .topbar {
                align-items: flex-start;
                flex-direction: column;
            }
            .topbar-meta {
                flex-wrap: wrap;
            }
            .hero {
                min-height: auto;
                padding: 24px;
            }
            .hero h1 {
                font-size: 3rem;
            }
            .scanner-preview {
                min-height: auto;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _page_theme_tokens() -> dict[str, str]:
    if _current_theme() == "dark":
        return {
            "bg": "#07101f",
            "bg_alt": "#0b1426",
            "panel": "#101b31",
            "panel_strong": "#13213a",
            "surface": "#0f1a2f",
            "surface_soft": "#17243c",
            "text": "#f7fbff",
            "text_soft": "#d8e2f3",
            "muted": "#a7b3c9",
            "line": "#2c3a56",
            "line_strong": "#405071",
            "accent": "#7c5cff",
            "accent_2": "#5b6df6",
            "accent_soft": "rgba(124, 92, 255, 0.15)",
            "green": "#16a34a",
            "green_soft": "rgba(22, 163, 74, 0.15)",
            "yellow_soft": "rgba(217, 119, 6, 0.18)",
            "red": "#ef4444",
            "shadow": "0 22px 56px rgba(0, 0, 0, 0.28)",
            "button_text": "#ffffff",
        }

    return {
        "bg": "#f5f7fb",
        "bg_alt": "#edf2f8",
        "panel": "#ffffff",
        "panel_strong": "#ffffff",
        "surface": "#f8fafc",
        "surface_soft": "#eef3f9",
        "text": "#102033",
        "text_soft": "#2b3c55",
        "muted": "#66758c",
        "line": "#d8e1ee",
        "line_strong": "#c2cede",
        "accent": "#5f43d6",
        "accent_2": "#3157d7",
        "accent_soft": "#ede9ff",
        "green": "#047857",
        "green_soft": "#e8f7ef",
        "yellow_soft": "#fff7d6",
        "red": "#dc2626",
        "shadow": "0 18px 44px rgba(15, 23, 42, 0.10)",
        "button_text": "#ffffff",
    }


def _inject_rtl_css() -> None:
    token = _page_theme_tokens()
    st.markdown(
        f"""
        <style>
        :root {{
            --bg: {token["bg"]};
            --bg-alt: {token["bg_alt"]};
            --panel: {token["panel"]};
            --panel-strong: {token["panel_strong"]};
            --surface: {token["surface"]};
            --surface-soft: {token["surface_soft"]};
            --text: {token["text"]};
            --text-soft: {token["text_soft"]};
            --muted: {token["muted"]};
            --line: {token["line"]};
            --line-strong: {token["line_strong"]};
            --accent: {token["accent"]};
            --accent-2: {token["accent_2"]};
            --accent-soft: {token["accent_soft"]};
            --green: {token["green"]};
            --green-soft: {token["green_soft"]};
            --yellow-soft: {token["yellow_soft"]};
            --red: {token["red"]};
            --shadow: {token["shadow"]};
            --button-text: {token["button_text"]};
            --radius: 14px;
        }}

        #MainMenu, header, footer {{
            visibility: hidden;
            height: 0;
        }}

        html, body, [class*="css"], .stApp {{
            direction: rtl;
            text-align: right;
            color: var(--text);
            font-size: 16px;
        }}

        .stApp {{
            background:
                linear-gradient(180deg, var(--bg), var(--bg-alt));
        }}

        .main .block-container {{
            max-width: 1500px;
            padding-top: 1.25rem;
            padding-bottom: 3rem;
        }}

        p, span, label, div {{
            letter-spacing: 0;
        }}

        .topbar {{
            direction: ltr;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 20px;
            margin-bottom: 12px;
        }}

        .brand {{
            display: flex;
            align-items: center;
            gap: 14px;
        }}

        .brand-mark {{
            display: flex;
            align-items: center;
            justify-content: center;
            width: 48px;
            height: 48px;
            border-radius: 12px;
            color: #ffffff;
            font-weight: 950;
            background: linear-gradient(135deg, var(--accent), var(--accent-2));
            box-shadow: var(--shadow);
        }}

        .brand-title {{
            color: var(--text);
            font-weight: 900;
            font-size: 1.25rem;
            line-height: 1.1;
        }}

        .brand-subtitle {{
            color: var(--muted);
            font-size: 0.94rem;
            margin-top: 4px;
        }}

        .topbar-meta {{
            direction: ltr;
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 10px;
            color: var(--text-soft);
            font-size: 0.94rem;
        }}

        .topbar-meta span:not(.live-dot) {{
            border: 1px solid var(--line);
            border-radius: 999px;
            padding: 8px 11px;
            background: var(--panel);
        }}

        .live-dot {{
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--green);
            box-shadow: 0 0 14px rgba(22, 163, 74, 0.55);
        }}

        .theme-control-shell {{
            direction: ltr;
            display: flex;
            justify-content: flex-start;
            margin: 0 0 20px;
        }}

        .hero, .scanner-preview, .control-panel, .compact-panel, .filters-panel,
        .summary-tile, .empty-state {{
            border: 1px solid var(--line);
            background: var(--panel);
            box-shadow: var(--shadow);
        }}

        .hero {{
            min-height: 380px;
            border-radius: var(--radius);
            padding: 34px 38px;
            margin-bottom: 16px;
        }}

        .hero h1 {{
            direction: ltr;
            text-align: left;
            font-size: 5rem;
            line-height: 1.04;
            letter-spacing: 0;
            margin: 22px 0;
            color: var(--text);
        }}

        .hero h1 span {{
            color: var(--accent);
        }}

        .hero-pill {{
            direction: ltr;
            display: inline-flex;
            align-items: center;
            gap: 9px;
            color: var(--accent);
            border: 1px solid var(--line);
            background: var(--accent-soft);
            border-radius: 999px;
            padding: 8px 12px;
            font-size: 0.82rem;
            font-weight: 850;
            letter-spacing: 1.5px;
        }}

        .hero-copy {{
            max-width: 760px;
            color: var(--text-soft);
            font-size: 1.1rem;
            line-height: 1.8;
            margin: 0;
        }}

        .hero-disclaimer {{
            display: inline-block;
            color: var(--text);
            border: 1px solid var(--line);
            background: var(--surface);
            border-radius: 12px;
            padding: 11px 13px;
            margin-top: 24px;
            font-size: 1rem;
            font-weight: 700;
        }}

        .scan-note {{
            color: var(--muted);
            font-size: 1rem;
            line-height: 1.7;
            padding-top: 10px;
        }}

        .scanner-preview {{
            min-height: 380px;
            border-radius: var(--radius);
            padding: 24px;
        }}

        .preview-head {{
            direction: ltr;
            display: flex;
            justify-content: space-between;
            align-items: start;
            gap: 14px;
            margin-bottom: 22px;
        }}

        .panel-label {{
            color: var(--accent);
            display: block;
            font-size: 0.78rem;
            font-weight: 850;
            letter-spacing: 1.6px;
            margin-bottom: 8px;
            text-transform: uppercase;
        }}

        .preview-head h2 {{
            direction: ltr;
            color: var(--text);
            margin: 0;
            font-size: 1.5rem;
        }}

        .api-badge {{
            direction: ltr;
            color: var(--green);
            background: var(--green-soft);
            border: 1px solid var(--line);
            border-radius: 999px;
            padding: 8px 11px;
            font-size: 0.8rem;
            font-weight: 850;
            white-space: nowrap;
        }}

        .mini-metrics {{
            direction: ltr;
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 12px;
            margin-bottom: 14px;
        }}

        .mini-metrics div, .top-match {{
            border: 1px solid var(--line);
            border-radius: 12px;
            background: var(--surface);
            padding: 14px;
        }}

        .mini-metrics span, .top-match span {{
            display: block;
            color: var(--muted);
            font-size: 0.86rem;
            margin-bottom: 8px;
        }}

        .mini-metrics strong, .top-match strong {{
            direction: ltr;
            display: block;
            color: var(--text);
            font-size: 1.6rem;
            line-height: 1;
        }}

        .top-match {{
            direction: ltr;
            min-height: 118px;
        }}

        .top-match small {{
            display: block;
            color: var(--muted);
            margin-top: 12px;
            font-size: 0.9rem;
        }}

        .control-panel, .compact-panel {{
            border-radius: var(--radius);
            padding: 18px 20px;
            margin: 14px 0;
        }}

        .panel-kicker {{
            direction: ltr;
            display: block;
            color: var(--accent);
            font-size: 0.78rem;
            font-weight: 900;
            letter-spacing: 1.6px;
            margin-bottom: 7px;
        }}

        .panel-heading {{
            color: var(--text);
            font-size: 1.25rem;
            line-height: 1.35;
            font-weight: 900;
            margin: 0 0 8px;
        }}

        .panel-copy {{
            color: var(--muted);
            font-size: 1rem;
            line-height: 1.65;
            margin: 0 0 12px;
        }}

        .field-label, .control-label {{
            color: var(--text);
            font-size: 1rem;
            font-weight: 850;
            margin: 0 0 8px;
        }}

        .field-help {{
            color: var(--muted);
            font-size: 0.96rem;
            line-height: 1.55;
            margin-bottom: 8px;
        }}

        .with-gap {{
            margin-top: 18px;
        }}

        .section-title {{
            direction: rtl;
            text-align: right;
            color: var(--text);
            font-size: 1.8rem;
            margin: 34px 0 16px;
        }}

        .empty-state {{
            border-style: dashed;
            border-radius: var(--radius);
            padding: 24px;
            margin-top: 16px;
        }}

        .empty-state h2 {{
            color: var(--text);
            font-size: 1.35rem;
            margin: 0 0 8px;
        }}

        .empty-state p {{
            color: var(--muted);
            font-size: 1rem;
            margin: 0;
        }}

        .warning-state {{
            background: var(--yellow-soft);
        }}

        .summary-grid {{
            display: grid;
            grid-template-columns: repeat(5, minmax(150px, 1fr));
            gap: 12px;
            margin-bottom: 18px;
        }}

        .summary-tile {{
            border-radius: 12px;
            padding: 15px 16px;
        }}

        .summary-tile span {{
            display: block;
            color: var(--muted);
            font-size: 0.95rem;
            margin-bottom: 8px;
        }}

        .summary-tile strong {{
            direction: ltr;
            display: block;
            color: var(--text);
            font-size: 1.65rem;
            line-height: 1.1;
        }}

        .summary-tile.is-green {{
            background: var(--green-soft);
        }}

        .summary-tile.is-yellow {{
            background: var(--yellow-soft);
        }}

        .filters-panel {{
            border-radius: var(--radius);
            padding: 16px 18px 12px;
            margin: 16px 0 10px;
        }}

        .filters-head .panel-heading {{
            margin-bottom: 0;
        }}

        .stButton > button {{
            min-height: 58px;
            border-radius: 12px;
            font-weight: 850;
            font-size: 1rem;
            background: linear-gradient(135deg, var(--accent), var(--accent-2));
            border: 1px solid var(--accent);
            color: var(--button-text);
            box-shadow: var(--shadow);
        }}

        .stButton > button:hover {{
            filter: brightness(1.04);
            border-color: var(--accent-2);
        }}

        .stDownloadButton > button {{
            min-height: 48px;
            border-radius: 12px;
            font-weight: 850;
            font-size: 1rem;
            background: var(--panel);
            border: 1px solid var(--line);
            color: var(--text);
        }}

        .stButton > button, .stDownloadButton > button {{
            width: 100%;
        }}

        div[data-testid="stTextInput"] input,
        div[data-baseweb="select"] > div {{
            direction: rtl;
            background: var(--panel) !important;
            border: 1px solid var(--line-strong) !important;
            color: var(--text) !important;
            border-radius: 12px !important;
            min-height: 48px;
            font-size: 1rem;
        }}

        div[data-testid="stTextInput"] div[data-baseweb="input"] {{
            background: var(--panel) !important;
            border-color: var(--line-strong) !important;
            box-shadow: none !important;
        }}

        div[data-testid="stTextInput"] div[data-baseweb="input"]:focus-within {{
            border-color: var(--accent) !important;
            box-shadow: 0 0 0 1px var(--accent) !important;
        }}

        div[data-testid="stTextInput"] input::placeholder {{
            color: var(--muted);
            opacity: 1;
        }}

        div[data-testid="stTextInput"] input:focus {{
            border-color: var(--accent) !important;
            box-shadow: 0 0 0 1px var(--accent) !important;
        }}

        div[data-baseweb="select"] span,
        div[data-baseweb="select"] input {{
            color: var(--text) !important;
            font-size: 1rem;
        }}

        div[data-testid="stFileUploader"] {{
            direction: rtl;
        }}

        div[data-testid="stFileUploader"] section {{
            background: var(--surface) !important;
            border: 1px solid var(--line-strong) !important;
            border-radius: 12px !important;
            color: var(--text) !important;
            min-height: 88px;
        }}

        div[data-testid="stFileUploader"] section * {{
            color: var(--text-soft) !important;
            font-size: 1rem !important;
        }}

        div[data-testid="stFileUploader"] button {{
            color: var(--text) !important;
            border: 1px solid var(--line-strong) !important;
            background: var(--panel) !important;
            border-radius: 10px !important;
            font-size: 1rem !important;
        }}

        div[data-testid="stRadio"] label,
        div[data-testid="stCheckbox"] label,
        div[data-testid="stCheckbox"] label span,
        div[data-testid="stCheckbox"] label div,
        div[data-testid="stToggle"] label,
        div[data-testid="stToggle"] p,
        div[data-testid="stToggle"] label span,
        div[data-testid="stToggle"] label div,
        div[data-testid="stSelectbox"] label,
        div[data-testid="stTextInput"] label {{
            color: var(--text) !important;
            font-size: 1rem !important;
            opacity: 1 !important;
            font-weight: 750 !important;
        }}

        div[data-testid="stRadio"] [role="radiogroup"] {{
            direction: rtl;
            display: flex;
            flex-wrap: wrap;
            gap: 12px 18px;
        }}

        div[data-testid="stRadio"] [role="radio"] {{
            background: var(--surface);
            border: 1px solid var(--line);
            border-radius: 999px;
            padding: 8px 12px;
        }}

        div[data-testid="stRadio"] [role="radio"][aria-checked="true"] {{
            background: var(--accent-soft);
            border-color: var(--accent);
        }}

        div[data-testid="stToggle"] {{
            direction: rtl;
        }}

        div[data-testid="stToggle"] [role="switch"] {{
            direction: ltr !important;
            border-color: var(--line-strong) !important;
            overflow: hidden !important;
            position: relative !important;
            transform: scaleX(-1) !important;
        }}

        div[data-testid="stToggle"] [role="switch"] > div {{
            direction: ltr !important;
            left: auto !important;
            right: auto !important;
        }}

        div[data-testid="stCheckbox"] {{
            direction: rtl;
        }}

        div[data-testid="stCheckbox"] label {{
            direction: rtl;
            overflow: visible !important;
        }}

        div[data-testid="stCheckbox"] label > div:first-child {{
            border-color: var(--line-strong) !important;
            overflow: hidden !important;
        }}

        div[data-testid="stCheckbox"] label:has(input[type="checkbox"]:checked) > div:first-child > div:first-child {{
            transform: translateX(-16px) !important;
        }}

        .theme-control-shell div[data-testid="stRadio"] {{
            max-width: 330px;
            direction: ltr;
        }}

        .theme-control-shell div[data-testid="stRadio"] [role="radiogroup"] {{
            direction: ltr;
        }}

        .theme-control-shell label {{
            color: var(--muted) !important;
        }}

        @media (max-width: 900px) {{
            .summary-grid {{
                grid-template-columns: repeat(2, minmax(140px, 1fr));
            }}
            .topbar {{
                align-items: flex-start;
                flex-direction: column;
            }}
            .hero {{
                min-height: auto;
                padding: 24px;
            }}
            .hero h1 {{
                font-size: 3.2rem;
            }}
            .scanner-preview {{
                min-height: auto;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
