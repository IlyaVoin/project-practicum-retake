import os

from .auth import password_hash
from .database import connect

DEMO_PASSWORD = "CampusDemo2026"

DEMO_EVENTS = [
    ("Как устроен городской транспорт", "Лекция о транспортных моделях и данных пассажиропотока.", "Лекции", "Лекторий «Пунктир»", "Аналитика", 3, 60),
    ("Хакатон «Умный кампус»", "За два часа команды соберут прототип сервиса для университетского кампуса.", "Хакатоны", "Лаборатория «Контур»", "Разработка", 6, 24),
    ("Открытый турнир по настольному теннису", "Одиночный турнир для студентов. Ракетки выдаются на месте.", "Спорт", "Спорткомплекс «Спектр»", "Турнир", 9, 1),
    ("Киновечер «Город крупным планом»", "Показ короткометражек о городской среде и обсуждение с киноклубом.", "Культура", "Лекторий «Пунктир»", "Киноклуб", 12, 45),
    ("Мастер-класс по визуализации данных", "Разберём университетский датасет и соберём первую интерактивную диаграмму.", "Мастер-классы", "Лаборатория «Контур»", "Аналитика", 15, 18),
    ("Встреча студенческих научных команд", "Команды представят исследовательские проекты и обсудят форматы участия.", "Лекции", "Лекторий «Пунктир»", "Исследования", 18, 55),
]


def seed_demo():
    if os.environ.get("CAMPUSEVENTS_DEMO") != "1":
        return

    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(%s)", (6527332149609639552,))
        if db.execute("SELECT 1 FROM users WHERE email = 'admin@campus.example'").fetchone():
            return

        accounts = [
            ("student@campus.example", "Алина Соколова", "student"),
            ("student2@campus.example", "Кирилл Беляев", "student"),
            ("organizer@campus.example", "Мария Воронцова", "organizer"),
            ("admin@campus.example", "Антон Крылов", "admin"),
        ]
        for email, name, role in accounts:
            db.execute(
                """
                INSERT INTO users (email, full_name, role_id, password_hash)
                SELECT %s, %s, id, %s FROM roles WHERE code = %s
                """,
                (email, name, password_hash(DEMO_PASSWORD), role),
            )

        for name, address in [
            ("Лекторий «Пунктир»", "Учебный корпус 2, аудитория 204"),
            ("Лаборатория «Контур»", "Инженерный корпус, аудитория 318"),
            ("Спорткомплекс «Спектр»", "Спортивный корпус, зал 3"),
        ]:
            db.execute("INSERT INTO venues (name, address) VALUES (%s, %s)", (name, address))

        for title, description, category, venue, tag, day, capacity in DEMO_EVENTS:
            db.execute("INSERT INTO categories (name) VALUES (%s) ON CONFLICT DO NOTHING", (category,))
            db.execute("INSERT INTO tags (name) VALUES (%s) ON CONFLICT DO NOTHING", (tag,))
            event = db.execute(
                """
                WITH schedule AS (
                    SELECT date_trunc('day', now(), 'Asia/Yekaterinburg')
                           + make_interval(days => %s, hours => 17) AS starts_at
                )
                INSERT INTO events (title, description, organizer_id, category_id, venue_id,
                                    capacity, status, starts_at, ends_at)
                SELECT %s, %s, u.id, c.id, v.id, %s, 'published', starts_at, starts_at + interval '2 hours'
                FROM schedule, users u, categories c, venues v
                WHERE u.email = 'organizer@campus.example' AND c.name = %s AND v.name = %s
                RETURNING id
                """,
                (day, title, description, capacity, category, venue),
            ).fetchone()
            db.execute(
                "INSERT INTO event_tags SELECT %s, id FROM tags WHERE name = %s",
                (event["id"], tag),
            )
