"""HTTP API for the web app."""

from typing import Annotated

from fastapi import Depends, FastAPI

from travel_agent.api import chat, extras, favourites, home_chat, jobs, keys, parking, places, plan, travel, trips
from travel_agent.api.auth import User
from travel_agent.api.deps import require_user

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(trips.router)
app.include_router(chat.router)
app.include_router(extras.router)
app.include_router(travel.router)
app.include_router(keys.router)
app.include_router(home_chat.router)
app.include_router(jobs.router)
app.include_router(plan.router)
app.include_router(places.router)
app.include_router(parking.router)
app.include_router(favourites.router)


@app.get("/api/health")
def health() -> dict:
	return {"status": "ok"}


@app.get("/api/me")
def read_me(user: Annotated[User, Depends(require_user)]) -> dict:
	return {"email": user.email}
