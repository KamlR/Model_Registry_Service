from fastapi import FastAPI
from db.database import init_db
from routes.user_teams import router as user_teams_router
from routes.auth import router as auth_router
from routes.models import router as models_router
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()

app = FastAPI(lifespan=lifespan)

@app.get("/")
async def root():
    return {"message": "Model Registry MVP is running"}

app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(user_teams_router, prefix="/api", tags=["users-teams"])
app.include_router(models_router, prefix="/api", tags=["models"])