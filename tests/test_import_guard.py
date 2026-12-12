"""The Docker module and the whole CLI stay Qt-free."""

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def qt_imports_attempted_by(code: str) -> list[str]:
    """Run ``code`` in a fresh interpreter and report any PyQt import attempt.

    A meta-path hook records attempts, so this fails whether or not PyQt6 is
    installed where the tests run.
    """
    script = textwrap.dedent("""
        import contextlib
        import io
        import sys

        attempted = []

        class QtTripwire:
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0].startswith("PyQt"):
                    attempted.append(name)
                return None

        sys.meta_path.insert(0, QtTripwire())
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                exec(compile(sys.argv[1], "<guarded>", "exec"))
        except ImportError:
            if not attempted:
                raise
        print("\\n".join(sorted(set(attempted))))
    """)
    result = subprocess.run(
        [sys.executable, "-c", script, textwrap.dedent(code)],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    )
    return result.stdout.split()


def test_importing_the_docker_module_does_not_load_qt():
    assert qt_imports_attempted_by("import src.docker_client") == []


def test_importing_the_cli_does_not_load_qt():
    assert qt_imports_attempted_by("""
        import src.cli.app
        import src.cli.commands
    """) == []


@pytest.mark.parametrize("argv", [
    ["ps", "-a"],
    ["stats", "web"],
    ["logs", "web", "--tail", "5"],
    ["pull", "hello-world"],
    ["inspect", "web"],
    ["status"],
], ids=lambda argv: argv[0])
def test_running_a_cli_command_does_not_load_qt(argv):
    code = f"""
        from src.cli.app import cli_main
        import src.docker_client.client as client
        from tests.fake_docker import FakeRawAdapter

        client.SdkRawAdapter = lambda socket_address: FakeRawAdapter()
        cli_main({argv!r})
    """

    assert qt_imports_attempted_by(code) == []


def test_the_guard_catches_a_qt_import_through_the_workers():
    assert qt_imports_attempted_by("import src.workers.stats_worker") != []


def test_the_dockpilot_entry_point_runs_a_cli_command_without_qt():
    code = """
        import sys
        import src.docker_client.client as client
        from tests.fake_docker import FakeRawAdapter

        client.SdkRawAdapter = lambda socket_address: FakeRawAdapter()
        sys.argv = ["dockpilot", "stats", "web"]
        import main
        main.main()
    """

    assert qt_imports_attempted_by(code) == []
