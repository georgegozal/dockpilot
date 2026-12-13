"""The Docker module: DockPilot's view of a Runtime's daemon.

``Docker`` receives its socket address when created. It never discovers or
starts a Runtime; that is Runtime code's job (see ``src.runtime``).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager

from src.docker_client.adapter import RawAdapter, SdkRawAdapter
from src.docker_client.errors import ActionFailed, AmbiguousReference, NotFound
from src.docker_client.formatters import full_reference
from src.docker_client.streams import LogStream, close_if_closable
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

LABEL_COMPOSE_PROJECT = "com.docker.compose.project"
LABEL_COMPOSE_SERVICE = "com.docker.compose.service"
UNKNOWN_IMAGE = "<unknown>"


class Docker:
    def __init__(self, socket_address: str | None, *, adapter: RawAdapter | None = None):
        """``socket_address`` is e.g. ``unix:///…/docker.sock``; ``None`` means
        the standard Docker environment (``DOCKER_HOST`` or the default socket).
        """
        self._raw = adapter if adapter is not None else SdkRawAdapter(socket_address)

    def engine_version(self) -> str:
        """The Docker Engine's version, e.g. ``29.10.2``; empty if Docker
        doesn't say. Raises RuntimeUnavailable when the daemon can't be reached.
        """
        raw = self._raw.version()
        for component in raw.get("Components") or ():
            if component.get("Name") == "Engine":
                return component.get("Version") or ""
        return raw.get("Version") or ""

    def containers(self, all: bool = True) -> list[ContainerSummary]:
        """Every container (or only running ones), as summaries.

        Raises RuntimeUnavailable when the daemon can't be reached.
        """
        raw_containers = self._raw.containers(all=all)
        tags_by_image_id = self._tags_by_image_id()
        return [_container_summary(c, tags_by_image_id) for c in raw_containers]

    def compose_grouping(self) -> ComposeGrouping:
        """Every container, grouped by its Compose labels into Compose
        projects and their Services, or left Standalone; each level sorted
        by name. A container in a Compose project without a Service label is
        a Service of its own, named after the container.

        Raises RuntimeUnavailable when the daemon can't be reached.
        """
        by_project: dict[str, dict[str, list[ContainerSummary]]] = {}
        standalone: list[ContainerSummary] = []
        for c in sorted(self.containers(all=True), key=lambda c: c.name):
            if c.compose_project:
                services = by_project.setdefault(c.compose_project, {})
                services.setdefault(c.service or c.name, []).append(c)
            else:
                standalone.append(c)
        return ComposeGrouping(standalone=tuple(standalone), projects=tuple(
            ComposeProject(name=name, services=tuple(
                Service(name=service, containers=tuple(containers))
                for service, containers in sorted(services.items())
            ))
            for name, services in sorted(by_project.items())
        ))

    def container(self, ref: str) -> ContainerSummary:
        """The one container ``ref`` names.

        Tries an exact ID (full or short) or name first, then a unique
        case-insensitive partial name match, then a unique ID prefix. Raises AmbiguousReference (carrying the candidates) when
        several containers match, NotFound when none does.
        """
        containers = self.containers(all=True)
        # The short ID is the one `ps` prints. Other ID prefixes come after
        # names: IDs are hex, so they'd shadow name fragments like "db".
        exact = [c for c in containers if ref in (c.id, c.short_id, c.name)]
        if exact:
            return exact[0]
        partial = [c for c in containers if ref.lower() in c.name.lower()]
        if len(partial) == 1:
            return partial[0]
        if partial:
            raise AmbiguousReference(ref, partial)
        # Last, an ID prefix, as Docker itself accepts.
        by_id_prefix = [c for c in containers if c.id.startswith(ref.lower())]
        if len(by_id_prefix) == 1:
            return by_id_prefix[0]
        if by_id_prefix:
            raise AmbiguousReference(ref, by_id_prefix)
        raise NotFound(f"no such container: {ref}")

    def inspect_container(self, container_id: str) -> dict:
        """The container's full details, as ``docker inspect`` shows them."""
        return self._raw.inspect_container(container_id)

    def start_container(self, container_id: str) -> None:
        self._raw.start(container_id)

    def stop_container(self, container_id: str, timeout: int = 10) -> None:
        self._raw.stop(container_id, timeout)

    def restart_container(self, container_id: str, timeout: int = 10) -> None:
        self._raw.restart(container_id, timeout)

    def start_containers(self, container_ids: Iterable[str]) -> None:
        """Start each container in turn. Raises one ActionFailed, naming each
        container that failed, after trying them all; RuntimeUnavailable as
        soon as the daemon can't be reached."""
        _act_on_each(self.start_container, container_ids)

    def stop_containers(self, container_ids: Iterable[str], timeout: int = 10) -> None:
        """Stop each container in turn, raising as ``start_containers`` does."""
        _act_on_each(lambda cid: self.stop_container(cid, timeout), container_ids)

    def restart_containers(self, container_ids: Iterable[str], timeout: int = 10) -> None:
        """Restart each container in turn, raising as ``start_containers`` does."""
        _act_on_each(lambda cid: self.restart_container(cid, timeout), container_ids)

    def pause_container(self, container_id: str) -> None:
        self._raw.pause(container_id)

    def unpause_container(self, container_id: str) -> None:
        self._raw.unpause(container_id)

    def remove_container(self, container_id: str, force: bool = False) -> None:
        self._raw.remove(container_id, force)

    def rename_container(self, container_id: str, new_name: str) -> None:
        self._raw.rename(container_id, new_name)

    def set_restart_policy(self, container_id: str, policy: str,
                           max_retry_count: int = 0) -> None:
        """``policy`` is one of ``no``, ``always``, ``unless-stopped``,
        ``on-failure``; Docker refuses anything else."""
        self._raw.update(container_id, {
            "RestartPolicy": {"Name": policy, "MaximumRetryCount": max_retry_count},
        })

    def set_memory_limit(self, container_id: str, limit: str) -> None:
        """Cap memory, and memory plus swap, at ``limit`` (e.g. ``512m``,
        ``1g``, or plain bytes). Raises ActionFailed for a malformed limit."""
        limit_bytes = _parse_memory_limit(limit)
        self._raw.update(container_id, {"Memory": limit_bytes, "MemorySwap": limit_bytes})

    def prune_containers(self) -> PruneResult:
        """Remove every stopped container."""
        return _prune_result(self._raw.prune_containers(), "ContainersDeleted")

    def logs(self, container_id: str, tail: int | None = None, follow: bool = False,
             timestamps: bool = True) -> LogStream:
        """The container's log as text lines: the last ``tail`` lines (every
        line for ``None``), then, with ``follow``, new lines as they come
        until the stream is closed.

        Raises NotFound for an unknown container.
        """
        return LogStream(self._raw.logs(container_id, tail, follow, timestamps))

    def stats(self, container_id: str) -> StatsSnapshot:
        """One reading of the container's CPU, memory, network and block I/O.
        A container that isn't running reads as all zeros."""
        return _stats_snapshot(self._raw.stats(container_id))

    # -- Images ---------------------------------------------------------------

    def images(self, all: bool = False) -> list[ImageSummary]:
        """Every image (``all`` adds intermediate ones), as summaries.

        Raises RuntimeUnavailable when the daemon can't be reached.
        """
        return [_image_summary(i) for i in self._raw.images(all=all)]

    def remove_image(self, ref: str, force: bool = False) -> None:
        """Remove the image ``ref`` (a tag or ID) names; ``force`` also removes
        one that containers use."""
        with _not_found_as("image", ref):
            self._raw.remove_image(ref, force)

    def inspect_image(self, ref: str) -> dict:
        """The image's full details, as ``docker image inspect`` shows them."""
        with _not_found_as("image", ref):
            return self._raw.inspect_image(ref)

    def pull_image(self, reference: str) -> str:
        """Pull ``reference`` (``redis``, ``ghcr.io/org/app:1.0``,
        ``app@sha256:…``) and return it in full, ``:latest`` implied.

        Raises ActionFailed when Docker reports the pull failing.
        """
        reference = full_reference(reference)
        for _ in self.pull(reference):
            pass
        return reference

    def pull(self, reference: str) -> Iterator[PullProgress]:
        """Pull ``reference`` (``:latest`` implied), yielding each step as
        Docker reports it. The pull happens as the steps are consumed.

        Raises ActionFailed when Docker reports the pull failing, after the
        steps before the failure.
        """
        events = self._raw.pull(full_reference(reference))
        try:
            for event in events:
                if event.get("error"):
                    raise ActionFailed(event["error"])
                detail = event.get("progressDetail") or {}
                yield PullProgress(
                    status=event.get("status") or "",
                    layer=event.get("id") or None,
                    current=detail.get("current"),
                    total=detail.get("total"),
                )
        finally:
            # Also when the caller stops early: don't hold the connection.
            close_if_closable(events)

    def prune_images(self) -> PruneResult:
        """Remove every dangling (untagged, unused) image. ``deleted`` holds
        the images' IDs, not the IDs of the layers Docker also reports."""
        # Docker's report mixes image IDs with the IDs of their layers, so
        # keep only IDs that were images before the prune. Not the shared
        # _prune_result: no other kind reports anything but its own IDs.
        image_ids = {i["Id"] for i in self._raw.images(all=False)}
        raw = self._raw.prune_images()
        deleted = [e["Deleted"] for e in raw.get("ImagesDeleted") or ()
                   if e.get("Deleted") in image_ids]
        return PruneResult(deleted=tuple(deleted),
                           space_reclaimed=raw.get("SpaceReclaimed") or 0)

    # -- Volumes --------------------------------------------------------------

    def volumes(self) -> list[VolumeSummary]:
        """Every volume, as summaries.

        Raises RuntimeUnavailable when the daemon can't be reached.
        """
        raw = self._raw.volumes()
        return [_volume_summary(v) for v in raw.get("Volumes") or ()]

    def create_volume(self, name: str, driver: str = "local") -> None:
        """Create a volume. Raises ActionFailed when Docker refuses, e.g. for
        a taken name or an unknown driver."""
        with _not_found_as_failure():
            self._raw.create_volume(name, driver)

    def remove_volume(self, name: str, force: bool = False) -> None:
        with _not_found_as("volume", name):
            self._raw.remove_volume(name, force)

    def inspect_volume(self, name: str) -> dict:
        """The volume's full details, as ``docker volume inspect`` shows them."""
        with _not_found_as("volume", name):
            return self._raw.inspect_volume(name)

    def prune_volumes(self) -> PruneResult:
        """Remove every volume no container uses (Docker's default: anonymous
        volumes only, on API 1.42 and later)."""
        return _prune_result(self._raw.prune_volumes(), "VolumesDeleted")

    # -- Networks -------------------------------------------------------------

    def networks(self) -> list[NetworkSummary]:
        """Every network, as summaries.

        Raises RuntimeUnavailable when the daemon can't be reached.
        """
        summaries = []
        for listed in self._raw.networks():
            # The listing leaves Containers empty; only inspect fills it in.
            try:
                summaries.append(_network_summary(self._raw.inspect_network(listed["Id"])))
            except NotFound:
                continue  # removed since it was listed
        return summaries

    def create_network(self, name: str, driver: str = "bridge") -> None:
        """Create a network. Raises ActionFailed when Docker refuses, e.g. for
        an unknown driver."""
        with _not_found_as_failure():
            self._raw.create_network(name, driver)

    def remove_network(self, ref: str) -> None:
        """Remove the network ``ref`` (a name or ID) names."""
        with _not_found_as("network", ref):
            self._raw.remove_network(ref)

    def inspect_network(self, ref: str) -> dict:
        """The network's full details, as ``docker network inspect`` shows them."""
        with _not_found_as("network", ref):
            return self._raw.inspect_network(ref)

    def prune_networks(self) -> PruneResult:
        """Remove every network no container uses."""
        return _prune_result(self._raw.prune_networks(), "NetworksDeleted")

    # -- Internals ------------------------------------------------------------

    def _tags_by_image_id(self) -> dict[str, list[str]]:
        """Image tags for resolving container images. If the image listing
        fails, every image counts as unresolvable and falls back."""
        try:
            raw_images = self._raw.images(all=False)
        except (ActionFailed, NotFound):
            return {}
        return {i["Id"]: _real_tags(i) for i in raw_images}


