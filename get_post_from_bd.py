from bd_connect import get_connection
from test_transaction import generate_full_multimodal_embedding

def get_posts(limit=None, offset=None, order_by="id", order_dir="DESC"):
    """
    Получает данные из таблицы posts.

    Параметры:
        limit — максимальное количество записей
        offset — смещение (для пагинации)
        order_by — столбец для сортировки (по умолчанию "id")
        order_dir — направление сортировки: "ASC" или "DESC"

    Возвращает список словарей или None при ошибке.
    """
    connection = get_connection()
    if not connection:
        return None

    try:
        with connection.cursor() as cursor:
            # Безопасная сортировка: проверяем допустимые значения
            allowed_columns = {"id", "created_at", "updated_at", "title", "content", "author_id"}
            if order_by not in allowed_columns:
                order_by = "id"

            order_dir = "DESC" if order_dir.upper() != "ASC" else "ASC"

            query = f"SELECT * FROM posts"
            params = []

            if limit is not None:
                query += " LIMIT %s"
                params.append(limit)
            if offset is not None:
                query += " OFFSET %s"
                params.append(offset)

            cursor.execute(query, params)

            # Получаем имена столбцов
            columns = [desc[0] for desc in cursor.description]

            # Преобразуем в список словарей
            rows = cursor.fetchall()
            result = [dict(zip(columns, row)) for row in rows]

            return result

    except Exception as _ex:
        print("❌ Ошибка при получении данных:", _ex)
        return None

    finally:
        connection.close()

# Только 10 последних
posts = get_posts(limit=3)
for post in posts:
    print(post)
    generate_full_multimodal_embedding(text=post["text"], image_url=post["photo_urls"], vk_video_url=post["video_urls"])