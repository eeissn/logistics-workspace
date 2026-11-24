# Фактическая архитектура Logistics Workspace для ER/UML

Срез исходников: 24.11.2026. Действующая основная схема SQLite — версия3. Историческое SERVER_PLAN.md содержит раннее «backend ещё нет» и не описывает текущее состояние. Источник фактов — backend/app.py, saved_views.py, src/storage.mjs и DDL учебной базы.

## Компоненты и границы

Браузер исполняет ES-модули JavaScript и CSS, собираемые Vite. `src/app.mjs` связывает UI; `domain.mjs` содержит расчёты/состояния; `registry.mjs` — выборку/сортировку; `storage.mjs` — HTTP-адаптер и управление сессией. Импорт PDF/Excel и калькуляторы — существующие модули. В обычном режиме бизнес-реестр хранится на сервере; настройки отображения могут храниться в браузере. Offline-режим VITE_DEMO=true использует localStorage и не является этим учебным стендом.

Браузер → same-origin HTTPS `/api/*` → FastAPI → модуль sqlite3 → файл SQLite/WAL. В production Nginx раздаёт dist и проксирует API в Uvicorn; в учебной среде Uvicorn сам обслуживает TLS, FastAPI монтирует отдельную статическую сборку после API-маршрутов. Nginx/VPS не требуются и не меняются. API factory получает явный путь стенда, не production env. Нет ORM: SQL выполняется явно, значения передаются параметрами. Записи используют BEGIN IMMEDIATE; foreign_keys включается на каждом подключении, journal_mode=WAL задаётся initialize.

Для UML компонентов: Browser/UI, Storage HTTP adapter, FastAPI API, Authentication/session functions, Registry persistence functions, SQLite database. Это функции/модули, а не реализованные классы User/OrderRepository. Если учебная UML-диаграмма классов вводит такие сущности, обозначить их как концептуальную модель предметной области, не классы исходного Python.

## Физические таблицы

| Таблица | Поля и ограничения | Роль |
|---|---|---|
| users | email TEXT PRIMARY KEY; salt BLOB NOT NULL; password BLOB NOT NULL | Два вручную создаваемых аккаунта, соли и хеши |
| sessions | token TEXT PRIMARY KEY; email TEXT NOT NULL FK users.email ON DELETE CASCADE; csrf TEXT NOT NULL; expires INTEGER NOT NULL | Серверные сессии |
| login_attempts | ip TEXT PRIMARY KEY; attempts INTEGER NOT NULL; expires INTEGER NOT NULL | Ограничение попыток входа/смены пароля |
| registry | owner TEXT PRIMARY KEY NOT NULL FK users.email ON DELETE CASCADE; revision INTEGER NOT NULL | Версия личного реестра |
| orders | owner TEXT NOT NULL FK registry.owner ON DELETE CASCADE; number TEXT NOT NULL; position INTEGER NOT NULL; payload TEXT NOT NULL; updated_at TEXT NOT NULL; PRIMARY KEY(owner,number) | Личные заявки |
| saved_views | owner TEXT PRIMARY KEY NOT NULL FK users.email ON DELETE CASCADE; revision INTEGER NOT NULL; payload TEXT NOT NULL | JSON-массив личных видов с независимой ревизией |

Точные NOT NULL/PK и автоматические индексы смотреть PRAGMA table_info/index_list и schema.sql: не добавлять в ER отсутствующие CHECK/UNIQUE. Например, JSON валидируется приложением, а не CHECK(json_valid(payload)) в SQL. Версия — PRAGMA user_version=3, отдельной таблицы миграций нет.

Связи для ER:

- users1 → sessions0..N.
- users1 → registry0..1 на уровне ограничений; штатный add_user создаёт реестр сразу, поэтому обычный сценарий1:1.
- registry1 → orders0..N. Заявка принадлежит ровно одному реестру.
- users1 → saved_views0..1. Строка появляется при сохранении личных видов, не при создании аккаунта.
- login_attempts не имеет FK. Ключ `ip` также может содержать `password-change:<email>`; не рисовать его как обязательную связь с users.

Все FK перечислены в SQL выше и имеют каскадное удаление. SQLite сам по себе не обеспечивает row-level security: сервер обязан выбирать owner из подтверждённой сессии. Прямой доступ к SQLite обходит API, поэтому файл не раздаётся браузеру.

