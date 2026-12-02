from contextlib import asynccontextmanager

from fastapi import FastAPI

from .database import migrate
from . import auth, events, feedback, registrations
from .demo import seed_demo


@asynccontextmanager
async def lifespan(app: FastAPI):
    migrate()
    seed_demo()
    yield


app = FastAPI(title="CampusEvents", version="0.2.0", lifespan=lifespan)
for router in (auth.router, events.router, registrations.router, feedback.router):
    app.include_router(router)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
