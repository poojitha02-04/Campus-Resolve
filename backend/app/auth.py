from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas import TokenData

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()

AUTHORITY_ROLES = ("authority", "hod", "principal")
ESCALATION_ROLES = ("hod", "principal", "admin")


def verify_password(plain: str, hashed: str) -> bool:
    if not plain or not hashed:
        return False
    return pwd_context.verify(plain, hashed)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def hash_setup_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_setup_token(expires_hours: int = 24) -> tuple[str, str, datetime]:
    """Generate a single-use, expiring setup token and its SHA-256 hash."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_setup_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=expires_hours)
    return raw_token, token_hash, expires_at


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    if "sub" in to_encode:
        to_encode["sub"] = str(to_encode["sub"])
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> TokenData:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id_str: str = payload.get("sub")
        user_type: str = payload.get("type")
        if not user_id_str or not user_type:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
            )
        return TokenData(user_id=int(user_id_str), user_type=user_type)
    except (JWTError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


PORTAL_REDIRECT_MAP = {
    "student": "student-dashboard.html",
    "authority": "staff-dashboard.html",
    "hod": "staff-dashboard.html",
    "principal": "staff-dashboard.html",
    "admin": "admin-dashboard.html",
}


def get_portal_redirect_url(role: str) -> str:
    """Return the portal dashboard path for an authenticated user role."""
    return PORTAL_REDIRECT_MAP.get(role, "index.html")


def authenticate_user(identifier: str, password: str, db: Session) -> Optional[User]:
    """
    Unified authenticator across Student, Authority/HOD/Principal, and Admin accounts.
    Matches email (case-insensitive), admission number, or admin username, then verifies bcrypt hash.
    """
    ident = (identifier or "").strip()
    if not ident or not password:
        return None

    user = (
        db.query(User)
        .filter(
            or_(
                func.lower(User.email) == ident.lower(),
                User.admission_number == ident,
                (User.role == "admin") & (User.username == ident),
            )
        )
        .first()
    )
    if not user:
        return None
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )
    if user.role == "student" and (user.password_setup_required or not user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="First-time password setup required. Please use an admin-issued setup token.",
        )
    if not user.hashed_password or not verify_password(password, user.hashed_password):
        return None
    return user


def authenticate_student(identifier: str, password: str, db: Session) -> Optional[User]:
    """Authenticate student by email or admission number and password."""
    ident = identifier.strip()
    student = (
        db.query(User)
        .filter(
            User.role == "student",
            or_(User.email == ident, User.admission_number == ident),
        )
        .first()
    )
    if not student:
        return None
    if not student.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )
    if student.password_setup_required or not student.hashed_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="First-time password setup required. Please use an admin-issued setup token.",
        )
    if not verify_password(password, student.hashed_password):
        return None
    return student


def authenticate_admin(username: str, password: str, db: Session) -> Optional[User]:
    admin = (
        db.query(User)
        .filter(
            User.role == "admin",
            or_(User.username == username, User.email == username),
        )
        .first()
    )
    if not admin or not admin.is_active:
        return None
    if not verify_password(password, admin.hashed_password):
        return None
    return admin


def authenticate_authority(email: str, password: str, db: Session) -> Optional[User]:
    user = (
        db.query(User)
        .filter(
            User.email == email,
            User.role.in_(AUTHORITY_ROLES),
        )
        .first()
    )
    if not user or not user.is_active:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


# Backward-compatible alias
authenticate_staff = authenticate_authority


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    """Resolve authenticated active User from JWT token."""
    token_data = decode_token(credentials.credentials)
    user = db.query(User).filter(User.id == token_data.user_id).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )
    if user.role != token_data.user_type:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token role mismatch",
        )
    return user


def get_current_student(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Student access required",
        )
    return current_user


def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return current_user


def get_current_authority(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in AUTHORITY_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authority access required",
        )
    return current_user


# Backward-compatible alias
get_current_staff = get_current_authority


def get_authority_or_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in (*AUTHORITY_ROLES, "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authority or Admin access required",
        )
    return current_user


# Backward-compatible alias
get_staff_or_admin = get_authority_or_admin


def get_escalation_runner(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in ESCALATION_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="HOD, Principal, or Admin access required",
        )
    return current_user
