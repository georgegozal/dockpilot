"""A raw adapter that serves recorded Docker API JSON instead of a daemon."""

import copy

from src.docker_client import RuntimeUnavailable
from tests.conftest import load_fixture


class FakeRawAdapter:
    """Answers like the Docker HTTP API would, from tests/fixtures/docker.

    ``running=False`` behaves like a Runtime whose daemon can't be reached.
    The fixture lists are public so a test can reshape the world, e.g. drop
    an image to make it unresolvable.
    """

    def __init__(self, running: bool = True):
        self.running = running
        self.container_list = copy.deepcopy(load_fixture("containers"))
        self.image_list = copy.deepcopy(load_fixture("images"))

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
        return copy.deepcopy(self.image_list)
