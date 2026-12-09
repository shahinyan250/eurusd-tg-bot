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
    "EUR/USD": {"btn": "🇪🇺🇺🇸 EUR/USD", "symbol": "EURUSD=X", "digits": 5},
    "GBP/USD": {"btn": "🇬🇧🇺🇸 GBP/USD", "symbol": "GBPUSD=X", "digits": 5},
    "USD/JPY": {"btn": "🇺🇸🇯🇵 USD/JPY", "symbol": "USDJPY=X", "digits": 3},
    "AUD/USD": {"btn": "🇦🇺🇺🇸 AUD/USD", "symbol": "AUDUSD=X", "digits": 5},
    "USD/CAD": {"btn": "🇺🇸🇨🇦 USD/CAD", "symbol": "USDCAD=X", "digits": 5},
    "EUR/JPY": {"btn": "🇪🇺🇯🇵 EUR/JPY", "symbol": "EURJPY=X", "digits": 3},
}
BTN_MAP = {info["btn"]: pair for pair, info in PAIRS.items()}

@app.route("/")
def home():
    return "Strict Forex Signal Bot (M1 + M5) is running!"

def get_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🇪🇺🇺🇸 EUR/USD", "🇬🇧🇺🇸 GBP/USD", "🇺🇸🇯🇵 USD/JPY")
    kb.row("🇦🇺🇺🇸 AUD/USD", "🇺🇸🇨🇦 USD/CAD", "🇪🇺🇯🇵 EUR/JPY")
    kb.row("🔍 Ստուգել M1 (6 զույգ)", "🔍 Ստուգել M5 (6 զույգ)")
    return kb

def fetch_indicators(symbol, interval="1m"):
    try:
        period_map = {"1m": "1d", "5m": "2d", "15m": "5d"}
        df = yf.download(symbol, period=period_map[interval], interval=interval, progress=False)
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

        try:
            ts = df.index[-1]
            if ts.tzinfo is None:
                ts = ts.tz_localize("UTC")
            time_str = ts.tz_convert("Asia/Yerevan").strftime("%H:%M")
        except Exception:
            time_str = "--:--"

        return {
            "price": float(close.iloc[-1]),
            "ema9": float(ema9.iloc[-1]),
            "ema21": float(ema21.iloc[-1]),
            "rsi": float(rsi.iloc[-1]),
            "macd": float(macd.iloc[-1]),
            "sig": float(signal_line.iloc[-1]),
            "time": time_str,
        }
    except Exception:
        return None

def strict_decision(r_main, r_higher, tf_name):
    if not r_main or not r_higher:
        return "NO_TRADE", "⛔ ՉԲԱՑԵԼ (Տվյալը թերի է)"

    up_high = r_higher["ema9"] > r_higher["ema21"]
    down_high = r_higher["ema9"] < r_higher["ema21"]

    up_main = r_main["price"] > r_main["ema9"] and r_main["ema9"] > r_main["ema21"] and r_main["macd"] > r_main["sig"]
    down_main = r_main["price"] < r_main["ema9"] and r_main["ema9"] < r_main["ema21"] and r_main["macd"] < r_main["sig"]

    if up_high and up_main and 52 <= r_main["rsi"] <= 66:
        return "BUY", f"🟢 ԱՐԺԵ ԲԱՑԵԼ՝ BUY ({tf_name})"
    if down_high and down_main and 34 <= r_main["rsi"] <= 48:
        return "SELL", f"🔴 ԱՐԺԵ ԲԱՑԵԼ՝ SELL ({tf_name})"

    if r_main["rsi"] >= 66:
        reason = "RSI-ը բարձր է (գերգնված)"
    elif r_main["rsi"] <= 34:
        reason = "RSI-ը ցածր է (գերվաճառված)"
    elif (up_main and down_high) or (down_main and up_high):
        reason = "փոքր և մեծ թրենդները հակասում են"
    else:
        reason = "ինդիկատորները դեռ չեն համընկնում"
    return "NO_TRADE", f"⛔ ՉԲԱՑԵԼ — {reason}"

@bot.message_handler(commands=["start"])
def handle_start(message):
    bot.send_message(
        message.chat.id,
        "✅ Խիստ M1 + M5 բոտը պատրաստ է։ Ընտրիր զույգը կամ ստուգիր բոլորը՝",
        reply_markup=get_keyboard()
    )

@bot.message_handler(func=lambda m: m.text in BTN_MAP)
def handle_single_pair(message):
    pair_name = BTN_MAP[message.text]
    info = PAIRS[pair_name]
    r1 = fetch_indicators(info["symbol"], interval="1m")
    r5 = fetch_indicators(info["symbol"], interval="5m")
    r15 = fetch_indicators(info["symbol"], interval="15m")

    if not r1 or not r5:
        bot.send_message(message.chat.id, "Տվյալները հնարավոր չեղավ ստանալ։", reply_markup=get_keyboard())
        return

    _, v1 = strict_decision(r1, r5, "M1 • 1 րոպե")
    _, v5 = strict_decision(r5, r15, "M5 • 5 րոպե")
    digits = info["digits"]

    msg = (
        f"{info['btn']} | 🕒 {r1['time']}\n"
        f"Գին․ {r1['price']:.{digits}f}\n\n"
        f"⚡ M1 (1 րոպե) | RSI․ {r1['rsi']:.1f}\n{v1}\n\n"
        f"📈 M5 (5 րոպե) | RSI․ {r5['rsi']:.1f}\n{v5}"
    )
    bot.send_message(message.chat.id, msg, reply_markup=get_keyboard())

def scan_all(chat_id, tf="1m"):
    bot.send_message(chat_id, f"⏳ Ստուգում եմ 6 զույգերը ({tf.upper()}) խիստ ֆիլտրով...")
    higher_tf = "5m" if tf == "1m" else "15m"
    label_tf = "M1 • 1 րոպե" if tf == "1m" else "M5 • 5 րոպե"
    found = []

    for pair_name, info in PAIRS.items():
        r_main = fetch_indicators(info["symbol"], interval=tf)
        r_high = fetch_indicators(info["symbol"], interval=higher_tf)
        signal_type, verdict = strict_decision(r_main, r_high, label_tf)
        if signal_type in ("BUY", "SELL"):
            digits = info["digits"]
            found.append(
                f"{info['btn']} | 🕒 {r_main['time']}\n"
                f"Գին․ {r_main['price']:.{digits}f} | RSI․ {r_main['rsi']:.1f}\n"
                f"{verdict}"
            )

    if found:
        bot.send_message(chat_id, "\n\n──────────────\n\n".join(found), reply_markup=get_keyboard())
    else:
        bot.send_message(
            chat_id,
            f"⛔ Այս պահին {tf.upper()}-ով ոչ մի զույգի վրա խիստ մուտք չկա․ ավելի լավ է սպասել։",
            reply_markup=get_keyboard()
        )

@bot.message_handler(commands=["signal"])
@bot.message_handler(func=lambda m: m.text == "🔍 Ստուգել M1 (6 զույգ)")
def handle_scan_m1(message):
    scan_all(message.chat.id, tf="1m")

@bot.message_handler(func=lambda m: m.text == "🔍 Ստուգել M5 (6 զույգ)")
def handle_scan_m5(message):
    scan_all(message.chat.id, tf="5m")

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
