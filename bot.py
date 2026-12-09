import os
import time
import threading
import telebot
import yfinance as yf
import pandas as pd
from flask import Flask

BOT_TOKEN = os.environ.get("BOT_TOKEN")
bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

PAIRS = {
    "EUR/USD": {"symbol": "EURUSD=X", "digits": 5},
    "GBP/USD": {"symbol": "GBPUSD=X", "digits": 5},
    "USD/JPY": {"symbol": "USDJPY=X", "digits": 3},
}

subscribers = set()
last_alerts = {pair: {"candle_time": None, "decision": None} for pair in PAIRS}

@app.route("/")
def home():
    return "Forex Signal Bot (EUR/USD, GBP/USD, USD/JPY) is running!"

def analyze_pair(pair_name, symbol, digits):
    df = yf.download(symbol, period="2d", interval="5m", progress=False)
    if df.empty or len(df) < 30:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    close = df["Close"]
    ema9 = close.ewm(span=9, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean().replace(0, 1e-10)
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal_line = macd.ewm(span=9, adjust=False).mean()

    price = float(close.iloc[-1])
    v_ema9 = float(ema9.iloc[-1])
    v_ema21 = float(ema21.iloc[-1])
    v_rsi = float(rsi.iloc[-1])
    v_macd = float(macd.iloc[-1])
    v_sig = float(signal_line.iloc[-1])
    candle_time = str(df.index[-1])

    if v_ema9 > v_ema21 and v_macd > v_sig and 45 <= v_rsi <= 68:
        decision = "BUY"
        label = "🟢 BUY (ՎԵՐԵՎ)"
    elif v_ema9 < v_ema21 and v_macd < v_sig and 32 <= v_rsi <= 55:
        decision = "SELL"
        label = "🔴 SELL (ՆԵՐՔԵՎ)"
    else:
        decision = "NO TRADE"
        label = "⚪ NO TRADE (ՍՊԱՍԵԼ)"

    text = (
        f"📊 {pair_name} (5m)\n"
        f"Գին․ {price:.{digits}f}\n"
        f"EMA 9 / 21․ {v_ema9:.{digits}f} / {v_ema21:.{digits}f}\n"
        f"RSI (14)․ {v_rsi:.2f}\n"
        f"MACD / Signal․ {v_macd:.6f} / {v_sig:.6f}\n"
        f"Արդյունք․ {label}"
    )
    return decision, candle_time, text

@bot.message_handler(commands=["start"])
def handle_start(message):
    subscribers.add(message.chat.id)
    bot.reply_to(
        message,
        "✅ Բոտը միացված է (EUR/USD, GBP/USD, USD/JPY — 5m)։\n"
        "• Բոլորը ստուգելու համար գրիր՝ /signal\n"
        "• Ավտոմատ ազդանշանները կանգնեցնելու համար՝ /stop"
    )

@bot.message_handler(commands=["stop"])
def handle_stop(message):
    subscribers.discard(message.chat.id)
    bot.reply_to(message, "⏹ Ավտոմատ ազդանշանները կանգնեցված են։")

@bot.message_handler(commands=["signal"])
def handle_signal(message):
    results = []
    for pair_name, info in PAIRS.items():
        res = analyze_pair(pair_name, info["symbol"], info["digits"])
        if res:
            _, _, text = res
            results.append(text)
    if results:
        bot.reply_to(message, "\n\n──────────────\n\n".join(results))
    else:
        bot.reply_to(message, "Տվյալները հնարավոր չեղավ ստանալ։")

def auto_signal_loop():
    while True:
        try:
            if subscribers:
                for pair_name, info in PAIRS.items():
                    res = analyze_pair(pair_name, info["symbol"], info["digits"])
                    if res:
                        decision, candle_time, text = res
                        prev = last_alerts[pair_name]
                        if decision in ("BUY", "SELL") and (
                            prev["candle_time"] != candle_time or prev["decision"] != decision
                        ):
                            last_alerts[pair_name] = {"candle_time": candle_time, "decision": decision}
                            for chat_id in list(subscribers):
                                try:
                                    bot.send_message(chat_id, f"🚨 ԱՎՏՈՄԱՏ ԱԶԴԱՆՇԱՆ\n\n{text}")
                                except Exception:
                                    pass
        except Exception:
            pass
        time.sleep(60)

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    threading.Thread(target=auto_signal_loop, daemon=True).start()
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
