"""Only the Docker module talks to the daemon; only Runtime code finds its socket."""

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCKER_MODULE = REPO_ROOT / "src" / "docker_client"
RUNTIME = REPO_ROOT / "src" / "runtime.py"

# The fixture recorder is the one exception: it records the daemon's raw JSON,
# which by design the Docker module never hands out.
SDK_EXCEPTIONS = {REPO_ROOT / "scripts" / "record_fixtures.py"}


def app_sources() -> list[Path]:
    """DockPilot's own code: everything a user runs, plus the dev scripts."""
    return [REPO_ROOT / "main.py", *sorted((REPO_ROOT / "src").rglob("*.py")),
            *sorted((REPO_ROOT / "scripts").rglob("*.py"))]


def imported_modules(path: Path) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.add(node.module)
    return modules


def imports_docker_sdk(path: Path) -> bool:
    return any(m == "docker" or m.startswith("docker.") for m in imported_modules(path))


def socket_path_pieces_in(path: Path) -> set[str]:
    """Which of the Colima socket path's telltale pieces ``path`` mentions."""
    text = path.read_text()
    return {w for w in ("docker.sock", ".colima") if w in text}


def repo_relative(paths) -> list[str]:
    return [str(p.relative_to(REPO_ROOT)) for p in paths]


def test_only_the_docker_module_imports_the_docker_sdk():
    offenders = [p for p in app_sources()
                 if DOCKER_MODULE not in p.parents and p not in SDK_EXCEPTIONS
                 and imports_docker_sdk(p)]

    assert repo_relative(offenders) == []


def test_the_guard_sees_the_docker_modules_own_sdk_import():
    assert imports_docker_sdk(DOCKER_MODULE / "adapter.py")


def test_only_runtime_code_knows_where_colimas_socket_lives():
    offenders = [p for p in app_sources()
                 if p != RUNTIME and {"docker.sock", ".colima"} <= socket_path_pieces_in(p)]

    assert repo_relative(offenders) == []


def test_the_old_pass_through_client_is_gone():
    import src.docker_client as docker_module

    assert not hasattr(docker_module, "DockerClient")
    assert not (DOCKER_MODULE / "_legacy.py").exists()
