import os
import threading
import telebot
from telebot import types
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

@app.route("/")
def home():
    return "Forex Signal Bot is running!"

def get_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("📊 1m Ազդանշան", "📊 5m Ազդանշան")
    return kb

def analyze_pair(pair_name, symbol, digits, interval="1m"):
    period = "1d" if interval == "1m" else "2d"
    df = yf.download(symbol, period=period, interval=interval, progress=False)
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

    if v_ema9 > v_ema21 and v_macd > v_sig and 45 <= v_rsi <= 68:
        label = "🟢 BUY (ՎԵՐԵՎ)"
    elif v_ema9 < v_ema21 and v_macd < v_sig and 32 <= v_rsi <= 55:
        label = "🔴 SELL (ՆԵՐՔԵՎ)"
    else:
        label = "⚪ NO TRADE (ՍՊԱՍԵԼ)"

    return (
        f"📊 {pair_name} ({interval})\n"
        f"Գին․ {price:.{digits}f}\n"
        f"EMA 9 / 21․ {v_ema9:.{digits}f} / {v_ema21:.{digits}f}\n"
        f"RSI (14)․ {v_rsi:.2f}\n"
        f"MACD / Signal․ {v_macd:.6f} / {v_sig:.6f}\n"
        f"Արդյունք․ {label}"
    )

def send_all_signals(chat_id, interval="1m"):
    results = []
    for pair_name, info in PAIRS.items():
        text = analyze_pair(pair_name, info["symbol"], info["digits"], interval=interval)
        if text:
            results.append(text)
    if results:
        bot.send_message(chat_id, "\n\n──────────────\n\n".join(results), reply_markup=get_keyboard())
    else:
        bot.send_message(chat_id, "Տվյալները հնարավոր չեղավ ստանալ։", reply_markup=get_keyboard())

@bot.message_handler(commands=["start"])
def handle_start(message):
    bot.send_message(
        message.chat.id,
        "✅ Բոտը պատրաստ է (EUR/USD, GBP/USD, USD/JPY)։\nԸնտրիր ներքևի կոճակներից մեկը՝",
        reply_markup=get_keyboard()
    )

@bot.message_handler(commands=["signal"])
def handle_signal(message):
    send_all_signals(message.chat.id, interval="1m")

@bot.message_handler(func=lambda m: m.text == "📊 1m Ազդանշան")
def handle_1m(message):
    send_all_signals(message.chat.id, interval="1m")

@bot.message_handler(func=lambda m: m.text == "📊 5m Ազդանշան")
def handle_5m(message):
    send_all_signals(message.chat.id, interval="5m")

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
