from scripts.record_fixtures import sanitize, user_home

HOME = "/home/alice"


def test_env_values_are_blanked_but_keys_kept():
    data = {"Config": {"Env": ["PATH=/usr/bin", "DB_PASSWORD=hunter2", "EMPTY="]}}

    assert sanitize(data, HOME) == {
        "Config": {"Env": ["PATH=***", "DB_PASSWORD=***", "EMPTY=***"]}
    }


def test_home_paths_in_values_are_rewritten_and_labels_kept():
    data = {
        "Labels": {
            "com.docker.compose.project": "shop",
            "com.docker.compose.project.working_dir": "/home/alice/code/shop",
            "com.docker.compose.project.config_files": "/home/alice/code/shop/compose.yml",
        },
        "Mounts": [{"Source": "/home/alice/data", "Destination": "/data"}],
        "LogPath": "/var/lib/docker/x.log",
    }

    assert sanitize(data, HOME) == {
        "Labels": {
            "com.docker.compose.project": "shop",
            "com.docker.compose.project.working_dir": "<home>/code/shop",
            "com.docker.compose.project.config_files": "<home>/code/shop/compose.yml",
        },
        "Mounts": [{"Source": "<home>/data", "Destination": "/data"}],
        "LogPath": "/var/lib/docker/x.log",
    }


def test_home_paths_in_keys_are_rewritten():
    data = {"Volumes": {"/home/alice/data:/data": {}}}

    assert sanitize(data, HOME) == {"Volumes": {"<home>/data:/data": {}}}


def test_only_the_home_directory_itself_is_rewritten():
    data = ["/home/alice", "/home/alice2/x", "cd /home/alice && ls"]

    assert sanitize(data, HOME) == ["<home>", "/home/alice2/x", "cd <home> && ls"]


def test_logs_lines_are_rewritten_too():
    assert sanitize("reading /home/alice/.env", HOME) == "reading <home>/.env"


def test_pass_through_env_entries_without_a_value_are_left_alone():
    data = {"Env": ["TERM", "TOKEN=abc"]}

    assert sanitize(data, HOME) == {"Env": ["TERM", "TOKEN=***"]}


def test_home_is_the_invoking_users_under_sudo():
    environ = {"SUDO_USER": "root", "HOME": "/elsewhere"}

    assert user_home(environ) == "/root"


def test_home_comes_from_the_environment_otherwise():
    assert user_home({"HOME": "/home/alice"}) == "/home/alice"
