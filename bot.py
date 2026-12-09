import os
import re
import threading
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
import telebot
from telebot import types
from tradingview_ta import TA_Handler, Interval
from flask import Flask

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

PAIRS = {
    "EUR/USD": {"btn": "🇪🇺🇺🇸 EUR/USD", "symbol": "EURUSD", "digits": 5},
    "GBP/USD": {"btn": "🇬🇧🇺🇸 GBP/USD", "symbol": "GBPUSD", "digits": 5},
    "USD/JPY": {"btn": "🇺🇸🇯🇵 USD/JPY", "symbol": "USDJPY", "digits": 3},
    "AUD/USD": {"btn": "🇦🇺🇺🇸 AUD/USD", "symbol": "AUDUSD", "digits": 5},
    "USD/CAD": {"btn": "🇺🇸🇨🇦 USD/CAD", "symbol": "USDCAD", "digits": 5},
    "EUR/JPY": {"btn": "🇪🇺🇯🇵 EUR/JPY", "symbol": "EURJPY", "digits": 3},
}
BTN_MAP = {info["btn"]: pair for pair, info in PAIRS.items()}

IV_MAP = {
    "1m": Interval.INTERVAL_1_MINUTE,
    "5m": Interval.INTERVAL_5_MINUTES,
    "15m": Interval.INTERVAL_15_MINUTES,
}

@app.route("/")
def home():
    return "PRO TradingView + AI Forex Bot is running!"

def get_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🇪🇺🇺🇸 EUR/USD", "🇬🇧🇺🇸 GBP/USD", "🇺🇸🇯🇵 USD/JPY")
    kb.row("🇦🇺🇺🇸 AUD/USD", "🇺🇸🇨🇦 USD/CAD", "🇪🇺🇯🇵 EUR/JPY")
    kb.row("🔍 Ստուգել M1 (6 զույգ)", "🔍 Ստուգել M5 (6 զույգ)")
    return kb

def fetch_indicators(symbol, interval="1m"):
    try:
        handler = TA_Handler(
            symbol=symbol,
            screener="forex",
            exchange="FX_IDC",
            interval=IV_MAP[interval],
        )
        analysis = handler.get_analysis()
        ind = analysis.indicators

        price = ind.get("close")
        ema10 = ind.get("EMA10")
        ema20 = ind.get("EMA20")
        rsi = ind.get("RSI")
        macd = ind.get("MACD.macd")
        sig = ind.get("MACD.signal")

        if None in (price, ema10, ema20, rsi, macd, sig):
            return None

        time_str = datetime.now(ZoneInfo("Asia/Yerevan")).strftime("%H:%M:%S")
        return {
            "price": float(price),
            "ema10": float(ema10),
            "ema20": float(ema20),
            "rsi": float(rsi),
            "macd": float(macd),
            "sig": float(sig),
            "tv_rec": analysis.summary.get("RECOMMENDATION", "NEUTRAL"),
            "time": time_str,
        }
    except Exception:
        return None

def strict_decision(r_main, r_higher, tf_name):
    if not r_main or not r_higher:
        return "NO_TRADE", "⛔ ՉԲԱՑԵԼ (Տվյալը թերի է)"

    up_high = r_higher["ema10"] > r_higher["ema20"]
    down_high = r_higher["ema10"] < r_higher["ema20"]

    up_main = r_main["price"] > r_main["ema10"] and r_main["ema10"] > r_main["ema20"] and r_main["macd"] > r_main["sig"]
    down_main = r_main["price"] < r_main["ema10"] and r_main["ema10"] < r_main["ema20"] and r_main["macd"] < r_main["sig"]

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

def ask_gemini_ai(pair_name, r1, r5, v1, v5, external_signal=None):
    if not GEMINI_API_KEY:
        return "⚠️ AI-ն միացված չէ (GEMINI_API_KEY չկա Render-ում)։"

    ext_text = f"\nԱրտաքին ալիքի ազդանշանը․ {external_signal}" if external_signal else ""
    prompt = (
        f"Դու խիստ և զգույշ ֆորեքս թրեյդեր վերլուծաբան ես։ Պատասխանիր հայերեն՝ առավելագույնը 3 կարճ տողով։\n"
        f"Զույգ․ {pair_name}\n"
        f"M1 (TradingView)․ Գին={r1['price']}, EMA10={r1['ema10']:.5f}, EMA20={r1['ema20']:.5f}, RSI={r1['rsi']:.1f}, MACD={r1['macd']:.6f}, Signal={r1['sig']:.6f}, TV={r1['tv_rec']}, Վճիռ={v1}\n"
        f"M5 (TradingView)․ EMA10={r5['ema10']:.5f}, EMA20={r5['ema20']:.5f}, RSI={r5['rsi']:.1f}, TV={r5['tv_rec']}, Վճիռ={v5}"
        f"{ext_text}\n"
        f"Ասա՝ արդյոք խորհուրդ ես տալիս հենց հիմա մտնել գործարքի մեջ (BUY/SELL/ՍՊԱՍԵԼ), ինչու, և նշիր գլխավոր ռիսկը։"
    )
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
        resp = requests.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=25,
        )
        data = resp.json()
        if "candidates" in data:
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        err = data.get("error", {}).get("message", str(data))
        return f"⚠️ AI սխալ ({resp.status_code})․ {err[:120]}"
    except Exception as e:
        return f"⚠️ AI սխալ․ {str(e)[:120]}"

