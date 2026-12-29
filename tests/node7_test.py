#!/usr/bin/env python3
"""节点 7 小图单元测试：A* 最优性 / h=0 等价 Dijkstra / 1 跳低价胜出 / cap 生效 / 无答案泄漏 / 平局稳定。

运行：python3 -m unittest tests.node7_test -v
"""

import json
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "pipeline"))

import astar as A
import evaluate as ev
import loader
import ranking as R
import run_node7
import subgraph as sg
import template_answer as ta

CUES = ta.build_cues([
    {"cue_id": "party", "patterns": ["पार्टी"], "predicates": ["P102"]},
    {"cue_id": "where", "patterns": ["कहां"], "predicates": ["P19", "P131"]},
])
WEIGHTS = {"last_hop_match": 2.0, "middle_hop_match": 1.0, "first_hop_match": 1.0}
CFG = A.SearchConfig(w_len=1.0, w_rel=1.0, max_hops=2, h_mode="remaining_hops",
                     h_scale=1.0, max_expansions=1000)
CFG_ZERO = A.SearchConfig(w_len=1.0, w_rel=1.0, max_hops=2, h_mode="zero",
                          h_scale=1.0, max_expansions=1000)

# 小图：Q1 →(P1) Q2 / Q5；Q2 →(P2) Q3；Q5 →(P2) Q3 / (P9) Q6
TRIPLES = [
    ["Q1", "P1", "Q2"],
    ["Q1", "P9", "Q5"],
    ["Q2", "P2", "Q3"],
    ["Q5", "P2", "Q3"],
    ["Q5", "P9", "Q6"],
]
CUE_MAP = {"P1": ("a",)}


def graph_of(triples, seeds=("Q1",), max_hops=2, max_edges=100, max_candidates=100, variant="hop12"):
    return sg.build_capped_graph(triples, list(seeds), variant=variant, max_hops=max_hops,
                                 max_edges=max_edges, max_candidates=max_candidates)


