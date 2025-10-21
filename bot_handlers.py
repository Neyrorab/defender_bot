from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, FSInputFile, ReplyKeyboardMarkup, KeyboardButton
from aiogram.filters import CommandStart, Command
from auth_storage import AuthStorage
from config import TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER, EMAIL_HOST, EMAIL_PORT, EMAIL_USERNAME, EMAIL_PASSWORD, EMAIL_FROM, AUTHORIZED_CHAT_IDS
import secrets # для генерации кода
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from twilio.rest import Client
from aiogram.exceptions import TelegramBadRequest # Импортируем исключение
import asyncio # Импортируем asyncio для задержки
import re # Для проверки email
import time # Для таймера истечения срока действия кода
from aiogram.types import FSInputFile # <-- Новый импорт для отправки файлов
from config import INSTRUCTION_FILE_PATH # <-- Импорт пути к инструкции
import os
router = Router()
auth_storage = AuthStorage(db_file="users.db")

# --- ГЛОБАЛЬНЫЕ СЛОВАРИ ДЛЯ СОСТОЯНИЯ ---
# Хранит состояние ожидания ввода для каждого user_id
user_states = {}
# Хранит временные данные регистрации для каждого user_id
user_registration_data = {}

# --- ТАЙМАУТ ДЛЯ КОДА ПРОВЕРКИ ---
CODE_TIMEOUT_SECONDS = 5 * 60 # 5 минут


def get_main_menu_keyboard():
    """Создаёт обычную клавиатуру с кнопкой /menu."""
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="/menu")]
        ],
        resize_keyboard=True # Клавиатура будет подгоняться под размер кнопок
    )
    return keyboard


# --- Функции отправки ---

def send_sms_code(phone_number, code):
    """Отправляет SMS-код с помощью Twilio."""
    # ЗАГЛУШКА: Функция отключена
    print("Функция отправки SMS отключена.")
    return False

# --- ОБНОВЛЁННАЯ ФУНКЦИЯ send_email_code ---
def send_email_code(email_address, code, requester_name, requester_id, requester_username=None):
    """
    Отправляет Email-код с помощью SMTP.
    
    Args:
        email_address (str): Email получателя кода.
        code (str): Сам код проверки.
        requester_name (str): Имя пользователя, запросившего код.
        requester_id (int): User ID пользователя, запросившего код.
        requester_username (str, optional): Username пользователя, запросившего код. Defaults to None.

    Returns:
        bool: True, если email отправлен успешно, иначе False.
    """
    if not EMAIL_USERNAME or not EMAIL_PASSWORD or not EMAIL_FROM:
        print("Ошибка: Не указаны учетные данные Email.")
        return False

    msg = MIMEMultipart()
    # --- ИЗМЕНЕНИЕ: Добавляем username в тему, если он есть ---
    subject_requester_display = f"{requester_name} (@{requester_username})" if requester_username else requester_name
    msg['Subject'] = f"Код проверки от {subject_requester_display}"
    msg['From'] = EMAIL_FROM
    msg['To'] = email_address

    # --- ИЗМЕНЕНИЕ: Добавляем username в тело письма ---
    # Формируем строку с информацией об инициаторе
    if requester_username:
        requester_info_line = f"Пользователь {requester_name} (ID: {requester_id}, @{requester_username})"
    else:
        requester_info_line = f"Пользователь {requester_name} (ID: {requester_id})"

    body = (
        f"Здравствуйте!\n\n"
        f"{requester_info_line} запросил код проверки "
        f"для подтверждения вашей личности в Telegram-боте.\n\n"
        f"Ваш код проверки: {code}\n\n"
        f"Пожалуйста, сообщите этот код пользователю {requester_name} для завершения проверки.\n\n"
        f"--\n"
        f"С уважением,\n"
        f"Ваш Telegram-бот проверки коллег"
    )
    msg.attach(MIMEText(body, 'plain'))

    try:
        # Выбираем метод подключения в зависимости от порта
        if EMAIL_PORT == 465: # SSL
            server = smtplib.SMTP_SSL(EMAIL_HOST, EMAIL_PORT)
        else: # Предполагаем TLS, включая 587
            server = smtplib.SMTP(EMAIL_HOST, EMAIL_PORT)
            server.starttls()  # Enable encryption

        server.login(EMAIL_USERNAME, EMAIL_PASSWORD)
        text = msg.as_string()
        server.sendmail(EMAIL_FROM, email_address, text)
        server.quit()
        print(f"Email с кодом {code} отправлен на {email_address} от имени {requester_name} (ID: {requester_id}" + (f", @{requester_username})" if requester_username else ")"))
        return True
    except Exception as e:
        print(f"Ошибка отправки Email: {e}")
        return False
# --- КОНЕЦ ОБНОВЛЁННОЙ ФУНКЦИИ send_email_code ---

# --- Конец функций отправки ---

def is_authorized(user_id):
    """Проверяет, зарегистрирован ли пользователь в базе."""
    return auth_storage.is_authorized(user_id)

def is_valid_email(email):
    """Проверяет, является ли строка валидным email."""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

# --- Обновлённый start_cmd (добавление отправки Reply клавиатуры) ---
@router.message(CommandStart())
async def start_cmd(message: Message):
    user_id = message.from_user.id
    chat_id = message.chat.id

    # Only respond in private chat
    if chat_id != user_id:
        return

    if not is_authorized(user_id):
        # Проверяем, состоит ли пользователь в *любой* из доверенных групп
        is_member = False
        for group_id in AUTHORIZED_CHAT_IDS:
            try:
                member = await message.bot.get_chat_member(chat_id=group_id, user_id=user_id)
                member_status = member.status
                if member_status in ["member", "administrator", "creator"]:
                    is_member = True
                    break
            except Exception:
                # Если бот не может получить информацию из-за отсутствия прав или бота в группе, переходим к следующей
                continue

        if not is_member:
            # Отправляем сообщение с Reply клавиатурой
            await message.answer(
                "❌ Вы не состоите ни в одной из доверенных групп. Регистрация невозможна.",
            )
            return

        # Если проверка пройдена, предлагаем зарегистрироваться
        kb = [
            [InlineKeyboardButton(text="📝 Зарегистрироваться", callback_data="start_registration")]
        ]
        keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
        # Отправляем сообщение с Reply клавиатурой
        await message.answer(
            "Добро пожаловать! Вы состоите в доверенной группе.\n\n"
            "Для использования бота, пожалуйста, зарегистрируйтесь.",
            reply_markup=keyboard # Inline-клавиатура поверх Reply
        )
        return

    # Приветствие и призыв использовать /menu для авторизованных пользователей
    kb = [
        [InlineKeyboardButton(text="Открыть меню", callback_data="show_menu")]
    ]
    inline_keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
    # Отправляем сообщение с Reply клавиатурой
    await message.answer(
        "Добро пожаловать в бота для проверки идентичности коллег!\n\n"
        "Здесь вы можете проверить, что человек, с которым вы общаетесь, действительно является тем, за кого себя выдаёт.\n\n"
        "Используйте команду /menu для навигации.",
        reply_markup=inline_keyboard # Inline-клавиатура поверх Reply
    )



