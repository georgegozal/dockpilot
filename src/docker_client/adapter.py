"""The Docker module's raw adapter: its only swap point.

A raw adapter speaks plain dicts, shaped exactly like the Docker HTTP API's
JSON. Production uses ``SdkRawAdapter``; tests use a fake that serves
recorded fixtures. Adapters raise only the module's own error kinds.
"""

from __future__ import annotations

from typing import Protocol

from src.docker_client.errors import ActionFailed, NotFound, RuntimeUnavailable

# How long to wait on the daemon before calling the Runtime unavailable. The
# SDK's own default (60 s) makes a hung daemon look like a frozen app.
TIMEOUT_SECONDS = 15


class RawAdapter(Protocol):
    def containers(self, all: bool) -> list[dict]:
        """``GET /containers/json``."""

    def images(self) -> list[dict]:
        """``GET /images/json``."""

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

    def update(self, container_id: str, body: dict) -> None:
        """``POST /containers/{id}/update`` with an API body, e.g.
        ``{"RestartPolicy": {...}}`` or ``{"Memory": n, "MemorySwap": n}``."""


class SdkRawAdapter:
    """Raw adapter over the Docker SDK's low-level API client."""

    def __init__(self, socket_address: str | None):
        self._socket_address = socket_address
        self._api = None

    def containers(self, all: bool) -> list[dict]:
        return self._call(lambda api: api.containers(all=all))

    def images(self) -> list[dict]:
        return self._call(lambda api: api.images())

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

    def _call(self, fn):
        import docker.errors
        import requests.exceptions

        api = self._client()
        try:
            return fn(api)
        except docker.errors.NotFound as e:
            raise NotFound(_explanation(e)) from e
        except docker.errors.APIError as e:
            raise ActionFailed(_explanation(e)) from e
        except (requests.exceptions.RequestException, docker.errors.DockerException) as e:
            # Refused, missing socket, or a hung daemon timing out.
            raise RuntimeUnavailable(str(e)) from e


def _explanation(e) -> str:
    return getattr(e, "explanation", None) or str(e)
