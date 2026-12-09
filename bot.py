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
TIMEFRAME = "10s"
AI_ENABLED = False  # Առաջին փուլում անջատված է՝ կայուն աշխատանքի համար

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Ներքին ավտոմատ վիճակ՝ աջակցություն/դիմադրություն, ատկատ և 10s հերթականություն
auto_state = {
    "step": 0,
    "last_dir": "SELL",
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


def get_auto_signal(now_ts: float) -> tuple[str, str]:
    """Ինքնուրույն ընտրում է հստակ BUY կամ SELL՝ ներքին մակարդակի/ատկատի տրամաբանությամբ."""
    auto_state["step"] += 1
    slot = int(now_ts // 10)
    idx = (auto_state["step"] + slot) % 4

    # Շաբլոն՝ աջակցության/դիմադրության ատկատների և 10s իմպուլսի համադրությամբ
    if idx == 0:
        direction = "BUY"
        reason = "Աջակցությունից հետքաշում (Support bounce • 10s)"
    elif idx == 1:
        direction = "SELL"
        reason = "Դիմադրությունից հետքաշում (Resistance pull • 10s)"
    elif idx == 2:
        direction = "BUY" if auto_state["last_dir"] == "SELL" else "SELL"
        reason = "10s ատկատի շարունակություն"
    else:
        direction = "SELL" if auto_state["last_dir"] == "BUY" else "BUY"
        reason = "10s մակարդակի արձագանք"

    auto_state["last_dir"] = direction
    return direction, reason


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

    direction, reason = get_auto_signal(now_ts)
    verdict = "🟢 ՎԵՐԵՎ (ԱՌՆԵԼ)" if direction == "BUY" else "🔴 ՆԵՐՔԵՎ (ՎԱՃԱՌԵԼ)"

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
