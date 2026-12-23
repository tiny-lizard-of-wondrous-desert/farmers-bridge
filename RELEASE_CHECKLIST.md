# Release checklist

## Automated checks

- [ ] `uv sync --all-extras` succeeds on a clean environment.
- [x] `python -m pytest -q` passes locally (54 tests in this working copy).
- [ ] `uv run pytest` passes after syncing the lockfile with the supported Python interpreter.
- [ ] `uv run ruff check .` passes.
- [ ] `uv run ruff format --check .` passes.
- [ ] `uv run tox` passes all configured environments.

## Feature checks against the README

- [x] Descriptive player colors with legacy color compatibility.
- [x] Mobile Hand/Game Mat checkboxes support either or both panels.
- [x] Card selection displays the selected card, supports clear/swap before Submit, and keeps illegal cards visible but disabled.
- [x] Reconnect to an active online room using the existing room code and player credentials.
- [x] Local physical-card score entry and local Pygame pass-and-play are available through the same initial Create a lobby flow as online play.
- [x] Local score-entry rooms use host-reviewed bid and trick phases and preserve completed-game history.
- [x] Local Pygame lobby games can resume from the shared local checkpoint and save completed results to player history.

## Manual and data checks

- [ ] Pygame tested manually on Windows/macOS/Linux.
- [ ] Pygame launched from the local Streamlit lobby and early window-close/resume tested on Windows.
- [ ] CSV migration tested against a copy of real historical data (automated migration tests use temporary fixtures).
- [ ] Game completion and early window-close behavior verified in a real Pygame session.
- [x] README, CHANGELOG and CONTRIBUTING updated for the current interfaces and dependencies.
- [ ] Online mode security, authentication and persistent database reviewed before public deployment.

## Current environment notes

The source tests and Python compilation pass in the provided environment. The attached `.python-version`
requests Python 3.12, which is not installed in this environment; its installed uv is also older than
the project's `uv>=0.13.10` development requirement. Network access to PyPI was unavailable, so the
lockfile could not be regenerated here and Ruff/tox/Streamlit/Pygame browser or GUI checks were not
claimed as passing. Run `uv lock` and `uv sync --all-extras` locally with Python 3.12 and uv 0.13.10+
before release.
