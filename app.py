import time
from datetime import datetime, timedelta
import pytz
import streamlit as st
import pandas as pd
import numpy as np
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="15m ORB vs ATR Screener", layout="wide")
st.title("📱 15m ORB vs 15m ATR(14) Screener (FYERS)")

st.markdown("""
    <style>
    div.stButton > button, div.stLinkButton > a {
        height: 60px;
        font-size: 20px;
        font-weight: bold;
    }
    </style>
""", unsafe_allow_html=True)

CLIENT_ID = st.secrets["FYERS_CLIENT_ID"]
SECRET_KEY = st.secrets["FYERS_SECRET_KEY"]
REDIRECT_URI = st.secrets["REDIRECT_URI"]

MULTIPLIER = 2.0
RAW_TICKERS = [
    t.strip() for t in (
        "360ONE, ABB, ABCAPITAL, ADANIENSOL, ADANIENT, "
        "ADANIGREEN, ADANIPORTS, ADANIPOWER, ALKEM, AMBER, "
        "AMBUJACEM, ANANDRATHI, ANGELONE, APLAPOLLO, APOLLOHOSP, "
        "ASHOKLEY, ASIANPAINT, ASTRAL, ATHERENERG, AUBANK, "
        "AUROPHARMA, AXISBANK, BAJAJ-AUTO, BAJAJFINSV, BAJAJHLDNG, "
        "BAJFINANCE, BANDHANBNK, BANKBARODA, BANKINDIA, BDL, "
        "BEL, BHARATFORG, BHARTIARTL, BHEL, BIOCON, "
        "BLUESTARCO, BOSCHLTD, BPCL, BRITANNIA, BSE, "
        "CAMS, CANBK, CDSL, CGPOWER, CHOLAFIN, "
        "CIPLA, COALINDIA, COCHINSHIP, COFORGE, COLPAL, "
        "CONCOR, CROMPTON, CUMMINSIND, DABUR, DELHIVERY, "
        "DIVISLAB, DIXON, DLF, DMART, DRREDDY, "
        "EICHERMOT, ENRIN, ETERNAL, FEDERALBNK, FORCEMOT, "
        "FORTIS, GAIL, GLENMARK, GMRAIRPORT, GODFRYPHLP, "
        "GODREJCP, GODREJPROP, GRASIM, GVT&D, HAL, "
        "HAVELLS, HCLTECH, HDFCAMC, HDFCBANK, HDFCLIFE, "
        "HEROMOTOCO, HINDALCO, HINDPETRO, HINDUNILVR, HINDZINC, "
        "HYUNDAI, ICICIBANK, ICICIGI, ICICIPRULI, IDEA, "
        "IDFCFIRSTB, IEX, INDHOTEL, INDIANB, INDIGO, "
        "INDUSINDBK, INDUSTOWER, INFY, INOXWIND, IOC, "
        "IREDA, IRFC, ITC, JINDALSTEL, JIOFIN, "
        "JSWENERGY, JSWSTEEL, JUBLFOOD, KALYANKJIL, KAYNES, "
        "KEI, KFINTECH, KOTAKBANK, KPITTECH, LAURUSLABS, "
        "LICHSGFIN, LICI, LODHA, LT, LTF, "
        "LTM, LUPIN, M&M, MAHABANK, MANAPPURAM, "
        "MARICO, MARUTI, MAXHEALTH, MAZDOCK, MCX, "
        "MFSL, MGL, MOTHERSON, MOTILALOFS, MPHASIS, "
        "MRF, MUTHOOTFIN, NAM-INDIA, NATIONALUM, NAUKRI, "
        "NBCC, NCC, NESTLEIND, NHPC, NMDC, "
        "NTPC, NYKAA, OBEROIRLTY, OFSS, OIL, "
        "ONGC, PAGEIND, PATANJALI, PAYTM, PEL, "
        "PERSISTENT, PETRONET, PFC, PGEL, PHOENIXLTD, "
        "PIDILITIND, PIIND, PNB, PNBHOUSING, POLICYBZR, "
        "POLYCAB, POONAWALLA, POWERGRID, POWERINDIA, PREMIERENE, "
        "PRESTIGE, RBLBANK, RECLTD, RELIANCE, RVNL, "
        "SAGILITY, SAIL, SAMMAANCAP, SBICARD, SBILIFE, "
        "SBIN, SHREECEM, SHRIRAMFIN, SIEMENS, SJVN, "
        "SOLARINDS, SONACOMS, SRF, SUNPHARMA, SUPREMEIND, "
        "SUZLON, SYNGENE, TATACHEM, TATACONSUM, TATAELXSI, "
        "TATAMOTORS, TATAPOWER, TATASTEEL, TATATECH, TCS, "
        "TECHM, TIINDIA, TITAN, TITAGARH, TORNTPHARM, "
        "TORNTPOWER, TRENT, TVSMOTOR, ULTRACEMCO, UNIONBANK, "
        "UNITDSPR, UNOMINDA, UPL, VBL, VEDL, "
        "VMM, VOLTAS, WIPRO, YESBANK, ZYDUSLIFE"
    ).split(",") if t.strip()
]

# --- 1. Daily FYERS OAuth Login Flow ---
if "access_token" not in st.session_state:
    st.session_state.access_token = None
if "scan_cache" not in st.session_state:
    st.session_state.scan_cache = {}

if "auth_code" in st.query_params and not st.session_state.access_token:
    auth_code = st.query_params["auth_code"]
    session = fyersModel.SessionModel(
        client_id=CLIENT_ID,
        secret_key=SECRET_KEY,
        redirect_uri=REDIRECT_URI,
        response_type="code",
        grant_type="authorization_code"
    )
    session.set_token(auth_code)
    token_resp = session.generate_token()
    if token_resp.get("s") == "ok":
        st.session_state.access_token = token_resp["access_token"]
        st.query_params.clear()
        st.rerun()
    else:
        st.error(f"Login failed: {token_resp.get('message', 'Unknown error')}")

