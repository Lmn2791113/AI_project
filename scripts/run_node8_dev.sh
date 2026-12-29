#!/usr/bin/env bash
# 节点 8 一键入口：OFFLINE=1 下在 train 772 上训练四特征校准、在 dev 98 上选 τ 并产出 Full 指标。
# 只读 data/（含 data/raw 的官方评价脚本），只写 results/node8_*、results/predictions_full_dev.jsonl；
# 不使用 test 划分，不发起任何网络请求。
#
# 用法：
#   bash scripts/run_node8_dev.sh
#   bash scripts/run_node8_dev.sh --config configs/node8_full.json
set -euo pipefail

cd "$(dirname "$0")/.."

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
fi

export OFFLINE=1
export PYTHONHASHSEED=0
export PYTHONIOENCODING=utf-8

"$PY" src/pipeline/run_node8.py "$@"
