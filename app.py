
import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np

st.set_page_config(page_title="15m ORB vs ATR Screener", layout="centered")
st.title("📱 15m ORB vs 15m ATR(14) Screener")

default_tickers = (
    "360ONE.NS, ABB.NS, ABCAPITAL.NS, ADANIENSOL.NS, ADANIENT.NS, "
    "ADANIGREEN.NS, ADANIPORTS.NS, ADANIPOWER.NS, ALKEM.NS, AMBER.NS, "
    "AMBUJACEM.NS, ANANDRATHI.NS, ANGELONE.NS, APLAPOLLO.NS, APOLLOHOSP.NS, "
    "ASHOKLEY.NS, ASIANPAINT.NS, ASTRAL.NS, ATHERENERG.NS, AUBANK.NS, "
    "AUROPHARMA.NS, AXISBANK.NS, BAJAJ-AUTO.NS, BAJAJFINSV.NS, BAJAJHLDNG.NS, "
    "BAJFINANCE.NS, BANDHANBNK.NS, BANKBARODA.NS, BANKINDIA.NS, BDL.NS, "
    "BEL.NS, BHARATFORG.NS, BHARTIARTL.NS, BHEL.NS, BIOCON.NS, "
    "BLUESTARCO.NS, BOSCHLTD.NS, BPCL.NS, BRITANNIA.NS, BSE.NS, "
    "CAMS.NS, CANBK.NS, CDSL.NS, CGPOWER.NS, CHOLAFIN.NS, "
    "CIPLA.NS, COALINDIA.NS, COCHINSHIP.NS, COFORGE.NS, COLPAL.NS, "
    "CONCOR.NS, CROMPTON.NS, CUMMINSIND.NS, DABUR.NS, DELHIVERY.NS, "
    "DIVISLAB.NS, DIXON.NS, DLF.NS, DMART.NS, DRREDDY.NS, "
    "EICHERMOT.NS, ENRIN.NS, ETERNAL.NS, FEDERALBNK.NS, FORCEMOT.NS, "
    "FORTIS.NS, GAIL.NS, GLENMARK.NS, GMRAIRPORT.NS, GODFRYPHLP.NS, "
    "GODREJCP.NS, GODREJPROP.NS, GRASIM.NS, GVT&D.NS, HAL.NS, "
    "HAVELLS.NS, HCLTECH.NS, HDFCAMC.NS, HDFCBANK.NS, HDFCLIFE.NS, "
    "HEROMOTOCO.NS, HINDALCO.NS, HINDPETRO.NS, HINDUNILVR.NS, HINDZINC.NS, "
    "HYUNDAI.NS, ICICIBANK.NS, ICICIGI.NS, ICICIPRULI.NS, IDEA.NS, "
    "IDFCFIRSTB.NS, IEX.NS, INDHOTEL.NS, INDIANB.NS, INDIGO.NS, "
    "INDUSINDBK.NS, INDUSTOWER.NS, INFY.NS, INOXWIND.NS, IOC.NS, "
    "IREDA.NS, IRFC.NS, ITC.NS, JINDALSTEL.NS, JIOFIN.NS, "
    "JSWENERGY.NS, JSWSTEEL.NS, JUBLFOOD.NS, KALYANKJIL.NS, KAYNES.NS, "
    "KEI.NS, KFINTECH.NS, KOTAKBANK.NS, KPITTECH.NS, LAURUSLABS.NS, "
    "LICHSGFIN.NS, LICI.NS, LODHA.NS, LT.NS, LTF.NS, "
    "LTM.NS, LUPIN.NS, M&M.NS, MAHABANK.NS, MANAPPURAM.NS, "
    "MARICO.NS, MARUTI.NS, MAXHEALTH.NS, MAZDOCK.NS, MCX.NS, "
    "MFSL.NS, MGL.NS, MOTHERSON.NS, MOTILALOFS.NS, MPHASIS.NS, "
    "MRF.NS, MUTHOOTFIN.NS, NAM-INDIA.NS, NATIONALUM.NS, NAUKRI.NS, "
    "NBCC.NS, NCC.NS, NESTLEIND.NS, NHPC.NS, NMDC.NS, "
    "NTPC.NS, NYKAA.NS, OBEROIRLTY.NS, OFSS.NS, OIL.NS, "
    "ONGC.NS, PAGEIND.NS, PATANJALI.NS, PAYTM.NS, PEL.NS, "
    "PERSISTENT.NS, PETRONET.NS, PFC.NS, PGEL.NS, PHOENIXLTD.NS, "
    "PIDILITIND.NS, PIIND.NS, PNB.NS, PNBHOUSING.NS, POLICYBZR.NS, "
    "POLYCAB.NS, POONAWALLA.NS, POWERGRID.NS, POWERINDIA.NS, PREMIERENE.NS, "
    "PRESTIGE.NS, RBLBANK.NS, RECLTD.NS, RELIANCE.NS, RVNL.NS, "
    "SAGILITY.NS, SAIL.NS, SAMMAANCAP.NS, SBICARD.NS, SBILIFE.NS, "
    "SBIN.NS, SHREECEM.NS, SHRIRAMFIN.NS, SIEMENS.NS, SJVN.NS, "
    "SOLARINDS.NS, SONACOMS.NS, SRF.NS, SUNPHARMA.NS, SUPREMEIND.NS, "
    "SUZLON.NS, SYNGENE.NS, TATACHEM.NS, TATACONSUM.NS, TATAELXSI.NS, "
    "TATAMOTORS.NS, TATAPOWER.NS, TATASTEEL.NS, TATATECH.NS, TCS.NS, "
    "TECHM.NS, TIINDIA.NS, TITAN.NS, TITAGARH.NS, TORNTPHARM.NS, "
    "TORNTPOWER.NS, TRENT.NS, TVSMOTOR.NS, ULTRACEMCO.NS, UNIONBANK.NS, "
    "UNITDSPR.NS, UNOMINDA.NS, UPL.NS, VBL.NS, VEDL.NS, "
    "VMM.NS, VOLTAS.NS, WIPRO.NS, YESBANK.NS, ZYDUSLIFE.NS"
)

