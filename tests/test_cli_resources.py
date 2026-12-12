"""CLI image, volume and network commands, through the real Docker module on
the fake adapter."""

import json

import pytest

from src.docker_client import ActionFailed

DATA = "dockpilot-fixture_data"
NETWORK = "dockpilot-fixture_default"


def untagged_image(image_id="sha256:" + "ab" * 32, size=512):
    return {"Id": image_id, "RepoTags": None, "RepoDigests": [],
            "Size": size, "Created": 1700000000, "ParentId": "", "Labels": None}


def test_images_lists_each_tag_with_id_and_compact_size(cli_adapter, run_cli):
    cli_adapter.image_list.append(untagged_image())

    code, out, err = run_cli(["images"])

    assert (code, err) == (0, "")
    assert out.splitlines() == [
        "REPOSITORY:TAG     IMAGE ID      SIZE",
        "nginx:1.27-alpine  6769dc3a703c  46.0MB",
        "<none>:<none>      abababababab  512B",
    ]


def test_images_all_includes_intermediate_images(cli_adapter, run_cli):
    cli_adapter.intermediate_image_list.append(untagged_image())

    assert "abababababab" not in run_cli(["images"])[1]
    assert "abababababab" in run_cli(["images", "-a"])[1]


def test_no_images(cli_adapter, run_cli):
    cli_adapter.image_list.clear()

    assert run_cli(["images"]) == (0, "No images.\n", "")


def test_volumes_lists_name_driver_and_mountpoint(cli_adapter, run_cli):
    code, out, err = run_cli(["volumes"])

    assert (code, err) == (0, "")
    assert out.splitlines() == [
        "NAME                    DRIVER  MOUNTPOINT",
        f"{DATA}  local   /mnt/big_disk/docker/volumes/dockpilot-fixture_data/_data",
    ]


def test_no_volumes(cli_adapter, run_cli):
    cli_adapter.volume_list.clear()

    assert run_cli(["volumes"]) == (0, "No volumes.\n", "")


def test_networks_lists_id_name_driver_and_scope(cli_adapter, run_cli):
    code, out, err = run_cli(["networks"])

    assert (code, err) == (0, "")
    assert out.splitlines() == [
        "NETWORK ID    NAME                       DRIVER  SCOPE",
        f"3f58079b7292  {NETWORK}  bridge  local",
    ]


def test_no_networks(cli_adapter, run_cli):
    cli_adapter.network_list.clear()

    assert run_cli(["networks"]) == (0, "No networks.\n", "")


@pytest.mark.parametrize("command", [["images"], ["volumes"], ["networks"],
                                     ["rmi", "nginx"], ["prune", "--all", "-y"],
                                     ["inspect", "x", "--type", "image"]])
def test_the_runtime_down_is_reported_with_a_non_zero_exit(cli_adapter, run_cli, command):
    cli_adapter.running = False

    code, out, err = run_cli(command)

    assert (code, out) == (1, "")
    assert err.startswith("dockpilot: Runtime not running.")


def test_pull_with_the_runtime_down_reports_it(cli_adapter, run_cli):
    cli_adapter.running = False

    code, _, err = run_cli(["pull", "redis"])

    assert code == 1
    assert err.startswith("dockpilot: Runtime not running.")


def test_pull_names_the_full_reference(cli_adapter, run_cli):
    code, out, err = run_cli(["pull", "localhost:5000/team/app"])

    assert (code, err) == (0, "")
    assert out == ("Pulling localhost:5000/team/app:latest …\n"
                   "✓  Pulled localhost:5000/team/app:latest.\n")


def test_a_failed_pull_reports_dockers_message(cli_adapter, run_cli):
    cli_adapter.pull_error = "manifest unknown"

    code, out, err = run_cli(["pull", "redis:nope"])

    assert code == 1
    assert out == "Pulling redis:nope …\n"
    assert err == "dockpilot: action failed: manifest unknown\n"


def test_rmi_removes_an_unused_image(cli_adapter, run_cli):
    cli_adapter.container_list.clear()

    assert run_cli(["rmi", "nginx:1.27-alpine"]) == (0, "✓  Removed image 'nginx:1.27-alpine'.\n", "")
    assert cli_adapter.image_list == []


def test_rmi_an_image_in_use_reports_dockers_message(cli_adapter, run_cli):
    code, out, err = run_cli(["rmi", "nginx:1.27-alpine"])

    assert (code, out) == (1, "")
    assert err.startswith("dockpilot: action failed: conflict: unable to remove repository reference")


def test_rmi_force(cli_adapter, run_cli):
    assert run_cli(["rmi", "nginx:1.27-alpine", "-f"])[0] == 0
    assert cli_adapter.image_list == []


def test_rmi_an_unknown_image(cli_adapter, run_cli):
    assert run_cli(["rmi", "nope"]) == (1, "", "dockpilot: no such image: nope\n")


@pytest.mark.parametrize("kind, ref, key, expected", [
    ("image", "nginx:1.27-alpine", "RepoTags", ["nginx:1.27-alpine"]),
    ("volume", DATA, "Name", DATA),
    ("network", NETWORK, "Name", NETWORK),
])
def test_inspect_prints_the_resources_details_as_json(cli_adapter, run_cli, kind, ref, key, expected):
    code, out, err = run_cli(["inspect", ref, "--type", kind])

    assert (code, err) == (0, "")
    assert json.loads(out)[key] == expected


@pytest.mark.parametrize("kind", ["image", "volume", "network"])
def test_inspect_an_unknown_resource(cli_adapter, run_cli, kind):
    assert run_cli(["inspect", "nope", "--type", kind]) == (1, "", f"dockpilot: no such {kind}: nope\n")


def test_prune_all_prunes_every_kind(cli_adapter, run_cli):
    cli_adapter.image_list.append(untagged_image(size=2048))
    cli_adapter.network_list[0]["Containers"] = {"a": {}}
    cli_adapter.prune_space_reclaimed = 1024

    code, out, err = run_cli(["prune", "--all", "-y"])

    assert (code, err) == (0, "")
    assert out.splitlines() == [
        "✓  Pruned 1 containers (1.0KB reclaimed).",
        "✓  Pruned 1 images (2.0KB reclaimed).",
        "✓  Pruned 1 volumes (1.0KB reclaimed).",
        "✓  Pruned 0 networks (0B reclaimed).",
    ]
    assert cli_adapter.volume_list == []
    assert [n["Name"] for n in cli_adapter.network_list] == [NETWORK]


@pytest.mark.parametrize("flag, expected", [
    ("--images", "✓  Pruned 0 images (0B reclaimed).\n"),
    ("--volumes", "✓  Pruned 1 volumes (0B reclaimed).\n"),
    ("--networks", "✓  Pruned 1 networks (0B reclaimed).\n"),
])
def test_prune_one_kind_leaves_containers_alone(cli_adapter, run_cli, flag, expected):
    containers_before = len(cli_adapter.container_list)

    assert run_cli(["prune", flag, "-y"]) == (0, expected, "")
    assert len(cli_adapter.container_list) == containers_before


def test_prune_asks_first_and_can_be_aborted(cli_adapter, run_cli, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "n")

    assert run_cli(["prune", "--volumes"]) == (0, "Aborted.\n", "")
    assert len(cli_adapter.volume_list) == 1


def test_a_failed_volume_prune_reports_dockers_message(cli_adapter, run_cli):
    cli_adapter.action_errors["prune_volumes"] = ActionFailed("a prune operation is already running")

    code, _, err = run_cli(["prune", "--volumes", "-y"])

    assert code == 1
    assert err == "dockpilot: action failed: a prune operation is already running\n"
