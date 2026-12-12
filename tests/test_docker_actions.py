"""Container actions and inspect, through the Docker module's interface."""

import pytest

from src.docker_client import ActionFailed, Docker, NotFound
from tests.fake_docker import FakeRawAdapter

APP = "dockpilot-fixture-app-1"
WEB = "dockpilot-fixture-web"


@pytest.fixture
def adapter():
    return FakeRawAdapter()


@pytest.fixture
def docker(adapter):
    return Docker(None, adapter=adapter)


def test_start_runs_a_stopped_container(docker):
    docker.start_container(docker.container(APP).id)

    assert docker.container(APP).state == "running"


def test_a_refused_start_raises_action_failed_with_dockers_message(adapter, docker):
    adapter.action_errors["start"] = ActionFailed("port is already allocated")

    with pytest.raises(ActionFailed, match="port is already allocated"):
        docker.start_container(docker.container(APP).id)


def test_stop_halts_a_running_container(docker):
    docker.stop_container(docker.container(WEB).id, timeout=1)

    assert docker.container(WEB).state == "exited"


def test_restart_leaves_a_stopped_container_running(docker):
    docker.restart_container(docker.container(APP).id, timeout=1)

    assert docker.container(APP).state == "running"


def test_pause_then_unpause(docker):
    web_id = docker.container(WEB).id

    docker.pause_container(web_id)
    assert docker.container(WEB).state == "paused"

    docker.unpause_container(web_id)
    assert docker.container(WEB).state == "running"


def test_remove_deletes_a_stopped_container(docker):
    docker.remove_container(docker.container(APP).id)

    with pytest.raises(NotFound):
        docker.container(APP)


def test_removing_a_running_container_without_force_is_refused(docker):
    with pytest.raises(ActionFailed, match="container is running"):
        docker.remove_container(docker.container(WEB).id)

    assert docker.container(WEB).state == "running"


def test_force_remove_deletes_a_running_container(docker):
    docker.remove_container(docker.container(WEB).id, force=True)

    with pytest.raises(NotFound):
        docker.container(WEB)


def test_rename_gives_a_container_its_new_name(docker):
    app_id = docker.container(APP).id

    docker.rename_container(app_id, "renamed-app")

    assert docker.container("renamed-app").id == app_id


def test_renaming_to_a_taken_name_is_refused(docker):
    with pytest.raises(ActionFailed, match="already in use"):
        docker.rename_container(docker.container(APP).id, WEB)


def test_inspect_returns_the_containers_details(docker):
    details = docker.inspect_container(docker.container(WEB).id)

    assert details["Id"].startswith("85d8abb928ad")
    assert details["Name"] == "/dockpilot-fixture-web"
    assert details["Config"]["Image"] == "nginx:1.27-alpine"


def test_inspecting_a_removed_container_is_not_found(docker):
    app_id = docker.container(APP).id
    docker.remove_container(app_id)

    with pytest.raises(NotFound):
        docker.inspect_container(app_id)


def test_set_restart_policy(docker):
    web_id = docker.container(WEB).id

    docker.set_restart_policy(web_id, "on-failure", max_retry_count=3)

    assert docker.inspect_container(web_id)["HostConfig"]["RestartPolicy"] == {
        "Name": "on-failure", "MaximumRetryCount": 3,
    }


def test_an_unknown_restart_policy_is_refused(docker):
    with pytest.raises(ActionFailed, match="invalid restart policy"):
        docker.set_restart_policy(docker.container(WEB).id, "sometimes")


@pytest.mark.parametrize("limit, expected", [
    ("512m", 512 * 1024 ** 2),
    ("1G", 1024 ** 3),
    ("64k", 64 * 1024),
    ("1048576", 1048576),
    ("256mb", 256 * 1024 ** 2),
    ("1.5g", 3 * 512 * 1024 ** 2),
])
def test_set_memory_limit_caps_memory_and_swap_together(docker, limit, expected):
    web_id = docker.container(WEB).id

    docker.set_memory_limit(web_id, limit)

    host_config = docker.inspect_container(web_id)["HostConfig"]
    assert (host_config["Memory"], host_config["MemorySwap"]) == (expected, expected)


def test_a_malformed_memory_limit_is_refused(docker):
    with pytest.raises(ActionFailed, match="invalid memory limit 'lots'"):
        docker.set_memory_limit(docker.container(WEB).id, "lots")


def test_prune_removes_only_stopped_containers_and_reports_them(adapter, docker):
    app_id = docker.container(APP).id
    adapter.prune_space_reclaimed = 2048

    result = docker.prune_containers()

    assert result.deleted == (app_id,)
    assert result.space_reclaimed == 2048
    assert {c.name for c in docker.containers(all=True)} == {
        WEB, "dockpilot-fixture-worker-1",
    }


def test_prune_with_nothing_to_remove_reports_nothing(docker):
    docker.remove_container(docker.container(APP).id)

    result = docker.prune_containers()

    assert (result.deleted, result.space_reclaimed) == ((), 0)


def test_a_failed_prune_raises_action_failed(adapter, docker):
    adapter.action_errors["prune"] = ActionFailed("a prune operation is already running")

    with pytest.raises(ActionFailed, match="already running"):
        docker.prune_containers()


@pytest.mark.parametrize("action, call", [
    ("stop", lambda docker, cid: docker.stop_container(cid)),
    ("restart", lambda docker, cid: docker.restart_container(cid)),
    ("pause", lambda docker, cid: docker.pause_container(cid)),
    ("unpause", lambda docker, cid: docker.unpause_container(cid)),
    ("update", lambda docker, cid: docker.set_restart_policy(cid, "always")),
])
def test_a_refused_action_raises_action_failed_with_dockers_message(adapter, docker, action, call):
    adapter.action_errors[action] = ActionFailed("Docker said no")

    with pytest.raises(ActionFailed, match="Docker said no"):
        call(docker, docker.container(WEB).id)


def test_a_zero_memory_limit_is_refused_because_docker_cannot_remove_a_limit(docker):
    """Docker's update treats Memory 0 as "leave unchanged" and rejects -1."""
    web_id = docker.container(WEB).id

    with pytest.raises(ActionFailed, match="can't remove a memory limit"):
        docker.set_memory_limit(web_id, "0")

    assert docker.inspect_container(web_id)["HostConfig"]["Memory"] == 0
