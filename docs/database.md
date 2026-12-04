# Схема базы данных CampusEvents

[Редактируемая ER-диаграмма draw.io](database.drawio) содержит поля, типы, ключи и связи PostgreSQL.

```mermaid
erDiagram
    roles ||--o{ users : "определяет права"
    users ||--o{ sessions : "открывает"
    users ||--o{ events : "организует"
    categories ||--o{ events : "объединяет"
    venues ||--o{ events : "принимает"
    events ||--o{ event_tags : "имеет"
    tags ||--o{ event_tags : "присваивается"
    events ||--o{ registrations : "принимает"
    users ||--o{ registrations : "оформляет"
    registrations ||--o| tickets : "даёт билет"
    tickets ||--o| check_ins : "подтверждает вход"
    users ||--o{ check_ins : "отмечает вход"
    registrations ||--o| reviews : "даёт право на отзыв"
    users ||--o{ notifications : "получает"
    events o|--o{ notifications : "связано с"
    users ||--o{ activity_log : "выполняет действия"
    events o|--o{ activity_log : "относится к"
```

У каждого мероприятия есть организатор, категория и площадка. Теги связаны с мероприятиями через таблицу `event_tags`. У студента одна запись на мероприятие. Она хранит статус подтверждения, ожидания или отмены.

Подтверждённая запись даёт билет с уникальным кодом. Отметка входа хранит билет, пользователя, проверившего его, и время проверки. Отзыв связан с записью и содержит оценку от 1 до 5. Уведомление принадлежит пользователю и может быть связано с мероприятием. История действий хранится в `activity_log` и доступна владельцу записи.

Основную схему создаёт [первая миграция](../backend/app/migrations/001_initial.sql), историю действий добавляет [третья миграция](../backend/app/migrations/003_activity_log.sql). PostgreSQL хранит версии применённых миграций в таблице `schema_migrations`. API применяет миграции в одной транзакции при запуске. Данные PostgreSQL сохраняются в томе Docker `campus-postgres`.
