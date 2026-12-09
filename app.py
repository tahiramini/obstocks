
import time
from datetime import datetime, timedelta
import pytz
import streamlit as st
import pandas as pd
from fyers_apiv3 import fyersModel
from ta.trend import EMAIndicator, ADXIndicator

st.set_page_config(
    page_title="1H CRT Sweep Screener",
    layout="wide"
)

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
        "ITC, NATIONALUM, PFC, NTPC, TATAPOWER, PETRONET, KARURVYSYA, FEDERALBNK, NYKAA, AMBUJACEM, "
        "ETERNAL, BIOCON, HINDPETRO, INDUSTOWER, ANGELONE, COALINDIA, PATANJALI, DABUR, LICI, JUBLFOOD, "
        "CONCOR, ABCAPITAL, RBLBANK, BEL, OIL, BHEL, VBL, DELHIVERY, ICICILIFE, JSWENERGY, "
        "KOTAKBANK, KPITTECH, HINDZINC, UPL, SBICARD, PGEL, HDFCLIFE, LICHSGFIN, KALYANKJIL, CAMS, "
        "DLF, CGPOWER, PREMIERENE, HDFCBANK, FORTIS, SHRIRAMFIN, INDHOTEL, GODREJCP, HINDALCO, INDIANB, "
        "INDUSINDBK, MARICO, TECHM, AUBANK, KFINTECH, NAM-INDIA, SONACOMS, BAJFINANCE, MAXHEALTH, HAVELLS, "
        "JINDALSTEL, SBIN, BDL, COCHINSHIP, TATACONSUM, PNBHOUSING, LODHA, VOLTAS, ZYDUSLIFE, ADANIGREEN, "
        "POLICYBZR, INFY, MOTILALOFS, ASTRAL, 360ONE, NAUKRI, NESTLEIND, ADANIENSOL, RELIANCE, JSWSTEEL, "
        "MFSL, CDSL, UNOMINDA, DRREDDY, AXISBANK, UNITDSPR, CIPLA"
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

        st.error(
            f"Login failed: {token_resp.get('message', 'Unknown error')}"
        )


if not st.session_state.access_token:

    session = fyersModel.SessionModel(
        client_id=CLIENT_ID,
        secret_key=SECRET_KEY,
        redirect_uri=REDIRECT_URI,
        response_type="code",
        state="screener"
    )

    login_url = session.generate_authcode()

    st.link_button(
        "🔑 Login with FYERS (Once Daily)",
        login_url,
        use_container_width=True
    )

    st.stop()


# --- API Speed Settings ---

with st.expander("⚙️ API Speed Settings", expanded=False):

    plan = st.radio(
        "FYERS API Plan (affects scan speed)",
        [
            "Standard (45 req/min — Safe)",
            "Prime (400 req/min — Fast)"
        ],
        index=0
    )

    min_interval = 1.35 if "Standard" in plan else 0.15


# --- 2. 1H CRT Screener Logic ---

