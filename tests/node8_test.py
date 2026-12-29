#!/usr/bin/env python3
"""节点 8 单元测试：四特征、qa_sim 替代实现、ECE、τ 选择、校准可复现、无答案泄漏、配置校验。

运行：.venv/bin/python -m unittest tests.node8_test -v
"""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "pipeline"))

import full as F
import loader
import run_node7
import run_node8
import template_answer as ta

FEATURE_CFG = {
    "names": list(F.FEATURE_NAMES),
    "w_len": 1.0,
    "w_rel": 1.0,
    "margin_epsilon": 1e-9,
    "qa_sim": {
        "mode": "char_ngram_jaccard_plus_cue_hit",
        "ngram": 3,
        "label_langs": ["hi", "en", "mul"],
        "weight_label": 0.5,
        "weight_cue": 0.5,
    },
}


class TestQaSim(unittest.TestCase):
    def test_char_jaccard(self):
        self.assertAlmostEqual(F.char_jaccard("abc", "abc"), 1.0)
        self.assertAlmostEqual(F.char_jaccard("abc", "xyz"), 0.0)
        self.assertAlmostEqual(F.char_jaccard("abcd", "abce"), 1.0 / 3.0)

    def test_label_similarity_prefers_available_language(self):
        row = {"hi": None, "en": "Boston", "mul": None}
        sim_en = F.label_similarity("Boston", row, ["hi", "en", "mul"])
        self.assertAlmostEqual(sim_en, 1.0)
        self.assertAlmostEqual(F.label_similarity("Boston", {"hi": None}, ["hi", "en"]), 0.0)

    def test_qa_sim_combines_label_and_cue(self):
        row = {"top_qid": "Q2", "top_score": 2.0, "second_score": 1.0, "path_cost": 4.0,
               "path": [["Q1", "P1", "Q5"], ["Q5", "P2", "Q2"]], "cue_predicates": ["P1"]}
        feats = F.extract_features(row, "बोस्टन", {"hi": "बोस्टन"}, FEATURE_CFG)
        self.assertAlmostEqual(feats["qa_sim"], 1.0)  # 0.5×1 + 0.5×1


class TestFeatures(unittest.TestCase):
    def test_exact_values_and_ranges(self):
        row = {"top_qid": "Q2", "top_score": 3.0, "second_score": 1.0, "path_cost": 3.0,
               "path": [["Q1", "P1", "Q5"], ["Q5", "P2", "Q2"]], "cue_predicates": []}
        feats = F.extract_features(row, "प्रश्न", {"en": "Answer"}, FEATURE_CFG)
        self.assertAlmostEqual(feats["path_cost_norm"], 0.75)
        self.assertAlmostEqual(feats["path_len_norm"], 1.0)
        self.assertAlmostEqual(feats["margin_rel"], round(2.0 / 3.0, 6))
        self.assertGreaterEqual(feats["qa_sim"], 0.0)
        self.assertLessEqual(feats["qa_sim"], 1.0)

    def test_min_path_len_uses_shortest_alternative(self):
        """v1.1.9：候选有 1 跳替代 → 0.5；否则 2 跳 → 1.0。"""
        base = {"top_qid": "Q2", "top_score": 2.0, "second_score": 0.0, "path_cost": 3.0,
                "path": [["Q1", "P1", "Q5"], ["Q5", "P2", "Q2"]], "cue_predicates": []}
        self.assertAlmostEqual(F.extract_features({**base, "min_path_len": 1}, "q", None, FEATURE_CFG)["path_len_norm"], 0.5)
        self.assertAlmostEqual(F.extract_features({**base, "min_path_len": 2}, "q", None, FEATURE_CFG)["path_len_norm"], 1.0)

    def test_missing_top_returns_none(self):
        self.assertIsNone(F.extract_features({"top_qid": None}, "q", None, FEATURE_CFG))

    def test_no_second_candidate_margin_zero(self):
        row = {"top_qid": "Q2", "top_score": 2.0, "second_score": None, "path_cost": 2.0,
               "path": [["Q1", "P1", "Q2"]], "cue_predicates": ["P1"]}
        feats = F.extract_features(row, "q", None, FEATURE_CFG)
        self.assertAlmostEqual(feats["margin_rel"], 0.0)

    def test_values_clipped_to_unit_interval(self):
        row = {"top_qid": "Q2", "top_score": 0.0, "second_score": 9.0, "path_cost": 99.0,
               "path": [], "cue_predicates": []}
        feats = F.extract_features(row, "q", None, FEATURE_CFG)
        for name in F.FEATURE_NAMES:
            self.assertGreaterEqual(feats[name], 0.0)
            self.assertLessEqual(feats[name], 1.0)


