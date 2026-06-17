# VK Parser

Минималистичный и производительный парсер данных ВКонтакте на Python с ротацией токенов, автоматическим сохранением состояния и СУБД PostgreSQL.

## Быстрый старт

### 1. Установка зависимостей
```bash
pip install -r requirements.txt
```

### 2. Настройка конфигурации
1. Скопируйте шаблон секретов: `cp config/.env.example config/.env`.
2. Заполните `config/.env` (токены VK, пароль к БД PostgreSQL, ключ Gemini API).
3. Несекретные параметры (таймауты, лимиты, батчи) находятся в [settings.json](file:///c:/data/vk_posts/config/settings.json) и отслеживаются Git.

### 3. Инициализация и запуск
```bash
python main.py init-db                     # Создать таблицы в БД
python main.py init-groups --ids 123,456   # Добавить ID групп для парсинга
python main.py collect-posts               # Начать сбор постов
```

---

## Команды CLI

| Категория | Команда | Описание |
|---|---|---|
| **Сбор данных** | `collect-groups` | Сбор информации о группах |
| | `collect-members` | Сбор участников сообществ |
| | `collect-posts` | Сбор постов сообществ |
| | `collect-user-posts` | Сбор постов со стен пользователей |
| | `enrich-profiles` | Сбор подробных профилей пользователей |
| **Аналитика** | `stats` | Статистика по таблицам БД |
| **Очистка** | `cleanup-posts --months N` | Удалить посты старше N месяцев |
| | `cleanup-groups --deactivated` | Удалить заблокированные группы |
| | `vacuum` | Оптимизация дискового пространства БД |

---

## Тестирование

Система поддерживает изолированную тестовую среду (схема `test_clustering_article`):

```bash
# 1. Переключиться на тест и инициализировать БД
python tests/switch_to_test.py test
python main.py init-db

# 2. Запустить цикл тестов
python main.py test

# 3. Вернуться на production
python tests/switch_to_test.py production
```

> [!WARNING]
> Тестовая схема полностью изолирована. Не используйте ее для рабочих данных.
