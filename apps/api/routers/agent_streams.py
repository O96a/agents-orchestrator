"""
routers/agent_streams.py — Agent log SSE streaming, chat messages, agent memory viewer.
Phase 5, Tasks 5.5 – 5.9
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Annotated, AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.dependencies import get_current_user
from core.docker_client import get_docker
from core.redis_client import get_redis
from models.agent import Agent
from models.user import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agents", tags=["agent-streams"])

_CHAT_KEY_PREFIX = "agent:chat:"
_CHAT_MAX_MESSAGES = 200


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _get_agent_or_404(agent_id: uuid.UUID, db: AsyncSession) -> Agent:
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    return agent


# ── Agent Logs SSE (Task 5.6) ─────────────────────────────────────────────────

async def _log_generator(container_id: str) -> AsyncGenerator[str, None]:
    """Yield SSE data lines by streaming Docker container logs in a thread pool."""
    loop = asyncio.get_event_loop()

    def _iter_logs():
        try:
            client = get_docker()
            container = client.containers.get(container_id)
            return container.logs(stream=True, follow=True, timestamps=True, tail=200)
        except Exception as exc:
            return iter([f"[error] Cannot connect to container: {exc}\n".encode()])

    log_iter = await loop.run_in_executor(None, _iter_logs)

    def _next_line(it):
        try:
            return next(it)
        except StopIteration:
            return None
        except Exception as exc:
            return f"[stream-error] {exc}\n".encode()

    while True:
        line = await loop.run_in_executor(None, _next_line, log_iter)
        if line is None:
            break
        text = line.decode("utf-8", errors="replace").rstrip("\n")
        yield f"data: {json.dumps({'line': text})}\n\n"
        await asyncio.sleep(0)  # yield control

    yield f"data: {json.dumps({'line': '[stream ended]', 'done': True})}\n\n"


@router.get("/{agent_id}/logs")
async def stream_agent_logs(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StreamingResponse:
    """SSE endpoint: stream live container logs."""
    agent = await _get_agent_or_404(agent_id, db)
    if not agent.container_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Agent has no running container",
        )

    return StreamingResponse(
        _log_generator(agent.container_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ── Agent Chat (Task 5.7) ─────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str  # "user" | "assistant"
    content: str
    timestamp: str


class ChatSendRequest(BaseModel):
    message: str


class ChatSendResponse(BaseModel):
    message_id: str
    response: str
    timestamp: str


@router.get("/{agent_id}/chat", response_model=list[ChatMessage])
async def get_agent_chat_history(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ChatMessage]:
    """Return the chat message history for an agent (stored in Redis)."""
    await _get_agent_or_404(agent_id, db)
    redis = await get_redis()
    key = f"{_CHAT_KEY_PREFIX}{agent_id}"
    raw = await redis.lrange(key, 0, -1)
    return [ChatMessage(**json.loads(item)) for item in raw]


@router.post("/{agent_id}/chat", response_model=ChatSendResponse)
async def send_agent_message(
    agent_id: uuid.UUID,
    payload: ChatSendRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ChatSendResponse:
    """Send a message to an agent and receive a response.

    Messages and responses are stored in Redis for history.
    Attempts to execute a command in the running container as a response mechanism.
    Falls back to an echo acknowledgement when the container is unavailable.
    """
    agent = await _get_agent_or_404(agent_id, db)
    redis = await get_redis()
    key = f"{_CHAT_KEY_PREFIX}{agent_id}"
    now = datetime.now(timezone.utc).isoformat()

    # Store user message
    user_msg = ChatMessage(role="user", content=payload.message, timestamp=now)
    await redis.rpush(key, user_msg.model_dump_json())
    await redis.ltrim(key, -_CHAT_MAX_MESSAGES, -1)

    # Attempt container exec to get a reply
    response_text = await _exec_agent_message(agent, payload.message)

    resp_now = datetime.now(timezone.utc).isoformat()
    assistant_msg = ChatMessage(role="assistant", content=response_text, timestamp=resp_now)
    await redis.rpush(key, assistant_msg.model_dump_json())
    await redis.ltrim(key, -_CHAT_MAX_MESSAGES, -1)

    return ChatSendResponse(
        message_id=str(uuid.uuid4()),
        response=response_text,
        timestamp=resp_now,
    )


async def _exec_agent_message(agent: Agent, message: str) -> str:
    """Write the message to /tmp/inbox_msg inside the container via docker exec.

    Uses base64 encoding to safely pass arbitrary message content through the
    shell without injection risk. Works for both isolated and collaborative
    containers (docker exec does not require network access).
    """
    if not agent.container_id or agent.status != "running":
        return f"[Agent {agent.name} is not running — message queued]"

    loop = asyncio.get_event_loop()

    def _exec():
        import base64
        try:
            client = get_docker()
            container = client.containers.get(agent.container_id)
            encoded = base64.b64encode(message.encode()).decode()
            container.exec_run(
                cmd=["sh", "-c", f"echo {encoded} | base64 -d > /tmp/inbox_msg"],
                stdout=False,
                stderr=False,
            )
            return (
                f"Message delivered to {agent.name} inbox (/tmp/inbox_msg). "
                "The agent will process it on its next task cycle."
            )
        except Exception as exc:
            return f"[delivery error: {exc}]"

    return await loop.run_in_executor(None, _exec)


@router.delete("/{agent_id}/chat", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def clear_agent_chat(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    """Clear chat history for an agent."""
    await _get_agent_or_404(agent_id, db)
    redis = await get_redis()
    await redis.delete(f"{_CHAT_KEY_PREFIX}{agent_id}")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Agent Memory Viewer (Task 5.9) ────────────────────────────────────────────

class MemoryContent(BaseModel):
    content: str


class MemorySaveRequest(BaseModel):
    content: str


_MEMORY_KEY_PREFIX = "agent:memory:"
_MEMORY_FILE_PATH = "/workspace/MEMORY.md"


@router.get("/{agent_id}/memory", response_model=MemoryContent)
async def get_agent_memory(
    agent_id: uuid.UUID,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MemoryContent:
    """Read the agent's MEMORY.md content. Tries docker exec first, falls back to Redis cache."""
    agent = await _get_agent_or_404(agent_id, db)
    redis = await get_redis()
    cache_key = f"{_MEMORY_KEY_PREFIX}{agent_id}"

    # Try reading from running container
    if agent.container_id and agent.status == "running":
        content = await _read_container_file(agent.container_id, _MEMORY_FILE_PATH)
        if content is not None:
            # Cache for offline reads
            await redis.set(cache_key, content, ex=3600)
            return MemoryContent(content=content)

    # Fall back to Redis cache
    cached = await redis.get(cache_key)
    if cached:
        return MemoryContent(content=cached.decode() if isinstance(cached, bytes) else cached)

    return MemoryContent(content="# Agent Memory\n\nNo memory file found.\n")


