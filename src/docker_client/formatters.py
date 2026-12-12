"""Display formatters shared by both front ends."""

from __future__ import annotations

from collections.abc import Iterable

from src.docker_client.summaries import PortMapping

MAX_PORTS_SHOWN = 3


def format_ports(ports: Iterable[PortMapping]) -> str:
    """E.g. ``0.0.0.0:8080->80/tcp  443/tcp``, capped at three entries plus ``…``."""
    parts = [_format_port(p) for p in ports]
    shown = "  ".join(parts[:MAX_PORTS_SHOWN])
    return shown + ("…" if len(parts) > MAX_PORTS_SHOWN else "")


def _format_port(p: PortMapping) -> str:
    container_side = f"{p.container_port}/{p.protocol}"
    if p.host_port is None:
        return container_side
    if not p.host_ip:
        return f"{p.host_port}->{container_side}"
    host_ip = f"[{p.host_ip}]" if ":" in p.host_ip else p.host_ip
    return f"{host_ip}:{p.host_port}->{container_side}"


def short_image(tag: str) -> str:
    """Compact image display for the GUI: ``ghcr.io/org/app:1.0`` → ``app:1.0``.

    The CLI shows the full tag (``ContainerSummary.image``) instead.
    """
    return tag.rsplit("/", 1)[-1]


def format_size(size_bytes: float) -> str:
    """Compact size, e.g. ``512B``, ``2.0KB``, ``12.3MB``: both front ends."""
    n = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{int(n)}B" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}PB"


def full_reference(reference: str) -> str:
    """An image reference in full: ``redis`` → ``redis:latest``. A tag or
    digest is kept, and a colon before the last ``/`` is a registry port."""
    reference = reference.strip()
    if "@" in reference or ":" in reference.rsplit("/", 1)[-1]:
        return reference
    return f"{reference}:latest"
