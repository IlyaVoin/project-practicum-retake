import secrets
from datetime import date, datetime, timezone
from typing import Literal

import qrcode
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from qrcode.image.svg import SvgPathImage

from .activity import record_activity
from .auth import Database, Staff, Student
from .events import lock_staff_event

router = APIRouter(prefix="/api", tags=["Регистрация и билеты"])
RegistrationStatus = Literal["confirmed", "waitlisted", "cancelled"]


class Registration(BaseModel):
    id: int
    event_id: int
    title: str
    category: str
    venue: str
    address: str
    starts_at: datetime
    ends_at: datetime
    status: RegistrationStatus
    queue_position: int | None
    ticket_code: str | None
    checked_in_at: datetime | None
    review_rating: int | None


REGISTRATIONS = """
    SELECT r.id, r.event_id, e.title, c.name AS category, v.name AS venue, v.address,
           e.starts_at, e.ends_at, r.status, ci.checked_in_at, rv.rating AS review_rating,
           CASE WHEN r.status = 'confirmed' THEN t.code END AS ticket_code,
           CASE WHEN r.status = 'waitlisted' THEN (
               SELECT count(*) FROM registrations queued
               WHERE queued.event_id = r.event_id AND queued.status = 'waitlisted'
                 AND (queued.updated_at, queued.id) <= (r.updated_at, r.id)
           ) END AS queue_position
    FROM registrations r
    JOIN events e ON e.id = r.event_id
    JOIN categories c ON c.id = e.category_id
    JOIN venues v ON v.id = e.venue_id
    LEFT JOIN tickets t ON t.registration_id = r.id
    LEFT JOIN check_ins ci ON ci.ticket_id = t.id
    LEFT JOIN reviews rv ON rv.registration_id = r.id
"""


def get_registration(db: Database, registration_id: int) -> Registration:
    return Registration(**db.execute(REGISTRATIONS + " WHERE r.id = %s", (registration_id,)).fetchone())


def lock_event(db: Database, event_id: int):
    event = db.execute(
        "SELECT * FROM events WHERE id = %s AND status = 'published' FOR UPDATE", (event_id,),
    ).fetchone()
    if event is None:
        raise HTTPException(404, "Мероприятие не найдено")
    return event


def notify(db: Database, user_id: int, event_id: int, kind: str, message: str):
    db.execute(
        """
        INSERT INTO notifications (user_id, event_id, kind, message, created_at)
        VALUES (%s, %s, %s, %s, clock_timestamp())
        """,
        (user_id, event_id, kind, message),
    )


def issue_ticket(db: Database, registration_id: int):
    db.execute(
        """
        INSERT INTO tickets (registration_id, code, issued_at) VALUES (%s, %s, clock_timestamp())
        ON CONFLICT (registration_id) DO UPDATE
        SET code = EXCLUDED.code, issued_at = EXCLUDED.issued_at
        """,
        (registration_id, secrets.token_urlsafe(24)),
    )


@router.post("/events/{event_id}/registration")
def register(event_id: int, user: Student, db: Database) -> Registration:
    event = lock_event(db, event_id)
    existing = db.execute(
        "SELECT id, status FROM registrations WHERE event_id = %s AND user_id = %s",
        (event_id, user.id),
    ).fetchone()
    if existing and existing["status"] != "cancelled":
        return get_registration(db, existing["id"])
    if event["starts_at"] <= datetime.now(timezone.utc):
        raise HTTPException(409, "Регистрация закрыта")

    count = db.execute(
        "SELECT count(*) AS count FROM registrations WHERE event_id = %s AND status = 'confirmed'",
        (event_id,),
    ).fetchone()["count"]
    status = "confirmed" if count < event["capacity"] else "waitlisted"
    row = db.execute(
        """
        INSERT INTO registrations (event_id, user_id, status, created_at, updated_at)
        VALUES (%s, %s, %s, clock_timestamp(), clock_timestamp())
        ON CONFLICT (event_id, user_id) DO UPDATE
        SET status = EXCLUDED.status, updated_at = EXCLUDED.updated_at
        RETURNING id
        """,
        (event_id, user.id, status),
    ).fetchone()
    if status == "confirmed":
        issue_ticket(db, row["id"])
        message = f"Запись подтверждена: {event['title']}"
    else:
        message = f"Вы в листе ожидания: {event['title']}"
    notify(db, user.id, event_id, status, message)
    record_activity(db, user.id, status, message, event_id)
    notice = "Новая запись" if status == "confirmed" else "Новая заявка в листе ожидания"
    notify(db, event["organizer_id"], event_id, "participant_registered", f"{notice}: {event['title']}")
    return get_registration(db, row["id"])


@router.delete("/events/{event_id}/registration")
def cancel_registration(event_id: int, user: Student, db: Database) -> Registration:
    event = lock_event(db, event_id)
    registration = db.execute(
        "SELECT id, status FROM registrations WHERE event_id = %s AND user_id = %s",
        (event_id, user.id),
    ).fetchone()
    if registration is None:
        raise HTTPException(404, "Запись не найдена")
    if registration["status"] == "cancelled":
        return get_registration(db, registration["id"])
    if event["starts_at"] <= datetime.now(timezone.utc):
        raise HTTPException(409, "Запись можно отменить до начала мероприятия")

    db.execute(
        "UPDATE registrations SET status = 'cancelled', updated_at = clock_timestamp() WHERE id = %s",
        (registration["id"],),
    )
    message = f"Запись отменена: {event['title']}"
    notify(db, user.id, event_id, "registration_cancelled", message)
    record_activity(db, user.id, "registration_cancelled", message, event_id)
    if registration["status"] == "confirmed":
        next_student = db.execute(
            """
            SELECT id, user_id FROM registrations WHERE event_id = %s AND status = 'waitlisted'
            ORDER BY updated_at, id LIMIT 1
            """,
            (event_id,),
        ).fetchone()
        if next_student:
            db.execute(
                "UPDATE registrations SET status = 'confirmed', updated_at = clock_timestamp() WHERE id = %s",
                (next_student["id"],),
            )
            issue_ticket(db, next_student["id"])
            notify(db, next_student["user_id"], event_id, "promoted", f"Освободилось место: {event['title']}")
    return get_registration(db, registration["id"])


