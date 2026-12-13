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
class Service:
    """One Service of a Compose project and the containers running it."""

    name: str
    containers: tuple[ContainerSummary, ...]


@dataclass(frozen=True)
class ComposeProject:
    """A Compose project and its Services."""

    name: str
    services: tuple[Service, ...]

    @property
    def containers(self) -> tuple[ContainerSummary, ...]:
        """Every container of every Service."""
        return tuple(c for s in self.services for c in s.containers)

    @property
    def running_count(self) -> int:
        """How many of its containers are running."""
        return sum(1 for c in self.containers if c.running)


@dataclass(frozen=True)
class ComposeGrouping:
    """Every container, grouped into Compose projects or left Standalone."""

    projects: tuple[ComposeProject, ...]
    standalone: tuple[ContainerSummary, ...]
    """Standalone containers: those in no Compose project."""

    @property
    def containers(self) -> tuple[ContainerSummary, ...]:
        """Every container, in a Compose project or Standalone."""
        return tuple(c for p in self.projects for c in p.containers) + self.standalone

    def project(self, name: str) -> ComposeProject | None:
        """The Compose project called ``name``, or ``None``."""
        return next((p for p in self.projects if p.name == name), None)


@dataclass(frozen=True)
class PruneResult:
    """What a prune removed: the deleted resources' IDs and bytes reclaimed."""

    deleted: tuple[str, ...]
    space_reclaimed: int


@dataclass(frozen=True)
class ImageSummary:
    id: str
    short_id: str
    tags: tuple[str, ...]
    """Every real tag, e.g. ``nginx:1.27-alpine``; empty for an untagged image."""
    size: int
    """Bytes."""
    created: int
    """Unix timestamp."""


@dataclass(frozen=True)
class VolumeSummary:
    name: str
    driver: str
    mountpoint: str
    created: str
    """Docker's ``CreatedAt`` timestamp, e.g. ``2026-12-12T11:31:03+01:00``."""


@dataclass(frozen=True)
class NetworkSummary:
    id: str
    short_id: str
    name: str
    driver: str
    scope: str
    subnet: str
    """The first IPAM subnet, or empty."""
    gateway: str
    """The first IPAM gateway, or empty."""
    containers: int
    """How many containers Docker reports attached."""


@dataclass(frozen=True)
class StatsSnapshot:
    """One reading of a container's resource use."""

    cpu_percent: float
    """Share of the host's CPU time since the previous reading, where one
    fully busy CPU is 100% (so up to 100% × the CPU count)."""
    memory_used: int
    """Bytes. Page cache is left out where Docker reports it as ``cache``
    (cgroup v1); cgroup v2 counts it, as DockPilot always has."""
    memory_limit: int
    """Bytes: the container's limit, or the host's memory when it has none;
    0 when Docker reports no figure (a stopped container)."""
    memory_percent: float
    net_rx: int
    """Bytes received, summed over every interface."""
    net_tx: int
    block_read: int
    """Bytes read from block devices."""
    block_write: int


@dataclass(frozen=True)
class PullProgress:
    """One step of an image pull, as Docker reports it."""

    status: str
    """E.g. ``Downloading``, ``Pull complete``, ``Status: Downloaded newer image for …``."""
    layer: str | None = None
    """The layer (or tag) the step is about; ``None`` for the pull as a whole."""
    current: int | None = None
    """Bytes done so far, when the step reports progress."""
    total: int | None = None
    """Bytes in all, when the step reports progress."""
