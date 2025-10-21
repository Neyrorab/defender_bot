import sqlite3
import os

class AuthStorage:
    def __init__(self, db_file):
        self.db_file = db_file
        self.init_db()

    def init_db(self):
        conn = sqlite3.connect(self.db_file)
        cursor = conn.cursor()
        # Убираем phone из таблицы, так как он не используется для проверки
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                last_name TEXT,
                email TEXT,
                is_verified INTEGER DEFAULT 0 -- 0 = не верифицирован, 1 = верифицирован
            )
        """)
        conn.commit()
        conn.close()

    def add_user_to_db(self, user_id, first_name, last_name, email): # Убран phone
        """Только администратор (вручную) добавляет записи в базу. Бот не регистрирует."""
        conn = sqlite3.connect(self.db_file)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO users (user_id, first_name, last_name, email, is_verified)
            VALUES (?, ?, ?, ?, 0)
        """, (user_id, first_name, last_name, email))
        conn.commit()
        conn.close()

    def get_user(self, user_id):
        conn = sqlite3.connect(self.db_file)
        cursor = conn.cursor()
        cursor.execute("SELECT first_name, last_name, email, is_verified FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        if result:
            return {
                "first_name": result[0],
                "last_name": result[1],
                "email": result[2],
                "is_verified": bool(result[3])
            }
        return None

    def is_authorized(self, user_id):
        user_data = self.get_user(user_id)
        return user_data is not None

    # def get_phone_or_email(self, user_id): # Убрано, так как телефон не используется
    #     user_data = self.get_user(user_id)
    #     if user_data:
    #         return user_data["phone"], user_data["email"]
    #     return None, None

    def get_email(self, user_id): # Новый метод для получения только email
        """Получить email для верификации."""
        user_data = self.get_user(user_id)
        if user_data:
            return user_data["email"]
        return None

    def get_all_users_for_search(self):
        """Получить всех пользователей для поиска (имя, фамилия, user_id)."""
        conn = sqlite3.connect(self.db_file)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id, first_name, last_name FROM users")
        results = cursor.fetchall()
        conn.close()
        return [{"user_id": r[0], "first_name": r[1], "last_name": r[2]} for r in results]

    def search_users(self, query):
        """Поиск пользователей по first_name, last_name или user_id."""
        conn = sqlite3.connect(self.db_file)
        cursor = conn.cursor()
        # Используем LOWER для нечувствительности к регистру
        # Ищем по first_name ИЛИ last_name ИЛИ user_id (как текст)
        search_query = f"%{query}%"
        cursor.execute("""
            SELECT user_id, first_name, last_name
            FROM users
            WHERE LOWER(first_name) LIKE LOWER(?) OR LOWER(last_name) LIKE LOWER(?) OR user_id LIKE ?
        """, (search_query, search_query, search_query))
        results = cursor.fetchall()
        conn.close()
        return [{"user_id": r[0], "first_name": r[1], "last_name": r[2]} for r in results]

    def get_user_by_id(self, user_id): # Универсальный метод
        return self.get_user(user_id)