@router.get("/me/events")
def my_events(
    user: Student, db: Database, q: str = "", status: RegistrationStatus | None = None,
    attended: bool | None = None, category_id: int | None = None, date_from: date | None = None,
) -> list[Registration]:
    rows = db.execute(
        REGISTRATIONS + """
        WHERE r.user_id = %s AND strpos(lower(e.title), lower(%s)) > 0
          AND (%s::text IS NULL OR r.status = %s)
          AND (%s::boolean IS NULL OR (ci.checked_in_at IS NOT NULL) = %s)
          AND (%s::int IS NULL OR e.category_id = %s)
          AND (%s::date IS NULL OR (e.starts_at AT TIME ZONE 'Asia/Yekaterinburg')::date >= %s)
        ORDER BY e.starts_at, e.id
        """,
        (user.id, q.strip(), status, status, attended, attended,
         category_id, category_id, date_from, date_from),
    )
    return [Registration(**row) for row in rows]


@router.get("/me/registrations/{registration_id}/qr", response_class=Response, responses={
    200: {"content": {"image/svg+xml": {}}},
})
def ticket_qr(registration_id: int, user: Student, db: Database) -> Response:
    ticket = db.execute(
        """
        SELECT t.code FROM tickets t
        JOIN registrations r ON r.id = t.registration_id
        JOIN events e ON e.id = r.event_id
        WHERE r.id = %s AND r.user_id = %s AND r.status = 'confirmed' AND e.status = 'published'
        """,
        (registration_id, user.id),
    ).fetchone()
    if ticket is None:
        raise HTTPException(404, "Билет не найден")

    image = qrcode.make(ticket["code"], image_factory=SvgPathImage)
    return Response(image.to_string(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


class Participant(BaseModel):
    registration_id: int
    full_name: str
    email: str
    status: RegistrationStatus
    checked_in_at: datetime | None
    registered_at: datetime


@router.get("/manage/events/{event_id}/participants")
def participants(
    event_id: int, user: Staff, db: Database, q: str = "", status: RegistrationStatus | None = None,
    attended: bool | None = None, registered_from: datetime | None = None, registered_to: datetime | None = None,
) -> list[Participant]:
    lock_staff_event(db, event_id, user)
    rows = db.execute(
        """
        SELECT r.id AS registration_id, u.full_name, u.email, r.status,
               r.created_at AS registered_at, ci.checked_in_at
        FROM registrations r JOIN users u ON u.id = r.user_id
        LEFT JOIN tickets t ON t.registration_id = r.id
        LEFT JOIN check_ins ci ON ci.ticket_id = t.id
        WHERE r.event_id = %s AND strpos(lower(u.full_name || ' ' || u.email), lower(%s)) > 0
          AND (%s::text IS NULL OR r.status = %s)
          AND (%s::boolean IS NULL OR (ci.checked_in_at IS NOT NULL) = %s)
          AND (%s::timestamptz IS NULL OR r.created_at >= %s)
          AND (%s::timestamptz IS NULL OR r.created_at <= %s)
        ORDER BY r.created_at, r.id
        """,
        (event_id, q.strip(), status, status, attended, attended,
         registered_from, registered_from, registered_to, registered_to),
    )
    return [Participant(**row) for row in rows]


class CheckInInput(BaseModel):
    code: str = Field(min_length=1, max_length=128)


class CheckIn(BaseModel):
    full_name: str
    checked_in_at: datetime


@router.post("/manage/events/{event_id}/check-ins")
def check_in(event_id: int, data: CheckInInput, user: Staff, db: Database) -> CheckIn:
    event = lock_staff_event(db, event_id, user)
    now = datetime.now(timezone.utc)
    if event["status"] != "published" or not event["starts_at"] <= now < event["ends_at"]:
        raise HTTPException(409, "Вход подтверждается во время мероприятия")
    ticket = db.execute(
        """
        SELECT t.id, u.id AS user_id, u.full_name FROM tickets t
        JOIN registrations r ON r.id = t.registration_id JOIN users u ON u.id = r.user_id
        WHERE t.code = %s AND r.event_id = %s AND r.status = 'confirmed'
        """,
        (data.code.strip(), event_id),
    ).fetchone()
    if ticket is None:
        raise HTTPException(404, "Билет не найден")
    row = db.execute(
        """
        INSERT INTO check_ins (ticket_id, checked_in_by, checked_in_at)
        VALUES (%s, %s, clock_timestamp())
        ON CONFLICT (ticket_id) DO NOTHING
        RETURNING checked_in_at
        """,
        (ticket["id"], user.id),
    ).fetchone()
    if row is None:
        raise HTTPException(409, "Вход по этому билету уже подтверждён")
    record_activity(db, user.id, "check_in", f"Отмечен вход участника: {event['title']}", event_id)
    record_activity(db, ticket["user_id"], "attended", f"Подтверждено посещение: {event['title']}", event_id)
    return CheckIn(full_name=ticket["full_name"], checked_in_at=row["checked_in_at"])
