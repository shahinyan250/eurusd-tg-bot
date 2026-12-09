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
    return "Strict Forex Signal Bot is running!"

def get_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🇪🇺🇺🇸 EUR/USD", "🇬🇧🇺🇸 GBP/USD", "🇺🇸🇯🇵 USD/JPY")
    kb.row("🇦🇺🇺🇸 AUD/USD", "🇺🇸🇨🇦 USD/CAD", "🇪🇺🇯🇵 EUR/JPY")
    kb.row("🔍 Որտեղ կա մուտք (Ստուգել 6-ը)")
    return kb

def fetch_indicators(symbol, interval="1m"):
    try:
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

def strict_decision(r1, r5):
    if not r1 or not r5:
        return "NO_TRADE", "⛔ ՉԲԱՑԵԼ (Տվյալը թերի է)"

    up_5m = r5["ema9"] > r5["ema21"]
    down_5m = r5["ema9"] < r5["ema21"]

    up_1m = r1["price"] > r1["ema9"] and r1["ema9"] > r1["ema21"] and r1["macd"] > r1["sig"]
    down_1m = r1["price"] < r1["ema9"] and r1["ema9"] < r1["ema21"] and r1["macd"] < r1["sig"]

    if up_5m and up_1m and 52 <= r1["rsi"] <= 66:
        return "BUY", "🟢 ԱՐԺԵ ԲԱՑԵԼ՝ BUY (ՎԵՐԵՎ • 1 րոպե)"
    if down_5m and down_1m and 34 <= r1["rsi"] <= 48:
        return "SELL", "🔴 ԱՐԺԵ ԲԱՑԵԼ՝ SELL (ՆԵՐՔԵՎ • 1 րոպե)"

    if r1["rsi"] >= 66:
        reason = "RSI-ը բարձր է (գերգնված)"
    elif r1["rsi"] <= 34:
        reason = "RSI-ը ցածր է (գերվաճառված)"
    elif (up_1m and down_5m) or (down_1m and up_5m):
        reason = "1m-ն ու 5m-ը հակասում են իրար"
    else:
        reason = "ինդիկատորները դեռ չեն համընկնում"
    return "NO_TRADE", f"⛔ ՉԲԱՑԵԼ (ՍՊԱՍԵԼ) — {reason}"

@bot.message_handler(commands=["start"])
def handle_start(message):
    bot.send_message(
        message.chat.id,
        "✅ Խիստ 1m ֆիլտրով բոտը պատրաստ է։ Ընտրիր զույգը կամ ստուգիր բոլորը՝",
        reply_markup=get_keyboard()
    )

@bot.message_handler(func=lambda m: m.text in BTN_MAP)
def handle_single_pair(message):
    pair_name = BTN_MAP[message.text]
    info = PAIRS[pair_name]
    r1 = fetch_indicators(info["symbol"], interval="1m")
    r5 = fetch_indicators(info["symbol"], interval="5m")
    signal_type, verdict = strict_decision(r1, r5)

    if not r1:
        bot.send_message(message.chat.id, "Տվյալները հնարավոր չեղավ ստանալ։", reply_markup=get_keyboard())
        return

    t5 = "⬆️ Վերև" if (r5 and r5["ema9"] > r5["ema21"]) else "⬇️ Ներքև"
    t1 = "⬆️ Վերև" if r1["ema9"] > r1["ema21"] else "⬇️ Ներքև"
    digits = info["digits"]

    msg = (
        f"{info['btn']} | 🕒 {r1['time']}\n"
        f"Գին․ {r1['price']:.{digits}f}\n"
        f"• 1m թրենդ․ {t1} | RSI․ {r1['rsi']:.1f}\n"
        f"• 5m թրենդ․ {t5}\n\n"
        f"Վճիռ․ {verdict}"
    )
    bot.send_message(message.chat.id, msg, reply_markup=get_keyboard())

@bot.message_handler(commands=["signal"])
@bot.message_handler(func=lambda m: m.text == "🔍 Որտեղ կա մուտք (Ստուգել 6-ը)")
def handle_scan_all(message):
    bot.send_message(message.chat.id, "⏳ Ստուգում եմ բոլոր 6 զույգերը խիստ ֆիլտրով...")
    found = []
    for pair_name, info in PAIRS.items():
        r1 = fetch_indicators(info["symbol"], interval="1m")
        r5 = fetch_indicators(info["symbol"], interval="5m")
        signal_type, verdict = strict_decision(r1, r5)
        if signal_type in ("BUY", "SELL"):
            digits = info["digits"]
            found.append(
                f"{info['btn']} | 🕒 {r1['time']}\n"
                f"Գին․ {r1['price']:.{digits}f} | RSI․ {r1['rsi']:.1f}\n"
                f"{verdict}"
            )
    if found:
        bot.send_message(message.chat.id, "\n\n──────────────\n\n".join(found), reply_markup=get_keyboard())
    else:
        bot.send_message(
            message.chat.id,
            "⛔ Այս պահին ոչ մի զույգի վրա խիստ մուտք չկա․ ավելի լավ է սպասել։",
            reply_markup=get_keyboard()
        )

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
