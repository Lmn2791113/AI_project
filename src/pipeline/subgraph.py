#!/usr/bin/env python3
"""候选子图构建：从离线快照 triples 还原 1—2 跳候选节点与证据路径。

口径（计划书 v1.1 §4.1/§4.2、plan_spec S3.3）：
  - 起点是 `gold_entities`（第一阶段给定实体 QID）；
  - hop1 边：主语属于 seed 集合的三元组 `(seed, p1, mid)`；
  - hop2 边：其余三元组 `(mid, p2, ans)`（快照按 seed→邻居展开抓取）；
  - 候选答案 = 1 跳或 2 跳可达、且不等于 seed 的节点；
  - 默认只保留简单路径（seed ≠ mid ≠ ans），可由 config.subgraph.require_simple_path 关闭。

节点/边上限（§4.2 "限制节点与边数"、§6.1 "相同答案候选上限"）：
  - max_edges：hop1 边按 (p,o) 排序优先保留，剩余预算给 hop2 边（按 (mid,p2,o2) 排序）；
  - max_candidates：候选按（路径支持数降序、跳数升序、QID 升序）保留前 N 个；
  - 两个上限都来自 config，同一 cap 供节点 6 的 B1/B2/P1/Full 复用；被 cap 丢弃的节点记入
    `dropped_candidates`，供失败归因区分"cap 丢弃"与"快照不可达"。
所有集合在排序后输出，保证同一输入多次运行结果一致。
"""

import collections
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Set, Tuple

Edge = Tuple[str, str, str]


@dataclass
class Candidate:
    qid: str
    hop: int
    paths: Set[Tuple[Edge, ...]] = field(default_factory=set)

    def support(self) -> int:
        return len(self.paths)

    def best_path(self) -> Tuple[Edge, ...]:
        """确定性选一条证据路径：先比跳数，再按边序列字典序。"""
        return min(self.paths, key=lambda p: (len(p), p))

    def sorted_paths(self) -> List[Tuple[Edge, ...]]:
        return sorted(self.paths, key=lambda p: (len(p), p))


@dataclass
class SubGraph:
    seeds: List[str]
    candidates: Dict[str, Candidate]
    hop1_nodes: Set[str]
    triples: int
    edges_total: int = 0
    edges_used: int = 0
    candidates_total: int = 0
    dropped_candidates: Set[str] = field(default_factory=set)
    cap: dict = field(default_factory=dict)
    # 节点 7 起新增：cap 后实际使用的边（供 A* 扩展），以及变体元信息
    used_edges: List[Edge] = field(default_factory=list)
    variant: str = ""
    meta: dict = field(default_factory=dict)

    def n_candidates(self) -> int:
        return len(self.candidates)

    def n_hop2_candidates(self) -> int:
        return sum(1 for c in self.candidates.values() if c.hop == 2)

    def cap_hit(self) -> bool:
        return bool(self.dropped_candidates) or self.edges_used < self.edges_total


