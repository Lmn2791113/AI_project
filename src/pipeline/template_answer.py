#!/usr/bin/env python3
"""模板答案 v1：印地语关系线索匹配 + 证据路径打分 + 标签模板渲染。

规则（与 configs/node5_smoke.json 的 template_answer 段一一对应）：
  1. 用关系别名词典在 `question_hi` 上匹配线索（印地语词边界：前后不能是 U+0900—U+097F 字符）；
  2. 路径打分：
       - 2 跳路径：末跳谓词命中线索 +2.0（last_hop_match），中间跳命中 +1.0（middle_hop_match）；
       - 1 跳路径：命中线索只给 fallback 权重 +1.0（first_hop_match），避免 1 跳 2.0 分压过 2 跳；
     候选得分取其在候选子图中所有路径的最高分；
  3. 排序键：得分降序 → 有 2 跳末跳线索支持者优先 → 跳数升序 → 路径支持数降序 → QID 升序；
  4. 无线索命中时所有候选得分为 0，退化为按跳数/支持数排序的兜底；
  5. 模板：`{label}（{qid}）`，标签取 hi → en → mul，缺失时回落 QID。

本模块只接收问题文本与候选子图，不接触任何金标答案字段。
"""

import re
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from subgraph import Candidate, SubGraph

DEVANAGARI = "\u0900-\u097F"


@dataclass
class Cue:
    cue_id: str
    predicates: frozenset
    pattern: re.Pattern

    def matches(self, question: str) -> bool:
        return self.pattern.search(question) is not None


@dataclass
class Ranked:
    candidate: Candidate
    score: float
    matched_cues: List[str]
    two_hop_supported: bool


def build_cues(cue_config: Sequence[dict]) -> List[Cue]:
    """把字面词条编译成带印地语词边界的正则（词内空格允许任意空白）。"""
    cues = []
    for item in cue_config:
        alternatives = []
        for fragment in item["patterns"]:
            alternatives.append(r"\s+".join(re.escape(w) for w in fragment.split()))
        pattern = re.compile(rf"(?<![{DEVANAGARI}])(?:{'|'.join(alternatives)})(?![{DEVANAGARI}])")
        cues.append(Cue(cue_id=item["cue_id"], predicates=frozenset(item["predicates"]), pattern=pattern))
    return cues


def match_cues(question: str, cues: Sequence[Cue]) -> List[Cue]:
    return [cue for cue in cues if cue.matches(question)]


def _path_score(predicates: Tuple[str, ...], cue_predicates: frozenset, weights: dict) -> Tuple[float, bool]:
    """返回 (路径得分, 是否为命中线索的 2 跳末跳)。"""
    last = predicates[-1]
    last_hit = last in cue_predicates
    if len(predicates) == 1:
        return (float(weights["first_hop_match"]) if last_hit else 0.0), False
    score = float(weights["last_hop_match"]) if last_hit else 0.0
    if any(p in cue_predicates for p in predicates[:-1]):
        score += float(weights["middle_hop_match"])
    return score, last_hit


def rank(subgraph: SubGraph, active_cues: Sequence[Cue], weights: dict, multihop_first: bool = True) -> List[Ranked]:
    cue_predicates = frozenset().union(*[c.predicates for c in active_cues]) if active_cues else frozenset()
    ranked: List[Ranked] = []
    for qid, cand in subgraph.candidates.items():
        best = 0.0
        last_hit_any = False
        two_hop = False
        for path in cand.paths:
            score, last_hit = _path_score(tuple(edge[1] for edge in path), cue_predicates, weights)
            best = max(best, score)
            last_hit_any = last_hit_any or last_hit
            if len(path) == 2 and last_hit:
                two_hop = True
        matched = []
        if best > 0:
            for cue in active_cues:
                if any(edge[1] in cue.predicates for path in cand.paths for edge in path):
                    matched.append(cue.cue_id)
        ranked.append(Ranked(candidate=cand, score=best, matched_cues=matched,
                             two_hop_supported=bool(multihop_first and two_hop)))
    ranked.sort(key=lambda r: (-r.score, 0 if r.two_hop_supported else 1,
                               r.candidate.hop, -r.candidate.support(), r.candidate.qid))
    return ranked


def render_answer(qid: str, label: str | None, template: str) -> str:
    if label:
        return template.format(label=label, qid=qid)
    return qid


def evidence_payload(ranked: Ranked, max_paths: int) -> List[dict]:
    """把 top1 的证据路径转成可写入 JSON 的结构。"""
    out = []
    for path in ranked.candidate.sorted_paths()[:max_paths]:
        out.append([{"from": s, "predicate": p, "to": o} for s, p, o in path])
    return out
