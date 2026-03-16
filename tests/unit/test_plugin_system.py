"""
tests/unit/test_plugin_system.py — Unit tests for Phase 11: Plugin System.
Phase 11, Task 11.10

Covers:
  * BasePlugin interface enforcement
  * Built-in plugin loading and execution (http_request, json_transform,
    file_ops, shell_exec)
  * Plugin security: URL allowlist, operation allowlist
  * Plugin bridge: tag parsing, result injection, invalid JSON handling
  * Plugin manager: discovery, toggle, get_all
  * Hot-reload: file change detection triggers reload
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import textwrap
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ── BasePlugin ────────────────────────────────────────────────────────────────


class TestBasePlugin:
    def test_cannot_instantiate_abstract(self):
        """BasePlugin cannot be instantiated directly (abstract methods)."""
        from plugins.base import BasePlugin

        with pytest.raises(TypeError):
            BasePlugin()  # type: ignore[abstract]

    def test_concrete_subclass_works(self):
        from plugins.base import BasePlugin

        class MyPlugin(BasePlugin):
            name = "my_plugin"
            description = "test"

            async def execute(self, params):
                return {"ok": True}

            def get_schema(self):
                return {}

        p = MyPlugin()
        assert p.name == "my_plugin"
        meta = p.meta()
        assert meta["name"] == "my_plugin"
        assert "schema" in meta

    @pytest.mark.asyncio
    async def test_lifecycle_hooks_default_noop(self):
        from plugins.base import BasePlugin

        class MinPlugin(BasePlugin):
            name = "min"

            async def execute(self, params):
                return {}

            def get_schema(self):
                return {}

        p = MinPlugin()
        # Should not raise
        await p.setup()
        await p.teardown()


# ── json_transform plugin ─────────────────────────────────────────────────────


class TestJsonTransformPlugin:
    @pytest.fixture
    def plugin(self):
        from plugins.json_transform import JsonTransformPlugin
        return JsonTransformPlugin()

    @pytest.mark.asyncio
    async def test_extract(self, plugin):
        result = await plugin.execute({"operation": "extract", "data": {"a": {"b": 42}}, "path": "a.b"})
        assert result["result"] == 42

    @pytest.mark.asyncio
    async def test_filter(self, plugin):
        data = [{"x": 1}, {"x": 2}, {"x": 1}]
        result = await plugin.execute({"operation": "filter", "data": data, "field": "x", "value": 1})
        assert len(result["result"]) == 2

    @pytest.mark.asyncio
    async def test_sort(self, plugin):
        data = [{"n": 3}, {"n": 1}, {"n": 2}]
        result = await plugin.execute({"operation": "sort", "data": data, "field": "n"})
        assert [x["n"] for x in result["result"]] == [1, 2, 3]

    @pytest.mark.asyncio
    async def test_sort_reverse(self, plugin):
        data = [{"n": 1}, {"n": 3}, {"n": 2}]
        result = await plugin.execute({"operation": "sort", "data": data, "field": "n", "reverse": True})
        assert [x["n"] for x in result["result"]] == [3, 2, 1]

    @pytest.mark.asyncio
    async def test_merge(self, plugin):
        result = await plugin.execute({
            "operation": "merge",
            "data": {"a": 1},
            "extra": {"b": 2},
        })
        assert result["result"] == {"a": 1, "b": 2}

    @pytest.mark.asyncio
    async def test_stringify(self, plugin):
        result = await plugin.execute({"operation": "stringify", "data": {"x": 1}})
        assert json.loads(result["result"]) == {"x": 1}

    @pytest.mark.asyncio
    async def test_parse(self, plugin):
        result = await plugin.execute({"operation": "parse", "data": '{"y": 2}'})
        assert result["result"] == {"y": 2}

    @pytest.mark.asyncio
    async def test_unknown_operation_raises(self, plugin):
        from plugins.base import PluginError
        with pytest.raises(PluginError, match="unknown operation"):
            await plugin.execute({"operation": "nonexistent", "data": {}})

    def test_schema_valid(self, plugin):
        schema = plugin.get_schema()
        assert schema["type"] == "object"
        assert "operation" in schema["properties"]


# ── file_ops plugin ───────────────────────────────────────────────────────────


class TestFileOpsPlugin:
    @pytest.fixture
    def plugin_in_tmpdir(self, tmp_path):
        from plugins.file_ops import FileOpsPlugin
        p = FileOpsPlugin()
        return p, tmp_path

    @pytest.mark.asyncio
    async def test_write_and_read(self, plugin_in_tmpdir, tmp_path):
        plugin, base = plugin_in_tmpdir
        with patch("plugins.file_ops._get_base", return_value=base):
            await plugin.execute({"operation": "write", "path": "hello.txt", "content": "world"})
            result = await plugin.execute({"operation": "read", "path": "hello.txt"})
        assert result["content"] == "world"

    @pytest.mark.asyncio
    async def test_append(self, plugin_in_tmpdir, tmp_path):
        plugin, base = plugin_in_tmpdir
        with patch("plugins.file_ops._get_base", return_value=base):
            await plugin.execute({"operation": "write", "path": "f.txt", "content": "line1\n"})
            await plugin.execute({"operation": "append", "path": "f.txt", "content": "line2\n"})
            result = await plugin.execute({"operation": "read", "path": "f.txt"})
        assert "line1" in result["content"] and "line2" in result["content"]

    @pytest.mark.asyncio
    async def test_delete(self, plugin_in_tmpdir, tmp_path):
        plugin, base = plugin_in_tmpdir
        with patch("plugins.file_ops._get_base", return_value=base):
            await plugin.execute({"operation": "write", "path": "del.txt", "content": "bye"})
            result = await plugin.execute({"operation": "delete", "path": "del.txt"})
        assert result["deleted"] is True

    @pytest.mark.asyncio
    async def test_exists(self, plugin_in_tmpdir, tmp_path):
        plugin, base = plugin_in_tmpdir
        with patch("plugins.file_ops._get_base", return_value=base):
            r1 = await plugin.execute({"operation": "exists", "path": "nope.txt"})
            assert r1["exists"] is False
            await plugin.execute({"operation": "write", "path": "yep.txt", "content": "hi"})
            r2 = await plugin.execute({"operation": "exists", "path": "yep.txt"})
        assert r2["exists"] is True

    @pytest.mark.asyncio
    async def test_list(self, plugin_in_tmpdir, tmp_path):
        plugin, base = plugin_in_tmpdir
        (base / "a.txt").write_text("a")
        (base / "b.txt").write_text("b")
        with patch("plugins.file_ops._get_base", return_value=base):
            result = await plugin.execute({"operation": "list", "path": "."})
        names = [e["name"] for e in result["entries"]]
        assert "a.txt" in names and "b.txt" in names

    @pytest.mark.asyncio
    async def test_path_traversal_blocked(self, plugin_in_tmpdir, tmp_path):
        from plugins.base import PluginError
        plugin, base = plugin_in_tmpdir
        with patch("plugins.file_ops._get_base", return_value=base):
            with pytest.raises(PluginError, match="escapes"):
                await plugin.execute({"operation": "read", "path": "../../etc/passwd"})


# ── http_request security ─────────────────────────────────────────────────────


class TestHttpRequestSecurity:
    @pytest.fixture
    def plugin(self):
        from plugins.http_request import HttpRequestPlugin
        p = HttpRequestPlugin()
        p._allowlist = []
        return p

    @pytest.mark.asyncio
    async def test_empty_allowlist_blocks_all(self, plugin):
        from plugins.base import PluginError
        with pytest.raises(PluginError, match="allowlist is empty"):
            await plugin.execute({"url": "https://example.com"})

    @pytest.mark.asyncio
    async def test_disallowed_host_blocked(self, plugin):
        from plugins.base import PluginError
        plugin._allowlist = ["allowed.com"]
        with pytest.raises(PluginError, match="not in the URL allowlist"):
            await plugin.execute({"url": "https://evil.com/data"})

    @pytest.mark.asyncio
    async def test_allowed_host_passes_to_httpx(self, plugin):
        plugin._allowlist = ["api.example.com"]
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {"content-type": "application/json"}
        mock_response.json.return_value = {"data": "ok"}

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.request = AsyncMock(return_value=mock_response)

        with patch("plugins.http_request.httpx.AsyncClient", return_value=mock_client):
            result = await plugin.execute({"url": "https://api.example.com/v1"})
        assert result["status_code"] == 200


# ── shell_exec security ───────────────────────────────────────────────────────


class TestShellExecSecurity:
    @pytest.fixture
    def plugin(self):
        from plugins.shell_exec import ShellExecPlugin
        p = ShellExecPlugin()
        p._allowlist = frozenset()
        return p

    @pytest.mark.asyncio
    async def test_empty_allowlist_blocks_all(self, plugin):
        from plugins.base import PluginError
        with pytest.raises(PluginError, match="allowlist is empty"):
            await plugin.execute({"command": "echo hello"})

    @pytest.mark.asyncio
    async def test_disallowed_command_blocked(self, plugin):
        from plugins.base import PluginError
        plugin._allowlist = frozenset(["echo"])
        with pytest.raises(PluginError, match="not in the operation allowlist"):
            await plugin.execute({"command": "rm -rf /"})

    @pytest.mark.asyncio
    async def test_allowed_command_runs(self, plugin):
        plugin._allowlist = frozenset(["echo"])
        result = await plugin.execute({"command": "echo hello"})
        assert result["returncode"] == 0
        assert "hello" in result["stdout"]


# ── Plugin bridge ─────────────────────────────────────────────────────────────


class TestPluginBridge:
    def test_extract_plugin_calls(self):
        from services.plugin_bridge import extract_plugin_calls
        text = '''
Here is the answer.
<plugin_call name="json_transform">
{"operation":"extract","data":{"a":1},"path":"a"}
</plugin_call>
More text.
'''
        calls = extract_plugin_calls(text)
        assert len(calls) == 1
        assert calls[0]["name"] == "json_transform"

    def test_extract_multiple_calls(self):
        from services.plugin_bridge import extract_plugin_calls
        text = (
            '<plugin_call name="a">{"x":1}</plugin_call> '
            '<plugin_call name="b">{"y":2}</plugin_call>'
        )
        calls = extract_plugin_calls(text)
        assert len(calls) == 2
        assert {c["name"] for c in calls} == {"a", "b"}

    def test_extract_no_calls(self):
        from services.plugin_bridge import extract_plugin_calls
        assert extract_plugin_calls("no tags here") == []

    @pytest.mark.asyncio
    async def test_process_injects_result(self):
        from services.plugin_bridge import process_agent_output

        mock_result = {"value": 42}
        with patch("services.plugin_bridge.plugin_manager.execute", AsyncMock(return_value=mock_result)):
            with patch("services.plugin_bridge._log_event", AsyncMock()):
                text = '<plugin_call name="test_plugin">{"x":1}</plugin_call>'
                processed, records = await process_agent_output(text)

        assert "<plugin_result" in processed
        assert "42" in processed
        assert records[0]["result"] == mock_result

    @pytest.mark.asyncio
    async def test_process_handles_invalid_json(self):
        from services.plugin_bridge import process_agent_output

        with patch("services.plugin_bridge._log_event", AsyncMock()):
            text = '<plugin_call name="p">INVALID JSON{{{</plugin_call>'
            processed, records = await process_agent_output(text)

        assert "error" in processed
        assert records[0]["error"] is not None

    @pytest.mark.asyncio
    async def test_process_handles_plugin_error(self):
        from plugins.base import PluginError
        from services.plugin_bridge import process_agent_output

        with patch(
            "services.plugin_bridge.plugin_manager.execute",
            AsyncMock(side_effect=PluginError("blocked")),
        ):
            with patch("services.plugin_bridge._log_event", AsyncMock()):
                text = '<plugin_call name="p">{"x":1}</plugin_call>'
                processed, records = await process_agent_output(text)

        assert "blocked" in processed
        assert records[0]["error"] == "blocked"


# ── Plugin manager ────────────────────────────────────────────────────────────


class TestPluginManager:
    def _reset(self):
        from services import plugin_manager
        plugin_manager._registry.clear()
        plugin_manager._enabled.clear()

    def test_get_all_empty_initially(self):
        self._reset()
        from services import plugin_manager
        assert plugin_manager.get_all() == []

    def test_get_by_name_not_found(self):
        self._reset()
        from services import plugin_manager
        assert plugin_manager.get_by_name("missing") is None

    def test_is_enabled_false_for_unknown(self):
        self._reset()
        from services import plugin_manager
        assert plugin_manager.is_enabled("missing") is False

    @pytest.mark.asyncio
    async def test_set_enabled_not_found_returns_false(self):
        self._reset()
        from services import plugin_manager
        result = await plugin_manager.set_enabled("ghost", True)
        assert result is False

    @pytest.mark.asyncio
    async def test_discover_loads_builtin_plugins(self, tmp_path):
        """discover_and_load reads actual plugin files from the plugins/ dir."""
        from services import plugin_manager

        # Patch DB to avoid needing a live database
        with (
            patch("services.plugin_manager.AsyncSessionLocal") as mock_session_cls,
            patch("services.plugin_manager._upsert_plugin_db", AsyncMock()),
        ):
            ctx = AsyncMock()
            ctx.__aenter__ = AsyncMock(return_value=ctx)
            ctx.__aexit__ = AsyncMock(return_value=False)
            result_mock = MagicMock()
            result_mock.scalars.return_value = iter([])
            ctx.execute = AsyncMock(return_value=result_mock)
            mock_session_cls.return_value = ctx

            await plugin_manager.discover_and_load()

        loaded = plugin_manager.get_all()
        names = {p["name"] for p in loaded}
        expected = {"http_request", "json_transform", "send_email", "file_ops", "shell_exec"}
        assert expected.issubset(names), f"Missing plugins: {expected - names}"

    @pytest.mark.asyncio
    async def test_execute_disabled_raises(self):
        from plugins.base import BasePlugin, PluginError
        from services import plugin_manager

        class DummyPlugin(BasePlugin):
            name = "dummy_disabled"

            async def execute(self, params):
                return {"ok": True}

            def get_schema(self):
                return {}

        plugin_manager._registry["dummy_disabled"] = DummyPlugin()
        plugin_manager._enabled["dummy_disabled"] = False

        with pytest.raises(PluginError, match="disabled"):
            await plugin_manager.execute("dummy_disabled", {})

        # Cleanup
        del plugin_manager._registry["dummy_disabled"]
        del plugin_manager._enabled["dummy_disabled"]


# ── Hot reload ────────────────────────────────────────────────────────────────


class TestHotReload:
    @pytest.mark.asyncio
    async def test_watcher_detects_change(self, tmp_path):
        """Watcher calls discover_and_load when a file mtime changes."""
        import threading
        import time
        from services import plugin_manager

        reload_called = threading.Event()

        async def mock_discover():
            reload_called.set()

        plugin_code = textwrap.dedent("""\
            from plugins.base import BasePlugin
            class P(BasePlugin):
                name = "watcher_test"
                async def execute(self, p): return {}
                def get_schema(self): return {}
            plugin = P()
        """)

        py_file = tmp_path / "watcher_test.py"
        py_file.write_text(plugin_code)

        loop = asyncio.get_event_loop()

        with patch.object(plugin_manager, "_PLUGINS_DIR", tmp_path):
            with patch.object(plugin_manager, "discover_and_load", mock_discover):
                plugin_manager._watcher_stop.clear()
                thread = threading.Thread(
                    target=plugin_manager._run_watcher,
                    args=(loop, 50),  # 50 ms poll for fast test
                    daemon=True,
                )
                thread.start()

                # Wait for initial snapshot to be taken
                await asyncio.sleep(0.3)

                # Modify file to trigger change detection
                py_file.write_text(plugin_code + "\n# changed")

                # Wait for reload to be called (threading.Event.wait is blocking)
                detected = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: reload_called.wait(timeout=3.0)
                )
                assert detected, "Watcher did not detect file change within timeout"

                plugin_manager._watcher_stop.set()
                thread.join(timeout=1)
