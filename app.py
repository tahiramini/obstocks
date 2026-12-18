"""Private, single-session NSE equity monitor. Run with streamlit run app.py"""
import io
import math
import re
import struct
import wave
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
BAR = 300
GRACE = 8

def clock(t):
    return datetime.fromtimestamp(t, IST)

def next_check(now):
    day = now.replace(hour=9, minute=20, second=GRACE, microsecond=0)
    while day.weekday() >= 5 or now >= day.replace(hour=15, minute=30):
        day += timedelta(days=1)
    if now < day:
        return day
    return day + timedelta(seconds=BAR * (1 + (now-day).total_seconds()//BAR))

def trends(rows, cutoff):
    """FYERS timestamps mark opens. Use only regular-session completed candles."""
    candles = {}
    for ts, _, hi, lo, close, *_ in rows:
        ts = int(ts)
        d = clock(ts)
        if ts+BAR <= cutoff and 555 <= d.hour*60+d.minute < 930 and ts % BAR == 0:
            h,l,c = map(float, (hi,lo,close))
            if not 0 < l <= c <= h or not math.isfinite(h):
                raise ValueError("Invalid candle")
            candles[ts] = h,l,c
    total = 0
    prev = None
    result = []
    for i,ts in enumerate(sorted(candles)):
        h,l,c = candles[ts]
        tr = h-l if prev is None else max(h-l,abs(h-prev),abs(l-prev))
        if i < 10:
            total += tr
            atr = total/10
        else:
            atr = (9*atr+tr)/10
        if i >= 9:
            u,b = (h+l)/2+2.5*atr, (h+l)/2-2.5*atr
            if i == 9:
                upper,lower,bull = u,b,False
            else:
                upper = u if u < upper or prev > upper else upper
                lower = b if b > lower or prev < lower else lower
                bull = c >= lower if bull else c > upper
            result.append((ts+BAR,c,lower if bull else upper,bull))
        prev = c
    return result

def advance(bars, seen):
    events = [cur for old,cur in zip(bars,bars[1:])
              if cur[0] > seen and old[3] != cur[3]]
    return max(seen,bars[-1][0]),events

def tone():
    buf = io.BytesIO()
    with wave.open(buf,'wb') as w:
        w.setparams((1,2,16000,0,'NONE','NONE'))
        w.writeframes(b''.join(struct.pack('<h',int(11000*math.sin(2*math.pi*880*i/16000))
                       if i%6400 < 4300 else 0) for i in range(19200)))
    return buf.getvalue()

def history(client, symbol, now):
    data = client.history(data=dict(symbol='NSE:'+symbol+'-EQ', resolution='5',
        date_format='1',range_from=str(now.date()-timedelta(days=20)),
        range_to=str(now.date()),cont_flag='1'))
    if data.get('s') != 'ok':
        raise ValueError('History unavailable')
    return trends(data['candles'], int(now.timestamp())-GRACE)

def notify(token, chat, message):
    import requests
    if not token or not chat:
        return 'Telegram not configured'
    try:
        res = requests.post('https://api.telegram.org/bot'+token+'/sendMessage',
                            json={'chat_id':chat,'text':message},timeout=6)
        if res.ok and res.json().get('ok'):
            return 'Telegram sent'
    except (requests.RequestException, ValueError):
        pass
    return 'Telegram delivery unconfirmed. No automatic resend.'

def main():
    import streamlit as st
    from fyers_apiv3 import fyersModel
    st.set_page_config(page_title='Supertrend alerts',page_icon='🔔')
    st.title('Supertrend alerts')
    st.caption('NSE equities  ·  5 min  ·  ATR 10  ·  Factor 2.5  ·  IST  ·  Alerts only')
    s = st.session_state
    s.setdefault('symbol','')
    s.setdefault('log',[])
    def secret(k):
        try:
            return str(st.secrets.get(k,'')).strip()
        except FileNotFoundError:
            return ''
    bot,chat = secret('TELEGRAM_BOT_TOKEN'),secret('TELEGRAM_CHAT_ID')
    appid = secret('FYERS_CLIENT_ID')
    key = secret('FYERS_SECRET_KEY')
    redirect = secret('REDIRECT_URI')
    if not all((appid,key,redirect)) or not redirect.startswith(('https://','http://localhost')):
        st.error('Set FYERS_CLIENT_ID, FYERS_SECRET_KEY and REDIRECT_URI in Streamlit Secrets.')
        return
    if not s.get('access_token'):
        session = fyersModel.SessionModel(client_id=appid,secret_key=key,
            redirect_uri=redirect,response_type="code",grant_type="authorization_code",
            state="screener")
        code = st.query_params.get("auth_code")
        if code:
            st.query_params.clear()
            try:
                session.set_token(code)
                response = session.generate_token()
                if response.get('s') == 'ok' and response.get('access_token'):
                    s.access_token = response['access_token']
            except Exception:
                pass
            if not s.get('access_token'):
                st.error('FYERS login failed. Try a fresh login or check the redirect URL and credentials.')
                session = fyersModel.SessionModel(client_id=appid,secret_key=key,
                    redirect_uri=redirect,response_type="code",state="screener")
        if not s.get('access_token'):
            st.link_button('Login with FYERS',session.generate_authcode(),type='primary')
            st.caption('After login use the tab that opens with the stock input.')
            return
    token = s.access_token
    with st.sidebar:
        st.subheader('Alerts')
        if st.button('Log out of monitor'):
            s.clear()
            st.query_params.clear()
            st.rerun()
        if st.button('Test sound'):
            st.audio(tone(),format='audio/wav',autoplay=True)
        if bot and chat:
            if st.button('Send Telegram test'):
                st.info(notify(bot,chat,'Supertrend monitor • Test message only'))
        else:
            st.warning('Telegram off. Add the bot token and chat ID to secrets.')
    if not s.symbol:
        with st.form('watch'):
            name = st.text_input('Stock symbol',placeholder='RELIANCE').strip().upper()
            if st.form_submit_button('Start tracking',type='primary'):
                name = name.removeprefix('NSE:').removesuffix('-EQ')
                if not re.fullmatch(r'[A-Z0-9&-]{1,30}',name):
                    st.error('Enter an NSE equity symbol.')
                    return
                now = datetime.now(IST)
                s.update(symbol=name,seen=int(now.timestamp())//BAR*BAR,
                         due=now,log=[],latest=None,error='')
                st.rerun()
        return
    st.subheader(s.symbol)
    if st.button('Stop tracking'):
        s.symbol = ''
        st.rerun()
    now = datetime.now(IST)
    ring = False
    if now >= s.due:
        s.due = next_check(now)
        s.error = ''
        try:
            client = fyersModel.FyersModel(client_id=appid,token=token,is_async=False,log_path='')
            bars = history(client,s.symbol,now)
            if len(bars)<2:
                raise ValueError('Insufficient history')
        except Exception:
            s.error = 'Data check failed. Check the symbol, token and connection. No fresh signal available.'
        else:
            s.latest = bars[-1]
            s.seen,events = advance(bars,s.seen)
            target = (int(now.timestamp())-GRACE)//BAR*BAR
            if now.weekday()<5 and 560 <= now.hour*60+now.minute <= 930 and bars[-1][0]<target:
                s.error = 'Latest closed candle unavailable. Data may be delayed or the market closed.'
            for ts,c,level,bull in events:
                side = 'Bearish → Bullish • EXIT SHORT' if bull else 'Bullish → Bearish • EXIT LONG'
                delay = 'Delayed • ' if target > ts else ''
                msg = (f'{delay}{s.symbol} • {side}\n{clock(ts):%d %b %Y %H:%M} IST'
                       f' • 5m close ₹{c:.2f} • Supertrend (10, 2.5) ₹{level:.2f}')
                s.log.insert(0,(msg,notify(bot,chat,msg)))
                ring = True
    if s.error:
        st.warning(s.error)
    if s.latest:
        ts,c,level,bull = s.latest
        a,b,d = st.columns(3)
        a.metric('Last close',f'₹{c:.2f}')
        b.metric('Supertrend',f'₹{level:.2f}')
        d.metric('Direction','🟢 Bullish' if bull else '🔴 Bearish')
        st.caption(f'Last candle closed {clock(ts):%d %b %Y %H:%M} IST')
    st.caption(f'Next check {s.due:%a %d %b %H:%M:%S} IST • Keep this tab active.')
    if ring:
        st.audio(tone(),format='audio/wav',autoplay=True)
    st.subheader('Reversal history')
    if not s.log:
        st.caption('No reversals recorded since tracking started.')
    for message,status in s.log[:20]:
        st.info(message)
        st.caption(status)
    # A single deadline timer, realigned after every check, including on late wakeups.
    wait = max(1, math.ceil((s.due-datetime.now(IST)).total_seconds()))
    @st.fragment(run_every=wait)
    def wake():
        if datetime.now(IST) >= s.due:
            st.rerun()
    wake()

if __name__ == '__main__':
    main()
