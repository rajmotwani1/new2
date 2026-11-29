import streamlit as st
import pandas as pd
import requests
from datetime import datetime
from zoneinfo import ZoneInfo
from streamlit_autorefresh import st_autorefresh

from src.participant_options import fetch_nse_participant_reports, parse_participant_report, build_position_table

UPSTOX_BASE = "https://api.upstox.com"
INDICES = {
    "NIFTY 50": "NSE_INDEX|Nifty 50",
    "BANKNIFTY": "NSE_INDEX|Nifty Bank",
}
IST = ZoneInfo("Asia/Kolkata")


def _token():
    try:
        token = st.secrets.get("UPSTOX_ACCESS_TOKEN", "")
        if not token:
            section = st.secrets.get("upstox", {})
            if hasattr(section, "get"):
                token = section.get("access_token", "")
        if token:
            return str(token).strip()
    except Exception:
        pass
    return str(st.session_state.get("access_token", "")).strip()


def _upstox_get(path, token, params=None):
    response = requests.get(
        UPSTOX_BASE + path,
        params=params,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        timeout=20,
    )
    if response.status_code >= 400:
        try:
            detail = response.json()
        except Exception:
            detail = response.text[:300]
        raise RuntimeError(f"Upstox HTTP {response.status_code}: {detail}")
    payload = response.json()
    if payload.get("status") == "error":
        raise RuntimeError(str(payload))
    return payload.get("data", [])


def _fetch_chain(token, instrument_key, expiry):
    data = _upstox_get(
        "/v2/option/chain",
        token,
        {"instrument_key": instrument_key, "expiry_date": expiry},
    )
    if not isinstance(data, list) or not data:
        raise ValueError("Upstox returned an empty option chain for this expiry.")
    rows = []
    for item in data:
        call = item.get("call_options") or {}
        put = item.get("put_options") or {}
        cm = call.get("market_data") or {}
        pm = put.get("market_data") or {}
        cg = call.get("option_greeks") or {}
        pg = put.get("option_greeks") or {}
        rows.append({
            "Strike": pd.to_numeric(item.get("strike_price"), errors="coerce"),
            "Spot": pd.to_numeric(item.get("underlying_spot_price"), errors="coerce"),
            "PCR": pd.to_numeric(item.get("pcr"), errors="coerce"),
            "CE Key": call.get("instrument_key", ""),
            "CE LTP": pd.to_numeric(cm.get("ltp"), errors="coerce"),
            "CE Close": pd.to_numeric(cm.get("close_price"), errors="coerce"),
            "CE OI": pd.to_numeric(cm.get("oi"), errors="coerce"),
            "CE Prev OI": pd.to_numeric(cm.get("prev_oi"), errors="coerce"),
            "CE Volume": pd.to_numeric(cm.get("volume"), errors="coerce"),
            "CE Bid Qty": pd.to_numeric(cm.get("bid_qty"), errors="coerce"),
            "CE Ask Qty": pd.to_numeric(cm.get("ask_qty"), errors="coerce"),
            "CE IV": pd.to_numeric(cg.get("iv"), errors="coerce"),
            "PE Key": put.get("instrument_key", ""),
            "PE LTP": pd.to_numeric(pm.get("ltp"), errors="coerce"),
            "PE Close": pd.to_numeric(pm.get("close_price"), errors="coerce"),
            "PE OI": pd.to_numeric(pm.get("oi"), errors="coerce"),
            "PE Prev OI": pd.to_numeric(pm.get("prev_oi"), errors="coerce"),
            "PE Volume": pd.to_numeric(pm.get("volume"), errors="coerce"),
            "PE Bid Qty": pd.to_numeric(pm.get("bid_qty"), errors="coerce"),
            "PE Ask Qty": pd.to_numeric(pm.get("ask_qty"), errors="coerce"),
            "PE IV": pd.to_numeric(pg.get("iv"), errors="coerce"),
        })
    frame = pd.DataFrame(rows).dropna(subset=["Strike"]).sort_values("Strike").reset_index(drop=True)
    if frame.empty:
        raise ValueError("Option chain did not contain valid strike rows.")
    for side in ("CE", "PE"):
        frame[f"{side} OI Change"] = frame[f"{side} OI"].fillna(0) - frame[f"{side} Prev OI"].fillna(0)
        frame[f"{side} Premium Change %"] = (
            (frame[f"{side} LTP"] - frame[f"{side} Close"]) /
            frame[f"{side} Close"].replace(0, pd.NA) * 100
        )
    return frame


