import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from jose import jwt, JWTError
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from db.database import db_session
from repositories.users_repo import UsersRepo
from services.teams_service import TeamsService
from services.auth_service import AuthService

router = APIRouter()

JWT_SECRET = os.getenv("JWT_SECRET")
JWT_ALG = os.getenv("JWT_ALG", "HS256")


class Actor(BaseModel):
    user_id: UUID
    is_superuser: bool


def get_actor(
    authorization: Annotated[str | None, Header()] = None,
) -> Actor:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing Bearer token")

    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
        user_id = payload.get("sub")
        is_superuser = bool(payload.get("is_superuser", False))
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        return Actor(user_id=UUID(user_id), is_superuser=is_superuser)
    except (JWTError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")


class CreateTeamRequest(BaseModel):
    name: str
    description: str | None = None


class TeamResponse(BaseModel):
    id: UUID
    name: str
    description: str | None = None


class CreateUserRequest(BaseModel):
    email: EmailStr
    password: str
    is_superuser: bool = False  # обычно false, true только если надо


class UserResponse(BaseModel):
    id: UUID
    email: EmailStr
    is_active: bool
    is_superuser: bool


class AddMemberRequest(BaseModel):
    email: EmailStr
    role: str  # admin|member|viewer


class TeamMemberResponse(BaseModel):
    id: UUID
    team_id: UUID
    user_id: UUID
    role: str


class ChangeRoleRequest(BaseModel):
    role: str


@router.post("/users", response_model=UserResponse)
def create_user(
    payload: CreateUserRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    if not actor.is_superuser:
        raise HTTPException(status_code=403, detail="Only system admin can create users (MVP)")

    users = UsersRepo(db)
    if users.get_by_email(payload.email):
        raise HTTPException(status_code=409, detail="User already exists")

    auth = AuthService(db)
    u = users.create_user(
        email=payload.email,
        password_hash=auth.hash_password(payload.password),
        is_superuser=payload.is_superuser,
    )
    return UserResponse(id=u.id, email=u.email, is_active=u.is_active, is_superuser=u.is_superuser)


@router.post("/teams", response_model=TeamResponse)
def create_team(
    payload: CreateTeamRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = TeamsService(db)
    t = svc.create_team(actor_is_superuser=actor.is_superuser, name=payload.name, description=payload.description)
    return TeamResponse(id=t.id, name=t.name, description=t.description)


@router.post("/teams/{team_id}/members", response_model=TeamMemberResponse)
def add_team_member(
    team_id: UUID,
    payload: AddMemberRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = TeamsService(db)
    m = svc.add_member(actor_is_superuser=actor.is_superuser, team_id=team_id, email=payload.email, role=payload.role)
    return TeamMemberResponse(id=m.id, team_id=m.team_id, user_id=m.user_id, role=m.role)


@router.patch("/teams/{team_id}/members/{user_id}/role", response_model=TeamMemberResponse)
def change_member_role(
    team_id: UUID,
    user_id: UUID,
    payload: ChangeRoleRequest,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(db_session),
):
    svc = TeamsService(db)
    m = svc.change_member_role(
        actor_is_superuser=actor.is_superuser,
        team_id=team_id,
        user_id=user_id,
        role=payload.role,
    )
    return TeamMemberResponse(id=m.id, team_id=m.team_id, user_id=m.user_id, role=m.role)