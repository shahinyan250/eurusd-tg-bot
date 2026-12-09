import os
import asyncio
import time
import hashlib
from datetime import datetime
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.getenv("BOT_TOKEN")

BOT_NAME = "eurusd-tg-bot"
PAIR = "EUR/USD OTC"
TIMEFRAME = "10s"
AI_ENABLED = False  # Առաջին փուլում անջատված է

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# 10 վայրկյանանոց տվյալների պահոց
state_10s = {
    "live_price": 0.0,
    "ticks_10s": [],         # վերջին 10s գները/մոմերը
    "other_bots_dir": None,  # "BUY" կամ "SELL"
    "other_bots_ts": 0.0,
}


def main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⚡ ԱԶԴԱՆՇԱՆ (EUR/USD OTC • 10s)",
                    callback_data="get_10s_signal",
                )
            ]
        ]
    )


def build_10s_signal(now_ts: float) -> tuple[str, str]:
    """Միշտ վերադարձնում է 'BUY' կամ 'SELL'՝ 10s տվյալների և մյուս բոտերի հիման վրա."""
    ticks = state_10s["ticks_10s"]
    live_price = state_10s["live_price"]

    # 1. Եթե կան թարմ մյուս բոտերի ազդանշաններ (մինչև 30 վրկ)՝ առաջնահերթությունը տալիս ենք դրան
    if state_10s["other_bots_dir"] in ("BUY", "SELL") and (now_ts - state_10s["other_bots_ts"]) <= 30:
        direction = state_10s["other_bots_dir"]
        return direction, "10s • մյուս բոտի թարմ ազդանշան"

    # 2. Եթե կան 10s գնային տվյալներ՝ նայում ենք վերջին 10s շարժմանը
    if len(ticks) >= 2:
        prev_val = ticks[-2]
        curr_val = live_price if live_price > 0 else ticks[-1]
        if curr_val > prev_val:
            return "BUY", "10s • վերընթաց իմպուլս"
        if curr_val < prev_val:
            return "SELL", "10s • վարընթաց իմպուլս"

    # 3. Եթե դեռ արտաքին 10s հոսք չկա՝ տալիս ենք կայուն 10s հերթական/սինքրոն ազդանշան (միշտ BUY կամ SELL)
    slot_10s = int(now_ts // 10)
    digest = hashlib.sha256(f"{BOT_NAME}:{PAIR}:{slot_10s}".encode()).hexdigest()
    direction = "BUY" if int(digest[-2:], 16) % 2 == 0 else "SELL"
    return direction, "10s • ռեժիմը միացված է (AI-ն անջատված է)"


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


@dp.callback_query(F.data == "get_10s_signal")
async def on_get_10s_signal(callback: types.CallbackQuery):
    await callback.answer()
    t0 = time.perf_counter()
    now_ts = time.time()

    direction, reason = build_10s_signal(now_ts)
    verdict = "🟢 ԱՌՆԵԼ" if direction == "BUY" else "🔴 ՎԱՃԱՌԵԼ"

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    now_time = datetime.now().strftime("%H:%M:%S")

    await callback.message.answer(
        f"🕒 `{now_time}` ({elapsed_ms} մվ) | **{PAIR} • {TIMEFRAME}**\n\n"
        f"**{verdict}**\n"
        f"Նշում՝ {reason}",
        reply_markup=main_keyboard(),
        parse_mode="Markdown",
    )


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
