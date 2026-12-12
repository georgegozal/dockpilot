"""Network summaries, actions and prune, through the Docker module's interface."""

import pytest

from src.docker_client import ActionFailed, Docker, NetworkSummary, NotFound, RuntimeUnavailable
from tests.fake_docker import FakeRawAdapter

DEFAULT = "dockpilot-fixture_default"
DEFAULT_ID = "3f58079b7292470b1a36ee5f159fe4eba160a6a807349f243b6bc2df6eb6c294"


@pytest.fixture
def adapter():
    return FakeRawAdapter()


@pytest.fixture
def docker(adapter):
    return Docker(None, adapter=adapter)


def test_networks_are_summarised_with_the_fields_shown_today(docker):
    assert docker.networks() == [NetworkSummary(
        id=DEFAULT_ID,
        short_id="3f58079b7292",
        name=DEFAULT,
        driver="bridge",
        scope="local",
        subnet="172.25.0.0/16",
        gateway="172.25.0.1",
        containers=0,
    )]


def test_a_network_without_ipam_config_has_no_subnet_or_gateway(adapter, docker):
    adapter.network_list[0]["IPAM"]["Config"] = None

    [network] = docker.networks()
    assert (network.subnet, network.gateway) == ("", "")


def test_containers_count_the_networks_endpoints(adapter, docker):
    """Docker's network listing leaves Containers empty; only inspect fills it."""
    adapter.network_list[0]["Containers"] = {"a": {}, "b": {}}

    assert docker.networks()[0].containers == 2


def test_a_network_removed_while_listing_is_left_out(adapter, docker):
    adapter.networks_removed_after_listing.add(DEFAULT_ID)

    assert docker.networks() == []


def test_listing_networks_with_the_runtime_down_raises_runtime_unavailable(adapter, docker):
    adapter.running = False

    with pytest.raises(RuntimeUnavailable):
        docker.networks()


def test_create_network_adds_it(docker):
    docker.create_network("backend")

    assert [(n.name, n.driver) for n in docker.networks()][-1] == ("backend", "bridge")


def test_creating_a_network_with_an_unknown_driver_is_refused(docker):
    with pytest.raises(ActionFailed, match='plugin "nope" not found'):
        docker.create_network("backend", driver="nope")


@pytest.mark.parametrize("ref", [DEFAULT, DEFAULT_ID, "3f58079b7292"])
def test_remove_network_by_name_or_id(docker, ref):
    docker.remove_network(ref)

    assert docker.networks() == []


def test_removing_a_network_in_use_is_refused_with_dockers_message(adapter, docker):
    adapter.network_list[0]["Containers"] = {"a": {}}

    with pytest.raises(ActionFailed, match="has active endpoints"):
        docker.remove_network(DEFAULT)


def test_removing_an_unknown_network_is_not_found(docker):
    with pytest.raises(NotFound, match="no such network: nope"):
        docker.remove_network("nope")


def test_inspect_network_returns_dockers_details(docker):
    assert docker.inspect_network(DEFAULT)["Id"] == DEFAULT_ID


def test_inspecting_an_unknown_network_is_not_found(docker):
    with pytest.raises(NotFound, match="no such network: nope"):
        docker.inspect_network("nope")


def test_prune_networks_removes_unused_ones_and_reports_them(adapter, docker):
    docker.create_network("backend")
    adapter.network_list[0]["Containers"] = {"a": {}}

    result = docker.prune_networks()

    assert result.deleted == ("backend",)
    assert result.space_reclaimed == 0
    assert [n.name for n in docker.networks()] == [DEFAULT]


def test_a_failed_network_prune_raises_action_failed(adapter, docker):
    adapter.action_errors["prune_networks"] = ActionFailed("a prune operation is already running")

    with pytest.raises(ActionFailed, match="already running"):
        docker.prune_networks()