class TestCalibrationMetrics(unittest.TestCase):
    def test_perfectly_calibrated_ece_zero(self):
        probs = [0.1] * 10
        labels = [1] + [0] * 9
        out = F.expected_calibration_error(probs, labels, 5)
        self.assertAlmostEqual(out["ece"], 0.0)
        self.assertEqual(sum(b["n"] for b in out["bins"]), 10)

    def test_known_ece(self):
        out = F.expected_calibration_error([0.2, 0.8], [0, 1], 5)
        self.assertAlmostEqual(out["ece"], 0.2)
        self.assertEqual([b["n"] for b in out["bins"]], [0, 1, 0, 0, 1])

    def test_brier(self):
        self.assertAlmostEqual(F.brier_score([0.2, 0.9], [0, 1]), (0.04 + 0.01) / 2)


class TestThreshold(unittest.TestCase):
    CFG = {"min": 0.0, "max": 1.0, "step": 0.01, "min_coverage": 0.6,
           "objective": "min_answered_error"}

    def test_selects_lowest_error_under_coverage_constraint(self):
        probs = [0.9, 0.8, 0.7, 0.2, 0.1]
        labels = [1, 1, 0, 0, 0]
        out = F.select_threshold(probs, labels, self.CFG)
        # τ∈[0.21,0.70] 的覆盖与已答错误率相同，按 tie-break 取更小 τ
        self.assertAlmostEqual(out["tau"], 0.21)
        self.assertAlmostEqual(out["selected"]["coverage"], 0.6)
        self.assertAlmostEqual(out["selected"]["answered_error"], round(1.0 / 3.0, 6))
        self.assertEqual(len(out["sensitivity"]), 3)
        self.assertEqual([s["delta"] for s in out["sensitivity"]], [-0.05, 0.0, 0.05])

    def test_tau_zero_when_no_other_feasible_point(self):
        probs = [0.001, 0.002, 0.8]
        labels = [0, 0, 1]
        out = F.select_threshold(probs, labels, self.CFG)
        self.assertAlmostEqual(out["tau"], 0.0)
        self.assertAlmostEqual(out["selected"]["coverage"], 1.0)


class TestApplyModel(unittest.TestCase):
    def test_manual_linear_and_platt(self):
        artifact = {"model": {"coef": [1.0, 0.0, 0.0, 0.0], "intercept": 0.0},
                    "calibration": {"mode": "none"}}
        feats = {"path_cost_norm": 0.0, "path_len_norm": 0.0, "margin_rel": 0.0, "qa_sim": 0.0}
        self.assertAlmostEqual(F.apply_model(artifact, feats), 0.5)

        platt = {"model": {"coef": [0.0, 0.0, 0.0, 0.0], "intercept": 0.0},
                 "calibration": {"mode": "platt", "coef": [2.0], "intercept": -1.0}}
        self.assertAlmostEqual(F.apply_model(platt, feats), F.sigmoid(-1.0))


