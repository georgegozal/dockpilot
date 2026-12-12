"""The production raw adapter, through the real Docker SDK, against a fake
Docker HTTP server: Docker API JSON in and out, and only the module's three
error kinds out."""

import json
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


def test_lists_images_with_the_all_flag(server, adapter):
    server.answer("GET", "/images/json", 200, [{"Id": "sha256:ab", "RepoTags": ["a:1"]}])

    assert adapter.images(all=True) == [{"Id": "sha256:ab", "RepoTags": ["a:1"]}]
    [(query, _)] = server.calls_to("GET", "/images/json")
    assert "all=1" in query.split("&")


def test_pull_returns_every_progress_event_including_a_late_error(server, adapter):
    events = [{"status": "Pulling from library/redis", "id": "7"},
              {"error": "manifest unknown", "errorDetail": {"message": "manifest unknown"}}]
    server.answer("POST", "/images/create", 200,
                  b"".join(json.dumps(e).encode() + b"\r\n" for e in events))

    assert list(adapter.pull("ghcr.io/org/redis:7")) == events
    [(query, _)] = server.calls_to("POST", "/images/create")
    assert set(query.split("&")) >= {"fromImage=ghcr.io%2Forg%2Fredis", "tag=7"}


def test_an_unknown_repository_on_pull_raises_not_found(server, adapter):
    server.answer("POST", "/images/create", 404,
                  {"message": "pull access denied for nope, repository does not exist"})

    with pytest.raises(NotFound, match="pull access denied"):
        adapter.pull("nope:latest")


def test_volumes_returns_dockers_listing(server, adapter):
    listing = {"Volumes": [{"Name": "data", "Driver": "local"}], "Warnings": None}
    server.answer("GET", "/volumes", 200, listing)

    assert adapter.volumes() == listing


def test_create_volume_sends_name_and_driver(server, adapter):
    server.answer("POST", "/volumes/create", 201, {"Name": "cache", "Driver": "local"})

    adapter.create_volume("cache", "local")

    [(_, body)] = server.calls_to("POST", "/volumes/create")
    assert (body["Name"], body["Driver"]) == ("cache", "local")


def test_an_in_use_volume_raises_action_failed(server, adapter):
    server.answer("DELETE", "/volumes/data", 409, {"message": "remove data: volume is in use"})

    with pytest.raises(ActionFailed, match="volume is in use"):
        adapter.remove_volume("data", force=False)


def test_create_network_sends_name_and_driver(server, adapter):
    server.answer("POST", "/networks/create", 201, {"Id": "abc", "Warning": ""})

    adapter.create_network("backend", "bridge")

    [(_, body)] = server.calls_to("POST", "/networks/create")
    assert (body["Name"], body["Driver"]) == ("backend", "bridge")


@pytest.mark.parametrize("prune, path, report", [
    ("prune_images", "/images/prune", {"ImagesDeleted": [{"Deleted": "sha256:ab"}], "SpaceReclaimed": 9}),
    ("prune_volumes", "/volumes/prune", {"VolumesDeleted": ["data"], "SpaceReclaimed": 9}),
    ("prune_networks", "/networks/prune", {"NetworksDeleted": ["backend"]}),
])
def test_prunes_return_dockers_report(server, adapter, prune, path, report):
    server.answer("POST", path, 200, report)

    assert getattr(adapter, prune)() == report


def test_stats_asks_for_one_reading(server, adapter):
    reading = {"cpu_stats": {"cpu_usage": {"total_usage": 5}}, "memory_stats": {}}
    server.answer("GET", f"/containers/{CID}/stats", 200, reading)

    assert adapter.stats(CID) == reading
    [(query, _)] = server.calls_to("GET", f"/containers/{CID}/stats")
    assert "stream=False" in query.split("&")


def frame(stream: int, data: bytes) -> bytes:
    """One frame of Docker's multiplexed (non-TTY) log stream."""
    return bytes([stream, 0, 0, 0]) + len(data).to_bytes(4, "big") + data


def test_logs_streams_stdout_and_stderr_bytes_demultiplexed(server, adapter):
    server.answer("GET", f"/containers/{CID}/json", 200, {"Id": CID, "Config": {"Tty": False}})
    server.answer("GET", f"/containers/{CID}/logs", 200,
                  frame(1, b"out one\n") + frame(2, b"err two\n"))

    chunks = adapter.logs(CID, tail=50, follow=False, timestamps=True)

    assert b"".join(chunks) == b"out one\nerr two\n"
    [(query, _)] = server.calls_to("GET", f"/containers/{CID}/logs")
    assert set(query.split("&")) >= {"stdout=1", "stderr=1", "tail=50", "timestamps=1", "follow=0"}


def test_logs_without_a_tail_asks_for_every_line(server, adapter):
    server.answer("GET", f"/containers/{CID}/json", 200, {"Id": CID, "Config": {"Tty": True}})
    server.answer("GET", f"/containers/{CID}/logs", 200, b"")

    list(adapter.logs(CID, tail=None, follow=True, timestamps=False))

    [(query, _)] = server.calls_to("GET", f"/containers/{CID}/logs")
    assert set(query.split("&")) >= {"tail=all", "follow=1", "timestamps=0"}


def test_logs_of_a_missing_container_raises_not_found(server, adapter):
    missing = {"message": f"No such container: {CID}"}
    server.answer("GET", f"/containers/{CID}/logs", 404, missing)
    server.answer("GET", f"/containers/{CID}/json", 404, missing)  # the SDK checks for a TTY

    with pytest.raises(NotFound, match="No such container"):
        adapter.logs(CID, tail=None, follow=False, timestamps=True)

