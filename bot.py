import os
import re
import threading
import requests
import telebot
from telebot import types
import yfinance as yf
import pandas as pd
from flask import Flask

BOT_TOKEN = os.environ.get("BOT_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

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
    return "PRO AI + Channel Compare Forex Bot is running!"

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
        reason = "RSI-ը ցած
