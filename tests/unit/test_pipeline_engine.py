"""
tests/unit/test_pipeline_engine.py — Unit tests for Phase 6: pipeline engine.

Task 6.15:
  - Task decomposition (correct plan structure, circular dep detection)
  - Pipeline dispatch (records created, ready tasks queued)
  - Dependency resolution (topological sort, circular dep, readiness check)
  - Feedback loop (max iterations, result propagation)
  - Result assembly (single-task passthrough, multi-task Ollama call)
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ═══════════════════════════════════════════════════════════════════════════════
# 6.4 — Dependency Resolution / Topological Sort
# ═══════════════════════════════════════════════════════════════════════════════


def _make_task(tid: uuid.UUID, depends_on: list[uuid.UUID], is_feedback: bool = False) -> MagicMock:
    task = MagicMock()
    task.id = tid
    task.depends_on = depends_on
    task.is_feedback = is_feedback
    task.role = "researcher"
    task.status = "pending"
    task.result = None
    task.priority = len(depends_on)
    return task


class TestTopologicalSort:
    """Validate the topological sort / dependency resolver."""

    def test_single_task_no_deps(self):
        from services.pipeline_engine import _topological_sort

        t1 = _make_task(uuid.uuid4(), [])
        levels = _topological_sort([t1])
        assert len(levels) == 1
        assert levels[0] == [t1]

    def test_linear_chain(self):
        from services.pipeline_engine import _topological_sort

        a = uuid.uuid4()
        b = uuid.uuid4()
        c = uuid.uuid4()
        t_a = _make_task(a, [])
        t_b = _make_task(b, [a])
        t_c = _make_task(c, [b])

        levels = _topological_sort([t_c, t_b, t_a])  # unsorted input
        assert len(levels) == 3
        assert t_a in levels[0]
        assert t_b in levels[1]
        assert t_c in levels[2]

    def test_parallel_tasks_same_level(self):
        from services.pipeline_engine import _topological_sort

        t1 = _make_task(uuid.uuid4(), [])
        t2 = _make_task(uuid.uuid4(), [])
        t3_id = uuid.uuid4()
        t3 = _make_task(t3_id, [t1.id, t2.id])

        levels = _topological_sort([t1, t2, t3])
        assert len(levels) == 2
        level_0_ids = {t.id for t in levels[0]}
        assert t1.id in level_0_ids
        assert t2.id in level_0_ids
        assert t3 in levels[1]

    def test_circular_dependency_raises(self):
        from services.pipeline_engine import _topological_sort

        a = uuid.uuid4()
        b = uuid.uuid4()
        t_a = _make_task(a, [b])
        t_b = _make_task(b, [a])

        with pytest.raises(ValueError, match="Circular"):
            _topological_sort([t_a, t_b])

    def test_empty_task_list(self):
        from services.pipeline_engine import _topological_sort

        assert _topological_sort([]) == []


class TestDetectCircularDeps:
    """Validate the circular dependency detector for PipelineStep graphs."""

    def test_no_cycle(self):
        from services.pipeline_engine import detect_circular_deps
        from schemas.orchestrator import PipelineStep

        steps = [
            PipelineStep(id="a", role="researcher", description="R", inputs=[]),
            PipelineStep(id="b", role="writer", description="W", inputs=["a"]),
        ]
        assert detect_circular_deps(steps) is False

    def test_self_loop(self):
        from services.pipeline_engine import detect_circular_deps
        from schemas.orchestrator import PipelineStep

        steps = [
            PipelineStep(id="a", role="researcher", description="R", inputs=["a"]),
        ]
        assert detect_circular_deps(steps) is True

    def test_two_node_cycle(self):
        from services.pipeline_engine import detect_circular_deps
        from schemas.orchestrator import PipelineStep

        steps = [
            PipelineStep(id="a", role="researcher", description="R", inputs=["b"]),
            PipelineStep(id="b", role="writer", description="W", inputs=["a"]),
        ]
        assert detect_circular_deps(steps) is True

    def test_longer_cycle(self):
        from services.pipeline_engine import detect_circular_deps
        from schemas.orchestrator import PipelineStep

        steps = [
            PipelineStep(id="a", role="researcher", description="R", inputs=[]),
            PipelineStep(id="b", role="analyst", description="A", inputs=["a"]),
            PipelineStep(id="c", role="writer", description="W", inputs=["b", "a"]),
        ]
        assert detect_circular_deps(steps) is False


# ═══════════════════════════════════════════════════════════════════════════════
# 6.2 — Task Decomposition
# ═══════════════════════════════════════════════════════════════════════════════


class TestDecompose:
    """Validate orchestrator decompose wrapper."""

    @pytest.mark.asyncio
    async def test_decompose_returns_plan(self):
        from schemas.orchestrator import TaskPlan, PipelineStep

        mock_plan = TaskPlan(
            pipeline_name="Test Pipeline",
            description="A test pipeline",
            steps=[
                PipelineStep(id="step_1", role="researcher", description="Research stuff", inputs=[]),
                PipelineStep(id="step_2", role="writer", description="Write stuff", inputs=["step_1"]),
            ],
        )

        with patch("services.pipeline_engine.orchestrator_svc.decompose_task", AsyncMock(return_value=mock_plan)):
            from services.pipeline_engine import decompose

            result = await decompose("Research and write about quantum computing")
            assert result.pipeline_name == "Test Pipeline"
            assert len(result.steps) == 2

    @pytest.mark.asyncio
    async def test_decompose_raises_on_none(self):
        with patch("services.pipeline_engine.orchestrator_svc.decompose_task", AsyncMock(return_value=None)):
            from services.pipeline_engine import decompose

            with pytest.raises(RuntimeError, match="decomposition"):
                await decompose("some task")


# ═══════════════════════════════════════════════════════════════════════════════
# 6.8 — Result Assembly
# ═══════════════════════════════════════════════════════════════════════════════


class TestAssembleResults:
    """Validate result assembler logic."""

    @pytest.mark.asyncio
    async def test_single_task_passthrough(self):
        """Single-task pipeline: return result directly without LLM call."""
        from services.pipeline_engine import _assemble_results

        pipeline = MagicMock()
        pipeline.id = uuid.uuid4()
        pipeline.user_input = "test"

        task = MagicMock()
        task.is_feedback = False
        task.result = "The only result"
        task.role = "researcher"
        task.completed_at = datetime.now(timezone.utc)

        db = AsyncMock()

        with patch("services.pipeline_engine.ollama_client.chat_with_fallback") as mock_llm:
            result = await _assemble_results(pipeline, [task], db)

        assert result == "The only result"
        mock_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_multi_task_calls_ollama(self):
        """Multi-task pipeline: calls Ollama to assemble."""
        from services.pipeline_engine import _assemble_results

        pipeline = MagicMock()
        pipeline.id = uuid.uuid4()
        pipeline.user_input = "Research and write"

        now = datetime.now(timezone.utc)
        t1 = MagicMock()
        t1.is_feedback = False
        t1.result = "Research output"
        t1.role = "researcher"
        t1.completed_at = now

        t2 = MagicMock()
        t2.is_feedback = False
        t2.result = "Article output"
        t2.role = "writer"
        t2.completed_at = now

        db = AsyncMock()

        with patch(
            "services.pipeline_engine.ollama_client.chat_with_fallback",
            AsyncMock(return_value=("Final assembled document", "model", False)),
        ):
            result = await _assemble_results(pipeline, [t1, t2], db)

        assert result == "Final assembled document"

    @pytest.mark.asyncio
    async def test_no_tasks_returns_placeholder(self):
        from services.pipeline_engine import _assemble_results

        pipeline = MagicMock()
        pipeline.id = uuid.uuid4()
        pipeline.user_input = "test"

        db = AsyncMock()
        result = await _assemble_results(pipeline, [], db)
        assert "No results" in result


# ═══════════════════════════════════════════════════════════════════════════════
# 6.1 — Pipeline Template Loading (6.9)
# ═══════════════════════════════════════════════════════════════════════════════


class TestPipelineTemplates:
    """Validate YAML template loading and variable substitution."""

    def test_load_existing_template(self):
        from services.pipeline_engine import load_pipeline_template

        template = load_pipeline_template("research_and_write")
        assert template is not None
        # Top-level YAML has a 'plan' key containing the steps
        assert "plan" in template
        assert "steps" in template["plan"]

    def test_load_nonexistent_template_returns_none(self):
        from services.pipeline_engine import load_pipeline_template

        template = load_pipeline_template("does_not_exist_xyz")
        assert template is None

    def test_variable_substitution(self):
        from services.pipeline_engine import substitute_variables

        plan = {
            "pipeline_name": "Research and Write: {{topic}}",
            "description": "Research {{topic}} for {{audience}}",
            "steps": [
                {"id": "step_1", "role": "researcher", "description": "Research {{topic}}"}
            ],
        }
        result = substitute_variables(plan, {"topic": "quantum computing", "audience": "engineers"})

        assert result["pipeline_name"] == "Research and Write: quantum computing"
        assert result["description"] == "Research quantum computing for engineers"
        assert result["steps"][0]["description"] == "Research quantum computing"

    def test_variable_substitution_missing_key_leaves_placeholder(self):
        from services.pipeline_engine import substitute_variables

        plan = {"pipeline_name": "{{topic}}"}
        result = substitute_variables(plan, {})
        # Unmatched placeholder stays as-is
        assert "{{topic}}" in result["pipeline_name"]


# ═══════════════════════════════════════════════════════════════════════════════
# 6.6 — Feedback Loop
# ═══════════════════════════════════════════════════════════════════════════════


class TestFeedbackLoop:
    """Validate feedback task execution and iteration cap."""

    @pytest.mark.asyncio
    async def test_feedback_updates_primary_task_result(self):
        """After feedback iteration, primary task result is updated to the revised text."""
        from services.pipeline_engine import _execute_task_with_feedback

        primary_id = uuid.uuid4()
        primary = MagicMock()
        primary.id = primary_id
        primary.pipeline_id = uuid.uuid4()
        primary.role = "researcher"
        primary.status = "completed"
        primary.result = "Original result"
        primary.depends_on = []
        primary.is_feedback = False

        fb_task = MagicMock()
        fb_task.id = uuid.uuid4()
        fb_task.pipeline_id = primary.pipeline_id
        fb_task.role = "reviewer"
        fb_task.status = "pending"
        fb_task.result = None
        fb_task.depends_on = []
        fb_task.is_feedback = True
        fb_task.feedback_for = primary_id
        fb_task.prompt = "Review and improve"
        fb_task.priority = 1
        fb_task.attempts = 0
        fb_task.max_attempts = 3
        fb_task.started_at = None
        fb_task.completed_at = None

        db = AsyncMock()

        # db.execute returns fb_task on feedback query
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [fb_task]
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        db.execute = AsyncMock(return_value=mock_result)
        db.refresh = AsyncMock()
        db.commit = AsyncMock()

        with patch(
            "services.pipeline_engine._execute_task",
            AsyncMock(side_effect=["Original result", "Revised result"]),
        ):
            await _execute_task_with_feedback(primary, db)

        # Primary task result should have been updated to revised version
        assert primary.result == "Revised result"

    @pytest.mark.asyncio
    async def test_feedback_capped_at_max_iterations(self):
        """At most _MAX_FEEDBACK_ITERATIONS feedback tasks are executed."""
        from services.pipeline_engine import _execute_task_with_feedback, _MAX_FEEDBACK_ITERATIONS

        primary_id = uuid.uuid4()
        primary = MagicMock()
        primary.id = primary_id
        primary.pipeline_id = uuid.uuid4()
        primary.role = "researcher"
        primary.status = "completed"
        primary.result = "Result"
        primary.depends_on = []
        primary.is_feedback = False

        # Create more feedback tasks than the cap
        feedback_tasks = []
        for i in range(_MAX_FEEDBACK_ITERATIONS + 2):
            fb = MagicMock()
            fb.id = uuid.uuid4()
            fb.pipeline_id = primary.pipeline_id
            fb.role = "reviewer"
            fb.status = "pending"
            fb.result = None
            fb.depends_on = []
            fb.is_feedback = True
            fb.feedback_for = primary_id
            fb.prompt = f"Revision {i}"
            fb.priority = i
            fb.attempts = 0
            fb.max_attempts = 3
            fb.started_at = None
            fb.completed_at = None
            feedback_tasks.append(fb)

        db = AsyncMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = feedback_tasks
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        db.execute = AsyncMock(return_value=mock_result)
        db.refresh = AsyncMock()
        db.commit = AsyncMock()

        executed_calls: list[str] = []

        async def mock_execute(task, db):
            executed_calls.append(str(task.id))
            return f"Result for {task.id}"

        with patch("services.pipeline_engine._execute_task", side_effect=mock_execute):
            await _execute_task_with_feedback(primary, db)

        # Primary + at most _MAX_FEEDBACK_ITERATIONS feedback tasks
        assert len(executed_calls) <= 1 + _MAX_FEEDBACK_ITERATIONS
