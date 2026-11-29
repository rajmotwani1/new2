import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import date, timedelta
from src.upstox_client import UpstoxClient
from src.analytics import add_indicators, make_chart, summarize_market
from src.backtest import ema_backtest, performance_stats
from src.data_utils import normalize_candles, load_csv
from src.participant_options import parse_participant_report, build_position_table, classify_bias, fetch_nse_participant_oi_reports

DEFAULT_KEYS = {"NIFTY 50":"NSE_INDEX|Nifty 50","BANKNIFTY":"NSE_INDEX|Nifty Bank"}

def _client():
    token = st.session_state.get("access_token","").strip()
    return UpstoxClient(token) if token else None

def _auth_box():
    with st.expander("🔐 Connect Upstox (token stays in this browser session)", expanded=not bool(st.session_state.get("access_token"))):
        token = st.text_input("Upstox access token", type="password", key="token_input")
        if st.button("Connect token"):
            if token.strip():
                st.session_state["access_token"] = token.strip()
                st.success("Token stored in this Streamlit session, not project files.")
                st.rerun()
            else: st.warning("Paste a valid access token.")

def _instrument_picker(prefix=""):
    market = st.selectbox("Market", list(DEFAULT_KEYS), key=f"{prefix}market")
    instrument = st.text_input("Upstox instrument key", value=DEFAULT_KEYS[market], key=f"{prefix}instrument")
    return market, instrument.strip()

def live_page():
    st.header("📡 Live Market")
    st.info("This release uses authenticated Upstox REST quote snapshots with manual refresh; continuous WebSocket streaming is not implemented.")
    _auth_box()
    _, instrument = _instrument_picker("live")
    if st.button("Fetch latest quote", type="primary"):
        client = _client()
        if not client: st.error("Connect your Upstox access token first.")
        else:
            try:
                st.session_state["last_quote"] = client.full_quote(instrument)
                st.session_state["last_quote_instrument"] = instrument
            except Exception as e: st.error(f"Quote request failed: {e}")
    payload = st.session_state.get("last_quote")
    if payload and st.session_state.get("last_quote_instrument") == instrument:
        data = payload.get("data", {})
        item = next(iter(data.values()), {}) if isinstance(data,dict) else {}
        ltp, vol, oi = item.get("last_price",item.get("ltp")), item.get("volume"), item.get("oi")
        cols = st.columns(3)
        cols[0].metric("Last price", f"{ltp:,.2f}" if isinstance(ltp,(int,float)) else "—")
        cols[1].metric("Volume", f"{vol:,}" if isinstance(vol,(int,float)) else "—")
        cols[2].metric("Open interest", f"{oi:,}" if isinstance(oi,(int,float)) else "—")
        st.subheader("Raw quote response")
        with st.expander("Debug response"): st.json(payload)
    else: st.warning("No quote loaded yet. Connect Upstox and fetch a quote.")
    st.caption("Index spot has no executable order book. Use futures/options contracts for market depth.")

def _get_history(instrument, interval, start, end):
    client = _client()
    if not client: raise RuntimeError("Connect Upstox token first.")
    unit = "hours" if interval == "60" else "minutes"
    iv = "1" if interval == "60" else interval
    return client.historical_candles(instrument,unit,iv,start,end)