class TestAStar(unittest.TestCase):
    def test_shortest_path_optimal(self):
        graph = graph_of(TRIPLES)
        res = A.astar(graph, CUE_MAP, CFG)
        # Q2 1 跳命中线索 c=1；Q3 经 Q1-P1-Q2-P2 = 1+2 = 3（另一条 2+2=4）
        self.assertAlmostEqual(res.best_cost["Q2"], 1.0)
        self.assertAlmostEqual(res.best_cost["Q3"], 3.0)
        self.assertEqual(res.best_path["Q3"], (("Q1", "P1", "Q2"), ("Q2", "P2", "Q3")))
        self.assertAlmostEqual(res.best_cost["Q6"], 4.0)
        self.assertEqual(res.first_goal["qid"], "Q2")  # f 最小的目标先出队
        self.assertGreater(res.expanded_count, 0)

    def test_h0_equals_dijkstra(self):
        graph = graph_of(TRIPLES)
        h_res = A.astar(graph, CUE_MAP, CFG)
        z_res = A.astar(graph, CUE_MAP, CFG_ZERO)
        dijk = A.dijkstra_best_costs(graph.used_edges, graph.seeds, CUE_MAP, CFG)
        self.assertEqual(set(h_res.best_cost), set(z_res.best_cost))
        self.assertEqual(set(h_res.best_cost), set(dijk))
        for node, cost in h_res.best_cost.items():
            self.assertAlmostEqual(cost, z_res.best_cost[node], places=12)
            self.assertAlmostEqual(cost, dijk[node], places=12)

    def test_h0_equals_dijkstra_on_ties(self):
        # 两条等价代价路径到 Q3（1+2 与 2+1），h=0 与 h>0 的总成本必须一致
        triples = [["Q1", "P1", "Q2"], ["Q1", "P9", "Q5"], ["Q2", "P9", "Q3"], ["Q5", "P1", "Q3"]]
        graph = graph_of(triples)
        h_res = A.astar(graph, CUE_MAP, CFG)
        z_res = A.astar(graph, CUE_MAP, CFG_ZERO)
        dijk = A.dijkstra_best_costs(graph.used_edges, graph.seeds, CUE_MAP, CFG)
        for node in ("Q2", "Q5", "Q3"):
            self.assertAlmostEqual(h_res.best_cost[node], z_res.best_cost[node], places=12)
            self.assertAlmostEqual(h_res.best_cost[node], dijk[node], places=12)
        self.assertAlmostEqual(dijk["Q3"], 3.0)

    def test_no_cycle_and_depth_limit(self):
        triples = [["Q1", "P1", "Q2"], ["Q2", "P1", "Q1"], ["Q2", "P1", "Q2"], ["Q2", "P1", "Q3"]]
        graph = graph_of(triples)
        res = A.astar(graph, CUE_MAP, CFG)
        for path in res.best_path.values():
            if not path:
                continue
            nodes = [path[0][0]] + [edge[2] for edge in path]
            self.assertEqual(len(nodes), len(set(nodes)))
            self.assertLessEqual(len(path), 2)

    def test_one_hop_has_lower_cost_but_pool_keeps_two_hop_candidates(self):
        """S10.2 ③ + M1：A* 里 1 跳代价更低，但"有 2 跳路径"的节点仍入池（取 2 跳状态）。"""
        triples = [["Q1", "P102", "Q2"], ["Q1", "P102", "Q5"], ["Q5", "P102", "Q2"], ["Q5", "P102", "Q3"]]
        graph = graph_of(triples)
        cue_map = {"P102": ("party",)}
        res = A.astar(graph, cue_map, CFG)
        self.assertAlmostEqual(res.best_cost["Q2"], 1.0)          # 最优路径是 1 跳
        self.assertAlmostEqual(res.state_best[("Q2", 2)][0], 2.0)  # 但存在 2 跳路径
        pool, target_depth = R.from_search_pool(graph, res, cue_map, WEIGHTS)
        self.assertEqual(target_depth, 2)
        self.assertEqual({c.qid for c in pool}, {"Q2", "Q3"})
        q2 = next(c for c in pool if c.qid == "Q2")
        self.assertEqual(q2.hop, 2)
        self.assertEqual(q2.path, (("Q1", "P102", "Q5"), ("Q5", "P102", "Q2")))
        self.assertAlmostEqual(q2.path_cost, 2.0)
        # R1 的 two_hop_supported 布尔已移除：排序字段里不再有该属性
        self.assertFalse(hasattr(pool[0], "two_hop_supported"))

    def test_pool_falls_back_to_depth1(self):
        graph = graph_of([["Q1", "P102", "Q2"], ["Q1", "P9", "Q5"]])
        res = A.astar(graph, {"P102": ("party",)}, CFG)
        pool, target_depth = R.from_search_pool(graph, res, {"P102": ("party",)}, WEIGHTS)
        self.assertEqual(target_depth, 1)
        self.assertEqual({c.qid for c in pool}, {"Q2", "Q5"})
        self.assertTrue(all(c.hop == 1 for c in pool))

    def test_pool_collects_all_depth2_goals(self):
        triples = [["Q1", "P1", "Q5"], ["Q1", "P1", "Q6"], ["Q5", "P2", "Q3"], ["Q6", "P2", "Q4"]]
        graph = graph_of(triples)
        res = A.astar(graph, {}, CFG)
        pool, target_depth = R.from_search_pool(graph, res, {}, WEIGHTS)
        self.assertEqual(target_depth, 2)
        self.assertEqual({c.qid for c in pool}, {"Q3", "Q4"})
        self.assertEqual(set(res.goals), {"Q5", "Q6", "Q3", "Q4"})  # A* 不在首个目标停止

    def test_pool_ranking_tie_break(self):
        # 同线索分同代价时，2 跳先验（hop_desc）优先于 1 跳
        cands = [
            R.AnswerCandidate(qid="Q2", score=2.0, hop=1, support=1, path=(("Q1", "P1", "Q2"),),
                              path_cost=2.0, cue_hit=True, matched_cues=("a",)),
            R.AnswerCandidate(qid="Q3", score=2.0, hop=2, support=1,
                              path=(("Q1", "P1", "Q5"), ("Q5", "P2", "Q3")),
                              path_cost=2.0, cue_hit=True, matched_cues=("a",)),
        ]
        ranked = R.rank(cands, ["cue_score_desc", "path_cost_asc", "hop_desc", "qid_asc"])
        self.assertEqual(ranked[0].qid, "Q3")


class TestCap(unittest.TestCase):
    def test_edge_and_candidate_cap(self):
        triples = [["Q1", "P1", f"Q{i}"] for i in range(2, 30)]
        graph = graph_of(triples, max_edges=10, max_candidates=4)
        self.assertEqual(graph.edges_used, 10)
        self.assertEqual(graph.edges_total, 28)
        self.assertEqual(graph.n_candidates(), 4)
        self.assertEqual(graph.cap["candidates_total"], 10)
        self.assertEqual(len(graph.dropped_candidates), 6)
        self.assertTrue(graph.cap_hit())

    def test_b1_has_no_hop2_edges(self):
        triples = TRIPLES
        b1 = graph_of(triples, max_hops=1, variant="hop1")
        b2 = graph_of(triples, max_hops=2, variant="hop12")
        self.assertEqual(b1.meta["hop2_edges_used"], 0)
        self.assertEqual({c.hop for c in b1.candidates.values()}, {1})
        self.assertEqual(set(b1.candidates), {"Q2", "Q5"})
        self.assertTrue(set(b1.candidates) <= set(b2.candidates))
        self.assertIn("Q3", b2.candidates)

    def test_shared_cap_values(self):
        b1 = graph_of(TRIPLES, max_hops=1, max_edges=3, max_candidates=2, variant="hop1")
        b2 = graph_of(TRIPLES, max_hops=2, max_edges=3, max_candidates=2, variant="hop12")
        self.assertEqual(b1.cap["max_edges"], b2.cap["max_edges"])
        self.assertEqual(b1.cap["max_candidates"], b2.cap["max_candidates"])
        # B1 只有 2 条 1 跳边（未吃满 cap）；B2 用掉 2 条 hop1 + 1 条 hop2 = 3，二者同一 cap
        self.assertEqual(b1.edges_used, 2)
        self.assertEqual(b2.edges_used, 3)
        self.assertEqual(b2.meta["hop1_edges_used"], 2)
        self.assertEqual(b2.meta["hop2_edges_used"], 1)
        self.assertLessEqual(b1.n_candidates(), 2)
        self.assertLessEqual(b2.n_candidates(), 2)


