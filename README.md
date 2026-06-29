# Israeli Stock Radar

Local Hebrew Streamlit MVP for scanning Israeli stocks with a fixed technical-analysis radar method.

The app is not investment advice, does not trade, and does not connect to a broker. It only shows which stocks appeared on the radar for further human review according to the approved method.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Edit The Stock List

Update `data/stocks.csv`:

```csv
ticker,name
TEVA.TA,Teva
NICE.TA,NICE
```

The `ticker` column should contain yfinance symbols. Israeli stocks usually use the `.TA` suffix.

## Market Data

The app uses EODHD as the primary data source when an API key is available, and falls back to yfinance automatically.

Set the API key in PowerShell:

```powershell
$env:EODHD_API_KEY="your_api_key_here"
streamlit run app.py
```

You can also paste the key into the password field in the app before scanning. EODHD responses are cached under `data/cache/eodhd/` for the current day, so repeated scans do not waste the free daily request limit.

## Scan Universe

By default, the app scans only the tickers in `data/stocks.csv`.

In the app you can switch the scan universe to all TASE stocks.

You can also import a local CSV or Excel file from the app. The imported file must include `ticker,name` columns. This works locally on the computer running the app.

For personal use, choose `כל מניות ת״א - חינמי אישי`. That mode loads the ticker universe from StockAnalysis and caches it under `data/cache/universe/tase_stockanalysis.csv`.

You can also choose the EODHD universe source. That mode loads the ticker universe from EODHD's `exchange-symbol-list/TA` endpoint and caches it under `data/cache/universe/tase_stocks.csv`.

Notes:

- The StockAnalysis universe source does not require an API key, but it is intended for personal/local use.
- Loading the EODHD ticker universe requires an EODHD API key unless a local cache already exists.
- Wide scans use yfinance for price data by default to avoid exhausting a free EODHD quota.
- You can explicitly enable EODHD price data for a wide scan, but each ticker may consume an API call.

## Share With A Family Member

For a simple local deployment on another Windows computer:

1. Install Python 3.11 or newer from python.org and check "Add python.exe to PATH".
2. Send this project folder as a ZIP file.
3. Unzip it on the other computer.
4. Double-click `run_app.bat`.
5. The app opens locally at `http://localhost:8501`.

All CSV files and cache files stay inside the project folder on that computer.

## Run

```powershell
streamlit run app.py
```

## Tests

```powershell
pytest
```

## MVP Boundaries

- No alerts.
- No backtesting.
- No broker connection.
- No automatic TA-125 discovery.
- No automated trading.
- No investment-advice language.
