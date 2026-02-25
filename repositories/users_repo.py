from sqlalchemy.orm import Session
from db.models import User


class UsersRepo:
    def __init__(self, db: Session):
        self.db = db

    def get_by_email(self, email: str) -> User | None:
        return self.db.query(User).filter(User.email == email).one_or_none()

    def get_by_id(self, user_id):
        return self.db.query(User).filter(User.id == user_id).one_or_none()

    def create_user(self, email: str, password_hash: str, is_superuser: bool = False) -> User:
        user = User(email=email, password_hash=password_hash, is_superuser=is_superuser)
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user) # тут вопрос
        return user