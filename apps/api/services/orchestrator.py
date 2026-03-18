"""
services/orchestrator.py — Simplified orchestrator: deploy openclaw/claude-code
containers and manage running agents via natural language chat.

Issue #86: Removed pipeline/task decomposition. The orchestrator's DEPLOY
intent now spawns Docker containers using the openclaw or claude-code template.
All agent intelligence lives inside the container.

Supported intents:
  DEPLOY  — Spawn an openclaw or claude-code container
  MANAGE  — Stop / list containers
  QUERY   — Answer questions about running agents and system state
  CHAT    — General conversation
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.redis_client import get_redis
from models.agent import Agent
from models.orchestrator import OrchestratorSession
from schemas.orchestrator import (
    ChatMessage,
    Intent,
    IntentType,
    OrchestratorChatResponse,
)
from services import resource_guard, template_registry
from services import ollama_client

logger = logging.getLogger(__name__)

# ── System prompt ──────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """You are the Agents Orchestrator orchestrator — an AI assistant that helps \
administrators manage AI agents on this platform.

You can assist with:
1. DEPLOY — Spawn new agents from available templates: openclaw, claude-code.
   - openclaw: Full OpenClaw instance in Docker, isolated workspace, 1 Gi RAM (default).
   - claude-code: Claude Code CLI agent, collaborative network, 4 Gi RAM (default).
2. QUERY — Answer questions about running agents, resource usage, and system status.
3. MANAGE — Stop running agents.

When the admin asks to deploy:
- Identify which template (openclaw or claude-code) they want.
  If unclear, ask: "Which template? openclaw or claude-code?"
- Ask for a name if not provided.
- Optionally ask for mode (isolated/collaborative) — defaults to template default.
- Always require explicit confirmation before spawning.

Be concise, technical, and helpful. Always confirm destructive actions."""

_INTENT_PROMPT = """\
Classify the following admin message into exactly one of these labels:
deploy, query, manage, chat

Message: {message}

