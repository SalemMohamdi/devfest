"""BE-3 — /api/auth/login, /api/auth/me, /api/auth/demo-accounts (ARCHITECTURE.md §7.1)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.db import get_db
from backend.app.models import User
from backend.app.schemas import LoginIn, LoginOut, UserOut
from backend.app.security import create_access_token, get_current_user, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, db: Session = Depends(get_db)) -> LoginOut:
    """Public. Same 401 for unknown user, wrong password or inactive account (don't reveal which)."""
    user = db.get(User, body.user_id.strip())
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user_id or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return LoginOut(access_token=create_access_token(user), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.get("/demo-accounts", response_model=list[UserOut])
def demo_accounts(db: Session = Depends(get_db)) -> list[User]:
    """Public, DEMO_MODE only (404 otherwise). Lists active accounts for the login buttons. No passwords."""
    if not settings.demo_mode:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Not found")
    return list(db.scalars(select(User).where(User.active.is_(True)).order_by(User.user_id)))
