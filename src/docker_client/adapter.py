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


class SdkRawAdapter:
    """Raw adapter over the Docker SDK's low-level API client."""

    def __init__(self, socket_address: str | None):
        self._socket_address = socket_address
        self._api = None

    def containers(self, all: bool) -> list[dict]:
        return self._call(lambda api: api.containers(all=all))

    def images(self) -> list[dict]:
        return self._call(lambda api: api.images())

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
