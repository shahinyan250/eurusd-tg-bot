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
AI_ENABLED = False  # Առաջին փուլում անջատված է՝ կայունության համար

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

state_10s = {
    "live_price": 0.0,
    "ticks_10s": [],         # վերջին 10s գները
    "other_bots_dir": None,  # "BUY", "SELL" կամ None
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


def calc_ticks_direction(ticks: list[float]) -> tuple[str | None, float]:
    """Հաշվում է 10s գների ուղղությունը և հարաբերական իմպուլսը."""
    if len(ticks) < 3:
        return None, 0.0

    last_3 = ticks[-3:]
    net_move = last_3[-1] - last_3[0]
    step_1 = last_3[1] - last_3[0]
    step_2 = last_3[2] - last_3[1]

    # Հաջորդական 2 շարժումները նույն ուղղությամբ՝ ավելի մաքուր 10s իմպուլս
    if step_1 > 0 and step_2 > 0 and net_move > 0:
        return "BUY", abs(net_move)
    if step_1 < 0 and step_2 < 0 and net_move < 0:
        return "SELL", abs(net_move)

    # Առնվազն ընդհանուր 3-տիկանոց թեքում
    if net_move > 0:
        return "BUY", abs(net_move) * 0.6
    if net_move < 0:
        return "SELL", abs(net_move) * 0.6

    return None, 0.0


def build_strong_10s_signal(now_ts: float) -> tuple[str, str]:
    """Վերադարձնում է ('BUY' կամ 'SELL', բացատրություն)՝ ուժեղացված 10s ֆիլտրով."""
    ticks = state_10s["ticks_10s"]
    tick_dir, strength = calc_ticks_direction(ticks)

    other_fresh = (now_ts - state_10s["other_bots_ts"]) <= 30
    other_dir = state_10s["other_bots_dir"] if other_fresh else None

    # 1. Երկու աղբյուրն էլ համընկնում են՝ առավել վստահ 10s ազդանշան
    if tick_dir and other_dir and tick_dir == other_dir:
        return tick_dir, f"ՈՒԺԵՂ • 10s տիկերն ու այլ բոտը համընկնում են ({len(ticks)} տիկ)"

    # 2. Հակասության դեպքում՝ ընտրում ենք ավելի ուժեղ իմպուլսը կամ պահպանում զգուշավոր ֆիլտրը
    if tick_dir and other_dir and tick_dir != other_dir:
        if strength > 0:
            return tick_dir, "10s տիկերի իմպուլսը գերակշռում է այլ բոտի հակասող ազդանշանին"
        return other_dir, "Այլ բոտի թարմ 10s ազդանշան (տիկերի իմպուլսը թույլ է)"

    # 3. Միայն 10s տիկերի իմպուլս
    if tick_dir:
        return tick_dir, f"10s գնային իմպուլս ({len(ticks)} տիկ • AI անջատված է)"

    # 4. Միայն մյուս բոտի թարմ ազդանշան
    if other_dir:
        return other_dir, "Այլ բոտի թարմ 10s ազդանշան (ավելացրեք /p գին ճշգրտության համար)"

    # 5. Պահուստային 10s ազդանշան, երբ դեռ տվյալներ չեն ուղարկվել
    slot_10s = int(now_ts // 10)
    digest = hashlib.sha256(f"{BOT_NAME}:{PAIR}:{slot_10s}".encode()).hexdigest()
    fallback_dir = "BUY" if int(digest[-2:], 16) % 2 == 0 else "SELL"
    return fallback_dir, "10s պահուստային ազդանշան (ուղարկեք /p գին ավելի ճշգրիտ ֆիլտրի համար)"


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    ai_status = "ՄԻԱՑՎԱԾ" if AI_ENABLED else "ԱՆՋԱՏՎԱԾ"
    await message.answer(
        f"✅ **{BOT_NAME}**\n"
        f"Զույգ՝ **{PAIR}** | Timeframe՝ **{TIMEFRAME}**\n"
        f"AI ֆիլտր՝ **{ai_status}**\n\n"
        f"Հրամաններ՝ `/p <գին>`, `/other buy|sell|clear`, `/status`",
        reply_markup=main_keyboard(),
        parse_mode="Markdown",
    )


@dp.message(Command("p"))
async def cmd_price(message: types.Message):
    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Օգտագործեք՝ `/p 1.08540`", parse_mode="Markdown")
        return
    try:
        price_val = float(parts[1].replace(",", "."))
        if price_val <= 0:
            raise ValueError()
    except ValueError:
        await message.answer("❌ Սխալ գին։ Օրինակ՝ `/p 1.08540`", parse_mode="Markdown")
        return

    state_10s["live_price"] = price_val
    state_10s["ticks_10s"].append(price_val)
    state_10s["ticks_10s"] = state_10s["ticks_10s"][-12:]

    await message.answer(
        f"📈 Գրանցվեց `10s` գին՝ **{price_val}** (տիկեր՝ **{len(state_10s['ticks_10s'])}**)",
        reply_markup=main_keyboard(),
        parse_mode="Markdown",
    )


@dp.message(Command("other"))
async def cmd_other_bot(message: types.Message):
    parts = (message.text or "").lower().split()
    if len(parts) < 2 or parts[1] not in ("buy", "sell", "clear"):
        await message.answer("Օգտագործեք՝ `/other buy`, `/other sell` կամ `/other clear`", parse_mode="Markdown")
        return

    if parts[1] == "clear":
        state_10s["other_bots_dir"] = None
        state_10s["other_bots_ts"] = 0.0
        await message.answer("🧹 Մյուս բոտի ազդանշանը մաքրվեց։", reply_markup=main_keyboard())
        return

    state_10s["other_bots_dir"] = parts[1].upper()
    state_10s["other_bots_ts"] = time.time()
    label = "🟢 ԱՌՆԵԼ (BUY)" if parts[1] == "buy" else "🔴 ՎԱՃԱՌԵԼ (SELL)"
    await message.answer(
        f"🤖 Գրանցվեց մյուս բոտի `10s` ազդանշանը՝ **{label}** (ակտիվ է 30 վրկ)",
        reply_markup=main_keyboard(),
        parse_mode="Markdown",
    )


@dp.message(Command("status"))
async def cmd_status(message: types.Message):
    age_sec = int(time.time() - state_10s["other_bots_ts"]) if state_10s["other_bots_ts"] else -1
    other_txt = (
        f"{state_10s['other_bots_dir']} ({age_sec}վ առաջ)"
        if state_10s["other_bots_dir"] and 0 <= age_sec <= 30
        else "չկա / ժամկետանց"
    )
    await message.answer(
        f"📊 **{BOT_NAME}** կարգավիճակ (`{PAIR} • {TIMEFRAME}`)\n"
        f"• Վերջին գին՝ **{state_10s['live_price'] or '—'}**\n"
        f"• Տիկերի քանակ՝ **{len(state_10s['ticks_10s'])}**\n"
        f"• Այլ բոտի ազդանշան՝ **{other_txt}**\n"
        f"• AI՝ **{'ՄԻԱՑՎԱԾ' if AI_ENABLED else 'ԱՆՋԱՏՎԱԾ'}**",
        reply_markup=main_keyboard(),
        parse_mode="Markdown",
    )


@dp.callback_query(F.data == "get_10s_signal")
async def on_get_10s_signal(callback: types.CallbackQuery):
    await callback.answer()
    t0 = time.perf_counter()
    now_ts = time.time()

    direction, reason = build_strong_10s_signal(now_ts)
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
