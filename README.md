# Telegram-бот для сервиса ремонта ПК

Учебный проект для портфолио. Бот отвечает на вопросы о компьютерах с помощью ИИ (Gemini API), показывает услуги и контакты, собирает заявку на диагностику по шагам, сохраняет её в `leads.csv` и присылает администратору в Telegram с ИИ асистентом
Заявки автоматически записываются в Google Таблицу (скрипт sheet_script.gs, настройки SHEET_URL и SHEET_SECRET в .env).

## Стек
Python 3.10+, aiogram 3 (FSM для сбора заявки), python-dotenv, CSV для хранения.

## Запуск (Windows)
1. Установи Python с python.org (поставь галочку «Add Python to PATH»).
2. Открой терминал в папке проекта и выполни:
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. В Telegram найди @BotFather, создай бота командой `/newbot` и скопируй токен.
4. Свой Telegram ID можно узнать у бота @userinfobot.
5. Скопируй `.env.example` в `.env` и впиши `BOT_TOKEN`, `ADMIN_ID` и `GEMINI_API_KEY` (ключ из Google AI Studio).
6. Запусти: `python bot.py`

## Что дальше можно добавить
- хранение заявок в Google Таблице вместо CSV;
- база знаний для ИИ-консультанта;
- напоминания клиентам и статус заказа;
- деплой на сервер, чтобы бот работал круглосуточно.