def _summarize(chain):
    call_oi = float(chain["CE OI"].fillna(0).sum())
    put_oi = float(chain["PE OI"].fillna(0).sum())
    call_prev = float(chain["CE Prev OI"].fillna(0).sum())
    put_prev = float(chain["PE Prev OI"].fillna(0).sum())
    call_vol = float(chain["CE Volume"].fillna(0).sum())
    put_vol = float(chain["PE Volume"].fillna(0).sum())
    spot = float(chain["Spot"].dropna().iloc[0]) if chain["Spot"].notna().any() else None
    pcr = put_oi / call_oi if call_oi else None
    ce_wall = chain.loc[chain["CE OI"].fillna(0).idxmax()] if chain["CE OI"].notna().any() else None
    pe_wall = chain.loc[chain["PE OI"].fillna(0).idxmax()] if chain["PE OI"].notna().any() else None
    return {
        "spot": spot, "pcr": pcr, "call_oi": call_oi, "put_oi": put_oi,
        "call_oi_change": call_oi - call_prev, "put_oi_change": put_oi - put_prev,
        "call_volume": call_vol, "put_volume": put_vol,
        "ce_wall": float(ce_wall["Strike"]) if ce_wall is not None else None,
        "pe_wall": float(pe_wall["Strike"]) if pe_wall is not None else None,
    }


def _format_num(value):
    return "—" if value is None or pd.isna(value) else f"{value:,.0f}"


def _participant_panel():
    st.subheader("NSE participant positioning — latest published report")
    st.caption("This is exchange-published participant-category data, not a live order feed.")
    if st.button("Fetch latest FII / DII / PRO / CLIENT F&O report", key="smart_fetch_participant"):
        with st.spinner("Checking recent NSE participant reports..."):
            try:
                reports = fetch_nse_participant_reports(limit=1, lookback_days=14)
                oi_reports = [r for r in reports if r["report_type"] == "Open Interest"]
                if not oi_reports:
                    raise RuntimeError("NSE did not return a readable Open Interest report.")
                latest = max(oi_reports, key=lambda r: r["report_date"])
                parsed = parse_participant_report(latest["raw"], report_type="oi")
                st.session_state["smart_participant_table"] = build_position_table(parsed)
                st.session_state["smart_participant_date"] = latest["report_date"]
                st.success(f"Loaded NSE participant OI report: {latest['report_date']}")
            except Exception as exc:
                st.error(f"NSE participant report unavailable: {exc}")
    table = st.session_state.get("smart_participant_table")
    if isinstance(table, pd.DataFrame) and not table.empty:
        st.caption(f"Report date: {st.session_state.get('smart_participant_date', 'unknown')}")
        fii = table[table["Participant"] == "FII"]
        dii = table[table["Participant"] == "DII"]
        if not fii.empty:
            row = fii.iloc[0]
            cols = st.columns(3)
            cols[0].metric("FII net index futures", _format_num(row["Net Index Futures"]))
            cols[1].metric("FII net index calls", _format_num(row["Net Index Calls"]))
            cols[2].metric("FII net index puts", _format_num(row["Net Index Puts"]))
        if not dii.empty:
            row = dii.iloc[0]
            cols = st.columns(3)
            cols[0].metric("DII net index futures", _format_num(row["Net Index Futures"]))
            cols[1].metric("DII net index calls", _format_num(row["Net Index Calls"]))
            cols[2].metric("DII net index puts", _format_num(row["Net Index Puts"]))
        with st.expander("Full participant table"):
            st.dataframe(table, use_container_width=True, hide_index=True)