@router.put("/{agent_id}/memory", response_model=MemoryContent)
async def save_agent_memory(
    agent_id: uuid.UUID,
    payload: MemorySaveRequest,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MemoryContent:
    """Write the agent's MEMORY.md content. Writes to container and Redis cache."""
    agent = await _get_agent_or_404(agent_id, db)
    redis = await get_redis()
    cache_key = f"{_MEMORY_KEY_PREFIX}{agent_id}"

    # Always save to Redis cache
    await redis.set(cache_key, payload.content, ex=86400)

    # Write to running container if available
    if agent.container_id and agent.status == "running":
        await _write_container_file(agent.container_id, _MEMORY_FILE_PATH, payload.content)

    return MemoryContent(content=payload.content)


async def _read_container_file(container_id: str, path: str) -> str | None:
    loop = asyncio.get_event_loop()

    def _exec():
        try:
            client = get_docker()
            container = client.containers.get(container_id)
            result = container.exec_run(cmd=["cat", path], stdout=True, stderr=False)
            if result.exit_code == 0 and result.output:
                return result.output.decode("utf-8", errors="replace")
            return None
        except Exception:
            return None

    return await loop.run_in_executor(None, _exec)


async def _write_container_file(container_id: str, path: str, content: str) -> None:
    loop = asyncio.get_event_loop()

    def _exec():
        try:
            import base64
            client = get_docker()
            container = client.containers.get(container_id)
            # Write file via shell heredoc - safe for arbitrary content
            encoded = base64.b64encode(content.encode()).decode()
            container.exec_run(
                cmd=["sh", "-c", f"echo {encoded} | base64 -d > {path}"],
                stdout=False,
                stderr=False,
            )
        except Exception as exc:
            logger.warning("Could not write memory to container %s: %s", container_id, exc)

    await loop.run_in_executor(None, _exec)
