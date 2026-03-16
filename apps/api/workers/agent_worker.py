"""
workers/agent_worker.py — Agent worker pool: poll, execute, record, report.

Phase 7, Tasks 7.2 · 7.3 · 7.4 · 7.9

Flow per task
-------------
1. Claim task from Redis Stream for the agent's role  (task_queue.claim_next_task)
2. Check rate limit                                    (task_queue.check_rate_limit)
3. Build enriched context prompt                       (_build_context)
4. Execute inside agent Docker container via exec_run  (_exec_task_in_container)
5. Update Task record in PostgreSQL
6. Record AgentMetric                                  (_record_metric)
7. Report status to orchestrator                       (agent_bus.report_task_*)
8. ACK message                                         (task_queue.ack_task)
9. On failure: retry or dead-letter                    (task_queue.fail_task)

WorkerPool
----------
* Started once on application startup via ``start_pool()`` / ``stop_pool()``.
* Polls PostgreSQL every ``_POLL_INTERVAL`` seconds for newly running agents.
* Maintains one asyncio.Task per active agent (up to ``settings.max_concurrent_agent_workers``).
* Cleans up completed or errored worker tasks automatically.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import AsyncSessionLocal
from core.docker_client import get_docker
from core.redis_client import get_redis
from core.telemetry import prom_tasks_completed, prom_tasks_failed, prom_tokens_used
from models.agent import Agent
from models.orchestrator import AgentMetric
from models.task import Task
from services import agent_bus, task_queue

logger = logging.getLogger(__name__)

_POLL_INTERVAL = 10          # seconds between pool reconciliation ticks
_BLOCK_MS = 5_000            # XREADGROUP block timeout (ms)
_EXEC_TIMEOUT = 120          # max seconds to wait for a docker exec to finish

# ── Context builder (Task 7.4) ────────────────────────────────────────────────


async def _build_context(task: Task, db: AsyncSession) -> str:
    """
    Enrich the task prompt with:
      * Predecessor task results (``depends_on`` resolved via DB).
      * Feedback task result if this task is a feedback revision.
      * Conversation history pulled from the pipeline's channel messages (stub).
    """
    parts: list[str] = [task.prompt]

    # Inject predecessor outputs
    if task.depends_on:
        pred_result = await db.execute(
            select(Task).where(Task.id.in_(task.depends_on))
        )
        predecessors = list(pred_result.scalars().all())
        completed = [p for p in predecessors if p.result]
        if completed:
            parts.append("\n\n--- Context from previous pipeline steps ---")
            for p in completed:
                parts.append(f"\n[{p.role.upper()} OUTPUT]\n{p.result}")

    # Inject feedback source result if this is a revision task
    if task.is_feedback and task.feedback_for:
        src_result = await db.execute(select(Task).where(Task.id == task.feedback_for))
        src_task = src_result.scalar_one_or_none()
        if src_task and src_task.result:
            parts.append(
                f"\n\n--- Original output to revise ---\n{src_task.result}"
            )

    # Agent memory: pull last conversation from Redis agent:chat:{agent_id}
    if task.agent_id:
        try:
            redis = await get_redis()
            chat_key = f"agent:chat:{task.agent_id}"
            raw_msgs = await redis.lrange(chat_key, -10, -1)  # last 10 messages
            if raw_msgs:
                history_lines: list[str] = []
                for raw in raw_msgs:
                    try:
                        msg = json.loads(raw)
                        history_lines.append(
                            f"[{msg.get('role', 'user').upper()}] {msg.get('content', '')}"
                        )
                    except json.JSONDecodeError:
                        pass
                if history_lines:
                    parts.append(
                        "\n\n--- Recent agent conversation history ---\n"
                        + "\n".join(history_lines)
                    )
        except Exception as exc:
            logger.debug("Could not load agent memory for task %s: %s", task.id, exc)

    return "\n".join(parts)


# ── Docker exec (Task 7.2) ─────────────────────────────────────────────────────


def _exec_task_in_container(
    container_id: str,
    task_id: str,
    role: str,
    context_prompt: str,
) -> tuple[str, bool]:
    """
    Synchronous (runs in executor): docker exec into the agent container to
    process the task.

    Environment variables passed to the container:
      TASK_ID, TASK_ROLE, TASK_PROMPT — consumed by the agent's main script.

    Falls back to echoing a stub result when the container is unavailable or
    lacks the expected entrypoint.

    Returns ``(output_text, success)``.
    """
    try:
        client = get_docker()
        container = client.containers.get(container_id)

        # Encode the prompt safely (write via env var to avoid shell injection)
        result = container.exec_run(
            cmd=[
                "sh",
                "-c",
                (
                    "if [ -f /agent/main.py ]; then "
                    "  python /agent/main.py 2>&1; "
                    "else "
                    "  echo \"[agent] Task received. Role: $TASK_ROLE. "
                    "Prompt length: ${#TASK_PROMPT} chars.\"; "
                    "fi"
                ),
            ],
            environment={
                "TASK_ID": task_id,
                "TASK_ROLE": role,
                "TASK_PROMPT": context_prompt,
            },
            stdout=True,
            stderr=True,
            demux=False,
        )

        output = (
            result.output.decode("utf-8", errors="replace").strip()
            if result.output
            else ""
        )
        success = result.exit_code == 0
        if not output:
            output = f"[Agent container executed task {task_id} with exit_code={result.exit_code}]"
        return output, success

    except Exception as exc:
        logger.warning("docker exec failed for container %s: %s", container_id, exc)
        return f"[docker-exec-error] {exc}", False


# ── Metric recording (Task 7.9) ───────────────────────────────────────────────


async def _record_metric(
    db: AsyncSession,
    *,
    agent_id: uuid.UUID,
    task_id: uuid.UUID | None,
    duration_ms: int,
    token_input: int,
    token_output: int,
    model_used: str,
    success: bool,
    used_fallback: bool = False,
) -> None:
    """Insert an AgentMetric row for billing / observability."""
    metric = AgentMetric(
        agent_id=agent_id,
        task_id=task_id,
        duration_ms=duration_ms,
        token_input=token_input,
        token_output=token_output,
        model_used=model_used,
        used_fallback=used_fallback,
        success=success,
        ts=datetime.now(timezone.utc),
    )
    db.add(metric)
    await db.commit()
    logger.debug(
        "Recorded metric: agent=%s task=%s duration=%dms success=%s",
        agent_id,
        task_id,
        duration_ms,
        success,
    )


# ── Agent worker loop (Task 7.2 + 7.3) ───────────────────────────────────────


class AgentWorker:
    """
    Per-agent async loop that claims tasks from the Redis Stream for the
    agent's role, executes them via docker exec, and records results.
    """

    def __init__(
        self,
        agent_id: uuid.UUID,
        container_id: str,
        role: str,
        rate_limit_rpm: int | None = None,
    ) -> None:
        self.agent_id = agent_id
        self.container_id = container_id
        self.role = role
        self.rate_limit_rpm = rate_limit_rpm
        self._stop_event = asyncio.Event()

    def stop(self) -> None:
        """Signal the worker to exit after the current task (or block timeout)."""
        self._stop_event.set()

    async def run(self) -> None:
        """Main worker loop — claims and processes tasks until stopped."""
        logger.info(
            "AgentWorker started: agent=%s role=%s container=%s",
            self.agent_id,
            self.role,
            self.container_id,
        )
        redis = await get_redis()

        # Reclaim any tasks this agent left in-flight before a restart
        orphans = await task_queue.reclaim_pending_tasks(
            redis, role=self.role, agent_id=self.agent_id
        )
        for msg_id, fields in orphans:
            logger.info("Re-processing orphan task %s", fields.get("task_id"))
            await self._process(redis, msg_id, fields)

        while not self._stop_event.is_set():
            claimed = await task_queue.claim_next_task(
                redis,
                agent_id=self.agent_id,
                role=self.role,
                block_ms=_BLOCK_MS,
            )
            if claimed is None:
                continue  # block timeout, loop again

            msg_id, fields = claimed
            await self._process(redis, msg_id, fields)

        logger.info("AgentWorker stopped: agent=%s", self.agent_id)

    async def _process(
        self,
        redis: Any,
        msg_id: str,
        fields: dict[str, str],
    ) -> None:
        """Process a single claimed task message end-to-end."""
        raw_task_id = fields.get("task_id", "")
        raw_pipeline_id = fields.get("pipeline_id", "")
        role = fields.get("role", self.role)
        prompt = fields.get("prompt", "")

        # Parse UUIDs defensively
        try:
            task_id = uuid.UUID(raw_task_id)
        except ValueError:
            logger.error("Invalid task_id in stream message: %s", raw_task_id)
            await task_queue.ack_task(redis, role=self.role, message_id=msg_id)
            return

        try:
            pipeline_id = uuid.UUID(raw_pipeline_id)
        except ValueError:
            pipeline_id_str = raw_pipeline_id
        else:
            pipeline_id_str = raw_pipeline_id

        # ── Rate limit check ──────────────────────────────────────────────────
        allowed = await task_queue.check_rate_limit(
            redis,
            agent_id=self.agent_id,
            rpm=self.rate_limit_rpm,
        )
        if not allowed:
            # Re-queue for retry without consuming an attempt
            logger.debug("Rate-limited: re-queuing task %s", task_id)
            await task_queue.ack_task(redis, role=self.role, message_id=msg_id)
            await redis.xadd(task_queue._stream_name(self.role), fields)
            await asyncio.sleep(1)
            return

        start_ts = time.monotonic()

        # ── Report started ────────────────────────────────────────────────────
        await agent_bus.report_task_started(
            redis,
            agent_id=self.agent_id,
            task_id=task_id,
            pipeline_id=pipeline_id_str,
        )

        async with AsyncSessionLocal() as db:
            # Load Task record and mark running
            task_result = await db.execute(select(Task).where(Task.id == task_id))
            task = task_result.scalar_one_or_none()

            if task is None:
                logger.warning("Task %s not found in DB — skipping", task_id)
                await task_queue.ack_task(redis, role=self.role, message_id=msg_id)
                return

            # Claim the task: assign agent + mark running
            task.agent_id = self.agent_id
            task.status = "running"
            task.started_at = datetime.now(timezone.utc)
            task.attempts = (task.attempts or 0) + 1
            await db.commit()

            # ── Build enriched context prompt (Task 7.4) ──────────────────────
            try:
                context_prompt = await _build_context(task, db)
            except Exception as exc:
                logger.warning("Context build failed for task %s: %s", task_id, exc)
                context_prompt = prompt  # fall back to raw prompt

        # ── Execute in container (Task 7.2) — runs in a thread pool ───────────
        loop = asyncio.get_event_loop()
        try:
            output, success = await asyncio.wait_for(
                loop.run_in_executor(
                    None,
                    _exec_task_in_container,
                    self.container_id,
                    str(task_id),
                    role,
                    context_prompt,
                ),
                timeout=_EXEC_TIMEOUT,
            )
        except asyncio.TimeoutError:
            output = f"[timeout] Task {task_id} exceeded {_EXEC_TIMEOUT}s execution limit"
            success = False

        duration_ms = int((time.monotonic() - start_ts) * 1000)
        token_in = max(1, len(context_prompt) // 4)
        token_out = max(1, len(output) // 4)

        # ── Persist result and record metric (Tasks 7.9) ──────────────────────
        async with AsyncSessionLocal() as db:
            task_result = await db.execute(select(Task).where(Task.id == task_id))
            task = task_result.scalar_one_or_none()

            if task:
                task.result = output
                task.status = "completed" if success else "failed"
                task.completed_at = datetime.now(timezone.utc)
                task.duration_ms = duration_ms
                task.token_input = token_in
                task.token_output = token_out
                await db.commit()

            await _record_metric(
                db,
                agent_id=self.agent_id,
                task_id=task_id,
                duration_ms=duration_ms,
                token_input=token_in,
                token_output=token_out,
                model_used=settings.ollama_agent_model,
                success=success,
            )

        # ── Report to orchestrator ─────────────────────────────────────────────
        if success:
            prom_tasks_completed.inc()
            prom_tokens_used.inc(token_in + token_out)
            await agent_bus.report_task_completed(
                redis,
                agent_id=self.agent_id,
                task_id=task_id,
                pipeline_id=pipeline_id_str,
                duration_ms=duration_ms,
                token_count=token_in + token_out,
            )
            await task_queue.ack_task(redis, role=self.role, message_id=msg_id)
        else:
            prom_tasks_failed.inc()
            await agent_bus.report_task_failed(
                redis,
                agent_id=self.agent_id,
                task_id=task_id,
                pipeline_id=pipeline_id_str,
                error=output,
                attempts=int(fields.get("attempts", "0")) + 1,
            )
            # Retry or dead-letter (Task 7.8)
            dead_lettered = await task_queue.fail_task(
                redis,
                role=self.role,
                message_id=msg_id,
                fields={**fields, "attempts": str(int(fields.get("attempts", "0")) + 1)},
                error=output,
            )
            if dead_lettered:
                logger.error(
                    "Task %s permanently failed after %s attempts",
                    task_id,
                    fields.get("max_attempts", "3"),
                )


# ── Worker pool (Task 7.3) ────────────────────────────────────────────────────


class WorkerPool:
    """
    Manages a set of ``AgentWorker`` asyncio tasks, one per active agent.

    Reconciliation runs every ``_POLL_INTERVAL`` seconds:
    * Discovers running agents that have containers.
    * Starts a worker for new agents (up to ``settings.max_concurrent_agent_workers``).
    * Stops workers for agents that have stopped/errored.
    """

    def __init__(self) -> None:
        # agent_id (str) → (worker, asyncio.Task)
        self._workers: dict[str, tuple[AgentWorker, asyncio.Task]] = {}
        self._reconcile_task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        """Start the background reconciliation loop."""
        self._stop_event.clear()
        self._reconcile_task = asyncio.create_task(
            self._reconcile_loop(), name="worker-pool-reconcile"
        )
        logger.info("WorkerPool started (max_workers=%d)", settings.max_concurrent_agent_workers)

    async def stop(self) -> None:
        """Gracefully stop all workers and the reconciliation loop."""
        self._stop_event.set()

        # Signal all workers to stop
        for agent_id, (worker, task) in list(self._workers.items()):
            worker.stop()

        # Wait for all worker tasks to finish (give them time to exit cleanly)
        if self._workers:
            tasks = [t for _, t in self._workers.values()]
            await asyncio.gather(*tasks, return_exceptions=True)
        self._workers.clear()

        if self._reconcile_task and not self._reconcile_task.done():
            self._reconcile_task.cancel()
            try:
                await self._reconcile_task
            except asyncio.CancelledError:
                pass

        logger.info("WorkerPool stopped")

    async def _reconcile_loop(self) -> None:
        """Periodic loop: sync workers with the set of running agents in DB."""
        while not self._stop_event.is_set():
            try:
                await self._reconcile()
            except Exception as exc:
                logger.warning("WorkerPool reconcile error: %s", exc)
            try:
                await asyncio.wait_for(
                    asyncio.shield(asyncio.ensure_future(self._stop_event.wait())),
                    timeout=_POLL_INTERVAL,
                )
                break  # stop event fired
            except asyncio.TimeoutError:
                pass  # normal — keep looping

    async def _reconcile(self) -> None:
        """Sync running agents → active worker tasks."""
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Agent).where(
                    Agent.status == "running",
                    Agent.container_id.isnot(None),
                )
            )
            active_agents: list[Agent] = list(result.scalars().all())

        active_ids = {str(a.id) for a in active_agents}
        current_ids = set(self._workers.keys())

        # ── Remove stale workers (agent stopped/removed) ──────────────────────
        for agent_id in current_ids - active_ids:
            worker, task = self._workers.pop(agent_id)
            worker.stop()
            logger.info("WorkerPool: stopping worker for agent %s (no longer running)", agent_id)

        # Clean up naturally completed tasks
        for agent_id in list(self._workers.keys()):
            _, task = self._workers[agent_id]
            if task.done():
                exc = task.exception() if not task.cancelled() else None
                if exc:
                    logger.warning("Worker for agent %s raised: %s", agent_id, exc)
                del self._workers[agent_id]

        # ── Start workers for new agents (respect concurrency cap) ────────────
        cap = settings.max_concurrent_agent_workers
        for agent in active_agents:
            agent_id_str = str(agent.id)
            if agent_id_str in self._workers:
                continue
            if len(self._workers) >= cap:
                logger.debug(
                    "WorkerPool at capacity (%d/%d) — skipping agent %s",
                    len(self._workers),
                    cap,
                    agent_id_str,
                )
                break

            # Determine rate limit from template capabilities if available
            rpm = settings.agent_rate_limit_rpm
            try:
                from services.template_registry import get_by_name
                tmpl = get_by_name(agent.template_name)
                if tmpl:
                    rpm = int(
                        tmpl.spec.capabilities.get("rateLimitRpm", rpm)
                    )
            except Exception:
                pass

            worker = AgentWorker(
                agent_id=agent.id,
                container_id=agent.container_id,
                role=agent.template_name,  # role == template_name by convention
                rate_limit_rpm=rpm,
            )
            task = asyncio.create_task(
                worker.run(), name=f"worker-{agent_id_str[:8]}"
            )
            self._workers[agent_id_str] = (worker, task)
            logger.info(
                "WorkerPool: started worker for agent %s (role=%s)",
                agent_id_str,
                agent.template_name,
            )

    def worker_count(self) -> int:
        return len(self._workers)

    def active_agent_ids(self) -> list[str]:
        return list(self._workers.keys())


# ── Module-level singleton ────────────────────────────────────────────────────

_pool: WorkerPool | None = None


async def recover_interrupted_tasks() -> None:
    """
    Task 12.2 — Worker recovery: check for interrupted tasks on startup.

    On the previous run, ``main.py`` marked in-flight tasks as 'interrupted'
    during graceful shutdown (or the process was killed before it could).
    On restart, we:
      * Re-queue tasks that still have attempts remaining (status → 'pending').
      * Permanently fail tasks that have exhausted max_attempts.

    This runs before the WorkerPool is started so that re-queued tasks will be
    picked up immediately by the worker loops.
    """
    from sqlalchemy import select

    logger.info("Worker recovery: scanning for interrupted tasks...")
    recovered = 0
    failed_permanently = 0

    try:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Task).where(Task.status.in_(["running", "interrupted"]))
            )
            stale_tasks: list[Task] = list(result.scalars().all())

            if not stale_tasks:
                logger.info("Worker recovery: no interrupted tasks found")
                return

            redis = await get_redis()
            for task in stale_tasks:
                if task.attempts >= task.max_attempts:
                    task.status = "failed"
                    task.result = (
                        "[worker-recovery] Permanently failed: "
                        f"exhausted {task.max_attempts} attempt(s) before restart"
                    )
                    failed_permanently += 1
                    logger.warning(
                        "Worker recovery: task %s permanently failed (attempts=%d/%d)",
                        task.id, task.attempts, task.max_attempts,
                    )
                else:
                    # Re-enqueue to the Redis Stream so the worker pool picks it up
                    task.status = "pending"
                    task.started_at = None
                    try:
                        from services import task_queue
                        await task_queue.enqueue_task(
                            redis,
                            task_id=task.id,
                            pipeline_id=task.pipeline_id,
                            role=task.role,
                            prompt=task.prompt,
                            priority=task.priority,
                        )
                        recovered += 1
                        logger.info(
                            "Worker recovery: re-queued task %s (role=%s, attempt=%d/%d)",
                            task.id, task.role, task.attempts, task.max_attempts,
                        )
                    except Exception as enqueue_exc:
                        task.status = "failed"
                        task.result = f"[worker-recovery] Re-enqueue failed: {enqueue_exc}"
                        failed_permanently += 1
                        logger.error(
                            "Worker recovery: could not re-enqueue task %s: %s",
                            task.id, enqueue_exc,
                        )

            await db.commit()

        logger.info(
            "Worker recovery complete: %d re-queued, %d permanently failed",
            recovered,
            failed_permanently,
        )
    except Exception as exc:
        logger.error("Worker recovery error: %s", exc)


async def start_pool() -> None:
    """Create and start the global WorkerPool (called from ``main.py`` lifespan)."""
    global _pool
    _pool = WorkerPool()
    await _pool.start()


async def stop_pool() -> None:
    """Stop the global WorkerPool (called from ``main.py`` lifespan shutdown)."""
    global _pool
    if _pool is not None:
        await _pool.stop()
        _pool = None


def get_pool() -> WorkerPool | None:
    """Return the active WorkerPool (or None if not started)."""
    return _pool
