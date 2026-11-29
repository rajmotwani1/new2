import re
import pandas as pd

PARTICIPANTS = ["FII", "DII", "PRO", "CLIENT"]

def _norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).strip().lower()).strip()

def _find_col(columns, terms):
    for col in columns:
        name = _norm(col)
        if all(term in name for term in terms): return col
    return None

def parse_participant_report(raw):
    if raw.empty: raise ValueError("CSV is empty.")
    raw = raw.copy()
    raw.columns = [str(c).strip() for c in raw.columns]
    participant_col = next((c for c in raw.columns if _norm(c) in ("client type","participant","participant type","client category")), None)
    if participant_col is None:
        participant_col = next((c for c in raw.columns if "client" in _norm(c) and "type" in _norm(c)), None)
    if participant_col is None: raise ValueError("Could not identify participant/category column (expected Client Type).")
    terms = {"Long Call":["option","index","call","long"],"Short Call":["option","index","call","short"],"Long Put":["option","index","put","long"],"Short Put":["option","index","put","short"]}
    found = {label:_find_col(raw.columns, words) for label,words in terms.items()}
    missing = [k for k,v in found.items() if v is None]
    if missing: raise ValueError("Missing expected Index Options columns: " + ", ".join(missing) + ". Upload the Participant-wise Open Interest CSV with flattened headers.")
    data = pd.DataFrame()
    data["Participant"] = raw[participant_col].astype(str).str.upper().str.strip().replace({
        "FOREIGN INSTITUTIONAL INVESTORS":"FII","FOREIGN INSTITUTIONAL INVESTOR":"FII",
        "DOMESTIC INSTITUTIONAL INVESTORS":"DII","DOMESTIC INSTITUTIONAL INVESTOR":"DII",
        "PROPRIETARY":"PRO","PROPRIETARY TRADERS":"PRO","CLIENTS":"CLIENT"})
    for label,col in found.items():
        data[label] = pd.to_numeric(raw[col].astype(str).str.replace(",","",regex=False).str.replace("-","0",regex=False), errors="coerce").fillna(0)
    data = data[data["Participant"].isin(PARTICIPANTS)]
    if data.empty: raise ValueError("No FII, DII, PRO or CLIENT rows found.")
    data = data.groupby("Participant",as_index=False)[list(found)].sum()
    data["Net Call (Long − Short)"] = data["Long Call"] - data["Short Call"]
    data["Net Put (Long − Short)"] = data["Long Put"] - data["Short Put"]
    return data

def build_position_table(parsed):
    cols = ["Participant","Long Call","Short Call","Long Put","Short Put","Net Call (Long − Short)","Net Put (Long − Short)"]
    return parsed[cols].sort_values("Participant").reset_index(drop=True)

def classify_bias(row):
    call_net, put_net = float(row["Net Call (Long − Short)"]), float(row["Net Put (Long − Short)"])
    if call_net > 0 and put_net < 0: return "Bullish tilt","Net long calls and net short puts; verify futures, spreads and trend."
    if call_net < 0 and put_net > 0: return "Bearish / hedged tilt","Net short calls and net long puts; may include hedges or multi-leg strategies."
    if call_net > 0 and put_net > 0: return "Two-sided / volatility exposure","Net long both calls and puts."
    if call_net < 0 and put_net < 0: return "Two-sided short option exposure","Net short both calls and puts; may be premium-selling structures."
    return "Mixed / near-neutral","Net exposures are mixed or close to zero. Compare daily changes and futures positions."


def fetch_nse_participant_oi_reports(limit=5, lookback_days=14):
    """Fetch the latest available NSE F&O participant-wise OI CSVs.

    NSE archive filenames use DDMMYYYY and are published under the nsccl archive.
    Returns newest-first dictionaries containing report_date, filename and raw DataFrame.
    """
    from datetime import date, timedelta
    from io import BytesIO
    import requests

    session = requests.Session()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
        "Accept": "text/csv,text/plain,*/*",
        "Referer": "https://www.nseindia.com/",
    }
    session.headers.update(headers)
    found = []
    errors = []
    today = date.today()

    for offset in range(max(1, int(lookback_days))):
        report_day = today - timedelta(days=offset)
        if report_day.weekday() >= 5:
            continue
        filename = f"fao_participant_oi_{report_day.strftime('%d%m%Y')}.csv"
        url = f"https://archives.nseindia.com/content/nsccl/{filename}"
        try:
            response = session.get(url, timeout=18)
            if response.status_code != 200 or not response.content:
                continue
            content_type = response.headers.get("Content-Type", "").lower()
            if "html" in content_type or response.content.lstrip().lower().startswith(b"<!doctype html"):
                continue

            raw = None
            parse_error = None
            for read_kwargs in ({}, {"header": 1}, {"header": 2}):
                try:
                    candidate = pd.read_csv(BytesIO(response.content), **read_kwargs)
                    parse_participant_report(candidate)
                    raw = candidate
                    break
                except Exception as exc:
                    parse_error = exc
            if raw is None:
                errors.append(f"{filename}: {parse_error}")
                continue

            found.append({
                "report_date": report_day.isoformat(),
                "filename": filename,
                "raw": raw,
                "url": url,
            })
            if len(found) >= max(1, int(limit)):
                break
        except requests.RequestException as exc:
            errors.append(f"{filename}: {exc}")

    if not found:
        detail = "; ".join(errors[-2:]) if errors else "No report file was found in the recent trading-day window."
        raise RuntimeError(
            "Could not download a readable NSE Participant-wise OI report. "
            "NSE may be blocking automated requests or the archive may not be published yet. "
            + detail
        )
    return found