@contextmanager
def _not_found_as(kind: str, ref: str) -> Iterator[None]:
    """Word Docker's "No such …" the way container lookup does."""
    try:
        yield
    except NotFound as e:
        raise NotFound(f"no such {kind}: {ref}") from e


@contextmanager
def _not_found_as_failure() -> Iterator[None]:
    """For creating something: Docker's 404 then means a missing driver
    plugin, not a missing resource, so it's a failed action."""
    try:
        yield
    except NotFound as e:
        raise ActionFailed(str(e)) from e


def _act_on_each(action: Callable[[str], None], container_ids: Iterable[str]) -> None:
    """Run ``action`` on every container, then raise one ActionFailed naming
    each container it failed on. RuntimeUnavailable stops at once: the rest
    would fail the same way."""
    failures = []
    for container_id in container_ids:
        try:
            action(container_id)
        except (ActionFailed, NotFound) as e:
            failures.append(f"{container_id[:12]}: {e}")
    if failures:
        raise ActionFailed("\n".join(failures))


def _prune_result(raw: dict, deleted_key: str) -> PruneResult:
    # Docker answers null, not [], when nothing was deleted.
    return PruneResult(deleted=tuple(raw.get(deleted_key) or ()),
                       space_reclaimed=raw.get("SpaceReclaimed") or 0)


