#!/usr/bin/env python3
"""评价：kg 口径 Hits@1/EM/F1 的自实现部分、金标归一化、失败分类。

主指标由 `official_metrics.py` 调用官方 `data/raw/mintaka/evaluate.py` 计算；
本模块同时保留一份自实现口径用于对账（config.evaluation.normalize / multi_answer 控制开关）：

  - Hits@1：预测 top1 QID 与金标 `answer_qids` 比较；multi_answer=any 时任一命中即算命中，
    multi_answer=exact_set 时要求归一集合完全相等；
  - 归一化：normalize=strip_upper 时去全部空白后转大写，normalize=none 时原样比较；
  - 答案字段只在本模块与 official_metrics 中出现，预测链路不接触。
"""

from typing import List, Optional, Sequence

FAIL_HIT = "hit"
FAIL_NO_SUBGRAPH = "no_subgraph"
FAIL_CAP_DROPPED = "cap_dropped"
FAIL_POOL_EXCLUDED = "pool_excluded"
FAIL_TRUNCATED = "truncated"
FAIL_BEYOND_2HOP = "beyond_2hop_or_nontruthy"
FAIL_IN_NODES_NOT_ON_PATH = "in_nodes_not_on_path"
FAIL_RANKING = "ranking_error"
FAIL_OTHER = "other"

FAILURE_LABELS = {
    FAIL_HIT: "命中",
    FAIL_NO_SUBGRAPH: "无子图",
    FAIL_CAP_DROPPED: "候选上限丢弃",
    FAIL_POOL_EXCLUDED: "答案池排除（无 2 跳路径）",
    FAIL_TRUNCATED: "快照截断",
    FAIL_BEYOND_2HOP: "超出 2 跳或非 truthy",
    FAIL_IN_NODES_NOT_ON_PATH: "在节点集但不在路径",
    FAIL_RANKING: "排序错",
    FAIL_OTHER: "其他",
}

# 报告与归因顺序（互斥）
FAILURE_ORDER = [
    FAIL_NO_SUBGRAPH,
    FAIL_CAP_DROPPED,
    FAIL_POOL_EXCLUDED,
    FAIL_TRUNCATED,
    FAIL_BEYOND_2HOP,
    FAIL_IN_NODES_NOT_ON_PATH,
    FAIL_RANKING,
    FAIL_OTHER,
]

TRUNCATED_TYPES = {"rows", "neighbors", "both"}


def normalize_qid(value: str, mode: str = "strip_upper") -> str:
    if mode == "none":
        return str(value)
    return "".join(str(value).split()).upper()


def normalize_gold(answer_qids: Sequence[str], mode: str = "strip_upper") -> List[str]:
    out = []
    seen = set()
    for qid in answer_qids:
        norm = normalize_qid(qid, mode)
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def hit_at_1(
    predicted: Optional[str],
    answer_qids: Sequence[str],
    *,
    normalize: str = "strip_upper",
    multi_answer: str = "any",
) -> bool:
    if not predicted:
        return False
    gold = set(normalize_gold(answer_qids, normalize))
    if not gold:
        return False
    pred = normalize_qid(predicted, normalize)
    if multi_answer == "exact_set":
        return {pred} == gold
    return pred in gold


def classify_failure(
    *,
    hit: bool,
    subgraph_ok: bool,
    has_candidates: bool,
    gold_in_candidates: bool,
    gold_in_nodes: bool,
    cap_dropped: bool,
    truncated_by: Optional[str],
    pool_excluded: bool = False,
) -> str:
    """互斥归因：命中 > 无子图 > cap 丢弃 > 答案池排除 > 快照截断 > 超 2 跳/非 truthy > 在节点不在路径 > 排序错。

    `pool_excluded` 仅 P1 使用：金标在 cap 后候选集中，但不存在 2 跳路径（被 depth=2 答案池排除）。
    """
    if hit:
        return FAIL_HIT
    if not subgraph_ok or not has_candidates:
        return FAIL_NO_SUBGRAPH
    if cap_dropped:
        return FAIL_CAP_DROPPED
    if pool_excluded:
        return FAIL_POOL_EXCLUDED
    if gold_in_candidates:
        return FAIL_RANKING
    if truncated_by in TRUNCATED_TYPES:
        return FAIL_TRUNCATED
    if not gold_in_nodes:
        return FAIL_BEYOND_2HOP
    return FAIL_IN_NODES_NOT_ON_PATH


def summarize(per_item: List[dict]) -> dict:
    counts = {key: 0 for key in FAILURE_LABELS}
    for item in per_item:
        counts[item["failure_type"]] = counts.get(item["failure_type"], 0) + 1
    return counts
