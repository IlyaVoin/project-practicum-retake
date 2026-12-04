import hashlib
import hmac
import secrets
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from psycopg import Connection

from .activity import record_activity
from .database import connect

router = APIRouter(prefix="/api", tags=["Профиль"])
bearer = HTTPBearer(auto_error=False)
PASSWORD_ITERATIONS = 600_000


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return f"{salt.hex()}:{digest.hex()}"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def db_connection():
    with connect() as connection:
        yield connection


Database = Annotated[Connection, Depends(db_connection)]


class Profile(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    reminders_enabled: bool


class ProfileUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    reminders_enabled: bool


class Credentials(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class Signup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Profile


PROFILE_COLUMNS = "u.id, u.email, u.full_name, u.reminders_enabled, r.code AS role"
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def unauthorized():
    return HTTPException(401, "Войдите в аккаунт", headers={"WWW-Authenticate": "Bearer"})


def current_user(db: Database, auth: Bearer) -> Profile:
    if auth is None:
        raise unauthorized()
    row = db.execute(
        f"""
        SELECT {PROFILE_COLUMNS}
        FROM sessions AS s
        JOIN users AS u ON u.id = s.user_id
        JOIN roles AS r ON r.id = u.role_id
        WHERE s.token_hash = %s AND s.expires_at > now()
        """,
        (token_hash(auth.credentials),),
    ).fetchone()
    if row is None:
        raise unauthorized()
    return Profile(**row)


User = Annotated[Profile, Depends(current_user)]


def student(user: User) -> Profile:
    if user.role != "student":
        raise HTTPException(403, "Действие доступно студенту")
    return user


def staff(user: User) -> Profile:
    if user.role not in {"organizer", "admin"}:
        raise HTTPException(403, "Действие доступно организатору или администратору")
    return user


Student = Annotated[Profile, Depends(student)]
Staff = Annotated[Profile, Depends(staff)]


def create_session(db: Database, user: Profile) -> LoginResponse:
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE user_id = %s AND expires_at <= now()", (user.id,))
    db.execute(
        """
        INSERT INTO sessions (token_hash, user_id, expires_at)
        VALUES (%s, %s, now() + interval '24 hours')
        """,
        (token_hash(token), user.id),
    )
    return LoginResponse(access_token=token, user=user)


@router.post("/auth/register", status_code=201)
def signup(data: Signup, db: Database) -> LoginResponse:
    row = db.execute(
        """
        INSERT INTO users (role_id, email, full_name, password_hash)
        VALUES ((SELECT id FROM roles WHERE code = 'student'), %s, %s, %s)
        ON CONFLICT (lower(email)) DO NOTHING
        RETURNING id, email, full_name, reminders_enabled
        """,
        (data.email, data.full_name.strip(), password_hash(data.password)),
    ).fetchone()
    if row is None:
        raise HTTPException(409, "Аккаунт с такой электронной почтой уже существует")
    record_activity(db, row["id"], "account_created", "Создан аккаунт студента")
    return create_session(db, Profile(**row, role="student"))


@router.post("/auth/login")
def login(data: Credentials, db: Database) -> LoginResponse:
    row = db.execute(
        f"""
        SELECT {PROFILE_COLUMNS}, u.password_hash
        FROM users AS u JOIN roles AS r ON r.id = u.role_id
        WHERE lower(u.email) = lower(%s)
        """,
        (data.email.strip(),),
    ).fetchone()
    stored_hash = row.pop("password_hash") if row else ""
    salt = bytes.fromhex(stored_hash.split(":")[0]) if row else bytes(16)
    if not hmac.compare_digest(password_hash(data.password, salt), stored_hash):
        raise HTTPException(401, "Неверный email или пароль")

    return create_session(db, Profile(**row))


@router.post("/auth/logout", status_code=204)
def logout(db: Database, auth: Bearer) -> Response:
    if auth is not None:
        db.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash(auth.credentials),))
    return Response(status_code=204)


@router.get("/me")
def profile(user: User) -> Profile:
    return user


@router.patch("/me")
def update_profile(data: ProfileUpdate, user: User, db: Database) -> Profile:
    db.execute(
        "UPDATE users SET full_name = %s, reminders_enabled = %s WHERE id = %s",
        (data.full_name.strip(), data.reminders_enabled, user.id),
    )
    record_activity(db, user.id, "profile_updated", "Настройки профиля обновлены")
    return user.model_copy(update={"full_name": data.full_name.strip(), "reminders_enabled": data.reminders_enabled})


class ActivityEntry(BaseModel):
    id: int
    kind: str
    message: str
    event_id: int | None
    created_at: datetime


@router.get("/me/activity")
def activity_history(
    user: User, db: Database, q: str = "", kind: str | None = None, event_id: int | None = None,
    created_from: datetime | None = None, created_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ActivityEntry]:
    rows = db.execute(
        """
        SELECT id, kind, message, event_id, created_at FROM activity_log
        WHERE user_id = %s AND strpos(lower(message), lower(%s)) > 0
          AND (%s::text IS NULL OR kind = %s)
          AND (%s::int IS NULL OR event_id = %s)
          AND (%s::timestamptz IS NULL OR created_at >= %s)
          AND (%s::timestamptz IS NULL OR created_at <= %s)
        ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s
        """,
        (user.id, q.strip(), kind, kind, event_id, event_id, created_from, created_from,
         created_to, created_to, limit, offset),
    )
    return [ActivityEntry(**row) for row in rows]
