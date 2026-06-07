# Contributing to claude-team-dashboard

Thank you for your interest in contributing. This document covers how to set up a development environment, run tests, and submit changes.

## Development Setup

### 1. Clone and bootstrap

```bash
git clone https://github.com/xingcheng4237/claude-team-dashboard.git
cd claude-team-dashboard
./setup.sh
```

`setup.sh` creates a Python 3.11 virtualenv, installs all dependencies, and copies `.env.example` to `.env`.

### 2. Configure your environment

Edit `.env` and set `ANTHROPIC_ADMIN_KEY` to an Admin API key from [console.anthropic.com](https://console.anthropic.com). All other variables are optional — the dashboard runs without them.

### 3. Install pre-commit hooks

```bash
pre-commit install
```

This enables secret scanning (`detect-secrets`) and standard file hygiene checks before each commit. It prevents accidental key commits.

### 4. Run the app

```bash
streamlit run app.py
# Open http://localhost:8501
```

## Running Tests

Tests do not require an API key. The full suite runs in CI on every push and PR.

```bash
# Run all unit tests
python3 -m pytest tests/ -q

# Run with coverage (must stay above 70%)
python3 -m pytest tests/ --cov=lib --cov-report=term-missing -q

# Run live API smoke tests (opt-in — hits the real Anthropic API)
RUN_LIVE_TESTS=1 python3 -m pytest tests/ -q
```

Tests live in `tests/test_dashboard.py`. When adding new functionality, add a corresponding test class alongside it.

## Code Style

- Match the existing style — no reformatting of untouched lines
- Functions and variables: `snake_case`
- Keep page modules thin: push logic into `lib/` functions, keep pages as render-only wrappers
- New `lib/` modules should be importable without Streamlit running (no top-level `st.*` calls outside of `@st.cache_data` decorators)
- All API calls go through `lib/admin_api.py` or `lib/claude_code_api.py` — do not add `httpx` calls directly in pages
- Cost values from the API are in **cents** — divide by 100 before displaying as USD

## Branch and PR Workflow

1. Fork the repository and create a feature branch from `main`:
   ```bash
   git checkout -b feat/my-feature
   ```

2. Make your changes. Commit messages should be concise and in the imperative mood (e.g. `add BigQuery export retry logic`, `fix cache ROI calculation for haiku models`).

3. Ensure tests pass and coverage does not drop:
   ```bash
   python3 -m pytest tests/ --cov=lib --cov-fail-under=70 -q
   ```

4. Push and open a pull request against `main`. The CI workflow will run automatically.

5. PRs require a clear description of what changed and why. Include steps to manually verify the change if it touches UI or API behaviour.

## Adding a New Page

1. Create `pages/NN_my_page.py` following the existing numbering convention.
2. Keep data-fetching calls at the top of the function, guarded by `if not admin_key: st.info(...)`.
3. Use `lib/theme.py` (`inject_css`, `chart_layout`) for visual consistency.
4. Register any new settings in `lib/settings.py` with a sensible default.

## Adding a New Export Integration

1. Add the integration function in `lib/exports.py` (for file-based exports) or `lib/warehouse.py` (for database destinations).
2. Make the integration's dependencies optional — guard the import with a `try/except ImportError` and surface a clear `st.warning` if the package is missing.
3. Wire the configuration into `pages/8_settings.py` and document the required env vars in `.env.example`.

## Security

- Never commit `.env` or any file containing real API keys, passwords, or tokens.
- If you accidentally commit a secret, rotate the credential immediately and force-push to remove it from history — but contact the maintainers first.
- The `.detect-secrets.baseline` file tracks known-clean state. If you add a legitimate placeholder value that triggers the scanner, update the baseline:
  ```bash
  detect-secrets scan --update .detect-secrets.baseline
  ```

## Reporting Issues

Use the GitHub issue templates:
- **Bug report** — include steps to reproduce, expected vs actual behaviour, and your Python/Streamlit versions.
- **Feature request** — describe the use case, not just the implementation.

Before opening an issue, search existing issues to avoid duplicates.

## Using Claude Code

This project includes a `CLAUDE.md` with full codebase context. If you use Claude Code for development, it will read this file automatically and understand the project conventions, API quirks, and architecture without additional prompting.

```bash
claude    # Start Claude Code in the project root
```

## License

By contributing, you agree that your contributions will be licensed under the [Apache-2.0 License](LICENSE).
