"""Image summaries, actions and prune, through the Docker module's interface."""

import pytest

from src.docker_client import ActionFailed, Docker, ImageSummary, NotFound, RuntimeUnavailable
from tests.fake_docker import FakeRawAdapter

NGINX_ID = "sha256:6769dc3a703c719c1d2756bda113659be28ae16cf0da58dd5fd823d6b9a050ea"


@pytest.fixture
def adapter():
    return FakeRawAdapter()


@pytest.fixture
def docker(adapter):
    return Docker(None, adapter=adapter)


def test_images_are_summarised_with_id_tags_size_and_created(docker):
    assert docker.images() == [ImageSummary(
        id=NGINX_ID,
        short_id="6769dc3a703c",
        tags=("nginx:1.27-alpine",),
        size=48216274,
        created=1744815031,
    )]


def untagged_image(image_id="sha256:" + "ab" * 32, size=1000):
    return {"Id": image_id, "RepoTags": ["<none>:<none>"], "RepoDigests": [],
            "Size": size, "Created": 1700000000, "ParentId": "", "Labels": None}


def test_an_untagged_image_has_no_tags(adapter, docker):
    adapter.image_list.append(untagged_image())

    assert docker.images()[-1].tags == ()


def test_intermediate_images_are_listed_only_on_request(adapter, docker):
    adapter.intermediate_image_list.append(untagged_image())

    assert len(docker.images()) == 1
    assert len(docker.images(all=True)) == 2


def test_listing_images_with_the_runtime_down_raises_runtime_unavailable(adapter, docker):
    adapter.running = False

    with pytest.raises(RuntimeUnavailable):
        docker.images()


def test_remove_image_by_tag(adapter, docker):
    adapter.image_list.append(untagged_image())
    adapter.container_list.clear()

    docker.remove_image("nginx:1.27-alpine")

    assert [i.tags for i in docker.images()] == [()]


def test_removing_an_image_a_container_uses_is_refused_with_dockers_message(docker):
    with pytest.raises(ActionFailed, match="must force"):
        docker.remove_image("nginx:1.27-alpine")


def test_force_removes_an_image_in_use(docker):
    docker.remove_image("nginx:1.27-alpine", force=True)

    assert docker.images() == []


def test_removing_an_unknown_image_is_not_found(docker):
    with pytest.raises(NotFound, match="no such image: nope"):
        docker.remove_image("nope")


def test_inspect_image_returns_dockers_details(docker):
    details = docker.inspect_image("nginx:1.27-alpine")

    assert details["Id"] == NGINX_ID
    assert details["RepoTags"] == ["nginx:1.27-alpine"]


def test_inspecting_an_unknown_image_is_not_found(docker):
    with pytest.raises(NotFound, match="no such image: nope"):
        docker.inspect_image("nope")


def test_pull_adds_the_image_and_names_the_reference_pulled(adapter, docker):
    pulled = docker.pull_image("redis")

    assert pulled == "redis:latest"
    assert "redis:latest" in {t for i in docker.images() for t in i.tags}


@pytest.mark.parametrize("reference", [
    "redis:7", "localhost:5000/team/app", "ghcr.io/org/app:1.0",
])
def test_pull_keeps_an_explicit_tag_and_registry_ports(docker, reference):
    expected = reference if reference != "localhost:5000/team/app" else reference + ":latest"

    assert docker.pull_image(reference) == expected


def test_pull_by_digest_keeps_the_digest(docker):
    reference = "redis@sha256:" + "cd" * 32

    assert docker.pull_image(reference) == reference


def test_a_pull_docker_reports_failing_mid_stream_raises_action_failed(adapter, docker):
    adapter.pull_error = "manifest for redis:nope not found: manifest unknown"

    with pytest.raises(ActionFailed, match="manifest unknown"):
        docker.pull_image("redis:nope")


def test_prune_images_removes_dangling_images_and_reports_them(adapter, docker):
    dangling_id = "sha256:" + "ab" * 32
    adapter.image_list.append(untagged_image(dangling_id, size=4096))

    result = docker.prune_images()

    assert result.deleted == (dangling_id,)
    assert result.space_reclaimed == 4096
    assert [i.id for i in docker.images()] == [NGINX_ID]


def test_prune_images_with_nothing_dangling_reports_nothing(docker):
    result = docker.prune_images()

    assert (result.deleted, result.space_reclaimed) == ((), 0)


def test_a_failed_image_prune_raises_action_failed(adapter, docker):
    adapter.action_errors["prune_images"] = ActionFailed("a prune operation is already running")

    with pytest.raises(ActionFailed, match="already running"):
        docker.prune_images()


def test_prune_images_counts_images_not_their_layers(adapter, docker):
    dangling_id = "sha256:" + "ab" * 32
    adapter.image_list.append(untagged_image(dangling_id))
    adapter.prune_layer_ids = ["sha256:" + "ef" * 32]

    assert docker.prune_images().deleted == (dangling_id,)


def test_pulling_an_unknown_repository_is_not_found_with_dockers_message(adapter, docker):
    adapter.action_errors["pull"] = NotFound("pull access denied for nope, repository does not exist")

    with pytest.raises(NotFound, match="repository does not exist"):
        docker.pull_image("nope")