class TestFitCalibration(unittest.TestCase):
    CFG = {"outer_folds": 5, "inner_folds": 3, "C": [0.01, 0.1, 1.0, 10.0],
           "penalty": "l2", "solver": "lbfgs", "max_iter": 2000,
           "scoring": "neg_log_loss", "ece_bins": 5, "ece_threshold": 0.05, "platt_C": 1.0}

    @staticmethod
    def sample():
        X, y, cats = [], [], []
        cats_pool = ["a", "b", "c", "d"]
        for i in range(120):
            x0 = (i % 20) / 19.0
            x1 = ((i * 7) % 20) / 19.0
            label = 1 if (x0 > 0.55 or (x0 > 0.3 and x1 > 0.8)) else 0
            X.append([x0, x1, 0.5, 0.5])
            y.append(label)
            cats.append(cats_pool[i % 4])
        return X, y, cats

    def test_oof_covers_all_and_is_reproducible(self):
        X, y, cats = self.sample()
        first = F.fit_calibration(X, y, cats, self.CFG, seed=20261227)
        second = F.fit_calibration(X, y, cats, self.CFG, seed=20261227)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        self.assertEqual(first["oof"]["n"], len(y))
        self.assertEqual(len(first["oof"]["probs"]), len(y))
        self.assertEqual(len(first["folds"]), 5)
        self.assertIn(first["C_final"], self.CFG["C"])
        self.assertTrue(0.0 <= first["oof"]["ece"]["ece"] <= 1.0)
        self.assertLess(first["oof"]["ece"]["ece"], 0.2)  # 可学习数据不应严重失准
        probs = first["oof"]["probs"]
        pos = [p for p, v in zip(probs, y) if v == 1]
        neg = [p for p, v in zip(probs, y) if v == 0]
        self.assertGreater(sum(pos) / len(pos), sum(neg) / len(neg))
        self.assertLess(first["sklearn_vs_manual_max_abs_diff"], 1e-9)


class TestNoAnswerLeak(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "configs", "node7_systems.json"), "r", encoding="utf-8") as f:
            self.config = json.load(f)
        with open(os.path.join(ROOT, "configs", "node5_smoke.json"), "r", encoding="utf-8") as f:
            cue_cfg = json.load(f)["template_answer"]
        self.cues = ta.build_cues(cue_cfg["answer_cues"])
        self.weights = cue_cfg["weights"]
        self.snapshot = {"triples": [["Q1", "P1", "Q2"], ["Q2", "P2", "Q3"]], "truncated_by": "none"}

    def test_compact_prediction_unchanged_when_answer_fields_change(self):
        base = {"qid": "x1", "question_hi": "किस पार्टी", "gold_entities": ["Q1"]}
        digests = []
        for answer in (["Q2"], ["Q3"], []):
            record = {**base, "answer_qids": answer,
                      "answer_labels": {q: {"en": q, "hi": None} for q in answer}}
            task = loader.build_task_input(record)
            row = run_node8.compact_predict(task, self.snapshot, self.config, self.cues, self.weights)
            digests.append(row["digest"])
        self.assertEqual(len(set(digests)), 1)


class TestConfigValidation(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "configs", "node8_full.json"), "r", encoding="utf-8") as f:
            self.config = json.load(f)
        with open(os.path.join(ROOT, "configs", "node7_systems.json"), "r", encoding="utf-8") as f:
            self.node7 = json.load(f)

    def test_valid_config_passes(self):
        run_node8.validate_config(self.config, self.node7)

    def test_extra_feature_rejected(self):
        bad = json.loads(json.dumps(self.config))
        bad["features"]["names"] = F.FEATURE_NAMES + ["extra"]
        with self.assertRaises(ValueError):
            run_node8.validate_config(bad, self.node7)

    def test_wrong_c_grid_rejected(self):
        bad = json.loads(json.dumps(self.config))
        bad["calibration"]["C"] = [0.1, 1.0]
        with self.assertRaises(ValueError):
            run_node8.validate_config(bad, self.node7)

    def test_coverage_constraint_frozen(self):
        bad = json.loads(json.dumps(self.config))
        bad["calibration"]["tau"]["min_coverage"] = 0.5
        with self.assertRaises(ValueError):
            run_node8.validate_config(bad, self.node7)


if __name__ == "__main__":
    unittest.main()
