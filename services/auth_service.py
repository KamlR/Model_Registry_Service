import os
from datetime import datetime, timedelta
from jose import jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from repositories.users_repo import UsersRepo

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

JWT_SECRET = os.getenv("JWT_SECRET")
JWT_ALG = os.getenv("JWT_ALG", "HS256")
JWT_EXPIRE_MIN = int(os.getenv("JWT_EXPIRE_MIN", "1440"))


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.users = UsersRepo(db)

    def hash_password(self, password: str) -> str:
        return pwd_context.hash(password)

    def verify_password(self, password: str, password_hash: str) -> bool:
        return pwd_context.verify(password, password_hash)

    def authenticate(self, email: str, password: str):
        user = self.users.get_by_email(email)
        if not user or not user.is_active:
            return None
        if not self.verify_password(password, user.password_hash):
            return None
        return user

    def issue_token(self, user_id: str, is_superuser: bool) -> str:
        now = datetime.utcnow()
        payload = {
            "sub": str(user_id),
            "is_superuser": bool(is_superuser),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=JWT_EXPIRE_MIN)).timestamp()),
        }
        return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)