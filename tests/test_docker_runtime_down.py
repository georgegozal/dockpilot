"""Every image, volume and network call reports a down Runtime as
RuntimeUnavailable, never as an empty answer or another error kind."""

import pytest

from src.docker_client import Docker, RuntimeUnavailable
from tests.fake_docker import FakeRawAdapter

CALLS = {
    "pull_image": lambda d: d.pull_image("redis"),
    "remove_image": lambda d: d.remove_image("nginx:1.27-alpine"),
    "inspect_image": lambda d: d.inspect_image("nginx:1.27-alpine"),
    "prune_images": lambda d: d.prune_images(),
    "create_volume": lambda d: d.create_volume("cache"),
    "remove_volume": lambda d: d.remove_volume("dockpilot-fixture_data"),
    "inspect_volume": lambda d: d.inspect_volume("dockpilot-fixture_data"),
    "prune_volumes": lambda d: d.prune_volumes(),
    "create_network": lambda d: d.create_network("backend"),
    "remove_network": lambda d: d.remove_network("dockpilot-fixture_default"),
    "inspect_network": lambda d: d.inspect_network("dockpilot-fixture_default"),
    "prune_networks": lambda d: d.prune_networks(),
}


@pytest.mark.parametrize("call", CALLS.values(), ids=CALLS.keys())
def test_the_runtime_down_raises_runtime_unavailable(call):
    docker = Docker(None, adapter=FakeRawAdapter(running=False))

    with pytest.raises(RuntimeUnavailable):
        call(docker)
