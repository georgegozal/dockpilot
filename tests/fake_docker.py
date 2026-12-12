"""A raw adapter that serves recorded Docker API JSON instead of a daemon."""

import copy

from src.docker_client import ActionFailed, NotFound, RuntimeUnavailable
from tests.conftest import load_fixture


class FakeRawAdapter:
    """Answers like the Docker HTTP API would, from tests/fixtures/docker.

    ``running=False`` behaves like a Runtime whose daemon can't be reached.
    The fixture lists are public so a test can reshape the world, e.g. drop
    an image to make it unresolvable. Set ``images_error`` to make the image
    listing fail with that error. Put an error in ``action_errors`` under an
    action's name (e.g. "start") to make that action raise it.
    """

    def __init__(self, running: bool = True):
        self.running = running
        self.container_list = copy.deepcopy(load_fixture("containers"))
        self.image_list = copy.deepcopy(load_fixture("images"))
        self.images_error = None
        self.inspect_list = copy.deepcopy(load_fixture("containers_inspect"))
        self.action_errors = {}
        self.prune_space_reclaimed = 0

    def _check(self):
        if not self.running:
            raise RuntimeUnavailable("Cannot connect to the Docker daemon")

    def containers(self, all: bool):
        self._check()
        if all:
            return copy.deepcopy(self.container_list)
        return [copy.deepcopy(c) for c in self.container_list if c["State"] == "running"]

    def images(self):
        self._check()
        if self.images_error is not None:
            raise self.images_error
        return copy.deepcopy(self.image_list)

    def inspect_container(self, container_id):
        """The recorded details, kept in step with what actions changed."""
        self._check()
        container = self._container(container_id)
        details = copy.deepcopy(self._details(container_id))
        details["Name"] = container["Names"][0]
        details["State"]["Status"] = container["State"]
        return details

    def start(self, container_id):
        self._act("start", container_id, state="running", status="Up Less than a second")

    def stop(self, container_id, timeout):
        self._act("stop", container_id, state="exited", status="Exited (0) Less than a second ago")

    def restart(self, container_id, timeout):
        self._act("restart", container_id, state="running", status="Up Less than a second")

    def pause(self, container_id):
        self._act("pause", container_id, state="paused", status="Up 1 minute (Paused)")

    def unpause(self, container_id):
        self._act("unpause", container_id, state="running", status="Up 1 minute")

    def remove(self, container_id, force):
        self._check()
        self._raise_injected("remove")
        container = self._container(container_id)
        if container["State"] in ("running", "paused") and not force:
            raise ActionFailed(
                f"cannot remove container \"{container['Names'][0]}\": container is running: "
                "stop the container before removing or force remove"
            )
        self.container_list.remove(container)

    def rename(self, container_id, name):
        self._check()
        self._raise_injected("rename")
        container = self._container(container_id)
        for other in self.container_list:
            if other is not container and other["Names"] == [f"/{name}"]:
                raise ActionFailed(
                    f'Conflict. The container name "/{name}" is already in use by container '
                    f'"{other["Id"]}". You have to remove (or rename) that container to be '
                    "able to reuse that name."
                )
        container["Names"] = [f"/{name}"]

    def update(self, container_id, body):
        self._check()
        self._raise_injected("update")
        self._container(container_id)
        host_config = self._details(container_id)["HostConfig"]
        policy = body.get("RestartPolicy")
        if policy is not None:
            if policy["Name"] not in ("no", "always", "unless-stopped", "on-failure"):
                raise ActionFailed(f"invalid restart policy '{policy['Name']}'")
            host_config["RestartPolicy"] = dict(policy)
        for key in ("Memory", "MemorySwap"):
            if key in body:
                host_config[key] = body[key]

    def prune_containers(self):
        self._check()
        self._raise_injected("prune")
        stopped = [c for c in self.container_list if c["State"] not in ("running", "paused")]
        for c in stopped:
            self.container_list.remove(c)
        # Docker answers null, not [], when nothing was deleted.
        return {
            "ContainersDeleted": [c["Id"] for c in stopped] or None,
            "SpaceReclaimed": self.prune_space_reclaimed if stopped else 0,
        }

    def _raise_injected(self, action):
        if action in self.action_errors:
            raise self.action_errors[action]

    def _act(self, action, container_id, *, state, status):
        """Move a container to ``state`` the way Docker would."""
        self._check()
        self._raise_injected(action)
        container = self._container(container_id)
        container["State"] = state
        container["Status"] = status

    def _container(self, container_id):
        for c in self.container_list:
            if c["Id"] == container_id:
                return c
        raise NotFound(f"No such container: {container_id}")

    def _details(self, container_id):
        for d in self.inspect_list:
            if d["Id"] == container_id:
                return d
        raise NotFound(f"No such container: {container_id}")
