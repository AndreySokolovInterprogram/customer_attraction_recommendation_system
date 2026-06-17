import os
import httpx
import yt_dlp
from google import genai
from google.genai import types
from core.config import config

# Инициализация клиента
api_key = config.gemini_api_key or os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key)


def download_video_from_url(url: str, output_filename: str = "https://vk.com/video-226175079_456239706") -> str:
    """
    Скачивает видео по ссылке с помощью yt-dlp.
    """
    print(f"[{url}] Начинаем загрузку видео из сети...")

    ydl_opts = {
        'outtmpl': output_filename,
        'format': 'best[ext=mp4]/best',
        'quiet': True,  # Скрываем лишние логи скачивания
        'no_warnings': True
    }

    try:
        if os.path.exists(output_filename):
            os.remove(output_filename)

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        if os.path.exists(output_filename):
            print(f"[Успех] Видео сохранено: {output_filename}")
            return output_filename
        else:
            return None

    except Exception as e:
        print(f"[Ошибка] Сбой скачивания видео: {e}")
        return None


def estimate_tokens(prompt_parts: list) -> int:
    """
    Паттерн Proxy-оценки: используем gemini-2.5-flash для подсчета токенов,
    так как специализированные модели эмбеддингов могут блокировать этот метод.
    """
    proxy_model = "gemini-3.5-flash"
    try:
        print(f"Подсчет токенов контента (используем {proxy_model} как оценщик)...")
        token_info = client.models.count_tokens(
            model=proxy_model,
            contents=prompt_parts
        )
        return token_info.total_tokens
    except Exception as e:
        print(f"[Внимание] Не удалось подсчитать токены: {e}")
        return 0


def generate_full_multimodal_embedding(text=None, image_url=None, vk_video_url=None):
    # Модель для эмбеддингов
    target_model_id = "gemini-embedding-2"

    if text:
        prompt_parts = [
            types.Part.from_text(text=text)
        ]
    else:
        prompt_parts = []

    # 1. Подготовка фото
    if image_url:
        image_url = image_url
        print("Загрузка изображения в память...")
        image_data = httpx.get(image_url).content
        prompt_parts.append(types.Part.from_bytes(data=image_data, mime_type="image/jpeg"))
    else:
        image_data = None


    # 2. Подготовка видео (скачиваем на диск)
    if vk_video_url:
        vk_video_url = vk_video_url
        local_video_path = download_video_from_url(vk_video_url, "temp_vk_video.mp4")

        if not local_video_path:
            print("Прерывание: Не удалось получить видеофайл.")
            return None

        # Читаем видеофайл
        with open(local_video_path, "rb") as f:
            video_data = f.read()
        prompt_parts.append(types.Part.from_bytes(data=video_data, mime_type="video/mp4"))

    else:
        video_data = None

    # 3. Формируем единый мультимодальный пакет
    prompt_parts = [
        types.Part.from_text(text=text),
        types.Part.from_bytes(data=image_data, mime_type="image/jpeg"),
        types.Part.from_bytes(data=video_data, mime_type="video/mp4")
    ]

    # --- 4. ПОДСЧЕТ ТОКЕНОВ ---
    total_tokens = estimate_tokens(prompt_parts)
    if total_tokens > 0:
        print(f"\n====================================")
        print(f"📊 СТАТИСТИКА РАСХОДА ТОКЕНОВ:")
        print(f"Общий объем пакета: {total_tokens} токенов")
        print(f"====================================\n")

    # 5. Генерация вектора
    print(f"Отправка запроса на эмбеддинг в {target_model_id}...")

    try:
        result = client.models.embed_content(
            model=target_model_id,
            contents=prompt_parts,
            config=types.EmbedContentConfig(
                output_dimensionality=768
            )
        )

        if result.embeddings:
            embedding_values = result.embeddings[0].values
            print(f"✅ Успех! Создан вектор размерностью: {len(embedding_values)}")
            print(f"Фрагмент: {embedding_values[:4]}...\n")

            # Очистка диска от временного видеофайла
            os.remove(local_video_path)
            print("Временный файл temp_vk_video.mp4 удален.")

            return embedding_values

    except Exception as e:
        print(f"❌ Ошибка API при генерации вектора: {e}")
        return None


if __name__ == "__main__":
    image = "https://sun9-29.userapi.com/s/v1/ig2/tA-px20K8GksJzEnndiD21-X5PfElPTSp3g7i1mHbK3uvM3OfwNzeCAk2_h1dRPTRaKdOCBOIxxMaWXvgx6jsLof.jpg?quality=95&as=32x31,48x47,72x71,108x106,160x157,240x235,360x353,480x471,540x530,640x628,694x681&from=bu&cs=694x0"
    video = "https://vk.com/video-226175079_456239706"
    text = "Рекламный ролик и изображение Суши Fan"
    vector = generate_full_multimodal_embedding(text=text, image_url=image, vk_video_url=video)