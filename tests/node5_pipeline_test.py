#!/usr/bin/env python3
"""节点 5 关键单元测试：评价归一化/多答案、候选子图与 cap、模板排序、线索词边界、官方口径封装。

运行：python3 -m unittest tests.node5_pipeline_test -v
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "pipeline"))

import evaluate as ev
import official_metrics
import subgraph as sg
import template_answer as ta

CUES = ta.build_cues([
    {"cue_id": "party", "patterns": ["पार्टी"], "predicates": ["P102"]},
    {"cue_id": "spouse", "patterns": ["पत्नी"], "predicates": ["P26"]},
    {"cue_id": "author", "patterns": ["लेखक"], "predicates": ["P50"]},
])
WEIGHTS = {"last_hop_match": 2.0, "middle_hop_match": 1.0, "first_hop_match": 1.0}


class TestEvaluate(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(ev.normalize_qid(" q42 "), "Q42")
        self.assertEqual(ev.normalize_qid("q42"), "Q42")
        self.assertEqual(ev.normalize_qid("q42", "none"), "q42")

    def test_hit_multi_answer_any(self):
        self.assertTrue(ev.hit_at_1("Q2", ["Q1", "Q2"]))
        self.assertFalse(ev.hit_at_1("Q3", ["Q1", "Q2"]))
        self.assertFalse(ev.hit_at_1(None, ["Q1"]))
        self.assertFalse(ev.hit_at_1("Q1", []))

    def test_hit_exact_set(self):
        self.assertTrue(ev.hit_at_1("Q2", ["Q2"], multi_answer="exact_set"))
        self.assertFalse(ev.hit_at_1("Q2", ["Q1", "Q2"], multi_answer="exact_set"))

    def test_normalize_gold_dedup(self):
        self.assertEqual(ev.normalize_gold(["q1", "Q1", " Q2 "]), ["Q1", "Q2"])

    def test_failure_taxonomy(self):
        base = dict(subgraph_ok=True, has_candidates=True, gold_in_candidates=False,
                    gold_in_nodes=False, cap_dropped=False, truncated_by="none")
        self.assertEqual(ev.classify_failure(hit=True, **base), ev.FAIL_HIT)
        self.assertEqual(ev.classify_failure(hit=False, **{**base, "subgraph_ok": False}), ev.FAIL_NO_SUBGRAPH)
        self.assertEqual(ev.classify_failure(hit=False, **{**base, "cap_dropped": True}), ev.FAIL_CAP_DROPPED)
        self.assertEqual(ev.classify_failure(hit=False, **{**base, "truncated_by": "rows"}), ev.FAIL_TRUNCATED)
        self.assertEqual(ev.classify_failure(hit=False, **base), ev.FAIL_BEYOND_2HOP)
        self.assertEqual(ev.classify_failure(hit=False, **{**base, "gold_in_nodes": True}),
                         ev.FAIL_IN_NODES_NOT_ON_PATH)
        self.assertEqual(ev.classify_failure(hit=False, **{**base, "gold_in_candidates": True}), ev.FAIL_RANKING)


class TestSubgraph(unittest.TestCase):
    def test_one_and_two_hop(self):
        triples = [["Q1", "P1", "Q2"], ["Q1", "P1", "Q3"], ["Q2", "P2", "Q9"]]
        graph = sg.build_subgraph(triples, ["Q1"], max_edges=100, max_candidates=100)
        self.assertEqual(set(graph.candidates), {"Q2", "Q3", "Q9"})
        self.assertEqual(graph.candidates["Q2"].hop, 1)
        self.assertEqual(graph.candidates["Q9"].hop, 2)
        self.assertIn((("Q1", "P1", "Q2"), ("Q2", "P2", "Q9")), graph.candidates["Q9"].paths)

    def test_seed_excluded_and_self_loop(self):
        triples = [["Q1", "P1", "Q1"], ["Q1", "P1", "Q2"], ["Q2", "P2", "Q2"]]
        graph = sg.build_subgraph(triples, ["Q1"], max_edges=100, max_candidates=100)
        self.assertNotIn("Q1", graph.candidates)
        for cand in graph.candidates.values():
            for path in cand.paths:
                nodes = [path[0][0]] + [edge[2] for edge in path]
                self.assertEqual(len(nodes), len(set(nodes)), f"路径存在重复节点: {path}")

    def test_edge_cap(self):
        triples = [["Q1", "P1", f"Q{i}"] for i in range(2, 12)]
        graph = sg.build_subgraph(triples, ["Q1"], max_edges=5, max_candidates=100)
        self.assertEqual(graph.edges_used, 5)
        self.assertEqual(graph.edges_total, 10)
        self.assertEqual(len(graph.candidates), 5)

    def test_candidate_cap_and_dropped(self):
        triples = [["Q1", "P1", "Q2"], ["Q2", "P2", "Q9"], ["Q1", "P1", "Q3"]]
        graph = sg.build_subgraph(triples, ["Q1"], max_edges=100, max_candidates=1)
        self.assertEqual(graph.n_candidates(), 1)
        self.assertTrue(graph.dropped_candidates)
        self.assertEqual(graph.cap["candidates_total"], 3)

    def test_switches(self):
        triples = [["Q1", "P1", "Q1"]]
        keep = sg.build_subgraph(triples, ["Q1"], require_simple_path=False,
                                 exclude_seed_from_candidates=False, max_edges=10, max_candidates=10)
        self.assertIn("Q1", keep.candidates)
        drop = sg.build_subgraph(triples, ["Q1"], max_edges=10, max_candidates=10)
        self.assertNotIn("Q1", drop.candidates)


class TestTemplateAnswer(unittest.TestCase):
    def _graph(self):
        triples = [
            ["Q1", "P102", "Q10"],        # 1 跳命中政党
            ["Q1", "P50", "Q20"],          # 1 跳作者（不命中）
            ["Q20", "P102", "Q11"],        # 2 跳命中政党
        ]
        return sg.build_subgraph(triples, ["Q1"], max_edges=100, max_candidates=100)

    def test_two_hop_preferred_over_one_hop(self):
        ranked = ta.rank(self._graph(), ta.match_cues("किस पार्टी", CUES), WEIGHTS)
        self.assertEqual(ranked[0].candidate.qid, "Q11")
        self.assertTrue(ranked[0].two_hop_supported)
        self.assertLess(ranked[1].score, ranked[0].score)

    def test_no_cue_fallback_deterministic(self):
        ranked = ta.rank(self._graph(), [], WEIGHTS)
        self.assertEqual([r.candidate.qid for r in ranked], ["Q10", "Q20", "Q11"])

    def test_word_boundary(self):
        self.assertEqual([c.cue_id for c in ta.match_cues("राष्ट्रपति कौन था", CUES)], [])
        self.assertEqual([c.cue_id for c in ta.match_cues("उसकी पत्नी कौन थी", CUES)], ["spouse"])


class TestOfficialWrapper(unittest.TestCase):
    def test_official_answers(self):
        self.assertEqual(official_metrics.official_answers(
            {"answer": {"answerType": "entity", "answer": [{"name": "Q1"}, {"name": "Q2"}]}}), ["Q1", "Q2"])
        self.assertIsNone(official_metrics.official_answers({"answer": {"answer": None}}))


if __name__ == "__main__":
    unittest.main()