def build_subgraph(
    triples: Iterable[Iterable[str]],
    seeds: Iterable[str],
    *,
    max_hops: int = 2,
    dedup_seeds: bool = True,
    exclude_seed_from_candidates: bool = True,
    require_simple_path: bool = True,
    max_edges: int | None = None,
    max_candidates: int | None = None,
) -> SubGraph:
    """按种子集合切分 hop1/hop2 边、枚举候选答案并应用节点/边上限。"""
    seed_list = []
    seen = set()
    for seed in seeds:
        if not seed:
            continue
        if dedup_seeds and seed in seen:
            continue
        seen.add(seed)
        seed_list.append(seed)

    hop1 = collections.defaultdict(list)
    hop2 = collections.defaultdict(list)
    total = 0
    for item in triples:
        s, p, o = item
        total += 1
        if s in seen:
            hop1[s].append((p, o))
        else:
            hop2[s].append((p, o))

    edges_total = sum(len(v) for v in hop1.values()) + sum(len(v) for v in hop2.values())
    hop1_edges = [(s, p, o) for s in seed_list for p, o in sorted(hop1.get(s, []))]
    hop2_edges = sorted((s, p, o) for s in hop2 for p, o in hop2[s])

    if max_edges is not None:
        used_hop1 = hop1_edges[:max_edges]
        remaining = max(0, max_edges - len(used_hop1))
        used_hop2 = hop2_edges[:remaining]
    else:
        used_hop1, used_hop2 = hop1_edges, hop2_edges
    edges_used = len(used_hop1) + len(used_hop2)

    mid_out = collections.defaultdict(list)
    for s, p, o in used_hop2:
        mid_out[s].append((p, o))

    candidates: Dict[str, Candidate] = {}

    def touch(qid: str, hop: int) -> Candidate:
        cand = candidates.get(qid)
        if cand is None:
            cand = Candidate(qid=qid, hop=hop)
            candidates[qid] = cand
        elif hop < cand.hop:
            cand.hop = hop
        return cand

    for seed, p1, mid in used_hop1:
        if mid == seed and require_simple_path:
            continue
        touch(mid, 1).paths.add(((seed, p1, mid),))
        if max_hops < 2:
            continue
        for p2, ans in mid_out.get(mid, []):
            if require_simple_path and ans in (seed, mid):
                continue
            touch(ans, 2).paths.add(((seed, p1, mid), (mid, p2, ans)))

    if exclude_seed_from_candidates:
        candidates = {qid: c for qid, c in candidates.items() if qid not in seen}

    candidates_total = len(candidates)
    ordered = sorted(
        candidates.values(),
        key=lambda c: (-c.support(), c.hop, c.qid),
    )
    dropped: Set[str] = set()
    if max_candidates is not None and len(ordered) > max_candidates:
        kept = {c.qid for c in ordered[:max_candidates]}
        dropped = {c.qid for c in ordered[max_candidates:]}
        ordered = [c for c in ordered if c.qid in kept]

    return SubGraph(
        seeds=seed_list,
        candidates={c.qid: c for c in ordered},
        hop1_nodes=set(hop1.keys()),
        triples=total,
        edges_total=edges_total,
        edges_used=edges_used,
        candidates_total=candidates_total,
        dropped_candidates=dropped,
        cap={
            "max_edges": max_edges,
            "max_candidates": max_candidates,
            "edges_total": edges_total,
            "edges_used": edges_used,
            "edges_dropped": edges_total - edges_used,
            "candidates_total": candidates_total,
            "candidates_kept": len(ordered),
            "candidates_dropped": len(dropped),
        },
    )


