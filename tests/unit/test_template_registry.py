"""
tests/unit/test_template_registry.py — Verify the two spawnable templates
(openclaw, claude-code) are correctly defined in the YAML registry.
"""

import pytest


class TestSpawnableTemplates:
    """Exactly two spawnable templates: openclaw and claude-code."""

    def _registry(self):
        from services import template_registry
        template_registry.refresh_cache()
        return template_registry

    def test_openclaw_present(self):
        registry = self._registry()
        t = registry.get_by_name("openclaw")
        assert t is not None

    def test_claude_code_present(self):
        registry = self._registry()
        t = registry.get_by_name("claude-code")
        assert t is not None

    def test_openclaw_default_mode_isolated(self):
        registry = self._registry()
        t = registry.get_by_name("openclaw")
        assert t.spec.network.defaultMode == "isolated"

    def test_claude_code_default_mode_collaborative(self):
        registry = self._registry()
        t = registry.get_by_name("claude-code")
        assert t.spec.network.defaultMode == "collaborative"

    def test_openclaw_memory_at_least_1gi(self):
        from services.agent_manager import _memory_bytes
        registry = self._registry()
        t = registry.get_by_name("openclaw")
        mem = _memory_bytes(t.spec.resources.memory)
        assert mem >= 1 * 1024 ** 3, f"openclaw memory too small: {t.spec.resources.memory}"

    def test_claude_code_memory_at_least_2gi(self):
        from services.agent_manager import _memory_bytes
        registry = self._registry()
        t = registry.get_by_name("claude-code")
        mem = _memory_bytes(t.spec.resources.memory)
        assert mem >= 2 * 1024 ** 3, f"claude-code memory too small: {t.spec.resources.memory}"

    def test_openclaw_cpu_at_least_half(self):
        from services.agent_manager import _nano_cpus
        registry = self._registry()
        t = registry.get_by_name("openclaw")
        cpu = _nano_cpus(t.spec.resources.cpu)
        assert cpu >= 500_000_000, f"openclaw cpu too low: {t.spec.resources.cpu}"

    def test_claude_code_cpu_at_least_one(self):
        from services.agent_manager import _nano_cpus
        registry = self._registry()
        t = registry.get_by_name("claude-code")
        cpu = _nano_cpus(t.spec.resources.cpu)
        assert cpu >= 1_000_000_000, f"claude-code cpu too low: {t.spec.resources.cpu}"

    def test_both_templates_have_image(self):
        registry = self._registry()
        for name in ("openclaw", "claude-code"):
            t = registry.get_by_name(name)
            image = t.spec.container.image if hasattr(t.spec, "container") else getattr(t.spec, "image", None)
            assert image, f"{name} missing image in spec"

    def test_spawn_schema_accepts_openclaw(self):
        from schemas.agent import AgentSpawn
        s = AgentSpawn(name="oc-test", template="openclaw")
        assert s.template == "openclaw"

    def test_spawn_schema_accepts_claude_code(self):
        from schemas.agent import AgentSpawn
        s = AgentSpawn(name="cc-test", template="claude-code")
        assert s.template == "claude-code"

    def test_spawn_schema_rejects_other_templates(self):
        from pydantic import ValidationError
        from schemas.agent import AgentSpawn
        for bad in ("generic", "researcher", "writer", "analyst", "nanoclaw", "codex"):
            with pytest.raises(ValidationError, match="template"):
                AgentSpawn(name="x-test", template=bad)
