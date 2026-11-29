"""User & RBAC persistence repository."""

from __future__ import annotations

import json
from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from archsynth.domain.models import Role, UserPreferences, UserRecord
from archsynth.storage.models import UserORM


class UserSqlRepository:
    """SQL repository dedicated to user accounts, RBAC roles, and per-user preferences."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def create(self, user: UserRecord, password_hash: str) -> UserRecord:
        with self._sessions() as session:
            row = UserORM(
                id=user.id,
                email=user.email.lower(),
                full_name=user.full_name,
                password_hash=password_hash,
                role=user.role.value,
                is_active=user.is_active,
                preferences_json=user.preferences.model_dump_json(),
                created_at=user.created_at,
            )
            session.add(row)
            session.commit()
            return self._to_record(row)

    def get_by_email(self, email: str) -> Optional[Tuple[UserRecord, str]]:
        with self._sessions() as session:
            row = session.scalar(select(UserORM).where(UserORM.email == email.lower()))
            return (self._to_record(row), row.password_hash) if row is not None else None

    def get_by_id(self, user_id: str) -> Optional[UserRecord]:
        with self._sessions() as session:
            row = session.get(UserORM, user_id)
            return self._to_record(row) if row is not None else None

    def list_all(self) -> List[UserRecord]:
        with self._sessions() as session:
            rows = session.scalars(select(UserORM).order_by(UserORM.created_at.asc())).all()
            return [self._to_record(r) for r in rows]

    def update_role(self, user_id: str, role: Role) -> Optional[UserRecord]:
        with self._sessions() as session:
            row = session.get(UserORM, user_id)
            if row is None:
                return None
            row.role = role.value
            session.commit()
            session.refresh(row)
            return self._to_record(row)

    def update_preferences(self, user_id: str, preferences: UserPreferences) -> Optional[UserRecord]:
        with self._sessions() as session:
            row = session.get(UserORM, user_id)
            if row is None:
                return None
            row.preferences_json = preferences.model_dump_json()
            session.commit()
            session.refresh(row)
            return self._to_record(row)

    def update_profile(
        self,
        user_id: str,
        *,
        email: Optional[str] = None,
        full_name: Optional[str] = None,
        role: Optional[Role] = None,
        is_active: Optional[bool] = None,
        password_hash: Optional[str] = None,
    ) -> Optional[UserRecord]:
        with self._sessions() as session:
            row = session.get(UserORM, user_id)
            if row is None:
                return None
            if email is not None:
                row.email = email.lower()
            if full_name is not None:
                row.full_name = full_name
            if role is not None:
                row.role = role.value
            if is_active is not None:
                row.is_active = is_active
            if password_hash is not None:
                row.password_hash = password_hash
            session.commit()
            session.refresh(row)
            return self._to_record(row)

    def delete(self, user_id: str) -> bool:
        with self._sessions() as session:
            row = session.get(UserORM, user_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    @staticmethod
    def _to_record(row: UserORM) -> UserRecord:
        raw_prefs = getattr(row, "preferences_json", "{}") or "{}"
        try:
            prefs = UserPreferences.model_validate(json.loads(raw_prefs))
        except Exception:
            prefs = UserPreferences()
        return UserRecord(
            id=row.id,
            email=row.email,
            full_name=row.full_name,
            role=Role(row.role),
            is_active=row.is_active,
            preferences=prefs,
            created_at=row.created_at,
        )
