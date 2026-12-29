#!/usr/bin/env python3
"""节点 9 单元测试：B0 规则、Abl-1 候选池/排序、配对 bootstrap、配置与效率统计。

运行：.venv/bin/python -m unittest tests.node9_test -v
不读取 test 划分，不评价指标。
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "pipeline"))

import loader
import run_node9
import template_answer as ta


def load_cfg():
    with open(os.path.join(ROOT, "configs", "node9_test.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def load_node7():
    with open(os.path.join(ROOT, "configs", "node7_systems.json"), "r", encoding="utf-8") as f:
        return json.load(f)


class TestB0(unittest.TestCase):
    def test_first_gold_entity(self):
        task = loader.TaskInput(qid="x", question_hi="q", gold_entities=("Q2", "Q9"))
        row = run_node9.predict_b0(task)
        self.assertEqual(row["pred_qid"], "Q2")
        self.assertFalse(row["abstained"])
        self.assertEqual(row["path"], [])

    def test_empty_seed_abstains(self):
        task = loader.TaskInput(qid="x", question_hi="q", gold_entities=())
        row = run_node9.predict_b0(task)
        self.assertIsNone(row["pred_qid"])
        self.assertTrue(row["abstained"])


class TestAbl1(unittest.TestCase):
    def setUp(self):
        self.cfg = load_cfg()
        self.node7 = load_node7()
        with open(os.path.join(ROOT, "configs", "node5_smoke.json"), "r", encoding="utf-8") as f:
            cue_cfg = json.load(f)["template_answer"]
        self.cues = ta.build_cues(cue_cfg["answer_cues"])
        self.weights = cue_cfg["weights"]
        self.snapshot = {"triples": [["Q1", "P1", "Q2"], ["Q2", "P2", "Q3"], ["Q1", "P9", "Q4"]],
                         "truncated_by": "none"}

    def test_depth2_pool_and_no_path_cost(self):
        task = loader.TaskInput(qid="x", question_hi="किस पार्टी", gold_entities=("Q1",))
        row = run_node9.predict_abl1(task, self.snapshot, self.node7, self.cues, self.weights, self.cfg)
        self.assertEqual(row["target_depth_used"], 2)
        self.assertEqual(row["pred_qid"], "Q3")
        self.assertEqual(row["hop"], 2)
        self.assertIsNone(row["path_cost"])
        self.assertEqual(len(row["path"]), 2)
        self.assertIsNone(row["expansions"])
        self.assertIn("Q3", row["pool_qids"])
        self.assertNotIn("Q2", row["pool_qids"])

    def test_features_only_two_dims(self):
        row = {"question": "किस पार्टी", "top_score": 2.0, "second_score": 0.0,
               "path": [["Q1", "P1", "Q2"]], "cue_predicates": ["P1"]}
        feats = run_node9.add_abl1_features(row, {"hi": "भारतीय जनता पार्टी"}, self.cfg)
        self.assertEqual(sorted(feats), ["margin_rel", "qa_sim"])
        self.assertGreaterEqual(feats["qa_sim"], 0.0)
        self.assertLessEqual(feats["qa_sim"], 1.0)

    def test_config_rejects_extra_features(self):
        bad = json.loads(json.dumps(self.cfg))
        bad["abl1"]["features"] = ["margin_rel", "qa_sim", "path_cost_norm"]
        with self.assertRaises(ValueError):
            run_node9.validate_config(bad, self.node7)


class TestBootstrap(unittest.TestCase):
    @staticmethod
    def per_item(hits_by_system, n=10):
        out = {}
        for system in run_node9.SYSTEMS:
            hits = hits_by_system.get(system, [0] * n)
            out[system] = [{"qid": f"q{i}", "hits1": hits[i], "em": hits[i], "f1": float(hits[i])}
                           for i in range(n)]
        return out

    CFG = {"n_resamples": 1000, "seed": 20261227, "ci": [2.5, 97.5], "method": "percentile",
           "paired_by": "qid"}

    def test_identical_systems_cross_zero(self):
        hits = [1, 0, 1, 0, 1, 0, 1, 0, 1, 0]
        boot = run_node9.bootstrap_metrics(self.per_item({"P1": hits, "B3": hits}), [f"q{i}" for i in range(10)], self.CFG)
        pair = boot["pairs"]["P1_vs_B3"]["hits1"]
        self.assertEqual(pair["point"], 0.0)
        self.assertTrue(pair["ci_crosses_zero"])
        self.assertEqual(pair["ci_low"], 0.0)
        self.assertEqual(pair["ci_high"], 0.0)

    def test_all_positive_difference_ci_positive(self):
        a = [1] * 10
        b = [0] * 10
        boot = run_node9.bootstrap_metrics(self.per_item({"P1": a, "B3": b}), [f"q{i}" for i in range(10)], self.CFG)
        pair = boot["pairs"]["P1_vs_B3"]["hits1"]
        self.assertEqual(pair["point"], 1.0)
        self.assertFalse(pair["ci_crosses_zero"])
        self.assertEqual(pair["ci_low"], 1.0)

    def test_qid_order_fingerprint(self):
        import hashlib
        qids = [f"q{i}" for i in range(10)]
        boot = run_node9.bootstrap_metrics(self.per_item({}), qids, self.CFG)
        self.assertEqual(boot["qid_order_sha256"],
                         hashlib.sha256("\n".join(qids).encode("utf-8")).hexdigest())
        self.assertEqual(boot["qid_count"], 10)


class TestLedger(unittest.TestCase):
    def test_first_test_run(self):
        self.assertEqual(run_node9.next_test_run_count({"entries": []}, False), 1)
        self.assertEqual(run_node9.next_test_run_count({}, False), 1)

    def test_second_run_requires_allow_flag(self):
        with self.assertRaises(RuntimeError):
            run_node9.next_test_run_count({"entries": [{"test_run_count": 1}]}, False)

    def test_second_run_counts_two_with_flag(self):
        self.assertEqual(
            run_node9.next_test_run_count({"entries": [{"test_run_count": 1}]}, True), 2)


class TestRender(unittest.TestCase):
    def _fixture(self):
        def metric(point=0.05, low=0.02, high=0.08):
            return {"point": point, "ci_low": low, "ci_high": high, "ci_crosses_zero": low <= 0 <= high}

        boot = {"systems": {s: {"hits1": metric(), "em": metric(), "f1": metric()}
                            for s in run_node9.SYSTEMS},
                "pairs": {"P1_vs_B3": {"hits1": metric(-0.018, -0.041, -0.005)},
                          "B3_vs_Full": {"hits1": metric(0.018, 0.005, 0.036)}}}
        coverage = {s: {"coverage": 1.0, "abstain_rate": 0.0} for s in run_node9.SYSTEMS}
        calibration = {"Full": {"brier": 0.03, "ece": {"ece": 0.02}}}
        efficiency = {s: {"latency_ms": {"n": 220, "mean": 1.0, "median": 1.0, "p95": 2.0, "max": 9.0},
                          "expansions": {"mean": 0.0}, "path_len": {"mean": 2.0}}
                      for s in run_node9.SYSTEMS}
        efficiency["process"] = {"peak_rss_kb": 1024, "peak_rss_mb": 1.0}
        efficiency["notes"] = {}
        return boot, coverage, calibration, efficiency

    def test_summary_lists_all_pairs_and_ablation_note(self):
        boot, coverage, calibration, efficiency = self._fixture()
        text = run_node9.render_summary("test", 220, boot, coverage, calibration, efficiency,
                                        ["a", "b"], {"a"}, {"a"}, 0.0, False, False)
        self.assertIn("P1_vs_B3", text)
        self.assertIn("B3_vs_Full", text)
        self.assertIn("组合效应，不可单独归因路径特征", text)
        self.assertIn("2/220", text)
        self.assertIn("进程峰值 RSS", text)

    def test_main_table_diff_block(self):
        boot, coverage, calibration, efficiency = self._fixture()
        text = run_node9.render_main_table("test", 220, boot, coverage, calibration, efficiency,
                                           ["a", "b"], {"a"}, {"a"})
        self.assertIn("2/220", text)
        self.assertIn("命中集合相同=True", text)
        self.assertIn("不可单独归因路径特征", text)


class TestStats(unittest.TestCase):
    def test_stats_empty_and_values(self):
        self.assertEqual(run_node9.stats([])["n"], 0)
        out = run_node9.stats([1.0, 2.0, 3.0, 4.0])
        self.assertEqual(out["n"], 4)
        self.assertAlmostEqual(out["mean"], 2.5)
        self.assertAlmostEqual(out["median"], 2.5)
        self.assertAlmostEqual(out["p95"], 4.0)


class TestConfig(unittest.TestCase):
    def test_valid_config(self):
        run_node9.validate_config(load_cfg(), load_node7())

    def test_bootstrap_must_be_1000(self):
        bad = load_cfg()
        bad["bootstrap"]["n_resamples"] = 200
        with self.assertRaises(ValueError):
            run_node9.validate_config(bad, load_node7())


if __name__ == "__main__":
    unittest.main()
