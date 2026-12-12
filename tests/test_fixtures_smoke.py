"""The recorded fixture set covers the cases later tests depend on."""

from scripts.record_fixtures import ENV_PLACEHOLDER, SAMPLE_LABEL

COMPOSE_PROJECT = "com.docker.compose.project"


def test_fixture_set_covers_the_container_shapes_we_need(docker_json):
    containers = docker_json("containers")

    def has_project(c):
        return COMPOSE_PROJECT in (c.get("Labels") or {})

    assert any(has_project(c) for c in containers), "no Compose project container"
    assert any(not has_project(c) for c in containers), "no Standalone container"
    assert any(p.get("PublicPort") for c in containers for p in c.get("Ports") or []), \
        "no container with published ports"
    assert any(c["State"] == "exited" for c in containers), "no stopped container"


def test_every_listed_container_has_an_inspect_record(docker_json):
    listed = {c["Id"] for c in docker_json("containers")}
    inspected = {c["Id"] for c in docker_json("containers_inspect")}

    assert listed == inspected


def test_other_resources_and_streams_are_recorded(docker_json):
    assert docker_json("images")
    assert docker_json("volumes")["Volumes"]
    assert docker_json("networks")
    assert "cpu_stats" in docker_json("stats")["stats"]
    assert any("progressDetail" in e for e in docker_json("pull_progress")["events"])
    assert docker_json("logs")["lines"]


def test_no_environment_variable_value_is_committed(docker_json):
    for record in docker_json("containers_inspect"):
        for entry in record["Config"].get("Env") or []:
            assert entry.endswith("=" + ENV_PLACEHOLDER), entry


def test_fixture_set_holds_only_the_recorders_own_samples(docker_json):
    """Nothing from the recording machine (project names, command lines) is committed."""
    def is_sample(resource):
        return SAMPLE_LABEL in (resource.get("Labels") or {})

    assert all(is_sample(c) for c in docker_json("containers"))
    assert all(is_sample(v) for v in docker_json("volumes")["Volumes"])
    assert all(is_sample(n) for n in docker_json("networks"))
    used_images = {c["ImageID"] for c in docker_json("containers")}
    assert all(i["Id"] in used_images for i in docker_json("images"))


def test_sample_compose_project_has_two_services_and_its_own_network(docker_json):
    labels = [c.get("Labels") or {} for c in docker_json("containers")]
    services = {l["com.docker.compose.service"] for l in labels if COMPOSE_PROJECT in l}
    project_networks = [n for n in docker_json("networks") if COMPOSE_PROJECT in (n.get("Labels") or {})]

    assert len(services) >= 2
    assert project_networks
