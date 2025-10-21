# config.py
import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
AUTHORIZED_CHAT_IDS = set(map(int, os.getenv("AUTHORIZED_CHAT_IDS", "").split(",")))
DATABASE_FILE = "users.db"

# --- Настройки для SMS ---
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER") # Номер, с которого отправляется SMS

# --- Настройки для Email ---
EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com") # по умолчанию Gmail
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USERNAME = os.getenv("EMAIL_USERNAME") # ваш email
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD") # пароль приложения (для Gmail)
EMAIL_FROM = os.getenv("EMAIL_FROM") # от кого отправляется письмо (обычно совпадает с EMAIL_USERNAME)

# --- Путь к файлу инструкции ---
INSTRUCTION_FILE_PATH = os.getenv("INSTRUCTION_FILE_PATH") # e.g., "instructions.docx"
