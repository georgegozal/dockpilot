"""Container lookup, through the Docker module's interface."""

import pytest

from src.docker_client import AmbiguousReference, Docker, NotFound, RuntimeUnavailable
from tests.fake_docker import FakeRawAdapter

WEB_ID = "85d8abb928ade5b8b2a4f94f8065e9fb94607d1e64ab97be1be5e0f04ba0f266"


@pytest.fixture
def adapter():
    return FakeRawAdapter()


@pytest.fixture
def docker(adapter):
    return Docker(None, adapter=adapter)


def test_finds_a_container_by_exact_name(docker):
    assert docker.container("dockpilot-fixture-web").id == WEB_ID


@pytest.mark.parametrize("ref", [WEB_ID, "85d8abb928ad"])
def test_finds_a_container_by_full_or_short_id(docker, ref):
    assert docker.container(ref).name == "dockpilot-fixture-web"


@pytest.mark.parametrize("ref", ["web", "WEB", "Fixture-We"])
def test_finds_a_container_by_unique_partial_name_ignoring_case(docker, ref):
    assert docker.container(ref).id == WEB_ID


def test_an_ambiguous_partial_name_raises_with_every_candidate(docker):
    with pytest.raises(AmbiguousReference) as raised:
        docker.container("fixture")

    assert {(c.name, c.short_id) for c in raised.value.candidates} == {
        ("dockpilot-fixture-web", "85d8abb928ad"),
        ("dockpilot-fixture-app-1", "f31c350e3aee"),
        ("dockpilot-fixture-worker-1", "f71b6f427e32"),
    }


def test_an_exact_name_wins_over_partial_matches(adapter, docker):
    worker = next(c for c in adapter.container_list if c["Names"] == ["/dockpilot-fixture-worker-1"])
    worker["Names"] = ["/dockpilot-fixture-web-2"]

    assert docker.container("dockpilot-fixture-web").id == WEB_ID


def test_a_reference_matching_nothing_is_not_found(docker):
    with pytest.raises(NotFound) as raised:
        docker.container("nope")

    assert not isinstance(raised.value, AmbiguousReference)
    assert "nope" in str(raised.value)


def test_lookup_with_the_runtime_down_raises_runtime_unavailable(adapter, docker):
    adapter.running = False

    with pytest.raises(RuntimeUnavailable):
        docker.container("web")


def test_a_partial_name_wins_over_a_hex_prefix_of_some_other_containers_id(adapter, docker):
    """IDs are hex, so a name fragment like "f71b" could also begin an ID.
    Only an exact full or short ID counts as an ID reference."""
    app = next(c for c in adapter.container_list if c["Names"] == ["/dockpilot-fixture-app-1"])
    app["Names"] = ["/f71b-proxy"]  # the worker's ID starts with f71b

    assert docker.container("f71b").name == "f71b-proxy"


@pytest.mark.parametrize("ref", ["85d8", "85d8abb928ade5b8"])
def test_finds_a_container_by_a_unique_id_prefix_when_no_name_matches(docker, ref):
    assert docker.container(ref).id == WEB_ID


def test_an_id_prefix_shared_by_several_containers_is_ambiguous(adapter, docker):
    for container, name in zip(adapter.container_list, ("alpha", "beta", "gamma")):
        container["Names"] = [f"/{name}"]

    with pytest.raises(AmbiguousReference) as raised:
        docker.container("f")  # begins f71b… and f31c…; no name contains "f"

    assert {c.short_id for c in raised.value.candidates} == {"f71b6f427e32", "f31c350e3aee"}
