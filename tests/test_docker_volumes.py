"""Volume summaries, actions and prune, through the Docker module's interface."""

import pytest

from src.docker_client import ActionFailed, Docker, NotFound, RuntimeUnavailable, VolumeSummary
from tests.fake_docker import FakeRawAdapter

DATA = "dockpilot-fixture_data"


@pytest.fixture
def adapter():
    return FakeRawAdapter()


@pytest.fixture
def docker(adapter):
    return Docker(None, adapter=adapter)


def test_volumes_are_summarised_with_the_fields_shown_today(docker):
    assert docker.volumes() == [VolumeSummary(
        name=DATA,
        driver="local",
        mountpoint="/mnt/big_disk/docker/volumes/dockpilot-fixture_data/_data",
        created="2026-12-12T11:31:03+01:00",
    )]


def test_no_volumes_is_an_empty_list_not_an_error(adapter, docker):
    adapter.volume_list.clear()

    assert docker.volumes() == []


def test_listing_volumes_with_the_runtime_down_raises_runtime_unavailable(adapter, docker):
    adapter.running = False

    with pytest.raises(RuntimeUnavailable):
        docker.volumes()


def test_create_volume_adds_it(docker):
    docker.create_volume("cache")

    assert [(v.name, v.driver) for v in docker.volumes()][-1] == ("cache", "local")


def test_creating_a_volume_with_an_unknown_driver_is_refused(docker):
    with pytest.raises(ActionFailed, match="plugin \"nope\" not found"):
        docker.create_volume("cache", driver="nope")


def test_remove_volume(adapter, docker):
    docker.remove_volume(DATA)

    assert docker.volumes() == []


def test_removing_a_volume_in_use_is_refused_with_dockers_message(adapter, docker):
    adapter.volumes_in_use.add(DATA)

    with pytest.raises(ActionFailed, match="volume is in use"):
        docker.remove_volume(DATA)


def test_removing_an_unknown_volume_is_not_found(docker):
    with pytest.raises(NotFound, match="no such volume: nope"):
        docker.remove_volume("nope")


def test_inspect_volume_returns_dockers_details(docker):
    assert docker.inspect_volume(DATA)["Labels"]["com.docker.compose.volume"] == "data"


def test_inspecting_an_unknown_volume_is_not_found(docker):
    with pytest.raises(NotFound, match="no such volume: nope"):
        docker.inspect_volume("nope")


def test_prune_volumes_removes_unused_ones_and_reports_them(adapter, docker):
    docker.create_volume("cache")
    adapter.volumes_in_use.add(DATA)
    adapter.prune_space_reclaimed = 8192

    result = docker.prune_volumes()

    assert result.deleted == ("cache",)
    assert result.space_reclaimed == 8192
    assert [v.name for v in docker.volumes()] == [DATA]


def test_a_failed_volume_prune_raises_action_failed(adapter, docker):
    adapter.action_errors["prune_volumes"] = ActionFailed("a prune operation is already running")

    with pytest.raises(ActionFailed, match="already running"):
        docker.prune_volumes()
