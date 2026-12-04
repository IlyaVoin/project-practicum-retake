from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from .activity import record_activity
from .auth import Database, Student, User

router = APIRouter(prefix="/api", tags=["Отзывы и уведомления"])


class ReviewInput(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=1, max_length=1500, pattern=r"\S")


class Review(BaseModel):
    rating: int
    comment: str
    author: str
    created_at: datetime


@router.get("/events/{event_id}/reviews")
def reviews(event_id: int, db: Database, rating: int | None = None) -> list[Review]:
    rows = db.execute(
        """
        SELECT rv.rating, rv.comment, u.full_name AS author, rv.created_at
        FROM reviews rv JOIN registrations r ON r.id = rv.registration_id
        JOIN users u ON u.id = r.user_id JOIN events e ON e.id = r.event_id
        WHERE e.id = %s AND e.status = 'published' AND (%s::int IS NULL OR rv.rating = %s)
        ORDER BY rv.created_at DESC, rv.id DESC LIMIT 100
        """,
        (event_id, rating, rating),
    )
    return [Review(**row) for row in rows]


@router.put("/events/{event_id}/review")
def save_review(event_id: int, data: ReviewInput, user: Student, db: Database) -> Review:
    registration = db.execute(
        """
        SELECT r.id, e.title FROM registrations r JOIN events e ON e.id = r.event_id
        JOIN tickets t ON t.registration_id = r.id JOIN check_ins ci ON ci.ticket_id = t.id
        WHERE e.id = %s AND e.ends_at <= now() AND e.status = 'published'
          AND r.user_id = %s AND r.status = 'confirmed'
        """,
        (event_id, user.id),
    ).fetchone()
    if registration is None:
        raise HTTPException(409, "Отзыв доступен после посещения завершившегося мероприятия")
    row = db.execute(
        """
        INSERT INTO reviews (registration_id, rating, comment, created_at)
        VALUES (%s, %s, %s, now())
        ON CONFLICT (registration_id) DO UPDATE
        SET rating = EXCLUDED.rating, comment = EXCLUDED.comment
        RETURNING rating, comment, created_at
        """,
        (registration["id"], data.rating, data.comment.strip()),
    ).fetchone()
    record_activity(db, user.id, "review_saved", f"Оценка {data.rating}/5: {registration['title']}", event_id)
    return Review(author=user.full_name, **row)


class Notification(BaseModel):
    id: int
    event_id: int | None
    kind: str
    message: str
    created_at: datetime
    read_at: datetime | None


@router.get("/me/notifications")
def notifications(
    user: User, db: Database, q: str = "", kind: str | None = None,
    state: Literal["read", "unread"] | None = None, event_id: int | None = None,
    created_from: datetime | None = None,
) -> list[Notification]:
    if user.reminders_enabled:
        db.execute(
            """
            INSERT INTO notifications (user_id, event_id, kind, message, created_at)
            SELECT r.user_id, e.id, 'event_reminder', 'Скоро начнётся: ' || e.title, now()
            FROM registrations r JOIN events e ON e.id = r.event_id
            WHERE r.user_id = %s AND r.status = 'confirmed' AND e.status = 'published'
              AND e.starts_at > now() AND e.starts_at <= now() + interval '24 hours'
            ON CONFLICT (user_id, event_id) WHERE kind = 'event_reminder' DO NOTHING
            """,
            (user.id,),
        )
    rows = db.execute(
        """
        SELECT id, event_id, kind, message, created_at, read_at
        FROM notifications
        WHERE user_id = %s AND strpos(lower(message), lower(%s)) > 0
          AND (%s::text IS NULL OR kind = %s)
          AND (%s::text IS NULL OR (read_at IS NULL) = (%s = 'unread'))
          AND (%s::int IS NULL OR event_id = %s)
          AND (%s::timestamptz IS NULL OR created_at >= %s)
        ORDER BY created_at DESC, id DESC LIMIT 100
        """,
        (user.id, q.strip(), kind, kind, state, state, event_id, event_id, created_from, created_from),
    )
    return [Notification(**row) for row in rows]


@router.patch("/me/notifications/{notification_id}/read", status_code=204)
def mark_read(notification_id: int, user: User, db: Database) -> Response:
    row = db.execute(
        """
        UPDATE notifications SET read_at = COALESCE(read_at, now())
        WHERE id = %s AND user_id = %s RETURNING id
        """,
        (notification_id, user.id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Уведомление не найдено")
    return Response(status_code=204)
