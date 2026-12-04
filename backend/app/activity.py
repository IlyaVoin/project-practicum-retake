from psycopg import Connection


def record_activity(
    db: Connection, user_id: int, kind: str, message: str, event_id: int | None = None,
):
    db.execute(
        "INSERT INTO activity_log (user_id, kind, message, event_id) VALUES (%s, %s, %s, %s)",
        (user_id, kind, message, event_id),
    )
