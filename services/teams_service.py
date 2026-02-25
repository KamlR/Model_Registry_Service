from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from repositories.teams_repo import TeamsRepo
from repositories.users_repo import UsersRepo

VALID_ROLES = {"admin", "member", "viewer"}


class TeamsService:
    def __init__(self, db: Session):
        self.db = db
        self.teams = TeamsRepo(db)
        self.users = UsersRepo(db)

    def create_team(self, actor_is_superuser: bool, name: str, description: str | None):
        if not actor_is_superuser:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only system admin can create teams")
        return self.teams.create_team(name=name, description=description)

    def add_member(self, actor_is_superuser: bool, team_id, email: str, role: str):
        if not actor_is_superuser:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only system admin can add members (MVP)")

        if role not in VALID_ROLES:
            raise HTTPException(status_code=400, detail=f"Invalid role. Allowed: {sorted(VALID_ROLES)}")

        team = self.teams.get_team(team_id)
        if not team:
            raise HTTPException(status_code=404, detail="Team not found")

        user = self.users.get_by_email(email)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        existing = self.teams.get_member(team_id, user.id)
        if existing:
            raise HTTPException(status_code=409, detail="User already in team")

        return self.teams.add_member(team_id=team_id, user_id=user.id, role=role)

    def change_member_role(self, actor_is_superuser: bool, team_id, user_id, role: str):
        if not actor_is_superuser:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only system admin can change roles (MVP)")

        if role not in VALID_ROLES:
            raise HTTPException(status_code=400, detail=f"Invalid role. Allowed: {sorted(VALID_ROLES)}")

        member = self.teams.get_member(team_id, user_id)
        if not member:
            raise HTTPException(status_code=404, detail="Membership not found")

        return self.teams.update_member_role(member, role=role)