"""
routers/webhooks.py — Webhook CRUD, test endpoint, and incoming receiver.
Tasks 8.9 & 8.5 (WhatsApp bridge)

Endpoints:
    POST   /webhooks/                  — create webhook (admin)
    GET    /webhooks/                  — list webhooks (admin)
    GET    /webhooks/{id}              — get webhook (admin)
    PUT    /webhooks/{id}              — update webhook (admin)
    DELETE /webhooks/{id}              — delete webhook (admin)
    POST   /webhooks/{id}/test         — fire test event (admin)
    POST   /webhooks/incoming/{id}     — receive inbound webhook (public, HMAC-verified)

    POST   /internal/whatsapp/message — WhatsApp sidecar → API bridge (Task 8.5)
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import uuid
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import AsyncSessionLocal
from core.dependencies import get_db, require_admin
from models.message import Message
from models.user import User
from models.webhook import Webhook

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
internal_router = APIRouter(prefix="/internal", tags=["internal"])

# ── Schemas ───────────────────────────────────────────────────────────────────


class WebhookCreate(BaseModel):
    name: str
    url: str
    events: list[str]
    secret: str = ""
    enabled: bool = True


class WebhookUpdate(BaseModel):
    name: str | None = None
    url: str | None = None
    events: list[str] | None = None
    secret: str | None = None
    enabled: bool | None = None


class WebhookResponse(BaseModel):
    id: uuid.UUID
    name: str
    url: str
    events: list[str]
    enabled: bool
    last_triggered: Any = None
    created_at: Any = None

    model_config = {"from_attributes": True}


class WhatsAppInboundMessage(BaseModel):
    jid: str                    # sender JID (WhatsApp ID)
    message: str                # text content
    media_url: str | None = None
    metadata: dict[str, Any] = {}


# ── CRUD ──────────────────────────────────────────────────────────────────────


@router.post("/", response_model=WebhookResponse, status_code=status.HTTP_201_CREATED)
async def create_webhook(
    payload: WebhookCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_admin)],
) -> WebhookResponse:
    """Create a new webhook destination (admin only)."""
    wh = Webhook(
        id=uuid.uuid4(),
        name=payload.name,
        url=payload.url,
        events=payload.events,
        secret=payload.secret or settings.webhook_secret,
        enabled=payload.enabled,
        created_by=current_user.id,
    )
    db.add(wh)
    await db.commit()
    await db.refresh(wh)
    return WebhookResponse.model_validate(wh)


@router.get("/", response_model=list[WebhookResponse])
async def list_webhooks(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin)],
) -> list[WebhookResponse]:
    """List all webhooks (admin only)."""
    result = await db.execute(select(Webhook).order_by(Webhook.created_at.desc()))
    webhooks = result.scalars().all()
    return [WebhookResponse.model_validate(wh) for wh in webhooks]


@router.get("/{webhook_id}", response_model=WebhookResponse)
async def get_webhook(
    webhook_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin)],
) -> WebhookResponse:
    """Get a webhook by ID (admin only)."""
    wh = await db.get(Webhook, webhook_id)
    if wh is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    return WebhookResponse.model_validate(wh)


@router.put("/{webhook_id}", response_model=WebhookResponse)
async def update_webhook(
    webhook_id: uuid.UUID,
    payload: WebhookUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin)],
) -> WebhookResponse:
    """Update a webhook (admin only)."""
    wh = await db.get(Webhook, webhook_id)
    if wh is None:
        raise HTTPException(status_code=404, detail="Webhook not found")

    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(wh, field, value)

    await db.commit()
    await db.refresh(wh)
    return WebhookResponse.model_validate(wh)


@router.delete("/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_webhook(
    webhook_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin)],
) -> Response:
    """Delete a webhook (admin only)."""
    wh = await db.get(Webhook, webhook_id)
    if wh is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    await db.delete(wh)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Test endpoint ─────────────────────────────────────────────────────────────


@router.post("/{webhook_id}/test")
async def test_webhook(
    webhook_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin)],
) -> dict[str, Any]:
    """Fire a test event to a webhook and return the delivery result."""
    wh = await db.get(Webhook, webhook_id)
    if wh is None:
        raise HTTPException(status_code=404, detail="Webhook not found")

    from channels.webhook_adapter import dispatch_webhook

    success = await dispatch_webhook(
        url=wh.url,
        event="webhook.test",
        payload={"webhook_id": str(webhook_id), "test": True},
        secret=wh.secret or settings.webhook_secret,
    )
    return {"delivered": success, "webhook_id": str(webhook_id)}


# ── Incoming webhook receiver ─────────────────────────────────────────────────


@router.post("/incoming/{webhook_id}", status_code=status.HTTP_200_OK)
async def receive_incoming_webhook(
    webhook_id: uuid.UUID,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    x_hub_signature_256: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """
    Receive an inbound webhook payload.

    Verifies HMAC-SHA256 signature (X-Hub-Signature-256 header).
    Routes the payload through the channel router.
    """
    wh = await db.get(Webhook, webhook_id)
    if wh is None or not wh.enabled:
        raise HTTPException(status_code=404, detail="Webhook not found or disabled")

    body = await request.body()
    secret = wh.secret or settings.webhook_secret

    from channels.webhook_adapter import verify_hmac_signature

    if not verify_hmac_signature(body, x_hub_signature_256 or "", secret):
        raise HTTPException(status_code=401, detail="Invalid HMAC signature")

    # Parse and route via channel router
    import json as _json

    try:
        data = _json.loads(body)
    except _json.JSONDecodeError:
        data = {"raw": body.decode(errors="replace")}

    content = data.get("message", data.get("text", str(data)))

    from services.channel_router import InboundMessage, get_channel_router

    msg = InboundMessage(
        channel="webhook",
        channel_user_id=str(webhook_id),
        content=content,
        metadata={"webhook_id": str(webhook_id), "payload": data},
    )
    result = await get_channel_router().route(msg, db)

    # Update last_triggered
    from datetime import datetime, timezone

    wh.last_triggered = datetime.now(tz=timezone.utc)
    await db.commit()

    return {"status": "received", "reply": result.reply}


# ── WhatsApp bridge (Task 8.5) ─────────────────────────────────────────────────


@internal_router.post("/whatsapp/message", status_code=status.HTTP_200_OK)
async def whatsapp_inbound(
    payload: WhatsAppInboundMessage,
    db: Annotated[AsyncSession, Depends(get_db)],
    x_sidecar_secret: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """
    WhatsApp sidecar → API bridge.

    The Node.js sidecar POSTs received messages here.  A shared secret header
    (X-Sidecar-Secret) prevents external abuse.  The message is then routed
    through the channel router.

    Outgoing replies are sent back via Redis pub/sub `wa:outgoing` (the sidecar
    subscribes to that channel and forwards to WhatsApp).
    """
    if not settings.whatsapp_enabled:
        raise HTTPException(status_code=503, detail="WhatsApp integration disabled")

    # Validate sidecar secret to prevent unauthenticated calls
    expected = settings.webhook_secret  # reuse as sidecar shared secret
    if not hmac.compare_digest(x_sidecar_secret or "", expected):
        raise HTTPException(status_code=401, detail="Invalid sidecar secret")

    from services.channel_router import InboundMessage, get_channel_router

    msg = InboundMessage(
        channel="whatsapp",
        channel_user_id=payload.jid,
        content=payload.message,
        metadata={
            "jid": payload.jid,
            "media_url": payload.media_url,
            **payload.metadata,
        },
    )
    result = await get_channel_router().route(msg, db)

    # Publish outgoing reply to Redis for the sidecar to deliver
    if result.reply:
        import json as _json

        from core.redis_client import get_redis

        redis = await get_redis()
        await redis.publish(
            "wa:outgoing",
            _json.dumps({"jid": payload.jid, "text": result.reply}),
        )

    return {"status": "routed", "reply": result.reply}