Respond with the label only — no punctuation, no explanation."""

# ── Redis session helpers ─────────────────────────────────────────────────────


def _redis_key(session_id: uuid.UUID) -> str:
    return f"orchestrator:session:{session_id}"


async def _load_session_from_redis(session_id: uuid.UUID) -> dict[str, Any] | None:
    redis = await get_redis()
    raw = await redis.get(_redis_key(session_id))
    if raw:
        return json.loads(raw)
    return None


async def _save_session_to_redis(session_id: uuid.UUID, data: dict[str, Any]) -> None:
    redis = await get_redis()
    await redis.setex(
        _redis_key(session_id),
        settings.redis_session_ttl,
        json.dumps(data),
    )


# ── Session CRUD ──────────────────────────────────────────────────────────────


async def create_session(
    db: AsyncSession,
    user_id: uuid.UUID,
    title: str | None = None,
) -> OrchestratorSession:
    session = OrchestratorSession(
        user_id=user_id,
        title=title or f"Session {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}",
        messages=[],
        context={},
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    await _save_session_to_redis(session.id, {"messages": [], "context": {}})
    return session


async def get_session(
    db: AsyncSession,
    session_id: uuid.UUID,
    user_id: uuid.UUID,
) -> OrchestratorSession | None:
    result = await db.execute(
        select(OrchestratorSession).where(
            OrchestratorSession.id == session_id,
            OrchestratorSession.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def list_sessions(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> list[OrchestratorSession]:
    result = await db.execute(
        select(OrchestratorSession)
        .where(OrchestratorSession.user_id == user_id)
        .order_by(OrchestratorSession.updated_at.desc())
    )
    return list(result.scalars().all())


async def delete_session(
    db: AsyncSession,
    session_id: uuid.UUID,
    user_id: uuid.UUID,
) -> bool:
    session = await get_session(db, session_id, user_id)
    if not session:
        return False
    await db.delete(session)
    await db.commit()
    redis = await get_redis()
    await redis.delete(_redis_key(session_id))
    return True


# ── Intent classification ─────────────────────────────────────────────────────


async def classify_intent(message: str) -> IntentType:
    lower = message.lower()

    if any(w in lower for w in ("deploy", "spawn", "launch", "start agent", "create agent", "run agent")):
        return IntentType.deploy
    if any(w in lower for w in ("stop", "kill", "restart", "remove agent", "delete agent")):
        return IntentType.manage
    if any(w in lower for w in ("status", "show", "list", "how many", "what is running", "metrics", "running agents")):
        return IntentType.query

    # Fallback to LLM for ambiguous input
    try:
        prompt = _INTENT_PROMPT.format(message=message)
        response, _, _ = await ollama_client.chat_with_fallback(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=10,
        )
        intent_str = response.strip().lower().split()[0].rstrip(".,;")
        # Map to simplified intents (task/settings → chat)
        mapping = {"deploy": IntentType.deploy, "manage": IntentType.manage,
                   "query": IntentType.query, "chat": IntentType.chat}
        return mapping.get(intent_str, IntentType.chat)
    except Exception:
        return IntentType.chat


# ── Context summary ───────────────────────────────────────────────────────────


def _build_context_summary(context: dict[str, Any]) -> str:
    parts: list[str] = []
    if deployed := context.get("deployed_agents"):
        summary = ", ".join(deployed[-3:])
        parts.append(f"Earlier in this session you deployed: {summary}.")
    if pending := context.get("pending_deploy"):
        parts.append(
            f"Awaiting confirmation to deploy {pending.get('template')} "
            f"as '{pending.get('name')}' in {pending.get('mode')} mode."
        )
    return " ".join(parts)


# ── Deploy intent handler ─────────────────────────────────────────────────────


async def _handle_deploy_intent(
    message: str,
    context: dict[str, Any],
    db: AsyncSession,
) -> tuple[str, dict[str, Any]]:
    """
    Guide admin through deployment:
    template selection (openclaw/claude-code) → name → mode → resource check → confirm.
    """
    extraction_prompt = (
        f'Extract deployment details from this message. Return JSON only.\n'
        f'Message: "{message}"\n\n'
        f'Known templates: openclaw, claude-code\n\n'
        f'Return: {{"template": "openclaw_or_claude-code_or_null", '
        f'"name": "agent_name_or_null", "mode": "isolated_or_collaborative_or_null"}}'
    )
    details: dict[str, Any] = {}
    try:
        extraction, _, _ = await ollama_client.chat_with_fallback(
            [{"role": "user", "content": extraction_prompt}],
            temperature=0.0,
            max_tokens=80,
        )
        m = re.search(r"\{.*\}", extraction, re.DOTALL)
        if m:
            details = json.loads(m.group())
    except Exception:
        pass

    template_name: str | None = details.get("template") or context.get("pending_template")
    agent_name: str | None = details.get("name") or context.get("pending_name")
    mode: str = details.get("mode") or context.get("pending_mode") or ""

    if not template_name:
        return (
            "Which template would you like to deploy?\n\n"
            "- **openclaw** — Full OpenClaw instance (isolated, 1 Gi RAM)\n"
            "- **claude-code** — Claude Code CLI agent (collaborative, 4 Gi RAM)",
            context,
        )

    template = template_registry.get_by_name(template_name)
    if not template:
        return (
            f"Template **{template_name}** not found. "
            "Available: **openclaw**, **claude-code**.",
            context,
        )

    if not agent_name:
        ctx = {**context, "pending_template": template_name, "pending_mode": mode}
        return (
            f"What name should I give the **{template_name}** agent? "
            "(letters, digits, hyphens, underscores — max 100 chars)",
            ctx,
        )

    # Use template default mode if not specified
    if not mode:
        mode = template.spec.network.defaultMode

    guard = await resource_guard.pre_flight_check(template)
    if not guard.allowed:
        return (
            f"Cannot deploy **{template_name}**: {guard.reason}. "
            f"Detail: `{guard.detail}`.",
            context,
        )

    updated_context = {
        **context,
        "pending_deploy": {
            "template": template_name,
            "name": agent_name,
            "mode": mode,
        },
    }
    mode_desc = "collaborative (shared network)" if mode == "collaborative" else "isolated (no network)"
    memory = template.spec.resources.memory
    cpu = template.spec.resources.cpu

    response = (
        f"**Deployment Plan**\n\n"
        f"- Template: **{template_name}** — {template.metadata.displayName}\n"
        f"- Name: **{agent_name}**\n"
        f"- Mode: **{mode_desc}**\n"
        f"- Resources: {memory} RAM, {cpu} CPU\n\n"
        f"Type **confirm** to proceed, or **cancel** to abort."
    )
    return response, updated_context


async def _handle_deploy_confirmation(
    context: dict[str, Any],
    user_id: uuid.UUID | None,
    db: AsyncSession,
) -> tuple[str, dict[str, Any]]:
    """Execute a confirmed deployment."""
    from services import agent_manager
    from schemas.agent import AgentSpawn

    pending = context.get("pending_deploy", {})
    template_name = pending.get("template")
    agent_name = pending.get("name")
    mode = pending.get("mode", "isolated")

    if not template_name or not agent_name:
        context.pop("pending_deploy", None)
        return "No pending deployment found.", context

    template = template_registry.get_by_name(template_name)
    if not template:
        context.pop("pending_deploy", None)
        return f"Template '{template_name}' is no longer available.", context

    spawn_req = AgentSpawn(name=agent_name, template=template_name, mode=mode)
    try:
        agent = await agent_manager.spawn_agent(db, spawn_req, template, user_id)
        context.pop("pending_deploy", None)
        deployed = list(context.get("deployed_agents", []))
        deployed.append(f"{template_name}:{agent_name} (id:{agent.id})")
        context["deployed_agents"] = deployed
        return (
            f"✓ Deployed **{template_name}** as **{agent_name}**!\n"
            f"- Container: `{agent.container_id}`\n"
            f"- Agent ID: `{agent.id}`\n"
            f"- Status: **{agent.status}**",
            context,
        )
    except Exception as exc:
        context.pop("pending_deploy", None)
        return f"Deployment failed: {exc}", context


# ── Query intent handler ──────────────────────────────────────────────────────


async def _handle_query_intent(
    message: str,
    context: dict[str, Any],
    messages: list[dict[str, Any]],
    db: AsyncSession,
) -> tuple[str, str, bool]:
    result = await db.execute(select(Agent))
    all_agents = list(result.scalars().all())
    running = [a for a in all_agents if a.status == "running"]

    system_state = (
        f"Current system state: {len(running)} running agent(s), "
        f"{len(all_agents)} total agent(s).\n"
        f"Supported templates: openclaw, claude-code."
    )
    if running:
        sample = ", ".join(f"{a.name} ({a.template})" for a in running[:5])
        system_state += f"\nRunning agents: {sample}."

    context_summary = _build_context_summary(context)
    system = f"{_SYSTEM_PROMPT}\n\n{system_state}"
    if context_summary:
        system += f"\n\nSession context: {context_summary}"

    llm_messages: list[dict[str, str]] = [{"role": "system", "content": system}]
    for m in messages[:-1]:
        llm_messages.append({"role": m["role"], "content": m["content"]})
    llm_messages.append({"role": "user", "content": message})

    text, model, fallback = await ollama_client.chat_with_fallback(
        llm_messages, temperature=0.3
    )
    return text, model, fallback


# ── Main chat entrypoint ──────────────────────────────────────────────────────


async def chat(
    session_id: uuid.UUID,
    user_id: uuid.UUID,
    user_message: str,
    db: AsyncSession,
    model_override: str | None = None,
) -> OrchestratorChatResponse:
    """
    Main orchestrator chat method:
    1. Load session state (Redis fast-path → PostgreSQL fallback).
    2. Classify intent (deploy / manage / query / chat).
    3. Route to the appropriate handler.
    4. Persist messages + context to Redis and PostgreSQL.
    5. Return a structured OrchestratorChatResponse.
    """
    session = await get_session(db, session_id, user_id)
    if not session:
        raise ValueError(f"Session {session_id} not found")

    redis_data = await _load_session_from_redis(session_id)
    if redis_data:
        messages: list[dict[str, Any]] = redis_data.get("messages", [])
        context: dict[str, Any] = redis_data.get("context", {})
    else:
        messages = list(session.messages or [])
        context = dict(session.context or {})

    messages.append({"role": "user", "content": user_message})

    intent = await classify_intent(user_message)

    model_used = settings.ollama_orchestrator_model
    used_fallback = False
    assistant_text = ""

    lower_msg = user_message.lower().strip()
    pending_deploy = context.get("pending_deploy")

    if lower_msg in {"confirm", "yes", "proceed", "ok", "y"} and pending_deploy:
        assistant_text, context = await _handle_deploy_confirmation(context, user_id, db)

    elif lower_msg in {"cancel", "no", "abort", "n"} and pending_deploy:
        context.pop("pending_deploy", None)
        context.pop("pending_template", None)
        context.pop("pending_name", None)
        context.pop("pending_mode", None)
        assistant_text = "Deployment cancelled."

    elif intent == IntentType.deploy:
        assistant_text, context = await _handle_deploy_intent(user_message, context, db)

    elif intent == IntentType.query:
        assistant_text, model_used, used_fallback = await _handle_query_intent(
            user_message, context, messages, db
        )

    else:
        # General conversation / manage / other — LLM with context injection
        context_summary = _build_context_summary(context)
        system = _SYSTEM_PROMPT
        if context_summary:
            system += f"\n\nSession context: {context_summary}"
        llm_messages: list[dict[str, str]] = [{"role": "system", "content": system}]
        for m in messages[:-1]:
            llm_messages.append({"role": m["role"], "content": m["content"]})
        llm_messages.append({"role": "user", "content": user_message})
        if model_override:
            try:
                assistant_text = await ollama_client.chat(
                    llm_messages, model=model_override, temperature=0.7
                )
                model_used = model_override
            except Exception as exc:
                logger.warning("model_override '%s' failed: %s", model_override, exc)
                assistant_text, model_used, used_fallback = await ollama_client.chat_with_fallback(
                    llm_messages, temperature=0.7
                )
        else:
            assistant_text, model_used, used_fallback = await ollama_client.chat_with_fallback(
                llm_messages, temperature=0.7
            )

    messages.append({"role": "assistant", "content": assistant_text})
    await _save_session_to_redis(session_id, {"messages": messages, "context": context})
    session.messages = messages
    session.context = context
    await db.commit()

    return OrchestratorChatResponse(
        session_id=session_id,
        message=ChatMessage(role="assistant", content=assistant_text),
        intent=Intent(type=intent),
        model_used=model_used,
        used_fallback=used_fallback,
    )
