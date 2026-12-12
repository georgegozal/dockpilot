"""Container summaries, through the Docker module's interface."""

import pytest

from src.docker_client import Docker, PortMapping, RuntimeUnavailable
from tests.fake_docker import FakeRawAdapter

WEB_ID = "85d8abb928ade5b8b2a4f94f8065e9fb94607d1e64ab97be1be5e0f04ba0f266"


def make_docker(adapter=None):
    return Docker(None, adapter=adapter or FakeRawAdapter())


def by_name(summaries):
    return {c.name: c for c in summaries}


def test_lists_every_container_with_its_identity_and_status():
    containers = by_name(make_docker().containers(all=True))

    assert set(containers) == {
        "dockpilot-fixture-web", "dockpilot-fixture-app-1", "dockpilot-fixture-worker-1",
    }
    web = containers["dockpilot-fixture-web"]
    assert web.id == WEB_ID
    assert web.short_id == "85d8abb928ad"
    assert web.state == "running"
    assert web.status == "Up 2 seconds"
    assert containers["dockpilot-fixture-app-1"].state == "exited"


def test_published_and_unpublished_ports_are_structured():
    containers = by_name(make_docker().containers(all=True))

    assert containers["dockpilot-fixture-web"].ports == (
        PortMapping(container_port=80, protocol="tcp", host_ip="0.0.0.0", host_port=8080),
        PortMapping(container_port=80, protocol="tcp", host_ip="::", host_port=8080),
    )
    assert containers["dockpilot-fixture-worker-1"].ports == (
        PortMapping(container_port=80, protocol="tcp"),
    )
    assert containers["dockpilot-fixture-app-1"].ports == ()


def test_compose_project_and_service_come_from_compose_labels():
    containers = by_name(make_docker().containers(all=True))

    worker = containers["dockpilot-fixture-worker-1"]
    assert (worker.compose_project, worker.service) == ("dockpilot-fixture", "worker")
    app = containers["dockpilot-fixture-app-1"]
    assert (app.compose_project, app.service) == ("dockpilot-fixture", "app")


def test_standalone_container_has_no_compose_project_or_service():
    web = by_name(make_docker().containers(all=True))["dockpilot-fixture-web"]

    assert web.compose_project is None
    assert web.service is None


NGINX_IMAGE_ID = "sha256:6769dc3a703c719c1d2756bda113659be28ae16cf0da58dd5fd823d6b9a050ea"


def test_image_is_the_full_tag_of_the_image_the_container_runs():
    adapter = FakeRawAdapter()
    for c in adapter.container_list:  # Docker lists an image ID once a tag moves on
        c["Image"] = NGINX_IMAGE_ID

    images = {c.image for c in make_docker(adapter).containers(all=True)}

    assert images == {"nginx:1.27-alpine"}


def test_untagged_image_shows_as_its_short_id():
    adapter = FakeRawAdapter()
    adapter.image_list[0]["RepoTags"] = ["<none>:<none>"]

    images = {c.image for c in make_docker(adapter).containers(all=True)}

    assert images == {"6769dc3a703c"}


def test_unresolvable_image_falls_back_to_the_containers_own_image_reference():
    adapter = FakeRawAdapter()
    adapter.image_list.clear()

    images = {c.image for c in make_docker(adapter).containers(all=True)}

    assert images == {"nginx:1.27-alpine"}


def test_unresolvable_image_without_any_reference_falls_back_to_unknown():
    adapter = FakeRawAdapter()
    adapter.image_list.clear()
    for c in adapter.container_list:
        c["Image"] = ""

    images = {c.image for c in make_docker(adapter).containers(all=True)}

    assert images == {"<unknown>"}


def test_running_only_listing_leaves_out_stopped_containers():
    names = {c.name for c in make_docker().containers(all=False)}

    assert names == {"dockpilot-fixture-web", "dockpilot-fixture-worker-1"}


def test_listing_against_an_unreachable_daemon_raises_runtime_unavailable():
    docker = make_docker(FakeRawAdapter(running=False))

    with pytest.raises(RuntimeUnavailable):
        docker.containers(all=True)


def test_unresolvable_image_listed_by_id_falls_back_to_its_short_id():
    adapter = FakeRawAdapter()
    adapter.image_list.clear()
    for c in adapter.container_list:  # Docker lists the bare ID once the image is gone
        c["Image"] = NGINX_IMAGE_ID

    images = {c.image for c in make_docker(adapter).containers(all=True)}

    assert images == {"6769dc3a703c"}


def test_a_real_socket_with_no_daemon_behind_it_raises_runtime_unavailable(tmp_path):
    docker = Docker(f"unix://{tmp_path / 'docker.sock'}")

    with pytest.raises(RuntimeUnavailable):
        docker.containers(all=True)


def test_a_hung_daemon_raises_runtime_unavailable_instead_of_stalling(tmp_path, monkeypatch):
    import socket
    import time

    sock_path = tmp_path / "docker.sock"
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(sock_path))
    server.listen()  # accepts connections, never answers
    monkeypatch.setattr("src.docker_client.adapter.TIMEOUT_SECONDS", 0.5)
    docker = Docker(f"unix://{sock_path}")

    started = time.monotonic()
    try:
        with pytest.raises(RuntimeUnavailable):
            docker.containers(all=True)
    finally:
        server.close()

    assert time.monotonic() - started < 5


def test_containers_are_still_listed_when_the_image_listing_fails():
    from src.docker_client import ActionFailed

    adapter = FakeRawAdapter()
    adapter.images_error = ActionFailed("image store is busy")

    containers = make_docker(adapter).containers(all=True)

    assert len(containers) == 3
    assert {c.image for c in containers} == {"nginx:1.27-alpine"}
