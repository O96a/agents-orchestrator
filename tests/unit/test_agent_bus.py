"""
tests/unit/test_agent_bus.py — Unit tests for Phase 7: Agent Communication Bus.

Covers Tasks 7.10:
  * Queue operations: enqueue, claim, ack, fail, DLQ  (services/task_queue.py)
  * Rate limiter: token-bucket allow / deny             (services/task_queue.py)
  * Inter-agent messaging via Redis pub/sub             (services/agent_bus.py)
  * Agent-to-orchestrator status reporting              (services/agent_bus.py)
  * Worker: context building from predecessor tasks     (workers/agent_worker.py)
  * Worker: docker exec execution path                  (workers/agent_worker.py)
  * WorkerPool: concurrency and reconciliation          (workers/agent_worker.py)
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

# ── Helpers ───────────────────────────────────────────────────────────────────


def _make_redis_mock() -> AsyncMock:
    """Return a fully-mocked async Redis client."""
    mock = AsyncMock()
    mock.xgroup_create = AsyncMock(return_value=True)
    mock.xadd = AsyncMock(return_value="1000000-0")
    mock.xreadgroup = AsyncMock(return_value=None)
    mock.xack = AsyncMock(return_value=1)
    mock.xautoclaim = AsyncMock(return_value=("0-0", [], []))
    mock.xrange = AsyncMock(return_value=[])
    mock.xlen = AsyncMock(return_value=0)
    mock.delete = AsyncMock(return_value=1)
    mock.eval = AsyncMock(return_value=1)
    mock.hmget = AsyncMock(return_value=[None, None])
    mock.hmset = AsyncMock(return_value=True)
    mock.expire = AsyncMock(return_value=True)
    mock.publish = AsyncMock(return_value=1)
    mock.lrange = AsyncMock(return_value=[])
    mock.xpending = AsyncMock(return_value=(0, None, None, []))
    mock.xinfo_stream = AsyncMock(return_value={"length": 0})
    return mock


# ═════════════════════════════════════════════════════════════════════════════
# Task Queue Tests (Tasks 7.1, 7.8)
# ═════════════════════════════════════════════════════════════════════════════


class TestTaskQueueEnqueue:
    """Test Redis Streams producer (enqueue_task)."""

    @pytest.mark.asyncio
    async def test_enqueue_creates_consumer_group_and_adds_message(self):
        """enqueue_task should XGROUP CREATE then XADD the task fields."""
        from services.task_queue import enqueue_task

        redis = _make_redis_mock()
        tid = uuid.uuid4()
        pid = uuid.uuid4()

        msg_id = await enqueue_task(
            redis,
            task_id=tid,
            role="researcher",
            pipeline_id=pid,
            prompt="Research quantum computing",
            priority=1,
            max_attempts=3,
        )

        assert msg_id == "1000000-0"
        redis.xgroup_create.assert_called_once()
        redis.xadd.assert_called_once()

        # Verify stream name contains role
        call_args = redis.xadd.call_args
        stream_name: str = call_args.args[0]
        assert "researcher" in stream_name

        # Verify required fields in the message
        fields: dict = call_args.args[1]
        assert str(tid) == fields["task_id"]
        assert str(pid) == fields["pipeline_id"]
        assert fields["role"] == "researcher"
        assert fields["prompt"] == "Research quantum computing"

    @pytest.mark.asyncio
    async def test_enqueue_different_roles_use_different_streams(self):
        """Each role should have its own Redis Stream key."""
        from services.task_queue import enqueue_task, _stream_name

        assert _stream_name("analyst") != _stream_name("researcher")
        assert "analyst" in _stream_name("analyst")
        assert "researcher" in _stream_name("researcher")

    @pytest.mark.asyncio
    async def test_busygroup_error_is_silently_ignored(self):
        """Consumer group creation errors (BUSYGROUP) should not raise."""
        from services.task_queue import ensure_consumer_group

        redis = _make_redis_mock()
        import redis.asyncio as aioredis

        redis.xgroup_create = AsyncMock(
            side_effect=aioredis.ResponseError("BUSYGROUP Consumer Group already exists")
        )
        # Should not raise
        await ensure_consumer_group(redis, role="analyst")


class TestTaskQueueClaim:
    """Test Redis Streams consumer (claim_next_task)."""

    @pytest.mark.asyncio
    async def test_claim_returns_none_on_timeout(self):
        """No messages → XREADGROUP returns empty → claim returns None."""
        from services.task_queue import claim_next_task

        redis = _make_redis_mock()
        redis.xreadgroup = AsyncMock(return_value=None)

        result = await claim_next_task(
            redis, agent_id=uuid.uuid4(), role="analyst", block_ms=100
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_claim_returns_message_id_and_fields(self):
        """When XREADGROUP yields a message, claim_next_task returns (msg_id, fields)."""
        from services.task_queue import claim_next_task

        redis = _make_redis_mock()
        tid = str(uuid.uuid4())
        expected_fields = {
            "task_id": tid,
            "role": "analyst",
            "pipeline_id": str(uuid.uuid4()),
            "prompt": "Analyse market data",
            "attempts": "0",
            "max_attempts": "3",
            "priority": "0",
            "enqueued_at": str(time.time()),
        }
        redis.xreadgroup = AsyncMock(
            return_value=[["tasks:stream:analyst", [("1000001-0", expected_fields)]]]
        )

        result = await claim_next_task(
            redis, agent_id=uuid.uuid4(), role="analyst", block_ms=100
        )

        assert result is not None
        msg_id, fields = result
        assert msg_id == "1000001-0"
        assert fields["task_id"] == tid

    @pytest.mark.asyncio
    async def test_claim_returns_none_on_empty_message_list(self):
        """XREADGROUP can return a stream entry with zero messages."""
        from services.task_queue import claim_next_task

        redis = _make_redis_mock()
        redis.xreadgroup = AsyncMock(
            return_value=[["tasks:stream:analyst", []]]
        )

        result = await claim_next_task(
            redis, agent_id=uuid.uuid4(), role="analyst", block_ms=100
        )
        assert result is None


class TestTaskQueueAckAndFail:
    """Test ACK and failure handling including DLQ routing."""

    @pytest.mark.asyncio
    async def test_ack_calls_xack(self):
        from services.task_queue import ack_task

        redis = _make_redis_mock()
        await ack_task(redis, role="writer", message_id="999-0")
        redis.xack.assert_called_once()

    @pytest.mark.asyncio
    async def test_fail_task_sends_to_dlq_when_max_attempts_reached(self):
        """When attempts >= max_attempts the task should be dead-lettered."""
        from services.task_queue import fail_task

        redis = _make_redis_mock()
        fields = {
            "task_id": str(uuid.uuid4()),
            "role": "writer",
            "pipeline_id": str(uuid.uuid4()),
            "prompt": "Write blog post",
            "attempts": "2",        # third attempt
            "max_attempts": "3",
            "enqueued_at": "0",
        }

        dead_lettered = await fail_task(
            redis, role="writer", message_id="999-0", fields=fields, error="exec failed"
        )

        assert dead_lettered is True
        # DLQ entry must have been written
        redis.xadd.assert_called()
        # First xadd call should target the DLQ stream
        dlq_call = redis.xadd.call_args_list[-1]
        from core.config import settings
        assert settings.redis_dlq_stream in dlq_call.args[0]

    @pytest.mark.asyncio
    async def test_fail_task_reenqueues_when_retries_remain(self):
        """Task should be re-enqueued when retries remain."""
        from services.task_queue import fail_task

        redis = _make_redis_mock()
        fields = {
            "task_id": str(uuid.uuid4()),
            "role": "analyst",
            "pipeline_id": str(uuid.uuid4()),
            "prompt": "Analyse data",
            "attempts": "0",       # first attempt
            "max_attempts": "3",
            "enqueued_at": "0",
        }

        dead_lettered = await fail_task(
            redis, role="analyst", message_id="888-0", fields=fields, error="timeout"
        )

        assert dead_lettered is False
        # Should re-add to role stream (not DLQ)
        call = redis.xadd.call_args
        stream: str = call.args[0]
        assert "analyst" in stream
        from core.config import settings
        assert settings.redis_dlq_stream not in stream

    @pytest.mark.asyncio
    async def test_dlq_list_and_purge(self):
        """list_dlq_tasks and purge_dlq should call the right Redis commands."""
        from services.task_queue import list_dlq_tasks, purge_dlq

        redis = _make_redis_mock()
        sample_entry = (
            "1234-0",
            {"task_id": str(uuid.uuid4()), "error": "boom", "final_attempts": "3"},
        )
        redis.xrange = AsyncMock(return_value=[sample_entry])
        redis.xlen = AsyncMock(return_value=1)

        entries = await list_dlq_tasks(redis, count=10)
        assert len(entries) == 1
        assert entries[0]["msg_id"] == "1234-0"
        assert entries[0]["error"] == "boom"

        removed = await purge_dlq(redis)
        assert removed == 1
        redis.delete.assert_called_once()


# ═════════════════════════════════════════════════════════════════════════════
# Rate Limiter Tests (Task 7.5)
# ═════════════════════════════════════════════════════════════════════════════


class TestRateLimiter:
    """Token-bucket rate limiter tests."""

    @pytest.mark.asyncio
    async def test_rate_limit_allowed_returns_true(self):
        """Lua script returning 1 → allowed."""
        from services.task_queue import check_rate_limit

        redis = _make_redis_mock()
        redis.eval = AsyncMock(return_value=1)

        allowed = await check_rate_limit(redis, agent_id=uuid.uuid4(), rpm=60)
        assert allowed is True
        redis.eval.assert_called_once()

    @pytest.mark.asyncio
    async def test_rate_limit_denied_returns_false(self):
        """Lua script returning 0 → throttled."""
        from services.task_queue import check_rate_limit

        redis = _make_redis_mock()
        redis.eval = AsyncMock(return_value=0)

        allowed = await check_rate_limit(redis, agent_id=uuid.uuid4(), rpm=60)
        assert allowed is False

    @pytest.mark.asyncio
    async def test_rate_limit_uses_settings_default_when_rpm_is_none(self):
        """When rpm=None the function must still call eval (uses settings default)."""
        from services.task_queue import check_rate_limit
        from core.config import settings

        redis = _make_redis_mock()
        redis.eval = AsyncMock(return_value=1)

        await check_rate_limit(redis, agent_id=uuid.uuid4(), rpm=None)
        redis.eval.assert_called_once()

        # Verify capacity matches settings.agent_rate_limit_rpm
        call_args = redis.eval.call_args.args
        # ARGV[1] = capacity, ARGV[2] = rate, ARGV[3] = now, ARGV[4] = cost
        capacity = int(call_args[3])  # call_args: (script, num_keys, key, cap, rate, now, cost)
        assert capacity == settings.agent_rate_limit_rpm

    @pytest.mark.asyncio
    async def test_rate_limit_uses_per_agent_key(self):
        """Each agent gets a distinct Redis key for isolation."""
        from services.task_queue import check_rate_limit

        redis = _make_redis_mock()
        redis.eval = AsyncMock(return_value=1)

        agent_a = uuid.uuid4()
        agent_b = uuid.uuid4()

        await check_rate_limit(redis, agent_id=agent_a, rpm=10)
        await check_rate_limit(redis, agent_id=agent_b, rpm=10)

        calls = redis.eval.call_args_list
        key_a = calls[0].args[2]
        key_b = calls[1].args[2]
        assert key_a != key_b
        assert str(agent_a) in key_a
        assert str(agent_b) in key_b


# ═════════════════════════════════════════════════════════════════════════════
# Inter-agent Messaging Tests (Task 7.6)
# ═════════════════════════════════════════════════════════════════════════════


class TestInterAgentMessaging:
    """Tests for agent → agent pub/sub messaging."""

    @pytest.mark.asyncio
    async def test_publish_agent_message_calls_publish(self):
        from services.agent_bus import publish_agent_message

        redis = _make_redis_mock()
        sender = uuid.uuid4()
        target = uuid.uuid4()

        count = await publish_agent_message(
            redis,
            sender_id=sender,
            target_id=target,
            content="Hello from agent A",
        )

        assert count == 1  # mocked return
        redis.publish.assert_called_once()

        # Channel must reference the target agent ID
        channel_arg = redis.publish.call_args.args[0]
        assert str(target) in channel_arg

    @pytest.mark.asyncio
    async def test_publish_agent_message_payload_is_valid_json(self):
        """Published payload must be parseable JSON with expected keys."""
        from services.agent_bus import publish_agent_message

        redis = _make_redis_mock()
        captured: list[str] = []

        async def capture_publish(channel, payload):
            captured.append(payload)
            return 1

        redis.publish = capture_publish

        sender = uuid.uuid4()
        target = uuid.uuid4()
        await publish_agent_message(
            redis,
            sender_id=sender,
            target_id=target,
            content="test content",
            message_type="task_share",
            metadata={"pipeline_id": "abc"},
        )

        assert len(captured) == 1
        parsed = json.loads(captured[0])
        assert parsed["type"] == "task_share"
        assert parsed["sender_id"] == str(sender)
        assert parsed["target_id"] == str(target)
        assert parsed["content"] == "test content"
        assert parsed["metadata"]["pipeline_id"] == "abc"
        assert "ts" in parsed

    @pytest.mark.asyncio
    async def test_agent_msg_channel_naming(self):
        """Channel name must contain the target agent ID."""
        from services.agent_bus import agent_msg_channel

        aid = uuid.uuid4()
        ch = agent_msg_channel(aid)
        assert str(aid) in ch
        assert ch.startswith("agent:msg:")


# ═════════════════════════════════════════════════════════════════════════════
# Agent-to-Orchestrator Reporting Tests (Task 7.7)
# ═════════════════════════════════════════════════════════════════════════════


class TestOrchestratorReporting:
    """Tests for agent status reporting via Redis pub/sub."""

    @pytest.mark.asyncio
    async def test_report_task_started_publishes_event(self):
        from services.agent_bus import report_task_started

        redis = _make_redis_mock()
        await report_task_started(
            redis,
            agent_id=uuid.uuid4(),
            task_id=uuid.uuid4(),
            pipeline_id=uuid.uuid4(),
        )
        redis.publish.assert_called_once()
        payload = json.loads(redis.publish.call_args.args[1])
        assert payload["type"] == "task_started"

    @pytest.mark.asyncio
    async def test_report_task_completed_includes_metrics(self):
        from services.agent_bus import report_task_completed

        redis = _make_redis_mock()
        captured: list[str] = []

        async def capture(channel, payload):
            captured.append(payload)
            return 1

        redis.publish = capture
        await report_task_completed(
            redis,
            agent_id=uuid.uuid4(),
            task_id=uuid.uuid4(),
            pipeline_id=uuid.uuid4(),
            duration_ms=1200,
            token_count=350,
        )
        parsed = json.loads(captured[0])
        assert parsed["type"] == "task_completed"
        assert parsed["detail"]["duration_ms"] == 1200
        assert parsed["detail"]["token_count"] == 350

    @pytest.mark.asyncio
    async def test_report_task_failed_includes_error(self):
        from services.agent_bus import report_task_failed

        redis = _make_redis_mock()
        captured: list[str] = []

        async def capture(channel, payload):
            captured.append(payload)
            return 1

        redis.publish = capture
        await report_task_failed(
            redis,
            agent_id=uuid.uuid4(),
            task_id=uuid.uuid4(),
            pipeline_id=uuid.uuid4(),
            error="container unreachable",
            attempts=2,
        )
        parsed = json.loads(captured[0])
        assert parsed["type"] == "task_failed"
        assert "unreachable" in parsed["detail"]["error"]
        assert parsed["detail"]["attempts"] == 2

    @pytest.mark.asyncio
    async def test_report_task_progress_includes_pct(self):
        from services.agent_bus import report_task_progress

        redis = _make_redis_mock()
        captured: list[str] = []

        async def capture(channel, payload):
            captured.append(payload)
            return 1

        redis.publish = capture
        await report_task_progress(
            redis,
            agent_id=uuid.uuid4(),
            task_id=uuid.uuid4(),
            pipeline_id=uuid.uuid4(),
            progress_pct=50.0,
            note="halfway done",
        )
        parsed = json.loads(captured[0])
        assert parsed["type"] == "task_progress"
        assert parsed["detail"]["progress_pct"] == 50.0
        assert parsed["detail"]["note"] == "halfway done"

    @pytest.mark.asyncio
    async def test_all_events_published_to_same_channel(self):
        """All status events should go to the shared orchestrator channel."""
        from services.agent_bus import (
            report_task_started,
            report_task_completed,
            report_task_failed,
            agent_status_channel,
        )

        channels: list[str] = []

        async def capture(channel, payload):
            channels.append(channel)
            return 1

        redis = _make_redis_mock()
        redis.publish = capture

        kwargs = dict(
            redis=redis,
            agent_id=uuid.uuid4(),
            task_id=uuid.uuid4(),
            pipeline_id=uuid.uuid4(),
        )
        await report_task_started(**kwargs)
        await report_task_completed(**kwargs)
        await report_task_failed(**kwargs, error="boom")

        assert all(ch == agent_status_channel() for ch in channels)


# ═════════════════════════════════════════════════════════════════════════════
# Context Builder Tests (Task 7.4)
# ═════════════════════════════════════════════════════════════════════════════


class TestContextBuilder:
    """Tests for the task context enrichment logic."""

    @pytest.mark.asyncio
    async def test_context_includes_predecessor_results(self):
        """When depends_on is set the builder should append predecessor output."""
        from workers.agent_worker import _build_context

        pred_id = uuid.uuid4()
        pred_task = MagicMock()
        pred_task.id = pred_id
        pred_task.role = "researcher"
        pred_task.result = "Research findings here"
        pred_task.depends_on = []
        pred_task.is_feedback = False
        pred_task.feedback_for = None
        pred_task.agent_id = None

        main_task = MagicMock()
        main_task.id = uuid.uuid4()
        main_task.prompt = "Write a report based on research"
        main_task.depends_on = [pred_id]
        main_task.is_feedback = False
        main_task.feedback_for = None
        main_task.agent_id = None

        db = AsyncMock()
        db.execute = AsyncMock(
            return_value=MagicMock(
                scalars=MagicMock(
                    return_value=MagicMock(all=MagicMock(return_value=[pred_task]))
                )
            )
        )

        with patch("workers.agent_worker.get_redis", new=AsyncMock()):
            context = await _build_context(main_task, db)

        assert "Write a report based on research" in context
        assert "Research findings here" in context
        assert "RESEARCHER OUTPUT" in context

    @pytest.mark.asyncio
    async def test_context_no_predecessors(self):
        """No depends_on → context is just the raw prompt."""
        from workers.agent_worker import _build_context

        task = MagicMock()
        task.prompt = "Do something standalone"
        task.depends_on = []
        task.is_feedback = False
        task.feedback_for = None
        task.agent_id = None

        db = AsyncMock()

        with patch("workers.agent_worker.get_redis", new=AsyncMock()):
            context = await _build_context(task, db)

        assert context == "Do something standalone"

    @pytest.mark.asyncio
    async def test_context_includes_feedback_source(self):
        """Feedback tasks should include the original output in the context."""
        from workers.agent_worker import _build_context

        src_id = uuid.uuid4()
        src_task = MagicMock()
        src_task.result = "Original draft text"

        feedback_task = MagicMock()
        feedback_task.prompt = "Please improve this draft"
        feedback_task.depends_on = []
        feedback_task.is_feedback = True
        feedback_task.feedback_for = src_id
        feedback_task.agent_id = None

        db = AsyncMock()
        # depends_on query → no predecessors
        # feedback_for query → src_task
        db.execute = AsyncMock(
            side_effect=[
                MagicMock(scalar_one_or_none=MagicMock(return_value=src_task)),
            ]
        )

        with patch("workers.agent_worker.get_redis", new=AsyncMock()):
            context = await _build_context(feedback_task, db)

        assert "Please improve this draft" in context
        assert "Original draft text" in context

    @pytest.mark.asyncio
    async def test_context_includes_agent_memory_from_redis(self):
        """When agent_id is set the builder should inject recent chat history."""
        from workers.agent_worker import _build_context

        agent_id = uuid.uuid4()
        task = MagicMock()
        task.prompt = "Continue the work"
        task.depends_on = []
        task.is_feedback = False
        task.feedback_for = None
        task.agent_id = agent_id

        history_msg = json.dumps(
            {"role": "user", "content": "Previous instruction", "timestamp": "now"}
        )
        mock_redis = AsyncMock()
        mock_redis.lrange = AsyncMock(return_value=[history_msg])

        db = AsyncMock()

        with patch("workers.agent_worker.get_redis", return_value=mock_redis):
            context = await _build_context(task, db)

        assert "Previous instruction" in context
        assert "USER" in context


# ═════════════════════════════════════════════════════════════════════════════
# Docker Exec Tests (Task 7.2)
# ═════════════════════════════════════════════════════════════════════════════


class TestDockerExec:
    """Tests for the container execution helper."""

    def test_exec_returns_output_on_success(self):
        from workers.agent_worker import _exec_task_in_container

        mock_container = MagicMock()
        mock_container.exec_run.return_value = MagicMock(
            output=b"Task output from agent\n",
            exit_code=0,
        )
        mock_docker = MagicMock()
        mock_docker.containers.get.return_value = mock_container

        with patch("workers.agent_worker.get_docker", return_value=mock_docker):
            output, success = _exec_task_in_container(
                "container123", str(uuid.uuid4()), "analyst", "Do analysis"
            )

        assert success is True
        assert "Task output" in output

    def test_exec_returns_failure_on_nonzero_exit(self):
        from workers.agent_worker import _exec_task_in_container

        mock_container = MagicMock()
        mock_container.exec_run.return_value = MagicMock(
            output=b"Something went wrong",
            exit_code=1,
        )
        mock_docker = MagicMock()
        mock_docker.containers.get.return_value = mock_container

        with patch("workers.agent_worker.get_docker", return_value=mock_docker):
            output, success = _exec_task_in_container(
                "container123", str(uuid.uuid4()), "analyst", "Do analysis"
            )

        assert success is False
        assert "Something went wrong" in output

    def test_exec_handles_docker_exception(self):
        from workers.agent_worker import _exec_task_in_container

        mock_docker = MagicMock()
        mock_docker.containers.get.side_effect = Exception("Container not found")

        with patch("workers.agent_worker.get_docker", return_value=mock_docker):
            output, success = _exec_task_in_container(
                "bad-container", str(uuid.uuid4()), "analyst", "Do analysis"
            )

        assert success is False
        assert "docker-exec-error" in output

    def test_exec_generates_stub_when_no_output(self):
        """Container exec with empty output should still return a non-empty stub."""
        from workers.agent_worker import _exec_task_in_container

        mock_container = MagicMock()
        mock_container.exec_run.return_value = MagicMock(
            output=None,
            exit_code=0,
        )
        mock_docker = MagicMock()
        mock_docker.containers.get.return_value = mock_container

        with patch("workers.agent_worker.get_docker", return_value=mock_docker):
            output, success = _exec_task_in_container(
                "container123", str(uuid.uuid4()), "analyst", "Do analysis"
            )

        assert success is True
        assert len(output) > 0


# ═════════════════════════════════════════════════════════════════════════════
# Worker Pool Tests (Task 7.3)
# ═════════════════════════════════════════════════════════════════════════════


class TestWorkerPool:
    """Tests for WorkerPool concurrency management."""

    @pytest.mark.asyncio
    async def test_pool_starts_and_stops_cleanly(self):
        """start_pool and stop_pool should not raise."""
        from workers import agent_worker

        with patch("workers.agent_worker.AsyncSessionLocal") as mock_session_factory:
            # Return empty agent list to prevent workers from starting
            mock_session = AsyncMock()
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=False)
            mock_session.execute = AsyncMock(
                return_value=MagicMock(
                    scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
                )
            )
            mock_session_factory.return_value = mock_session

            await agent_worker.start_pool()
            pool = agent_worker.get_pool()
            assert pool is not None
            assert pool.worker_count() == 0

            await agent_worker.stop_pool()
            assert agent_worker.get_pool() is None

    @pytest.mark.asyncio
    async def test_pool_respects_max_concurrent_workers(self):
        """WorkerPool should not exceed settings.max_concurrent_agent_workers."""
        from workers.agent_worker import WorkerPool
        from core.config import settings

        pool = WorkerPool()

        # Create more agents than the cap
        cap = settings.max_concurrent_agent_workers
        agents = []
        for i in range(cap + 3):
            a = MagicMock()
            a.id = uuid.uuid4()
            a.container_id = f"container-{i}"
            a.template_name = "generic"
            a.status = "running"
            agents.append(a)

        with (
            patch("workers.agent_worker.AsyncSessionLocal") as mock_session_factory,
            patch("workers.agent_worker.AgentWorker") as MockWorker,
        ):
            mock_session = AsyncMock()
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=False)
            mock_session.execute = AsyncMock(
                return_value=MagicMock(
                    scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=agents)))
                )
            )
            mock_session_factory.return_value = mock_session

            # Worker.run() never completes during test
            mock_worker_instance = MagicMock()
            mock_worker_instance.run = AsyncMock(side_effect=asyncio.CancelledError)
            mock_worker_instance.stop = MagicMock()
            MockWorker.return_value = mock_worker_instance

            await pool._reconcile()

        assert pool.worker_count() <= cap

    @pytest.mark.asyncio
    async def test_pool_active_agent_ids_reflects_workers(self):
        """active_agent_ids() should list current worker agent IDs."""
        from workers.agent_worker import WorkerPool

        pool = WorkerPool()
        assert pool.active_agent_ids() == []

        # Manually insert a fake worker entry
        fake_id = str(uuid.uuid4())
        fake_task = asyncio.create_task(asyncio.sleep(0))
        pool._workers[fake_id] = (MagicMock(), fake_task)

        assert fake_id in pool.active_agent_ids()
        fake_task.cancel()

    @pytest.mark.asyncio
    async def test_pool_removes_stale_workers_on_reconcile(self):
        """Workers for agents that are no longer running should be removed."""
        from workers.agent_worker import WorkerPool

        pool = WorkerPool()

        stale_id = str(uuid.uuid4())
        done_task = asyncio.create_task(asyncio.sleep(0))
        await asyncio.sleep(0)  # let it complete

        mock_worker = MagicMock()
        mock_worker.stop = MagicMock()
        pool._workers[stale_id] = (mock_worker, done_task)

        with patch("workers.agent_worker.AsyncSessionLocal") as mock_session_factory:
            mock_session = AsyncMock()
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=False)
            # No active agents returned
            mock_session.execute = AsyncMock(
                return_value=MagicMock(
                    scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
                )
            )
            mock_session_factory.return_value = mock_session

            await pool._reconcile()

        # The stale worker should have been cleaned up
        assert stale_id not in pool._workers