# --- Обновлённый menu_cmd (добавление кнопки "Получить мой ID") ---
@router.message(Command("menu"))
async def menu_cmd(message: Message):
    user_id = message.from_user.id
    chat_id = message.chat.id

    # Only respond in private chat
    if chat_id != user_id:
        return

    if not is_authorized(user_id):
        # Для неавторизованных пользователей показываем кнопку регистрации
        kb = [
            [InlineKeyboardButton(text="📝 Зарегистрироваться", callback_data="start_registration")]
        ]
        keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
        await message.answer(
            "Для использования этого меню, пожалуйста, зарегистрируйтесь.",
            reply_markup=keyboard
        )
        return

    # Отправляем inline-клавиатуру с меню
    kb = [
        [InlineKeyboardButton(text="🔍 Проверить коллегу", callback_data="start_check_colleague")],
        [InlineKeyboardButton(text="👥 Проверить в группе", callback_data="check_in_group_info")],
        [InlineKeyboardButton(text="🆔 Получить мой ID", callback_data="get_my_id")] # <-- Новая кнопка
    ]
    keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
    await message.answer("Выберите действие:", reply_markup=keyboard)



# --- Обновлённый обработчик регистрации (добавление отправки инструкции) ---
@router.callback_query(F.data == "start_registration")
async def initiate_registration(call: CallbackQuery):
    user_id = call.from_user.id
    chat_id = call.message.chat.id # Для проверки в группе

    # Only respond in private chat
    if chat_id != user_id:
        return

    # Проверяем, зарегистрирован ли пользователь уже
    if is_authorized(user_id):
        await call.message.edit_text("❌ Вы уже зарегистрированы в системе.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for start_registration (already registered): {e}")
            else:
                raise
        return

    # Проверяем, состоит ли пользователь в *любой* из доверенных групп
    is_member = False
    for group_id in AUTHORIZED_CHAT_IDS:
        try:
            member = await call.bot.get_chat_member(chat_id=group_id, user_id=user_id)
            member_status = member.status
            if member_status in ["member", "administrator", "creator"]:
                is_member = True
                break
        except Exception:
            # Если бот не может получить информацию из-за отсутствия прав или бота в группе, переходим к следующей
            continue

    if not is_member:
        await call.message.edit_text(
            "❌ Вы не состоите ни в одной из доверенных групп. "
            "Регистрация возможна только для участников этих групп."
        )
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for start_registration (not member): {e}")
            else:
                raise
        return

    # Если проверка пройдена, начинаем регистрацию
    await call.message.edit_text(
        "Начинаем процесс регистрации.\n\n"
        "Пожалуйста, введите ваше Имя:"
    )
    # Устанавливаем состояние ожидания имени
    user_states[user_id] = "registration_first_name"
    try:
        await call.answer()
    except TelegramBadRequest as e:
        if "query is too old" in str(e) or "query ID is invalid" in str(e):
            print(f"Callback query expired or invalid for start_registration (start): {e}")
        else:
            raise


