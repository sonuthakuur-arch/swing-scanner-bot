import os
import requests
import pandas as pd
import yfinance as yf
from datetime import datetime
import pytz

# -----------------------------------
# 1. Telegram सेटिंग्स (GitHub Secrets से)
# -----------------------------------
BOT_TOKEN = os.environ.get("BOT_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")

# -----------------------------------
# 2. स्कैन करने के लिए स्टॉक्स की लिस्ट (Nifty के प्रमुख लिक्विड स्टॉक्स)
# -----------------------------------
STOCKS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "SBIN.NS", "BHARTIARTL.NS", "ITC.NS", "KOTAKBANK.NS", "LT.NS",
    "AXISBANK.NS", "BAJFINANCE.NS", "MARUTI.NS", "TATASTEEL.NS", "SUNPHARMA.NS",
    "M&M.NS", "TITAN.NS", "ULTRACEMCO.NS", "ASIANPAINT.NS", "NTPC.NS",
    "POWERGRID.NS", "ADANIENT.NS", "ADANIPORTS.NS", "WIPRO.NS", "HCLTECH.NS",
    "COALINDIA.NS", "BAJAJFINSV.NS", "JSWSTEEL.NS", "ONGC.NS", "HINDALCO.NS",
    "TATAMOTORS.NS", "INDUSINDBK.NS", "GRASIM.NS", "TECHM.NS", "CIPLA.NS",
    "DRREDDY.NS", "APOLLOHOSP.NS", "EICHERMOT.NS", "HEROMOTOCO.NS", "BPCL.NS",
    "BEL.NS", "HAL.NS", "TRENT.NS", "JINDALSTEL.NS", "ADANIPOWER.NS",
    "MARICO.NS", "DLF.NS", "SIEMENS.NS", "PIDILITIND.NS", "CHOLAFIN.NS"
]

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_ID:
        print("BOT_TOKEN या CHAT_ID सेट नहीं है!")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "Markdown"
    }
    try:
        requests.post(url, json=payload, timeout=15)
    except Exception as e:
        print(f"Telegram Error: {e}")

def calculate_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

def scan_stocks():
    trend_picks = []
    reversal_picks = []

    for symbol in STOCKS:
        try:
            df = yf.download(symbol, period="1y", interval="1d", progress=False)
            if df is None or len(df) < 200:
                continue

            # MultiIndex कॉलम होने पर सीधा करें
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
            ema20 = float(today["EMA20"])
            ema50 = float(today["EMA50"])
            ema200 = float(today["EMA200"])
            rsi = float(today["RSI"])
            prev_rsi = float(prev["RSI"])
            vol = float(today["Volume"])
            vol_avg = float(today["Vol_Avg20"])

            if vol_avg <= 0:
                continue

            vol_ratio = vol / vol_avg
            swing_low = float(df["Low"].iloc[-10:].min())
            sl = round(swing_low, 2)
            risk = close - sl

            # अगर रिस्क बहुत ज़्यादा (8% से ऊपर) या नेगेटिव हो तो स्किप करें
            if risk <= 0 or (risk / close) > 0.08:
                sl = round(close * 0.96, 2)  # डिफ़ॉल्ट 4% SL
                risk = close - sl

            target = round(close + (2 * risk), 2)  # 1:2 रिस्क-रिवॉर्ड
            clean_name = symbol.replace(".NS", "")

            # 1. ट्रेंड फॉलोइंग सेटअप (50/200 EMA के ऊपर + RSI 45-65 + वॉल्यूम)
            if (close > ema50 and close > ema200 and ema50 > ema200
                    and 45 <= rsi <= 65 and vol_ratio >= 1.2):
                trend_picks.append(
                    f"*{clean_name}* | CMP: ₹{close:.2f}\n"
                    f"• SL: ₹{sl:.2f} | Target: ₹{target:.2f}\n"
                    f"• RSI: {rsi:.1f} | Vol: {vol_ratio:.1f}x"
                )

            # 2. बॉटम रिवर्सल सेटअप (RSI नीचे से मुड़ रहा हो + 20 EMA के पास या ऊपर)
            elif (prev_rsi < 40 and rsi > prev_rsi and rsi >= 35
                  and close >= prev["Close"] and vol_ratio >= 1.1):
                reversal_picks.append(
                    f"*{clean_name}* | CMP: ₹{close:.2f}\n"
                    f"• SL: ₹{sl:.2f} | Target: ₹{target:.2f}\n"
                    f"• RSI: {rsi:.1f} (↑) | Vol: {vol_ratio:.1f}x"
                )

        except Exception as e:
            print(f"Error scanning {symbol}: {e}")

    ist = pytz.timezone("Asia/Kolkata")
    date_str = datetime.now(ist).strftime("%d %b %Y")

    msg = f"📌 *डेली स्विंग ट्रेडिंग स्कैन ({date_str})*\n\n"

    if trend_picks:
        msg += "🟢 *ट्रेंड फॉलोइंग (50/200 EMA के ऊपर)*\n"
        msg += "\n\n".join(trend_picks[:5]) + "\n\n"

    if reversal_picks:
        msg += "🔄 *बॉटम रिवर्सल / बाउंस सेटअप*\n"
        msg += "\n\n".join(reversal_picks[:5]) + "\n\n"

    if not trend_picks and not reversal_picks:
        msg += "आज किसी स्टॉक में साफ़ स्विंग सेटअप नहीं मिला।"

    msg += "\n⚠️ *नोट:* ट्रेड लेने से पहले चार्ट और न्यूज़ खुद एक बार चेक कर लें।"
    send_telegram(msg)
    print("Scan completed & message sent!")

if __name__ == "__main__":
    scan_stocks()