class TestRanking(unittest.TestCase):
    def test_tie_is_stable(self):
        graph = graph_of([["Q1", "P1", "Q3"], ["Q1", "P1", "Q2"], ["Q1", "P1", "Q10"]])
        cands = R.from_support(graph)
        expected = ["Q10", "Q2", "Q3"]  # 同 support 同 hop → QID 字符串升序（与节点 5 一致）
        self.assertEqual([c.qid for c in R.rank(cands, ["support_desc", "hop_asc", "qid_asc"])], expected)
        shuffled = cands[:]
        random.Random(0).shuffle(shuffled)
        self.assertEqual([c.qid for c in R.rank(shuffled, ["support_desc", "hop_asc", "qid_asc"])], expected)

    def test_unknown_key_rejected(self):
        cands = R.from_support(graph_of(TRIPLES))
        with self.assertRaises(ValueError):
            R.rank(cands, ["two_hop_supported_first"])

    def test_b3_cue_ranking(self):
        triples = [["Q1", "P9", "Q7"], ["Q1", "P102", "Q2"]]
        graph = graph_of(triples)
        cue_map = {"P102": ("party",)}
        ranked = R.rank(R.from_cues(graph, cue_map, WEIGHTS),
                        ["cue_score_desc", "support_desc", "hop_asc", "qid_asc"])
        self.assertEqual(ranked[0].qid, "Q2")
        self.assertTrue(ranked[0].cue_hit)


class TestFailureTaxonomy(unittest.TestCase):
    def test_pool_excluded_precedes_ranking(self):
        base = dict(subgraph_ok=True, has_candidates=True, gold_in_candidates=True,
                    gold_in_nodes=True, cap_dropped=False, truncated_by="rows")
        self.assertEqual(ev.classify_failure(hit=False, pool_excluded=True, **base), ev.FAIL_POOL_EXCLUDED)
        self.assertEqual(ev.classify_failure(hit=False, **base), ev.FAIL_RANKING)
        self.assertIn(ev.FAIL_POOL_EXCLUDED, ev.FAILURE_ORDER)


class TestNoAnswerLeak(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "configs", "node7_systems.json"), "r", encoding="utf-8") as f:
            self.config = json.load(f)
        with open(os.path.join(ROOT, "configs", "node5_smoke.json"), "r", encoding="utf-8") as f:
            cue_cfg = json.load(f)["template_answer"]
        self.cues = ta.build_cues(cue_cfg["answer_cues"])
        self.weights = cue_cfg["weights"]
        self.snapshot = {"triples": TRIPLES, "truncated_by": "none"}

    def test_task_input_has_no_answer_fields(self):
        record = {"qid": "x1", "question_hi": "किस पार्टी", "gold_entities": ["Q1"],
                  "answer_qids": ["Q2"], "answer_labels": {"Q2": {"en": "P", "hi": None}}}
        task = loader.build_task_input(record)
        self.assertEqual(task._fields, ("qid", "question_hi", "gold_entities"))
        self.assertFalse(any("answer" in field for field in task._fields))

    def test_prediction_unchanged_when_answer_fields_change(self):
        base = {"qid": "x1", "question_hi": "किस पार्टी", "gold_entities": ["Q1"]}
        for system in ("B1", "B2", "B3", "P1"):
            digests = []
            for answer in (["Q2"], ["Q3"], ["Q2", "Q3"]):
                record = {**base, "answer_qids": answer,
                          "answer_labels": {q: {"en": q, "hi": None} for q in answer}}
                task = loader.build_task_input(record)
                pred = run_node7.predict(task, self.snapshot, system, self.config, self.cues, self.weights)
                digests.append(run_node7.digest_prediction(pred))
            self.assertEqual(len(set(digests)), 1, f"{system} 预测随答案字段变化，存在泄漏")


if __name__ == "__main__":
    unittest.main()
