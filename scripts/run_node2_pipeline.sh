#!/usr/bin/env bash
# 节点 2 一键入口：下载原始数据 → 五条件筛选 → 表 1 统计与自测。
# 用法：在仓库根目录执行 bash scripts/run_node2_pipeline.sh
set -euo pipefail

cd "$(dirname "$0")/.."

python3 src/data/download_mintaka.py
python3 src/data/filter_mintaka.py

echo "节点 2 完成：data/processed/*.jsonl、data/processed/ids/*.txt、results/table1_stats.{json,md}、data/README.md"