def fetch_and_evaluate(
    fyers, raw_sym, range_from, range_to, now_ist
):

    payload = {
        "symbol": f"NSE:{raw_sym}-EQ",
        "resolution": "60",
        "date_format": "1",
        "range_from": range_from,
        "range_to": range_to,
        "cont_flag": "1"
    }

    resp = fyers.history(data=payload)

    # Automatic backoff retry if rate-limited

    if resp.get("code") == -429:

        time.sleep(15)
        resp = fyers.history(data=payload)

    if resp.get("s") != "ok" or not resp.get("candles"):

        return "error", resp.get("message", "No data")

    df = pd.DataFrame(
        resp["candles"],
        columns=[
            "Timestamp",
            "Open",
            "High",
            "Low",
            "Close",
            "Volume"
        ]
    )

    if len(df) < 3:
        return "skip", None

    df["Timestamp"] = pd.to_datetime(
        df["Timestamp"],
        unit="s",
        utc=True
    ).dt.tz_convert("Asia/Kolkata")

    df.set_index("Timestamp", inplace=True)

    df.sort_index(inplace=True)

    df = df[~df.index.duplicated(keep="last")]


    # Drop the currently forming live candle

    last_ts = df.index[-1]

    market_close = last_ts.replace(
        hour=15,
        minute=30,
        second=0,
        microsecond=0
    )

    candle_close = min(
        last_ts + timedelta(minutes=60),
        market_close
    )

    if now_ist < candle_close:

        df = df.iloc[:-1].copy()

    if len(df) < 2:
        return "skip", None


    # --- Original CRT Conditions ---

    c1 = df.iloc[-2]  # Accumulation / Mark Candle

    c2 = df.iloc[-1]  # Manipulation / Sweep Candle


    # Bearish CRT:
    # Sweeps High, closes back inside, Low untouched

    bearish_crt = (
        (c2["High"] > c1["High"]) and
        (c2["Close"] < c1["High"]) and
        (c2["Open"] < c1["High"]) and
        (c2["Low"] > c1["Low"])
    )


    # Bullish CRT:
    # Sweeps Low, closes back inside, High untouched

    bullish_crt = (
        (c2["Low"] < c1["Low"]) and
        (c2["Close"] > c1["Low"]) and
        (c2["Open"] > c1["Low"]) and
        (c2["High"] < c1["High"])
    )


    # SPEED OPTIMIZATION:
    # Skip stocks that do not match CRT.
    # No indicator calculations for non-CRT stocks.

    if not (bearish_crt or bullish_crt):

        return "nomatch", None


    # Minimum history for EMA 50

    if len(df) < 50:

        return "error", "Insufficient indicator history"


    # ==========================================
    # FILTER 1: EMA 20 / EMA 50
    # ==========================================

    ema20 = EMAIndicator(
        close=df["Close"],
        window=20
    ).ema_indicator().iloc[-1]

    ema50 = EMAIndicator(
        close=df["Close"],
        window=50
    ).ema_indicator().iloc[-1]


    # EMA Trend Direction

    bullish_ema = ema20 > ema50

    bearish_ema = ema20 < ema50


    # Skip if CRT and EMA directions do not match

    if bullish_crt and not bullish_ema:

        return "nomatch", None

    if bearish_crt and not bearish_ema:

        return "nomatch", None


    # ==========================================
    # FILTER 2: +DI / -DI (14)
    # ==========================================

    di_indicator = ADXIndicator(
        high=df["High"],
        low=df["Low"],
        close=df["Close"],
        window=14
    )

    plus_di = di_indicator.adx_pos().iloc[-1]

    minus_di = di_indicator.adx_neg().iloc[-1]


    # Directional Confirmation

    bullish_di = plus_di > minus_di

    bearish_di = minus_di > plus_di


    # ==========================================
    # FINAL CRT + EMA + DI CONDITIONS
    # ==========================================

    bullish_setup = (
        bullish_crt and
        bullish_ema and
        bullish_di
    )

    bearish_setup = (
        bearish_crt and
        bearish_ema and
        bearish_di
    )


    # ==========================================
    # SCREENER OUTPUT
    # ==========================================

    if bearish_setup or bullish_setup:

        side = (
            "🔴 Bearish CRT"
            if bearish_setup
            else "🟢 Bullish CRT"
        )

        trend = (
            "🔴 Bearish"
            if bearish_setup
            else "🟢 Bullish"
        )

        return "match", {

            "Ticker": raw_sym,

            "Side": side,

            "Trend": trend,

            "EMA 20": round(float(ema20), 2),

            "EMA 50": round(float(ema50), 2),

            "+DI": round(float(plus_di), 2),

            "-DI": round(float(minus_di), 2),

            "Sweep Close": round(float(c2["Close"]), 2),

            "CRT High": round(float(c1["High"]), 2),

            "CRT Low": round(float(c1["Low"]), 2),

            "Sweep Time": df.index[-1].strftime(
                "%d-%b %H:%M"
            )
        }

    return "nomatch", None


# --- 3. Run Screener ---

if st.button(
    "🔍 Run 1H CRT Screener",
    use_container_width=True
):

    fyers = fyersModel.FyersModel(
        client_id=CLIENT_ID,
        token=st.session_state.access_token,
        is_async=False,
        log_path=""
    )

    ist = pytz.timezone("Asia/Kolkata")

    now_ist = datetime.now(ist)


    # Cache key updates at :15 of every hour
    # or once after 3:30 PM

    if now_ist.hour > 15 or (
        now_ist.hour == 15 and now_ist.minute >= 30
    ):

        slot_key = f"{now_ist.strftime('%Y-%m-%d')}-EOD"

    else:

        shifted = now_ist - timedelta(minutes=15)

        slot_key = shifted.strftime("%Y-%m-%d-%H")


    # Historical data for EMA 50 and DI 14

    range_to = now_ist.strftime("%Y-%m-%d")

    range_from = (
        now_ist - timedelta(days=30)
    ).strftime("%Y-%m-%d")


    results = []

    errors = []

    progress = st.progress(0)

    status_box = st.empty()


    # Scan all stocks

    for i, sym in enumerate(RAW_TICKERS):

        cache_id = f"EMA_DI_v1:{slot_key}:{sym}"

        if cache_id in st.session_state.scan_cache:

            status, data = st.session_state.scan_cache[cache_id]

        else:

            t0 = time.time()

            status, data = fetch_and_evaluate(
                fyers,
                sym,
                range_from,
                range_to,
                now_ist
            )

            if status != "error":

                st.session_state.scan_cache[cache_id] = (
                    status, data
                )

            elapsed = time.time() - t0

            if elapsed < min_interval:

                time.sleep(min_interval - elapsed)


        if status == "match":

            results.append(data)

        elif status == "error":

            errors.append(f"{sym}: {data}")


        progress.progress(
            (i + 1) / len(RAW_TICKERS)
        )

        status_box.caption(
            f"Scanned: {i + 1}/{len(RAW_TICKERS)} | "
            f"Matches: {len(results)} | "
            f"Errors: {len(errors)}"
        )


    # --- 4. Display Results ---

    if results:

        res_df = pd.DataFrame(results).sort_values(
            by=["Side", "Ticker"]
        )

        st.success(
            f"Found {len(res_df)} 1H CRT setups "
            f"(out of {len(RAW_TICKERS)} scanned)"
        )

        visible_rows = min(len(res_df), 50)

        table_height = (visible_rows + 1) * 35 + 3

        st.dataframe(
            res_df,
            use_container_width=True,
            hide_index=True,
            height=table_height
        )

    else:

        st.warning(
            "No stocks matched the 1H CRT + EMA + DI criteria."
        )


    if errors:

        with st.expander(
            f"⚠️ {len(errors)} symbols skipped/errored"
        ):

            st.write(", ".join(errors[:20]))
