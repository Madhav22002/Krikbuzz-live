import asyncio
import json
import logging

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from py_vapid.utils import b64urlencode
from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import AppSetting, PushSubscription

logger = logging.getLogger(__name__)

VAPID_PRIVATE_KEY = "vapid_private_pem"
VAPID_PUBLIC_KEY = "vapid_public_key"


def _public_key_from_vapid(vapid: Vapid) -> str:
    raw = vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    encoded = b64urlencode(raw)
    return encoded.decode("ascii") if isinstance(encoded, bytes) else encoded


def ensure_vapid_keys(db: Session) -> None:
    private_row = db.get(AppSetting, VAPID_PRIVATE_KEY)
    public_row = db.get(AppSetting, VAPID_PUBLIC_KEY)
    if private_row is not None and public_row is not None:
        return
    vapid = Vapid()
    vapid.generate_keys()
    private_pem = vapid.private_pem()
    if isinstance(private_pem, bytes):
        private_pem = private_pem.decode("ascii")
    db.merge(AppSetting(key=VAPID_PRIVATE_KEY, value=private_pem))
    db.merge(AppSetting(key=VAPID_PUBLIC_KEY, value=_public_key_from_vapid(vapid)))
    db.commit()


def get_vapid_public_key(db: Session) -> str:
    ensure_vapid_keys(db)
    row = db.get(AppSetting, VAPID_PUBLIC_KEY)
    if row is None:
        raise RuntimeError("VAPID public key is missing")
    return row.value


def _load_vapid(db: Session) -> Vapid:
    ensure_vapid_keys(db)
    row = db.get(AppSetting, VAPID_PRIVATE_KEY)
    if row is None:
        raise RuntimeError("VAPID private key is missing")
    return Vapid.from_pem(row.value.encode("utf-8"))


def save_subscription(db: Session, user_id, endpoint: str, p256dh: str, auth: str) -> PushSubscription:
    existing = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if existing is None:
        existing = PushSubscription(user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth)
        db.add(existing)
    else:
        existing.user_id = user_id
        existing.p256dh = p256dh
        existing.auth = auth
    db.commit()
    db.refresh(existing)
    return existing


def delete_subscription(db: Session, user_id, endpoint: str) -> None:
    existing = db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == endpoint,
            PushSubscription.user_id == user_id,
        )
    )
    if existing is not None:
        db.delete(existing)
        db.commit()


def _send_one(vapid: Vapid, subscription: PushSubscription, payload: str) -> int | None:
    try:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
            },
            data=payload,
            vapid_private_key=vapid,
            vapid_claims={"sub": get_settings().vapid_subject},
            ttl=120,
            timeout=10,
        )
        return None
    except WebPushException as exc:
        logger.info("Web push failed for a subscription: %s", exc)
        return exc.status_code


def send_wicket_push(match_id: str, ball: dict) -> None:
    db = SessionLocal()
    try:
        subscriptions = list(db.scalars(select(PushSubscription)).all())
        if not subscriptions:
            return
        vapid = _load_vapid(db)
        batter = ball.get("batter") or "Batter"
        bowler = ball.get("bowler") or "Bowler"
        wicket_type = ball.get("wicket_type") or "out"
        payload = json.dumps(
            {
                "title": "Wicket!",
                "body": f"{batter} {wicket_type} · {ball.get('runs')}/{ball.get('wickets')} ({ball.get('overs')}) · {bowler}",
                "matchId": match_id,
                "seq": ball.get("seq"),
                "tag": f"wicket-{match_id}-{ball.get('seq')}",
                "url": "/",
            }
        )
        stale: list[PushSubscription] = []
        for subscription in subscriptions:
            status = _send_one(vapid, subscription, payload)
            if status in {404, 410}:
                stale.append(subscription)
        for subscription in stale:
            db.delete(subscription)
        if stale:
            db.commit()
    finally:
        db.close()


async def notify_wicket(match_id: str, ball: dict) -> None:
    await asyncio.to_thread(send_wicket_push, match_id, ball)
