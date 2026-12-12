"""The production raw adapter, through the real Docker SDK, against a fake
Docker HTTP server: Docker API JSON in and out, and only the module's three
error kinds out."""

import socket

import pytest

from src.docker_client import ActionFailed, NotFound, RuntimeUnavailable
from src.docker_client.adapter import SdkRawAdapter
from tests.fake_docker_server import FakeDockerServer

CID = "85d8abb928ad"


@pytest.fixture
def server():
    with FakeDockerServer() as s:
        yield s


@pytest.fixture
def adapter(server):
    return SdkRawAdapter(server.base_url)


def test_lists_containers_as_docker_api_json(server, adapter):
    listing = [{"Id": CID, "Names": ["/web"], "State": "running"}]
    server.answer("GET", "/containers/json", 200, listing)

    assert adapter.containers(all=True) == listing
    [(query, _)] = server.calls_to("GET", "/containers/json")
    assert "all=1" in query.split("&")


def test_a_missing_container_raises_not_found_with_dockers_message(server, adapter):
    server.answer("POST", f"/containers/{CID}/start", 404,
                  {"message": f"No such container: {CID}"})

    with pytest.raises(NotFound, match=f"No such container: {CID}"):
        adapter.start(CID)


@pytest.mark.parametrize("status", [409, 500])
def test_a_refused_action_raises_action_failed_with_dockers_message(server, adapter, status):
    server.answer("POST", f"/containers/{CID}/rename", status,
                  {"message": 'Conflict. The container name "/web" is already in use'})

    with pytest.raises(ActionFailed, match="is already in use"):
        adapter.rename(CID, "web")


def test_nothing_listening_raises_runtime_unavailable():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # closed again before the adapter connects

    with pytest.raises(RuntimeUnavailable):
        SdkRawAdapter(f"tcp://127.0.0.1:{port}").containers(all=True)


def test_update_sends_the_restart_policy_body(server, adapter):
    server.answer("POST", f"/containers/{CID}/update", 200, {"Warnings": []})
    policy = {"Name": "on-failure", "MaximumRetryCount": 3}

    adapter.update(CID, {"RestartPolicy": policy})

    assert server.calls_to("POST", f"/containers/{CID}/update") == [
        ("", {"RestartPolicy": policy}),
    ]


def test_update_sends_the_memory_body(server, adapter):
    server.answer("POST", f"/containers/{CID}/update", 200, {"Warnings": []})

    adapter.update(CID, {"Memory": 536870912, "MemorySwap": 536870912})

    assert server.calls_to("POST", f"/containers/{CID}/update") == [
        ("", {"Memory": 536870912, "MemorySwap": 536870912}),
    ]


def test_stop_passes_the_timeout(server, adapter):
    server.answer("POST", f"/containers/{CID}/stop", 204)

    adapter.stop(CID, timeout=3)

    assert server.calls_to("POST", f"/containers/{CID}/stop") == [("t=3", None)]


def test_remove_passes_force(server, adapter):
    server.answer("DELETE", f"/containers/{CID}", 204)

    adapter.remove(CID, force=True)

    [(query, _)] = server.calls_to("DELETE", f"/containers/{CID}")
    assert "force=True" in query


def test_prune_returns_dockers_report(server, adapter):
    report = {"ContainersDeleted": [CID], "SpaceReclaimed": 2048}
    server.answer("POST", "/containers/prune", 200, report)

    assert adapter.prune_containers() == report


def test_inspect_returns_dockers_details(server, adapter):
    details = {"Id": CID, "Name": "/web", "HostConfig": {"Memory": 0}}
    server.answer("GET", f"/containers/{CID}/json", 200, details)

    assert adapter.inspect_container(CID) == details
