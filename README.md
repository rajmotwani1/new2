# India Smart Money Pro V2

Streamlit research workspace for NIFTY 50 and BANKNIFTY with Live Market, Backtest & Replay, FII/DII History, and FII Options Intelligence.

## Included
- Upstox V3 REST quote snapshots (manual refresh; not continuous WebSocket streaming).
- Upstox V3 historical candles.
- OHLCV CSV upload and EMA/VWAP charting.
- Long-only EMA crossover example backtest with P&L, drawdown, equity curve and CSV export.
- Automatic NSE participant-wise F&O Open Interest and Trading Volume fetcher for FII, DII, PRO and CLIENT across index futures, stock futures, index options and stock options; includes net exposure and report-to-report comparison.
- Automatic NSE cash-market FII/FPI and DII flow dashboard. GitHub Actions archives the latest daily snapshot on weekdays at 8:00 PM IST; history builds from the first successful run. NSE's public endpoint exposes the latest session only, so it cannot backfill older dates.
- NSE CSV/XLSX report inspection.

## Run locally
Python 3.10+:
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Deploy
Use Streamlit Community Cloud with repository root as the app directory and `app.py` as the main file. Add the token under App settings → Secrets as `UPSTOX_ACCESS_TOKEN = "your_token"` (or `[upstox]` then `access_token = "your_token"`). The app reads Streamlit Secrets automatically, so you do not need to paste the token on each page. Never commit real access tokens to GitHub. If the broker token expires, update the Streamlit Secret with a fresh token.

## Data limitations
Participant positioning is aggregate category open interest, not participant identity at individual strikes and not necessarily fresh trades. The parser expects flattened CSV headers. Candle-derived delta is a proxy; true footprint/CVD requires trade-level data and aggressor classification. Historical depth replay and an actual India-wide liquidation feed are not included. Validate instrument keys, API entitlements, costs, fills and expiry handling before relying on backtest results.
