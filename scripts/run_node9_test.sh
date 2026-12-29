#!/usr/bin/env bash
# 节点 9：test 220 一次性正式评价（B0—B3、P1、Full、Abl-1、Abl-2），离线运行。
# 开跑前要求工作区干净并由人工确认；脚本自身不上网、不改冻结模型/τ。
#
# 用法：
#   bash scripts/run_node9_test.sh
#   bash scripts/run_node9_test.sh --split dev --out-dir <TMP>/node9_dev   # 仅代码自检，不评价 test
set -euo pipefail

cd "$(dirname "$0")/.."

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
fi

export OFFLINE=1
export PYTHONHASHSEED=0
export PYTHONIOENCODING=utf-8

"$PY" src/pipeline/run_node9.py "$@"
