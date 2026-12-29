#!/usr/bin/env python3
"""节点 8 API 独立验收：真实启动 uvicorn，用 HTTP 客户端逐项核对 /api/health|ask|config、错误码、503 脱敏、OFFLINE 硬门槛、请求日志。

用法：unshare -rn bash -c 'ip link set lo up && .venv/bin/python tests/node8_api_verify.py'
输出 tests/node8_api_verify_result.json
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
PY = sys.executable
RESULT = {"checks": {}, "responses": {}, "notes": []}


def check(name, ok, detail):
    RESULT["checks"][name] = {"pass": bool(ok), "detail": detail}
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def sha(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def start(port, extra_env=None, offline="1"):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", **(extra_env or {})}
    env.pop("OFFLINE", None)
    if offline is not None:
        env["OFFLINE"] = offline
    out = tempfile.NamedTemporaryFile(prefix="api_out_", delete=False, mode="w+")
    err = tempfile.NamedTemporaryFile(prefix="api_err_", delete=False, mode="w+")
    proc = subprocess.Popen([PY, "-m", "uvicorn", "src.api.app:app", "--host", "127.0.0.1",
                             "--port", str(port)], cwd=ROOT, env=env, stdout=out, stderr=err)
    deadline = time.time() + 180
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=3)
            return proc, out.name, err.name
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return proc, out.name, err.name


def stop(proc):
    try:
        proc.terminate()
        proc.wait(timeout=20)
    except Exception:
        proc.kill()


cfg = json.load(open(os.path.join(ROOT, "configs", "node8_full.json"), encoding="utf-8"))
model_path = os.path.join(ROOT, cfg["outputs"]["model"])
model = json.load(open(model_path, encoding="utf-8"))
manifest = json.load(open(os.path.join(ROOT, cfg["paths"]["manifest"]), encoding="utf-8"))
dev = [json.loads(l) for l in open(os.path.join(ROOT, cfg["paths"]["dev_processed"]), encoding="utf-8")
       if l.strip()]
question, seeds = dev[0]["question_hi"], dev[0]["gold_entities"]

log_path = os.path.join(tempfile.mkdtemp(prefix="node8_api_"), "api_requests.jsonl")
port = free_port()
proc, out_path, err_path = start(port, {"API_LOG_PATH": log_path})
base = f"http://127.0.0.1:{port}"
try:
    health = httpx.get(base + "/api/health", timeout=30)
    body = health.json()
    RESULT["responses"]["health"] = body
    check("/api/health 200 且字段齐全",
          health.status_code == 200 and body["status"] == "ok" and body["offline"] is True
          and body["version"] and body["snapshot"]["loaded"] is True
          and body["snapshot"]["manifest_version"] == manifest["manifest_version"]
          and body["snapshot"]["index_id"] == manifest["source"]["index_id"]
          and body["snapshot"]["index_observed_at"] == manifest["source"]["index_observed_at"],
          f"status={body.get('status')} version={body.get('version')} "
          f"index_id={body['snapshot'].get('index_id')}")

    conf = httpx.get(base + "/api/config", timeout=30)
    c = conf.json()
    RESULT["responses"]["config"] = c
    source_keys = {"endpoint", "spec_endpoint", "stats_url", "index_id", "index_description", "index_observed_at"}
    ok = (conf.status_code == 200 and c["modes"] == ["B1", "B2", "B3", "P1", "Full"]
          and c["language"] == "hi" and c["node"] == 8 and c["offline"] is True
          and c["caps"] == {"max_edges": 4000, "max_candidates": 1200}
          and c["astar"]["w_len"] == 1.0 and c["astar"]["w_rel"] == 1.0
          and c["astar"]["max_expansions"] == 6000
          and c["calibration"]["features"] == ["path_cost_norm", "path_len_norm", "margin_rel", "qa_sim"]
          and sorted(c["calibration"]["C"]) == [0.01, 0.1, 1.0, 10.0]
          and c["calibration"]["C_final"] == model["C_final"]
          and c["calibration"]["tau"] == model["tau"]["value"] == 0.0
          and c["calibration"]["mode"] == model["calibration"]["mode"]
          and c["calibration"]["model_sha256"] == sha(model_path)
          and c["calibration"]["train_records"] == 772
          and c["snapshot"]["manifest_sha256"] == sha(os.path.join(ROOT, cfg["paths"]["manifest"]))
          and c["snapshot"]["manifest_version"] == manifest["manifest_version"]
          and c["snapshot"]["records"] == 98
          and set(c["snapshot"]["source"]) == source_keys
          and all(c["snapshot"]["source"].values())
          and c["snapshot"]["index_id"] == manifest["source"]["index_id"]
          and c["llm"] == {"enabled": False}
          and "paths" not in c and ROOT not in json.dumps(c, ensure_ascii=False))
    check("/api/config 回显 source/manifest/cap/τ/模型哈希且无绝对路径", ok,
          f"tau={c['calibration']['tau']} model_sha={c['calibration']['model_sha256'][:12]} "
          f"caps={c['caps']} records={c['snapshot']['records']}")

    payload = {"question": question, "system_mode": "Full", "language": "hi", "seed_qids": seeds}
    r1 = httpx.post(base + "/api/ask", json=payload, timeout=120)
    a1 = r1.json()
    RESULT["responses"]["ask_full"] = a1
    fields = ("request_id", "answer", "citations", "path", "raw_score", "calibrated_confidence",
              "abstained", "threshold", "system_mode", "latency_ms", "snapshot_version", "low_confidence")
    ok = (r1.status_code == 200 and all(k in a1 for k in fields)
          and a1["request_id"].startswith("req-") and a1["system_mode"] == "Full"
          and a1["threshold"] == 0.0 and a1["abstained"] is False
          and 0.0 <= a1["calibrated_confidence"] <= 1.0
          and a1["answer"]["qid"].startswith("Q") and a1["path"]
          and all(set(e) == {"s", "p", "o"} for e in a1["path"])
          and {x["role"] for x in a1["citations"]} & {"seed", "answer"}
          and a1["snapshot_version"] == manifest["manifest_version"]
          and a1["low_confidence"] == (a1["calibrated_confidence"] < 0.1))
    check("/api/ask(Full) 200 且契约字段/阈值/答案/证据齐全", ok,
          f"conf={a1.get('calibrated_confidence')} abstained={a1.get('abstained')} "
          f"answer={a1.get('answer', {}).get('qid')} path_len={len(a1.get('path') or [])}")

    r2 = httpx.post(base + "/api/ask", json=payload, timeout=120).json()
    keys = ("answer", "path", "raw_score", "calibrated_confidence", "abstained", "threshold")
    check("/api/ask 同配置可复现（latency 除外）",
          all(a1[k] == r2[k] for k in keys), f"raw_score={a1['raw_score']}")

    b1 = httpx.post(base + "/api/ask", json={**payload, "system_mode": "B1"}, timeout=120).json()
    check("/api/ask(B1) 置信度/阈值为 null 且不拒答",
          b1["calibrated_confidence"] is None and b1["threshold"] is None and b1["abstained"] is False,
          f"mode={b1['system_mode']}")

    def err(resp, status, code):
        try:
            b = resp.json()
        except Exception:
            return False, resp.text[:120]
        ok = (resp.status_code == status and set(b) == {"error"} and b["error"]["code"] == code
              and b["error"]["message"] and b["error"]["request_id"].startswith("req-"))
        return ok, b["error"]

    e1 = err(httpx.post(base + "/api/ask", json={"question": "   ", "system_mode": "Full"}), 400, "missing_question")
    e2 = err(httpx.post(base + "/api/ask", json={"question": "x", "system_mode": "B9"}), 400, "unknown_system_mode")
    e3 = err(httpx.post(base + "/api/ask", json={"question": "x", "system_mode": "Full", "language": "en"}),
             400, "unsupported_language")
    e4 = err(httpx.post(base + "/api/ask", json={"question": "अज्ञात प्रश्न", "system_mode": "Full"}),
             400, "missing_seed_qids")
    e5 = err(httpx.post(base + "/api/ask", json={"question": "x", "system_mode": "Full",
                                                "seed_qids": ["Q999999999"]}), 422, "snapshot_missing")
    check("400/422 错误码与统一错误体", all(x[0] for x in (e1, e2, e3, e4, e5)),
          json.dumps({"missing_question": e1[0], "unknown_mode": e2[0], "language": e3[0],
                      "missing_seed": e4[0], "snapshot_missing(422)": e5[0]}, ensure_ascii=False))

    rows = [json.loads(l) for l in open(log_path, encoding="utf-8") if l.strip()] if os.path.exists(log_path) else []
    ids = {r.get("request_id") for r in rows}
    check("请求/拒答日志逐行落盘且含 request_id",
          len(rows) >= 7 and a1["request_id"] in ids and any(r.get("event") == "error" for r in rows)
          and all("latency_ms" in r for r in rows if r.get("event") == "ask"),
          f"{len(rows)} 行，ask={sum(1 for r in rows if r.get('event') == 'ask')}")
finally:
    stop(proc)

# ---------------------------------------------------------------- 503：真实坏路径
bad = json.load(open(os.path.join(ROOT, "configs", "node8_full.json"), encoding="utf-8"))
bad["paths"]["manifest"] = "/nonexistent/dir/manifest.json"
bad_dir = tempfile.mkdtemp(prefix="node8_badcfg_")
bad_path = os.path.join(bad_dir, "bad.json")
json.dump(bad, open(bad_path, "w", encoding="utf-8"), ensure_ascii=False)
port2 = free_port()
proc2, out2, err2 = start(port2, {"NODE8_CONFIG": bad_path, "API_LOG_PATH": os.path.join(bad_dir, "log.jsonl")})
try:
    base2 = f"http://127.0.0.1:{port2}"
    bodies = {}
    for method, url in (("GET", "/api/health"), ("GET", "/api/config")):
        resp = httpx.request(method, base2 + url, timeout=30)
        bodies[url] = {"status": resp.status_code, "body": resp.text}
    resp = httpx.post(base2 + "/api/ask", json={"question": "x", "system_mode": "Full"}, timeout=30)
    bodies["/api/ask"] = {"status": resp.status_code, "body": resp.text}
    RESULT["responses"]["503"] = bodies
    ok = True
    for url, item in bodies.items():
        b = json.loads(item["body"])
        ok = ok and item["status"] == 503 and set(b) == {"error"} \
            and b["error"]["code"] == "snapshot_not_loaded" \
            and "/" not in item["body"] and "nonexistent" not in item["body"] \
            and b["error"]["message"].startswith("离线资源不可用")
    check("坏配置 503 三端点、响应体不含 / 与绝对路径", ok,
          json.dumps({k: (v["status"], json.loads(v["body"])["error"]["message"]) for k, v in bodies.items()},
                     ensure_ascii=False))
finally:
    stop(proc2)

# ---------------------------------------------------------------- OFFLINE 硬门槛
port3 = free_port()
proc3, out3, err3 = start(port3, offline=None)
deadline = time.time() + 60
while time.time() < deadline and proc3.poll() is None:
    time.sleep(0.5)
if proc3.poll() is None:
    stop(proc3)
stderr = open(err3, encoding="utf-8", errors="replace").read()
check("未设 OFFLINE=1 时服务拒绝启动", proc3.returncode not in (0, None) and "OFFLINE=1" in stderr,
      f"returncode={proc3.returncode} stderr含OFFLINE={'OFFLINE=1' in stderr}")

RESULT["summary"] = {"total": len(RESULT["checks"]),
                     "passed": sum(1 for v in RESULT["checks"].values() if v["pass"]),
                     "failed": [k for k, v in RESULT["checks"].items() if not v["pass"]]}
json.dump(RESULT, open(os.path.join(ROOT, "tests/node8_api_verify_result.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)
print(f"\n汇总: {RESULT['summary']['passed']}/{RESULT['summary']['total']} 通过；失败={RESULT['summary']['failed']}")
sys.exit(0 if not RESULT["summary"]["failed"] else 1)