# --- ОБНОВЛЁННЫЙ ОБРАБОТЧИК ДЛЯ ВВОДА ТЕКСТА (включая регистрацию, ожидаемую пересылку и проверку по пересланному сообщению) ---
@router.message(F.text)
async def handle_private_text(message: Message):
    user_id = message.from_user.id
    chat_id = message.chat.id

    # Only respond in private chat
    if chat_id != user_id:
        return

    print(f"[DEBUG] handle_private_text вызван для user_id {user_id}. Текст: '{message.text[:20]}...', Состояние (до get): {user_states.get(user_id)}")

    # --- НОВАЯ ЛОГИКА: Проверка ожидаемой пересылки (аналогично старому коду) ---
    # Если состояние "forwarded_message_check", проверим, является ли сообщение пересланным
    if user_states.get(user_id) == "forwarded_message_check":
        print(f"[DEBUG] handle_private_text: проверка пересланного сообщения для user_id {user_id}")
        # Проверяем, является ли сообщение пересланным ОТ ПОЛЬЗОВАТЕЛЯ
        if message.forward_from:
            print(f"[DEBUG] handle_private_text: обнаружен forward_from: {message.forward_from.id} - {message.forward_from.full_name}")
            # Обрабатываем пересланное сообщение от конкретного пользователя
            checked_user_id = message.forward_from.id
            checked_username = message.forward_from.username # Может быть None

            # Проверяем, состоит ли пользователь в *любой* из доверенных групп
            is_member = False
            group_names = [] # Для вывода названий групп, если пользователь не состоит
            for group_id in AUTHORIZED_CHAT_IDS:
                try:
                    member = await message.bot.get_chat_member(chat_id=group_id, user_id=checked_user_id)
                    # Если get_chat_member не вызвал ошибку, пользователь в группе
                    member_status = member.status
                    if member_status in ["member", "administrator", "creator"]:
                        is_member = True
                        # Получим название группы, если нужно
                        try:
                            chat_info = await message.bot.get_chat(chat_id=group_id)
                            group_names.append(f"'{chat_info.title}' (ID: {group_id})")
                        except Exception:
                            group_names.append(f"ID: {group_id}")
                        break # Нашли, что пользователь в одной из групп, можно выйти из цикла
                    else:
                        # Пользователь не в этой конкретной группе, получим её название для сообщения
                        try:
                            chat_info = await message.bot.get_chat(chat_id=group_id)
                            group_names.append(f"'{chat_info.title}' (ID: {group_id})")
                        except Exception:
                            group_names.append(f"ID: {group_id}")
                except Exception:
                    # get_chat_member может вернуть ошибку, если бот не состоит в группе или нет прав
                    # Просто добавим название группы в список для информации
                    try:
                        chat_info = await message.bot.get_chat(chat_id=group_id)
                        group_names.append(f"'{chat_info.title}' (ID: {group_id})")
                    except Exception:
                        group_names.append(f"ID: {group_id}")

            if is_member:
                # Выводим, в какой именно группе он состоит (берём первую из найденных)
                await message.answer(f"✅ Пользователь {message.forward_from.full_name} (ID: {checked_user_id}) состоит в доверенной группе.")
            else:
                # Выводим список всех доверенных групп
                groups_list_str = "\n".join([f"- {name}" for name in group_names])
                await message.answer(
                    f"❌ Пользователь {message.forward_from.full_name} (ID: {checked_user_id}) не состоит ни в одной из доверенных групп.\n\n"
                    f"Доверенные группы:\n{groups_list_str}"
                )

            # Сбросим наше состояние
            if user_id in user_states:
                del user_states[user_id]
            print(f"[DEBUG] Состояние 'forwarded_message_check' сброшено из handle_private_text после проверки по пересылке.")
            return # ВАЖНО: Завершаем, чтобы не продолжать выполнение основной логики handle_private_text

        elif message.forward_from_chat:
            # Сообщение переслано из чата (канала или группы), а не от конкретного пользователя
            # Мы не можем проверить "участника чата" таким образом, только конкретного пользователя.
            await message.answer("❌ Проверка возможна только для пересланных сообщений от конкретных пользователей, а не из каналов или анонимных администраторов.")
            # Сбросим наше состояние, так как ошибка
            if user_id in user_states:
                del user_states[user_id]
            print(f"[DEBUG] Состояние 'forwarded_message_check' сброшено из handle_private_text (forward_from_chat).")
            return

        elif message.forward_sender_name:
            # Сообщение переслано анонимно от пользователя (например, от администратора в режиме анонимности)
            # Telegram API не предоставляет ID анонимного отправителя напрямую через forward_sender_name
            await message.answer("❌ Проверка невозможна для анонимно пересланных сообщений.")
            # Сбросим наше состояние, так как ошибка
            if user_id in user_states:
                del user_states[user_id]
            print(f"[DEBUG] Состояние 'forwarded_message_check' сброшено из handle_private_text (forward_sender_name).")
            return

        else:
            # Если нет forward_from, forward_from_chat и forward_sender_name, значит, это не пересланное сообщение или оно не подходит под наши условия
            # Но handle_private_text сработал, потому что сообщение *имеет* .text.
            # Это означает, что пользователь, возможно, отправил обычный текст, думая, что бот ждёт пересылку.
            # В этом случае, handle_private_text должен просто завершиться.
            await message.answer(
                "❌ Бот ожидал пересланное сообщение, но получил обычный текст. "
                "Пожалуйста, перешлите сообщение от пользователя, которого хотите проверить."
            )
            # Сбросим наше состояние, так как ошибка
            if user_id in user_states:
                del user_states[user_id]
            print(f"[DEBUG] Состояние 'forwarded_message_check' сброшено из handle_private_text (не пересылка).")
            return # ВАЖНО: Завершаем, чтобы не продолжать выполнение основной логики handle_private_text

    # --- КОНЕЦ НОВОЙ ЛОГИКИ ---

    # Теперь проверяем другие состояния (регистрация, поиск, проверка кода)
    bot_state = user_states.get(user_id)
    print(f"[DEBUG] handle_private_text: bot_state = {bot_state}, type = {type(bot_state)}")

    if bot_state:
        print(f"[DEBUG] handle_private_text: зашёл в if bot_state (истинное)")
        # --- РЕГИСТРАЦИЯ ---
        if bot_state == "registration_first_name":
            print(f"[DEBUG] handle_private_text: зашёл в registration_first_name")
            first_name = message.text.strip()
            if not first_name:
                await message.answer("Имя не может быть пустым. Пожалуйста, введите ваше Имя:")
                return
            # Сохраняем имя и запрашиваем фамилию
            user_registration_data[user_id] = {'first_name': first_name}
            await message.answer("Введите вашу Фамилию:")
            user_states[user_id] = "registration_last_name"
            return

        elif bot_state == "registration_last_name":
            print(f"[DEBUG] handle_private_text: зашёл в registration_last_name")
            last_name = message.text.strip()
            if not last_name:
                await message.answer("Фамилия не может быть пустой. Пожалуйста, введите вашу Фамилию:")
                return
            # Сохраняем фамилию
            user_registration_data[user_id]['last_name'] = last_name
            await message.answer("Введите вашу корпоративную почту:")
            user_states[user_id] = "registration_email"
            return

        elif bot_state == "registration_email":
            print(f"[DEBUG] handle_private_text: зашёл в registration_email")
            email = message.text.strip()
            if not is_valid_email(email):
                await message.answer("Неверный формат email. Пожалуйста, введите вашу корпоративную Почту:")
                return
            # Сохраняем email
            user_registration_data[user_id]['email'] = email

            # Получаем данные для регистрации
            reg_data = user_registration_data[user_id]
            first_name = reg_data['first_name']
            last_name = reg_data['last_name']
            email = reg_data['email']

            # Добавляем пользователя в базу
            auth_storage.add_user_to_db(user_id, first_name, last_name, email)

            # --- ИСПРАВЛЕНИЕ: Отправка инструкции ---
            instruction_sent = False
            final_message_text = f"✅ Регистрация завершена!\nИмя: {first_name}\nФамилия: {last_name}\nEmail: {email}\n\n"
            
            if INSTRUCTION_FILE_PATH and os.path.isfile(INSTRUCTION_FILE_PATH):
                try:
                    instruction_file = FSInputFile(INSTRUCTION_FILE_PATH)
                    # ИСПОЛЬЗУЕМ 'message', а не 'call.message'
                    await message.answer_document(instruction_file, caption="Вот инструкция по использованию бота:")
                    instruction_sent = True
                except Exception as e:
                    print(f"Ошибка отправки инструкции '{INSTRUCTION_FILE_PATH}': {e}")
                    # Даже если файл не отправился, мы продолжаем и отправляем финальное сообщение
            else:
                if INSTRUCTION_FILE_PATH:
                    print(f"Файл инструкции '{INSTRUCTION_FILE_PATH}' не найден.")
                else:
                    print("Путь к файлу инструкции не указан в INSTRUCTION_FILE_PATH.")

            # Формируем и отправляем финальное сообщение
            if instruction_sent:
                final_message_text += "Инструкция отправлена выше. "
            
            final_message_text += "Теперь вы можете использовать бота. Используйте /menu для навигации."
            await message.answer(final_message_text)
            # --- КОНЕЦ ИСПРАВЛЕНИЯ ---

            # Очищаем состояние и данные
            del user_registration_data[user_id]
            del user_states[user_id]
            return

    # --- СТАРЫЙ КОД ДЛЯ ПОИСКА И ПРОВЕРКИ ---
    if not is_authorized(user_id):
        # Если пользователь не авторизован и не в процессе регистрации/проверки, игнорируем
        return

    # Check if bot is expecting search input
    if bot_state == "search_colleague":
        query = message.text.strip()
        if not query:
            await message.answer("Пожалуйста, введите имя или фамилию. Также доступен поиск по id, которое ваш собеседник может узнать у бота с помощью кнопки мой id.")
            return

        # --- НОВАЯ ЛОГИКА ПОИСКА ---
        # Разбиваем запрос на слова
        search_terms = query.lower().split()

        # Получаем всех пользователей из базы
        all_users = auth_storage.get_all_users_for_search()

        # Фильтруем пользователей на стороне Python
        search_results = []
        for user in all_users:
            # Проверяем, содержит ли first_name или last_name любое из введённых слов
            full_name_lower = (user['first_name'] or '').lower() + ' ' + (user['last_name'] or '').lower()
            user_id_str = str(user['user_id'])
            # Проверяем совпадение хотя бы по одному термину (для гибкости)
            # Или можно проверить, что *все* термины найдены (менее гибко)
            # Проверим, что *все* термины найдены в имени/фамилии или user_id
            found_all_terms = True
            for term in search_terms:
                if term not in full_name_lower and term not in user_id_str:
                    found_all_terms = False
                    break
            if found_all_terms:
                search_results.append(user)

        # --- КОНЕЦ НОВОЙ ЛОГИКИ ---

        if not search_results:
            await message.answer("❌ Не найдено пользователей по вашему запросу.")
            # Сбросим состояние
            if user_id in user_states and user_states[user_id] == "search_colleague":
                del user_states[user_id]
            return

        # Сохраняем результаты поиска в боте для возможного возврата
        if not hasattr(message.bot, 'search_results_cache'):
            message.bot.search_results_cache = {}
        message.bot.search_results_cache[user_id] = {
            'query': query,
            'results': search_results
        }

        # Создать inline-клавиатуру с результатами поиска
        kb = []
        for user in search_results:
            display_name = f"{user['first_name']} {user['last_name']}".strip() or str(user['user_id'])
            # Используем callback_data для просмотра профиля
            kb.append([InlineKeyboardButton(text=display_name, callback_data=f"profile_{user['user_id']}")])

        # Добавим кнопку "Назад" для возврата к начальному состоянию
        kb.append([InlineKeyboardButton(text="❌ Отмена", callback_data="start_check_colleague")])

        keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
        await message.answer("Результаты поиска:", reply_markup=keyboard)
        # Сбросим состояние поиска
        if user_id in user_states and user_states[user_id] == "search_colleague":
            del user_states[user_id]
        return

    # Check if bot is expecting verification code for check
    if bot_state == "verification_code_check":
        entered_code = message.text.strip()
        # --- ИЗМЕНЕНИЕ: Получаем сохранённые данные с кодом и временем ---
        stored_data = getattr(message.bot, 'verification_codes', {}).get(user_id)

        # --- ИЗМЕНЕНИЕ: Проверка существования данных и времени ---
        if stored_data:
            code_timestamp = stored_data.get("timestamp")
            actual_code = stored_data.get("code")
            target_id = stored_data.get("target_id")

            # Проверяем, есть ли timestamp (на случай, если код был сохранён старым способом)
            if code_timestamp is not None:
                current_time = time.time()
                elapsed_time = current_time - code_timestamp

                if elapsed_time > CODE_TIMEOUT_SECONDS:
                    # --- ИСТЕКЛО ВРЕМЯ ---
                    await message.answer("🕒 Время ввода кода истекло (5 минут). Пожалуйста, запросите новый код.")
                    # Очищаем код и состояние
                    if hasattr(message.bot, 'verification_codes') and user_id in message.bot.verification_codes:
                         del message.bot.verification_codes[user_id]
                    if hasattr(message.bot, 'verification_states') and user_id in message.bot.verification_states:
                        message.bot.verification_states.pop(user_id, None)
                    if user_id in user_states:
                        del user_states[user_id]
                    return # ВАЖНО: Завершаем обработку
                # Если время не истекло, продолжаем проверку
            else:
                # Если timestamp отсутствует (старый формат), обрабатываем как раньше
                actual_code = stored_data.get("code") # fallback
                target_id = stored_data.get("target_id") # fallback

            # --- СТАНДАРТНАЯ ПРОВЕРКА КОДА ---
            if actual_code and actual_code == entered_code:
                target_user_data = auth_storage.get_user_by_id(target_id) # Используем target_id из stored_data
                if target_user_data:
                     await message.answer(f"✅ Проверка пройдена! Это действительно {target_user_data['first_name']} {target_user_data['last_name']}.")
                else:
                     await message.answer("✅ Проверка пройдена, но данные коллеги не найдены.")
                # --- ИЗМЕНЕНИЕ: Всегда очищаем код и состояние после использования ---
                if hasattr(message.bot, 'verification_codes') and user_id in message.bot.verification_codes:
                     del message.bot.verification_codes[user_id]
                if hasattr(message.bot, 'verification_states') and user_id in message.bot.verification_states:
                    message.bot.verification_states.pop(user_id, None)
                if user_id in user_states:
                    del user_states[user_id]
            else:
                # --- НЕВЕРНЫЙ КОД ---
                await message.answer("❌ Неверный код. Проверка не пройдена.")
                # Очищаем наше состояние, чтобы пользователь мог ввести код снова
                # (или оставить, если хочется ограничить количество попыток)
                # del user_states[user_id] # Опционально
        else:
            # Если stored_data вообще нет (например, данные были потеряны)
            await message.answer("❌ Произошла ошибка. Пожалуйста, запросите новый код.")
            if user_id in user_states:
                del user_states[user_id]

        return # ВАЖНО: Завершаем обработку состояния verification_code_check

    # Handle other interactions for authorized users
    print(f"[DEBUG] handle_private_text: достигнут конец функции, отправка 'используйте /menu'.")
    kb = [
        [InlineKeyboardButton(text="Открыть меню", callback_data="show_menu")]
    ]
    keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
    await message.answer("Пожалуйста, используйте команду /menu или кнопку ниже для взаимодействия.", reply_markup=keyboard)