## Что находится внутри заявки

`payload` — JSON TEXT: number, date, route, customer, carrier, driver, passport, vehicle, cargo, customerAmount, carrierAmount, customerTax, carrierTax, ledgerMargin, payment, points[], contacts[], differences[], trip{}, etrn{}. Перечень расширяемый: не выдавать его за фиксированные отдельные SQL-колонки.

В `points` находятся kind/address/schedule/contacts; в contacts — role/values; в etrn — required/number/признаки этапов/ручного завершения. Компании, водитель, транспорт, маршрут, контакты и ЭТРН не вынесены в отдельные таблицы. В ER их можно показать как содержимое JSON, а нормализацию отдельно подписать как проектируемую модель. PDF-оригиналы не хранятся на сервере. Дата обновления хранится отдельно в orders.updated_at и добавляется в ответ API как updatedAt; положение — orders.position. Бизнес-дата заявки — JSON date, это не updated_at.

Одинаковый number разрешён разным владельцам: PK=(owner,number). Внутри одного реестра номера уникальны. История/архив — вычисляемый режим: failed либо unloaded с завершённой/не требуемой ЭТРН, а не отдельная таблица archive. Историческое отображение включает весь личный реестр. Финансовый результат рассчитывается domain.mjs; ledgerMargin — явная ручная сумма/переопределение, в том числе0 для срыва.

## Пароль и сессия

add_user нормализует email, проверяет пароль длиной12–256 и лимит двух аккаунтов. Соль secrets.token_bytes(16); hashlib.scrypt(password.encode(),salt,n=32768,r=8,p=1,maxmem=64*1024**2), dklen по умолчанию64. Соль и результат — BLOB; hex в SQL только делает байты читаемыми. Параметры алгоритма находятся в коде, отдельных столбцов algorithm/cost нет. Хеш не является зашифрованным паролем и не подлежит расшифровке.

Вход: POST /api/login + точный Origin → ограничения попыток → поиск users → scrypt → hmac.compare_digest → случайные token/csrf → INSERT sessions. Cookie содержит token; sessions.token содержит SHA-256(token), а не исходный cookie. Имя cookie __Host-logistics, Secure/HttpOnly/SameSite=Strict/Path=/, срок12часов. expires — Unix-секунды, updated_at — UTC ISO8601. Отсутствующий пользователь также вызывает scrypt с фиктивной солью. Ошибочный пароль401, лимит429.

GET /api/me возвращает email/csrf подтверждённой сессии. GET /api/records тоже требует X-CSRF-Token (bind=True). Мутации дополнительно требуют Origin и CSRF. Logout удаляет строку сессии; смена пароля проверяет старый, генерирует новую соль и отзывает все сессии этого аккаунта. Регистрации через публичный UI нет.

## Последовательности для UML

**Чтение:** UI → storage.list → GET /api/records(cookie, X-CSRF-Token) → session → owner → snapshot → SELECT registry.revision + SELECT orders WHERE owner ORDER BY position → JSON {revision,orders}. Без входа401; данные другого owner не возвращаются.

**Сохранение:** UI → storage.save(orders,base) → PUT /api/records {revision,orders}, cookie/Origin/CSRF → session → validate_orders → BEGIN IMMEDIATE → повторная проверка сессии → replace_orders. Несовпадение revision409 без записи. Совпадение → удаление отсутствующих номеров только owner, UPSERT оставшихся, revision+1, commit → серверный ответ → UI показывает «Сохранено». Это сохранение всего личного реестра, не POST одной строки. Отдельного DELETE /api/records/{id} нет. updated_at неизменён для неизменённых заявок.

**ЭТРН:** отдельный PATCH /api/etrn использует проверку штампа заявки; POST /api/etrn/bulk реализует массовые переходы с проверками. Сохранённые виды имеют отдельные GET/PUT /api/saved-views и ревизию, не увеличивают ревизию заявок.

## Что не включено в учебную БД

Google Sheets выключен. Дополнительные sheets_delivery/sheets_destination_guard создаёт writer интеграции, не базовый initialize; их нет в новой учебной схеме. Исторические legacy_shared_* могут сохраняться после старых миграций, но в чистой базе версии3 их нет. Не добавлять их в описание шести фактически созданных таблиц.
