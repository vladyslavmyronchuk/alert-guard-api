#  AlertGuard API

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-3-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Nginx](https://img.shields.io/badge/Nginx-Reverse_Proxy-009639?style=flat-square&logo=nginx&logoColor=white)
![Status](https://img.shields.io/badge/Status-Production_Ready-success?style=flat-square)

**AlertGuard SOC** — це REST API сервіс та інтерактивний вебдашборд для оперативного моніторингу повітряних тривог, обліку критичних об'єктів інфраструктури та автоматичної звірки їхнього статусу в реальному часі через зовнішній шлюз **UkraineAlarm API v3**.

* **Виконав:** Мирончук Владислав Олександрович, група **КІСК-11**
* **Репозиторій:** `https://github.com/vladyslavmyronchuk/alert-guard-api`

---

## 1. Адреси розгорнутого проєкту

| Компонент | URL-адреса | Призначення |
| :--- | :--- | :--- |
| **Вебдашборд (SOC UI)** | `https://vladyslav-myronchuk.politechlinux.webuniverseua.com/` | Керування об'єктами, перегляд тривог, довідник регіонів, аудит |
| **REST API (Base URL)** | `https://api.vladyslav-myronchuk.politechlinux.webuniverseua.com` | Програмний інтерфейс взаємодії (JSON) |
| **Swagger UI (Docs)** | `https://api.vladyslav-myronchuk.politechlinux.webuniverseua.com/docs` | Інтерактивна OpenAPI-документація та тестування запитів |

---

## 2. Архітектура та технологічний стек

```text
Клієнт (Браузер / cURL)
        │
        ▼  HTTPS (TLS / Let's Encrypt, порт 443)
┌───────────────────────────────────────────────────────────────┐
│                      Nginx Reverse Proxy                      │
├───────────────────────────────┬───────────────────────────────┤
│ vladyslav-myronchuk...com/    │ api.vladyslav-myronchuk...com │
│ Статичний фронтенд            │ Проксіювання на 127.0.0.1:5001│
│ (/var/www/html/index.html)    │                               │
└───────────────────────────────┴───────────────┬───────────────┘
                                                │
                                                ▼
                                ┌───────────────────────────────┐
                                │    FastAPI + Uvicorn (:5001)  │
                                │     (alert-guard.service)     │
                                └───────┬───────────────┬───────┘
                                        │               │
                        ┌───────────────┘               └───────────────┐
                        ▼                                               ▼
        ┌───────────────────────────────┐               ┌───────────────────────────────┐
        │       SQLite3 Database        │               │     UkraineAlarm API v3       │
        │       (alert_guard.db)        │               │   (api.ukrainealarm.com)      │
        │ • api_keys                    │               │ • Активні тривоги (кеш 30с) │
        │ • watchlist                   │               │ • Довідник регіонів (кеш 1г)│
        │ • request_logs                │               │ • Fallback при збоях мережі │
        └───────────────────────────────┘               └───────────────────────────────┘
```

### Ключові технології
* **Backend:** Python 3, FastAPI, Uvicorn, Pydantic v2, HTTPX (асинхронні запити), `python-dotenv`.
* **База даних:** SQLite (`alert_guard.db`) — легка вбудована реляційна БД із 3 таблицями (`api_keys`, `watchlist`, `request_logs`).
* **Інтеграція та кешування:** Клієнт `UkraineAlarm API v3` із дворівневим TTL-кешуванням у пам'яті (`30 сек` для оперативних тривог, `3600 сек` для довідника громад і областей) та механізмом `stale_cache` (віддача останніх валідних даних при таймаутах чи HTTP 429 від зовнішнього сервера).
* **Frontend:** Чистий HTML5, CSS3 та Vanilla JavaScript (SPA без важких фреймворків) із вбудованим пошуком регіонів, автооновленням статусів і живою API-консоллю.
* **DevOps / Інфраструктура:** Ubuntu Server VPS, фоновий сервіс `systemd` (`alert-guard.service`), зворотний проксі Nginx, автоматичний HTTPS через Certbot (Let's Encrypt).

---

## 3. Структура репозиторію

```text
alert-guard-api/
├── app/
│   ├── main.py             # Точка входу FastAPI, маршрути, CORS, middleware логування
│   ├── database.py         # Підключення до SQLite, створення таблиць та початкових ключів
│   ├── schemas.py          # Pydantic-моделі валідації запитів та серіалізації відповідей
│   ├── alarm_client.py     # Асинхронний клієнт UkraineAlarm API v3 з кешем та fallback
│   ├── security.py         # Автентифікація за X-API-Key, Rate Limiter та аудит запитів
│   └── frontend/
│       └── index.html      # Односторінковий вебдашборд моніторингу
├── requirements.txt        # Список Python-залежностей
├── .env.example            # Шаблон конфігурації змінних середовища
└── README.md               # Документація проєкту
```

---

## 4. Механізми безпеки та аудиту

1. **Автентифікація за API-ключем (`X-API-Key`):**
   * Усі основні маршрути вимагають передачі заголовка `X-API-Key`.
   * При відсутності ключа або передачі неактивного/невірного ключа сервер повертає статус `401 Unauthorized`.
2. **Публічні службові маршрути (без авторизації):**
   * `/health`, `/version`, `/docs`, `/openapi.json`, `/redoc`.
3. **Захист від перевантаження (Rate Limiting):**
   * Реалізовано алгоритм ковзного вікна (*Sliding Window*): максимум **30 запитів за 60 секунд** на один API-ключ (значення налаштовується через `RATE_LIMIT_PER_MINUTE`).
   * При перевищенні ліміту API повертає `429 Too Many Requests` із заголовком `Retry-After: 60`.
4. **Журнал аудиту (`request_logs`):**
   * Проміжне ПЗ (`@app.middleware("http")`) фіксує кожен захищений HTTP-запит у SQLite: ім'я власника ключа, HTTP-метод, шлях ендпоінта, статус-код відповіді та точний час у форматі UTC.
5. **Політика CORS:**
   * Налаштовано `CORSMiddleware` для безпечної взаємодії фронтенду на основному домені з API на субдомені `api.*`.

---

## 5. Специфікація API Endpoints

### Службові та автентифікація (`Service` / `Auth`)

| Метод | Ендпоінт | Ключ | Опис |
| :--- | :--- | :---: | :--- |
| `GET` | `/health` | Ні | Перевірка працездатності API, підключення до БД та наявності токена |
| `GET` | `/version` | Ні | Поточна версія застосунку та короткий хеш коміту з Git |
| `GET` | `/me` | Так | Перевірка валідності переданого `X-API-Key` та дані власника |

### Керування об'єктами моніторингу (`Watchlist`)

| Метод | Ендпоінт | Ключ | Опис |
| :--- | :--- | :---: | :--- |
| `POST` | `/watchlist` | Так | Створити новий об'єкт моніторингу (`name`, `region_id`, `priority`, `note`) |
| `GET` | `/watchlist` | Так | Отримати список об'єктів (опціональний фільтр `?priority=high\|medium\|low`) |
| `GET` | `/watchlist/status` | Так | Звірити всі об'єкти з БД з поточними тривогами по Україні |
| `GET` | `/watchlist/{item_id}` | Так | Отримати детальну інформацію про об'єкт за його `id` |
| `PUT` | `/watchlist/{item_id}` | Так | Повністю оновити параметри існуючого об'єкта |
| `DELETE` | `/watchlist/{item_id}` | Так | Видалити об'єкт моніторингу з бази даних |

### Інтеграція з UkraineAlarm v3 (`Alerts`)

| Метод | Ендпоінт | Ключ | Опис |
| :--- | :--- | :---: | :--- |
| `GET` | `/regions` | Так | Довідник областей, районів і громад України (параметр `?force_refresh=true`) |
| `GET` | `/alerts/active` | Так | Загальна кількість та перелік усіх активних тривог по країні |
| `GET` | `/alerts/region/{region_id}` | Так | Стан тривоги для конкретного регіону або територіальної громади |
| `GET` | `/alerts/sync-status` | Так | Індекс останньої зміни стану тривог (`lastActionIndex`) із зовнішнього API |

### Аудит (`Audit`)

| Метод | Ендпоінт | Ключ | Опис |
| :--- | :--- | :---: | :--- |
| `GET` | `/logs` | Так | Останні записи журналу звернень до API (`?limit=50`, від 1 до 200) |

---

## 6. Локальне розгортання та запуск

```bash
# 1. Клонування репозиторію
git clone https://github.com/vladyslavmyronchuk/alert-guard-api.git
cd alert-guard-api

# 2. Створення та активація віртуального середовища
python3 -m venv .venv
source .venv/bin/activate          # Linux / macOS
# .\.venv\Scripts\Activate.ps1     # Windows PowerShell

# 3. Встановлення залежностей
pip install -r requirements.txt
```

Створіть файл `.env` у кореневій директорії проєкту:

```env
UKRAINE_ALARM_TOKEN=ваш_токен_ukrainealarm
APP_VERSION=1.0.0
RATE_LIMIT_PER_MINUTE=30
DB_PATH=alert_guard.db
```

Запуск вебсервера:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 5001 --reload
```

Після старту API працюватиме на `http://127.0.0.1:5001`, а інтерактивна документація Swagger буде доступна за адресою `http://127.0.0.1:5001/docs`.

---

## 7. Приклади тестування через `curl`

**1. Перевірка стану та версії сервісу (без ключа):**
```bash
curl -s https://api.vladyslav-myronchuk.politechlinux.webuniverseua.com/health
curl -s https://api.vladyslav-myronchuk.politechlinux.webuniverseua.com/version
```

**2. Перевірка захисту ендпоінта (поверне `401 Unauthorized`):**
```bash
curl -i https://api.vladyslav-myronchuk.politechlinux.webuniverseua.com/me
```

**3. Додавання нового об'єкта в моніторинг (`POST /watchlist`):**
```bash
curl -X POST https://api.vladyslav-myronchuk.politechlinux.webuniverseua.com/watchlist \
  -H "Content-Type: application/json" \
  -H "X-API-Key: ag-vladyslav-key-2026" \
  -d '{
    "name": "Львів — Головний серверний вузол",
    "region_id": "27",
    "priority": "high",
    "note": "Резервне живлення підключено"
  }'
```

**4. Перевірка актуального статусу всіх об'єктів моніторингу:**
```bash
curl -s -H "X-API-Key: ag-vladyslav-key-2026" \
  https://api.vladyslav-myronchuk.politechlinux.webuniverseua.com/watchlist/status
```