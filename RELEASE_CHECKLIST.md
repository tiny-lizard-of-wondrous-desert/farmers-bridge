# Release checklist

- [x] Local physical-card score entry and local Pygame pass-and-play are available through the same initial Create a lobby flow as online play.

## Current environment notes

The source tests and Python compilation pass in the provided environment. The attached `.python-version`
requests Python 3.12, which is not installed in this environment; its installed uv is also older than
the project's `uv>=0.13.10` development requirement. Network access to PyPI was unavailable, so the
lockfile could not be regenerated here and Ruff/tox/Streamlit/Pygame browser or GUI checks were not
claimed as passing. Run `uv lock` and `uv sync --all-extras` locally with Python 3.12 and uv 0.13.10+
before release.
