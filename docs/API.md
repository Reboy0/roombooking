# REST API RoomBooking

Базовий шлях: `/api`. Формат даних — JSON. Захищені ендпоінти вимагають заголовок
`Authorization: Bearer <token>`. Помилки повертаються як `{"error": "опис"}`.

| Метод | Шлях | Доступ | Опис | Коди відповіді |
|---|---|---|---|---|
| GET | `/health` | усі | перевірка стану сервісу | 200 |
| POST | `/auth/register` | усі | реєстрація `{email, last_name, first_name, middle_name?, password}` | 201, 400, 409 |
| POST | `/auth/login` | усі | вхід `{email, password}` → `{token}` | 200, 401 |
| POST | `/auth/logout` | користувач | анулювати токен | 204, 401 |
| GET | `/auth/me` | користувач | дані поточного користувача | 200, 401 |
| GET | `/rooms` | усі | список аудиторій; фільтри `min_capacity`, `projector`, `computers` | 200, 400 |
| GET | `/rooms/{id}` | усі | одна аудиторія | 200, 404 |
| POST | `/rooms` | адміністратор | додати `{number, building, capacity, has_projector, has_computers}` | 201, 400, 401, 403, 409 |
| DELETE | `/rooms/{id}` | адміністратор | видалити аудиторію | 204, 403, 404 |
| GET | `/rooms/{id}/availability?date=YYYY-MM-DD` | усі | вільні проміжки на день | 200, 400, 404 |
| GET | `/bookings` | користувач | мої бронювання | 200, 401 |
| POST | `/bookings` | користувач | забронювати `{room_id, start, end, purpose}` (ISO 8601) | 201, 400, 401, 404, 409 |
| DELETE | `/bookings/{id}` | власник / адміністратор | скасувати бронювання | 200, 403, 404, 409 |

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
