"""Display formatters shared by both front ends."""

from __future__ import annotations

from collections.abc import Iterable

from src.docker_client.summaries import PortMapping, PruneResult, PullProgress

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


def split_tag(tag: str) -> tuple[str, str]:
    """A tag's repository and tag: ``nginx:1.27`` → ``("nginx", "1.27")``.
    A colon before the last ``/`` is a registry port; no tag gives ``""``."""
    repository, colon, name = tag.rpartition(":")
    if not colon or "/" in name:
        return tag, ""
    return repository, name


def format_size(size_bytes: float) -> str:
    """Compact size, e.g. ``512B``, ``2.0KB``, ``12.3MB``: both front ends."""
    n = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{int(n)}B" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}PB"


def format_prune(kind: str, result: PruneResult) -> str:
    """What a prune of ``kind`` (``images``, ``volumes``…) removed, e.g.
    ``Pruned 2 images (12.3MB reclaimed).``: both front ends."""
    return (f"Pruned {len(result.deleted)} {kind} "
            f"({format_size(result.space_reclaimed)} reclaimed).")


def full_reference(reference: str) -> str:
    """An image reference in full: ``redis`` → ``redis:latest``. A tag or
    digest is kept, and a colon before the last ``/`` is a registry port."""
    reference = reference.strip()
    if "@" in reference or ":" in reference.rsplit("/", 1)[-1]:
        return reference
    return f"{reference}:latest"


def format_pull_progress(event: PullProgress) -> str:
    """The pull dialog's line for one step, e.g.
    ``[4f55086f7dd0] Downloading  1.5/12.0 MB``."""
    progress = ""
    if event.total:
        mb = 1024 * 1024
        progress = f"  {(event.current or 0) / mb:.1f}/{event.total / mb:.1f} MB"
    text = f"{event.status}{progress}"
    return f"[{event.layer}] {text}" if event.layer else text
