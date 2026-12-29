#!/usr/bin/env python3
"""节点 8 前端冒烟：真实启动 FastAPI，再用 Streamlit AppTest 跑前端脚本，验证"请求确实到达后台"。

运行：.venv/bin/python -m unittest tests.node8_frontend_smoke -v
不联网：后台与前端都只访问 127.0.0.1；不使用写死的演示答案。
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["OFFLINE"] = "1"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def first_dev_case():
    path = os.path.join(ROOT, "data", "processed", "mintaka_dev_hi_multihop_entity.jsonl")
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rec = json.loads(line)
                return rec["qid"], rec["question_hi"], rec["gold_entities"]
    raise RuntimeError("dev processed 为空")


class TestFrontendSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="node8_frontend_")
        cls.log_path = os.path.join(cls.tmpdir, "api_requests.jsonl")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.out = open(os.path.join(cls.tmpdir, "uvicorn.out"), "w+", encoding="utf-8")
        cls.err = open(os.path.join(cls.tmpdir, "uvicorn.err"), "w+", encoding="utf-8")
        env = {**os.environ, "OFFLINE": "1", "API_LOG_PATH": cls.log_path,
               "PYTHONIOENCODING": "utf-8"}
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "src.api.app:app",
             "--host", "127.0.0.1", "--port", str(cls.port)],
            cwd=ROOT, env=env, stdout=cls.out, stderr=cls.err,
        )
        deadline = time.time() + 120
        last_err = None
        while time.time() < deadline:
            if cls.proc.poll() is not None:
                break
            try:
                resp = httpx.get(cls.base + "/api/health", timeout=2)
                if resp.status_code == 200:
                    break
            except httpx.HTTPError as exc:
                last_err = exc
            time.sleep(0.5)
        else:
            raise RuntimeError(f"后台启动超时: {last_err}")
        if cls.proc.poll() is not None:
            cls.err.seek(0)
            raise RuntimeError("后台启动失败: " + cls.err.read()[-2000:])
        os.environ["API_BASE_URL"] = cls.base
        cls.qid, cls.question, cls.seeds = first_dev_case()
        with open(os.path.join(ROOT, "data", "snapshot", "manifest.json"), "r", encoding="utf-8") as f:
            cls.manifest_version = json.load(f)["manifest_version"]

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.terminate()
            cls.proc.wait(timeout=15)
        except Exception:
            cls.proc.kill()
        cls.out.close()
        cls.err.close()

    def _app(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(os.path.join(ROOT, "frontend", "streamlit_app.py"),
                               default_timeout=120)
        at.run()
        self.assertEqual(list(at.exception), [], "前端首屏异常")
        return at

    def _submit(self, at, question, seeds, mode):
        at.text_area[0].set_value(question)
        at.text_input[0].set_value(",".join(seeds))
        at.selectbox[0].set_value(mode)
        at.run()
        at.button[0].click().run()
        self.assertEqual(list(at.exception), [], "前端提交后异常")
        return at.session_state["result"]

    def _log_rows(self):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path, "r", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def test_default_mode_is_b3(self):
        at = self._app()
        self.assertEqual(at.selectbox[0].value, "B3")
        at.text_area[0].set_value(self.question)
        at.text_input[0].set_value(",".join(self.seeds))
        at.run()
        at.button[0].click().run()
        self.assertEqual(list(at.exception), [], "默认模式提交后异常")
        result = at.session_state["result"]
        self.assertEqual(result["system_mode"], "B3")
        self.assertIsNone(result["calibrated_confidence"])
        self.assertIsNone(result["threshold"])
        md = "\n".join(str(m.value) for m in at.markdown)
        self.assertIn("未校准", md + "\n" + "\n".join(str(m.value) for m in at.metric))

    def test_full_request_reaches_backend_and_renders(self):
        at = self._app()
        # 侧边栏显示后台在线与冻结 τ，说明首屏真实调用了 /api/health 与 /api/config
        self.assertTrue(any("后台在线" in str(item.value) for item in at.success))
        self.assertTrue(any("冻结 τ" in str(item.value) for item in at.markdown))

        result = self._submit(at, self.question, self.seeds, "Full")
        self.assertEqual(result["system_mode"], "Full")
        self.assertEqual(result["snapshot_version"], self.manifest_version)
        self.assertIn(result["request_id"], [r.get("request_id") for r in self._log_rows()])
        arrived = [r for r in self._log_rows() if r.get("request_id") == result["request_id"]][0]
        self.assertEqual(arrived["event"], "ask")
        self.assertEqual(arrived["system_mode"], "Full")
        self.assertEqual(arrived["question"], self.question)

        labels = [str(m.label) for m in at.metric]
        for label in ("置信度", "是否拒答", "延迟", "模式"):
            self.assertIn(label, labels)
        if result["abstained"]:
            self.assertTrue(any("已拒答" in str(w.value) for w in at.warning))
        else:
            self.assertTrue(at.success)
            if result["path"]:
                self.assertTrue(at.dataframe)
        md = "\n".join(str(m.value) for m in at.markdown)
        if result["answer"]:
            self.assertIn(result["answer"]["qid"], md + "\n" + "\n".join(str(s.value) for s in at.success))

    def test_low_confidence_or_abstain_on_unsupported_question(self):
        at = self._app()
        result = self._submit(at, "यह क्या है?", self.seeds, "Full")
        self.assertTrue(result["abstained"] or result["low_confidence"],
                        f"无依据问题未触发拒答或低置信提示: {result}")
        if result["low_confidence"] and not result["abstained"]:
            self.assertTrue(any("低置信提示" in str(i.value) for i in at.info))

    def test_mode_switch_to_baseline(self):
        at = self._app()
        result = self._submit(at, self.question, self.seeds, "B1")
        self.assertEqual(result["system_mode"], "B1")
        self.assertIsNone(result["calibrated_confidence"])
        self.assertIsNone(result["threshold"])
        md = "\n".join(str(m.value) for m in at.markdown)
        self.assertIn("未校准", md + "\n" + "\n".join(str(m.value) for m in at.metric))


if __name__ == "__main__":
    unittest.main()
