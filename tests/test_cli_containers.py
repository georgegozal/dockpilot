"""CLI container commands, through the real Docker module on the fake adapter."""

import json

import pytest

from src.docker_client import ActionFailed

APP = "dockpilot-fixture-app-1"
WEB = "dockpilot-fixture-web"


def state_of(adapter, name):
    return next(c["State"] for c in adapter.container_list if c["Names"] == [f"/{name}"])


def test_start_by_partial_name(cli_adapter, run_cli):
    code, out, err = run_cli(["start", "app"])

    assert (code, out, err) == (0, f"✓  Started '{APP}'.\n", "")
    assert state_of(cli_adapter, APP) == "running"


def test_an_ambiguous_reference_names_every_candidate_and_exits_non_zero(cli_adapter, run_cli):
    code, out, err = run_cli(["start", "fixture"])

    assert code == 1
    assert out == ""
    assert err.startswith("dockpilot: ambiguous reference 'fixture': matches ")
    for candidate in (f"{WEB} (85d8abb928ad)", f"{APP} (f31c350e3aee)",
                      "dockpilot-fixture-worker-1 (f71b6f427e32)"):
        assert candidate in err


def test_an_unknown_reference_says_no_such_container(cli_adapter, run_cli):
    code, out, err = run_cli(["stop", "nope"])

    assert (code, out, err) == (1, "", "dockpilot: no such container: nope\n")


def test_a_refused_action_reports_dockers_message(cli_adapter, run_cli):
    cli_adapter.action_errors["start"] = ActionFailed("port is already allocated")

    code, out, err = run_cli(["start", "app"])

    assert (code, out) == (1, "")
    assert err == "dockpilot: action failed: port is already allocated\n"


def test_an_action_with_the_runtime_down_reports_it(cli_adapter, run_cli):
    cli_adapter.running = False

    code, out, err = run_cli(["start", "app"])

    assert (code, out) == (1, "")
    assert err.startswith("dockpilot: Runtime not running.")


def test_stop(cli_adapter, run_cli):
    code, out, _ = run_cli(["stop", "web", "-t", "1"])

    assert (code, out) == (0, f"✓  Stopped '{WEB}'.\n")
    assert state_of(cli_adapter, WEB) == "exited"


def test_restart(cli_adapter, run_cli):
    code, out, _ = run_cli(["restart", "app"])

    assert (code, out) == (0, f"✓  Restarted '{APP}'.\n")
    assert state_of(cli_adapter, APP) == "running"


def test_rm_removes_a_stopped_container(cli_adapter, run_cli):
    code, out, _ = run_cli(["rm", "app"])

    assert (code, out) == (0, f"✓  Removed '{APP}'.\n")
    assert APP not in json.dumps(cli_adapter.container_list)


def test_rm_refuses_a_running_container_without_force(cli_adapter, run_cli):
    code, out, err = run_cli(["rm", "web"])

    assert (code, out) == (1, "")
    assert err == f"dockpilot: container '{WEB}' is running. Use -f/--force to remove anyway.\n"
    assert state_of(cli_adapter, WEB) == "running"


def test_rm_force_removes_a_running_container(cli_adapter, run_cli):
    code, out, _ = run_cli(["rm", "web", "-f"])

    assert (code, out) == (0, f"✓  Removed '{WEB}'.\n")
    assert WEB not in json.dumps(cli_adapter.container_list)


def test_rename(cli_adapter, run_cli):
    code, out, _ = run_cli(["rename", "app", "renamed-app"])

    assert (code, out) == (0, f"✓  Renamed '{APP}' → 'renamed-app'.\n")
    assert state_of(cli_adapter, "renamed-app") == "exited"


def test_rename_to_a_taken_name_reports_dockers_conflict(cli_adapter, run_cli):
    code, out, err = run_cli(["rename", "app", WEB])

    assert (code, out) == (1, "")
    assert err.startswith(f'dockpilot: action failed: Conflict. The container name "/{WEB}"')


def inspect_json(run_cli, ref):
    code, out, err = run_cli(["inspect", ref])
    assert (code, err) == (0, "")
    return json.loads(out)


def test_restart_policy(cli_adapter, run_cli):
    code, out, _ = run_cli(["restart-policy", "web", "on-failure", "--max-retry", "5"])

    assert (code, out) == (
        0, f"✓  Restart policy for '{WEB}' set to 'on-failure' (max retries: 5).\n",
    )
    assert inspect_json(run_cli, "web")["HostConfig"]["RestartPolicy"] == {
        "Name": "on-failure", "MaximumRetryCount": 5,
    }


def test_mem_sets_the_memory_limit(cli_adapter, run_cli):
    code, out, _ = run_cli(["mem", "web", "512M"])

    assert (code, out) == (0, f"✓  Memory limit for '{WEB}' set to 512m.\n")
    assert inspect_json(run_cli, "web")["HostConfig"]["Memory"] == 512 * 1024 ** 2


def test_mem_with_a_malformed_limit_fails(cli_adapter, run_cli):
    code, out, err = run_cli(["mem", "web", "lots"])

    assert (code, out) == (1, "")
    assert err.startswith("dockpilot: action failed: invalid memory limit 'lots'")


def test_inspect_prints_the_containers_details_as_json(cli_adapter, run_cli):
    details = inspect_json(run_cli, "web")

    assert details["Name"] == f"/{WEB}"
    assert details["Id"].startswith("85d8abb928ad")


def test_inspect_an_unknown_container_says_no_such_container(cli_adapter, run_cli):
    code, out, err = run_cli(["inspect", "nope"])

    assert (code, out, err) == (1, "", "dockpilot: no such container: nope\n")


def test_prune_removes_stopped_containers(cli_adapter, run_cli):
    cli_adapter.prune_space_reclaimed = 2048

    code, out, _ = run_cli(["prune", "-y"])

    assert (code, out) == (0, "✓  Pruned 1 containers (2.0KB reclaimed).\n")
    assert APP not in json.dumps(cli_adapter.container_list)


def test_a_failed_prune_reports_dockers_message(cli_adapter, run_cli):
    cli_adapter.action_errors["prune"] = ActionFailed("a prune operation is already running")

    code, _, err = run_cli(["prune", "--containers", "-y"])

    assert code == 1
    assert err == "dockpilot: action failed: a prune operation is already running\n"


def test_mem_zero_explains_that_docker_cannot_remove_a_limit(cli_adapter, run_cli):
    code, out, err = run_cli(["mem", "web", "0"])

    assert (code, out) == (1, "")
    assert err.startswith("dockpilot: action failed: Docker can't remove a memory limit")


def test_mem_help_does_not_promise_that_zero_removes_the_limit(run_cli):
    _, out, _ = run_cli(["mem", "-h"])

    assert "removes" not in out


@pytest.mark.parametrize("command", ["logs", "stats"])
def test_commands_still_on_the_old_client_report_the_runtime_down_the_same_way(
        cli_adapter, run_cli, command):
    code, out, err = run_cli([command, "web"])

    assert (code, out) == (1, "")
    assert err.startswith("dockpilot: Runtime not running.")
