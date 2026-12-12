"""The Docker module's raw adapter: its only swap point.

A raw adapter speaks plain dicts, shaped exactly like the Docker HTTP API's
JSON. Production uses ``SdkRawAdapter``; tests use a fake that serves
recorded fixtures. Adapters raise only the module's own error kinds.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

from src.docker_client.errors import ActionFailed, NotFound, RuntimeUnavailable
from src.docker_client.streams import close_if_closable

# How long to wait on the daemon before calling the Runtime unavailable. The
# SDK's own default (60 s) makes a hung daemon look like a frozen app.
TIMEOUT_SECONDS = 15


class RawAdapter(Protocol):
    def version(self) -> dict:
        """``GET /version``."""

    def containers(self, all: bool) -> list[dict]:
        """``GET /containers/json``."""

    def images(self, all: bool) -> list[dict]:
        """``GET /images/json?all=…``."""

    def inspect_container(self, container_id: str) -> dict:
        """``GET /containers/{id}/json``."""

    def start(self, container_id: str) -> None:
        """``POST /containers/{id}/start``."""

    def stop(self, container_id: str, timeout: int) -> None:
        """``POST /containers/{id}/stop?t=…``."""

    def restart(self, container_id: str, timeout: int) -> None:
        """``POST /containers/{id}/restart?t=…``."""

    def pause(self, container_id: str) -> None:
        """``POST /containers/{id}/pause``."""

    def unpause(self, container_id: str) -> None:
        """``POST /containers/{id}/unpause``."""

    def remove(self, container_id: str, force: bool) -> None:
        """``DELETE /containers/{id}?force=…``."""

    def rename(self, container_id: str, name: str) -> None:
        """``POST /containers/{id}/rename?name=…``."""

    def prune_containers(self) -> dict:
        """``POST /containers/prune``."""

    def logs(self, container_id: str, tail: int | None, follow: bool,
             timestamps: bool) -> Iterator[bytes]:
        """``GET /containers/{id}/logs?stdout&stderr&tail=…&follow=…``: the
        log's bytes, stdout and stderr together, in chunks that need not end
        on a line. ``tail=None`` means every line. Has ``close()``, which may
        be called from another thread and ends a followed log."""

    def stats(self, container_id: str) -> dict:
        """``GET /containers/{id}/stats?stream=false``: one reading, with the
        previous one under ``precpu_stats``."""

    def remove_image(self, ref: str, force: bool) -> None:
        """``DELETE /images/{ref}?force=…``."""

    def inspect_image(self, ref: str) -> dict:
        """``GET /images/{ref}/json``."""

    def pull(self, reference: str) -> Iterator[dict]:
        """``POST /images/create?fromImage=…``: each progress event, decoded,
        as Docker streams it. A failure partway arrives as an event with an
        ``error`` key."""

    def prune_images(self) -> dict:
        """``POST /images/prune`` (dangling images only)."""

    def volumes(self) -> dict:
        """``GET /volumes``: ``{"Volumes": [...], "Warnings": ...}``."""

    def create_volume(self, name: str, driver: str) -> dict:
        """``POST /volumes/create``."""

    def remove_volume(self, name: str, force: bool) -> None:
        """``DELETE /volumes/{name}?force=…``."""

    def inspect_volume(self, name: str) -> dict:
        """``GET /volumes/{name}``."""

    def prune_volumes(self) -> dict:
        """``POST /volumes/prune``."""

    def networks(self) -> list[dict]:
        """``GET /networks``."""

    def create_network(self, name: str, driver: str) -> dict:
        """``POST /networks/create``."""

    def remove_network(self, ref: str) -> None:
        """``DELETE /networks/{ref}``."""

    def inspect_network(self, ref: str) -> dict:
        """``GET /networks/{ref}``."""

    def prune_networks(self) -> dict:
        """``POST /networks/prune``."""

    def update(self, container_id: str, body: dict) -> None:
        """``POST /containers/{id}/update`` with an API body, e.g.
        ``{"RestartPolicy": {...}}`` or ``{"Memory": n, "MemorySwap": n}``."""


class SdkRawAdapter:
    """Raw adapter over the Docker SDK's low-level API client."""

    def __init__(self, socket_address: str | None):
        self._socket_address = socket_address
        self._api = None

    def version(self) -> dict:
        return self._call(lambda api: api.version())

    def containers(self, all: bool) -> list[dict]:
        return self._call(lambda api: api.containers(all=all))

    def images(self, all: bool) -> list[dict]:
        return self._call(lambda api: api.images(all=all))

    def inspect_container(self, container_id: str) -> dict:
        return self._call(lambda api: api.inspect_container(container_id))

    def start(self, container_id: str) -> None:
        self._call(lambda api: api.start(container_id))

    def stop(self, container_id: str, timeout: int) -> None:
        self._call(lambda api: api.stop(container_id, timeout=timeout))

    def restart(self, container_id: str, timeout: int) -> None:
        self._call(lambda api: api.restart(container_id, timeout=timeout))

    def pause(self, container_id: str) -> None:
        self._call(lambda api: api.pause(container_id))

    def unpause(self, container_id: str) -> None:
        self._call(lambda api: api.unpause(container_id))

    def remove(self, container_id: str, force: bool) -> None:
        self._call(lambda api: api.remove_container(container_id, force=force))

    def rename(self, container_id: str, name: str) -> None:
        self._call(lambda api: api.rename(container_id, name))

    def prune_containers(self) -> dict:
        return self._call(lambda api: api.prune_containers())

    def logs(self, container_id: str, tail: int | None, follow: bool,
             timestamps: bool) -> Iterator[bytes]:
        return self._stream(lambda api: api.logs(
            container_id, stdout=True, stderr=True, stream=True, follow=follow,
            timestamps=timestamps, tail="all" if tail is None else tail))

    def stats(self, container_id: str) -> dict:
        return self._call(lambda api: api.stats(container_id, stream=False))

    def remove_image(self, ref: str, force: bool) -> None:
        self._call(lambda api: api.remove_image(ref, force=force))

    def inspect_image(self, ref: str) -> dict:
        return self._call(lambda api: api.inspect_image(ref))

    def pull(self, reference: str) -> Iterator[dict]:
        return self._stream(lambda api: api.pull(reference, stream=True, decode=True))

    def prune_images(self) -> dict:
        return self._call(lambda api: api.prune_images())

    def volumes(self) -> dict:
        return self._call(lambda api: api.volumes())

    def create_volume(self, name: str, driver: str) -> dict:
        return self._call(lambda api: api.create_volume(name, driver=driver))

    def remove_volume(self, name: str, force: bool) -> None:
        self._call(lambda api: api.remove_volume(name, force=force))

    def inspect_volume(self, name: str) -> dict:
        return self._call(lambda api: api.inspect_volume(name))

    def prune_volumes(self) -> dict:
        return self._call(lambda api: api.prune_volumes())

    def networks(self) -> list[dict]:
        return self._call(lambda api: api.networks())

    def create_network(self, name: str, driver: str) -> dict:
        return self._call(lambda api: api.create_network(name, driver=driver))

    def remove_network(self, ref: str) -> None:
        self._call(lambda api: api.remove_network(ref))

    def inspect_network(self, ref: str) -> dict:
        return self._call(lambda api: api.inspect_network(ref))

    def prune_networks(self) -> dict:
        return self._call(lambda api: api.prune_networks())

    def update(self, container_id: str, body: dict) -> None:
        # The SDK drops falsy values, so {"Memory": 0} would vanish; the
        # module never sends one (Docker reads 0 as "leave unchanged").
        self._call(lambda api: api.update_container(
            container_id,
            restart_policy=body.get("RestartPolicy"),
            mem_limit=body.get("Memory"),
            memswap_limit=body.get("MemorySwap"),
        ))

    def _client(self):
        if self._api is None:
            import docker

            try:
                if self._socket_address:
                    self._api = docker.APIClient(base_url=self._socket_address,
                                                 timeout=TIMEOUT_SECONDS)
                else:
                    self._api = docker.APIClient(**docker.utils.kwargs_from_env(),
                                                 timeout=TIMEOUT_SECONDS)
            except docker.errors.DockerException as e:
                raise RuntimeUnavailable(str(e)) from e
        return self._api

    def _stream(self, fn) -> _MappedStream:
        """``fn``'s stream, with errors while reading it mapped like a call's."""
        return _MappedStream(self._call(fn))

    def _call(self, fn):
        api = self._client()
        with _mapped_errors():
            return fn(api)


@contextmanager
def _mapped_errors() -> Iterator[None]:
    """The SDK's errors as the module's own kinds."""
    import docker.errors
    import requests.exceptions

    try:
        yield
    except docker.errors.NotFound as e:
        raise NotFound(_explanation(e)) from e
    except docker.errors.APIError as e:
        raise ActionFailed(_explanation(e)) from e
    except (requests.exceptions.RequestException, docker.errors.DockerException) as e:
        # Refused, missing socket, or a hung daemon timing out.
        raise RuntimeUnavailable(str(e)) from e


class _MappedStream:
    """An SDK stream whose reads raise only the module's error kinds.

    ``close`` releases the connection. For a log stream (the SDK's
    ``CancellableStream``) it may be called from another thread mid-read;
    pull's stream is a plain generator, so close it from the reading thread.
    """

    def __init__(self, stream):
        self._raw_stream = stream
        self._iterator = iter(stream)

    def __iter__(self):
        return self

    def __next__(self):
        with _mapped_errors():
            return next(self._iterator)

    def close(self) -> None:
        close_if_closable(self._raw_stream)


def _explanation(e) -> str:
    return getattr(e, "explanation", None) or str(e)
