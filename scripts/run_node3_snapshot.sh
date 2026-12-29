#!/usr/bin/env bash
# 节点 3 一键入口：dry-run（5 个种子样例）→ 三划分全量抓取 → 快照自检。
# 用法：
#   bash scripts/run_node3_snapshot.sh            # 在线：probe 5 → 全量 → 自检
#   bash scripts/run_node3_snapshot.sh --offline  # 离线：不发任何请求，仅用 cache 重生成快照与 manifest
# 说明：抓取为幂等操作；重复执行会用 data/snapshot/cache/ 命中已成功种子、只补抓失败种子，
#       并整体重写该划分文件（plan_spec S3.2“补抓后整体重跑该划分”）。
#       --offline 下若有种子缺缓存则直接失败退出（不会静默产出残缺快照）。
set -euo pipefail

cd "$(dirname "$0")/.."

if [ "${1:-}" = "--offline" ]; then
  echo "== 离线重组装（--offline）：跳过 stats 与标签补抓，fetch_log 不新增记录 =="
  python3 src/snapshot/fetch_subgraph.py --split all --offline
  echo "== 自检 =="
  python3 src/snapshot/verify_snapshot.py
  echo "离线重组装完成：data/snapshot/{dev,test,train}.jsonl、manifest.json"
  exit 0
fi

echo "== 1/3 dry-run：请求计划 + 实抓 5 个种子确认字段 =="
python3 src/snapshot/fetch_subgraph.py --probe 5

echo "== 2/3 全量抓取：dev → test → train（1—2 跳，QPS<=1）=="
python3 src/snapshot/fetch_subgraph.py --split all

echo "== 3/3 自检：条数/唯一性/字段/manifest/断网可读/请求间隔 =="
python3 src/snapshot/verify_snapshot.py

echo "节点 3 完成：data/snapshot/{dev,test,train}.jsonl、manifest.json、labels.jsonl、fetch_log.jsonl"
