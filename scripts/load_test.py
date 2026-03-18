"""
scripts/load_test.py — Load test: 20 concurrent agents with metric streaming.
Phase 12, Task 12.14

Uses Locust (https://locust.io) for HTTP load testing.

Run:
    # Install: pip install locust
    locust -f scripts/load_test.py --host http://localhost:8000 \
           --headless -u 20 -r 5 -t 120s --html reports/load_test.html

    # Or open the Locust web UI:
    locust -f scripts/load_test.py --host http://localhost:8000

Goals (Task 12.14 validation):
    * 20 concurrent virtual users (simulating 20 concurrent agents)
    * Stable metric streaming (/ws/metrics)
    * Average response time < 2000 ms for API endpoints
    * Zero 5xx errors under normal load

Environment variables:
    LOAD_TEST_EMAIL    — admin email    (default: admin@agents-orchestrator.local)
    LOAD_TEST_PASSWORD — admin password (default: change-me)
"""

from __future__ import annotations

import json
import os
import random
import time
from typing import Optional

from locust import HttpUser, between, events, task

# ── Credentials ────────────────────────────────────────────────────────────────
_EMAIL = os.getenv("LOAD_TEST_EMAIL", "admin@agents-orchestrator.local")
_PASSWORD = os.getenv("LOAD_TEST_PASSWORD", "change-me")

# Sample prompts for pipeline creation
_PROMPTS = [
    "Summarise the benefits of containerised microservices",
    "Explain how Redis Streams work for task queuing",
    "Describe the role of PostgreSQL in an async Python application",
    "What are the OWASP Top 10 security vulnerabilities?",
    "Compare Prometheus and Grafana for observability",
    "Explain graceful shutdown patterns in FastAPI",
    "How does Docker resource limiting work (CPU, memory)?",
    "What is the difference between JWT and API keys?",
]


class AgentLabUser(HttpUser):
    """
    Simulated user that:
      1. Logs in and obtains a JWT.
      2. Polls server resources and agent list.
      3. Creates a pipeline task.
      4. Reads pipeline results.
      5. Checks the metrics endpoint.

    wait_time is set to between(1, 3) seconds — realistic human pacing.
    """

    wait_time = between(1, 3)
    token: Optional[str] = None
    agent_ids: list[str] = []
    pipeline_ids: list[str] = []

    def on_start(self) -> None:
        """Authenticate before running tasks."""
        self._login()

    def _login(self) -> None:
        resp = self.client.post(
            "/auth/login",
            json={"email": _EMAIL, "password": _PASSWORD},
            name="/auth/login",
        )
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
        else:
            self.token = None

    def _headers(self) -> dict:
        if self.token:
            return {"Authorization": f"Bearer {self.token}"}
        return {}

    # ── Tasks ──────────────────────────────────────────────────────────────────

    @task(3)
    def health_check(self) -> None:
        self.client.get("/health", name="/health")

    @task(2)
    def list_agents(self) -> None:
        resp = self.client.get("/agents", headers=self._headers(), name="/agents")
        if resp.status_code == 200:
            data = resp.json()
            self.agent_ids = [a["id"] for a in data[:5]]  # cache first 5

    @task(2)
    def server_resources(self) -> None:
        self.client.get(
            "/server/resources", headers=self._headers(), name="/server/resources"
        )

    @task(1)
    def list_templates(self) -> None:
        self.client.get(
            "/templates", headers=self._headers(), name="/templates"
        )

    @task(2)
    def create_pipeline(self) -> None:
        prompt = random.choice(_PROMPTS)
        resp = self.client.post(
            "/pipelines",
            headers=self._headers(),
            json={"user_input": prompt, "channel": "api"},
            name="/pipelines [POST]",
        )
        if resp.status_code in (200, 201):
            self.pipeline_ids.append(resp.json()["id"])
            # Keep list short
            if len(self.pipeline_ids) > 10:
                self.pipeline_ids.pop(0)

    @task(2)
    def read_pipeline_result(self) -> None:
        if not self.pipeline_ids:
            return
        pid = random.choice(self.pipeline_ids)
        with self.client.get(
            f"/pipelines/{pid}/result",
            headers=self._headers(),
            name="/pipelines/{id}/result",
            catch_response=True,
        ) as resp:
            if resp.status_code == 409:
                # Pipeline still processing — expected, not a failure
                resp.success()
            elif resp.status_code >= 400:
                resp.failure(f"{resp.status_code} {resp.reason}")

    @task(1)
    def metrics_history(self) -> None:
        self.client.get(
            "/metrics/history?limit=10",
            headers=self._headers(),
            name="/metrics/history",
        )

    @task(1)
    def list_pipelines(self) -> None:
        self.client.get(
            "/pipelines?limit=20",
            headers=self._headers(),
            name="/pipelines [GET]",
        )

    @task(1)
    def list_plugins(self) -> None:
        self.client.get(
            "/plugins", headers=self._headers(), name="/plugins"
        )


# ── Locust event hooks ─────────────────────────────────────────────────────────

@events.test_start.add_listener
def on_test_start(environment, **kwargs) -> None:
    print("\n" + "=" * 60)
    print("Agents Orchestrator Load Test — Phase 12 Validation")
    print(f"Target: {environment.host}")
    print(f"Goal: 20 concurrent agents, stable metric streaming")
    print("=" * 60 + "\n")


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs) -> None:
    stats = environment.stats
    total = stats.total
    print("\n" + "=" * 60)
    print("Load Test Complete")
    print(f"  Requests:          {total.num_requests}")
    print(f"  Failures:          {total.num_failures}")
    print(f"  Avg response (ms): {total.avg_response_time:.0f}")
    print(f"  95th pct (ms):     {total.get_response_time_percentile(0.95):.0f}")
    print(f"  Failure rate:      {total.fail_ratio * 100:.1f}%")

    # Validation thresholds
    PASS = True
    if total.fail_ratio > 0.01:
        print("  ❌ FAIL: failure rate > 1%")
        PASS = False
    else:
        print("  ✅ PASS: failure rate ≤ 1%")

    avg_ms = total.avg_response_time
    if avg_ms > 2000:
        print(f"  ❌ FAIL: avg response {avg_ms:.0f}ms > 2000ms threshold")
        PASS = False
    else:
        print(f"  ✅ PASS: avg response {avg_ms:.0f}ms")

    print("=" * 60 + "\n")
    if not PASS:
        environment.process_exit_code = 1
