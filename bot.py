import os
import asyncio
import json
import time
from datetime import datetime
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from openai import AsyncOpenAI

BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

PAIR = "EUR/USD OTC"
TIMEFRAME = "30s"
MIN_PAYOUT = 82
MIN_AI_CONFIDENCE = 75

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
ai_client = AsyncOpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

# Այստեղ ֆոնում կպահվեն կենդանի տվյալները (հաջորդ քայլերում կմիացնենք իրական հոսքը)
market_state = {
    "live_price": 0.0,
    "payout": 92,
    "candles_30s": [],
    "other_bots_signal": "NEUTRAL",  # "CALL", "PUT" կամ "NEUTRAL"
    "other_bots_ts": 0.0,
}


def signal_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⚡ ՍՏԱՆԱԼ ԱԶԴԱՆՇԱՆ (EUR/USD OTC • 30s)",
                    callback_data="instant_signal_30s",
                )
            ]
        ]
    )


def get_technical_30s(candles: list[dict], live_price: float) -> str:
    """30s մոմերի վրա տեխնիկական ստուգում (CALL / PUT / NEUTRAL)."""
    if len(candles) < 3 or live_price <= 0:
        return "NEUTRAL"

    c1 = candles[-3]["close"]
    c2 = candles[-2]["close"]
    c3 = candles[-1]["close"]

    if c1 > c2 > c3 and live_price <= c3:
        return "CALL"
    if c1 < c2 < c3 and live_price >= c3:
        return "PUT"
    return "NEUTRAL"


async def check_ai_30s(
    tech_sig: str,
    other_sig: str,
    live_price: float,
    candles: list[dict],
) -> tuple[str, int]:
    """AI ֆիլտր՝ արագ պատասխանով (առավելագույնը 1.5 վրկ)."""
    if not ai_client:
        return tech_sig, 80

    prompt = (
        f"Pair: {PAIR} | Timeframe: {TIMEFRAME} | Price: {live_price}\n"
        f"Tech: {tech_sig} | Other Bots: {other_sig}\n"
        f"Recent 30s candles: {json.dumps(candles[-5:])}\n"
        f"Return ONLY JSON: {{\"verdict\":\"CALL|PUT|SKIP\",\"confidence\":0-100}}"
    )
    try:
        resp = await asyncio.wait_for(
            ai_client.responses.create(
                model="gpt-4o-mini",
                input=prompt,
            ),
            timeout=1.5,
        )
        raw = resp.output_text.strip().strip("`").replace("json", "", 1).strip()
        data = json.loads(raw)
        return data.get("verdict", "SKIP").upper(), int(data.get("confidence", 0))
    except Exception:
        return "SKIP", 0


async def decide_30s_verdict() -> tuple[str, str]:
    """Միասնական որոշում՝ միայն ԱՌՆԵԼ, ՎԱՃԱՌԵԼ կամ ՉԲԱՑԵԼ."""
    payout = market_state["payout"]
    price = market_state["live_price"]
    candles = market_state["candles_30s"]

    if payout < MIN_PAYOUT:
        return "⛔ ՉԲԱՑԵԼ", f"Payout-ը ցածր է ({payout}%)"

    if price <= 0 or len(candles) < 3:
        return "⛔ ՉԲԱՑԵԼ", "30s գրաֆիկի տվյալները դեռ միացված չեն"

    tech_sig = get_technical_30s(candles, price)
    is_fresh_other = (time.time() - market_state["other_bots_ts"]) <= 60
    other_sig = market_state["other_bots_signal"] if is_fresh_other else "NEUTRAL"

    # Եթե ոչ ինդիկատորները, ոչ մյուս բոտերը մուտք չեն տալիս -> ՉԲԱՑԵԼ
    if tech_sig == "NEUTRAL" and other_sig == "NEUTRAL":
        return "⛔ ՉԲԱՑԵԼ", "Հստակ 30s մուտքի կետ չկա"

    # Եթե հակասում են իրար -> միանգամից ՉԲԱՑԵԼ
    if tech_sig != "NEUTRAL" and other_sig != "NEUTRAL" and tech_sig != other_sig:
        return "⛔ ՉԲԱՑԵԼ", "Ազդանշանները հակասում են իրար"

    candidate = tech_sig if tech_sig != "NEUTRAL" else other_sig
    ai_verdict, confidence = await check_ai_30s(tech_sig, other_sig, price, candles)

    if ai_verdict == candidate and confidence >= MIN_AI_CONFIDENCE:
        if candidate == "CALL":
            return "🟢 ԱՌՆԵԼ", f"30s | Վստահություն՝ {confidence}%"
        if candidate == "PUT":
            return "🔴 ՎԱՃԱՌԵԼ", f"30s | Վստահություն՝ {confidence}%"

    return "⛔ ՉԲԱՑԵԼ", "Ֆիլտրը չհաստատեց մուտքը"


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        f"🎯 **{PAIR} — {TIMEFRAME} Բոտ**\n"
        f"Սեղմեք կոճակը՝ ակնթարթային որոշում ստանալու համար։",
        reply_markup=signal_keyboard(),
        parse_mode="Markdown",
    )


@dp.callback_query(F.data == "instant_signal_30s")
async def on_instant_signal(callback: types.CallbackQuery):
    await callback.answer()
    t0 = time.perf_counter()

    verdict, reason = await decide_30s_verdict()

    ms = int((time.perf_counter() - t0) * 1000)
    now_str = datetime.now().strftime("%H:%M:%S")

    await callback.message.answer(
        f"⏱ `{now_str}` ({ms} մվ) | **{PAIR} ({TIMEFRAME})**\n\n"
        f"**{verdict}**\n"
        f"Պատճառ՝ {reason}",
        reply_markup=signal_keyboard(),
        parse_mode="Markdown",
    )


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
