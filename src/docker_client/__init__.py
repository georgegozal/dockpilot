"""The Docker module.

``Docker`` is the deepened interface: it returns structured summaries and
raises only ``RuntimeUnavailable``, ``NotFound`` and ``ActionFailed``.

``DockerClient`` is the old pass-through wrapper, kept importable while the
remaining callers migrate.
"""

from src.docker_client._legacy import DockerClient
from src.docker_client.client import Docker
from src.docker_client.errors import (
    ActionFailed,
    AmbiguousReference,
    DockerError,
    NotFound,
    RuntimeUnavailable,
)
from src.docker_client.formatters import (
    format_ports,
    format_prune,
    format_pull_progress,
    format_size,
    full_reference,
    short_image,
    split_tag,
)
from src.docker_client.streams import LogStream
from src.docker_client.summaries import (
    ComposeGrouping,
    ComposeProject,
    ContainerSummary,
    ImageSummary,
    NetworkSummary,
    PortMapping,
    PruneResult,
    PullProgress,
    Service,
    StatsSnapshot,
    VolumeSummary,
)

__all__ = [
    "ActionFailed",
    "AmbiguousReference",
    "ComposeGrouping",
    "ComposeProject",
    "ContainerSummary",
    "Docker",
    "DockerClient",
    "DockerError",
    "ImageSummary",
    "LogStream",
    "NetworkSummary",
    "NotFound",
    "PortMapping",
    "PruneResult",
    "PullProgress",
    "RuntimeUnavailable",
    "Service",
    "StatsSnapshot",
    "VolumeSummary",
    "format_ports",
    "format_prune",
    "format_pull_progress",
    "format_size",
    "full_reference",
    "short_image",
    "split_tag",
]
