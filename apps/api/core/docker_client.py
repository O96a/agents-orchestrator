"""
core/docker_client.py — Singleton wrapping docker.DockerClient, test container lifecycle.
Task 1.7
"""

import docker
from docker import DockerClient as _DockerClient
from docker.errors import DockerException

from core.config import settings

_client: _DockerClient | None = None


def get_docker() -> _DockerClient:
    """Return the singleton Docker client, creating it if needed."""
    global _client
    if _client is None:
        _client = docker.DockerClient(base_url=f"unix://{settings.docker_socket}")
    return _client


def close_docker() -> None:
    """Close the Docker client on shutdown."""
    global _client
    if _client is not None:
        _client.close()
        _client = None


def ping() -> bool:
    """Return True if Docker daemon is reachable."""
    try:
        return get_docker().ping()
    except DockerException:
        return False


def list_containers(all: bool = False) -> list:
    """List containers. Pass all=True to include stopped containers."""
    return get_docker().containers.list(all=all)
