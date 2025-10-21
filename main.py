# main.py
from aiogram import Bot, Dispatcher
from config import BOT_TOKEN, AUTHORIZED_CHAT_IDS
from bot_handlers import router
import asyncio

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

dp.include_router(router)

@dp.my_chat_member()
async def on_chat_member_update(update): 
    new_status = update.new_chat_member.status 
    chat_id = update.chat.id                   
    if new_status in ["member", "administrator", "creator"] and chat_id not in AUTHORIZED_CHAT_IDS:
        print(f"Бот добавлен в неразрешенную группу (ID: {chat_id}). Покидаем группу...")
        try:
            await bot.leave_chat(chat_id)
            print(f"Бот успешно покинул группу (ID: {chat_id}).")
        except Exception as e:
            print(f"Ошибка при попытке покинуть группу (ID: {chat_id}): {e}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())