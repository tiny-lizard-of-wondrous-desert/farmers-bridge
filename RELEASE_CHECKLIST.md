# Release checklist

## Feature checks against the README

- [x] Mobile Hand/Game Mat checkboxes support either or both panels.

## Manual and data checks

- [ ] Pygame tested manually on Windows/macOS/Linux.
- [ ] Pygame launched from the local Streamlit lobby and early window-close/resume tested on Windows.
- [ ] CSV migration tested against a copy of real historical data (automated migration tests use temporary fixtures).
- [ ] Game completion and early window-close behavior verified in a real Pygame session.
- [ ] Online mode security, authentication and persistent database reviewed before public deployment.

## Current environment notes

The source tests and Python compilation pass in the provided environment. The attached `.python-version`
requests Python 3.12, which is not installed in this environment; its installed uv is also older than
the project's `uv>=0.13.10` development requirement. Network access to PyPI was unavailable, so the
lockfile could not be regenerated here and Ruff/tox/Streamlit/Pygame browser or GUI checks were not
claimed as passing. Run `uv lock` and `uv sync --all-extras` locally with Python 3.12 and uv 0.13.10+
before release.
