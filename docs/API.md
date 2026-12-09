# REST API RoomBooking

Базовий шлях: `/api`. Формат даних — JSON. Захищені ендпоінти вимагають заголовок
`Authorization: Bearer <token>`. Помилки повертаються як `{"error": "опис"}`.

| Метод | Шлях | Доступ | Опис | Коди відповіді |
|---|---|---|---|---|
| GET | `/health` | усі | перевірка стану сервісу | 200 |
| POST | `/auth/register` | усі | реєстрація `{email, last_name, first_name, middle_name?, password}` | 201, 400, 409 |
| POST | `/auth/login` | усі | вхід `{email, password}` → `{token}` | 200, 401, 403 |
| POST | `/auth/logout` | користувач | анулювати токен | 204, 401 |
| GET | `/auth/me` | користувач | дані поточного користувача | 200, 401 |
| PATCH | `/auth/me` | користувач | змінити `{last_name, first_name, middle_name}` | 200, 400, 401 |
| POST | `/auth/password` | користувач | змінити пароль `{old_password, new_password}`; інші сесії завершуються | 204, 400, 401 |
| GET | `/rooms` | усі | список аудиторій; фільтри `building`, `min_capacity`, `projector`, `computers` | 200, 400 |
| GET | `/rooms/{id}` | усі | одна аудиторія | 200, 404 |
| GET | `/rooms/{id}/availability?date=YYYY-MM-DD` | усі | вільні проміжки на день (для закритої аудиторії — порожньо) | 200, 400, 404 |
| GET | `/rooms/{id}/schedule?date=YYYY-MM-DD` | усі | зайняті проміжки на день з метою (без персональних даних) | 200, 400, 404 |
| POST | `/rooms` | адміністратор | додати `{number, building, capacity, has_projector, has_computers}` | 201, 400, 401, 403, 409 |
| PATCH | `/rooms/{id}` | адміністратор | редагувати будь-які з полів аудиторії; `is_available` — закрити/відкрити для бронювання | 200, 400, 403, 404, 409 |
| DELETE | `/rooms/{id}` | адміністратор | видалити аудиторію (лише без майбутніх бронювань) | 204, 403, 404, 409 |
| GET | `/bookings?scope=upcoming\|past\|cancelled\|all` | користувач | мої бронювання з фільтром | 200, 400, 401 |
| POST | `/bookings` | користувач | забронювати `{room_id, start, end, purpose}` (ISO 8601) | 201, 400, 401, 404, 409 |
| PATCH | `/bookings/{id}` | власник / адміністратор | перенести `{start, end}` і/або змінити `{purpose}` | 200, 400, 403, 404, 409 |
| DELETE | `/bookings/{id}` | власник / адміністратор | скасувати бронювання | 200, 403, 404, 409 |
| GET | `/admin/bookings?date=&room_id=&status=` | адміністратор | усі бронювання з аудиторією та користувачем | 200, 400, 403 |
| GET | `/admin/users` | адміністратор | список користувачів | 200, 403 |
| PATCH | `/admin/users/{id}` | адміністратор | змінити `{role}` (student, teacher, admin) або `{is_active}` (блокування) | 200, 400, 403, 404 |
| GET | `/admin/stats?from=&to=` | адміністратор | завантаженість аудиторій за період (до 92 днів) | 200, 400, 403 |

Об'єкт користувача у відповідях: `{id, email, last_name, first_name, middle_name, full_name,
role, is_active}`, де `full_name` — похідне поле «Прізвище Ім'я По батькові»; по батькові
необов'язкове.

## Приклад

```http
POST /api/bookings
Authorization: Bearer 3f9c...
Content-Type: application/json

{"room_id": 1, "start": "2026-12-08T10:00", "end": "2026-12-08T11:30", "purpose": "Консультація"}
```

```json
{"id": 7, "room_id": 1, "user_id": 2, "start": "2026-12-08T10:00",
 "end": "2026-12-08T11:30", "purpose": "Консультація", "status": "active"}
```