# --- ОБНОВЛЁННЫЙ ОБРАБОТЧИК ДЛЯ ИНФОРМАЦИИ О ПРОВЕРКЕ В ГРУППЕ ---
@router.callback_query(F.data == "check_in_group_info")
async def check_in_group_info(call: CallbackQuery):
    user_id = call.from_user.id
    if not is_authorized(user_id):
        await call.message.edit_text("❌ Вы не авторизованы. Пожалуйста, зарегистрируйтесь.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for check_in_group_info: {e}")
            else:
                raise
        return

    await call.message.edit_text(
        "Для проверки, состоит ли пользователь в доверенной группе, "
        "перешлите сюда любое его сообщение.\n\n"
        "⚠️ Если у пользователя включены настройки конфиденциальности, "
        "его `user_id` может быть недоступен, и проверка будет невозможна. "
        "В этом случае вы увидите соответствующее сообщение."
    )
    # Устанавливаем состояние ожидания пересланного сообщения
    user_states[user_id] = "forwarded_message_check"
    try:
        await call.answer()
    except TelegramBadRequest as e:
        if "query is too old" in str(e) or "query ID is invalid" in str(e):
            print(f"Callback query expired or invalid for check_in_group_info (after text): {e}")
        else:
            raise # Переподнимаем другие ошибки BadRequest


