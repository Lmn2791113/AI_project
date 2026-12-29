#!/usr/bin/env python3
"""统一答案候选排序接口：B1/B2/B3/P1 四个系统共用同一入口，只替换排序键（S10.1）。

设计：
  - `AnswerCandidate` 把不同系统的证据统一成同一组字段（score / hop / support / path /
    path_cost / cue_hit / matched_cues）；
  - `rank(candidates, order)` 是唯一排序函数：`order` 为键名序列，末尾恒定追加 `qid_asc`
    保证平局稳定；未知键直接抛错，避免"改配置不改行为"；
  - 三档排序键（S10.1）：
      B1/B2：`support_desc → hop_asc → qid_asc`（边支持度↓、跳数↑、QID↑）
      B3    ：`cue_score_desc → support_desc → hop_asc → qid_asc`（先按关系线索加权再排序）
      P1    ：`cue_score_desc → path_cost_asc → hop_desc → qid_asc`
              （线索分同 B3；同分比 A* 路径代价，低者优先；再给 2 跳先验；见 S10.2 修订）
  - 节点 5 审查 R1 的 `two_hop_supported` 布尔已在节点 7 关闭：排序里不再出现该字段。

P1 的答案池（2026-12-27 复查 M1 修订）：候选节点只要存在从 seed 出发的 2 跳路径即入池
（不看 A* 最优路径长度，因此"1 跳更便宜"的节点不会被误排除），一个 2 跳候选都没有时才回退 depth=1。
`from_search_pool()` 同时返回候选与其 `target_depth`，P1 的 top1 只可能来自该池。

本模块只接收候选子图、关系线索与搜索结查，不接触任何金标答案字段。
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from astar import SearchResult
from subgraph import Candidate, Edge, SubGraph

INF = float("inf")


@dataclass(frozen=True)
class AnswerCandidate:
    qid: str
    score: float
    hop: int
    support: int
    path: Tuple[Edge, ...]
    path_cost: Optional[float]
    cue_hit: bool
    matched_cues: Tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "qid": self.qid,
            "score": round(self.score, 6) if self.score != -INF else None,
            "hop": self.hop,
            "support": self.support,
            "path_cost": round(self.path_cost, 6) if self.path_cost is not None else None,
            "cue_hit": self.cue_hit,
            "matched_cues": list(self.matched_cues),
            "path": [[s, p, o] for s, p, o in self.path],
        }


ORDER_KEYS = {
    "support_desc": lambda c: -c.support,
    "hop_asc": lambda c: c.hop,
    "hop_desc": lambda c: -c.hop,
    "qid_asc": lambda c: c.qid,
    "cue_score_desc": lambda c: -c.score,
    "score_desc": lambda c: -c.score,
    "path_cost_asc": lambda c: c.path_cost if c.path_cost is not None else INF,
}


def rank(candidates: Sequence[AnswerCandidate], order: Sequence[str]) -> List[AnswerCandidate]:
    """统一排序入口：键名序列必须全部来自 ORDER_KEYS，末尾追加 qid 保证稳定。"""
    unknown = [key for key in order if key not in ORDER_KEYS]
    if unknown:
        raise ValueError(f"未知排序键: {unknown}；可用键: {sorted(ORDER_KEYS)}")
    keys = list(order)
    if "qid_asc" not in keys:
        keys.append("qid_asc")
    return sorted(candidates, key=lambda c: tuple(ORDER_KEYS[key](c) for key in keys))


def _cue_path_score(path: Tuple[Edge, ...], cue_predicates: frozenset, weights: dict) -> Tuple[float, bool]:
    """与节点 5 v1 同一评分规则：末跳命中 2.0、中间跳 1.0、1 跳命中 1.0。"""
    last = path[-1][1]
    last_hit = last in cue_predicates
    if len(path) == 1:
        return (float(weights["first_hop_match"]) if last_hit else 0.0), last_hit
    score = float(weights["last_hop_match"]) if last_hit else 0.0
    if any(edge[1] in cue_predicates for edge in path[:-1]):
        score += float(weights["middle_hop_match"])
    return score, last_hit


def _pick_best_cue_path(cand: Candidate, cue_predicates: frozenset, weights: dict):
    """选线索分最高的路径；同分取更短、再取字典序更小（确定性）。"""
    best = None
    for path in sorted(cand.paths, key=lambda p: (len(p), p)):
        score, last_hit = _cue_path_score(path, cue_predicates, weights)
        key = (-score, len(path), path)
        if best is None or key < best[0]:
            best = (key, path, score, last_hit)
    return best[1], best[2], best[3]


def from_support(graph: SubGraph) -> List[AnswerCandidate]:
    """B1/B2：只用边支持度/跳数，不看问题线索。"""
    out = []
    for qid, cand in graph.candidates.items():
        path = cand.best_path()
        out.append(AnswerCandidate(
            qid=qid,
            score=float(cand.support()),
            hop=cand.hop,
            support=cand.support(),
            path=path,
            path_cost=None,
            cue_hit=False,
            matched_cues=(),
        ))
    return out


def from_cues(
    graph: SubGraph,
    cue_map: Dict[str, Tuple[str, ...]],
    weights: dict,
) -> List[AnswerCandidate]:
    """B3：同一张 B2 子图，用关系线索命中给候选加权后再排序。"""
    cue_predicates = frozenset(cue_map)
    out = []
    for qid, cand in graph.candidates.items():
        path, score, last_hit = _pick_best_cue_path(cand, cue_predicates, weights)
        matched = tuple(sorted({cue for edge in path for cue in cue_map.get(edge[1], ())}))
        out.append(AnswerCandidate(
            qid=qid,
            score=score,
            hop=len(path),
            support=cand.support(),
            path=path,
            path_cost=None,
            cue_hit=last_hit,
            matched_cues=matched,
        ))
    return out


def from_search_pool(
    graph: SubGraph,
    result: SearchResult,
    cue_map: Dict[str, Tuple[str, ...]],
    cue_weights: dict,
) -> Tuple[List[AnswerCandidate], int]:
    """P1 答案池（2026-12-27 复查 M1 修订）：候选节点只要存在从 seed 出发的 2 跳路径即入池。

    - 入池判定不看 A* 最优路径长度：同时存在 1 跳与 2 跳路径的节点也入池（取其 A* 的 depth=2 状态，
      即最小代价的 2 跳路径），避免"最优路径为 1 跳"把多跳答案排除；
    - 一个 2 跳候选都没有时才回退 depth=1；
    - 返回 (候选列表, target_depth)，target_depth ∈ {2, 1}。
    """
    cue_predicates = frozenset(cue_map)

    def build(qid: str, cand: Candidate, depth: int):
        state = result.state_best.get((qid, depth))
        if state is None:
            return None
        g, path = state
        score, last_hit = _cue_path_score(path, cue_predicates, cue_weights)
        matched = tuple(sorted({cue for edge in path for cue in cue_map.get(edge[1], ())}))
        return AnswerCandidate(
            qid=qid,
            score=score,
            hop=len(path),
            support=cand.support(),
            path=path,
            path_cost=g,
            cue_hit=last_hit,
            matched_cues=matched,
        )

    depth2 = []
    for qid, cand in graph.candidates.items():
        if not any(len(path) == 2 for path in cand.paths):
            continue
        item = build(qid, cand, 2)
        if item is not None:
            depth2.append(item)
    if depth2:
        return depth2, 2

    depth1 = []
    for qid, cand in graph.candidates.items():
        item = build(qid, cand, 1)
        if item is not None:
            depth1.append(item)
    return depth1, 1
