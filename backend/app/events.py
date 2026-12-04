from datetime import date, datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from .activity import record_activity
from .auth import Database, Profile, Staff

router = APIRouter(prefix="/api", tags=["Мероприятия"])


class Option(BaseModel):
    id: int
    name: str


class CatalogOptions(BaseModel):
    categories: list[Option]
    tags: list[Option]
    venues: list[Option]


class Event(BaseModel):
    id: int
    title: str
    description: str
    category_id: int
    category: str
    venue_id: int
    venue: str
    address: str
    tags: list[Option]
    organizer: str
    starts_at: datetime
    ends_at: datetime
    capacity: int
    confirmed_count: int
    waitlisted_count: int
    status: str
    rating: float | None
    review_count: int


class EventInput(BaseModel):
    title: str = Field(min_length=1, max_length=160, pattern=r"\S")
    description: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    category_id: int = Field(gt=0)
    venue_id: int = Field(gt=0)
    tag_ids: set[int] = Field(default_factory=set, max_length=20)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    capacity: int = Field(gt=0, le=100_000)

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("Окончание должно быть позже начала")
        return self


class CatalogFilters(BaseModel):
    q: str = Field(default="", max_length=160)
    category_id: int | None = Field(default=None, gt=0)
    venue_id: int | None = Field(default=None, gt=0)
    tag_id: int | None = Field(default=None, gt=0)
    date_from: date | None = None
    date_to: date | None = None
    available: bool = False
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("Начальная дата должна быть не позже конечной")
        return self


Filters = Annotated[CatalogFilters, Query()]
EVENTS = """
    SELECT e.id, e.title, e.description, e.category_id, c.name AS category,
           e.venue_id, v.name AS venue, v.address, u.full_name AS organizer,
           e.starts_at, e.ends_at, e.capacity, e.status,
           stats.confirmed_count, stats.waitlisted_count, stats.rating, stats.review_count,
           COALESCE((
               SELECT jsonb_agg(jsonb_build_object('id', t.id, 'name', t.name) ORDER BY t.name)
               FROM event_tags et JOIN tags t ON t.id = et.tag_id
               WHERE et.event_id = e.id
           ), '[]'::jsonb) AS tags
    FROM events e
    JOIN categories c ON c.id = e.category_id
    JOIN venues v ON v.id = e.venue_id
    JOIN users u ON u.id = e.organizer_id
    CROSS JOIN LATERAL (
        SELECT count(*) FILTER (WHERE r.status = 'confirmed') AS confirmed_count,
               count(*) FILTER (WHERE r.status = 'waitlisted') AS waitlisted_count,
               avg(rv.rating) AS rating, count(rv.rating) AS review_count
        FROM registrations r LEFT JOIN reviews rv ON rv.registration_id = r.id
        WHERE r.event_id = e.id
    ) stats
"""


def event_list(db: Database, filters: CatalogFilters, owner: Profile | None = None) -> list[Event]:
    conditions, params = [], []
    if owner is None:
        conditions.append("e.status = 'published'")
        conditions.append("e.ends_at > now()")
    elif owner.role == "organizer":
        conditions.append("e.organizer_id = %s")
        params.append(owner.id)

    if filters.q.strip():
        conditions.append("strpos(lower(concat_ws(' ', e.title, e.description, c.name, v.name)), lower(%s)) > 0")
        params.append(filters.q.strip())
    for value, condition in [
        (filters.category_id, "e.category_id = %s"),
        (filters.venue_id, "e.venue_id = %s"),
        (filters.tag_id, "EXISTS (SELECT 1 FROM event_tags WHERE event_id = e.id AND tag_id = %s)"),
        (filters.date_from, "(e.starts_at AT TIME ZONE 'Asia/Yekaterinburg')::date >= %s"),
        (filters.date_to, "(e.starts_at AT TIME ZONE 'Asia/Yekaterinburg')::date <= %s"),
    ]:
        if value is not None:
            conditions.append(condition)
            params.append(value)
    if filters.available:
        conditions.append("e.starts_at > now() AND stats.confirmed_count < e.capacity")

    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    rows = db.execute(
        EVENTS + where + " ORDER BY e.starts_at, e.id LIMIT %s OFFSET %s",
        (*params, filters.limit, filters.offset),
    )
    return [Event(**row) for row in rows]


