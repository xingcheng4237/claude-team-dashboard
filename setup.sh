#!/usr/bin/env bash
set -euo pipefail

# claude-team-dashboard — First-time setup
# Usage: ./setup.sh
#
# Creates a Python virtualenv, installs all dependencies, and copies
# .env.example to .env if it does not already exist.

echo "=== claude-team-dashboard Setup ==="
echo ""

# Check prerequisites
command -v python3 >/dev/null 2>&1 || { echo "Error: python3 is required. Install Python 3.11+ from https://python.org"; exit 1; }
command -v pip >/dev/null 2>&1 || { echo "Error: pip is required. It is usually bundled with Python 3.11+."; exit 1; }

# Verify Python version is 3.11+
PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PYTHON_MAJOR=$(echo "$PYTHON_VERSION" | cut -d. -f1)
PYTHON_MINOR=$(echo "$PYTHON_VERSION" | cut -d. -f2)
if [ "$PYTHON_MAJOR" -lt 3 ] || { [ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 11 ]; }; then
  echo "Error: Python 3.11+ is required (found $PYTHON_VERSION)."
  exit 1
fi
echo "Python $PYTHON_VERSION detected."

# Create virtualenv if it does not exist
VENV_DIR=".venv"
if [ ! -d "$VENV_DIR" ]; then
  echo "Creating virtualenv in $VENV_DIR..."
  python3 -m venv "$VENV_DIR"
else
  echo "Virtualenv $VENV_DIR already exists, skipping creation."
fi

# Activate virtualenv
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

# Upgrade pip silently
pip install --upgrade pip --quiet

# Install main dependencies
echo "Installing dependencies from requirements.txt..."
pip install -r requirements.txt --quiet

# Install dev dependencies
echo "Installing dev dependencies from requirements-dev.txt..."
pip install -r requirements-dev.txt --quiet

# Copy .env.example to .env if not already present
if [ ! -f .env ]; then
  cp .env.example .env
  echo ""
  echo "Created .env from .env.example."
  echo "  --> Edit .env and set ANTHROPIC_ADMIN_KEY before running the app."
else
  echo ".env already exists, skipping copy."
fi

echo ""
echo "=== Setup complete! ==="
echo ""
echo "Next steps:"
echo "  1. Activate the virtualenv:  source .venv/bin/activate"
echo "  2. Edit .env and set ANTHROPIC_ADMIN_KEY (required)"
echo "  3. Start the dashboard:      streamlit run app.py"
echo "  4. Open:                     http://localhost:8501"
echo "  5. Install pre-commit hooks: pre-commit install"
echo ""
echo "Run tests (no API key needed):"
echo "  python3 -m pytest tests/ -q"
echo ""
echo "Using Claude Code? CLAUDE.md has all the context."
