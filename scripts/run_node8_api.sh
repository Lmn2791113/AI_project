#!/usr/bin/env bash
# 启动 FastAPI 后台（离线，默认 127.0.0.1:8000）。
# 依赖节点 8 产物 results/node8_calibration_model.json 已生成（先跑 scripts/run_node8_dev.sh）。
#
# 用法：
#   bash scripts/run_node8_api.sh                 # 默认端口 8000
#   API_PORT=8010 bash scripts/run_node8_api.sh   # 自定义端口
set -euo pipefail

cd "$(dirname "$0")/.."

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
fi

export OFFLINE=1
export PYTHONIOENCODING=utf-8
HOST="${API_HOST:-127.0.0.1}"
PORT="${API_PORT:-8000}"

exec "$PY" -m uvicorn src.api.app:app --host "$HOST" --port "$PORT"