_MEMORY_LIMIT = re.compile(r"(\d+(?:\.\d+)?)\s*([bkmg]?)b?", re.IGNORECASE)
_MEMORY_UNITS = {"": 1, "b": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}


def _parse_memory_limit(limit: str) -> int:
    match = _MEMORY_LIMIT.fullmatch(limit.strip())
    if match is None:
        raise ActionFailed(f"invalid memory limit {limit!r}: use a size like 512m or 1g")
    number, unit = match.groups()
    limit_bytes = int(float(number) * _MEMORY_UNITS[unit.lower()])
    if limit_bytes == 0:
        # Docker's update leaves the limit as it is for 0 and rejects -1.
        raise ActionFailed(
            "Docker can't remove a memory limit from an existing container; "
            "recreate the container without one"
        )
    return limit_bytes


def _stats_snapshot(raw: dict) -> StatsSnapshot:
    cpu = raw.get("cpu_stats") or {}
    precpu = raw.get("precpu_stats") or {}
    cpu_delta = ((cpu.get("cpu_usage") or {}).get("total_usage") or 0) \
        - ((precpu.get("cpu_usage") or {}).get("total_usage") or 0)
    system_delta = (cpu.get("system_cpu_usage") or 0) - (precpu.get("system_cpu_usage") or 0)
    cpus = cpu.get("online_cpus") \
        or len((cpu.get("cpu_usage") or {}).get("percpu_usage") or [None])
    # No previous sample (Docker's first streamed reading) means no interval
    # to measure: report nothing rather than an average since start.
    has_previous = bool(precpu.get("system_cpu_usage"))
    cpu_percent = cpu_delta / system_delta * cpus * 100.0 \
        if has_previous and system_delta > 0 else 0.0

    memory = raw.get("memory_stats") or {}
    # cgroup v1 counts page cache as usage; v2 reports no "cache".
    memory_used = (memory.get("usage") or 0) - ((memory.get("stats") or {}).get("cache") or 0)
    memory_limit = memory.get("limit") or 0
    memory_percent = memory_used / memory_limit * 100.0 if memory_limit else 0.0

    interfaces = (raw.get("networks") or {}).values()
    block_io = {"read": 0, "write": 0}
    for entry in (raw.get("blkio_stats") or {}).get("io_service_bytes_recursive") or ():
        op = (entry.get("op") or "").lower()  # "Read" on cgroup v1, "read" on v2
        if op in block_io:
            block_io[op] += entry.get("value") or 0

    return StatsSnapshot(
        cpu_percent=cpu_percent,
        memory_used=memory_used,
        memory_limit=memory_limit,
        memory_percent=memory_percent,
        net_rx=sum(i.get("rx_bytes") or 0 for i in interfaces),
        net_tx=sum(i.get("tx_bytes") or 0 for i in interfaces),
        block_read=block_io["read"],
        block_write=block_io["write"],
    )


