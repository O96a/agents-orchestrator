"""
routers/orchestrator.py — Orchestrator REST endpoints and WebSocket streaming.

Phase 4, Tasks 4.10 and 4.11:
  POST   /orchestrator/chat
  GET    /orchestrator/sessions
  GET    /orchestrator/sessions/{id}
  DELETE /orchestrator/sessions/{id}
  GET    /orchestrator/recommendations
  WS     /ws/orchestrator
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Annotated

import psutil
from fastapi import APIRouter, Depends, HTTPException, Response, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.dependencies import get_current_user
from models.user import User
from schemas.orchestrator import (
    OrchestratorChatRequest,
    OrchestratorChatResponse,
    RecommendationResponse,
    SessionDetailResponse,
    SessionResponse,
)
from services import orchestrator, resource_guard, template_registry

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/orchestrator", tags=["orchestrator"])


# ── Chat endpoint (Task 4.10) ─────────────────────────────────────────────────


@router.post("/chat", response_model=OrchestratorChatResponse)
async def orchestrator_chat(
    payload: OrchestratorChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> OrchestratorChatResponse:
    """
    Send a message to the orchestrator.

    If `session_id` is null a new session is created automatically.
    """
    session_id = payload.session_id
    if session_id is None:
        session = await orchestrator.create_session(db, current_user.id)
        session_id = session.id

    try:
        return await orchestrator.chat(
            session_id=session_id,
            user_id=current_user.id,
            user_message=payload.message,
            db=db,
            model_override=payload.model_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


# ── Session CRUD ──────────────────────────────────────────────────────────────


@router.get("/sessions", response_model=list[SessionResponse])
async def list_sessions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[SessionResponse]:
    """List all orchestrator sessions for the current user, newest first."""
    sessions = await orchestrator.list_sessions(db, current_user.id)
    return [
        SessionResponse(
            id=s.id,
            title=s.title,
            created_at=s.created_at,
            updated_at=s.updated_at,
            message_count=len(s.messages or []),
        )
        for s in sessions
    ]


@router.get("/sessions/{session_id}", response_model=SessionDetailResponse)
async def get_session(
    session_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SessionDetailResponse:
    """Return a session with its full message history and context."""
    session = await orchestrator.get_session(db, session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return SessionDetailResponse(
        id=session.id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
        message_count=len(session.messages or []),
        messages=session.messages or [],
        context=session.context or {},
    )


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_session(
    session_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    """Delete an orchestrator session from PostgreSQL and Redis."""
    deleted = await orchestrator.delete_session(db, session_id, current_user.id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Conversation Export (Issue #20) ───────────────────────────────────────────

@router.get("/sessions/{session_id}/export")
async def export_session(
    session_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    format: str = "markdown",
) -> StreamingResponse:
    """Export an orchestrator conversation as Markdown or JSON.

    Query parameter ``format`` accepts ``markdown`` (default) or ``json``.
    Returns a downloadable file. (Issue #20)
    """
    import io
    import json as json_lib

    if format not in ("markdown", "json"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="format must be 'markdown' or 'json'",
        )

    session = await orchestrator.get_session(db, session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    messages: list[dict] = session.messages or []
    title = session.title or f"Session {session.id}"

    if format == "json":
        payload = {
            "session_id": str(session.id),
            "title": title,
            "created_at": session.created_at.isoformat(),
            "updated_at": session.updated_at.isoformat(),
            "messages": messages,
        }
        content = json_lib.dumps(payload, indent=2, ensure_ascii=False)
        media_type = "application/json"
        filename = f"session-{session.id}.json"
    else:
        lines = [f"# {title}", f"", f"*Exported from Agents Orchestrator — {session.created_at.strftime('%Y-%m-%d %H:%M UTC')}*", ""]
        for msg in messages:
            role = msg.get("role", "unknown").capitalize()
            content_text = msg.get("content", "")
            lines.append(f"## {role}")
            lines.append("")
            lines.append(content_text)
            lines.append("")
        content = "\n".join(lines)
        media_type = "text/markdown"
        filename = f"session-{session.id}.md"

    return StreamingResponse(
        io.BytesIO(content.encode("utf-8")),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )




@router.get("/recommendations", response_model=RecommendationResponse)
async def get_recommendations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RecommendationResponse:
    """Return AI-powered deployment recommendations based on current resources."""
    templates = template_registry.get_all()

    vm = psutil.virtual_memory()
    cpu_pct = psutil.cpu_percent(interval=0.1)
    disk = psutil.disk_usage("/")

    resource_summary = {
        "cpu_pct": round(cpu_pct, 1),
        "ram_free_mb": round(vm.available / 1_048_576, 1),
        "ram_total_gb": round(vm.total / 1_073_741_824, 1),
        "disk_free_gb": round(disk.free / 1_073_741_824, 2),
    }

    runnable: list[str] = []
    suggestions: list[str] = []
    for template in templates:
        guard = await resource_guard.pre_flight_check(template, count=1)
        if guard.allowed:
            runnable.append(template.metadata.name)
            suggestions.append(
                f"You can spawn a **{template.metadata.display_name}** agent right now."
            )

    if not runnable:
        suggestions.append(
            "Resources are constrained — consider stopping unused agents before spawning new ones."
        )

    return RecommendationResponse(
        suggestions=suggestions[:5],
        resource_summary=resource_summary,
        runnable_templates=runnable,
    )


# ── WebSocket streaming (Task 4.11) ───────────────────────────────────────────


@router.websocket("/ws/orchestrator")
async def orchestrator_ws(
    websocket: WebSocket,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """
    WebSocket endpoint that streams orchestrator responses token-by-token.

    Auth: query param `?token=<JWT>`

    Client → Server: JSON  {"session_id": "<uuid>|null", "message": "..."}
    Server → Client: JSON  {"type": "token",  "token": "..."}
                           {"type": "done",   "session_id": "...", "intent": "...",
                                              "model": "...", "fallback": false}
                           {"type": "error",  "detail": "..."}
    """
    await websocket.accept()

    # ── Auth via token query parameter ────────────────────────────────────────
    token = websocket.query_params.get("token")
    if not token:
        await websocket.send_json({"type": "error", "detail": "Missing token"})
        await websocket.close(code=4001)
        return

    from core.security import decode_access_token
    from jose import JWTError
    from sqlalchemy import select as sa_select
    from models.user import User as UserModel

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
    except (JWTError, KeyError, ValueError):
        await websocket.send_json({"type": "error", "detail": "Invalid token"})
        await websocket.close(code=4001)
        return

    result = await db.execute(sa_select(UserModel).where(UserModel.id == user_id))
    user = result.scalar_one_or_none()
    if not user or user.status != "active":
        await websocket.send_json({"type": "error", "detail": "Unauthorized"})
        await websocket.close(code=4001)
        return

    # ── Message loop ──────────────────────────────────────────────────────────
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON"})
                continue

            msg = data.get("message", "").strip()
            session_id_str = data.get("session_id")
            model_override_ws: str | None = data.get("model_override") or None
            if not msg:
                continue

            # Resolve or create session
            session_id: uuid.UUID
            if session_id_str:
                try:
                    sid = uuid.UUID(session_id_str)
                    sess = await orchestrator.get_session(db, sid, user_id)
                    session_id = sess.id if sess else (await orchestrator.create_session(db, user_id)).id
                except ValueError:
                    session_id = (await orchestrator.create_session(db, user_id)).id
            else:
                session_id = (await orchestrator.create_session(db, user_id)).id

            # Load session state
            redis_data = await orchestrator._load_session_from_redis(session_id)
            sess_obj = await orchestrator.get_session(db, session_id, user_id)
            if redis_data:
                history: list[dict] = redis_data.get("messages", [])
                context: dict = redis_data.get("context", {})
            else:
                history = list((sess_obj.messages or []) if sess_obj else [])
                context = dict((sess_obj.context or {}) if sess_obj else {})

            # Classify intent
            intent = await orchestrator.classify_intent(msg)

            # Build LLM message list with context injection
            context_summary = orchestrator._build_context_summary(context)
            system = orchestrator._SYSTEM_PROMPT
            if context_summary:
                system += f"\n\nSession context: {context_summary}"

            llm_messages: list[dict[str, str]] = [{"role": "system", "content": system}]
            for m in history:
                llm_messages.append({"role": m["role"], "content": m["content"]})
            llm_messages.append({"role": "user", "content": msg})

            # Stream tokens
            from services.ollama_client import stream_chat_with_fallback
            from core.config import settings

            collected: list[str] = []
            try:
                async for token in stream_chat_with_fallback(llm_messages, model_override=model_override_ws):
                    collected.append(token)
                    await websocket.send_json({"type": "token", "token": token})
            except Exception as exc:
                await websocket.send_json({"type": "error", "detail": str(exc)})
                continue

            full_response = "".join(collected)

            # Persist updated session
            new_messages = history + [
                {"role": "user", "content": msg},
                {"role": "assistant", "content": full_response},
            ]
            await orchestrator._save_session_to_redis(
                session_id, {"messages": new_messages, "context": context}
            )
            if sess_obj:
                sess_obj.messages = new_messages
                sess_obj.context = context
                await db.commit()

            await websocket.send_json({
                "type": "done",
                "session_id": str(session_id),
                "intent": intent.value,
                "model": model_override_ws or settings.ollama_orchestrator_model,
                "fallback": False,
            })

    except WebSocketDisconnect:
        logger.info("Orchestrator WebSocket disconnected for user %s", user_id)
