import os
import asyncio
import time
from datetime import datetime
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.getenv("BOT_TOKEN")

BOT_NAME = "eurusd-tg-bot"
PAIR = "EUR/USD OTC"
TIMEFRAME = "30s"
AI_ENABLED = False  # Սկզբում անջատված է՝ հետո միացնելու համար

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# 30 վայրկյանանոց տվյալների պահոց (հաջորդ քայլում կլցնենք կենդանի 30s մոմերով ու այլ բոտերի ազդանշաններով)
state_30s = {
    "live_price": 0.0,
    "candles_30s": [],      # [{"open":..., "high":..., "low":..., "close":...}]
    "other_bots_dir": None,  # "BUY", "SELL" կամ None
    "other_bots_ts": 0.0,
}


def main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⚡ ԱԶԴԱՆՇԱՆ (EUR/USD OTC • 30s)",
                    callback_data="get_30s_verdict",
                )
            ]
        ]
    )


def analyze_30s_tech(candles: list[dict], live_price: float) -> str | None:
    """30s մոմերի արագ տեխնիկական ստուգում՝ վերադարձնում է 'BUY', 'SELL' կամ None."""
    if len(candles) < 3 or live_price <= 0:
        return None

    c1 = candles[-3]["close"]
    c2 = candles[-2]["close"]
    c3 = candles[-1]["close"]

    if c1 > c2 > c3 and live_price <= c3:
        return "BUY"
    if c1 < c2 < c3 and live_price >= c3:
        return "SELL"
    return None


def build_30s_verdict() -> tuple[str, str]:
    """Միասնական 30s որոշում՝ միայն ԱՌՆԵԼ, ՎԱՃԱՌԵԼ կամ ՉԲԱՑԵԼ."""
    tech_dir = analyze_30s_tech(state_30s["candles_30s"], state_30s["live_price"])

    is_other_fresh = (time.time() - state_30s["other_bots_ts"]) <= 60
    other_dir = state_30s["other_bots_dir"] if is_other_fresh else None

    # Եթե 30s տեխնիկականը և մյուս բոտերը հակասում են՝ միանգամից ՉԲԱՑԵԼ
    if tech_dir and other_dir and tech_dir != other_dir:
        return "⛔ ՉԲԱՑԵԼ", "30s ինդիկատորն ու այլ բոտերը հակասում են"

    final_dir = tech_dir or other_dir

    if final_dir == "BUY":
        return "🟢 ԱՌՆԵԼ", "30s ազդանշանը հաստատված է (AI-ն անջատված է)"
    if final_dir == "SELL":
        return "🔴 ՎԱՃԱՌԵԼ", "30s ազդանշանը հաստատված է (AI-ն անջատված է)"

    return "⛔ ՉԲԱՑԵԼ", "30s տվյալները դեռ ակտիվ չեն կամ հստակ մուտք չկա"


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    ai_status = "ՄԻԱՑՎԱԾ" if AI_ENABLED else "ԱՆՋԱՏՎԱԾ"
    await message.answer(
        f"✅ **{BOT_NAME}**\n"
        f"Զույգ՝ **{PAIR}** | Timeframe՝ **{TIMEFRAME}**\n"
        f"AI ֆիլտր՝ **{ai_status}**",
        reply_markup=main_keyboard(),
        parse_mode="Markdown",
    )


@dp.callback_query(F.data == "get_30s_verdict")
async def on_get_30s_verdict(callback: types.CallbackQuery):
    await callback.answer()
    t0 = time.perf_counter()

    verdict, note = build_30s_verdict()

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    now_time = datetime.now().strftime("%H:%M:%S")

    await callback.message.answer(
        f"🕒 `{now_time}` ({elapsed_ms} մվ) | **{PAIR} • {TIMEFRAME}**\n\n"
        f"**{verdict}**\n"
        f"Նշում՝ {note}",
        reply_markup=main_keyboard(),
        parse_mode="Markdown",
    )


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
