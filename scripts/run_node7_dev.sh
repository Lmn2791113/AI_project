#!/usr/bin/env bash
# 节点 7 一键入口：离线（OFFLINE=1）在 dev 98 条上跑 B1/B2/B3/P1，产出官方 kg 指标、
# 每系统 predictions、run_meta、P1 的 g/h/f trace 与耗时统计。
#
# 用法：
#   bash scripts/run_node7_dev.sh                        # 默认 configs/node7_systems.json
#   bash scripts/run_node7_dev.sh --config configs/node7_systems.json
#
# 只读 data/，只写 results/node7_*、results/predictions_{b1,b2,b3,p1}_dev.jsonl；
# 不发起任何网络请求（流水线内无网络代码，且强制 OFFLINE=1）；不使用 test 划分。
set -euo pipefail

cd "$(dirname "$0")/.."

export OFFLINE=1
export PYTHONHASHSEED=0
export PYTHONIOENCODING=utf-8

python3 src/pipeline/run_node7.py "$@"