def backtest_page():
    st.header("🧪 Backtest & Historical Replay")
    _auth_box()
    source = st.radio("Historical data source",["Upstox Historical API","Upload OHLCV CSV"],horizontal=True)
    if source == "Upstox Historical API":
        _, instrument = _instrument_picker("bt")
        label = st.selectbox("Timeframe",["1 min","3 min","5 min","15 min","30 min","1 hour"],index=2)
        interval = {"1 min":"1","3 min":"3","5 min":"5","15 min":"15","30 min":"30","1 hour":"60"}[label]
        c1,c2 = st.columns(2)
        start = c1.date_input("From",date.today()-timedelta(days=25))
        end = c2.date_input("To",date.today()-timedelta(days=1))
        if st.button("Load historical candles",type="primary"):
            try:
                st.session_state["bt_df"] = normalize_candles(_get_history(instrument,interval,start.isoformat(),end.isoformat()))
                st.session_state["bt_source"] = f"Upstox API · {instrument} · {label}"
            except Exception as e: st.error(f"Historical request failed: {e}")
    else:
        uploaded = st.file_uploader("Upload OHLCV CSV",type=["csv"])
        if uploaded:
            try:
                st.session_state["bt_df"] = load_csv(uploaded)
                st.session_state["bt_source"] = f"Uploaded CSV · {uploaded.name}"
            except Exception as e: st.error(f"Could not read CSV: {e}")
    df = st.session_state.get("bt_df")
    if df is None or df.empty:
        st.info("Load historical candles or upload a CSV to begin."); return
    st.success(f"Loaded {len(df):,} candles · {st.session_state.get('bt_source','Historical data')}")
    df = add_indicators(df)
    stats = summarize_market(df)
    c = st.columns(4)
    c[0].metric("Candles",f"{len(df):,}")
    c[1].metric("Latest close",f"{df.close.iloc[-1]:,.2f}")
    c[2].metric("Period high",f"{stats['high']:,.2f}")
    c[3].metric("Period low",f"{stats['low']:,.2f}")
    st.plotly_chart(make_chart(df),use_container_width=True)
    with st.expander("Strategy settings"):
        fast = st.number_input("Fast EMA",2,100,9)
        slow = st.number_input("Slow EMA",3,300,21)
        capital = st.number_input("Initial capital (₹)",1000,100000000,100000,step=10000)
        qty = st.number_input("Quantity",1,100000,1)
        cost = st.number_input("Estimated costs (bps)",0.0,100.0,10.0)
    result = ema_backtest(df,int(fast),int(slow),float(capital),int(qty),float(cost))
    m = performance_stats(result,float(capital))
    k = st.columns(5)
    k[0].metric("Net P&L",f"₹{m['net_pnl']:,.0f}")
    k[1].metric("Return",f"{m['return_pct']:.2f}%")
    k[2].metric("Win rate",f"{m['win_rate']:.1f}%")
    k[3].metric("Max drawdown",f"{m['max_drawdown']:.2f}%")
    k[4].metric("Closed trades",str(m["trades"]))
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=result.index,y=result["equity"],name="Equity"))
    fig.update_layout(height=300,title="Backtest equity curve")
    st.plotly_chart(fig,use_container_width=True)
    st.dataframe(result[result.trade_event != ""][["close","trade_event","position","equity"]].tail(300),use_container_width=True)
    st.download_button("Download backtest CSV",result.to_csv().encode("utf-8"),"backtest_results.csv","text/csv")
    st.warning("Candle-based research only; it does not reconstruct historical order-book depth, true footprint, participant identity or actual liquidations.")

