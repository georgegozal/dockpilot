"""The Docker module.

``Docker`` is the deepened interface: it returns structured summaries and
raises only ``RuntimeUnavailable``, ``NotFound`` and ``ActionFailed``.

``DockerClient`` is the old pass-through wrapper, kept importable while the
remaining callers migrate.
"""

from src.docker_client._legacy import DockerClient
from src.docker_client.client import Docker
from src.docker_client.errors import ActionFailed, DockerError, NotFound, RuntimeUnavailable
from src.docker_client.formatters import format_ports, short_image
from src.docker_client.summaries import ContainerSummary, PortMapping

__all__ = [
    "ActionFailed",
    "ContainerSummary",
    "Docker",
    "DockerClient",
    "DockerError",
    "NotFound",
    "PortMapping",
    "RuntimeUnavailable",
    "format_ports",
    "short_image",
]
