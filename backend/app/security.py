"""Passwords (bcrypt), JWT tokens and the `get_current_user` / `require_role` dependencies.

Every route except login and demo-accounts must depend on `get_current_user` (CLAUDE.md §7.5).
Bank isolation itself lives in scope.py, not here.
"""
from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.db import get_db
from backend.app.models import User
from backend.app.timeutil import now

JWT_ALGORITHM = "HS256"

# auto_error=False so a missing header gives our own 401 (FastAPI's default would be 403)
_bearer = HTTPBearer(auto_error=False)


# ---------- passwords ----------
def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode("ascii")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("ascii"))
    except ValueError:
        return False


# ---------- tokens ----------
def create_access_token(user: User) -> str:
    """Signed JWT. `sub` = user_id. role/bank_id are informative only: the server always reloads the user."""
    issued = now()
    payload = {
        "sub": user.user_id,
        "role": user.role,
        "bank_id": user.bank_id,
        "iat": issued,
        "exp": issued + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


# ---------- dependencies ----------
def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Read the Bearer token, check it, and return the (active) user from the DB. 401 otherwise."""
    if creds is None or creds.scheme.lower() != "bearer":
        raise _unauthorized("Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token expired") from None
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid token") from None

    user = db.get(User, payload.get("sub"))
    if user is None or not user.active:
        raise _unauthorized("Invalid token")
    return user


def require_role(*roles: str):
    """Dependency factory: `Depends(require_role("central_admin"))` -> 403 for any other role."""

    def _check(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Forbidden for this role")
        return user

    return _check