def get_event(db: Database, event_id: int, published_only: bool = False) -> Event:
    where = " WHERE e.id = %s"
    if published_only:
        where += " AND e.status = 'published'"
    row = db.execute(EVENTS + where, (event_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Мероприятие не найдено")
    return Event(**row)


def lock_staff_event(db: Database, event_id: int, user: Profile):
    row = db.execute("SELECT * FROM events WHERE id = %s FOR UPDATE", (event_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Мероприятие не найдено")
    if user.role != "admin" and row["organizer_id"] != user.id:
        raise HTTPException(403, "Нет доступа к мероприятию")
    return row


def notify_registrants(db: Database, event_id: int, kind: str, message: str):
    db.execute(
        """
        INSERT INTO notifications (user_id, event_id, kind, message, created_at)
        SELECT user_id, event_id, %s, %s, now() FROM registrations
        WHERE event_id = %s AND status IN ('confirmed', 'waitlisted')
        """,
        (kind, message, event_id),
    )


def validate_options(db: Database, data: EventInput):
    row = db.execute(
        """
        SELECT EXISTS (SELECT 1 FROM categories WHERE id = %s)
           AND EXISTS (SELECT 1 FROM venues WHERE id = %s)
           AND (SELECT count(*) FROM tags WHERE id = ANY(%s)) = %s AS valid
        """,
        (data.category_id, data.venue_id, list(data.tag_ids), len(data.tag_ids)),
    ).fetchone()
    if not row["valid"]:
        raise HTTPException(422, "Проверьте категорию, площадку и теги")


def save_tags(db: Database, event_id: int, tag_ids: set[int]):
    db.execute("DELETE FROM event_tags WHERE event_id = %s", (event_id,))
    db.execute(
        "INSERT INTO event_tags (event_id, tag_id) SELECT %s, id FROM tags WHERE id = ANY(%s)",
        (event_id, list(tag_ids)),
    )


@router.get("/catalog/options")
def catalog_options(db: Database) -> CatalogOptions:
    return CatalogOptions(
        categories=list(db.execute("SELECT id, name FROM categories ORDER BY name")),
        tags=list(db.execute("SELECT id, name FROM tags ORDER BY name")),
        venues=list(db.execute("SELECT id, name FROM venues ORDER BY name")),
    )


@router.get("/events")
def catalog(filters: Filters, db: Database) -> list[Event]:
    return event_list(db, filters)


@router.get("/events/{event_id}")
def event_details(event_id: int, db: Database) -> Event:
    return get_event(db, event_id, published_only=True)


@router.get("/manage/events")
def managed_events(filters: Filters, user: Staff, db: Database) -> list[Event]:
    return event_list(db, filters, user)


@router.post("/manage/events", status_code=201)
def create_event(data: EventInput, user: Staff, db: Database) -> Event:
    validate_options(db, data)
    row = db.execute(
        """
        INSERT INTO events (organizer_id, category_id, venue_id, title, description, starts_at, ends_at, capacity)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (user.id, data.category_id, data.venue_id, data.title.strip(), data.description.strip(),
         data.starts_at, data.ends_at, data.capacity),
    ).fetchone()
    save_tags(db, row["id"], data.tag_ids)
    record_activity(db, user.id, "event_created", f"Создан черновик: {data.title.strip()}", row["id"])
    return get_event(db, row["id"])


@router.put("/manage/events/{event_id}")
def update_event(event_id: int, data: EventInput, user: Staff, db: Database) -> Event:
    existing = lock_staff_event(db, event_id, user)
    current_time = datetime.now(timezone.utc)
    if existing["status"] == "cancelled":
        raise HTTPException(409, "Мероприятие отменено")
    if existing["status"] == "published":
        if existing["starts_at"] <= current_time or data.starts_at <= current_time:
            raise HTTPException(409, "Расписание можно изменить до начала мероприятия")
        if data.capacity != existing["capacity"]:
            raise HTTPException(409, "Лимит мест задаётся до публикации")
    validate_options(db, data)
    db.execute(
        """
        UPDATE events SET category_id = %s, venue_id = %s, title = %s, description = %s,
                          starts_at = %s, ends_at = %s, capacity = %s
        WHERE id = %s
        """,
        (data.category_id, data.venue_id, data.title.strip(), data.description.strip(),
         data.starts_at, data.ends_at, data.capacity, event_id),
    )
    save_tags(db, event_id, data.tag_ids)
    if existing["status"] == "published":
        notify_registrants(db, event_id, "event_updated", f"Обновлена программа: {data.title.strip()}")
    record_activity(db, user.id, "event_updated", f"Изменено мероприятие: {data.title.strip()}", event_id)
    return get_event(db, event_id)


class EventStatusChange(BaseModel):
    status: Literal["published", "cancelled"]


@router.patch("/manage/events/{event_id}/status")
def change_status(event_id: int, data: EventStatusChange, user: Staff, db: Database) -> Event:
    row = lock_staff_event(db, event_id, user)
    if row["status"] == data.status:
        return get_event(db, event_id)
    if row["status"] == "cancelled" or row["starts_at"] <= datetime.now(timezone.utc):
        raise HTTPException(409, "Статус мероприятия больше нельзя изменить")
    if data.status == "cancelled":
        notify_registrants(db, event_id, "event_cancelled", f"Мероприятие отменено: {row['title']}")
        db.execute(
            """
            UPDATE registrations SET status = 'cancelled', updated_at = now()
            WHERE event_id = %s AND status IN ('confirmed', 'waitlisted')
            """,
            (event_id,),
        )
    db.execute("UPDATE events SET status = %s WHERE id = %s", (data.status, event_id))
    kind = f"event_{data.status}"
    action = "Опубликовано" if data.status == "published" else "Отменено"
    message = f"{action} мероприятие: {row['title']}"
    record_activity(db, user.id, kind, message, event_id)
    db.execute(
        """
        INSERT INTO notifications (user_id, event_id, kind, message, created_at)
        SELECT u.id, %s, %s, %s, now() FROM users u JOIN roles r ON r.id = u.role_id
        WHERE u.id <> %s AND (r.code = 'admin' OR u.id = %s)
        """,
        (event_id, kind, message, user.id, row["organizer_id"]),
    )
    return get_event(db, event_id)
