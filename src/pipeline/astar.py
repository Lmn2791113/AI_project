#!/usr/bin/env python3
"""P1：候选子图上的 A* 证据路径搜索（plan_spec v1.1.6 S10.2、计划书 v1.1 §4.3）。

口径（S10.2）：
  - 状态：`(qid, depth, path)`，path 为已走边序列；used_predicates / used_cues 由 path 派生；
  - 初始化：多源，`gold_entities` 全部 QID，g=0、depth=0；
  - 转移：候选子图 cap 后实际使用的 truthy 边 `(u,p,v)`，要求 `v ∉ path`（防环）且 `depth+1 ≤ 2`；
  - 代价：`c = w_len + w_rel·(1 - sim_rel(p,q))`，`w_len=1.0`、`w_rel=1.0` 为冻结常数，
    `sim_rel` 取"谓词是否命中问题关系线索"（0/1），故 `c ≥ w_len = 1.0 > 0`；
  - 启发式：`h(n) = (max_hops - depth) · h_scale`，`h_scale` 冻结为 w_len；`h_mode=zero` 时 h=0；
  - 确定性：出队按 `(f, g, qid, 谓词, path)` 排序（S10.2 的 `(f,g,qid,p)` + path 兜底）；
  - 上限：`max_expansions` 为冻结常数，命中即停止并在结果里标 `hit_cap`。

注意（h 可采纳性）：`h=(max_hops-depth)·1.0` 对 **depth=2 目标** 是下界、不会高估
（depth=0 时 h=2.0 ≤ 剩余两跳最小代价 2.0；depth=1 时 h=1.0 ≤ 最后一跳最小代价 1.0；目标 depth=2 时 h=0）；
对 depth=1 目标会高估（depth=0 时 h=2.0 > 1.0），故 P1 只把 depth=2 候选作为目标。
本实现按 `(qid, depth)` 状态穷尽松弛，最优性不依赖 h；`h=0` 与 Dijkstra 的等价性由
`dijkstra_best_costs()` 独立实现做单测与运行时对账。
"""

import heapq
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from subgraph import Edge, SubGraph

INF = math.inf


@dataclass(frozen=True)
class SearchConfig:
    """冻结的搜索常数（写入 configs/node7_systems.json，节点 7 不做权重搜索）。"""

    w_len: float = 1.0
    w_rel: float = 1.0
    max_hops: int = 2
    h_mode: str = "remaining_hops"  # remaining_hops | zero
    h_scale: float = 1.0
    max_expansions: int = 6000


@dataclass
class Expansion:
    """一次节点扩展的 g/h/f 记录（S10.2 必记项）。"""

    seq: int
    node: str
    depth: int
    via_predicate: Optional[str]
    g: float
    h: float
    f: float
    is_goal: bool
    used_predicates: Tuple[str, ...]
    used_cues: Tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "seq": self.seq,
            "node": self.node,
            "depth": self.depth,
            "via_predicate": self.via_predicate,
            "g": round(self.g, 6),
            "h": round(self.h, 6),
            "f": round(self.f, 6),
            "is_goal": self.is_goal,
            "used_predicates": list(self.used_predicates),
            "used_cues": list(self.used_cues),
        }


@dataclass
class SearchResult:
    best_cost: Dict[str, float]
    best_path: Dict[str, Tuple[Edge, ...]]
    expansions: List[Expansion] = field(default_factory=list)
    expanded_count: int = 0
    hit_cap: bool = False
    first_goal: Optional[dict] = None
    goals: Dict[str, Tuple[float, Tuple[Edge, ...]]] = field(default_factory=dict)
    state_best: Dict[Tuple[str, int], Tuple[float, Tuple[Edge, ...]]] = field(default_factory=dict)
    h_mode: str = "remaining_hops"
    elapsed_ms: float = 0.0


def sim_rel(predicate: str, cue_map: Dict[str, Tuple[str, ...]]) -> float:
    """关系—问题相关性：谓词命中关系线索则 1.0，否则 0.0（S10.2 的 sim_rel∈[0,1]）。"""
    return 1.0 if predicate in cue_map else 0.0


def edge_cost(predicate: str, cue_map: Dict[str, Tuple[str, ...]], cfg: SearchConfig) -> float:
    return cfg.w_len + cfg.w_rel * (1.0 - sim_rel(predicate, cue_map))


def heuristic(depth: int, cfg: SearchConfig) -> float:
    if cfg.h_mode == "zero":
        return 0.0
    return cfg.h_scale * max(0, cfg.max_hops - depth)


def build_adjacency(used_edges: Sequence[Edge]) -> Dict[str, List[Tuple[str, str]]]:
    adj: Dict[str, List[Tuple[str, str]]] = {}
    for s, p, o in used_edges:
        adj.setdefault(s, []).append((p, o))
    for edges in adj.values():
        edges.sort()
    return adj


def _path_cues(path: Tuple[Edge, ...], cue_map: Dict[str, Tuple[str, ...]]) -> Tuple[str, ...]:
    found = set()
    for _s, p, _o in path:
        found.update(cue_map.get(p, ()))
    return tuple(sorted(found))


