import time
from datetime import datetime, timedelta
import pytz
import streamlit as st
import pandas as pd
from fyers_apiv3 import fyersModel

st.set_page_config(page_title="1H CRT Sweep Screener", layout="wide")
st.title("📱 1H CRT Sweep Screener (FYERS)")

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

RAW_TICKERS = [
    t.strip() for t in (
"360ONE, ABCAPITAL, ADANIENSOL, ADANIENT, ADANIGREEN, ADANIPORTS, ADANIPOWER, AMBUJACEM, ANANDRATHI, ANGELONE, "
"APLAPOLLO, APOLLOHOSP, ASIANPAINT, ASTRAL, ATHERENERG, AUBANK, AUROPHARMA, AXISBANK, BAJAJFINSV, BAJAJHLDNG, "
"BAJFINANCE, BANKBARODA, BDL, BEL, BHARATFORG, BHARTIARTL, BHEL, BIOCON, BLUESTARCO, BPCL, "
"CAMS, CDSL, CGPOWER, CHOLAFIN, CIPLA, COALINDIA, COCHINSHIP, COFORGE, COLPAL, CONCOR,"
"DABUR, DELHIVERY, DLF, DMART, DRREDDY, EICHERMOT, ENRIN, ETERNAL, FEDERALBNK, FORTIS, "
"GAIL, GLENMARK, GODFRYPHLP, GODREJCP, GODREJPROP, GRASIM, HAVELLS, HCLTECH, HDFCAMC, HDFCBANK, "
"HDFCLIFE, HINDALCO, HINDPETRO, HINDUNILVR, HINDZINC, HYUNDAI, ICICIBANK, ICICIGI, ICICILIFE, IEX, "
"INDHOTEL, INDIANB, INDUSINDBK, INDUSTOWER, INFY, IREDA, ITC, JINDALSTEL, JIOFIN, JSWENERGY, "
"JSWSTEEL, JUBLFOOD, KALYANKJIL, KAYNES, KEI, KFINTECH, KOTAKBANK, KPITTECH, LAURUSLABS, LICHSGFIN, "
"LICI, LODHA, LTF, LUPIN, M&M, MANAPPURAM, MARICO, MAXHEALTH, MAZDOCK, MFSL, "
"MGL, MOTILALOFS, MPHASIS, MRF, MUTHOOTFIN, NATIONALUM, NAUKRI, NBCC, NCC, NESTLEIND, "
"NHPC, NTPC, NYKAA, OBEROIRLTY, OIL, ONGC, PATANJALI, PAYTM, PIRAMALFIN, PETRONET, "
"PFC, PGEL, PHOENIXLTD, PIDILITIND, PIIND, PNBHOUSING, POLICYBZR, POONAWALLA, POWERGRID, PREMIERENE, "
"PRESTIGE, RBLBANK, RECLTD, RELIANCE, SAMMAANCAP, SBICARD, SBILIFE, SBIN, SHRIRAMFIN, SIEMENS, "
"SJVN, SONACOMS, SRF, SUNPHARMA, SUPREMEIND, SYNGENE, TATACHEM, TATACONSUM, TATAELXSI, TMCV, "
"TATAPOWER, TATATECH, TCS, TECHM, TIINDIA, TITAGARH, TORNTPOWER, TRENT, UNIONBANK, UNITDSPR, "
"UNOMINDA, UPL, VBL, VEDL, VOLTAS, ZYDUSLIFE"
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

# --- 2. 1H CRT Screener Logic ---
def fetch_and_evaluate(fyers, raw_sym, range_from, range_to, now_ist):
    payload = {
        "symbol": f"NSE:{raw_sym}-EQ",
        "resolution": "60",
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
    if len(df) < 3:
        return "skip", None

    df["Timestamp"] = pd.to_datetime(df["Timestamp"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    df.set_index("Timestamp", inplace=True)

    # Drop the currently forming live candle during market hours
    last_ts = df.index[-1]
    market_close = last_ts.replace(hour=15, minute=30, second=0, microsecond=0)
    candle_close = min(last_ts + timedelta(minutes=60), market_close)
    if now_ist < candle_close:
        df = df.iloc[:-1]

    if len(df) < 2:
        return "skip", None

    c1 = df.iloc[-2]  # Accumulation / Mark Candle
    c2 = df.iloc[-1]  # Manipulation / Sweep Candle

    # Bearish CRT: Sweeps High, closes back inside, Low untouched
    bearish_crt = (
        (c2["High"] > c1["High"]) and
        (c2["Close"] < c1["High"]) and
        (c2["Open"] < c1["High"]) and
        (c2["Low"] > c1["Low"])
    )

    # Bullish CRT: Sweeps Low, closes back inside, High untouched
    bullish_crt = (
        (c2["Low"] < c1["Low"]) and
        (c2["Close"] > c1["Low"]) and
        (c2["Open"] > c1["Low"]) and
        (c2["High"] < c1["High"])
    )

    if bearish_crt or bullish_crt:
        side = "🔴 Bearish CRT" if bearish_crt else "🟢 Bullish CRT"
        return "match", {
            "Ticker": raw_sym,
            "Side": side,
            "Sweep Close": round(float(c2["Close"]), 2),
            "CRT High": round(float(c1["High"]), 2),
            "CRT Low": round(float(c1["Low"]), 2),
            "Sweep Time": df.index[-1].strftime("%d-%b %H:%M")
        }
    return "nomatch", None

if st.button("🔍 Run 1H CRT Screener", use_container_width=True):
    fyers = fyersModel.FyersModel(
        client_id=CLIENT_ID,
        token=st.session_state.access_token,
        is_async=False,
        log_path=""
    )

    ist = pytz.timezone("Asia/Kolkata")
    now_ist = datetime.now(ist)

    # Cache key updates at :15 of every hour (NSE 1H candle close) or once after 3:30 PM
    if now_ist.hour > 15 or (now_ist.hour == 15 and now_ist.minute >= 30):
        slot_key = f"{now_ist.strftime('%Y-%m-%d')}-EOD"
    else:
        shifted = now_ist - timedelta(minutes=15)
        slot_key = shifted.strftime("%Y-%m-%d-%H")

    range_to = now_ist.strftime("%Y-%m-%d")
    range_from = (now_ist - timedelta(days=10)).strftime("%Y-%m-%d")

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
            status, data = fetch_and_evaluate(fyers, sym, range_from, range_to, now_ist)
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
        res_df = pd.DataFrame(results).sort_values(by=["Side", "Ticker"])
        st.success(f"Found {len(res_df)} 1H CRT setups (out of {len(RAW_TICKERS)} scanned)")

        visible_rows = min(len(res_df), 50)
        table_height = (visible_rows + 1) * 35 + 3
        st.dataframe(res_df, use_container_width=True, hide_index=True, height=table_height)
    else:
        st.warning("No stocks matched the 1H CRT criteria.")

    if errors:
        with st.expander(f"⚠️ {len(errors)} symbols skipped/errored"):
            st.write(", ".join(errors[:20]))
