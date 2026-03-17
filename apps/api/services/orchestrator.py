"""
services/orchestrator.py — Intelligent orchestrator: intent classification,
deployment flow, task decomposition, agent selection, and session management.

Implements Tasks 4.2 – 4.9.
"""

from __future__ import annotations

import asyncio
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
    PipelineStep,
    TaskPlan,
)
from services import resource_guard, template_registry
from services import ollama_client

logger = logging.getLogger(__name__)

# ── System prompt ──────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """You are the Agentic Lab orchestrator — an AI assistant that helps \
administrators manage AI agents on this platform.

You can assist with:
1. DEPLOY — Spawn new agents from templates (researcher, writer, analyst, \
claude-code, codex, nanoclaw, openclaw, generic).
2. TASK — Decompose complex tasks into structured multi-agent pipeline plans.
3. QUERY — Answer questions about running agents, resource usage, and system status.
4. MANAGE — Stop, pause, resume, or reconfigure existing agents.
5. SETTINGS — Update system configuration and resource thresholds.

When the admin asks to deploy agents:
- Identify the template name and count.
- Ask for architecture mode (isolated/collaborative) if not specified.
- Always check resources before recommending.
- Require explicit confirmation before spawning.

When decomposing tasks, produce a structured JSON plan with roles, steps, and data flow.
Be concise, technical, and helpful. Always confirm destructive actions."""

_INTENT_PROMPT = """\
Classify the following admin message into exactly one of these labels:
deploy, task, query, manage, settings, chat

Message: {message}

Respond with the label only — no punctuation, no explanation."""

_TASK_DECOMPOSE_PROMPT = """\
You are a task decomposition engine. Given a task description, produce a structured \
JSON pipeline plan.

Task: {task}

Available agent roles: {roles}

Rules:
- Each step must have: id (string), role (one of the available roles), description, \
inputs (list of step id strings this step depends on), outputs (list of output label strings).
- No circular dependencies — steps execute in dependency order.
- The first step(s) must have an empty inputs list.

