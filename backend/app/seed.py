from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Match, User
from app.push import ensure_vapid_keys
from app.security import hash_password
from app.tournament import ensure_tournament


def seed_data(db: Session) -> None:
    settings = get_settings()
    ensure_tournament(db)

    if settings.admin_email and settings.admin_password:
        email = settings.admin_email.lower()
        admin = db.scalar(select(User).where(User.email == email))
        if admin is None:
            existing_admin = db.scalar(select(User).where(User.role == "ADMIN"))
            if existing_admin is not None:
                existing_admin.email = email
                existing_admin.name = settings.admin_name or "Admin"
                existing_admin.password_hash = hash_password(settings.admin_password)
            else:
                db.add(
                    User(
                        email=email,
                        password_hash=hash_password(settings.admin_password),
                        name=settings.admin_name or "Admin",
                        role="ADMIN",
                    )
                )

    if settings.fan_email and settings.fan_password:
        fan_email = settings.fan_email.lower()
        fan = db.scalar(select(User).where(User.email == fan_email))
        if fan is None:
            db.add(
                User(
                    email=fan_email,
                    password_hash=hash_password(settings.fan_password),
                    name=settings.fan_name or "Fan",
                    role="FAN",
                )
            )
        elif fan.role != "FAN":
            fan.role = "FAN"

    db.commit()
    ensure_vapid_keys(db)
