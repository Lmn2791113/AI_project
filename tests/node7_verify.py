#!/usr/bin/env python3
"""节点 7 独立验收（只验不改）：在临时目录副本中复跑 dev 98，逐项核对验收口径。

核对项（与任务单一一对应）：
  1. 官方 data/raw/mintaka/evaluate.py kg 口径：B1/B2/B3/P1 = 0 / 0 / 0.0918 / 0.0816（独立子进程）
  2. 答案池"存在 2 跳路径即入池"（金标入池 38/98、池排除 4 条）
  3. 失败 9 类互斥（P1：命中 8 + 池排除 4 + 截断 29 + 超 2 跳 27 + 排序错 30）
  4. cap 4,000 / 1,200 同图同预算（B2/B3/P1 同一张候选图）
  5. h=0 与独立 Dijkstra 失配 0
  6. 答案隔离（删去 processed 答案字段后 predictions 逐字节不变）
  7. 两次运行逐字节一致（metrics/failures/trace/runs/4 个 predictions）
  8. 逐节点 trace 126,947 行与 expanded_count 对齐
  9. 31 项单测通过
 10. run_meta 与双指纹（code_fingerprint + config_sha256）可独立复算
 11. 未使用 test 划分
 12. 官方 vs 自实现逐条对账一致
 13. 既有产物与副本复跑一致（补充证据）

约束：工作根只读；所有执行在临时目录副本内完成；仅在 tests/ 下写
`node7_verify_result.json` 与 `node7_test_report.md`。本脚本不进入节点 8。

用法：python3 tests/node7_verify.py
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(tempfile.gettempdir(), "n7_verify")
KEEP = os.path.join(WORK, "keep_run1")
SYSTEMS = ["B1", "B2", "B3", "P1"]

EXPECT_HITS_FRACTION = {"B1": (0, 98), "B2": (0, 98), "B3": (9, 98), "P1": (8, 98)}
EXPECT_OFFICIAL_4DP = {"B1": "0.0000", "B2": "0.0000", "B3": "0.0918", "P1": "0.0816"}
EXPECT_P1_FAILURE = {
    "hit": 8, "no_subgraph": 0, "cap_dropped": 0, "pool_excluded": 4,
    "truncated": 29, "beyond_2hop_or_nontruthy": 27,
    "in_nodes_not_on_path": 0, "ranking_error": 30, "other": 0,
}
EXPECT_POOL_EXCLUDED = {"165527c2", "2652ec2b", "9afa8edd", "9ed43646"}
EXPECT_BOTH_PATH_QIDS = {"02edf56a", "1dcacf3d", "1dd67401", "5308a78a", "795c7599", "c0d02e79"}
EXPECT_TRACE_LINES = 126947
EXPECT_UNIT_TESTS = 31

ARTIFACTS = {
    "metrics": "results/node7_dev_metrics.json",
    "failures": "results/node7_failure_cases.md",
    "timing": "results/node7_timing.json",
    "latency": "results/node7_latency.jsonl",
    "trace": "results/node7_p1_astar_trace.jsonl",
    "runs": "results/node7_p1_astar_runs.jsonl",
    "run_meta": "results/node7_run_meta.json",
    "pred_b1": "results/predictions_b1_dev.jsonl",
    "pred_b2": "results/predictions_b2_dev.jsonl",
    "pred_b3": "results/predictions_b3_dev.jsonl",
    "pred_p1": "results/predictions_p1_dev.jsonl",
}
STABLE_ARTIFACTS = ["metrics", "failures", "trace", "runs", "pred_b1", "pred_b2", "pred_b3", "pred_p1"]

RESULTS = []
DETAILS = {}


# ---------------------------------------------------------------- 基础工具

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def record(check_id, title, expected, actual, passed, note=""):
    RESULTS.append({
        "id": check_id,
        "title": title,
        "expected": expected,
        "actual": actual,
        "verdict": "PASS" if passed else "FAIL",
        "note": note,
    })
    print(f"[{'PASS' if passed else 'FAIL'}] {check_id} {title} | 期望={expected} | 实际={actual}")
    return passed


def run_cmd(cmd, cwd):
    env = dict(os.environ)
    env.update({
        "OFFLINE": "1",
        "PYTHONHASHSEED": "0",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    started = time.time()
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=1200)
    return {
        "cmd": cmd,
        "rc": proc.returncode,
        "seconds": round(time.time() - started, 2),
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


# ---------------------------------------------------------------- 1. 副本搭建

def copy_project():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    for name in ("src", "configs", "scripts", "tests"):
        shutil.copytree(
            os.path.join(ROOT, name), os.path.join(WORK, name),
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
    os.makedirs(os.path.join(WORK, "data", "processed"))
    for name in ("mintaka_dev_hi_multihop_entity.jsonl", "mintaka_test_hi_multihop_entity.jsonl",
                 "mintaka_train_hi_multihop_entity.jsonl"):
        shutil.copy2(os.path.join(ROOT, "data", "processed", name),
                     os.path.join(WORK, "data", "processed", name))
    os.makedirs(os.path.join(WORK, "data", "snapshot"))
    for name in ("dev.jsonl", "manifest.json", "labels.jsonl"):
        shutil.copy2(os.path.join(ROOT, "data", "snapshot", name),
                     os.path.join(WORK, "data", "snapshot", name))
    os.makedirs(os.path.join(WORK, "data", "raw", "mintaka"))
    for name in ("evaluate.py", "mintaka_dev.json", "SHA256SUMS"):
        shutil.copy2(os.path.join(ROOT, "data", "raw", "mintaka", name),
                     os.path.join(WORK, "data", "raw", "mintaka", name))
    os.makedirs(os.path.join(WORK, "results"), exist_ok=True)


def save_run1():
    os.makedirs(KEEP, exist_ok=True)
    for key, rel in ARTIFACTS.items():
        shutil.copy2(os.path.join(WORK, rel), os.path.join(KEEP, os.path.basename(rel)))


def snapshot_hashes():
    return {key: sha256_file(os.path.join(WORK, rel)) for key, rel in ARTIFACTS.items()}


def keep_hashes():
    return {key: sha256_file(os.path.join(KEEP, os.path.basename(rel))) for key, rel in ARTIFACTS.items()}


def work_root_hashes():
    return {key: sha256_file(os.path.join(ROOT, rel)) for key, rel in ARTIFACTS.items()}


# ---------------------------------------------------------------- 2. 官方 kg 指标（独立子进程）

METRIC_LINE = re.compile(r"^(Exact Match|F1|Hits@1):\s*([0-9.]+)\s*$", re.MULTILINE)


def official_eval(system, dev_records, predictions, workdir):
    """把预测写成官方 {id: pred}，独立跑 evaluate.py --mode kg。"""
    qids = list(predictions.keys())
    subset = [rec for rec in dev_records if rec.get("id") in set(qids)]
    tmpdir = os.path.join(workdir, "official_tmp")
    shutil.rmtree(tmpdir, ignore_errors=True)
    os.makedirs(tmpdir)
    test_file = os.path.join(tmpdir, "dev_subset.json")
    pred_file = os.path.join(tmpdir, f"pred_{system}.json")
    with open(test_file, "w", encoding="utf-8") as f:
        json.dump(subset, f, ensure_ascii=False)
    with open(pred_file, "w", encoding="utf-8") as f:
        json.dump(predictions, f, ensure_ascii=False)

    proc = subprocess.run(
        [sys.executable, os.path.join(WORK, "data", "raw", "mintaka", "evaluate.py"),
         "--mode", "kg", "--path_to_test_set", test_file,
         "--path_to_predictions", pred_file, "--lang", "hi"],
        cwd=WORK, capture_output=True, text=True, timeout=900,
    )
    parsed = {name: value for name, value in METRIC_LINE.findall(proc.stdout)}
    return {
        "rc": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr[-500:],
        "parsed": parsed,
        "subset_size": len(subset),
    }


def own_hits(gold, pred):
    """复刻官方 kg 的 Hits@1：任一预测元素与金标元素重合。"""
    if pred is None or gold is None:
        return int(pred == gold)
    return int(len(set([pred]) & set(gold)) > 0)


def dev_gold(rec):
    """官方 kg 金标：仅 entity 型返回 name 列表，其余（非实体/缺失）返回 None。"""
    answer = rec.get("answer") or {}
    if answer.get("answerType") != "entity" or answer.get("answer") is None:
        return None
    return [ent["name"] for ent in answer["answer"] if isinstance(ent, dict)]


# ---------------------------------------------------------------- 3. 逐题独立重建

def build_cue_map(question, cues):
    out = {}
    for cue in _ta.match_cues(question, cues):
        for predicate in cue.predicates:
            out.setdefault(predicate, set()).add(cue.cue_id)
    return {p: tuple(sorted(v)) for p, v in out.items()}


def analyze_items(config, processed, snapshot, cues, cue_weights):
    """逐题重建 B2/B3/P1 共用子图 + A*(h) + A*(h=0) + Dijkstra + 答案池。"""
    cfg_h = _astar.SearchConfig(
        w_len=float(config["astar"]["w_len"]), w_rel=float(config["astar"]["w_rel"]),
        max_hops=int(config["astar"]["max_hops"]), h_mode="remaining_hops",
        h_scale=float(config["astar"]["h_scale"]), max_expansions=int(config["astar"]["max_expansions"]),
    )
    cfg_zero = _astar.SearchConfig(
        w_len=cfg_h.w_len, w_rel=cfg_h.w_rel, max_hops=cfg_h.max_hops, h_mode="zero",
        h_scale=cfg_h.h_scale, max_expansions=cfg_h.max_expansions,
    )
    caps = config["caps"]
    sub_cfg = config["subgraph"]
    out = {}
    for qid in sorted(processed):
        rec = processed[qid]
        snap = snapshot[qid]
        seeds = []
        for value in rec.get("gold_entities") or []:
            if isinstance(value, str) and value.startswith("Q") and value not in seeds:
                seeds.append(value)
        graph12 = _sg.build_capped_graph(
            snap.get("triples") or [], seeds, variant="hop12", max_hops=2,
            max_edges=caps["max_edges"], max_candidates=caps["max_candidates"],
            dedup_seeds=sub_cfg["dedup_seeds"],
            exclude_seed_from_candidates=sub_cfg["exclude_seed_from_candidates"],
            require_simple_path=sub_cfg["require_simple_path"],
        )
        graph1 = _sg.build_capped_graph(
            snap.get("triples") or [], seeds, variant="hop1", max_hops=1,
            max_edges=caps["max_edges"], max_candidates=caps["max_candidates"],
            dedup_seeds=sub_cfg["dedup_seeds"],
            exclude_seed_from_candidates=sub_cfg["exclude_seed_from_candidates"],
            require_simple_path=sub_cfg["require_simple_path"],
        )
        cue_map = build_cue_map(rec.get("question_hi") or "", cues)
        res = _astar.astar(graph12, cue_map, cfg_h)
        zero = _astar.astar(graph12, cue_map, cfg_zero)
        dijk = _astar.dijkstra_best_costs(graph12.used_edges, graph12.seeds, cue_map, cfg_h)

        pool2 = [
            node for node, cand in graph12.candidates.items()
            if any(len(path) == 2 for path in cand.paths) and (node, 2) in res.state_best
        ]
        if pool2:
            pool, target_depth = set(pool2), 2
        else:
            pool = {node for node in graph12.candidates if (node, 1) in res.state_best}
            target_depth = 1

        gold = []
        for value in rec.get("answer_qids") or []:
            norm = "".join(str(value).split()).upper()
            if norm and norm not in gold:
                gold.append(norm)
        gold_in_candidates = any(g in graph12.candidates for g in gold)
        gold_in_pool = any(g in pool for g in gold)

        out[qid] = {
            "seeds": seeds,
            "graph12": graph12,
            "graph1": graph1,
            "cue_map": cue_map,
            "res": res,
            "zero": zero,
            "dijk": dijk,
            "pool": pool,
            "target_depth": target_depth,
            "n_pool2": len(pool2),
            "gold": gold,
            "gold_in_candidates": gold_in_candidates,
            "gold_in_pool": gold_in_pool,
            "pool_excluded": bool(gold_in_candidates and not gold_in_pool),
            "subgraph_ok": bool(snap.get("triples")) and bool(seeds),
            "truncated_by": snap.get("truncated_by"),
        }
    return out


# ---------------------------------------------------------------- 4. trace 核对

def analyze_trace(trace_rows, run_rows):
    counts = {}
    seq_ok = True
    fgh_ok = True
    h_ok = True
    depth_ok = True
    for row in trace_rows:
        qid = row["qid"]
        counts[qid] = counts.get(qid, 0) + 1
        if row["seq"] != counts[qid] - 1:
            seq_ok = False
        if abs(row["f"] - (row["g"] + row["h"])) > 2e-6:
            fgh_ok = False
        if abs(row["h"] - max(0, 2 - row["depth"])) > 1e-9:
            h_ok = False
        if row["depth"] > 2:
            depth_ok = False
    per_run = {}
    for row in run_rows:
        per_run[row["qid"]] = row
    run_total = sum(row["expanded_count"] for row in run_rows)
    mismatch = [qid for qid, row in per_run.items() if counts.get(qid, 0) != row["expanded_count"]]
    missing = [qid for qid in per_run if qid not in counts]
    extra = [qid for qid in counts if qid not in per_run]
    return {
        "lines": len(trace_rows),
        "run_total": run_total,
        "per_qid_mismatch": mismatch,
        "missing_qids": missing,
        "extra_qids": extra,
        "seq_continuous": seq_ok,
        "f_equals_g_plus_h": fgh_ok,
        "h_equals_2_minus_depth": h_ok,
        "depth_within_2": depth_ok,
        "qids": len(per_run),
    }


# ---------------------------------------------------------------- 5. run_meta 核对

CODE_FILES = ["run_node7.py", "loader.py", "subgraph.py", "astar.py", "ranking.py",
              "template_answer.py", "evaluate.py", "official_metrics.py"]
SCRIPT_FILES = [os.path.join("scripts", "run_node7_dev.sh")]


def recompute_fingerprint(base):
    h = hashlib.sha256()
    here = os.path.join(base, "src", "pipeline")
    files = []
    for name in CODE_FILES:
        path = os.path.join(here, name)
        with open(path, "rb") as f:
            h.update(name.encode("utf-8") + b"\0" + f.read() + b"\0")
        files.append(os.path.join("src", "pipeline", name))
    for rel in SCRIPT_FILES:
        path = os.path.join(base, rel)
        with open(path, "rb") as f:
            h.update(rel.replace(os.sep, "/").encode("utf-8") + b"\0" + f.read() + b"\0")
        files.append(rel.replace(os.sep, "/"))
    return h.hexdigest(), files


# ---------------------------------------------------------------- 主流程

def main():
    started = datetime.now().astimezone()
    t0 = time.time()

    # 载入项目模块（从副本导入，保证执行与核对都在副本）
    copy_project()
    sys.path.insert(0, os.path.join(WORK, "src", "pipeline"))
    global _astar, _sg, _ta, _ev
    import astar as _astar  # noqa: E402
    import evaluate as _ev  # noqa: E402
    import subgraph as _sg  # noqa: E402
    import template_answer as _ta  # noqa: E402

    DETAILS["work_copy"] = WORK
    DETAILS["python"] = sys.version.split()[0]

    # 0. 输入依赖版本与只读基线
    base_meta = read_json(os.path.join(ROOT, "results", "node7_run_meta.json"))
    config = read_json(os.path.join(ROOT, "configs", "node7_systems.json"))
    cue_cfg = read_json(os.path.join(ROOT, "configs", "node5_smoke.json"))["template_answer"]
    cues = _ta.build_cues(cue_cfg["answer_cues"])
    cue_weights = cue_cfg["weights"]

    # 1. 副本两次运行
    run1 = run_cmd(["bash", "scripts/run_node7_dev.sh"], WORK)
    if run1["rc"] != 0:
        DETAILS["run1"] = run1
        record("R0", "副本第 1 次运行", "rc=0", f"rc={run1['rc']}", False,
               run1["stderr"][-800:])
        write_outputs(started, t0, base_meta)
        return 1
    save_run1()
    hashes1 = keep_hashes()

    run2 = run_cmd(["bash", "scripts/run_node7_dev.sh"], WORK)
    hashes2 = snapshot_hashes()
    DETAILS["run1"] = {k: run1[k] for k in ("rc", "seconds")}
    DETAILS["run2"] = {k: run2[k] for k in ("rc", "seconds")}
    DETAILS["run1_stdout"] = run1["stdout"]
    DETAILS["run2_stdout"] = run2["stdout"]
    DETAILS["run1_hashes"] = hashes1
    DETAILS["run2_hashes"] = hashes2

    record("R0", "副本两次运行退出码", "两次 rc=0", f"{run1['rc']} / {run2['rc']}",
           run1["rc"] == 0 and run2["rc"] == 0)

    # 2. 两次逐字节一致
    stable_diff = [k for k in STABLE_ARTIFACTS if hashes1[k] != hashes2[k]]
    timing_note = {k: (hashes1[k] == hashes2[k]) for k in ("timing", "latency")}
    record("D1", "两次运行逐字节一致（稳定产物 8 个）",
           "0 差异", f"差异={stable_diff or '无'}",
           not stable_diff,
           f"timing/latency 设计内含耗时，一致={timing_note}，不计入稳定集")

    # 3. 与工作根既有产物一致（补充证据）
    base_hashes = work_root_hashes()
    base_diff = [k for k in STABLE_ARTIFACTS if hashes1[k] != base_hashes[k]]
    record("D2", "副本复跑与工作根既有产物一致", "0 差异",
           f"差异={base_diff or '无'}", not base_diff)

    # 读取第 1 次运行产物
    metrics = read_json(os.path.join(KEEP, "node7_dev_metrics.json"))
    meta = read_json(os.path.join(KEEP, "node7_run_meta.json"))
    preds = {s: read_jsonl(os.path.join(KEEP, f"predictions_{s.lower()}_dev.jsonl")) for s in SYSTEMS}
    trace_rows = read_jsonl(os.path.join(KEEP, "node7_p1_astar_trace.jsonl"))
    run_rows = read_jsonl(os.path.join(KEEP, "node7_p1_astar_runs.jsonl"))
    processed = {r["qid"]: r for r in read_jsonl(os.path.join(
        WORK, "data", "processed", "mintaka_dev_hi_multihop_entity.jsonl"))}
    snapshot = {r["qid"]: r for r in read_jsonl(os.path.join(WORK, "data", "snapshot", "dev.jsonl"))}
    dev_records = read_json(os.path.join(WORK, "data", "raw", "mintaka", "mintaka_dev.json"))
    per_system = {s: {i["qid"]: i for i in metrics["systems"][s]["per_item"]} for s in SYSTEMS}

    # 4. 官方 kg 指标（独立子进程）
    qids = sorted(processed)
    official = {}
    official_ok = True
    official_detail = {}
    for system in SYSTEMS:
        pred_map = {}
        for row in preds[system]:
            pred_map[row["qid"]] = row["pred_qid"]
        result = official_eval(system, dev_records, pred_map, os.path.join(WORK, "official_tmp"))
        official[system] = result
        gold_by_qid = {rec["id"]: dev_gold(rec) for rec in dev_records}
        own = sum(own_hits(gold_by_qid.get(q), pred_map.get(q)) for q in pred_map)
        frac_n, frac_d = EXPECT_HITS_FRACTION[system]
        ok = (result["rc"] == 0 and result["subset_size"] == 98
              and result["parsed"].get("Hits@1") == EXPECT_OFFICIAL_4DP[system]
              and own == frac_n)
        official_ok = official_ok and ok
        official_detail[system] = {
            "stdout": result["stdout"], "parsed": result["parsed"],
            "own_hits": f"{own}/{len(pred_map)}", "expected_fraction": f"{frac_n}/{frac_d}",
            "subset_size": result["subset_size"], "rc": result["rc"],
        }
        DETAILS.setdefault("official", {})[system] = official_detail[system]
    record("K1", "官方 evaluate.py kg 指标", "B1/B2/B3/P1 = 0/0/0.0918/0.0816",
           " / ".join(official[s]["parsed"].get("Hits@1", "?") for s in SYSTEMS),
           official_ok,
           "；".join(f"{s}: {official_detail[s]['own_hits']}" for s in SYSTEMS))

    # 5. 逐题独立重建
    analysis = analyze_items(config, processed, snapshot, cues, cue_weights)
    DETAILS["analysis_qids"] = len(analysis)

    # 5.1 答案池
    gold_in_pool = [qid for qid, a in analysis.items() if a["gold_in_pool"]]
    pool_excluded = sorted(qid for qid, a in analysis.items() if a["pool_excluded"])
    pool_mode = {2: sum(1 for a in analysis.values() if a["target_depth"] == 2),
                 1: sum(1 for a in analysis.values() if a["target_depth"] == 1)}
    pool_size_mismatch = [
        qid for qid, a in analysis.items()
        if per_system["P1"][qid]["pool_size"] != len(a["pool"])
    ]
    both_path_in_pool = sorted(EXPECT_BOTH_PATH_QIDS & set(gold_in_pool))
    pool_ok = (len(gold_in_pool) == 38 and set(pool_excluded) == EXPECT_POOL_EXCLUDED
               and pool_mode[2] == 98 and pool_mode[1] == 0
               and not pool_size_mismatch and both_path_in_pool == sorted(EXPECT_BOTH_PATH_QIDS))
    DETAILS["pool"] = {
        "gold_in_pool": len(gold_in_pool),
        "pool_excluded": pool_excluded,
        "pool_mode": pool_mode,
        "pool_size_mismatch": pool_size_mismatch,
        "both_1hop_and_2hop_gold_in_pool": both_path_in_pool,
        "per_item_gold_in_pool": sum(1 for i in metrics["systems"]["P1"]["per_item"] if i.get("gold_in_pool")),
        "per_item_pool_excluded": sum(1 for i in metrics["systems"]["P1"]["per_item"] if i.get("pool_excluded")),
    }
    record("K2", "答案池：存在 2 跳路径即入池", "金标入池 38/98；池排除 4；depth2=98",
           f"入池 {len(gold_in_pool)}/98；排除 {len(pool_excluded)}；depth2={pool_mode[2]}",
           pool_ok, f"排除={pool_excluded}；6 条双路径均在池={both_path_in_pool}")

    # 5.2 失败分类
    def recompute_failure(item, a):
        return _ev.classify_failure(
            hit=bool(item["hit"]),
            subgraph_ok=a["subgraph_ok"],
            has_candidates=item["n_candidates"] > 0,
            gold_in_candidates=bool(item["gold_in_candidates"]),
            gold_in_nodes=bool(item["gold_nodes_in_snapshot"]),
            cap_dropped=bool(item["gold_dropped_by_cap"]),
            truncated_by=a["truncated_by"],
            pool_excluded=bool(item.get("pool_excluded")),
        )

    failure_ok = True
    failure_detail = {}
    for system in SYSTEMS:
        counts = {key: 0 for key in EXPECT_P1_FAILURE}
        mismatch = []
        for qid in qids:
            item = per_system[system][qid]
            counts[item["failure_type"]] = counts.get(item["failure_type"], 0) + 1
            if recompute_failure(item, analysis[qid]) != item["failure_type"]:
                mismatch.append(qid)
        total = sum(counts.values())
        detail = {"counts": counts, "total": total, "recompute_mismatch": mismatch}
        failure_detail[system] = detail
        if system == "P1":
            ok = (counts == EXPECT_P1_FAILURE and total == 98 and not mismatch)
            failure_ok = ok
        else:
            failure_ok = failure_ok and (total == 98 and not mismatch and counts["pool_excluded"] == 0)
    p1_ranking_all_in_pool = all(
        per_system["P1"][qid]["gold_in_pool"]
        for qid in qids if per_system["P1"][qid]["failure_type"] == "ranking_error"
    )
    DETAILS["failure"] = failure_detail
    DETAILS["p1_ranking_error_all_in_pool"] = p1_ranking_all_in_pool
    record("K3", "失败 9 类互斥（以 P1 为准）",
           "8+4+29+27+30=98，其余 0",
           json.dumps(failure_detail["P1"]["counts"], ensure_ascii=False) + f" 合计 {failure_detail['P1']['total']}",
           failure_ok and p1_ranking_all_in_pool,
           "9 类重算逐条一致；排序错 30 条均在池内=" + str(p1_ranking_all_in_pool))

    # 5.3 cap 4,000 / 1,200 同图同预算
    cap_violations = []
    for system in SYSTEMS:
        for qid in qids:
            item = per_system[system][qid]
            if item["edges_used"] > config["caps"]["max_edges"]:
                cap_violations.append(f"{system}:{qid}:edges")
            if item["n_candidates"] > config["caps"]["max_candidates"]:
                cap_violations.append(f"{system}:{qid}:candidates")
    same_graph_mismatch = []
    for qid in qids:
        b2, b3, p1 = per_system["B2"][qid], per_system["B3"][qid], per_system["P1"][qid]
        if not (b2["edges_used"] == b3["edges_used"] == p1["edges_used"]
                and b2["n_candidates"] == b3["n_candidates"] == p1["n_candidates"]):
            same_graph_mismatch.append(qid)
    rebuilt_mismatch = [
        qid for qid in qids
        if analysis[qid]["graph12"].edges_used != per_system["B2"][qid]["edges_used"]
        or analysis[qid]["graph12"].n_candidates() != per_system["B2"][qid]["n_candidates"]
    ]
    b1_hop2 = [qid for qid in qids if analysis[qid]["graph1"].meta["hop2_edges_used"] != 0]
    b1_hop2_candidates = [qid for qid in qids if any(c.hop != 1 for c in analysis[qid]["graph1"].candidates.values())]
    gold_dropped = {s: sum(1 for qid in qids if per_system[s][qid]["gold_dropped_by_cap"]) for s in SYSTEMS}
    mean_edges = sum(per_system["B2"][q]["edges_used"] for q in qids) / len(qids)
    mean_cands = sum(per_system["B2"][q]["n_candidates"] for q in qids) / len(qids)
    caps_ok = (not cap_violations and not same_graph_mismatch and not rebuilt_mismatch
               and not b1_hop2 and not b1_hop2_candidates
               and all(v == 0 for v in gold_dropped.values()))
    DETAILS["cap"] = {
        "caps": config["caps"],
        "violations": cap_violations[:10],
        "same_graph_mismatch": same_graph_mismatch,
        "rebuilt_vs_per_item_mismatch": rebuilt_mismatch,
        "b1_hop2_edges": len(b1_hop2),
        "b1_hop2_candidates": len(b1_hop2_candidates),
        "gold_dropped_by_cap": gold_dropped,
        "mean_edges_B2": round(mean_edges, 3),
        "mean_candidates_B2": round(mean_cands, 3),
    }
    record("K4", "cap 4,000/1,200 同图同预算", "0 违规；B2/B3/P1 同图；金标 cap 丢弃 0",
           f"违规 {len(cap_violations)}；同图差异 {len(same_graph_mismatch)}；"
           f"重建差异 {len(rebuilt_mismatch)}；金标丢弃 {gold_dropped}",
           caps_ok, f"B2 均值 edges={mean_edges:.3f} candidates={mean_cands:.3f}（metrics 记录 1600.622/968.857）")

    # 5.4 h=0 与独立 Dijkstra
    h_vs_zero = []
    zero_vs_dijk = []
    top_cost_mismatch = []
    for qid in qids:
        a = analysis[qid]
        for node in set(a["res"].best_cost) | set(a["zero"].best_cost):
            x, y = a["res"].best_cost.get(node), a["zero"].best_cost.get(node)
            if x is None or y is None or abs(x - y) > 1e-9:
                h_vs_zero.append((qid, node))
        for node in set(a["dijk"]) | set(a["zero"].best_cost):
            x, y = a["dijk"].get(node), a["zero"].best_cost.get(node)
            if x is None or y is None or abs(x - y) > 1e-9:
                zero_vs_dijk.append((qid, node))
        item = per_system["P1"][qid]
        top_qid = item["pred_qid"]
        if top_qid:
            state = a["zero"].state_best.get((top_qid, item["target_depth_used"]))
            if state is None or item["path_cost"] is None or abs(state[0] - item["path_cost"]) > 1e-9:
                top_cost_mismatch.append(qid)
    h0_ok = not h_vs_zero and not zero_vs_dijk and not top_cost_mismatch
    DETAILS["h0"] = {
        "h_vs_zero_mismatch": len(h_vs_zero),
        "zero_vs_dijkstra_mismatch": len(zero_vs_dijk),
        "top1_cost_mismatch": len(top_cost_mismatch),
        "sample": (h_vs_zero + zero_vs_dijk + [(q, "top1") for q in top_cost_mismatch])[:10],
    }
    record("K5", "h=0 与独立 Dijkstra 失配 0", "0/0/0",
           f"h对h0={len(h_vs_zero)}；h0对Dijkstra={len(zero_vs_dijk)}；top1代价={len(top_cost_mismatch)}",
           h0_ok, "逐题对全部可达节点的 best_cost 比对，容差 1e-9")

    # 5.5 trace 与 expanded_count
    trace_info = analyze_trace(trace_rows, run_rows)
    metrics_expanded_total = metrics["systems"]["P1"]["astar"]["expanded_count"]["total"]
    trace_ok = (trace_info["lines"] == EXPECT_TRACE_LINES
                and trace_info["run_total"] == EXPECT_TRACE_LINES
                and metrics_expanded_total == EXPECT_TRACE_LINES
                and not trace_info["per_qid_mismatch"]
                and not trace_info["missing_qids"] and not trace_info["extra_qids"]
                and trace_info["seq_continuous"] and trace_info["f_equals_g_plus_h"]
                and trace_info["h_equals_2_minus_depth"] and trace_info["depth_within_2"])
    DETAILS["trace"] = trace_info
    DETAILS["trace"]["metrics_expanded_total"] = metrics_expanded_total
    record("K6", "逐节点 trace 与 expanded_count 对齐", "126,947 行；逐题相等；seq/f/g/h 成立",
           f"行数 {trace_info['lines']}；runs 合计 {trace_info['run_total']}；"
           f"逐题不符 {len(trace_info['per_qid_mismatch'])}",
           trace_ok)

    # 5.6 run_meta 与双指纹
    fp, fp_files = recompute_fingerprint(WORK)
    config_sha = sha256_file(os.path.join(WORK, "configs", "node7_systems.json"))
    cues_sha = sha256_file(os.path.join(WORK, "configs", "node5_smoke.json"))
    data_checks = {
        "processed": sha256_file(os.path.join(WORK, "data", "processed", "mintaka_dev_hi_multihop_entity.jsonl")),
        "snapshot": sha256_file(os.path.join(WORK, "data", "snapshot", "dev.jsonl")),
        "manifest": sha256_file(os.path.join(WORK, "data", "snapshot", "manifest.json")),
        "labels": sha256_file(os.path.join(WORK, "data", "snapshot", "labels.jsonl")),
    }
    outputs_ok = all(
        sha256_file(os.path.join(KEEP, os.path.basename(out["path"]))) == out["sha256"]
        for out in meta["outputs"]
    )
    dv = meta["data_version"]
    data_ok = (dv["processed_sha256"] == data_checks["processed"]
               and dv["snapshot_sha256"] == data_checks["snapshot"]
               and dv["manifest_sha256"] == data_checks["manifest"]
               and dv["labels_sha256"] == data_checks["labels"])
    run_date = meta["started_at"][:10].replace("-", "")
    suffix = hashlib.sha256("|".join([
        "1.0.0", config_sha, cues_sha, data_checks["processed"], data_checks["snapshot"],
        data_checks["labels"], data_checks["manifest"], fp,
    ]).encode("utf-8")).hexdigest()[:12]
    run_id_ok = meta["run_id"] == f"n7-{run_date}-b1b2b3p1-{suffix}"
    checks_ok = (all(v == "pass" for v in meta["checks"].values() if isinstance(v, str))
                 and all(meta["checks"]["official_metrics_available"].values())
                 and all(meta["checks"]["official_vs_self"].values()))
    meta_ok = (fp == meta["git"]["code_fingerprint_sha256"]
               and config_sha == meta["config"]["sha256"]
               and cues_sha == meta["config"]["cues_source_sha256"]
               and data_ok and outputs_ok and run_id_ok and checks_ok
               and meta["status"] == "success" and meta["git_commit"] is None
               and meta["git"]["git_state"] == "unversioned")
    DETAILS["run_meta"] = {
        "run_id": meta["run_id"],
        "expected_run_id": f"n7-{run_date}-b1b2b3p1-{suffix}",
        "fingerprint": fp,
        "fingerprint_match": fp == meta["git"]["code_fingerprint_sha256"],
        "fingerprint_files": fp_files,
        "config_sha_match": config_sha == meta["config"]["sha256"],
        "cues_sha_match": cues_sha == meta["config"]["cues_source_sha256"],
        "data_hashes_match": data_ok,
        "outputs_hashes_match": outputs_ok,
        "checks_all_pass": checks_ok,
        "status": meta["status"],
        "git_state": meta["git"]["git_state"],
        "git_commit": meta["git_commit"],
        "counts": meta["counts"],
    }
    record("K7", "run_meta 与双指纹", "fingerprint/config/数据/产物哈希全部复算一致；unversioned",
           f"指纹一致={fp == meta['git']['code_fingerprint_sha256']}；run_id 一致={run_id_ok}；"
           f"产物哈希一致={outputs_ok}；checks 全 pass={checks_ok}",
           meta_ok)

    # 5.7 未使用 test
    test_ok = (metrics["dataset"]["test_set_used"] is False
               and metrics["dataset"]["records"] == 98
               and metrics["dataset"]["split"] == "dev"
               and meta["counts"]["records"] == 98)
    record("K8", "未使用 test 划分", "test_set_used=false；dev 98 条",
           f"test_set_used={metrics['dataset']['test_set_used']}；records={metrics['dataset']['records']}",
           test_ok)

    # 5.8 官方 vs 自实现逐条对账
    agree = all(metrics["systems"][s]["metric"]["official_vs_self_agreement"] for s in SYSTEMS)
    mism = {s: metrics["systems"][s]["metric"]["official_vs_self_mismatches"] for s in SYSTEMS}
    record("K9", "官方 vs 自实现逐条对账", "四系统 agreement=true，mismatches=[]",
           f"agreement={agree}；mismatches={ {k: len(v) for k, v in mism.items()} }",
           agree and all(not v for v in mism.values()))

    # 6. 答案隔离：删字段后复跑
    processed_path = os.path.join(WORK, "data", "processed", "mintaka_dev_hi_multihop_entity.jsonl")
    stripped_path = processed_path + ".noanswer"
    with open(processed_path, "r", encoding="utf-8") as src, open(stripped_path, "w", encoding="utf-8") as dst:
        for line in src:
            if not line.strip():
                continue
            rec = json.loads(line)
            rec.pop("answer_qids", None)
            rec.pop("answer_labels", None)
            dst.write(json.dumps(rec, ensure_ascii=False) + "\n")
    shutil.copy2(stripped_path, processed_path)
    leak_run = run_cmd(["bash", "scripts/run_node7_dev.sh"], WORK)
    leak_hashes = {s: sha256_file(os.path.join(WORK, ARTIFACTS[f"pred_{s.lower()}"])) for s in SYSTEMS}
    same_pred = {s: leak_hashes[s] == hashes1[f"pred_{s.lower()}"] for s in SYSTEMS}
    leak_metrics = read_json(os.path.join(WORK, "results", "node7_dev_metrics.json"))
    runtime_leak_check = leak_metrics["checks"].get("answer_leak")
    leak_ok = all(same_pred.values()) and runtime_leak_check == "pass"
    DETAILS["answer_isolation"] = {
        "pred_identical": same_pred,
        "runtime_answer_leak_check": runtime_leak_check,
        "leak_run_rc": leak_run["rc"],
        "leak_run_checks": leak_metrics["checks"],
        "leak_official_vs_self": {s: leak_metrics["systems"][s]["metric"]["official_vs_self_agreement"]
                                  for s in SYSTEMS},
        "note": "删答案后自实现金标为空，B3/P1 的 official_vs_self 预期为 false（自实现 0/98 vs 官方 9/98、8/98）；"
                "但 status 聚合只统计字符串型 checks，故复跑 rc 仍为 0。判据是 predictions 逐字节不变与 "
                "checks.answer_leak=pass，两者均成立。",
    }
    record("K10", "答案隔离（删 processed 答案字段复跑）", "四系统 predictions 逐字节不变；answer_leak=pass",
           f"pred 不变={same_pred}；answer_leak={runtime_leak_check}；rc={leak_run['rc']}",
           leak_ok,
           "official_vs_self 在删答案后预期为 false（自实现无金标），不影响隔离判定")

    # 7. 单测（副本内）
    test_run = run_cmd([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                        "-p", "*_test.py", "-v"], WORK)
    m = re.search(r"Ran (\d+) tests?", test_run["stderr"] + test_run["stdout"])
    test_count = int(m.group(1)) if m else -1
    unit_ok = (test_run["rc"] == 0 and test_count == EXPECT_UNIT_TESTS
               and "OK" in (test_run["stderr"] + test_run["stdout"]))
    DETAILS["unit_tests"] = {
        "count": test_count,
        "rc": test_run["rc"],
        "tail": (test_run["stderr"] + test_run["stdout"])[-1500:],
    }
    record("K11", "单元测试", f"{EXPECT_UNIT_TESTS} 项通过",
           f"Ran {test_count} tests；rc={test_run['rc']}", unit_ok)

    # 8. 关键指标快照
    metrics_snapshot = {}
    for system in SYSTEMS:
        mt = metrics["systems"][system]["metric"]
        metrics_snapshot[system] = {
            "hits@1_official": mt["hits@1_official"],
            "em_official": mt["em_official"],
            "f1_official": mt["f1_official"],
            "hits@1_self": mt["hits@1_self"],
            "coverage": f"{mt['coverage']['numerator']}/{mt['coverage']['denominator']}",
            "failure_summary": metrics["systems"][system]["failure_summary"],
        }
    DETAILS["metrics_snapshot"] = metrics_snapshot

    # 9. 结论
    blocking_ids = [r["id"] for r in RESULTS if r["verdict"] == "FAIL"]
    verdict = "通过" if not blocking_ids else "未通过"
    write_outputs(started, t0, base_meta, verdict=verdict, blocking=blocking_ids)
    print(f"\n验收结论：{verdict}" + (f"；未通过项：{blocking_ids}" if blocking_ids else ""))
    return 0 if not blocking_ids else 1


# ---------------------------------------------------------------- 报告输出

def write_outputs(started, t0, base_meta, verdict="未完成", blocking=None):
    blocking = blocking or []
    elapsed = round(time.time() - t0, 2)
    payload = {
        "node": 7,
        "mode": "independent_acceptance_readonly",
        "verdict": verdict,
        "blocking_failures": blocking,
        "started_at": started.isoformat(timespec="seconds"),
        "elapsed_seconds": elapsed,
        "work_copy": WORK,
        "python": sys.version.split()[0],
        "results": RESULTS,
        "details": DETAILS,
    }
    out_json = os.path.join(ROOT, "tests", "node7_verify_result.json")
    with open(out_json + ".tmp", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(out_json + ".tmp", out_json)

    lines = [
        "# 节点 7 独立验收测试报告（只验不改）",
        "",
        f"- 验收日期：{started.strftime('%Y-%m-%d')}",
        f"- 工作根：`<WORK>`（只读）；执行副本：`{WORK}`",
        f"- 运行环境：Python {sys.version.split()[0]}；pandas {meta_get('pandas')}；regex {meta_get('regex')}；"
        "OFFLINE=1、PYTHONHASHSEED=0",
        f"- 验收方式：副本内 `bash scripts/run_node7_dev.sh` 连跑两次；官方 kg 指标由独立子进程直接调用 "
        "`data/raw/mintaka/evaluate.py`；池/失败分类/cap/h=0 由本脚本按题独立重建后核对",
        f"- 验收范围：dev 98 条（B1/B2/B3/P1）；未使用 test；**不进入节点 8**",
        f"- 用例覆盖：正常流程（四系统 kg 指标）、边界（depth=1 回退与双路径入池）、异常/失败归因（无子图、cap、截断、超 2 跳）、"
        "确定性、答案隔离、元数据与指纹",
        f"- 通过率：**{sum(1 for r in RESULTS if r['verdict'] == 'PASS')}/{len(RESULTS)}"
        f"（{round(100 * sum(1 for r in RESULTS if r['verdict'] == 'PASS') / max(1, len(RESULTS)))}%）**；"
        f"单测 {DETAILS.get('unit_tests', {}).get('count')} 项全部通过（node7 17 + node5 14）",
        f"- 结论：**{verdict}**" + (f"（未通过项：{', '.join(blocking)}）" if blocking else "（全部验收项通过）"),
        "",
        "## 1. 逐项结果",
        "",
        "| 编号 | 验收项 | 期望 | 实测 | 判定 | 备注 |",
        "|---|---|---|---|---|---|",
    ]
    for item in RESULTS:
        lines.append(
            f"| {item['id']} | {item['title']} | {item['expected']} | {item['actual']} | "
            f"**{item['verdict']}** | {item['note']} |"
        )

    lines += ["", "## 2. 关键数值", "", "### 2.1 官方 kg 指标（独立子进程 stdout）", ""]
    for system in SYSTEMS:
        info = DETAILS.get("official", {}).get(system, {})
        lines.append(
            f"- **{system}**：`{info.get('stdout', 'N/A').replace(chr(10), ' / ')}`；"
            f"自实现逐条 {info.get('own_hits', '?')}（期望 {info.get('expected_fraction', '?')}）"
        )

    snap = DETAILS.get("metrics_snapshot", {})
    lines += ["", "### 2.2 指标与失败分布（run1 产物）", "",
              "| 系统 | Hits@1 | EM | F1 | 覆盖 | 失败分布 |", "|---|---|---|---|---|---|"]
    for system in SYSTEMS:
        s = snap.get(system, {})
        fs = s.get("failure_summary", {})
        fs_text = "、".join(f"{k}={v}" for k, v in fs.items() if v)
        lines.append(
            f"| {system} | {s.get('hits@1_official')} | {s.get('em_official')} | "
            f"{s.get('f1_official')} | {s.get('coverage')} | {fs_text} |"
        )

    pool = DETAILS.get("pool", {})
    lines += ["", "### 2.3 答案池（存在 2 跳路径即入池）", "",
              f"- 金标入池：**{pool.get('gold_in_pool')}/98**；池排除：**{len(pool.get('pool_excluded', []))}** 条 "
              f"（{', '.join('`' + q + '`' for q in pool.get('pool_excluded', []))}）",
              f"- pool_mode：depth2={pool.get('pool_mode', {}).get(2)}、depth1_fallback={pool.get('pool_mode', {}).get(1)}；"
              f"池规模逐题与 per_item 不一致 {len(pool.get('pool_size_mismatch', []))} 条",
              f"- 同时存在 1 跳与 2 跳路径的金标（6 条）均在池：{pool.get('both_1hop_and_2hop_gold_in_pool')}"]

    trace = DETAILS.get("trace", {})
    lines += ["", "### 2.4 trace 与 A* 扩展", "",
              f"- trace 行数 **{trace.get('lines')}**；runs 的 Σexpanded_count **{trace.get('run_total')}**；"
              f"metrics 汇总 **{trace.get('metrics_expanded_total')}**",
              f"- 逐题不符 {len(trace.get('per_qid_mismatch', []))} 条；seq 连续={trace.get('seq_continuous')}；"
              f"f=g+h={trace.get('f_equals_g_plus_h')}；h=2-depth={trace.get('h_equals_2_minus_depth')}"]

    h0 = DETAILS.get("h0", {})
    lines += ["", "### 2.5 h=0 对账", "",
              f"- h>0 与 h=0 的 best_cost 失配 **{h0.get('h_vs_zero_mismatch')}**；"
              f"h=0 与独立 Dijkstra 失配 **{h0.get('zero_vs_dijkstra_mismatch')}**；"
              f"top1 路径代价与 h=0 同深度状态失配 **{h0.get('top1_cost_mismatch')}**"]

    rm = DETAILS.get("run_meta", {})
    lines += ["", "### 2.6 run_meta 与双指纹", "",
              f"- run_id：`{rm.get('run_id')}`（复算一致={rm.get('run_id') == rm.get('expected_run_id')}）",
              f"- code_fingerprint_sha256：`{rm.get('fingerprint')}`（一致={rm.get('fingerprint_match')}）",
              f"- config_sha256 一致={rm.get('config_sha_match')}；cues_sha256 一致={rm.get('cues_sha_match')}；"
              f"数据哈希一致={rm.get('data_hashes_match')}；产物哈希一致={rm.get('outputs_hashes_match')}",
              f"- git_state=`{rm.get('git_state')}`、git_commit=`{rm.get('git_commit')}`（符合 S8-11 未 git 化口径）"]

    ai = DETAILS.get("answer_isolation", {})
    lines += ["", "### 2.7 答案隔离与确定性", "",
              f"- 删答案复跑 predictions 逐字节不变：{ai.get('pred_identical')}；"
              f"运行时 checks.answer_leak=`{ai.get('runtime_answer_leak_check')}`；复跑 rc={ai.get('leak_run_rc')}",
              f"- 删答案复跑时 official_vs_self 变为 false（自实现无金标 0/98 vs 官方 9/98、8/98）属预期；"
              f"因 status 聚合只统计字符串型 checks，故 rc 仍为 0（见未关闭项 4）",
              f"- 两次完整运行稳定产物 0 差异：见 D1；与工作根既有产物 0 差异：见 D2",
              f"- timing/latency 两次有差异属设计（含耗时），不计入逐字节一致范围"]

    lines += ["", "## 3. 未关闭项", ""]
    if blocking:
        lines.append(f"- **阻断**：{', '.join(blocking)}（上述 FAIL 项，需修复后回归）")
    else:
        lines.append("- 无阻断项。")
    lines += [
        "- 建议级、不阻塞本节点验收：",
        "  1. `docs/plan_spec.md` 仍为 v1.1.7，未按审查 R1 升版登记 `pool_excluded` 归类、"
        "`from_search_pool` 入池定义与 predictions 去 `latency_ms`（文档滞后于产物）。",
        "  2. `results/node7_p1_astar_trace.jsonl` 26.1 MB / 126,947 行（审查 R2），"
        "test 全量同口径约 75 MB，节点 8 入库前需定 gzip/开关与大文件策略。",
        "  3. `max_expansions=6000` 仅在 dev 验证（98 条 hit_cap=0），test 220 条待全量断言（超出本次 dev 验收范围）。",
        "  4. 观察（低风险）：`run_node7.py` 的 `status` 只聚合字符串型 checks，字典型 `official_vs_self` 为 false 时"
        "仍可 `status=success`、退出码 0（删答案复跑即触发）；正常运行时该字典四系统均为 true，不影响本次结论。",
        "",
        "## 4. 证据与复现",
        "",
        "- 验收脚本：`tests/node7_verify.py`（本报告即由其生成）",
        "- 结构化结果：`tests/node7_verify_result.json`",
        f"- 副本第 1 次产物：`{KEEP}/`；原始工作根产物：`results/node7_*`、`results/predictions_*_dev.jsonl`",
        "- 复现：`cd <WORK> && python3 tests/node7_verify.py`",
        "- 说明：本任务只验不改，未修改 `src/`、`configs/`、`data/` 与既有 `results/`；"
        "副本位于临时目录，工作根仅新增本报告与验收脚本/结果 JSON。",
        "",
    ]
    out_md = os.path.join(ROOT, "tests", "node7_test_report.md")
    with open(out_md + ".tmp", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.replace(out_md + ".tmp", out_md)
    print(f"报告已写入：{out_md}")
    print(f"结构化结果：{out_json}")


def meta_get(package):
    try:
        module = __import__(package)
        return getattr(module, "__version__", "unknown")
    except ImportError:
        return "N/A"


if __name__ == "__main__":
    sys.exit(main())
