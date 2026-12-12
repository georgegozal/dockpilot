"""CLI commands for DockPilot.

All handlers receive parsed argparse.Namespace objects and write to stdout.
Mirrors the actions available in the GUI panels. Container lookup, `ps`, the
container actions, container inspect and container prune go through the Docker
module (`Docker`); logs, stats, images, volumes, networks and their prunes
still use the old `DockerClient` wrapper until they migrate.
"""
from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import NoReturn

from src.docker_client import (
    ActionFailed,
    ContainerSummary,
    Docker,
    DockerClient,
    NotFound,
    RuntimeUnavailable,
    format_ports,
)
from src.runtime import socket_address, start_hint

RESTART_POLICIES = ("no", "always", "unless-stopped", "on-failure")


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _client() -> DockerClient:
    client = DockerClient()
    if not client.is_connected:
        _runtime_not_running()
    return client


def _docker() -> Docker:
    return Docker(socket_address())


def _runtime_not_running() -> NoReturn:
    print("dockpilot: Runtime not running.", file=sys.stderr)
    print(f"  {start_hint()}", file=sys.stderr)
    sys.exit(1)


def _fail(message: str) -> NoReturn:
    print(f"dockpilot: {message}", file=sys.stderr)
    sys.exit(1)


@contextmanager
def _docker_session() -> Iterator[Docker]:
    """The Docker module, with its three error kinds mapped to a message on
    stderr and exit code 1."""
    try:
        yield _docker()
    except RuntimeUnavailable:
        _runtime_not_running()
    except NotFound as e:
        # Also AmbiguousReference, whose message names every candidate.
        _fail(str(e))
    except ActionFailed as e:
        _fail(f"action failed: {e}")


def _find_container(ref: str) -> ContainerSummary:
    """The container ``ref`` names, with lookup errors mapped as in
    ``_docker_session``."""
    return _act_on_container(ref, lambda docker, c: None)


def _act_on_container(ref: str,
                      action: Callable[[Docker, ContainerSummary], object]) -> ContainerSummary:
    """Find the container ``ref`` names and run ``action`` on it, with the
    Docker module's errors mapped as in ``_docker_session``."""
    with _docker_session() as docker:
        c = docker.container(ref)
        action(docker, c)
    return c


def _fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{n:.1f}{unit}" if unit != "B" else f"{int(n)}{unit}"
        n /= 1024
    return f"{n:.1f}PB"


def _print_table(headers: list[str], rows: list[list[str]]) -> None:
    widths = [
        max(len(str(headers[i])), *(len(str(r[i])) for r in rows)) if rows else len(str(headers[i]))
        for i in range(len(headers))
    ]

    def fmt_row(cells):
        return "  ".join(str(c).ljust(w) for c, w in zip(cells, widths)).rstrip()

    print(fmt_row(headers))
    for row in rows:
        print(fmt_row(row))


# ---------------------------------------------------------------------------
# Containers
# ---------------------------------------------------------------------------

def cmd_ps(args) -> None:
    with _docker_session() as docker:
        containers = docker.containers(all=args.all)
    if not containers:
        if args.all:
            print("No containers.")
        else:
            print("No running containers.  Use -a/--all to include stopped ones.")
        return
    rows = [
        [c.short_id, c.name, c.state, c.image, format_ports(c.ports)]
        for c in containers
    ]
    _print_table(["CONTAINER ID", "NAME", "STATUS", "IMAGE", "PORTS"], rows)


def cmd_start(args) -> None:
    c = _act_on_container(args.ref, lambda docker, c: docker.start_container(c.id))
    print(f"✓  Started '{c.name}'.")


def cmd_stop(args) -> None:
    c = _act_on_container(
        args.ref, lambda docker, c: docker.stop_container(c.id, timeout=args.timeout))
    print(f"✓  Stopped '{c.name}'.")


def cmd_restart(args) -> None:
    c = _act_on_container(
        args.ref, lambda docker, c: docker.restart_container(c.id, timeout=args.timeout))
    print(f"✓  Restarted '{c.name}'.")


def cmd_rm(args) -> None:
    def remove(docker: Docker, c: ContainerSummary) -> None:
        if not args.force and c.running:
            _fail(f"container '{c.name}' is running. Use -f/--force to remove anyway.")
        docker.remove_container(c.id, force=args.force)

    c = _act_on_container(args.ref, remove)
    print(f"✓  Removed '{c.name}'.")


def cmd_rename(args) -> None:
    c = _act_on_container(
        args.ref, lambda docker, c: docker.rename_container(c.id, args.new_name))
    print(f"✓  Renamed '{c.name}' → '{args.new_name}'.")


def cmd_restart_policy(args) -> None:
    max_retry = args.max_retry or 0
    c = _act_on_container(
        args.ref, lambda docker, c: docker.set_restart_policy(c.id, args.policy, max_retry))
    suffix = f" (max retries: {max_retry})" if args.policy == "on-failure" else ""
    print(f"✓  Restart policy for '{c.name}' set to '{args.policy}'{suffix}.")


def cmd_mem(args) -> None:
    limit = args.limit.strip().lower()
    c = _act_on_container(args.ref, lambda docker, c: docker.set_memory_limit(c.id, limit))
    print(f"✓  Memory limit for '{c.name}' set to {limit}.")


def cmd_logs(args) -> None:
    c = _find_container(args.ref)
    client = _client()
    timestamps = not args.no_timestamps
    if args.follow:
        try:
            for chunk in client.container_logs(c.id, tail=args.tail, stream=True,
                                               follow=True, timestamps=timestamps):
                sys.stdout.write(chunk.decode(errors="replace") if isinstance(chunk, bytes) else str(chunk))
        except KeyboardInterrupt:
            pass
    else:
        data = client.container_logs(c.id, tail=args.tail, stream=False,
                                     follow=False, timestamps=timestamps)
        sys.stdout.write(data.decode(errors="replace") if isinstance(data, bytes) else str(data))