tickers_input = st.text_area("Watchlist (comma-separated)", default_tickers, height=120)
multiplier = st.number_input("15m ATR(14) Multiplier", min_value=0.1, max_value=5.0, value=2.0, step=0.1)

def calc_atr(df, period=14):
    high_low = df['High'] - df['Low']
    high_close = np.abs(df['High'] - df['Close'].shift(1))
    low_close = np.abs(df['Low'] - df['Close'].shift(1))
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    # Wilder's smoothing (standard ATR)
    return tr.ewm(alpha=1/period, adjust=False).mean()

if st.button("🔍 Run Screener", use_container_width=True):
    tickers = [t.strip().upper() for t in tickers_input.split(",") if t.strip()]
    results = []

    with st.spinner(f"Fetching 15m data for {len(tickers)} stocks..."):
        data = yf.download(
            tickers,
            period="5d",
            interval="15m",
            group_by="ticker",
            threads=True,
            progress=False
        )

    for ticker in tickers:
        try:
            # Handle single vs multi-ticker DataFrame structure
            if len(tickers) == 1:
                df_15m = data.copy()
                if isinstance(df_15m.columns, pd.MultiIndex):
                    df_15m.columns = df_15m.columns.get_level_values(-1)
            else:
                if ticker not in data.columns.get_level_values(0):
                    continue
                df_15m = data[ticker].copy()

            df_15m = df_15m.dropna(subset=['High', 'Low', 'Close'])
            if df_15m.empty or len(df_15m) < 15:
                continue

            # Latest trading day's first 15m candle (Opening Range)
            latest_date = df_15m.index[-1].date()
            today_bars = df_15m[df_15m.index.date == latest_date]
            or_high = float(today_bars['High'].iloc[0])
            or_low = float(today_bars['Low'].iloc[0])
            or_range = abs(or_high - or_low)
            ltp = float(today_bars['Close'].iloc[-1])

            # 15-minute ATR(14, 0)
            atr_15m = float(calc_atr(df_15m, 14).iloc[-1])
            threshold = atr_15m * multiplier

            if or_range < threshold:
                pct_of_limit = round((or_range / threshold) * 100, 1)
                results.append({
                    "Ticker": ticker.replace(".NS", ""),
                    "LTP": round(ltp, 2),
                    "15m OR Range": round(or_range, 2),
                    "15m ATR(14)": round(atr_15m, 2),
                    "Limit (2×ATR)": round(threshold, 2),
                    "OR % of Limit": pct_of_limit
                })
        except Exception:
            pass

    if results:
        res_df = pd.DataFrame(results).sort_values(by="OR % of Limit", ascending=True)
        res_df["OR % of Limit"] = res_df["OR % of Limit"].astype(str) + "%"
        st.success(f"Found {len(res_df)} matching stocks")
        st.dataframe(res_df, use_container_width=True, hide_index=True)
    else:
        st.warning("No stocks matched the criteria.")
