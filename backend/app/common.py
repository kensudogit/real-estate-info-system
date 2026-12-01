"""認証（PoC は開発用ヘッダ X-User）・エラー・監査。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AuditLog, User


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or {}


@dataclass(frozen=True)
class Principal:
    login: str
    display_name: str
    role: str  # admin / staff / owner
    owner_id: uuid.UUID | None

    @property
    def is_staff(self) -> bool:
        return self.role in ("admin", "staff")


def current_user(x_user: str | None = Header(default=None), db: Session = Depends(get_db)) -> Principal:
    if not x_user:
        raise ApiError(401, "UNAUTHENTICATED", "ログインが必要です")
    u = db.execute(select(User).where(User.login == x_user)).scalar_one_or_none()
    if u is None:
        raise ApiError(401, "UNAUTHENTICATED", "ユーザーが見つかりません")
    return Principal(u.login, u.display_name, u.role, u.owner_id)


def staff_only(user: Principal = Depends(current_user)) -> Principal:
    if not user.is_staff:
        raise ApiError(403, "FORBIDDEN", "社員のみ利用できます")
    return user


def admin_only(user: Principal = Depends(current_user)) -> Principal:
    if user.role != "admin":
        raise ApiError(403, "FORBIDDEN", "管理者のみ利用できます")
    return user


def audit(db: Session, actor: Principal | str, action: str, target: str | None = None, detail: dict | None = None) -> None:
    db.add(AuditLog(actor=actor if isinstance(actor, str) else actor.login, action=action, target=target, detail=detail))
