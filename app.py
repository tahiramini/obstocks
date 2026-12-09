
import time
from datetime import datetime, timedelta
import pytz
import streamlit as st
import pandas as pd
from fyers_apiv3 import fyersModel

# --- Page Configuration ---

st.set_page_config(
    page_title="1H CRT Sweep Screener",
    layout="wide"
)

st.title("📱 1H CRT Sweep Screener (FYERS)")
st.caption("Supertrend: ATR Period 10 | Multiplier 3 | Timeframe 1H")

st.markdown("""
    <style>
    div.stButton > button, div.stLinkButton > a {
        height: 60px;
        font-size: 20px;
        font-weight: bold;
    }
    </style>
""", unsafe_allow_html=True)

# --- FYERS Credentials ---

CLIENT_ID = st.secrets["FYERS_CLIENT_ID"]
SECRET_KEY = st.secrets["FYERS_SECRET_KEY"]
REDIRECT_URI = st.secrets["REDIRECT_URI"]

# --- Supertrend Settings ---

ATR_PERIOD = 10
ST_MULTIPLIER = 3.0

# --- Stock Watchlist ---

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

# --- 1. Session State ---

if "access_token" not in st.session_state:
    st.session_state.access_token = None

if "scan_cache" not in st.session_state:
    st.session_state.scan_cache = {}

if "last_results" not in st.session_state:
    st.session_state.last_results = None

if "last_errors" not in st.session_state:
    st.session_state.last_errors = []

if "last_scan_time" not in st.session_state:
    st.session_state.last_scan_time = None

# --- 2. Daily FYERS OAuth Login Flow ---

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
            f"Login failed: "
            f"{token_resp.get('message', 'Unknown error')}"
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

# --- 3. API Speed Settings ---

with st.expander("⚙️ API Speed Settings", expanded=False):

    plan = st.radio(
        "FYERS API Plan (affects scan speed)",
        [
            "Standard (45 req/min)",
            "Prime (400 req/min)"
        ],
        index=0
    )

    min_interval = 1.35 if "Standard" in plan else 0.15

    if st.button("🔄 Reset FYERS Login"):

        st.session_state.access_token = None
        st.session_state.scan_cache = {}
        st.session_state.last_results = None
        st.session_state.last_errors = []
        st.session_state.last_scan_time = None

        st.query_params.clear()
        st.rerun()

# --- 4. Supertrend Calculation ---

def calculate_supertrend(df, period=10, multiplier=3.0):

    df = df.copy()

    high = df["High"]
    low = df["Low"]
    close = df["Close"]

    # True Range
    tr = pd.concat(
        [
            high - low,
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs()
        ],
        axis=1
    ).max(axis=1)

    # Wilder's ATR (RMA)
    atr = pd.Series(
        float("nan"),
        index=df.index,
        dtype=float
    )

    supertrend = pd.Series(
        float("nan"),
        index=df.index,
        dtype=float
    )

    direction = pd.Series(
        0,
        index=df.index,
        dtype=int
    )

    if len(df) < period:

        df["ATR"] = atr
        df["Supertrend"] = supertrend
        df["Trend"] = direction

        return df

    # Initial ATR
    atr.iloc[period - 1] = tr.iloc[:period].mean()

    # Wilder's smoothing
    for i in range(period, len(df)):

        atr.iloc[i] = (
            atr.iloc[i - 1] * (period - 1)
            + tr.iloc[i]
        ) / period

    # Basic Supertrend Bands
    hl2 = (high + low) / 2

    upper = hl2 + multiplier * atr
    lower = hl2 - multiplier * atr

    # Initialize Supertrend
    start = period - 1

    direction.iloc[start] = -1
    supertrend.iloc[start] = upper.iloc[start]

    for i in range(start + 1, len(df)):

        # Final Upper Band
        if not (
            upper.iloc[i] < upper.iloc[i - 1]
            or close.iloc[i - 1] > upper.iloc[i - 1]
        ):
            upper.iloc[i] = upper.iloc[i - 1]

        # Final Lower Band
        if not (
            lower.iloc[i] > lower.iloc[i - 1]
            or close.iloc[i - 1] < lower.iloc[i - 1]
        ):
            lower.iloc[i] = lower.iloc[i - 1]

        # Determine Trend Direction
        if direction.iloc[i - 1] == -1:

            direction.iloc[i] = (
                1 if close.iloc[i] > upper.iloc[i]
                else -1
            )

        else:

            direction.iloc[i] = (
                -1 if close.iloc[i] < lower.iloc[i]
                else 1
            )

        # Supertrend Value
        supertrend.iloc[i] = (
            lower.iloc[i]
            if direction.iloc[i] == 1
            else upper.iloc[i]
        )

    df["ATR"] = atr
    df["Supertrend"] = supertrend
    df["Trend"] = direction

    return df

