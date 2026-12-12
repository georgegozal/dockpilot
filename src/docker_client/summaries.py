"""Structured summaries the Docker module returns to its callers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PortMapping:
    """One exposed container port, published on the host or not."""

    container_port: int
    protocol: str
    host_ip: str | None = None
    host_port: int | None = None


@dataclass(frozen=True)
class ContainerSummary:
    id: str
    short_id: str
    name: str
    image: str
    """Full image tag, e.g. ``ghcr.io/org/app:1.0``, or a fallback when the
    image can't be resolved."""
    state: str
    """Docker's machine-readable state: ``running``, ``exited``, ``paused``…"""
    status: str
    """Docker's human-readable status, e.g. ``Up 2 seconds``."""
    ports: tuple[PortMapping, ...] = ()
    compose_project: str | None = None
    service: str | None = None

    @property
    def running(self) -> bool:
        return self.state == "running"


@dataclass(frozen=True)
class PruneResult:
    """What a prune removed: the deleted resources' IDs and bytes reclaimed."""

    deleted: tuple[str, ...]
    space_reclaimed: int
