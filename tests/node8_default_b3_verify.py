#!/usr/bin/env python3
"""默认 B3 运行时核验（真实 HTTP）：/api/config 默认值、/api/ask 缺省走 B3、
B3 预测与节点 9 predictions_b3_test.jsonl 一致（抽查 20 条）、Full/P1 仍可用。

运行：
    OFFLINE=1 .venv/bin/python tests/node8_default_b3_verify.py
不联网（只访问 127.0.0.1），不写任何实验产物；结果写到
tests/node8_default_b3_verify_result.json 供留档。
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULT_PATH = os.path.join(ROOT, "tests", "node8_default_b3_verify_result.json")
SAMPLE_SIZE = 20
os.environ["OFFLINE"] = "1"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def load_jsonl(path):
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main() -> int:
    processed = {r["qid"]: r for r in load_jsonl(
        os.path.join(ROOT, "data", "processed", "mintaka_test_hi_multihop_entity.jsonl"))}
    pred_b3 = {r["qid"]: r["pred_qid"] for r in load_jsonl(
        os.path.join(ROOT, "results", "predictions_b3_test.jsonl"))}
    qids = sorted(processed)
    # 固定步长抽样，覆盖整个 220 条区间，保证可复现
    sample = qids[:: max(1, len(qids) // SAMPLE_SIZE)][:SAMPLE_SIZE]
    if len(sample) < SAMPLE_SIZE:
        raise RuntimeError(f"抽样不足 {SAMPLE_SIZE} 条: {len(sample)}")

    tmpdir = tempfile.mkdtemp(prefix="node8_default_b3_")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    log_path = os.path.join(tmpdir, "api_requests.jsonl")
    env = {**os.environ, "OFFLINE": "1", "API_LOG_PATH": log_path, "PYTHONIOENCODING": "utf-8"}
    out = open(os.path.join(tmpdir, "uvicorn.out"), "w+", encoding="utf-8")
    err = open(os.path.join(tmpdir, "uvicorn.err"), "w+", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "src.api.app:app",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=out, stderr=err)

    checks = {}
    cases = []
    try:
        deadline = time.time() + 180
        while time.time() < deadline:
            if proc.poll() is not None:
                err.seek(0)
                raise RuntimeError("后台启动失败: " + err.read()[-2000:])
            try:
                resp = httpx.get(base + "/api/health", timeout=2)
                if resp.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        else:
            raise RuntimeError("后台启动超时")

        health = httpx.get(base + "/api/health", timeout=10).json()
        config = httpx.get(base + "/api/config", timeout=10).json()
        checks["health_ok"] = health.get("status") == "ok" and health.get("offline") is True
        checks["config_default_system"] = config.get("default_system") == "B3"
        checks["config_available_systems"] = config.get("available_systems") == \
            ["B1", "B2", "B3", "P1", "Full"]
        checks["config_astar_disabled"] = config.get("astar_enabled") is False
        checks["config_calibration_disabled"] = config.get("calibration_enabled") is False

        for qid in sample:
            rec = processed[qid]
            resp = httpx.post(base + "/api/ask", timeout=60,
                              json={"question": rec["question_hi"], "language": "hi"})
            body = resp.json()
            got = (body.get("answer") or {}).get("qid")
            ok = (resp.status_code == 200 and body.get("system_mode") == "B3"
                  and body.get("calibrated_confidence") is None
                  and body.get("threshold") is None and got == pred_b3[qid])
            cases.append({"qid": qid, "status": resp.status_code, "system_mode": body.get("system_mode"),
                          "answer_qid": got, "node9_b3_pred": pred_b3[qid], "match": ok})
        checks["b3_matches_node9_20"] = all(c["match"] for c in cases)
        checks["b3_sample_size"] = len(cases) == SAMPLE_SIZE

        one = processed[sample[0]]
        full = httpx.post(base + "/api/ask", timeout=60,
                          json={"question": one["question_hi"], "system": "full",
                                "language": "hi"}).json()
        p1 = httpx.post(base + "/api/ask", timeout=60,
                        json={"question": one["question_hi"], "system_mode": "P1",
                              "language": "hi"}).json()
        checks["full_still_available"] = (full.get("system_mode") == "Full"
                                          and full.get("threshold") is not None)
        checks["p1_still_available"] = (p1.get("system_mode") == "P1"
                                        and p1.get("calibrated_confidence") is None)
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=15)
        except Exception:
            proc.kill()
        out.close()
        err.close()

    status = "pass" if all(v for k, v in checks.items() if k != "b3_sample_size") and \
        checks["b3_sample_size"] else "fail"
    payload = {
        "generated_by": "tests/node8_default_b3_verify.py",
        "base_url": base,
        "default_values": {
            "default_system": config.get("default_system"),
            "available_systems": config.get("available_systems"),
            "astar_enabled": config.get("astar_enabled"),
            "calibration_enabled": config.get("calibration_enabled"),
        },
        "sample_size": len(cases), "sample_qids": sample,
        "checks": checks, "cases": cases, "status": status,
        "source_predictions": "results/predictions_b3_test.jsonl",
    }
    with open(RESULT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"status={status} sample={len(cases)} match={sum(1 for c in cases if c['match'])}/{len(cases)}")
    for key, val in checks.items():
        print(f"  {key}: {val}")
    print("result:", os.path.relpath(RESULT_PATH, ROOT))
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
