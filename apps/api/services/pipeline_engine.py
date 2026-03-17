"""
services/pipeline_engine.py — Multi-agent pipeline execution engine.

Implements Tasks 6.1 – 6.6, 6.8 – 6.9:
  6.1  Pipeline engine service: decompose, dispatch, monitor, assemble
  6.2  Task decomposition via orchestrator / Ollama
  6.3  Pipeline dispatch: create records in PostgreSQL, queue ready tasks to Redis
  6.4  Dependency resolver: topological sort, readiness check, circular dependency detection
  6.5  Context builder: inject predecessor results + feedback into task prompts
  6.6  Feedback loops: route result back to source task (max 2 feedback iterations)
  6.8  Result assembler: produce coherent final output via Ollama
  6.9  Pipeline template support: load YAML templates with variable substitution
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import AsyncSessionLocal
from core.redis_client import get_redis
from models.pipeline import Pipeline, PipelineTemplate
from models.task import Task
from schemas.orchestrator import TaskPlan, PipelineStep
from services import ollama_client
from services import orchestrator as orchestrator_svc

logger = logging.getLogger(__name__)

_PIPELINE_TEMPLATES_ENV = os.environ.get("PIPELINE_TEMPLATES_DIR", "")
_TEMPLATE_DIR = Path(_PIPELINE_TEMPLATES_ENV) if _PIPELINE_TEMPLATES_ENV else Path(__file__).parent.parent.parent.parent / "templates" / "pipelines"

_ASSEMBLE_PROMPT = (
    "You are a content assembler for a multi-agent pipeline. "
    "Combine ALL outputs below into one cohesive, well-structured final document. "
    "Preserve every key insight, eliminate redundancy, and ensure logical flow.\n\n"
    "Original task: {user_input}\n\n"
    "Pipeline outputs (in execution order):\n{outputs}\n\n"
    "Produce the final assembled document:"
)

# ── Redis broadcast ────────────────────────────────────────────────────────────


async def _broadcast_update(pipeline_id: str, status: str, task_statuses: dict[str, str] | None = None) -> None:
    """Publish a pipeline status update event to Redis pub/sub."""
    try:
        redis = await get_redis()
        payload = json.dumps({
            "type": "pipeline_update",
            "pipeline_id": pipeline_id,
            "status": status,
            "task_statuses": task_statuses or {},
            "ts": time.time(),
        })
        await redis.publish(f"pipeline:{pipeline_id}:updates", payload)
    except Exception as exc:
        logger.warning("Failed to broadcast pipeline update: %s", exc)


# ── Dependency resolution (Task 6.4) ──────────────────────────────────────────


def _topological_sort(tasks: list[Task]) -> list[list[Task]]:
    """
    Kahn's algorithm — returns tasks grouped into execution levels.
    Tasks in the same level have no dependencies on each other and can run in parallel.
    Raises ValueError if a circular dependency is detected.
    """
    task_map: dict[uuid.UUID, Task] = {t.id: t for t in tasks}
    in_degree: dict[uuid.UUID, int] = {}
    dependents: dict[uuid.UUID, list[uuid.UUID]] = {t.id: [] for t in tasks}

    for t in tasks:
        valid_deps = [dep for dep in (t.depends_on or []) if dep in task_map]
        in_degree[t.id] = len(valid_deps)
        for dep_id in valid_deps:
            dependents[dep_id].append(t.id)

    ready: list[Task] = [t for t in tasks if in_degree[t.id] == 0]
    levels: list[list[Task]] = []
    processed = 0

    while ready:
        levels.append(list(ready))
        next_ready: list[Task] = []
        for t in ready:
            processed += 1
            for child_id in dependents[t.id]:
                in_degree[child_id] -= 1
                if in_degree[child_id] == 0:
                    next_ready.append(task_map[child_id])
        ready = next_ready

    if processed < len(tasks):
        raise ValueError("Circular dependency detected in pipeline tasks")

    return levels


def detect_circular_deps(steps: list[PipelineStep]) -> bool:
    """Return True if the step graph contains a cycle."""
    adj: dict[str, list[str]] = {s.id: list(s.inputs) for s in steps}
    visited: set[str] = set()
    stack: set[str] = set()

    def dfs(node: str) -> bool:
        visited.add(node)
        stack.add(node)
        for neighbor in adj.get(node, []):
            if neighbor not in visited:
                if dfs(neighbor):
                    return True
            elif neighbor in stack:
                return True
        stack.discard(node)
        return False

    for step in steps:
        if step.id not in visited:
            if dfs(step.id):
                return True
    return False


# ── Context builder (Task 6.5) ────────────────────────────────────────────────


async def _build_context(task: Task, db: AsyncSession) -> str:
    """Build the enriched prompt for a task by injecting predecessor results."""
    parts: list[str] = [task.prompt]

    if task.depends_on:
        pred_result = await db.execute(
            select(Task).where(Task.id.in_(task.depends_on))
        )
        predecessors = list(pred_result.scalars().all())
        completed_preds = [p for p in predecessors if p.result]

        if completed_preds:
            parts.append("\n\n--- Context from previous pipeline steps ---")
            for pred in completed_preds:
                parts.append(f"\n[{pred.role.upper()} OUTPUT]\n{pred.result}")

    return "\n".join(parts)


# ── Task execution ─────────────────────────────────────────────────────────────


async def _execute_task(task: Task, db: AsyncSession) -> str:
    """Execute a single task using Ollama with automatic retry on failure.

    Respects ``task.max_attempts`` (default 3) with exponential back-off
    between retries (1 s → 2 s → 4 s …, capped at 30 s).  (Issue #12)
    """
    await db.refresh(task)

    if task.status == "completed" and task.result:
        return task.result

    max_attempts = task.max_attempts or 3
    base_delay = 1.0  # seconds

    for attempt in range(1, max_attempts + 1):
        task.status = "running"
        task.started_at = datetime.now(timezone.utc)
        task.attempts = attempt
        await db.commit()

        start_ns = time.monotonic_ns()
        prompt = await _build_context(task, db)

        messages = [
            {
                "role": "system",
                "content": (
                    f"You are a {task.role} AI agent. "
                    "Complete the following task thoroughly and professionally."
                ),
            },
            {"role": "user", "content": prompt},
        ]

        try:
            result_text, _model, _ = await ollama_client.chat_with_fallback(
                messages,
                temperature=0.7,
                max_tokens=2048,
            )
            duration_ms = (time.monotonic_ns() - start_ns) // 1_000_000

            task.result = result_text
            task.status = "completed"
            task.completed_at = datetime.now(timezone.utc)
            task.duration_ms = duration_ms
            # Rough token estimation: 1 token ≈ 4 characters
            task.token_input = max(1, len(prompt) // 4)
            task.token_output = max(1, len(result_text) // 4)
            await db.commit()

            logger.info("Task %s (%s) completed in %dms (attempt %d/%d)", task.id, task.role, duration_ms, attempt, max_attempts)
            return result_text

        except Exception as exc:
            logger.warning(
                "Task %s (%s) attempt %d/%d failed: %s",
                task.id, task.role, attempt, max_attempts, exc,
            )
            if attempt < max_attempts:
                delay = min(base_delay * (2 ** (attempt - 1)), 30.0)
                logger.info("Retrying task %s in %.1fs", task.id, delay)
                await asyncio.sleep(delay)
            else:
                task.status = "failed"
                task.completed_at = datetime.now(timezone.utc)
                await db.commit()
                raise RuntimeError(f"Task {task.id} ({task.role}) failed after {max_attempts} attempts: {exc}") from exc

    # Should never reach here
    raise RuntimeError(f"Task {task.id} exhausted retry logic unexpectedly")


# ── Feedback loops (Task 6.6) ─────────────────────────────────────────────────

_MAX_FEEDBACK_ITERATIONS = 2


async def _execute_task_with_feedback(task: Task, db: AsyncSession) -> None:
    """Execute a primary task and apply up to _MAX_FEEDBACK_ITERATIONS revisions."""
    current_result = await _execute_task(task, db)

    # Find feedback tasks targeting this task
    fb_query = await db.execute(
        select(Task)
        .where(
            Task.feedback_for == task.id,
            Task.is_feedback.is_(True),
            Task.pipeline_id == task.pipeline_id,
        )
        .order_by(Task.priority)
    )
    feedback_tasks = list(fb_query.scalars().all())

    for iteration, fb_task in enumerate(feedback_tasks[:_MAX_FEEDBACK_ITERATIONS]):
        # Inject the current result into the feedback task prompt
        original_prompt = fb_task.prompt
        fb_task.prompt = (
            f"Review and revise the following {task.role} output "
            f"(revision #{iteration + 1}):\n\n"
            f"--- Current Output ---\n{current_result}\n\n"
            f"--- Revision Instructions ---\n{original_prompt}"
        )
        await db.commit()

        revised = await _execute_task(fb_task, db)

        # Update the primary task's result with the latest revision
        task.result = revised
        await db.commit()
        current_result = revised

        logger.info(
            "Feedback iteration %d/%d completed for task %s",
            iteration + 1,
            _MAX_FEEDBACK_ITERATIONS,
            task.id,
        )


# ── Result assembler (Task 6.8) ───────────────────────────────────────────────


async def _assemble_results(pipeline: Pipeline, tasks: list[Task], db: AsyncSession) -> str:
    """
    Combine all primary task results (in completion order) into a coherent
    final document by calling Ollama.
    """
    primary_tasks = [t for t in tasks if not t.is_feedback and t.result]
    primary_tasks.sort(key=lambda t: t.completed_at or datetime.min.replace(tzinfo=timezone.utc))

    if not primary_tasks:
        return "No results to assemble."
    if len(primary_tasks) == 1:
        return primary_tasks[0].result or ""

    outputs = "\n\n".join(
        f"[Step {i + 1} — {t.role.upper()}]\n{t.result}"
        for i, t in enumerate(primary_tasks)
    )
    prompt = _ASSEMBLE_PROMPT.format(
        user_input=pipeline.user_input,
        outputs=outputs,
    )

    try:
        result, _, _ = await ollama_client.chat_with_fallback(
            [{"role": "user", "content": prompt}],
            temperature=0.5,
            max_tokens=4096,
        )
        logger.info("Pipeline %s result assembled (%d chars)", pipeline.id, len(result))
        return result
    except Exception as exc:
        logger.warning("Assembly LLM call failed, concatenating results: %s", exc)
        return "\n\n---\n\n".join(
            f"[{t.role.upper()}]\n{t.result}" for t in primary_tasks
        )


# ── Pipeline templates (Task 6.9) ─────────────────────────────────────────────


def load_pipeline_template(template_name: str) -> dict[str, Any] | None:
    """Load a YAML pipeline template by name. Returns None if not found."""
    path = _TEMPLATE_DIR / f"{template_name}.yaml"
    if not path.exists():
        return None
    with path.open() as fh:
        return yaml.safe_load(fh)


def substitute_variables(plan: dict[str, Any], variables: dict[str, str]) -> dict[str, Any]:
    """
    Replace {{key}} placeholders in all string values of `plan`.
    Returns a new dict with substitutions applied.
    """
    plan_str = json.dumps(plan)
    for key, value in variables.items():
        plan_str = plan_str.replace(f"{{{{{key}}}}}", value)
    return json.loads(plan_str)


# ── Task decomposition (Task 6.2) ─────────────────────────────────────────────


async def decompose(user_input: str) -> TaskPlan:
    """
    Decompose a natural-language task description into a structured TaskPlan
    using the orchestrator's Ollama-powered decomposition.

    Falls back to a simple single-step plan if decomposition fails.
    """
    plan = await orchestrator_svc.decompose_task(user_input)
    if plan is None:
        logger.warning("Ollama decomposition unavailable — using fallback single-step plan")
        plan = TaskPlan(
            pipeline_name="single-step",
            description=user_input,
            steps=[
                PipelineStep(
                    id="step-1",
                    role="generic",
                    description=user_input,
                    inputs=[],
                    outputs=["result"],
                ),
            ],
        )
    return plan


# ── Pipeline dispatch (Task 6.3) ──────────────────────────────────────────────


async def dispatch_pipeline(
    db: AsyncSession,
    user_input: str,
    user_id: uuid.UUID,
    plan: TaskPlan,
    channel: str = "api",
    channel_user_id: str | None = None,
    template_id: uuid.UUID | None = None,
) -> Pipeline:
    """
    Create a Pipeline record + Task records in PostgreSQL.
    Queue ready tasks (no unmet dependencies) to Redis.
    Returns the created Pipeline.
    """
    pipeline = Pipeline(
        name=plan.pipeline_name,
        user_input=user_input,
        status="pending",
        channel=channel,
        channel_user_id=channel_user_id,
        created_by=user_id,
        template_id=template_id,
    )
    db.add(pipeline)
    await db.flush()  # resolve pipeline.id

    # First pass: create tasks, capture string-id → Task mapping
    step_to_task: dict[str, Task] = {}
    for step in plan.steps:
        task = Task(
            pipeline_id=pipeline.id,
            role=step.role,
            prompt=step.description,
            depends_on=[],  # filled in second pass
            is_feedback=False,
            status="pending",
            priority=len(step.inputs),  # more deps → later priority
        )
        db.add(task)
        await db.flush()
        step_to_task[step.id] = task

    # Second pass: wire up depends_on with resolved UUIDs
    for step in plan.steps:
        task = step_to_task[step.id]
        task.depends_on = [
            step_to_task[inp].id
            for inp in step.inputs
            if inp in step_to_task
        ]

    await db.commit()
    await db.refresh(pipeline)

    # Publish to Redis: ready tasks (no deps)
    ready_tasks = [t for t in step_to_task.values() if not t.depends_on]
    if ready_tasks:
        redis = await get_redis()
        pipe_key = f"pipeline:{pipeline.id}:queue"
        for t in ready_tasks:
            await redis.rpush(pipe_key, str(t.id))
        await redis.expire(pipe_key, 3600)

    logger.info(
        "Pipeline %s dispatched: %d tasks, %d ready immediately",
        pipeline.id,
        len(plan.steps),
        len(ready_tasks),
    )
    return pipeline


async def dispatch_pipeline_from_dag(
    db: AsyncSession,
    user_input: str,
    user_id: uuid.UUID,
    name: str | None,
    steps: list[Any],
    channel: str = "api",
    channel_user_id: str | None = None,
) -> Pipeline:
    """
    Create a Pipeline from an explicitly provided DAG (list of PipelineStepInput).
    """
    import re

    pipeline = Pipeline(
        name=name or user_input[:80],
        user_input=user_input,
        status="pending",
        channel=channel,
        channel_user_id=channel_user_id,
        created_by=user_id,
    )
    db.add(pipeline)
    await db.flush()

    step_to_task: dict[str, Task] = {}
    for step in steps:
        feedback_ref = getattr(step, "feedback_for", None)
        task = Task(
            pipeline_id=pipeline.id,
            role=step.role,
            prompt=step.description,
            depends_on=[],
            is_feedback=step.is_feedback,
            status="pending",
            priority=step.priority,
        )
        db.add(task)
        await db.flush()
        step_to_task[step.id] = task

    for step in steps:
        task = step_to_task[step.id]
        task.depends_on = [
            step_to_task[dep].id
            for dep in (step.depends_on or [])
            if dep in step_to_task
        ]
        if step.is_feedback and step.feedback_for and step.feedback_for in step_to_task:
            task.feedback_for = step_to_task[step.feedback_for].id

    await db.commit()
    await db.refresh(pipeline)
    return pipeline


# ── Main pipeline runner ──────────────────────────────────────────────────────


async def _run_pipeline(pipeline_id: uuid.UUID, db: AsyncSession) -> None:
    """Core pipeline execution logic. Runs within a dedicated DB session."""
    # Load pipeline
    result = await db.execute(select(Pipeline).where(Pipeline.id == pipeline_id))
    pipeline = result.scalar_one_or_none()
    if pipeline is None:
        logger.error("Pipeline %s not found", pipeline_id)
        return

    pipeline.status = "running"
    pipeline.started_at = datetime.now(timezone.utc)
    await db.commit()
    await _broadcast_update(str(pipeline_id), "running")

    tasks_result = await db.execute(
        select(Task)
        .where(Task.pipeline_id == pipeline_id)
        .order_by(Task.priority, Task.created_at)
    )
    tasks = list(tasks_result.scalars().all())

    try:
        levels = _topological_sort(tasks)
    except ValueError as exc:
        logger.error("Pipeline %s: %s", pipeline_id, exc)
        pipeline.status = "failed"
        pipeline.completed_at = datetime.now(timezone.utc)
        await db.commit()
        await _broadcast_update(str(pipeline_id), "failed")
        return

    for level in levels:
        # Skip feedback tasks — they are handled inside _execute_task_with_feedback
        primary_tasks = [t for t in level if not t.is_feedback]
        if not primary_tasks:
            continue

        try:
            await asyncio.gather(
                *[_execute_task_with_feedback(t, db) for t in primary_tasks]
            )
        except Exception as exc:
            logger.error("Pipeline %s level failed: %s", pipeline_id, exc)
            pipeline.status = "failed"
            pipeline.completed_at = datetime.now(timezone.utc)
            await db.commit()
            await _broadcast_update(str(pipeline_id), "failed")
            return

        # Refresh task statuses after each level
        await db.refresh(pipeline)
        task_statuses: dict[str, str] = {}
        for t in tasks:
            await db.refresh(t)
            task_statuses[str(t.id)] = t.status
        await _broadcast_update(str(pipeline_id), "running", task_statuses)

    # Re-read tasks for assembly
    tasks_result = await db.execute(
        select(Task)
        .where(Task.pipeline_id == pipeline_id)
        .order_by(Task.priority, Task.created_at)
    )
    tasks = list(tasks_result.scalars().all())

    final_result = await _assemble_results(pipeline, tasks, db)

    pipeline.result = final_result
    pipeline.status = "completed"
    pipeline.completed_at = datetime.now(timezone.utc)
    await db.commit()

    final_statuses = {str(t.id): t.status for t in tasks}
    await _broadcast_update(str(pipeline_id), "completed", final_statuses)
    logger.info("Pipeline %s completed successfully", pipeline_id)


async def _background_run(pipeline_id: uuid.UUID) -> None:
    """Background asyncio task entrypoint with its own DB session."""
    async with AsyncSessionLocal() as db:
        try:
            await _run_pipeline(pipeline_id, db)
        except Exception as exc:
            logger.error("Pipeline %s unhandled error: %s", pipeline_id, exc)
            # Best-effort: mark pipeline as failed
            try:
                result = await db.execute(
                    select(Pipeline).where(Pipeline.id == pipeline_id)
                )
                pipeline = result.scalar_one_or_none()
                if pipeline and pipeline.status == "running":
                    pipeline.status = "failed"
                    pipeline.completed_at = datetime.now(timezone.utc)
                    await db.commit()
                await _broadcast_update(str(pipeline_id), "failed")
            except Exception as inner:
                logger.error("Failed to mark pipeline as failed: %s", inner)


def start_pipeline(pipeline_id: uuid.UUID) -> None:
    """
    Launch a pipeline in the background using asyncio.create_task().
    Call this after the pipeline record is committed to the DB.
    """
    asyncio.create_task(
        _background_run(pipeline_id),
        name=f"pipeline-{pipeline_id}",
    )


# ── Pipeline cancellation ─────────────────────────────────────────────────────


async def cancel_pipeline(pipeline: Pipeline, db: AsyncSession) -> None:
    """Mark a pipeline and all its pending/running tasks as cancelled."""
    pipeline.status = "cancelled"
    pipeline.completed_at = datetime.now(timezone.utc)

    tasks_result = await db.execute(
        select(Task).where(
            Task.pipeline_id == pipeline.id,
            Task.status.in_(["pending", "running"]),
        )
    )
    for task in tasks_result.scalars().all():
        task.status = "cancelled"
        task.completed_at = datetime.now(timezone.utc)

    await db.commit()
    await _broadcast_update(str(pipeline.id), "cancelled")


# ── Pipeline rerun ────────────────────────────────────────────────────────────


async def rerun_pipeline(pipeline: Pipeline, db: AsyncSession, reset_tasks: bool = True) -> None:
    """Reset a completed/failed pipeline and re-execute it."""
    if reset_tasks:
        tasks_result = await db.execute(
            select(Task).where(Task.pipeline_id == pipeline.id)
        )
        for task in tasks_result.scalars().all():
            task.status = "pending"
            task.result = None
            task.started_at = None
            task.completed_at = None
            task.attempts = 0

    pipeline.status = "pending"
    pipeline.result = None
    pipeline.started_at = None
    pipeline.completed_at = None
    await db.commit()

    start_pipeline(pipeline.id)