# --- Обновлённый show_menu_callback (добавление кнопки "Получить мой ID") ---
@router.callback_query(F.data == "show_menu")
async def show_menu_callback(call: CallbackQuery):
    user_id = call.from_user.id
    if not is_authorized(user_id):
        await call.message.edit_text("❌ Вы не авторизованы. Пожалуйста, зарегистрируйтесь.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for show_menu: {e}")
            else:
                raise
        return

    # Отправляем inline-клавиатуру с меню
    kb = [
        [InlineKeyboardButton(text="🔍 Проверить коллегу", callback_data="start_check_colleague")],
        [InlineKeyboardButton(text="👥 Проверить в группе", callback_data="check_in_group_info")],
        [InlineKeyboardButton(text="🆔 Получить мой ID", callback_data="get_my_id")] # <-- Новая кнопка
    ]
    keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
    await call.message.edit_text("Выберите действие:", reply_markup=keyboard)
    # Убираем "часики" с кнопки
    try:
        await call.answer()
    except TelegramBadRequest as e:
        if "query is too old" in str(e) or "query ID is invalid" in str(e):
            print(f"Callback query expired or invalid for show_menu (after text): {e}")
        else:
            raise # Переподнимаем другие ошибки BadRequest

# --- НОВЫЙ Callback Query Handler для кнопки "Получить мой ID" ---
@router.callback_query(F.data == "get_my_id")
async def get_my_id_callback(call: CallbackQuery):
    user_id = call.from_user.id
    if not is_authorized(user_id):
        await call.message.edit_text("❌ Вы не авторизованы. Пожалуйста, зарегистрируйтесь.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for get_my_id (before auth check): {e}")
            else:
                raise
        return

    await call.message.edit_text(f"Ваш User ID: <code>{user_id}</code>\nИспользуйте его, чтобы другие пользователи могли найти вас в боте.", parse_mode="HTML")
    try:
        await call.answer()
    except TelegramBadRequest as e:
        if "query is too old" in str(e) or "query ID is invalid" in str(e):
            print(f"Callback query expired or invalid for get_my_id (after text): {e}")
        else:
            raise


@router.callback_query(F.data == "start_check_colleague")
async def initiate_colleague_check(call: CallbackQuery):
    user_id = call.from_user.id
    if not is_authorized(user_id):
        await call.message.edit_text("❌ Вы не авторизованы. Пожалуйста, зарегистрируйтесь.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for start_check_colleague: {e}")
            else:
                raise # Переподнимаем другие ошибки BadRequest
        return

    # Предлагаем пользователю ввести имя/фамилию для поиска
    await call.message.edit_text("Введите имя или фамилию (или их комбинацию) коллеги для поиска:")
    # Устанавливаем состояние ожидания ввода поиска
    user_states[user_id] = "search_colleague"
    # Убираем "часики" с кнопки
    try:
        await call.answer()
    except TelegramBadRequest as e:
        if "query is too old" in str(e) or "query ID is invalid" in str(e):
            print(f"Callback query expired or invalid for start_check_colleague (after text): {e}")
        else:
            raise # Переподнимаем другие ошибки BadRequest


# --- ОБНОВЛЁННЫЙ ОБРАБОТЧИК ДЛЯ ПРОСМОТРА ПРОФИЛЯ ---
@router.callback_query(F.data.startswith("profile_"))
async def show_profile(call: CallbackQuery):
    user_id = call.from_user.id
    if not is_authorized(user_id):
        await call.message.edit_text("❌ Вы не авторизованы. Пожалуйста, зарегистрируйтесь.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for profile (before auth check): {e}")
            else:
                raise
        return

    try:
        target_user_id = int(call.data.split("_")[1])
    except (ValueError, IndexError):
        await call.message.edit_text("❌ Ошибка при выборе пользователя.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for profile (parsing error): {e}")
            else:
                raise
        return

    # Проверить, что выбранный пользователь существует и авторизован
    target_user_data = auth_storage.get_user_by_id(target_user_id)
    if not target_user_data:
        await call.message.edit_text("❌ Выбранный пользователь не найден или не авторизован.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for profile (user not found): {e}")
            else:
                raise
        return

    # Удаляем сообщение с результатами поиска
    try:
        await call.message.delete()
    except Exception as e:
        # Если сообщение не удалено (например, слишком старое), просто игнорируем
        # или логируем, если нужно
        print(f"Ошибка удаления сообщения с результатами поиска: {e}")
        pass

    # Попробовать получить фото профиля
    photo_file_id = None
    try:
        # get_user_profile_photos возвращает список фотографий
        photos = await call.bot.get_user_profile_photos(target_user_id)
        if photos.total_count > 0:
            # Берём самую большую (последнюю) фотографию
            photo_file_id = photos.photos[0][-1].file_id
    except Exception as e:
        print(f"Ошибка получения фото: {e}")
        # Продолжаем без фото

    # Формируем текст с предупреждением о фото
    caption = f"👤 Профиль: {target_user_data['first_name']} {target_user_data['last_name']}\n"
    caption += f"Email: {target_user_data['email'] or 'Не указан'}\n" # Убран телефон
    caption += f"\n⚠️ Фото профиля может быть неактуальным, если пользователь менял его после последнего взаимодействия с ботом."

    # Отправляем фото или текстовое сообщение
    if photo_file_id:
        await call.message.answer_photo(photo=photo_file_id, caption=caption)
    else:
        await call.message.answer(caption)

    # Предложить метод проверки (только по email, телефон отключен)
    kb = [
        [InlineKeyboardButton(text="Проверить по Email", callback_data=f"check_email_{target_user_id}")],
        # [InlineKeyboardButton(text="Проверить по SMS", callback_data=f"check_sms_{target_user_id}")], # Отключено
        [InlineKeyboardButton(text="🔄 Попросить обновить фото", callback_data=f"request_refresh_{target_user_id}")],
        # Кнопка "Назад к результатам" теперь вызывает новый обработчик
        [InlineKeyboardButton(text="⬅️ Назад к результатам", callback_data="back_to_results")]
    ]
    keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
    await call.message.answer("Выберите действие.", reply_markup=keyboard)
    # Убираем "часики" с кнопки
    try:
        await call.answer()
    except TelegramBadRequest as e:
        if "query is too old" in str(e) or "query ID is invalid" in str(e):
            print(f"Callback query expired or invalid for profile (after buttons): {e}")
        else:
            raise # Переподнимаем другие ошибки BadRequest