Return ONLY valid JSON in this exact format (no markdown, no commentary):
{{
  "pipeline_name": "string",
  "description": "string",
  "steps": [
    {{
      "id": "step_1",
      "role": "researcher",
      "description": "What this step does",
      "inputs": [],
      "outputs": ["research_report"]
    }}
  ]
}}"""

# ── Redis session helpers (Task 4.8) ──────────────────────────────────────────


def _redis_key(session_id: uuid.UUID) -> str:
    return f"orchestrator:session:{session_id}"


async def _load_session_from_redis(session_id: uuid.UUID) -> dict[str, Any] | None:
    """Load messages + context from Redis (fast path, 24h TTL)."""
    redis = await get_redis()
    raw = await redis.get(_redis_key(session_id))
    if raw:
        return json.loads(raw)
    return None


async def _save_session_to_redis(session_id: uuid.UUID, data: dict[str, Any]) -> None:
    """Persist session snapshot to Redis with 24h TTL."""
    redis = await get_redis()
    await redis.setex(
        _redis_key(session_id),
        settings.redis_session_ttl,
        json.dumps(data),
    )


# ── Session CRUD (Task 4.8) ───────────────────────────────────────────────────


async def create_session(
    db: AsyncSession,
    user_id: uuid.UUID,
    title: str | None = None,
) -> OrchestratorSession:
    """Create a new orchestrator session in PostgreSQL and seed Redis cache."""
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


# ── Intent classification (Task 4.3) ─────────────────────────────────────────


async def classify_intent(message: str) -> IntentType:
    """
    Classify admin message into an IntentType.

    Strategy: fast keyword matching first; fall back to Ollama for ambiguous cases.
    """
    lower = message.lower()

    if any(w in lower for w in ("deploy", "spawn", "launch", "start agent", "create agent", "run agent")):
        return IntentType.deploy
    if any(w in lower for w in ("decompose", "pipeline", "plan task", "workflow", "breakdown", "break down")):
        return IntentType.task
    if any(w in lower for w in ("stop", "kill", "pause", "resume", "restart", "reconfigure", "configure agent")):
        return IntentType.manage
    if any(w in lower for w in ("threshold", "settings", "configure system", "set limit")):
        return IntentType.settings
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
        return IntentType(intent_str)
    except Exception:
        return IntentType.chat


# ── Task decomposition (Task 4.5) ─────────────────────────────────────────────


async def decompose_task(task_description: str) -> TaskPlan | None:
    """
    Use Ollama to decompose a task description into a structured JSON pipeline plan.
    Validates: no unknown dependencies, no cycles, valid structure.
    """
    templates = template_registry.get_all()
    roles = [t.metadata.name for t in templates]

    prompt = _TASK_DECOMPOSE_PROMPT.format(
        task=task_description,
        roles=", ".join(roles),
    )

    try:
        response, _, _ = await ollama_client.chat_with_fallback(
            [{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=1024,
        )
        # Extract JSON block from response
        match = re.search(r"\{.*\}", response, re.DOTALL)
        if not match:
            return None
        plan_data = json.loads(match.group())
        plan = TaskPlan(**plan_data)
        _validate_pipeline(plan)
        return plan
    except Exception as exc:
        logger.warning("Task decomposition failed: %s", exc)
        return None


def _validate_pipeline(plan: TaskPlan) -> None:
    """Validate no unknown dependencies and no cycles (DFS)."""
    step_ids = {s.id for s in plan.steps}
    for step in plan.steps:
        for dep in step.inputs:
            if dep not in step_ids:
                raise ValueError(f"Step '{step.id}' references unknown step '{dep}'")

    # Cycle detection via DFS
    step_map = {s.id: s for s in plan.steps}
    visited: set[str] = set()
    path: set[str] = set()

    def dfs(sid: str) -> None:
        if sid in path:
            raise ValueError(f"Cycle detected involving step '{sid}'")
        if sid in visited:
            return
        path.add(sid)
        for dep in step_map[sid].inputs:
            dfs(dep)
        path.discard(sid)
        visited.add(sid)

    for step in plan.steps:
        dfs(step.id)


# ── Agent selection (Task 4.6) ────────────────────────────────────────────────


async def select_agents_for_roles(
    roles: list[str],
    db: AsyncSession,
) -> dict[str, list[str]]:
    """
    Match task roles to running agents.

    Returns {role: [agent_id_str, ...]}.
    Roles with no running match get an empty list → caller should suggest spawning.
    """
    result = await db.execute(select(Agent).where(Agent.status == "running"))
    running = list(result.scalars().all())

    role_map: dict[str, list[str]] = {}
    for role in roles:
        matched = [a for a in running if a.template_name == role]
        role_map[role] = [str(a.id) for a in matched]
    return role_map


# ── Context summary (Task 4.9) ────────────────────────────────────────────────


def _build_context_summary(context: dict[str, Any]) -> str:
    """Produce a natural-language summary of in-session context for the system prompt."""
    parts: list[str] = []
    if deployed := context.get("deployed_agents"):
        summary = ", ".join(deployed[-3:])  # last 3 deployments
        parts.append(f"Earlier in this session you deployed: {summary}.")
    if pipeline := context.get("last_pipeline"):
        parts.append(f"Last pipeline plan: '{pipeline.get('pipeline_name', 'unnamed')}'.")
    if pending := context.get("pending_deploy"):
        parts.append(
            f"Awaiting confirmation to deploy {pending.get('count', 1)}× "
            f"{pending.get('template')} in {pending.get('mode')} mode."
        )
    return " ".join(parts)


# ── Deployment flow (Task 4.4) ────────────────────────────────────────────────


async def _handle_deploy_intent(
    message: str,
    context: dict[str, Any],
    db: AsyncSession,
) -> tuple[str, dict[str, Any]]:
    """
    Guide admin through deployment: template selection → mode → resource check →
    recommendation → confirmation.
    """
    # Extract deployment details from the message using LLM
    extraction_prompt = (
        f'Extract deployment details from this message. Return JSON only.\n'
        f'Message: "{message}"\n\n'
        f'Known templates: researcher, writer, analyst, claude-code, codex, nanoclaw, openclaw, generic\n\n'
        f'Return: {{"template": "name_or_null", "count": 1, "mode": "isolated_or_collaborative_or_null"}}'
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
    count: int = int(details.get("count") or 1)
    mode: str = details.get("mode") or context.get("pending_mode") or "isolated"

    if not template_name:
        available = [t.metadata.name for t in template_registry.get_all()]
        return (
            "Which template would you like to deploy? "
            f"Available: **{', '.join(available)}**.",
            context,
        )

    template = template_registry.get_by_name(template_name)
    if not template:
        available = [t.metadata.name for t in template_registry.get_all()]
        return (
            f"Template **{template_name}** not found. "
            f"Available: {', '.join(available)}.",
            context,
        )

    # Resource pre-flight check
    guard = await resource_guard.pre_flight_check(template, count=count)
    capacity = await asyncio.to_thread(resource_guard.compute_capacity, [template])

    if not guard.allowed:
        return (
            f"❌ Cannot deploy **{count}× {template_name}**: {guard.reason}. "
            f"Detail: `{guard.detail}`. "
            f"Maximum spawnable right now: **{capacity.max_additional}**.",
            context,
        )

    updated_context = {
        **context,
        "pending_deploy": {
            "template": template_name,
            "count": count,
            "mode": mode,
        },
    }
    mode_desc = "collaborative (shared network)" if mode == "collaborative" else "isolated (no network)"
    ram_needed = resource_guard._template_ram_mb(template) * count

    response = (
        f"**Deployment Recommendation**\n\n"
        f"- Template: **{template_name}** ({template.metadata.display_name})\n"
        f"- Count: **{count}**\n"
        f"- Mode: **{mode_desc}**\n"
        f"- Estimated RAM: ~{ram_needed} MB\n"
        f"- Capacity headroom: **{capacity.max_additional}** more agents possible\n\n"
        f"Type **confirm** to proceed, or **cancel** to abort."
    )
    return response, updated_context


async def _handle_deploy_confirmation(
    context: dict[str, Any],
    user_id: uuid.UUID | None,
    db: AsyncSession,
) -> tuple[str, dict[str, Any]]:
    """Execute a confirmed deployment and update session context."""
    from services import agent_manager
    from schemas.agent import AgentSpawn

    pending = context.get("pending_deploy", {})
    template_name = pending.get("template")
    count = int(pending.get("count", 1))
    mode = pending.get("mode", "isolated")

    if not template_name:
        context.pop("pending_deploy", None)
        return "No pending deployment found.", context

    template = template_registry.get_by_name(template_name)
    if not template:
        context.pop("pending_deploy", None)
        return f"Template '{template_name}' is no longer available.", context

    spawn_req = AgentSpawn(
        name=f"{template_name}-{uuid.uuid4().hex[:6]}",
        template_name=template_name,
        mode=mode,
        count=count,
    )
    try:
        agent = await agent_manager.spawn_agent(db, spawn_req, template, user_id)
        context.pop("pending_deploy", None)
        deployed = list(context.get("deployed_agents", []))
        deployed.append(f"{count}× {template_name} (id:{agent.id})")
        context["deployed_agents"] = deployed
        return (
            f"✓ Deployed **{count}× {template_name}** successfully!\n"
            f"- Container: `{agent.container_id}`\n"
            f"- Agent ID: `{agent.id}`",
            context,
        )
    except Exception as exc:
        context.pop("pending_deploy", None)
        return f"Deployment failed: {exc}", context


async def _handle_task_intent(
    message: str,
    context: dict[str, Any],
    db: AsyncSession,
) -> tuple[str, dict[str, Any]]:
    """Decompose task, select agents, and return a formatted pipeline plan."""
    plan = await decompose_task(message)
    if not plan:
        return (
            "I couldn't generate a pipeline plan. "
            "Please describe the task in more detail.",
            context,
        )

    roles = [s.role for s in plan.steps]
    role_map = await select_agents_for_roles(roles, db)

    lines = [
        f"**Pipeline: {plan.pipeline_name}**\n",
        f"{plan.description}\n",
        "**Steps:**",
    ]
    for step in plan.steps:
        agents_for_role = role_map.get(step.role, [])
        if agents_for_role:
            agent_status = f"✓ {len(agents_for_role)} agent(s) available"
        else:
            agent_status = f"⚠ No agents running — spawn a **{step.role}** template"
        dep_str = f" (depends on: {', '.join(step.inputs)})" if step.inputs else ""
        lines.append(
            f"- `{step.id}` [{step.role}]: {step.description}{dep_str} — {agent_status}"
        )

    context["last_pipeline"] = plan.model_dump()
    return "\n".join(lines), context


async def _handle_query_intent(
    message: str,
    context: dict[str, Any],
    messages: list[dict[str, Any]],
    db: AsyncSession,
) -> tuple[str, str, bool]:
    """Answer queries about system state using live context injection."""
    result = await db.execute(select(Agent))
    all_agents = list(result.scalars().all())
    running = [a for a in all_agents if a.status == "running"]

    system_state = (
        f"Current system state: {len(running)} running agent(s), "
        f"{len(all_agents)} total agent(s)."
    )
    if running:
        sample = ", ".join(f"{a.name} ({a.template_name})" for a in running[:5])
        system_state += f" Running: {sample}."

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


# ── Main chat entrypoint (Task 4.2) ───────────────────────────────────────────


async def chat(
    session_id: uuid.UUID,
    user_id: uuid.UUID,
    user_message: str,
    db: AsyncSession,
    model_override: str | None = None,
) -> OrchestratorChatResponse:
    """
    Main orchestrator chat method — full conversational flow:

    1. Load session state (Redis fast-path → PostgreSQL fallback).
    2. Classify intent.
    3. Route to the appropriate handler.
    4. Persist messages + context to Redis and PostgreSQL.
    5. Return a structured OrchestratorChatResponse.
    """
    # 1. Load session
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

    # Append user message to history
    messages.append({"role": "user", "content": user_message})

    # 2. Classify intent
    intent = await classify_intent(user_message)

    # 3. Route
    model_used = settings.ollama_orchestrator_model
    used_fallback = False
    assistant_text = ""

    lower_msg = user_message.lower().strip()
    pending_deploy = context.get("pending_deploy")

    if lower_msg in {"confirm", "yes", "proceed", "ok", "y"} and pending_deploy:
        assistant_text, context = await _handle_deploy_confirmation(context, user_id, db)

    elif lower_msg in {"cancel", "no", "abort", "n"} and pending_deploy:
        context.pop("pending_deploy", None)
        assistant_text = "Deployment cancelled."

    elif intent == IntentType.deploy:
        assistant_text, context = await _handle_deploy_intent(user_message, context, db)

    elif intent == IntentType.task:
        assistant_text, context = await _handle_task_intent(user_message, context, db)

    elif intent == IntentType.query:
        assistant_text, model_used, used_fallback = await _handle_query_intent(
            user_message, context, messages, db
        )

    else:
        # General conversation with context injection
        context_summary = _build_context_summary(context)
        system = _SYSTEM_PROMPT
        if context_summary:
            system += f"\n\nSession context: {context_summary}"
        llm_messages: list[dict[str, str]] = [{"role": "system", "content": system}]
        for m in messages[:-1]:
            llm_messages.append({"role": m["role"], "content": m["content"]})
        llm_messages.append({"role": "user", "content": user_message})
        if model_override:
            # Phase 9: direct model call, no fallback chain (comparison mode)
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

    # 4. Persist
    messages.append({"role": "assistant", "content": assistant_text})
    await _save_session_to_redis(session_id, {"messages": messages, "context": context})
    session.messages = messages
    session.context = context
    await db.commit()

    # 5. Return
    return OrchestratorChatResponse(
        session_id=session_id,
        message=ChatMessage(role="assistant", content=assistant_text),
        intent=Intent(type=intent),
        model_used=model_used,
        used_fallback=used_fallback,
    )
