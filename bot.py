"""Telegram-бот для сервиса ремонта ПК.

Что умеет:
- показывает меню: услуги, контакты, заявка на диагностику;
- отвечает на вопросы о компьютерах с помощью ИИ (Gemini);
- собирает заявку по шагам (имя -> устройство -> проблема -> район -> телефон);
- сохраняет заявки в leads.csv;
- отправляет заявки в Google Таблицу;
- присылает новую заявку администратору в Telegram.

Запуск: см. README.md
"""
import asyncio
import csv
import logging
import os
from datetime import datetime
from pathlib import Path

import aiohttp
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = os.getenv("ADMIN_ID", "")  # твой Telegram ID, чтобы получать заявки
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
SHEET_URL = os.getenv("SHEET_URL", "")  # ссылка веб-приложения Apps Script (/exec)
SHEET_SECRET = os.getenv("SHEET_SECRET", "")
LEADS_FILE = Path(__file__).with_name("leads.csv")

BTN_LEAD = "Заявка на диагностику"
BTN_SERVICES = "Услуги"
BTN_CONTACTS = "Контакты"
BTN_ASK = "Задать вопрос"
BTN_HOURS = "График работы"
SYSTEM_PROMPT = (
    "Ты консультант сервиса по ремонту компьютеров в Бишкеке. "
    "Отвечай на русском, просто и коротко (до 6 предложений). "
    "Отвечай только на вопросы о компьютерах и ноутбуках. "
    "Не называй цены и сроки и не выдумывай факты о сервисе; диагностика бесплатная. "
    "Не советуй разбирать блок питания или аккумулятор. Если пахнет гарью, идёт дым "
    "или вздулся аккумулятор, скажи выключить устройство, не заряжать и обратиться в сервис. "
    "В конце, если уместно, предложи нажать «Заявка на диагностику»."
)

SERVICES_TEXT = (
    "Что мы делаем:\n"
    "• Диагностика компьютеров и ноутбуков — бесплатно\n"
    "• Чистка от пыли, замена термопасты\n"
    "• Ремонт и замена комплектующих\n"
    "• Сборка ПК под задачи и бюджет\n"
    "• Подбор компьютеров, ноутбуков и комплектующих\n\n"
    "Точную стоимость назовём после диагностики."
)


CONTACTS_TEXT = "Бишкек. Напишите нам здесь или оставьте заявку, мы свяжемся с вами."


HOURS_TEXT = "Пн-Пт, 10:00 - 18:00."


class Ask(StatesGroup):
    question = State()


class Lead(StatesGroup):
    name = State()
    device = State()
    problem = State()
    district = State()
    phone = State()


router = Router()


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_LEAD)],
            [KeyboardButton(text=BTN_ASK)],
            [KeyboardButton(text=BTN_SERVICES), KeyboardButton(text=BTN_CONTACTS)],
            [KeyboardButton(text=BTN_HOURS)],
        ],
        resize_keyboard=True,
    )


def save_lead(data: dict, path: Path = LEADS_FILE) -> None:
    """Дописывает заявку в CSV. Если файла нет, создаёт его с заголовком."""
    is_new = not path.exists()
    with path.open("a", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["время", "имя", "устройство", "проблема", "телефон", "район","telegram"])
        writer.writerow(
            [
                datetime.now().strftime("%Y-%m-%d %H:%M"),
                data.get("name", ""),
                data.get("device", ""),
                data.get("problem", ""),
                data.get("phone", ""),
                data.get("district",""),
                data.get("telegram", ""),
            ]
        )


async def send_to_sheet(data: dict) -> None:
    """Отправляет заявку в Google Таблицу через Apps Script."""
    payload = {**data, "secret": SHEET_SECRET}
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(SHEET_URL, json=payload) as resp:
            answer = (await resp.text()).strip()
    if answer != "ok":
        raise RuntimeError(f"Таблица не приняла заявку: {resp.status} {answer[:200]}")


def is_valid_phone(text: str) -> bool:
    digits = [c for c in text if c.isdigit()]
    return 9 <= len(digits) <= 15


