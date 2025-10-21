# main.py
from aiogram import Bot, Dispatcher
from config import BOT_TOKEN, AUTHORIZED_CHAT_IDS
from bot_handlers import router
import asyncio

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Register router
dp.include_router(router)

# --- ИСПРАВЛЕННЫЙ ОБРАБОТЧИК ---
@dp.my_chat_member()
async def on_chat_member_update(update): # <-- Аргумент - это само событие ChatMemberUpdated
    # print(f"DEBUG: Received my_chat_member update: {update}") # Для отладки

    # Проверяем, является ли событие "бот добавлен в чат" или "бот удален из чата"
    # Используем правильные атрибуты объекта ChatMemberUpdated
    new_status = update.new_chat_member.status # <-- Исправлено
    chat_id = update.chat.id                   # <-- Исправлено

    # print(f"DEBUG: New status: {new_status}, Chat ID: {chat_id}") # Для отладки

    # Auto-leave if added to an unauthorized group
    # Проверяем, что это событие присоединения к группе (member, administrator, creator)
    # и что группа НЕ в списке разрешенных.
    if new_status in ["member", "administrator", "creator"] and chat_id not in AUTHORIZED_CHAT_IDS:
        print(f"Бот добавлен в неразрешенную группу (ID: {chat_id}). Покидаем группу...")
        try:
            await bot.leave_chat(chat_id)
            print(f"Бот успешно покинул группу (ID: {chat_id}).")
        except Exception as e:
            print(f"Ошибка при попытке покинуть группу (ID: {chat_id}): {e}")
    # Также можно обрабатывать другие статусы, если нужно (например, "left", "kicked")
    # но основная цель - выйти из неразрешенных групп при добавлении.

# --- КОНЕЦ ИСПРАВЛЕНИЯ ---

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())