def smart_money_page():
    st.header("🐋 FII / DII Smart Money Tracker")
    st.caption("NIFTY 50 and BANKNIFTY only · Upstox option-chain snapshots + NSE participant reports")
    token = _token()
    if not token:
        st.warning("Upstox token not found. Add UPSTOX_ACCESS_TOKEN in Streamlit Cloud → App settings → Secrets.")
        return

    controls = st.columns([1.2, 1.2, 1, 1])
    index_name = controls[0].selectbox("Index", list(INDICES), key="smart_index")
    expiry = controls[1].selectbox(
        "Expiry",
        ["current_week", "next_week", "current_month", "next_month"],
        key="smart_expiry",
    )
    refresh_seconds = controls[2].selectbox("Refresh", [30, 60, 120], index=0, format_func=lambda x: f"{x} sec", key="smart_refresh_seconds")
    auto_refresh = controls[3].toggle("Auto refresh", value=True, key="smart_auto_refresh")
    if auto_refresh:
        st_autorefresh(interval=int(refresh_seconds * 1000), limit=None, key="smart_money_autorefresh")

    instrument_key = INDICES[index_name]
    try:
        with st.spinner(f"Fetching {index_name} option chain..."):
            chain = _fetch_chain(token, instrument_key, expiry)
        summary = _summarize(chain)
        now = datetime.now(IST)
        st.caption(f"Last API snapshot: {now:%d %b %Y, %I:%M:%S %p IST} · Expiry: {expiry.replace('_', ' ').title()}")
        previous_spot = st.session_state.get(f"smart_prev_spot_{index_name}")
        if summary["spot"] is not None:
            spot_delta = summary["spot"] - previous_spot if previous_spot is not None else None
            st.session_state[f"smart_prev_spot_{index_name}"] = summary["spot"]
        else:
            spot_delta = None

        metrics = st.columns(4)
        metrics[0].metric(f"{index_name} spot", f"{summary['spot']:,.2f}" if summary["spot"] is not None else "—", f"{spot_delta:+.2f} since previous refresh" if spot_delta is not None else None)
        metrics[1].metric("Option-chain PCR (OI)", f"{summary['pcr']:.2f}" if summary["pcr"] is not None else "—")
        metrics[2].metric("Total CE OI change", _format_num(summary["call_oi_change"]))
        metrics[3].metric("Total PE OI change", _format_num(summary["put_oi_change"]))

        call_write = chain[(chain["CE OI Change"] > 0) & (chain["CE Premium Change %"] < 0)]["CE OI Change"].sum()
        put_write = chain[(chain["PE OI Change"] > 0) & (chain["PE Premium Change %"] < 0)]["PE OI Change"].sum()
        call_buy = chain[(chain["CE OI Change"] > 0) & (chain["CE Premium Change %"] > 0)]["CE OI Change"].sum()
        put_buy = chain[(chain["PE OI Change"] > 0) & (chain["PE Premium Change %"] > 0)]["PE OI Change"].sum()
        st.subheader("Option activity clues")
        activity = st.columns(4)
        activity[0].metric("Call OI addition + premium down", _format_num(call_write))
        activity[1].metric("Put OI addition + premium down", _format_num(put_write))
        activity[2].metric("Call OI addition + premium up", _format_num(call_buy))
        activity[3].metric("Put OI addition + premium up", _format_num(put_buy))
        st.caption("These are option-chain clues, not proof of writing or buying: OI and premium changes can also reflect spreads, hedges and changing volatility.")

        st.subheader("Key option-chain levels")
        walls = st.columns(2)
        walls[0].metric("Highest Call OI strike (resistance watch)", f"{summary['ce_wall']:,.0f}" if summary["ce_wall"] is not None else "—")
        walls[1].metric("Highest Put OI strike (support watch)", f"{summary['pe_wall']:,.0f}" if summary["pe_wall"] is not None else "—")

        spot = summary["spot"]
        if spot is not None:
            atm_idx = (chain["Strike"] - spot).abs().idxmin()
            atm_strike = chain.loc[atm_idx, "Strike"]
            width = st.slider("Strikes around ATM", 3, 15, 8, key=f"smart_width_{index_name}")
            selected = chain[(chain["Strike"] >= atm_strike - width * (chain["Strike"].diff().median() or 50)) &
                             (chain["Strike"] <= atm_strike + width * (chain["Strike"].diff().median() or 50))].copy()
        else:
            selected = chain
        display_cols = [
            "Strike", "CE OI", "CE OI Change", "CE Volume", "CE LTP",
            "PE LTP", "PE Volume", "PE OI Change", "PE OI", "PCR",
        ]
        st.subheader("Live option chain around ATM")
        st.dataframe(selected[display_cols].sort_values("Strike"), use_container_width=True, hide_index=True, height=520)
        st.download_button(
            "Download current option-chain snapshot",
            chain.to_csv(index=False).encode("utf-8"),
            f"{index_name.lower().replace(' ', '_')}_option_chain.csv",
            "text/csv",
        )
    except Exception as exc:
        st.error(f"Could not load Upstox option chain: {exc}")
        st.info("Check that your Upstox token is valid and the selected expiry is available.")

    st.divider()
    _participant_panel()
    st.warning("Important: NSE participant OI is a published snapshot, not live. Upstox option-chain values are live API snapshots refreshed at the selected interval. This dashboard estimates activity; it cannot identify a specific FII's live orders or guarantee directional intent.")