# --- ОБНОВЛЁННЫЙ ОБРАБОТЧИК ДЛЯ ВОЗВРАТА К РЕЗУЛЬТАТАМ ---
@router.callback_query(F.data == "back_to_results")
async def back_to_search_results(call: CallbackQuery):
    user_id = call.from_user.id
    if not is_authorized(user_id):
        await call.message.edit_text("❌ Вы не авторизованы. Пожалуйста, зарегистрируйтесь.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for back_to_results (before auth check): {e}")
            else:
                raise
        return

    # Получаем сохранённые результаты поиска из кэша
    search_cache = getattr(call.bot, 'search_results_cache', {})
    cached_data = search_cache.get(user_id)

    if not cached_data:
        await call.message.edit_text("❌ Не удалось найти сохранённые результаты поиска.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for back_to_results (no cache): {e}")
            else:
                raise
        return

    query = cached_data['query']
    search_results = cached_data['results']

    # Создать inline-клавиатуру с результатами поиска
    kb = []
    for user in search_results:
        display_name = f"{user['first_name']} {user['last_name']}".strip() or str(user['user_id'])
        # Используем callback_data для просмотра профиля
        kb.append([InlineKeyboardButton(text=display_name, callback_data=f"profile_{user['user_id']}")])

    # Добавим кнопку "Назад" для возврата к начальному состоянию
    kb.append([InlineKeyboardButton(text="❌ Отмена", callback_data="start_check_colleague")])

    keyboard = InlineKeyboardMarkup(inline_keyboard=kb)
    # Удаляем текущее сообщение (с информацией о профиле)
    try:
        await call.message.delete()
    except Exception as e:
        print(f"Ошибка удаления сообщения с профилем: {e}")
        pass

    # Отправляем новое сообщение с результатами
    await call.message.answer(f"Результаты поиска по запросу '{query}':", reply_markup=keyboard)
    # Убираем "часики" с кнопки
    try:
        await call.answer()
    except TelegramBadRequest as e:
        if "query is too old" in str(e) or "query ID is invalid" in str(e):
            print(f"Callback query expired or invalid for back_to_results (after send): {e}")
        else:
            raise # Переподнимаем другие ошибки BadRequest


# --- ОБНОВЛЁННЫЙ ОБРАБОТЧИК ДЛЯ ЗАПРОСА ОБНОВЛЕНИЯ ФОТО ---
@router.callback_query(F.data.startswith("request_refresh_"))
async def request_photo_refresh(call: CallbackQuery):
    user_id = call.from_user.id
    if not is_authorized(user_id):
        await call.message.edit_text("❌ Вы не авторизованы. Пожалуйста, зарегистрируйтесь.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for request_refresh (before auth check): {e}")
            else:
                raise
        return

    try:
        target_user_id = int(call.data.split("_")[2])
    except (ValueError, IndexError):
        await call.message.edit_text("❌ Ошибка при выборе пользователя.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for request_refresh (parsing error): {e}")
            else:
                raise
        return

    # Проверить, что выбранный пользователь существует и авторизован
    target_user_data = auth_storage.get_user_by_id(target_user_id)
    if not target_user_data:
        await call.message.edit_text("❌ Выбранный пользователь не найден или не авторизован.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for request_refresh (user not found): {e}")
            else:
                raise
        return

    # Отправить сообщение целевому пользователю с просьбой взаимодействовать
    try:
        refresh_message = f"Здравствуйте, {target_user_data['first_name']} {target_user_data['last_name']}! Пользователь {call.from_user.first_name} {call.from_user.last_name} хочет проверить вашу идентичность. Пожалуйста, нажмите /start или отправьте любое сообщение боту, чтобы обновить ваше фото профиля."
        await call.bot.send_message(target_user_id, refresh_message)
        await call.message.answer("✅ Сообщение отправлено пользователю. Попросите его взаимодействовать с ботом.")
    except Exception as e:
        print(f"Ошибка отправки сообщения пользователю {target_user_id}: {e}")
        await call.message.answer("❌ Не удалось отправить сообщение пользователю. Возможно, он заблокировал бота.")

    # Вернуться к просмотру профиля
    await show_profile(call) # Повторный вызов show_profile для обновления кнопок/сообщений при необходимости


# --- НОВАЯ КОММАНДА: Получить ID пользователя ---
@router.message(Command("get_my_id"))
async def get_my_id_cmd(message: Message):
    user_id = message.from_user.id
    chat_id = message.chat.id

    # Only respond in private chat
    if chat_id != user_id:
        return

    if not is_authorized(user_id):
        await message.answer("❌ Вы не авторизованы для использования этого бота. Обратитесь к администратору.")
        return

    await message.answer(f"Ваш User ID: <code>{user_id}</code>\nИспользуйте его, чтобы другие пользователи могли найти вас в боте.", parse_mode="HTML")