def fii_options_page():
    st.header("🧭 FII / DII / PRO / CLIENT Options Intelligence")
    st.caption("Participant-category aggregate positioning from NSE Participant-wise Open Interest reports; not individual strike-level identity.")
    st.markdown("[Download official NSE derivatives reports](https://www.nseindia.com/all-reports-derivatives)")
    st.info("NSE OI reports show outstanding positions, not necessarily fresh trades. Auto-fetch downloads the latest available report and recent trading sessions.")

    fetch_col, status_col = st.columns([1, 2])
    with fetch_col:
        fetch_clicked = st.button("⬇️ Fetch latest NSE reports", type="primary", key="fetch_nse_participant_oi")
    with status_col:
        st.caption("Fetches up to 5 recent trading-day reports for comparison. Manual CSV upload remains available as backup.")

    if fetch_clicked:
        with st.spinner("Connecting to NSE archives and checking recent trading days..."):
            try:
                reports = fetch_nse_participant_oi_reports(limit=5, lookback_days=14)
                auto_frames = []
                for report in reports:
                    parsed = parse_participant_report(report["raw"])
                    parsed["source_file"] = f"NSE Auto · {report['report_date']}"
                    parsed["report_date"] = report["report_date"]
                    auto_frames.append(parsed)
                st.session_state["nse_auto_participant_reports"] = auto_frames
                st.session_state["nse_auto_participant_status"] = (
                    f"Fetched {len(auto_frames)} report(s); latest date {reports[0]['report_date']}."
                )
                st.success(st.session_state["nse_auto_participant_status"])
            except Exception as e:
                st.error(f"NSE auto-fetch failed: {e}")
                st.caption("You can still upload the CSV manually below. NSE may temporarily restrict automated downloads.")

    if st.session_state.get("nse_auto_participant_status"):
        st.caption("Last fetch: " + st.session_state["nse_auto_participant_status"])

    uploads = st.file_uploader(
        "Or upload NSE Participant-wise OI CSV file(s) (optional backup)",
        type=["csv"], accept_multiple_files=True, key="participant_oi_upload"
    )
    frames = list(st.session_state.get("nse_auto_participant_reports", []))
    errors = []
    for f in uploads or []:
        try:
            parsed = parse_participant_report(pd.read_csv(f))
            parsed["source_file"] = f"Manual · {f.name}"
            parsed["report_date"] = ""
            frames.append(parsed)
        except Exception as e:
            errors.append(f"{f.name}: {e}")
    for err in errors:
        st.error(err)

    if not frames:
        st.markdown("Shows Long Call, Short Call, Long Put, Short Put, net exposures and comparison across fetched or uploaded reports.")
        st.info("Click 'Fetch latest NSE reports' to load data automatically, or upload a CSV manually.")
        return

    all_data = pd.concat(frames, ignore_index=True)
    names = list(dict.fromkeys(all_data.source_file.tolist()))
    st.success(f"Loaded {len(names)} report(s). Verify report dates before interpreting changes.")
    selected = st.selectbox("Report to inspect", names, index=0)
    table = build_position_table(all_data[all_data.source_file == selected])
    st.subheader("Participant-wise index options positioning")
    st.dataframe(table, use_container_width=True, hide_index=True)
    st.subheader("Net option exposure")
    st.bar_chart(table.set_index("Participant")[["Net Call (Long − Short)", "Net Put (Long − Short)"]])
    st.subheader("Positioning interpretation")
    for _, row in table.iterrows():
        bias, note = classify_bias(row)
        st.write(f"**{row['Participant']} — {bias}** · {note}")

    if len(names) >= 2:
        st.subheader("Change versus previous report")
        current = st.selectbox("Current report", names, index=0, key="current_report")
        previous_options = [x for x in names if x != current]
        previous = st.selectbox("Previous report", previous_options, key="previous_report")
        cur = build_position_table(all_data[all_data.source_file == current]).set_index("Participant")
        prev = build_position_table(all_data[all_data.source_file == previous]).set_index("Participant")
        numeric = ["Long Call", "Short Call", "Long Put", "Short Put", "Net Call (Long − Short)", "Net Put (Long − Short)"]
        delta = cur[numeric].subtract(prev[numeric], fill_value=0)
        delta.insert(0, "Participant", delta.index)
        st.dataframe(delta.reset_index(drop=True), use_container_width=True, hide_index=True)
        st.caption("Current selected report minus previous selected report. NSE reports are EOD aggregate OI snapshots.")

    st.download_button(
        "Download parsed positioning CSV",
        table.to_csv(index=False).encode("utf-8"),
        "participant_options_positioning.csv",
        "text/csv"
    )
    st.warning("Long/short option OI is aggregate participant-category open interest. A single leg may be a hedge or part of a spread; do not treat this alone as a trading signal.")

def institutional_page():
    st.header("🏦 FII / DII History")
    st.caption("Upload official NSE participant-wise, FII derivatives or cash-market reports.")
    st.markdown("[NSE Derivatives Reports](https://www.nseindia.com/all-reports-derivatives) · [NSE Reports](https://www.nseindia.com/all-reports)")
    uploaded = st.file_uploader("Upload NSE CSV/XLSX report",type=["csv","xlsx"],key="institutional_upload")
    if uploaded:
        try:
            df = pd.read_excel(uploaded) if uploaded.name.lower().endswith(".xlsx") else pd.read_csv(uploaded)
            st.success(f"Loaded {len(df)} rows from {uploaded.name}")
            st.dataframe(df,use_container_width=True,height=420)
            st.download_button("Download source copy",df.to_csv(index=False).encode(),"institutional_source.csv","text/csv")
        except Exception as e: st.error(f"Could not parse report: {e}")
    else:
        st.info("Upload official NSE reports for inspection. This release preserves raw source data and does not invent live participant positioning.")
