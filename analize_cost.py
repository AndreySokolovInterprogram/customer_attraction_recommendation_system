import os
import httpx
import yt_dlp
from google import genai
from google.genai import types
from core.config import config

# Инициализация клиента
api_key = config.gemini_api_key or os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key)
TARGET_MODEL = "gemini-embedding-2"


def get_video_info_and_download(url: str, output_filename: str = "vk_video.mp4"):
    """
    Скачивает видео и одновременно извлекает его точную длительность в секундах,
    что критически важно для расчета стоимости API.
    """
    print(f"[{url}] Анализ метаданных и загрузка видео...")
    ydl_opts = {
        'outtmpl': output_filename,
        'format': 'best[ext=mp4]/best',
        'quiet': True,
        'no_warnings': True
    }

    try:
        if os.path.exists(output_filename):
            os.remove(output_filename)

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            # extract_info с download=True и скачает файл, и вернет полный словарь данных
            info = ydl.extract_info(url, download=True)
            duration_seconds = info.get('duration', 0)

        if os.path.exists(output_filename):
            print(f"[Успех] Видео сохранено. Хронометраж: {duration_seconds} сек.")
            return output_filename, duration_seconds
        else:
            return None, 0

    except Exception as e:
        print(f"[Ошибка] Сбой обработки видео: {e}")
        return None, 0


def analyze_tokens_and_calculate_cost():
    # 1. Текстовая модальность (Биллинг идет по символам)
    text_content = "Рекламный ролик и изображение Суши Fan"
    text_chars = len(text_content)

    # 2. Изображение (Биллинг идет поштучно)
    image_url = "https://sun9-29.userapi.com/s/v1/ig2/tA-px20K8GksJzEnndiD21-X5PfElPTSp3g7i1mHbK3uvM3OfwNzeCAk2_h1dRPTRaKdOCBOIxxMaWXvgx6jsLof.jpg?quality=95&as=32x31,48x47,72x71,108x106,160x157,240x235,360x353,480x471,540x530,640x628,694x681&from=bu&cs=694x0"
    print("Загрузка изображения в память...")
    image_data = httpx.get(image_url).content
    image_count = 1

    # 3. Видео (Биллинг идет посекундно)
    vk_video_url = "https://vk.com/video-226175079_456239706"
    local_video_path, video_duration = get_video_info_and_download(vk_video_url, "temp_vk_video.mp4")

    if not local_video_path:
        print("Прерывание: Не удалось получить медиафайл.")
        return

    with open(local_video_path, "rb") as f:
        video_data = f.read()

    # 4. Формируем единый мультимодальный пакет для API
    prompt_parts = [
        types.Part.from_text(text=text_content),
        types.Part.from_bytes(data=image_data, mime_type="image/jpeg"),
        types.Part.from_bytes(data=video_data, mime_type="video/mp4")
    ]

    # --- ШАГ А: ПОДСЧЕТ ТОКЕНОВ НАПРЯМУЮ ЧЕРЕЗ GEMINI-EMBEDDING-2 ---
    print(f"\nЗапрашиваем количество токенов напрямую у модели {TARGET_MODEL}...")
    try:
        token_response = client.models.count_tokens(
            model=TARGET_MODEL,
            contents=prompt_parts
        )
        total_tokens = token_response.total_tokens
    except Exception as e:
        print(f"Ошибка API при подсчете токенов: {e}")
        total_tokens = "Ошибка получения (модель может блокировать метод в вашем регионе/уровне доступа)"

    # --- ШАГ Б: РАСЧЕТ РЕАЛЬНОЙ СТОИМОСТИ (БИЛЛИНГ GOOGLE) ---
    # Цены взяты из актуальной сетки Google Multimodal API (усредненные базовые тарифы)
    # Актуально для понимания порядка цен на масштабе.
    RATE_VIDEO_PER_SEC = 0.000020
    RATE_IMAGE_PER_PIECE = 0.000025
    RATE_TEXT_PER_1K_CHARS = 0.000025

    cost_video = video_duration * RATE_VIDEO_PER_SEC
    cost_image = image_count * RATE_IMAGE_PER_PIECE
    cost_text = (text_chars / 1000) * RATE_TEXT_PER_1K_CHARS
    total_cost = cost_video + cost_image + cost_text

    # Вывод полного отчета
    print(f"\n=======================================================")
    print(f"📊 АНАЛИТИКА: НАГРУЗКА И СТОИМОСТЬ ({TARGET_MODEL})")
    print(f"=======================================================")
    print(f"Количество токенов (влияет только на квоту TPM): {total_tokens}")
    print(f"---")
    print(f"Факторы тарификации (расчет реальных денег):")
    print(f"1. Видео ({video_duration} сек) = ${cost_video:.6f}")
    print(f"2. Картинки ({image_count} шт) = ${cost_image:.6f}")
    print(f"3. Текст ({text_chars} символов) = ${cost_text:.6f}")
    print(f"---")
    print(f"Итоговая примерная стоимость 1 запроса: ${total_cost:.6f}")
    print(f"Стоимость 1000 таких запросов: ${(total_cost * 1000):.4f}")
    print(f"=======================================================\n")

    # 5. Очистка диска
    os.remove(local_video_path)
    print("Временный файл temp_vk_video.mp4 удален с жесткого диска.")


if __name__ == "__main__":
    analyze_tokens_and_calculate_cost()