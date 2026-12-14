#!/bin/sh
# Run from NASDAQ using the project virtual environment and synthetic fixtures only.
set -eu
cd "$(dirname "$0")/.."
: "${LAB_LLM_URL:=http://127.0.0.1:1234/v1}"
exec env -i PATH="$PWD/.venv/bin:/usr/bin:/bin" HOME="$(mktemp -d)" \
    PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1 DATABASE_URL=sqlite:// \
    LAB_LLM_URL="$LAB_LLM_URL" .venv/bin/python -m uvicorn demo.lab:app \
    --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
