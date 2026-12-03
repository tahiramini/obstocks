import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np

st.set_page_config(page_title="ORB vs Daily ATR Screener", layout="centered")
st.title("📱 15m ORB vs Daily ATR(14) Screener")

# Default NSE Watchlist (use .NS for NSE, .BO for BSE, or plain tickers for US)
default_tickers = (
    "RELIANCE.NS, TCS.NS, HDFCBANK.NS, ICICIBANK.NS, INFY.NS, "
    "SBIN.NS, BHARTIARTL.NS, ITC.NS, LT.NS, AXISBANK.NS, "
    "KOTAKBANK.NS, TATAMOTORS.NS, SUNPHARMA.NS, MARUTI.NS, TITAN.NS"
)

tickers_input = st.text_area("Watchlist (comma-separated)", default_tickers, height=100)
multiplier = st.number_input("Daily ATR(14) Multiplier", min_value=0.1, max_value=5.0, value=2.0, step=0.1)

def calc_atr(df, period=14):
    high_low = df['High'] - df['Low']
    high_close = np.abs(df['High'] - df['Close'].shift(1))
    low_close = np.abs(df['Low'] - df['Close'].shift(1))
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    # Wilder's smoothing (standard ATR)
    return tr.ewm(alpha=1/period, adjust=False).mean()

def flatten_cols(df):
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df

if st.button("🔍 Run Screener", use_container_width=True):
    tickers = [t.strip().upper() for t in tickers_input.split(",") if t.strip()]
    results = []
    progress = st.progress(0)

    for i, ticker in enumerate(tickers):
        try:
            # 1. Fetch 15m data for today's Opening Range
            df_15m = flatten_cols(yf.download(ticker, period="5d", interval="15m", progress=False))
            if df_15m.empty:
                continue

            latest_date = df_15m.index[-1].date()
            today_bars = df_15m[df_15m.index.date == latest_date]
            or_high = float(today_bars['High'].iloc[0])
            or_low = float(today_bars['Low'].iloc[0])
            or_range = abs(or_high - or_low)
            ltp = float(today_bars['Close'].iloc[-1])

            # 2. Fetch Daily data (3mo) for accurate Daily ATR(14, 0)
            df_1d = flatten_cols(yf.download(ticker, period="3mo", interval="1d", progress=False))
            if df_1d.empty or len(df_1d) < 15:
                continue

            daily_atr = float(calc_atr(df_1d, 14).iloc[-1])
            threshold = daily_atr * multiplier

            if or_range < threshold:
                results.append({
                    "Ticker": ticker.replace(".NS", ""),
                    "LTP": round(ltp, 2),
                    "15m OR Range": round(or_range, 2),
                    "Daily ATR(14)": round(daily_atr, 2),
                    "Limit (2×ATR)": round(threshold, 2),
                    "OR % of Limit": f"{round((or_range / threshold) * 100, 1)}%"
                })
        except Exception:
            pass
        progress.progress((i + 1) / len(tickers))

    if results:
        st.success(f"Found {len(results)} matching stocks")
        st.dataframe(pd.DataFrame(results), use_container_width=True, hide_index=True)
    else:
        st.warning("No stocks matched the criteria.")
