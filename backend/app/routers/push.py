from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.push import delete_subscription, get_vapid_public_key, save_subscription
from app.schemas import PushPublicKeyResponse, PushSubscribeRequest, PushUnsubscribeRequest

router = APIRouter(prefix="/api/push", tags=["push"])


@router.get("/public-key", response_model=PushPublicKeyResponse)
def public_key(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> PushPublicKeyResponse:
    return PushPublicKeyResponse(public_key=get_vapid_public_key(db))


@router.post("/subscribe")
def subscribe(
    body: PushSubscribeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, str]:
    save_subscription(db, user.id, body.endpoint, body.keys.p256dh, body.keys.auth)
    return {"status": "subscribed"}


@router.post("/unsubscribe")
def unsubscribe(
    body: PushUnsubscribeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, str]:
    delete_subscription(db, user.id, body.endpoint)
    return {"status": "unsubscribed"}
