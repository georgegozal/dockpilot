"""Compose project / Service / Standalone container grouping, through the
Docker module's interface."""

import pytest

from src.docker_client import ActionFailed, Docker, RuntimeUnavailable
from tests.fake_docker import FakeRawAdapter


def make_docker(adapter=None):
    return Docker(None, adapter=adapter or FakeRawAdapter())


def test_containers_with_compose_labels_are_grouped_into_their_compose_project():
    grouping = make_docker().compose_grouping()

    assert [p.name for p in grouping.projects] == ["dockpilot-fixture"]
    project = grouping.projects[0]
    assert {c.name for c in project.containers} == {
        "dockpilot-fixture-app-1", "dockpilot-fixture-worker-1",
    }


def test_a_compose_projects_containers_are_grouped_by_service():
    project = make_docker().compose_grouping().projects[0]

    assert [s.name for s in project.services] == ["app", "worker"]
    assert [[c.name for c in s.containers] for s in project.services] == [
        ["dockpilot-fixture-app-1"], ["dockpilot-fixture-worker-1"],
    ]


def test_containers_without_a_compose_project_are_standalone():
    grouping = make_docker().compose_grouping()

    assert [c.name for c in grouping.standalone] == ["dockpilot-fixture-web"]


def by_name(containers, name):
    return next(c for c in containers if c["Names"] == [f"/{name}"])


def test_a_service_holds_every_container_running_it():
    adapter = FakeRawAdapter()
    by_name(adapter.container_list, "dockpilot-fixture-app-1")["Labels"][
        "com.docker.compose.service"] = "worker"

    project = make_docker(adapter).compose_grouping().projects[0]

    assert [s.name for s in project.services] == ["worker"]
    assert [c.name for c in project.services[0].containers] == [
        "dockpilot-fixture-app-1", "dockpilot-fixture-worker-1",
    ]


def test_a_container_in_a_compose_project_without_a_service_label_is_its_own_service():
    adapter = FakeRawAdapter()
    del by_name(adapter.container_list, "dockpilot-fixture-app-1")["Labels"][
        "com.docker.compose.service"]

    project = make_docker(adapter).compose_grouping().projects[0]

    assert [s.name for s in project.services] == ["dockpilot-fixture-app-1", "worker"]


def test_grouping_against_an_unreachable_daemon_raises_runtime_unavailable():
    docker = make_docker(FakeRawAdapter(running=False))

    with pytest.raises(RuntimeUnavailable):
        docker.compose_grouping()


def test_a_compose_project_is_found_by_name():
    grouping = make_docker().compose_grouping()

    assert grouping.project("dockpilot-fixture").name == "dockpilot-fixture"
    assert grouping.project("no-such-project") is None


def test_the_grouping_lists_every_container_once():
    grouping = make_docker().compose_grouping()

    assert sorted(c.name for c in grouping.containers) == [
        "dockpilot-fixture-app-1", "dockpilot-fixture-web", "dockpilot-fixture-worker-1",
    ]


def test_a_compose_project_counts_its_running_containers():
    project = make_docker().compose_grouping().project("dockpilot-fixture")

    assert project.running_count == 1  # worker runs, app has exited


def ids_of(docker, project):
    return [c.id for c in docker.compose_grouping().project(project).containers]


def test_a_group_start_runs_every_container_given():
    docker = make_docker()

    docker.start_containers(ids_of(docker, "dockpilot-fixture"))

    assert docker.compose_grouping().project("dockpilot-fixture").running_count == 2


def test_a_group_action_acts_on_the_rest_and_raises_one_error_naming_each_failure():
    docker = make_docker()
    ids = ["no-such-container", *ids_of(docker, "dockpilot-fixture"), "nor-this-one"]

    with pytest.raises(ActionFailed) as failure:
        docker.start_containers(ids)

    assert "no-such-container" in str(failure.value)
    assert "nor-this-one" in str(failure.value)
    assert docker.compose_grouping().project("dockpilot-fixture").running_count == 2


def test_a_group_action_against_an_unreachable_daemon_raises_runtime_unavailable_once():
    adapter = FakeRawAdapter()
    docker = make_docker(adapter)
    ids = ids_of(docker, "dockpilot-fixture")
    adapter.running = False

    with pytest.raises(RuntimeUnavailable):
        docker.start_containers(ids)


def test_a_group_stop_halts_every_container_given():
    docker = make_docker()

    docker.stop_containers(ids_of(docker, "dockpilot-fixture"), timeout=1)

    assert docker.compose_grouping().project("dockpilot-fixture").running_count == 0


def test_a_group_restart_leaves_every_container_given_running():
    docker = make_docker()

    docker.restart_containers(ids_of(docker, "dockpilot-fixture"), timeout=1)

    assert docker.compose_grouping().project("dockpilot-fixture").running_count == 2
