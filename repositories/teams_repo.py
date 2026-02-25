from sqlalchemy.orm import Session
from db.models import Team, TeamMember


class TeamsRepo:
    def __init__(self, db: Session):
        self.db = db

    def create_team(self, name: str, description: str | None) -> Team:
        team = Team(name=name, description=description)
        self.db.add(team)
        self.db.commit()
        self.db.refresh(team)
        return team

    def get_team(self, team_id) -> Team | None:
        return self.db.query(Team).filter(Team.id == team_id).one_or_none()

    def add_member(self, team_id, user_id, role: str) -> TeamMember:
        member = TeamMember(team_id=team_id, user_id=user_id, role=role)
        self.db.add(member)
        self.db.commit()
        self.db.refresh(member)
        return member

    def get_member(self, team_id, user_id) -> TeamMember | None:
        return (
            self.db.query(TeamMember)
            .filter(TeamMember.team_id == team_id, TeamMember.user_id == user_id)
            .one_or_none()
        )

    def update_member_role(self, membership: TeamMember, role: str) -> TeamMember:
        membership.role = role
        self.db.add(membership)
        self.db.commit()
        self.db.refresh(membership)
        return membership