def cmd_stats(args) -> None:
    c = _find_container(args.ref)
    if not c.running:
        _fail(f"container '{c.name}' is not running.")
    raw = _client().container_stats(c.id, stream=False)
    # Still loads PyQt; parsing moves into the Docker module with the stats slice.
    from src.workers.stats_worker import StatsWorker

    s = StatsWorker._parse(raw)
    print(f"Container:  {c.name}")
    print(f"CPU:        {s['cpu_pct']:.1f}%")
    print(f"Memory:     {_fmt_size(s['mem_usage'])} / {_fmt_size(s['mem_limit'])}  ({s['mem_pct']:.1f}%)")
    print(f"Net I/O:    {_fmt_size(s['net_rx'])} rx / {_fmt_size(s['net_tx'])} tx")
    print(f"Block I/O:  {_fmt_size(s['block_read'])} read / {_fmt_size(s['block_write'])} write")


def cmd_inspect(args) -> None:
    import json

    kind = args.type
    if kind == "container":
        with _docker_session() as docker:
            data = docker.inspect_container(docker.container(args.ref).id)
    else:
        from docker.errors import NotFound as SdkNotFound

        client = _client()
        try:
            if kind == "image":
                data = client.inspect_image(args.ref)
            elif kind == "volume":
                data = client.inspect_volume(args.ref)
            else:
                data = client.inspect_network(args.ref)
        except SdkNotFound:
            _fail(f"no such {kind}: {args.ref}")
    print(json.dumps(data, indent=2, default=str))


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

def cmd_images(args) -> None:
    client = _client()
    images = client.images(all=args.all)
    if not images:
        print("No images.")
        return
    rows = []
    for img in images:
        size = _fmt_size(img.attrs.get("Size", 0))
        tags = img.tags or ["<none>:<none>"]
        for tag in tags:
            rows.append([tag, img.short_id.replace("sha256:", ""), size])
    _print_table(["REPOSITORY:TAG", "IMAGE ID", "SIZE"], rows)


def cmd_pull(args) -> None:
    client = _client()
    name, _, tag = args.image.partition(":")
    tag = tag or "latest"
    print(f"Pulling {name}:{tag} …")
    client.pull_image(name, tag=tag)
    print(f"✓  Pulled {name}:{tag}.")


def cmd_rmi(args) -> None:
    from docker.errors import NotFound as SdkNotFound

    client = _client()
    try:
        client.remove_image(args.ref, force=args.force)
    except SdkNotFound:
        _fail(f"no such image: {args.ref}")
    print(f"✓  Removed image '{args.ref}'.")


# ---------------------------------------------------------------------------
# Volumes / Networks
# ---------------------------------------------------------------------------

def cmd_volumes(args) -> None:
    client = _client()
    volumes = client.volumes()
    if not volumes:
        print("No volumes.")
        return
    rows = [[v.name, v.attrs.get("Driver", ""), v.attrs.get("Mountpoint", "")] for v in volumes]
    _print_table(["NAME", "DRIVER", "MOUNTPOINT"], rows)


def cmd_networks(args) -> None:
    client = _client()
    networks = client.networks()
    if not networks:
        print("No networks.")
        return
    rows = [[n.short_id, n.name, n.attrs.get("Driver", ""), n.attrs.get("Scope", "")] for n in networks]
    _print_table(["NETWORK ID", "NAME", "DRIVER", "SCOPE"], rows)


# ---------------------------------------------------------------------------
# Prune / status
# ---------------------------------------------------------------------------

def cmd_prune(args) -> None:
    prune_containers = args.all or args.containers or not (args.images or args.volumes or args.networks)
    legacy_targets = [name for name, wanted in (("images", args.all or args.images),
                                                ("volumes", args.all or args.volumes),
                                                ("networks", args.all or args.networks)) if wanted]

    if not args.yes:
        names = ", ".join((["containers"] if prune_containers else []) + legacy_targets)
        ans = input(f"Prune unused {names}? [y/N] ").strip().lower()
        if ans != "y":
            print("Aborted.")
            return

    if prune_containers:
        with _docker_session() as docker:
            pruned = docker.prune_containers()
        print(f"✓  Pruned {len(pruned.deleted)} containers ({_fmt_size(pruned.space_reclaimed)} reclaimed).")

    if not legacy_targets:
        return
    client = _client()
    prune_by_name = {"images": client.prune_images, "volumes": client.prune_volumes,
                     "networks": client.prune_networks}
    for name in legacy_targets:
        result = prune_by_name[name]()
        reclaimed = result.get("SpaceReclaimed", 0) if isinstance(result, dict) else 0
        deleted = result.get("ImagesDeleted") or result.get("VolumesDeleted") or \
            result.get("NetworksDeleted") or []
        print(f"✓  Pruned {len(deleted)} {name} ({_fmt_size(reclaimed)} reclaimed).")


def cmd_status(args) -> None:
    client = DockerClient()
    if client.is_connected:
        version = client.version() or {}
        engine = version.get("Components", [{}])[0].get("Version", "")
        print(f"Docker daemon:  connected{f' (Docker {engine})' if engine else ''}")
    else:
        print("Docker daemon:  not reachable")

    if sys.platform == "darwin":
        from src.runtime import colima_installed, colima_running
        if not colima_installed():
            print("Colima:         not installed")
        elif colima_running():
            print("Colima:         running")
        else:
            print("Colima:         installed, not running  (start with: dockpilot -d)")
