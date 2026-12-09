# AlertGuard API

**Курсова робота:** власний API-сервіс моніторингу повітряних тривог та критичних об'єктів.  
**Виконав:** Владислав Мирончук, група КІСК-11.

## Архітектура та технології

- **Backend:** Python 3, FastAPI, Uvicorn (`127.0.0.1:5001`), HTTPX
- **База даних:** SQLite (`api_keys`, `watchlist`, `request_logs`)
- **Зовнішнє джерело даних:** офіційне API повітряних тривог України (`api.ukrainealarm.com/api/v3`) із багаторівневим кешуванням та fallback-обробкою збоїв
- **Frontend:** односторінковий SOC-дашборд (`app/frontend/index.html`, розгортається в `/var/www/html/index.html`) із підтримкою CRUD, інспектора регіонів та API-консолі
- **Інфраструктура:** Ubuntu VPS, зворотний проксі Nginx, HTTPS (Let's Encrypt), фонова служба `systemd` (`alert-guard.service`)
- **Адреса вебзастосунку:** `https://vladyslav-myronchuk.politechlinux.webuniverseua.com`
- **Адреса API:** `https://api.vladyslav-myronchuk.politechlinux.webuniverseua.com`

---

## Карта ендпоінтів

### 1. Службові ендпоінти (публічні, без `X-API-Key`)

| Метод | Шлях | Опис |
| :--- | :--- | :--- |
| `GET` | `/health` | Стан сервісу, перевірка підключення до SQLite та наявності зовнішнього токена |
| `GET` | `/version` | Статична версія застосунку та автоматичний короткий хеш коміту з Git |
| `GET` | `/docs` | Інтерактивна документація Swagger UI (OpenAPI) |

### 2. Основні ендпоінти (потребують заголовок `X-API-Key`)

| Метод | Шлях | Опис |
| :--- | :--- | :--- |
| `GET` | `/me` | Перевірка дійсності API-ключа та отримання імені його власника |
| `POST` | `/watchlist` | Додавання нового об'єкта спостереження в базу SQLite |
| `GET` | `/watchlist` | Отримання списку всіх об'єктів (з фільтрацією за `priority`) |
| `GET` | `/watchlist/status` | Зведена перевірка всіх збережених об'єктів на наявність активної тривоги |
| `GET` | `/watchlist/{item_id}` | Отримання інформації про конкретний об'єкт за його `id` |
| `PUT` | `/watchlist/{item_id}` | Оновлення параметрів об'єкта спостереження |
| `DELETE` | `/watchlist/{item_id}` | Видалення об'єкта спостереження |
| `GET` | `/regions` | Довідник регіонів та громад України (кешується на 1 годину) |
| `GET` | `/alerts/active` | Список усіх активних повітряних тривог у реальному часі |
| `GET` | `/alerts/region/{region_id}` | Поточний статус тривоги для конкретного `region_id` |
| `GET` | `/alerts/history/{region_id}` | Історія останніх 25 тривог обраного регіону |
| `GET` | `/alerts/sync-status` | Перевірка індексу останньої дії (`lastActionIndex`) |
| `GET` | `/logs` | Журнал звернень до API (власник ключа, метод, шлях, HTTP-код, час) |

---

## Безпека та надійність

1. **Автентифікація (`401 Unauthorized`):** усі основні ендпоінти захищені залежністю `verify_api_key`, яка перевіряє заголовок `X-API-Key` у таблиці `api_keys`.
2. **Rate Limiting (`429 Too Many Requests`):** реалізовано обмежувач частоти запитів за алгоритмом ковзного вікна (не більше `RATE_LIMIT_PER_MINUTE` запитів за 60 секунд для кожного ключа).
3. **Відмовостійкість:** оперативні запити до зовнішнього API кешуються на 15 секунд (довідник регіонів — на 1 годину), а при таймауті або перевищенні лімітів зовнішнього шлюзу сервіс повертає останній валідний знімок із кешу або відповідь `502 Bad Gateway` / `504 Gateway Timeout`.

---

## Локальний запуск

```bash
python -m venv venv
source venv/bin/activate  # або .\venv\Scripts\Activate.ps1 у Windows
pip install -r requirements.txt
cp .env.example .env      # вкажіть свій UKRAINE_ALARM_TOKEN
uvicorn app.main:app --reload --port 5001