# --- 5. CRT Screener Logic ---

def fetch_and_evaluate(
    fyers,
    raw_sym,
    range_from,
    range_to,
    now_ist
):

    payload = {
        "symbol": f"NSE:{raw_sym}-EQ",
        "resolution": "60",
        "date_format": "1",
        "range_from": range_from,
        "range_to": range_to,
        "cont_flag": "1"
    }

    try:

        resp = fyers.history(data=payload)

        # Automatic backoff if rate-limited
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

        if len(df) < ATR_PERIOD + 1:
            return "skip", None

        # Convert timestamps to IST
        df["Timestamp"] = pd.to_datetime(
            df["Timestamp"],
            unit="s",
            utc=True
        ).dt.tz_convert("Asia/Kolkata")

        df.set_index("Timestamp", inplace=True)

        # Sort and remove duplicate candles
        df = df.sort_index()
        df = df[~df.index.duplicated(keep="last")]

        # Remove currently forming candle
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
            df = df.iloc[:-1]

        if len(df) < ATR_PERIOD + 1:
            return "skip", None

        # Last two completed candles
        c1 = df.iloc[-2]
        c2 = df.iloc[-1]

        # Bearish CRT:
        # Sweeps High, closes back inside, Low untouched
        bearish_crt = (
            (c2["High"] > c1["High"])
            and (c2["Close"] < c1["High"])
            and (c2["Open"] < c1["High"])
            and (c2["Low"] > c1["Low"])
        )

        # Bullish CRT:
        # Sweeps Low, closes back inside, High untouched
        bullish_crt = (
            (c2["Low"] < c1["Low"])
            and (c2["Close"] > c1["Low"])
            and (c2["Open"] > c1["Low"])
            and (c2["High"] < c1["High"])
        )

        # Skip stocks without CRT setups
        if not (bearish_crt or bullish_crt):
            return "nomatch", None

        # Calculate Supertrend only for CRT matches
        df = calculate_supertrend(
            df,
            period=ATR_PERIOD,
            multiplier=ST_MULTIPLIER
        )

        c1 = df.iloc[-2]
        c2 = df.iloc[-1]

        # Check Supertrend availability
        if pd.isna(c2["Supertrend"]) or c2["Trend"] == 0:
            return "skip", None

        # Trend Direction
        is_uptrend = c2["Trend"] == 1

        trend = (
            "🟢 Uptrend"
            if is_uptrend
            else "🔴 Downtrend"
        )

        # CRT Direction
        side = (
            "🔴 Bearish CRT"
            if bearish_crt
            else "🟢 Bullish CRT"
        )

        # Trend Alignment
        trend_aligned = (
            (bullish_crt and is_uptrend)
            or (bearish_crt and not is_uptrend)
        )

        alignment = (
            "✅ Trend Aligned"
            if trend_aligned
            else "⚠️ Counter Trend"
        )

        return "match", {
            "Ticker": raw_sym,
            "Side": side,
            "Trend": trend,
            "Alignment": alignment,
            "Sweep Close": round(float(c2["Close"]), 2),
            "Supertrend": round(float(c2["Supertrend"]), 2),
            "CRT High": round(float(c1["High"]), 2),
            "CRT Low": round(float(c1["Low"]), 2),
            "Sweep Time": df.index[-1].strftime("%d-%b %H:%M")
        }

    except Exception as e:

        return "error", str(e)

# --- 6. Screener Filters ---

col1, col2 = st.columns(2)

with col1:

    trend_filter = st.selectbox(
        "📈 Supertrend Filter (10, 3)",
        [
            "All CRT Setups",
            "Trend Aligned Only",
            "Counter Trend Only",
            "Uptrend Only",
            "Downtrend Only"
        ],
        index=0
    )

with col2:

    crt_filter = st.selectbox(
        "🕯️ CRT Direction",
        [
            "All CRT Signals",
            "Bullish CRT Only",
            "Bearish CRT Only"
        ],
        index=0
    )

