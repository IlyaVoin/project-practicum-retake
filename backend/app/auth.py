import hashlib
import hmac
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from psycopg import Connection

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

    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE user_id = %s AND expires_at <= now()", (row["id"],))
    db.execute(
        """
        INSERT INTO sessions (token_hash, user_id, expires_at)
        VALUES (%s, %s, now() + interval '24 hours')
        """,
        (token_hash(token), row["id"]),
    )
    return LoginResponse(access_token=token, user=Profile(**row))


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
    return user.model_copy(update={"full_name": data.full_name.strip(), "reminders_enabled": data.reminders_enabled})
