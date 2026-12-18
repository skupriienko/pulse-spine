# Contributing to pulse-spine

1. Fork the repository and create a feature branch from `main`.
2. Install dev dependencies: `pip install -e ".[dev]"`.
3. Run checks before opening a PR:
   - `pytest`
   - `ruff check src tests examples`
   - `mypy src`
4. Keep zero mandatory runtime dependencies (`dependencies = []`).
