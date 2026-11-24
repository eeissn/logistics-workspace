# Карта действующего серверного кода

Снимок исходников от 24.11.2026. Основной код приложения не изменялся. Номера строк относятся к текущим файлам, не к новому учебному модулю.

| Файл | Функция | Начало | Конец |
|---|---|---:|---:|
| `backend/app.py` | `connect` | 44 | 48 |
| `backend/app.py` | `database` | 51 | 56 |
| `backend/app.py` | `database_path` | 59 | 63 |
| `backend/app.py` | `initialize` | 66 | 89 |
| `backend/app.py` | `password_hash` | 92 | 93 |
| `backend/app.py` | `add_user` | 96 | 108 |
| `backend/app.py` | `token_hash` | 117 | 118 |
| `backend/app.py` | `validate_orders` | 156 | 188 |
| `backend/app.py` | `snapshot` | 191 | 199 |
| `backend/app.py` | `replace_orders` | 202 | 226 |
| `backend/app.py` | `check_origin` | 247 | 249 |
| `backend/app.py` | `session` | 251 | 265 |
| `backend/app.py` | `authenticate` | 267 | 287 |
| `backend/app.py` | `login` | 316 | 335 |
| `backend/app.py` | `me` | 337 | 340 |
| `backend/app.py` | `logout` | 342 | 348 |
| `backend/app.py` | `change_password` | 350 | 426 |
| `backend/app.py` | `get_records` | 455 | 460 |
| `backend/app.py` | `put_records` | 462 | 480 |
| `backend/app.py` | `patch_etrn` | 482 | 529 |
| `backend/app.py` | `bulk_etrn` | 531 | 607 |
| `backend/app.py` | `from_env` | 612 | 631 |
| `backend/app.py` | `backup` | 634 | 644 |
| `backend/saved_views.py` | `validate_saved_views` | 20 | 35 |
| `backend/saved_views.py` | `saved_views_snapshot` | 38 | 41 |
| `backend/saved_views.py` | `replace_saved_views` | 44 | 54 |

Хеширование: app.py:92, создание соли/пользователя:96, проверка пароля:267, POST /api/login:316, cookie:334, GET /api/records:455, PUT /api/records:462.

Схемы: backend/app.py:26 и32; SCHEMA_VERSION:41; backend/saved_views.py:7. Frontend: src/storage.mjs:27 (fetch),121 (auth),192 (store),193 (list),212 (save); src/domain.mjs:95 (вычисляемая история).

Запись заявки: PUT → session(mutate=True) → validate_orders → BEGIN IMMEDIATE → повторная проверка сессии → replace_orders. Владелец берётся из сессии, а не из JSON браузера. Чтение: GET → session(bind=True) → snapshot(owner).