def parse_external_signal(text):
    clean = re.sub(r"[^A-Z0-9]", "", text.upper())
    found_pair = None
    for pair in PAIRS:
        if pair.replace("/", "") in clean:
            found_pair = pair
            break

    up_words = ["BUY", "CALL", "UP", "LONG", "ՎԵՐԵՎ", "⬆️", "📈", "🟢"]
    down_words = ["SELL", "PUT", "DOWN", "SHORT", "ՆԵՐՔԵՎ", "⬇️", "📉", "🔴"]

    upper_text = text.upper()
    direction = None
    if any(w in upper_text for w in up_words):
        direction = "BUY"
    elif any(w in upper_text for w in down_words):
        direction = "SELL"

    tf = "5m" if any(k in upper_text for k in ["5M", "M5", "5 MIN", "5 ՐՈՊԵ"]) else "1m"
    return found_pair, direction, tf

@bot.message_handler(commands=["start"])
def handle_start(message):
    bot.send_message(
        message.chat.id,
        "✅ 3-ը 1-ում PRO բոտը պատրաստ է (TradingView + Ալիքների համեմատություն + Gemini AI)։\n\n"
        "• Սեղմիր զույգի վրա՝ ստանալու M1/M5 + AI վերլուծություն\n"
        "• Կամ ուղղակի Forward արա ուրիշ ալիքի ազդանշանը այստեղ՝ համեմատելու համար։",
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
    ai_text = ask_gemini_ai(pair_name, r1, r5, v1, v5)
    digits = info["digits"]

    msg = (
        f"{info['btn']} | 🕒 {r1['time']}\n"
        f"Գին․ {r1['price']:.{digits}f}\n\n"
        f"⚡ M1 (1 րոպե) | RSI․ {r1['rsi']:.1f} | TV․ {r1['tv_rec']}\n{v1}\n\n"
        f"📈 M5 (5 րոպե) | RSI․ {r5['rsi']:.1f} | TV․ {r5['tv_rec']}\n{v5}\n\n"
        f"🤖 AI վերլուծություն․\n{ai_text}"
    )
    bot.send_message(message.chat.id, msg, reply_markup=get_keyboard())

def scan_all(chat_id, tf="1m"):
    bot.send_message(chat_id, f"⏳ Ստուգում եմ 6 զույգերը ({tf.upper()}) TradingView-ով...")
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
                f"Գին․ {r_main['price']:.{digits}f} | RSI․ {r_main['rsi']:.1f} | TV․ {r_main['tv_rec']}\n"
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

@bot.message_handler(func=lambda m: True)
def handle_forwarded_signal(message):
    if not message.text:
        return
    pair_name, direction, tf = parse_external_signal(message.text)
    if not pair_name:
        bot.send_message(
            message.chat.id,
            "📩 Ալիքի ազդանշանը ստուգելու համար Forward արա հաղորդագրությունը, որի մեջ նշված է զույգը (օրինակ՝ EUR/USD BUY 1m)։",
            reply_markup=get_keyboard()
        )
        return

    info = PAIRS[pair_name]
    r1 = fetch_indicators(info["symbol"], interval="1m")
    r5 = fetch_indicators(info["symbol"], interval="5m")
    r15 = fetch_indicators(info["symbol"], interval="15m")

    if not r1 or not r5:
        bot.send_message(message.chat.id, "Տվյալները հնարավոր չեղավ ստանալ։", reply_markup=get_keyboard())
        return

    s1, v1 = strict_decision(r1, r5, "M1 • 1 րոպե")
    s5, v5 = strict_decision(r5, r15, "M5 • 5 րոպե")

    our_signal = s1 if tf == "1m" else s5
    if direction and our_signal == direction:
        match_text = "✅ ՀԱՄԸՆԿՆՈՒՄ Է մեր խիստ ֆիլտրի հետ"
    elif direction and our_signal == "NO_TRADE":
        match_text = "⚠️ ԶԳՈՒՅՇ․ մեր ֆիլտրը հիմա մուտք չի հաստատում"
    elif direction:
        match_text = "❌ ՀԱԿԱՍՈՒՄ Է․ մեր ֆիլտրը հակառակ ուղղություն է տեսնում"
    else:
        match_text = "ℹ️ Ուղղությունը հստակ չէր ազդանշանում"

    ext_summary = f"{pair_name} {direction or '?'} ({tf})"
    ai_text = ask_gemini_ai(pair_name, r1, r5, v1, v5, external_signal=ext_summary)

    msg = (
        f"🔎 ԱԼԻՔԻ ԱԶԴԱՆՇԱՆԻ ՍՏՈՒԳՈՒՄ\n"
        f"Արտաքին ազդանշան․ {ext_summary}\n"
        f"Համեմատություն․ {match_text}\n\n"
        f"⚡ Մեր M1․ {v1}\n"
        f"📈 Մեր M5․ {v5}\n\n"
        f"🤖 AI վերլուծություն․\n{ai_text}"
    )
    bot.send_message(message.chat.id, msg, reply_markup=get_keyboard())

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