def astar(
    graph: SubGraph,
    cue_map: Optional[Dict[str, Tuple[str, ...]]] = None,
    cfg: Optional[SearchConfig] = None,
    *,
    adjacency: Optional[Dict[str, List[Tuple[str, str]]]] = None,
) -> SearchResult:
    """多源 A*：在候选子图 cap 后边上搜索到"候选答案节点"的最小代价路径。"""
    cue_map = cue_map or {}
    cfg = cfg or SearchConfig()
    adj = adjacency if adjacency is not None else build_adjacency(graph.used_edges)
    goals_pool = set(graph.candidates)

    heap: List[Tuple[float, float, str, str, Tuple[Edge, ...]]] = []
    for seed in graph.seeds:
        h = heuristic(0, cfg)
        heapq.heappush(heap, (0.0 + h, 0.0, seed, "", ()))

    # 状态去重必须按 (qid, depth)：同一节点在 depth=1 与 depth=2 的可扩展性不同，
    # 只按节点去重会让"先以 2 跳代价出队"的状态挡掉 1 跳状态的扩展（S10.2 状态 = (qid, depth, path)）。
    best_state: Dict[Tuple[str, int], float] = {}
    state_best: Dict[Tuple[str, int], Tuple[float, Tuple[Edge, ...]]] = {}
    best_cost: Dict[str, float] = {}
    best_path: Dict[str, Tuple[Edge, ...]] = {}
    goals: Dict[str, Tuple[float, Tuple[Edge, ...]]] = {}
    expansions: List[Expansion] = []
    first_goal: Optional[dict] = None
    hit_cap = False

    while heap:
        if len(expansions) >= cfg.max_expansions:
            hit_cap = True
            break
        f, g, node, pred, path = heapq.heappop(heap)
        depth = len(path)
        state = (node, depth)
        if state in best_state and best_state[state] <= g:
            continue
        best_state[state] = g
        prev = state_best.get(state)
        if prev is None or g < prev[0] - 1e-12:
            state_best[state] = (g, path)
        if node not in best_cost or g < best_cost[node] - 1e-12:
            best_cost[node] = g
            best_path[node] = path
        h = f - g
        is_goal = node in goals_pool and node not in graph.seeds
        expansions.append(Expansion(
            seq=len(expansions),
            node=node,
            depth=depth,
            via_predicate=pred or None,
            g=g,
            h=h,
            f=f,
            is_goal=is_goal,
            used_predicates=tuple(edge[1] for edge in path),
            used_cues=_path_cues(path, cue_map),
        ))
        if is_goal:
            if node not in goals or goals[node][0] > g:
                goals[node] = (g, path)
            if first_goal is None:
                first_goal = {"qid": node, "g": g, "path": path, "expansion": len(expansions) - 1}
        if depth + 1 > cfg.max_hops:
            continue
        nodes_on_path = {path[0][0]} | {edge[2] for edge in path} if path else {node}
        for p2, nxt in adj.get(node, ()):
            if nxt in nodes_on_path:
                continue
            ng = g + edge_cost(p2, cue_map, cfg)
            if (nxt, depth + 1) in best_state and best_state[(nxt, depth + 1)] <= ng:
                continue
            nh = heuristic(depth + 1, cfg)
            heapq.heappush(heap, (ng + nh, ng, nxt, p2, path + ((node, p2, nxt),)))

    return SearchResult(
        best_cost=best_cost,
        best_path=best_path,
        expansions=expansions,
        expanded_count=len(expansions),
        hit_cap=hit_cap,
        first_goal=first_goal,
        goals=goals,
        state_best=state_best,
        h_mode=cfg.h_mode,
    )


def dijkstra_best_costs(
    used_edges: Sequence[Edge],
    seeds: Sequence[str],
    cue_map: Optional[Dict[str, Tuple[str, ...]]] = None,
    cfg: Optional[SearchConfig] = None,
) -> Dict[str, float]:
    """独立参考实现：无启发式的均匀代价搜索（h=0）。用于单测与运行时对账。"""
    cue_map = cue_map or {}
    cfg = cfg or SearchConfig()
    adj = build_adjacency(used_edges)
    best_state: Dict[Tuple[str, int], float] = {}
    dist: Dict[str, float] = {}
    heap: List[Tuple[float, int, str, Tuple[Edge, ...]]] = []
    for seed in seeds:
        heapq.heappush(heap, (0.0, 0, seed, ()))
    while heap:
        g, depth, node, path = heapq.heappop(heap)
        state = (node, depth)
        if state in best_state and best_state[state] <= g:
            continue
        best_state[state] = g
        if node not in dist or g < dist[node] - 1e-12:
            dist[node] = g
        if depth + 1 > cfg.max_hops:
            continue
        nodes_on_path = {path[0][0]} | {edge[2] for edge in path} if path else {node}
        for p, nxt in adj.get(node, ()):
            if nxt in nodes_on_path:
                continue
            ng = g + edge_cost(p, cue_map, cfg)
            if (nxt, depth + 1) in best_state and best_state[(nxt, depth + 1)] <= ng:
                continue
            heapq.heappush(heap, (ng, depth + 1, nxt, path + ((node, p, nxt),)))
    return dist
