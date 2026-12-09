from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.db import get_db
from server.models import AdminUser, utcnow_naive
from server.schemas import AdminCreateRequest, LoginRequest, TokenResponse
from server.security import (
    create_access_token,
    get_current_admin,
    hash_password,
    require_superadmin,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Admin Auth"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.execute(select(AdminUser).where(AdminUser.username == payload.username)).scalar_one_or_none()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    user.last_login_at = utcnow_naive()
    db.commit()
    token = create_access_token(username=user.username, role=user.role)
    return TokenResponse(access_token=token, username=user.username, role=user.role)


@router.get("/me")
def get_me(admin: dict = Depends(get_current_admin)):
    return {"username": admin["sub"], "role": admin["role"]}


@router.get("/admins")
def list_admins(db: Session = Depends(get_db), _: dict = Depends(require_superadmin)):
    users = db.execute(select(AdminUser).order_by(AdminUser.id)).scalars().all()
    return [
        {
            "id": u.id,
            "username": u.username,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": u.is_active,
            "last_login_at": u.last_login_at,
            "created_at": u.created_at,
        }
        for u in users
    ]


@router.post("/admins")
def create_admin(
    payload: AdminCreateRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_superadmin),
):
    existing = db.execute(select(AdminUser).where(AdminUser.username == payload.username)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Username already exists")

    user = AdminUser(
        username=payload.username,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"id": user.id, "username": user.username, "role": user.role}
