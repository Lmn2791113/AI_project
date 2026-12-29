#!/usr/bin/env bash
# 启动 Streamlit 前端（默认 127.0.0.1:8501），通过 HTTP 调用 FastAPI 后台。
#
# 用法：
#   bash scripts/run_streamlit.sh                 # 后台默认 http://127.0.0.1:8000
#   API_BASE_URL=http://127.0.0.1:8010 STREAMLIT_PORT=8502 bash scripts/run_streamlit.sh
set -euo pipefail

cd "$(dirname "$0")/.."

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
fi

export API_BASE_URL="${API_BASE_URL:-http://127.0.0.1:8000}"
PORT="${STREAMLIT_PORT:-8501}"

exec "$PY" -m streamlit run frontend/streamlit_app.py \
  --server.address 127.0.0.1 --server.port "$PORT" --server.headless true