async def ask_ai(question: str) -> str:
    """Отправляет вопрос в Gemini API и возвращает текст ответа."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": question}]}],
    }
    timeout = aiohttp.ClientTimeout(total=40)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, json=payload, headers={"x-goog-api-key": GEMINI_API_KEY}) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Gemini {resp.status}: {await resp.text()}")
            data = await resp.json()
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(part.get("text", "") for part in parts).strip()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Привет! Я помогу с ремонтом и обслуживанием компьютера. "
        "Выбери, что нужно:",
        reply_markup=main_menu(),
    )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Отменил. Возвращаю в меню.", reply_markup=main_menu())


@router.message(F.text == BTN_HOURS)
async def  show_hours(message: Message) -> None:
    await message.answer(HOURS_TEXT)


@router.message(F.text == BTN_SERVICES)
async def show_services(message: Message) -> None:
    await message.answer(SERVICES_TEXT)


@router.message(F.text == BTN_CONTACTS)
async def show_contacts(message: Message) -> None:
    await message.answer(CONTACTS_TEXT)


@router.message(F.text == BTN_LEAD)
async def lead_start(message: Message, state: FSMContext) -> None:
    await state.set_state(Lead.name)
    await message.answer(
        "Как тебя зовут? (Отменить можно командой /cancel)",
        reply_markup=ReplyKeyboardRemove(),
    )


@router.message(F.text == BTN_ASK)
async def ask_start(message: Message, state: FSMContext) -> None:
    await state.set_state(Ask.question)
    await message.answer(
        "Напиши свой вопрос о компьютере. Не указывай телефон и личные данные. "
        "Выйти: /cancel",
        reply_markup=main_menu(),
    )


@router.message(Ask.question, F.text)
async def ask_answer(message: Message) -> None:
    await message.bot.send_chat_action(message.chat.id, "typing")
    try:
        answer = await ask_ai(message.text[:1000])
    except Exception:
        logging.exception("Ошибка запроса к Gemini")
        answer = "Сейчас не могу ответить. Оставь заявку на диагностику, и мы поможем."
    await message.answer(answer[:4000] or "Не получилось ответить, попробуй переформулировать.")


@router.message(Lead.name, F.text)
async def lead_name(message: Message, state: FSMContext) -> None:
    await state.update_data(name=message.text.strip())
    await state.set_state(Lead.device)
    await message.answer("Что за устройство? Например: ноутбук Lenovo или ПК.")


@router.message(Lead.device, F.text)
async def lead_device(message: Message, state: FSMContext) -> None:
    await state.update_data(device=message.text.strip())
    await state.set_state(Lead.problem)
    await message.answer("Опиши проблему: что происходит и когда началось.")


@router.message(Lead.problem, F.text)
async def lead_problem(message: Message, state: FSMContext) -> None:
    await state.update_data(problem=message.text.strip())    # записали проблему
    await state.set_state(Lead.district)                     # теперь ждём район
    await message.answer("В каком районе ты находишься?")


@router.message(Lead.district, F.text)
async def lead_district(message: Message, state: FSMContext) -> None:
    await state.update_data(district=message.text.strip())   # записали район
    await state.set_state(Lead.phone)                        # теперь ждём телефон
    await message.answer("Оставь номер телефона для связи.")


@router.message(Lead.phone, F.text)
async def lead_phone(message: Message, state: FSMContext) -> None:
    if not is_valid_phone(message.text):
        await message.answer("Не похоже на номер телефона. Попробуй ещё раз.")
        return

    user = message.from_user
    tg = f"@{user.username}" if user and user.username else str(user.id if user else "")
    data = await state.get_data()
    data["phone"] = message.text.strip()
    data["telegram"] = tg

    save_lead(data)
    await state.clear()
    await message.answer(
        "Спасибо! Заявка принята, скоро свяжемся.", reply_markup=main_menu()
    )

    if ADMIN_ID:
        text = (
            "Новая заявка\n"
            f"Имя: {data['name']}\n"
            f"Устройство: {data['device']}\n"
            f"Проблема: {data['problem']}\n"
            f"Телефон: {data['phone']}\n"
            f"Район: {data['district']}\n"
            f"Telegram: {data['telegram']}"
        )
        try:
            await message.bot.send_message(int(ADMIN_ID), text)
        except Exception:
            logging.exception("Не удалось отправить заявку администратору")

    if SHEET_URL:
        try:
            await send_to_sheet(data)
            logging.info("Заявка добавлена в Google Таблицу")
        except Exception:
            logging.exception("Не удалось записать заявку в таблицу")


@router.message(F.text)
async def fallback(message: Message) -> None:
    await message.answer("Выбери действие в меню ниже.", reply_markup=main_menu())


async def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("Не задан BOT_TOKEN. Скопируй .env.example в .env и впиши токен.")
    logging.basicConfig(level=logging.INFO)
    bot = Bot(BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