@router.callback_query(F.data.startswith("check_"))
async def initiate_verification_process(call: CallbackQuery):
    """
    Инициирует процесс проверки пользователя (отправка кода).
    Обрабатывает callback_data вида 'check_email_<target_user_id>' или 'check_sms_<target_user_id>'.
    Включает защиту от дублирования вызовов.
    """
    user_id = call.from_user.id # ID пользователя, НАЧАВШЕГО проверку
    print(f"[DEBUG] initiate_verification_process вызван для user_id {user_id},  {call.data}")

    if not is_authorized(user_id):
        await call.message.answer("❌ Вы не авторизованы. Пожалуйста, зарегистрируйтесь.")
        try:
            await call.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                print(f"Callback query expired or invalid for initiate_verification_process (before auth check): {e}")
            else:
                raise
        return

    # --- НОВАЯ ЛОГИКА: Анти-дублирование ---
    # Создаём уникальный ключ блокировки для этой операции пользователя
    lock_key = f"sending_code:{user_id}"
    # Проверяем, не выполняется ли эта операция уже
    if hasattr(call.bot, lock_key):
        # Уже отправляется, игнорируем дубликат
        print(f"[ANTI-DUPLICATE] Игнорируем дублирующий вызов initiate_verification_process для user_id {user_id}")
        try:
            await call.answer("⏳ Подождите, код уже отправляется...")
        except TelegramBadRequest:
            pass # Игнорируем ошибки ответа на callback
        return
    else:
        # Устанавливаем флаг "в процессе"
        setattr(call.bot, lock_key, True)
        print(f"[ANTI-DUPLICATE] Установлена блокировка для user_id {user_id}")

        # --- Автоматическое снятие блокировки через 10 секунд на случай ошибки ---
        async def clear_lock():
            await asyncio.sleep(10)
            if hasattr(call.bot, lock_key):
                delattr(call.bot, lock_key)
                print(f"[ANTI-DUPLICATE] Автоматически снята блокировка для user_id {user_id} (timeout)")

        asyncio.create_task(clear_lock())
        # --- КОНЕЦ АВТОМАТИЧЕСКОГО СНЯТИЯ ---
    # --- КОНЕЦ НОВОЙ ЛОГИКИ ---

    try: # Оборачиваем всю основную логику в try-finally для гарантии снятия блокировки
        data_parts = call.data.split("_")
        if len(data_parts) < 3 or data_parts[0] != "check":
            await call.message.answer("❌ Ошибка при инициализации проверки.")
            try:
                await call.answer()
            except TelegramBadRequest as e:
                if "query is too old" in str(e) or "query ID is invalid" in str(e):
                    print(f"Callback query expired or invalid for initiate_verification_process (parsing error): {e}")
                else:
                    raise
            return

        method = data_parts[1] # "email" или "sms"
        target_user_id = int(data_parts[2])

        # Проверить, что целевой пользователь существует и авторизован
        target_user_data = auth_storage.get_user_by_id(target_user_id)
        if not target_user_data:
            await call.message.answer("❌ Целевой пользователь не найден или не авторизован.")
            try:
                await call.answer()
            except TelegramBadRequest as e:
                if "query is too old" in str(e) or "query ID is invalid" in str(e):
                    print(f"Callback query expired or invalid for initiate_verification_process (target not found): {e}")
                else:
                    raise
            return

        # Получить контактные данные целевого пользователя
        # phone = None # Убрано
        email = auth_storage.get_email(target_user_id) # Только email

        if method == "email" and not email:
            await call.message.answer("❌ У выбранного коллеги нет email для проверки.")
            try:
                await call.answer()
            except TelegramBadRequest as e:
                if "query is too old" in str(e) or "query ID is invalid" in str(e):
                    print(f"Callback query expired or invalid for initiate_verification_process (no email): {e}")
                else:
                    raise
            return
        if method == "sms": # Убрано условие с phone
            await call.message.answer("❌ Проверка по SMS отключена.")
            try:
                await call.answer()
            except TelegramBadRequest as e:
                if "query is too old" in str(e) or "query ID is invalid" in str(e):
                    print(f"Callback query expired or invalid for initiate_verification_process (sms disabled): {e}")
                else:
                    raise
            return
        # if method == "sms" and not phone: # Убрано

        # --- НОВАЯ ЛОГИКА: Проверка состояния ---
        # Проверим, не начата ли уже проверка для этого пользователя с этим коллегой
        if not hasattr(call.bot, 'verification_states'):
            call.bot.verification_states = {}
        current_state = call.bot.verification_states.get(user_id)

        # Если проверка уже идёт с *другим* коллегой, или уже *отправлен* код с *этим* коллегой, не запускаем снова
        if current_state and current_state.get("target_id") == target_user_id:
            if current_state.get("code_sent"):
                # Код уже отправлен, просто уведомим
                new_message_text = f"✅ Код уже отправлен на email коллеги {target_user_data['first_name']} {target_user_data['last_name']}.\n\nПопросите его прислать вам код.\nВведите его здесь:"
                try:
                    await call.message.edit_text(new_message_text)
                except TelegramBadRequest as e:
                    if "message is not modified" in str(e):
                        try:
                            await call.answer()
                        except TelegramBadRequest as e2:
                            if "query is too old" in str(e2) or "query ID is invalid" in str(e2):
                                print(f"Callback query expired or invalid for initiate_verification_process (code sent - edit same msg): {e2}")
                            else:
                                raise # Переподнимаем другие ошибки BadRequest
                        return
                    else:
                        raise
                # Убираем "часики" с кнопки
                try:
                    await call.answer()
                except TelegramBadRequest as e:
                    if "query is too old" in str(e) or "query ID is invalid" in str(e):
                        print(f"Callback query expired or invalid for initiate_verification_process (code sent - final answer): {e}")
                    else:
                        raise # Переподнимаем другие ошибки BadRequest
                # --- ВАЖНО: Снимаем блокировку ---
                if hasattr(call.bot, lock_key):
                    delattr(call.bot, lock_key)
                    print(f"[ANTI-DUPLICATE] Снята блокировка для user_id {user_id} (код уже был отправлен)")
                return # Выходим, не отправляя код снова
            # Если код НЕ отправлен, но состояние начато, можно обновить метод и попытаться отправить
            # (или игнорировать, если метод тот же - но для простоты, обновим и отправим)
        # Если проверка идёт с *другим* коллегой, сбросим состояние и продолжим
        # (Это сбросит старый процесс проверки)
        # Или если проверка не начата, просто продолжим

        # --- ДОБАВЛЕНА ЗАДЕРЖКА ---
        await asyncio.sleep(0.15) # Небольшая задержка перед отправкой

        # --- ГЕНЕРАЦИЯ И ОТПРАВКА КОДА ---
        # Generate a simple numeric code
        code = f"{secrets.randbelow(900000) + 100000:06d}" # 6-digit code

        # --- ИЗМЕНЕНИЕ: Получаем данные инициатора, включая username ---
        requester_user_data = auth_storage.get_user_by_id(user_id) # user_id - это ID того, кто НАЧАЛ проверку
        if requester_user_data:
            requester_name = f"{requester_user_data.get('first_name', '')} {requester_user_data.get('last_name', '')}".strip()
            if not requester_name:
                requester_name = f"ID: {user_id}"
        else:
            requester_name = f"ID: {user_id}" # На всякий случай
        requester_username = call.from_user.username # <-- Получаем username

        # Отправить код целевому пользователю
        success = False
        if method == "email":
            # --- ИЗМЕНЕНИЕ: Передаем requester_username в send_email_code ---
            success = send_email_code(email, code, requester_name, user_id, requester_username)
        # elif method == "sms": # Убрано

        if success:
            # --- ИЗМЕНЕНИЕ: Сохранить код и ВРЕМЯ ЕГО СОЗДАНИЯ ---
            # Сохранить код и timestamp в боте (в памяти, для простоты в памяти)
            if not hasattr(call.bot, 'verification_codes'):
                call.bot.verification_codes = {}
            # ВАЖНО: Сохраняем словарь с кодом, временем создания и информацией об инициаторе
            call.bot.verification_codes[user_id] = {
                "target_id": target_user_id,
                "code": code,
                "timestamp": time.time(), # <-- Добавлено время создания
                "requester_id": user_id,    # <-- Добавлено
                "requester_name": requester_name, # <-- Добавлено
                "requester_username": requester_username # <-- Добавлено
            }

            # Сохранить состояние проверки
            call.bot.verification_states[user_id] = {"target_id": target_user_id, "code_sent": True}

            # Новое сообщение с просьбой ввести код
            new_message_text = f"✅ Код отправлен на email коллеги {target_user_data['first_name']} {target_user_data['last_name']}.\n\nПопросите его прислать вам код.\nВведите его здесь:"

            # Редактируем сообщение на приглашение ввода кода (без клавиатуры)
            # Оборачиваем в try-except для перехвата TelegramBadRequest
            try:
                await call.message.edit_text(new_message_text)
            except TelegramBadRequest as e:
                if "message is not modified" in str(e):
                    # Если сообщение не изменилось, просто уведомим пользователя
                    try:
                        await call.answer()
                    except TelegramBadRequest as e2:
                        if "query is too old" in str(e2) or "query ID is invalid" in str(e2):
                            print(f"Callback query expired or invalid for initiate_verification_process (new code - edit same msg): {e2}")
                        else:
                            raise # Переподнимаем другие ошибки BadRequest
                    # --- ВАЖНО: Снимаем блокировку ---
                    if hasattr(call.bot, lock_key):
                        delattr(call.bot, lock_key)
                        print(f"[ANTI-DUPLICATE] Снята блокировка для user_id {user_id} (сообщение не изменилось)")
                    return # Важно: выходим из функции, чтобы не устанавливать состояние дважды
                else:
                    # Если другая ошибка BadRequest, переподнимаем её
                    raise

            # Set state to expect the code (уже установлено выше)
            user_states[user_id] = "verification_code_check" # Используем наш словарь
            # Убираем "часики" с кнопки
            try:
                await call.answer()
            except TelegramBadRequest as e:
                if "query is too old" in str(e) or "query ID is invalid" in str(e):
                    print(f"Callback query expired or invalid for initiate_verification_process (after send - final answer): {e}")
                else:
                    raise # Переподнимаем другие ошибки BadRequest
            # --- ВАЖНО: Снимаем блокировку ---
            if hasattr(call.bot, lock_key):
                delattr(call.bot, lock_key)
                print(f"[ANTI-DUPLICATE] Снята блокировка для user_id {user_id} (код успешно отправлен)")
        else:
            # Очистим состояние, так как отправка не удалась
            call.bot.verification_states.pop(user_id, None) # Удаляем ключ, если он был
            if user_id in user_states: # Удаляем наше состояние
                del user_states[user_id]

            # Отправляем сообщение об ошибке (редактируя текущее)
            error_text = "❌ Не удалось отправить код проверки. Попробуйте позже или обратитесь к администратору."

            # Оборачиваем в try-except для перехвата TelegramBadRequest
            try:
                await call.message.edit_text(error_text)
            except TelegramBadRequest as e:
                if "message is not modified" in str(e):
                    # Если сообщение не изменилось, просто уведомим пользователя
                    try:
                        await call.answer()
                    except TelegramBadRequest as e2:
                        if "query is too old" in str(e2) or "query ID is invalid" in str(e2):
                            print(f"Callback query expired or invalid for initiate_verification_process (error - edit same msg): {e2}")
                        else:
                            raise # Переподнимаем другие ошибки BadRequest
                    # --- ВАЖНО: Снимаем блокировку ---
                    if hasattr(call.bot, lock_key):
                        delattr(call.bot, lock_key)
                        print(f"[ANTI-DUPLICATE] Снята блокировка для user_id {user_id} (ошибка отправки, сообщение не изменилось)")
                    return # Важно: выходим из функции
                else:
                    # Если другая ошибка BadRequest, переподнимаем её
                    raise
            # Убираем "часики" с кнопки
            try:
                await call.answer()
            except TelegramBadRequest as e:
                if "query is too old" in str(e) or "query ID is invalid" in str(e):
                    print(f"Callback query expired or invalid for initiate_verification_process (after error - final answer): {e}")
                else:
                    raise # Переподнимаем другие ошибки BadRequest
            # --- ВАЖНО: Снимаем блокировку ---
            if hasattr(call.bot, lock_key):
                delattr(call.bot, lock_key)
                print(f"[ANTI-DUPLICATE] Снята блокировка для user_id {user_id} (ошибка отправки)")

    finally:
        # --- ГАРАНТИРОВАННОЕ СНЯТИЕ БЛОКИРОВКИ в случае любой ошибки внутри try ---
        # Это важно, если, например, возникнет исключение до достижения return или явного delattr выше.
        # Блокировка будет снята автоматически через 10 сек, но это страховка на случай преждевременного выхода.
        if hasattr(call.bot, lock_key):
            delattr(call.bot, lock_key)
            print(f"[ANTI-DUPLICATE] Гарантированно снята блокировка для user_id {user_id} (в блоке finally)")