def build_capped_graph(
    triples: Iterable[Iterable[str]],
    seeds: Iterable[str],
    *,
    variant: str,
    max_hops: int = 2,
    max_edges: int | None = None,
    max_candidates: int | None = None,
    dedup_seeds: bool = True,
    exclude_seed_from_candidates: bool = True,
    require_simple_path: bool = True,
) -> SubGraph:
    """节点 7 候选子图（B1/B2 共用同一 cap，只改是否含 2 跳边）。

    与 `build_subgraph`（节点 5）的差异（均有记录，不改变节点 5 行为）：
      - hop2 边只保留"主语是 cap 后 hop1 边确实到达的中间节点"的三元组，避免 cap 丢弃 hop1 边后
        仍在不可达的 mid 上浪费 hop2 预算（B1 下 hop2 边数为 0）；
      - 返回 `used_edges`（cap 后实际使用的边），A* 只在这批边上扩展；
      - `variant` 与 `meta` 记录变体差异（hop1/hop2 边数、候选跳数分布、cap 命中情况）。
    其余口径（边序 hop1 先、候选按 support↓/hop↑/QID↑）与节点 5 一致。
    """
    seed_list: List[str] = []
    seen: Set[str] = set()
    for seed in seeds:
        if not seed:
            continue
        if dedup_seeds and seed in seen:
            continue
        seen.add(seed)
        seed_list.append(seed)
    seed_order = {qid: idx for idx, qid in enumerate(seed_list)}

    rows = [(s, p, o) for s, p, o in triples]
    total = len(rows)
    hop1_all: List[Edge] = []
    for s, p, o in rows:
        if s in seen:
            hop1_all.append((s, p, o))
    hop1_all.sort(key=lambda e: (seed_order[e[0]], e[1], e[2]))

    if max_edges is not None:
        used_hop1 = hop1_all[:max_edges]
    else:
        used_hop1 = hop1_all
    mids = {o for _s, _p, o in used_hop1}

    hop2_all: List[Edge] = []
    if max_hops >= 2 and mids:
        for s, p, o in rows:
            if s in mids and s not in seen:
                hop2_all.append((s, p, o))
    hop2_all.sort()

    remaining = None if max_edges is None else max(0, max_edges - len(used_hop1))
    used_hop2 = hop2_all if remaining is None else hop2_all[:remaining]
    used_edges = used_hop1 + used_hop2

    mid_out = collections.defaultdict(list)
    for s, p, o in used_hop2:
        mid_out[s].append((p, o))

    candidates: Dict[str, Candidate] = {}

    def touch(qid: str) -> Candidate:
        cand = candidates.get(qid)
        if cand is None:
            cand = Candidate(qid=qid, hop=max_hops)
            candidates[qid] = cand
        return cand

    for seed, p1, mid in used_hop1:
        if mid == seed and require_simple_path:
            continue
        cand = touch(mid)
        cand.hop = min(cand.hop, 1)
        cand.paths.add(((seed, p1, mid),))
        for p2, ans in mid_out.get(mid, []):
            if require_simple_path and ans in (seed, mid):
                continue
            cand2 = touch(ans)
            cand2.hop = min(cand2.hop, 2)
            cand2.paths.add(((seed, p1, mid), (mid, p2, ans)))

    if exclude_seed_from_candidates:
        candidates = {qid: c for qid, c in candidates.items() if qid not in seen}

    candidates_total = len(candidates)
    ordered = sorted(candidates.values(), key=lambda c: (-c.support(), c.hop, c.qid))
    dropped: Set[str] = set()
    if max_candidates is not None and len(ordered) > max_candidates:
        kept = {c.qid for c in ordered[:max_candidates]}
        dropped = {c.qid for c in ordered[max_candidates:]}
        ordered = [c for c in ordered if c.qid in kept]

    edges_total = len(hop1_all) + len(hop2_all)
    meta = {
        "variant": variant,
        "max_hops": max_hops,
        "seeds": seed_list,
        "triples_in": total,
        "hop1_edges_available": len(hop1_all),
        "hop2_edges_available": len(hop2_all),
        "hop1_edges_used": len(used_hop1),
        "hop2_edges_used": len(used_hop2),
        "mids_reached": len(mids),
        "candidates_hop1": sum(1 for c in ordered if c.hop == 1),
        "candidates_hop2": sum(1 for c in ordered if c.hop == 2),
    }
    return SubGraph(
        seeds=seed_list,
        candidates={c.qid: c for c in ordered},
        hop1_nodes={s for s, _p, _o in used_hop1},
        triples=total,
        edges_total=edges_total,
        edges_used=len(used_edges),
        candidates_total=candidates_total,
        dropped_candidates=dropped,
        cap={
            "max_edges": max_edges,
            "max_candidates": max_candidates,
            "edges_total": edges_total,
            "edges_used": len(used_edges),
            "edges_dropped": edges_total - len(used_edges),
            "candidates_total": candidates_total,
            "candidates_kept": len(ordered),
            "candidates_dropped": len(dropped),
        },
        used_edges=used_edges,
        variant=variant,
        meta=meta,
    )