def _container_summary(raw: dict, tags_by_image_id: dict[str, list[str]]) -> ContainerSummary:
    names = raw.get("Names") or []
    labels = raw.get("Labels") or {}
    return ContainerSummary(
        id=raw["Id"],
        short_id=raw["Id"][:12],
        name=names[0].lstrip("/") if names else "",
        image=_image_tag(raw, tags_by_image_id),
        state=raw.get("State", ""),
        status=raw.get("Status", ""),
        ports=tuple(_port_mapping(p) for p in raw.get("Ports") or []),
        compose_project=labels.get(LABEL_COMPOSE_PROJECT),
        service=labels.get(LABEL_COMPOSE_SERVICE),
    )


def _image_summary(raw: dict) -> ImageSummary:
    return ImageSummary(
        id=raw["Id"],
        short_id=_short_image_id(raw["Id"]),
        tags=tuple(_real_tags(raw)),
        size=raw.get("Size") or 0,
        created=raw.get("Created") or 0,
    )


def _volume_summary(raw: dict) -> VolumeSummary:
    return VolumeSummary(
        name=raw["Name"],
        driver=raw.get("Driver") or "",
        mountpoint=raw.get("Mountpoint") or "",
        created=raw.get("CreatedAt") or "",
    )


def _network_summary(raw: dict) -> NetworkSummary:
    ipam_configs = (raw.get("IPAM") or {}).get("Config") or [{}]
    return NetworkSummary(
        id=raw["Id"],
        short_id=raw["Id"][:12],
        name=raw.get("Name") or "",
        driver=raw.get("Driver") or "",
        scope=raw.get("Scope") or "",
        subnet=ipam_configs[0].get("Subnet") or "",
        gateway=ipam_configs[0].get("Gateway") or "",
        containers=len(raw.get("Containers") or {}),
    )


def _real_tags(raw_image: dict) -> list[str]:
    return [t for t in raw_image.get("RepoTags") or [] if t != "<none>:<none>"]


def _image_tag(raw_container: dict, tags_by_image_id: dict[str, list[str]]) -> str:
    """The full tag of the image a container runs.

    Prefers the reference the container was created from while it still names
    that image; an untagged image shows as its short ID. When the image can't
    be resolved (deleted, say) it falls back to the container's own reference.
    """
    reference = raw_container.get("Image") or ""
    image_id = raw_container.get("ImageID", "")
    if image_id not in tags_by_image_id:
        if reference.startswith("sha256:"):
            return _short_image_id(reference)
        return reference or UNKNOWN_IMAGE
    tags = tags_by_image_id[image_id]
    if reference in tags:
        return reference
    if tags:
        return tags[0]
    return _short_image_id(image_id)


def _short_image_id(image_id: str) -> str:
    return image_id.removeprefix("sha256:")[:12]


def _port_mapping(raw: dict) -> PortMapping:
    published = raw.get("PublicPort")
    return PortMapping(
        container_port=raw["PrivatePort"],
        protocol=raw.get("Type", "tcp"),
        host_ip=(raw.get("IP") or None) if published else None,
        host_port=published or None,
    )
