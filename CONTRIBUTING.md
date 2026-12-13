# Contributing to DockPilot

Thanks for improving DockPilot. This project lives at **[github.com/georgegozal/dockpilot](https://github.com/georgegozal/dockpilot)** — forks and pull requests should target upstream **`main`**.

## Before you start

- **Bug fixes and small improvements** — open a pull request and say what you tested (macOS with Colima and/or Linux with Docker Engine).
- **Large features** — open an [issue](https://github.com/georgegozal/dockpilot/issues) first so direction is clear.
- **Security** — do not post exploit details in public issues; contact the maintainer privately.

## Development setup

See [README.md — Development setup](README.md#development-setup) for clone, venv, Colima on macOS, and Docker on Linux.

Quick start:

```bash
git clone https://github.com/georgegozal/dockpilot.git
cd dockpilot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

## Tests

The test suite needs neither a Docker daemon nor Qt:

```bash
pip install -r requirements-dev.txt
pytest
```

Tests run against real Docker API JSON in `tests/fixtures/docker/`. To re-record it from your own Runtime (needs `requirements.txt` and a running Runtime):

```bash
python -m scripts.record_fixtures
```

The recorder creates temporary samples and records only those: a running Standalone `nginx` container on port 8080, and a Compose project with its own network, a volume and two Services (one stopped). It also pulls `hello-world` for a pull-progress sample. Everything is removed afterwards, including the `nginx` image if the recorder had to pull it. It refuses if `hello-world` is already present, since that pull has no progress to record; pass `--pull-image` to pick another.

It blanks every environment-variable value, rewrites your home directory to `<home>` (the invoking user's, even under `sudo`), and prints a summary. **Review the files before committing.** A smoke test fails if the committed set holds anything other than the samples.

`--include-host` also records your own containers, images, volumes and networks, with their names and command lines. That is useful for local debugging, but **never commit such a recording**: this repo is public.

CI runs `pytest` on Python 3.10 and 3.13 for every push and pull request.

## Pull request workflow

1. **Fork** [georgegozal/dockpilot](https://github.com/georgegozal/dockpilot) and clone your fork.
2. Add upstream: `git remote add upstream git@github.com:georgegozal/dockpilot.git`
3. Branch from `main`, e.g. `fix/colima-socket` or `feat/compose-actions`.
4. Keep changes focused; match style in nearby files.
5. **Commit** with clear messages (see below).
6. Open a PR against **`georgegozal/dockpilot` `main`** with what changed and how you tested.

## Commit messages

Use prefixes like the existing history:

- `fix:` — bug fix  
- `feat:` — new behavior  
- `refactor:` — internal change, no user-visible change  
- `docs:` — documentation only  
- `test:` — tests and test tooling only  
- `chore:` — maintenance (build, CI, dependencies)  

## Code layout

- **`src/docker_client/`** — the Docker module: talks to the Runtime's daemon and returns structured summaries (Qt-free).
- **`src/runtime.py`** — Runtime code: socket discovery and Colima checks (Qt-free).
- **`src/workers/`** — background work (minimal Qt).
- **`src/cli/`** — terminal subcommands (`dockpilot ps`, etc.).
- **`src/ui/`** — PyQt6 panels and dialogs; `runtime_message.py` (GUI wording for a down Runtime) stays Qt-free so it is tested.
- **`main.py`** — entry point, CLI flags, `DOCKER_HOST` setup (from `src/runtime.py`).

## License

By contributing, you agree your work is licensed under **AGPL-3.0** ([LICENSE](LICENSE)).
