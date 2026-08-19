"""用户数据访问层"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import User


def get_by_username(db: Session, username: str) -> User | None:
    return db.execute(
        select(User).where(User.username == username)
    ).scalar_one_or_none()


def get_by_id(db: Session, user_id: str) -> User | None:
    return db.execute(
        select(User).where(User.id == user_id)
    ).scalar_one_or_none()


def create(db: Session, username: str, password_hash: str) -> User:
    user = User(username=username, password_hash=password_hash)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