if not st.session_state.access_token:
    session = fyersModel.SessionModel(
        client_id=CLIENT_ID,
        secret_key=SECRET_KEY,
        redirect_uri=REDIRECT_URI,
        response_type="code",
        state="screener"
    )
    login_url = session.generate_authcode()
    st.link_button("🔑 Login with FYERS (Once Daily)", login_url, use_container_width=True)
    st.stop()

with st.expander("⚙️ API Speed Settings", expanded=False):
    plan = st.radio(
        "FYERS API Plan (affects scan speed)",
        ["Standard (45 req/min — ~4.5 min full scan, safe)", "Prime (400 req/min — ~30s full scan)"],
        index=0
    )
    min_interval = 1.35 if "Standard" in plan else 0.15

# --- 2. Screener Logic ---
def calc_atr(df, period=14):
    high_low = df["High"] - df["Low"]
    high_close = np.abs(df["High"] - df["Close"].shift(1))
    low_close = np.abs(df["Low"] - df["Close"].shift(1))
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.ewm(alpha=1/period, adjust=False).mean()

def fetch_and_evaluate(fyers, raw_sym, range_from, range_to):
    payload = {
        "symbol": f"NSE:{raw_sym}-EQ",
        "resolution": "15",
        "date_format": "1",
        "range_from": range_from,
        "range_to": range_to,
        "cont_flag": "1"
    }
    resp = fyers.history(data=payload)

    # Automatic backoff retry if rate-limited (-429)
    if resp.get("code") == -429:
        time.sleep(15)
        resp = fyers.history(data=payload)

    if resp.get("s") != "ok" or not resp.get("candles"):
        return "error", resp.get("message", "No data")

    df = pd.DataFrame(
        resp["candles"],
        columns=["Timestamp", "Open", "High", "Low", "Close", "Volume"]
    )
    if len(df) < 15:
        return "skip", None

    df["Timestamp"] = pd.to_datetime(df["Timestamp"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    df.set_index("Timestamp", inplace=True)

    latest_date = df.index[-1].date()
    today_bars = df[df.index.date == latest_date]
    or_candle = today_bars.between_time("09:15", "09:15")
    if or_candle.empty:
        return "skip", None

    or_high = float(or_candle["High"].iloc[0])
    or_low = float(or_candle["Low"].iloc[0])
    or_range = abs(or_high - or_low)
    ltp = float(today_bars["Close"].iloc[-1])

    atr_15m = float(calc_atr(df, 14).iloc[-1])
    threshold = atr_15m * MULTIPLIER

    if or_range < threshold:
        return "match", {
            "Ticker": raw_sym,
            "LTP": round(ltp, 2),
            "15m OR Range": round(or_range, 2),
            "15m ATR(14)": round(atr_15m, 2),
            "Limit (2×ATR)": round(threshold, 2),
            "OR % of Limit": round((or_range / threshold) * 100, 1)
        }
    return "nomatch", None

if st.button("🔍 Run Screener", use_container_width=True):
    fyers = fyersModel.FyersModel(
        client_id=CLIENT_ID,
        token=st.session_state.access_token,
        is_async=False,
        log_path=""
    )

    ist = pytz.timezone("Asia/Kolkata")
    now_ist = datetime.now(ist)
    # Cache key updates every 15 minutes during market hours (or once after 3:30 PM)
    if now_ist.hour > 15 or (now_ist.hour == 15 and now_ist.minute >= 30):
        slot_key = f"{now_ist.strftime('%Y-%m-%d')}-EOD"
    else:
        slot_key = f"{now_ist.strftime('%Y-%m-%d-%H')}-{now_ist.minute // 15}"

    range_to = now_ist.strftime("%Y-%m-%d")
    range_from = (now_ist - timedelta(days=7)).strftime("%Y-%m-%d")

    results = []
    errors = []
    progress = st.progress(0)
    status_box = st.empty()

    for i, sym in enumerate(RAW_TICKERS):
        cache_id = f"{slot_key}:{sym}"
        if cache_id in st.session_state.scan_cache:
            status, data = st.session_state.scan_cache[cache_id]
        else:
            t0 = time.time()
            status, data = fetch_and_evaluate(fyers, sym, range_from, range_to)
            if status != "error":
                st.session_state.scan_cache[cache_id] = (status, data)
            elapsed = time.time() - t0
            if elapsed < min_interval:
                time.sleep(min_interval - elapsed)

        if status == "match":
            results.append(data)
        elif status == "error":
            errors.append(f"{sym}: {data}")

        progress.progress((i + 1) / len(RAW_TICKERS))
        status_box.caption(f"Scanned: {i + 1}/{len(RAW_TICKERS)} | Matches: {len(results)} | Errors: {len(errors)}")

    if results:
        res_df = pd.DataFrame(results).sort_values(by="OR % of Limit", ascending=True)
        res_df["OR % of Limit"] = res_df["OR % of Limit"].astype(str) + "%"
        st.success(f"Found {len(res_df)} matching stocks (out of {len(RAW_TICKERS)} scanned)")

        visible_rows = min(len(res_df), 50)
        table_height = (visible_rows + 1) * 35 + 3
        st.dataframe(res_df, use_container_width=True, hide_index=True, height=table_height)
    else:
        st.warning("No stocks matched the criteria.")

    if errors:
        with st.expander(f"⚠️ {len(errors)} symbols skipped/errored"):
            st.write(", ".join(errors[:20]))
