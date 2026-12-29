#!/usr/bin/env python3
"""节点 8 API 契约测试：/api/health、/api/ask、/api/config 与 S10.5 错误码。

运行：.venv/bin/python -m unittest tests.node8_api_test -v
使用 FastAPI TestClient（进程内），不联网；请求日志写到临时文件，避免污染 results/。
"""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src", "pipeline"))

LOG_PATH = os.path.join(tempfile.mkdtemp(prefix="node8_api_log_"), "api_requests.jsonl")
os.environ["OFFLINE"] = "1"
os.environ["API_LOG_PATH"] = LOG_PATH

import loader  # noqa: E402


def first_dev_case():
    path = os.path.join(ROOT, "data", "processed", "mintaka_dev_hi_multihop_entity.jsonl")
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rec = json.loads(line)
                return rec["question_hi"], rec["gold_entities"]
    raise RuntimeError("dev processed 为空")


class TestApiContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import src.api.app as appmod
        from fastapi.testclient import TestClient
        cls.appmod = appmod
        cls.client = TestClient(appmod.app)
        cls.service = appmod.app.state.service
        cls.question, cls.seeds = first_dev_case()

    def assert_error_body(self, resp, status, code):
        self.assertEqual(resp.status_code, status, resp.text)
        body = resp.json()
        self.assertEqual(set(body), {"error"})
        self.assertEqual(body["error"]["code"], code)
        self.assertTrue(body["error"]["message"])
        self.assertTrue(body["error"]["request_id"].startswith("req-"))

    # ------------------------------------------------------------ health
    def test_health(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["offline"])
        self.assertTrue(body["version"])
        snap = body["snapshot"]
        self.assertTrue(snap["loaded"])
        self.assertTrue(snap["manifest_version"])
        self.assertTrue(snap["index_id"])
        self.assertTrue(snap["index_observed_at"])

    # ------------------------------------------------------------ config
    def test_config_echo(self):
        resp = self.client.get("/api/config")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["modes"], ["B1", "B2", "B3", "P1", "Full"])
        self.assertEqual(body["caps"], {"max_edges": 4000, "max_candidates": 1200})
        self.assertEqual(body["calibration"]["features"],
                         ["path_cost_norm", "path_len_norm", "margin_rel", "qa_sim"])
        self.assertEqual(sorted(body["calibration"]["C"]), [0.01, 0.1, 1.0, 10.0])
        self.assertEqual(body["calibration"]["mode"], self.service.model["calibration"]["mode"])
        self.assertAlmostEqual(body["calibration"]["tau"], self.service.tau)
        self.assertRegex(body["calibration"]["model_sha256"], r"^[0-9a-f]{64}$")
        expected = loader.sha256_file(self.service.model_path)
        self.assertEqual(body["calibration"]["model_sha256"], expected)
        self.assertEqual(set(body["snapshot"]["source"]),
                         {"endpoint", "spec_endpoint", "stats_url", "index_id",
                          "index_description", "index_observed_at"})
        self.assertTrue(all(body["snapshot"]["source"].values()))
        self.assertEqual(body["snapshot"]["manifest_version"],
                         self.service.manifest.get("manifest_version"))
        self.assertFalse(body["llm"]["enabled"])
        self.assertNotIn("paths", body)
        self.assertNotIn(ROOT, json.dumps(body, ensure_ascii=False))

    # ------------------------------------------------------------ 默认 B3 与可选开关
    def test_config_default_b3(self):
        body = self.client.get("/api/config").json()
        self.assertEqual(body["default_system"], "B3")
        self.assertEqual(body["available_systems"], ["B1", "B2", "B3", "P1", "Full"])
        self.assertFalse(body["astar_enabled"])
        self.assertFalse(body["calibration_enabled"])
        self.assertEqual(body["switches"]["astar"]["enable_with"], ["P1", "Full"])
        self.assertEqual(body["switches"]["calibration"]["enable_with"], ["Full"])
        self.assertEqual(body["snapshot"]["splits"], ["dev", "test"])

    def test_ask_defaults_to_b3(self):
        resp = self.client.post("/api/ask", json={
            "question": self.question, "language": "hi", "seed_qids": list(self.seeds)})
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["system_mode"], "B3")
        self.assertIsNone(body["calibrated_confidence"])
        self.assertIsNone(body["threshold"])
        self.assertFalse(body["low_confidence"])

    def test_ask_system_alias_lowercase(self):
        full = self.client.post("/api/ask", json={
            "question": self.question, "system": "full", "language": "hi",
            "seed_qids": list(self.seeds)}).json()
        self.assertEqual(full["system_mode"], "Full")
        self.assertIsNotNone(full["threshold"])
        p1 = self.client.post("/api/ask", json={
            "question": self.question, "system": "p1", "language": "hi",
            "seed_qids": list(self.seeds)}).json()
        self.assertEqual(p1["system_mode"], "P1")
        self.assertIsNone(p1["calibrated_confidence"])
        self.assertIsNone(p1["threshold"])
        b3 = self.client.post("/api/ask", json={
            "question": self.question, "system": "b3", "language": "hi",
            "seed_qids": list(self.seeds)}).json()
        self.assertEqual(b3["system_mode"], "B3")

    def test_ask_system_alias_unknown(self):
        self.assert_error_body(
            self.client.post("/api/ask", json={"question": "x", "system": "b9"}),
            400, "unknown_system_mode")

    # ------------------------------------------------------------ ask 正常
    def test_ask_full_contract(self):
        resp = self.client.post("/api/ask", json={
            "question": self.question, "system_mode": "Full", "language": "hi",
            "seed_qids": list(self.seeds)})
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        for key in ("request_id", "answer", "citations", "path", "raw_score",
                    "calibrated_confidence", "abstained", "threshold", "system_mode",
                    "latency_ms", "snapshot_version"):
            self.assertIn(key, body)
        self.assertEqual(body["system_mode"], "Full")
        self.assertEqual(body["threshold"], self.service.tau)
        self.assertTrue(0.0 <= body["calibrated_confidence"] <= 1.0)
        self.assertGreaterEqual(body["latency_ms"], 0.0)
        self.assertEqual(body["snapshot_version"], self.service.manifest.get("manifest_version"))
        if not body["abstained"]:
            self.assertIsNotNone(body["answer"])
            self.assertTrue(body["answer"]["qid"].startswith("Q"))
            self.assertTrue(body["path"])
            for edge in body["path"]:
                self.assertEqual(set(edge), {"s", "p", "o"})
        roles = {c["role"] for c in body["citations"]}
        self.assertTrue(roles)

    def test_ask_is_deterministic_except_latency(self):
        payload = {"question": self.question, "system_mode": "Full", "language": "hi",
                   "seed_qids": list(self.seeds)}
        first = self.client.post("/api/ask", json=payload).json()
        second = self.client.post("/api/ask", json=payload).json()
        for key in ("answer", "path", "raw_score", "calibrated_confidence", "abstained", "threshold"):
            self.assertEqual(first[key], second[key], key)

    def test_ask_baseline_has_null_confidence(self):
        resp = self.client.post("/api/ask", json={
            "question": self.question, "system_mode": "B1", "language": "hi",
            "seed_qids": list(self.seeds)})
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertIsNone(body["calibrated_confidence"])
        self.assertIsNone(body["threshold"])
        self.assertFalse(body["abstained"])  # B1 未校准，不做 τ 拒答

    def test_low_confidence_flag_consistent(self):
        resp = self.client.post("/api/ask", json={
            "question": self.question, "system_mode": "Full", "language": "hi",
            "seed_qids": list(self.seeds)}).json()
        if resp["calibrated_confidence"] is not None:
            self.assertEqual(resp["low_confidence"], resp["calibrated_confidence"] < 0.1)

    def test_abstain_when_threshold_high(self):
        original = self.service.tau
        try:
            self.service.tau = 1.01
            body = self.client.post("/api/ask", json={
                "question": self.question, "system_mode": "Full", "language": "hi",
                "seed_qids": list(self.seeds)}).json()
            self.assertTrue(body["abstained"])
            self.assertIsNone(body["answer"])
            self.assertEqual(body["threshold"], 1.01)
        finally:
            self.service.tau = original

    # ------------------------------------------------------------ ask 错误
    def test_missing_question(self):
        self.assert_error_body(
            self.client.post("/api/ask", json={"question": "   ", "system_mode": "Full"}),
            400, "missing_question")

    def test_unknown_mode(self):
        self.assert_error_body(
            self.client.post("/api/ask", json={"question": "x", "system_mode": "B9"}),
            400, "unknown_system_mode")

    def test_unsupported_language(self):
        self.assert_error_body(
            self.client.post("/api/ask", json={"question": "x", "system_mode": "Full", "language": "en"}),
            400, "unsupported_language")

    def test_missing_seed_qids(self):
        self.assert_error_body(
            self.client.post("/api/ask", json={"question": "अज्ञात प्रश्न", "system_mode": "Full"}),
            400, "missing_seed_qids")

    def test_snapshot_missing(self):
        self.assert_error_body(
            self.client.post("/api/ask", json={"question": "x", "system_mode": "Full",
                                               "seed_qids": ["Q999999999"]}),
            422, "snapshot_missing")

    def test_service_unavailable_returns_503(self):
        original = self.service.loaded
        original_resource = self.service.error_resource
        try:
            self.service.loaded = False
            # 模拟异常文本里带绝对路径：对外仍必须脱敏为 basename
            self.service.error_resource = os.path.join(ROOT, "data", "snapshot", "dev.jsonl")
            for method, path in (("get", "/api/health"), ("get", "/api/config")):
                resp = getattr(self.client, method)(path)
                self.assert_error_body(resp, 503, "snapshot_not_loaded")
                self.assertNotIn("/", resp.text)
            resp = self.client.post("/api/ask", json={"question": "x", "system_mode": "Full"})
            self.assert_error_body(resp, 503, "snapshot_not_loaded")
            self.assertNotIn("/", resp.text)
        finally:
            self.service.loaded = original
            self.service.error_resource = original_resource

    def test_bad_path_503_is_sanitized_end_to_end(self):
        """真实坏路径配置：503 响应体不得出现 `/`，只保留错误码与资源 basename。"""
        with open(os.path.join(ROOT, "configs", "node8_full.json"), "r", encoding="utf-8") as f:
            bad = json.load(f)
        bad["paths"]["manifest"] = "/nonexistent/dir/manifest.json"
        tmpdir = tempfile.mkdtemp(prefix="node8_badcfg_")
        path = os.path.join(tmpdir, "bad.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bad, f, ensure_ascii=False)
        from fastapi.testclient import TestClient
        app = self.appmod.create_app(path)
        client = TestClient(app)
        for method, url in (("get", "/api/health"), ("get", "/api/config")):
            resp = getattr(client, method)(url)
            self.assertEqual(resp.status_code, 503)
            self.assert_error_body(resp, 503, "snapshot_not_loaded")
            self.assertNotIn("/", resp.text)
            self.assertNotIn("nonexistent", resp.text)
        resp = client.post("/api/ask", json={"question": "x", "system_mode": "Full"})
        self.assert_error_body(resp, 503, "snapshot_not_loaded")
        self.assertNotIn("/", resp.text)

    # ------------------------------------------------------------ 日志
    def test_request_and_abstain_log(self):
        self.client.post("/api/ask", json={
            "question": self.question, "system_mode": "Full", "language": "hi",
            "seed_qids": list(self.seeds)})
        original = self.service.tau
        try:
            self.service.tau = 1.01
            self.client.post("/api/ask", json={
                "question": self.question, "system_mode": "Full", "language": "hi",
                "seed_qids": list(self.seeds)})
        finally:
            self.service.tau = original
        with open(LOG_PATH, "r", encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        asks = [r for r in rows if r.get("event") == "ask"]
        self.assertTrue(asks)
        self.assertTrue(any(r["abstained"] for r in asks))
        self.assertTrue(all("latency_ms" in r for r in asks))
        self.assertTrue(all("request_id" in r for r in asks))


if __name__ == "__main__":
    unittest.main()
