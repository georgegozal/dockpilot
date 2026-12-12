import json
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "docker"


def load_fixture(name: str):
    """Load one recorded Docker API JSON fixture by file stem, e.g. "containers"."""
    return json.loads((FIXTURES_DIR / f"{name}.json").read_text())


@pytest.fixture
def docker_json():
    return load_fixture
