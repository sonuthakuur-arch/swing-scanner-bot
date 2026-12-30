import os
import requests
import pandas as pd
import yfinance as yf
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import pytz

# 1. Telegram सेटिंग्स (GitHub Secrets से)
BOT_TOKEN = os.environ.get("BOT_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

# 2. NSE से Nifty 500 की ताज़ा लिस्ट निकालना
def get_nifty500_symbols():
    url = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        from io import StringIO
        df = pd.read_csv(StringIO(resp.text))
        symbols = [f"{sym.strip()}.NS" for sym in df["Symbol"].dropna().tolist()]
        print(f"Loaded {len(symbols)} stocks from Nifty 500.")
        return symbols
    except Exception as e:
        print(f"Nifty 500 CSV fetch failed ({e}), using backup list.")
        # बैकअप लिस्ट (अगर कभी NSE सर्वर ब्लॉक करे)
        return [
            "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
            "SBIN.NS", "BHARTIARTL.NS", "ITC.NS", "KOTAKBANK.NS", "LT.NS",
            "AXISBANK.NS", "BAJFINANCE.NS", "MARUTI.NS", "TATASTEEL.NS", "SUNPHARMA.NS",
            "M&M.NS", "TITAN.NS", "ULTRACEMCO.NS", "ASIANPAINT.NS", "NTPC.NS",
            "POWERGRID.NS", "ADANIENT.NS", "ADANIPORTS.NS", "WIPRO.NS", "HCLTECH.NS",
            "COALINDIA.NS", "BAJAJFINSV.NS", "JSWSTEEL.NS", "ONGC.NS", "HINDALCO.NS",
            "INDUSINDBK.NS", "GRASIM.NS", "TECHM.NS", "CIPLA.NS", "DRREDDY.NS",
            "APOLLOHOSP.NS", "EICHERMOT.NS", "HEROMOTOCO.NS", "BPCL.NS", "BEL.NS",
            "HAL.NS", "TRENT.NS", "JINDALSTEL.NS", "ADANIPOWER.NS", "MARICO.NS",
            "DLF.NS", "SIEMENS.NS", "PIDILITIND.NS", "CHOLAFIN.NS"
        ]

# 3. लंबे मैसेज को टुकड़ों में बाँटकर Telegram पर भेजना
def send_telegram_chunk(text):
    if not BOT_TOKEN or not CHAT_ID:
        print("BOT_TOKEN या CHAT_ID सेट नहीं है!")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "Markdown"
    }
    try:
        resp = requests.post(url, json=payload, timeout=15)
        if resp.status_code != 200:
            print(f"Telegram API Error: {resp.status_code} {resp.text}")
    except Exception as e:
        print(f"Telegram Error: {e}")

def send_long_telegram(header, items, section_title):
    if not items:
        return
    chunk = f"{header}\n{section_title} ({len(items)} स्टॉक्स)\n\n"
    for item in items:
        if len(chunk) + len(item) + 4 > 3800:
            send_telegram_chunk(chunk)
            chunk = f"{section_title} (जारी...)\n\n"
        chunk += item + "\n\n"
    send_telegram_chunk(chunk)

def calculate_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

# 4. एक स्टॉक को स्कैन करने का फ़ंक्शन
def check_stock(symbol):
    try:
        df = yf.download(symbol, period="1y", interval="1d", progress=False, threads=False)
        if df is None or len(df) < 200:
            return None

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df["EMA20"] = df["Close"].ewm(span=20, adjust=False).mean()
        df["EMA50"] = df["Close"].ewm(span=50, adjust=False).mean()
        df["EMA200"] = df["Close"].ewm(span=200, adjust=False).mean()
        df["RSI"] = calculate_rsi(df["Close"], 14)
        df["Vol_Avg20"] = df["Volume"].rolling(20).mean()

        today = df.iloc[-1]
        prev = df.iloc[-2]

        close = float(today["Close"])
        ema50 = float(today["EMA50"])
        ema200 = float(today["EMA200"])
        rsi = float(today["RSI"])
        prev_rsi = float(prev["RSI"])
        vol = float(today["Volume"])
        vol_avg = float(today["Vol_Avg20"])

        if vol_avg <= 0:
            return None

        vol_ratio = vol / vol_avg
        swing_low = float(df["Low"].iloc[-10:].min())
        sl = round(swing_low, 2)
        risk = close - sl

        if risk <= 0 or (risk / close) > 0.08:
            sl = round(close * 0.96, 2)
            risk = close - sl

        target = round(close + (2 * risk), 2)
        clean_name = symbol.replace(".NS", "")

        # #1. ट्रेंड फॉलोइंग सेटअप
        if (close > ema50 and close > ema200 and ema50 > ema200
                and 45 <= rsi <= 65 and vol_ratio >= 1.2):
            text = (
                f"*{clean_name}* | CMP: ₹{close:.2f}\n"
                f"• SL: ₹{sl:.2f} | Target: ₹{target:.2f}\n"
                f"• RSI: {rsi:.1f} | Vol: {vol_ratio:.1f}x"
            )
            return ("trend", text)

        # #2. बॉटम रिवर्सल सेटअप
        elif (prev_rsi < 40 and rsi > prev_rsi and rsi >= 35
              and close >= float(prev["Close"]) and vol_ratio >= 1.1):
            text = (
                f"*{clean_name}* | CMP: ₹{close:.2f}\n"
                f"• SL: ₹{sl:.2f} | Target: ₹{target:.2f}\n"
                f"• RSI: {rsi:.1f} (↑) | Vol: {vol_ratio:.1f}x"
            )
            return ("reversal", text)

        return None
    except Exception:
        return None

def scan_stocks():
    symbols = get_nifty500_symbols()
    trend_picks = []
    reversal_picks = []

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(check_stock, sym): sym for sym in symbols}
        for future in as_completed(futures):
            res = future.result()
            if res:
                category, text = res
                if category == "trend":
                    trend_picks.append(text)
                else:
                    reversal_picks.append(text)

    ist = pytz.timezone("Asia/Kolkata")
    date_str = datetime.now(ist).strftime("%d %b %Y")
    header = f"📌 *डेली निफ्टी 500 स्विंग स्कैन ({date_str})*"

    if not trend_picks and not reversal_picks:
        send_telegram_chunk(f"{header}\n\nआज किसी स्टॉक में साफ़ स्विंग सेटअप नहीं मिला।")
    else:
        send_long_telegram(header, trend_picks, "🟢 *ट्रेंड फॉलोइंग (50/200 EMA के ऊपर)*")
        send_long_telegram(header, reversal_picks, "🔄 *बॉटम रिवर्सल / बाउंस सेटअप*")
        send_telegram_chunk("⚠️ *नोट:* ट्रेड लेने से पहले चार्ट और न्यूज़ खुद एक बार चेक कर लें।")

    print(f"Scan completed! Trend: {len(trend_picks)}, Reversal: {len(reversal_picks)}")

if __name__ == "__main__":
    scan_stocks()
