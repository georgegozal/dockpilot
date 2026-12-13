"""Compose project / Service / Standalone container grouping, through the
Docker module's interface."""

import pytest

from src.docker_client import Docker, RuntimeUnavailable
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


def test_a_compose_container_without_a_service_label_is_its_own_service():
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
