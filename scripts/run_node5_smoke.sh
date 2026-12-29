#!/usr/bin/env bash
# 节点 5 一键入口：离线（OFFLINE=1）跑 20 条 dev 冒烟，产出首版 Hits@1、失败分析与 run_meta。
#
# 用法：
#   bash scripts/run_node5_smoke.sh                 # 默认 configs/node5_smoke.json
#   bash scripts/run_node5_smoke.sh --config configs/node5_smoke.json
#
# 只读 data/，只写 results/first_metrics.json、results/failure_cases.md、results/run_meta.json；
# 不发起任何网络请求（流水线内无网络代码，且强制 OFFLINE=1）。
set -euo pipefail

cd "$(dirname "$0")/.."

export OFFLINE=1
export PYTHONHASHSEED=0
export PYTHONIOENCODING=utf-8

python3 src/pipeline/run_node5.py "$@"