# --- 7. Run Screener ---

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

    # Cache key updates at :15 every hour
    # or once after market close at 3:30 PM

    if now_ist.hour > 15 or (
        now_ist.hour == 15
        and now_ist.minute >= 30
    ):

        slot_key = f"{now_ist.strftime('%Y-%m-%d')}-EOD"

    else:

        shifted = now_ist - timedelta(minutes=15)
        slot_key = shifted.strftime("%Y-%m-%d-%H")

    # Fetch 60 calendar days of historical data
    range_to = now_ist.strftime("%Y-%m-%d")

    range_from = (
        now_ist - timedelta(days=60)
    ).strftime("%Y-%m-%d")

    results = []
    errors = []

    progress = st.progress(0)
    status_box = st.empty()

    # Remove old cache entries
    cache_prefix = (
        f"ST{ATR_PERIOD}-{ST_MULTIPLIER}:{slot_key}:"
    )

    st.session_state.scan_cache = {
        key: value
        for key, value in st.session_state.scan_cache.items()
        if key.startswith(cache_prefix)
    }

    for i, sym in enumerate(RAW_TICKERS):

        cache_id = f"{cache_prefix}{sym}"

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
                    status,
                    data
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

    # Store results so filters work without rescanning
    st.session_state.last_results = results
    st.session_state.last_errors = errors

    st.session_state.last_scan_time = (
        now_ist.strftime("%d-%b-%Y %I:%M %p")
    )

# --- 8. Display Results ---

if st.session_state.last_results is not None:

    results = st.session_state.last_results
    errors = st.session_state.last_errors

    st.caption(
        f"Last scan: {st.session_state.last_scan_time} IST"
    )

    if results:

        res_df = pd.DataFrame(results)

        # Summary Metrics
        total_setups = len(res_df)

        bullish_count = (
            res_df["Side"] == "🟢 Bullish CRT"
        ).sum()

        bearish_count = (
            res_df["Side"] == "🔴 Bearish CRT"
        ).sum()

        aligned_count = (
            res_df["Alignment"] == "✅ Trend Aligned"
        ).sum()

        counter_count = (
            res_df["Alignment"] == "⚠️ Counter Trend"
        ).sum()

        m1, m2, m3, m4, m5 = st.columns(5)

        m1.metric("Total Setups", total_setups)
        m2.metric("🟢 Bullish CRT", int(bullish_count))
        m3.metric("🔴 Bearish CRT", int(bearish_count))
        m4.metric("Trend Aligned", int(aligned_count))
        m5.metric("Counter Trend", int(counter_count))

        # Apply Supertrend Filter
        if trend_filter == "Trend Aligned Only":

            res_df = res_df[
                res_df["Alignment"] == "✅ Trend Aligned"
            ]

        elif trend_filter == "Counter Trend Only":

            res_df = res_df[
                res_df["Alignment"] == "⚠️ Counter Trend"
            ]

        elif trend_filter == "Uptrend Only":

            res_df = res_df[
                res_df["Trend"] == "🟢 Uptrend"
            ]

        elif trend_filter == "Downtrend Only":

            res_df = res_df[
                res_df["Trend"] == "🔴 Downtrend"
            ]

        # Apply CRT Direction Filter
        if crt_filter == "Bullish CRT Only":

            res_df = res_df[
                res_df["Side"] == "🟢 Bullish CRT"
            ]

        elif crt_filter == "Bearish CRT Only":

            res_df = res_df[
                res_df["Side"] == "🔴 Bearish CRT"
            ]

        # Sort results
        res_df = res_df.sort_values(
            by=["Alignment", "Side", "Ticker"]
        ).reset_index(drop=True)

        if not res_df.empty:

            st.success(
                f"Showing {len(res_df)} of {total_setups} "
                f"CRT setups "
                f"(out of {len(RAW_TICKERS)} watchlist stocks)"
            )

            visible_rows = min(len(res_df), 50)
            table_height = (visible_rows + 1) * 35 + 3

            st.dataframe(
                res_df,
                use_container_width=True,
                hide_index=True,
                height=table_height,
                column_config={
                    "Sweep Close": st.column_config.NumberColumn(
                        format="%.2f"
                    ),
                    "Supertrend": st.column_config.NumberColumn(
                        format="%.2f"
                    ),
                    "CRT High": st.column_config.NumberColumn(
                        format="%.2f"
                    ),
                    "CRT Low": st.column_config.NumberColumn(
                        format="%.2f"
                    )
                }
            )

            # Download Results
            csv = res_df.to_csv(index=False).encode("utf-8-sig")

            st.download_button(
                label="📥 Download Results CSV",
                data=csv,
                file_name="1H_CRT_Supertrend_Results.csv",
                mime="text/csv",
                use_container_width=True
            )

        else:

            st.warning(
                "No CRT setups match the selected filters."
            )

    else:

        st.warning(
            "No stocks matched the 1H CRT criteria."
        )

    if errors:

        with st.expander(
            f"⚠️ {len(errors)} symbols errored"
        ):

            st.write(", ".join(errors[:20]))

# --- Footer ---

st.divider()

st.caption(
    "1H CRT Sweep Screener | "
    "Supertrend (10, 3) | "
    "Completed Candles Only | "
    "Powered by FYERS API"
)
