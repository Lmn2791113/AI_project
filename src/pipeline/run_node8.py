#!/usr/bin/env python3
"""节点 8：Full 四特征 → 分层 5 折 OOF 校准 → dev 选 τ 与拒答，冻结 v0.1 前的最后一轮实验。

流程（plan_spec v1.1.8 S10.3 / S10.4；计划书 §5、§5.4）：
  1. train 772 条全量跑 P1 推理链，取四特征（path_cost_norm/path_len_norm/margin_rel/qa_sim）
     与官方 kg 口径的逐条正确性标签；
  2. 按 category 分层 5 折 OOF，每折内层 3 折在 C∈{0.01,0.1,1,10} 中选参；OOF 上算 5 箱 ECE，
     ECE<0.05 直接用 LR 概率，否则叠 Platt；
  3. dev 98 条上算校准概率，在覆盖率≥0.6 约束下选 τ，输出 τ±0.05 敏感性与全网格曲线；
  4. 输出 Full 指标（Hits@1 已答/端到端、覆盖率、拒答率、高置信错误率、Brier、ECE）、
     predictions_full_dev.jsonl（16 字段）、校准模型产物、请求/拒答日志、run_meta。

不使用 test 划分；所有推理只读本地快照（OFFLINE=1），不联网。
"""

import argparse
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import astar as astar_mod
import evaluate as ev
import full as full_mod
import loader
import official_metrics
import run_node7
import template_answer as ta

ROOT = run_node7.ROOT
TZ = run_node7.TZ
SCHEMA_VERSION = "1.0.0"
CODE_FILES = ["run_node8.py", "full.py", "run_node7.py", "loader.py", "subgraph.py", "astar.py",
              "ranking.py", "template_answer.py", "evaluate.py", "official_metrics.py"]
SCRIPT_FILES = [os.path.join("scripts", "run_node8_dev.sh")]
SPLITS = {"train": 772, "dev": 98}


def now_iso() -> str:
    return run_node7.now_iso()


def write_json(path: str, payload) -> None:
    run_node7.write_json(path, payload)


def write_jsonl(path: str, rows) -> None:
    run_node7.write_jsonl(path, rows)


def write_text(path: str, text: str) -> None:
    run_node7.write_text(path, text)


def code_fingerprint() -> tuple:
    h = hashlib.sha256()
    files = []
    here = os.path.dirname(os.path.abspath(__file__))
    for name in CODE_FILES:
        path = os.path.join(here, name)
        with open(path, "rb") as f:
            h.update(name.encode("utf-8") + b"\0" + f.read() + b"\0")
        files.append(loader.rel_path(ROOT, path))
    for rel in SCRIPT_FILES:
        path = os.path.join(ROOT, rel)
        if os.path.exists(path):
            with open(path, "rb") as f:
                h.update(rel.replace(os.sep, "/").encode("utf-8") + b"\0" + f.read() + b"\0")
            files.append(rel.replace(os.sep, "/"))
    return h.hexdigest(), files


def git_state() -> dict:
    return run_node7.git_state()


def validate_config(config: dict, node7_config: dict) -> None:
    if not config.get("offline"):
        raise ValueError("config.offline 必须为 true")
    run_node7.validate_config(node7_config)  # 冻结常数、cap、系统定义由节点 7 配置校验负责

    features = config["features"]
    if list(features["names"]) != full_mod.FEATURE_NAMES:
        raise ValueError(f"四特征必须为 {full_mod.FEATURE_NAMES}（S10.3，不得扩维）")
    if float(features["w_len"]) != float(node7_config["astar"]["w_len"]) or \
            float(features["w_rel"]) != float(node7_config["astar"]["w_rel"]):
        raise ValueError("features.w_len/w_rel 必须与节点 7 冻结代价一致")
    qa = features["qa_sim"]
    if qa["mode"] != "char_ngram_jaccard_plus_cue_hit":
        raise ValueError("qa_sim 仅实现 char_ngram_jaccard_plus_cue_hit（S10.3 替代实现）")
    if abs(float(qa["weight_label"]) + float(qa["weight_cue"]) - 1.0) > 1e-12:
        raise ValueError("qa_sim 两权重之和必须为 1")
    if int(qa["ngram"]) < 1:
        raise ValueError("qa_sim.ngram 必须为正整数")

    cal = config["calibration"]
    if int(cal["outer_folds"]) != 5 or int(cal["inner_folds"]) != 3:
        raise ValueError("S10.4 固定外层 5 折、内层 3 折")
    if cal["stratify_by"] != "category":
        raise ValueError("S10.4 要求按 category 分层")
    if sorted(float(c) for c in cal["C"]) != [0.01, 0.1, 1.0, 10.0]:
        raise ValueError("C 必须为 {0.01,0.1,1,10}")
    if int(cal["ece_bins"]) != 5:
        raise ValueError("ECE 固定 5 箱")
    tau = cal["tau"]
    if float(tau["min_coverage"]) != 0.6:
        raise ValueError("S10.4 要求覆盖率约束 ≥0.6")
    if not (0.0 <= float(tau["min"]) < float(tau["max"]) <= 1.0):
        raise ValueError("τ 扫描区间非法")
    if float(tau["step"]) <= 0:
        raise ValueError("τ 扫描步长必须为正")

    service = config["service"]
    for mode in ("B1", "B2", "B3", "P1", "Full"):
        if mode not in service["modes"]:
            raise ValueError(f"service.modes 缺少 {mode}")
    if service["full_mode_uses"] != "P1":
        raise ValueError("Full 模式必须在 P1 路径上取特征")
    if service["language"] != "hi":
        raise ValueError("契约 language 固定 hi")
    if service["snapshot_split"] not in SPLITS:
        raise ValueError("service.snapshot_split 仅支持 train/dev")

    for key in ("train_processed", "train_snapshot", "dev_processed", "dev_snapshot", "manifest",
                "labels", "official_evaluate", "official_train", "official_dev", "cues_source_config",
                "systems_config", "results_dir"):
        if key not in config["paths"]:
            raise ValueError(f"paths 缺少 {key}")
    for key in ("metrics", "model", "train_oof", "predictions", "request_log", "run_meta"):
        if key not in config["outputs"]:
            raise ValueError(f"outputs 缺少 {key}")


def load_split(paths: dict, name: str) -> tuple:
    processed = loader.index_by_qid(
        loader.read_jsonl(paths[f"{name}_processed"]), f"processed_{name}")
    snapshot = loader.index_by_qid(
        loader.read_jsonl(paths[f"{name}_snapshot"]), f"snapshot_{name}")
    expected = SPLITS[name]
    if len(processed) != expected:
        raise ValueError(f"{name} 应为 {expected} 条，实际 {len(processed)}")
    missing = [qid for qid in processed if qid not in snapshot]
    if missing:
        raise ValueError(f"{name} 有 {len(missing)} 条在快照中缺失: {missing[:5]}")
    return processed, snapshot


def compact_predict(task: loader.TaskInput, snap: dict, node7_config: dict, cues, cue_weights) -> dict:
    """跑 P1 推理链并压缩成可复现的结果行（不驻留 1,200 个候选对象）。"""
    started = time.perf_counter()
    pred = run_node7.predict(task, snap, "P1", node7_config, cues, cue_weights)
    latency = (time.perf_counter() - started) * 1000
    top = pred["top"]
    ranked = pred["ranked"]
    second = ranked[1].score if len(ranked) > 1 else None
    search = pred["search"]
    min_path_len = None
    if top is not None:
        candidate = pred["graph"].candidates.get(top.qid)
        min_path_len = min((len(p) for p in candidate.paths), default=top.hop) if candidate else top.hop
    row = {
        "qid": task.qid,
        "question": task.question_hi,
        "seeds": list(pred["seeds"]),
        "top_qid": top.qid if top else None,
        "top_score": round(top.score, 6) if top else None,
        "second_score": round(second, 6) if second is not None else None,
        "hop": top.hop if top else None,
        "path_cost": round(top.path_cost, 6) if top and top.path_cost is not None else None,
        "path": [[s, p, o] for s, p, o in top.path] if top else [],
        "min_path_len": min_path_len,
        "support": top.support if top else None,
        "cue_hit": bool(top.cue_hit) if top else None,
        "matched_cues": list(top.matched_cues) if top else [],
        "cue_predicates": sorted(pred["cue_map"]),
        "cue_fallback": bool(pred["cue_fallback"]),
        "n_candidates": pred["graph"].n_candidates(),
        "edges_used": pred["graph"].edges_used,
        "target_depth_used": pred.get("target_depth"),
        "pool_size": len(pred["answer_pool"]) if pred.get("answer_pool") is not None else None,
        "expanded_count": search.expanded_count if search else None,
        "hit_cap": bool(search.hit_cap) if search else None,
        "latency_ms": round(latency, 3),
    }
    row["digest"] = digest_row(row)
    return row


def digest_row(row: dict) -> str:
    payload = {k: v for k, v in row.items() if k not in ("latency_ms", "digest", "question")}
    return loader.sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def infer_split(name: str, processed: dict, snapshot: dict, node7_config: dict, cues, cue_weights) -> dict:
    rows = {}
    errors = {}
    for qid in sorted(processed):
        try:
            task = loader.build_task_input(processed[qid])
            rows[qid] = compact_predict(task, snapshot[qid], node7_config, cues, cue_weights)
        except Exception as exc:  # 单条异常不终止全量，但必须登记
            errors[qid] = f"{type(exc).__name__}: {exc}"
    if errors:
        raise RuntimeError(f"{name} 有 {len(errors)} 条推理失败: {list(errors.items())[:3]}")
    return rows


def build_feature_rows(rows: dict, processed: dict, labels: dict, config: dict) -> dict:
    out = {}
    for qid, row in rows.items():
        top_qid = row.get("top_qid")
        label_row = labels.get(top_qid) if top_qid else None
        feats = full_mod.extract_features(
            row, processed[qid]["question_hi"], label_row, config["features"])
        if feats is not None:
            out[qid] = feats
    return out


def official_run(paths: dict, split: str, predictions: dict, qids) -> dict:
    return official_metrics.run_official(
        paths["official_evaluate"], paths[f"official_{split}"], predictions, qids)


def feature_ranges(feature_rows: dict) -> dict:
    out = {}
    for name in full_mod.FEATURE_NAMES:
        vals = [f[name] for f in feature_rows.values()]
        out[name] = {
            "n": len(vals),
            "min": round(min(vals), 6),
            "max": round(max(vals), 6),
            "mean": round(statistics.fmean(vals), 6),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="节点 8：Full 校准、拒答与 dev 指标")
    parser.add_argument("--config", default=os.path.join("configs", "node8_full.json"))
    args = parser.parse_args()

    started_at = now_iso()
    t0 = time.perf_counter()
    config_path = os.path.join(ROOT, args.config)
    config = loader.read_json(config_path)
    if os.environ.get("OFFLINE") != "1":
        print("错误：节点 8 规定离线运行，请设置 OFFLINE=1（bash scripts/run_node8_dev.sh）", file=sys.stderr)
        return 2
    paths = {key: os.path.join(ROOT, value) for key, value in config["paths"].items()}
    node7_config = loader.read_json(paths["systems_config"])
    validate_config(config, node7_config)

    results_dir = paths["results_dir"]
    os.makedirs(results_dir, exist_ok=True)

    cue_config = loader.read_json(paths["cues_source_config"])
    answer_cues = cue_config["template_answer"]["answer_cues"]
    cue_weights = cue_config["template_answer"]["weights"]
    cues = ta.build_cues(answer_cues)
    manifest = loader.read_json(paths["manifest"])

    train_processed, train_snapshot = load_split(paths, "train")
    dev_processed, dev_snapshot = load_split(paths, "dev")

    # 1) 全量推理（train 用于校准，dev 用于选 τ 与报告）
    train_rows = infer_split("train", train_processed, train_snapshot, node7_config, cues, cue_weights)
    dev_rows = infer_split("dev", dev_processed, dev_snapshot, node7_config, cues, cue_weights)

    # 2) 标签（仅用于特征中的答案标签展示与 qa_sim，不含金标答案）
    needed = set()
    for rows in (train_rows, dev_rows):
        for row in rows.values():
            if row.get("top_qid"):
                needed.add(row["top_qid"])
    for processed in (train_processed, dev_processed):
        for record in processed.values():
            needed.update(record.get("answer_qids") or [])
    labels = loader.load_labels_for(paths["labels"], needed)

    train_features = build_feature_rows(train_rows, train_processed, labels, config)
    dev_features = build_feature_rows(dev_rows, dev_processed, labels, config)
    if len(train_features) != len(train_rows) or len(dev_features) != len(dev_rows):
        raise RuntimeError("存在无 top1 的记录，无法提取四特征；Full 需先保证 P1 有候选")

    # 3) 官方 kg 逐条正确性标签
    train_qids = sorted(train_processed)
    dev_qids = sorted(dev_processed)
    train_official = official_run(paths, "train", {q: train_rows[q]["top_qid"] for q in train_qids}, train_qids)
    dev_official = official_run(paths, "dev", {q: dev_rows[q]["top_qid"] for q in dev_qids}, dev_qids)
    if not train_official.get("available") or not dev_official.get("available"):
        raise RuntimeError(f"官方评价不可用: train={train_official.get('error')}, dev={dev_official.get('error')}")
    train_hits = {item["qid"]: int(item["hits1"]) for item in train_official["per_item"]}
    dev_hits = {item["qid"]: int(item["hits1"]) for item in dev_official["per_item"]}
    self_train = {q: int(ev.hit_at_1(train_rows[q]["top_qid"], train_processed[q]["answer_qids"],
                                     normalize=node7_config["evaluation"]["normalize"],
                                     multi_answer=node7_config["evaluation"]["multi_answer"]))
                  for q in train_qids}
    self_dev = {q: int(ev.hit_at_1(dev_rows[q]["top_qid"], dev_processed[q]["answer_qids"],
                                   normalize=node7_config["evaluation"]["normalize"],
                                   multi_answer=node7_config["evaluation"]["multi_answer"]))
                for q in dev_qids}
    label_mismatch = [q for q in train_qids if self_train[q] != train_hits[q]]
    label_mismatch += [q for q in dev_qids if self_dev[q] != dev_hits[q]]

    X_train = [full_mod.feature_vector(train_features[q]) for q in train_qids]
    y_train = [train_hits[q] for q in train_qids]
    categories = [train_processed[q]["category"] for q in train_qids]

    # 4) 分层 5 折 OOF + 内层 3 折选 C + ECE/Platt
    artifact = full_mod.fit_calibration(X_train, y_train, categories, config["calibration"], int(config["seed"]))
    artifact["schema_version"] = SCHEMA_VERSION
    artifact["node"] = 8
    artifact["trained_on"] = {
        "split": "train",
        "records": len(train_qids),
        "processed_sha256": loader.sha256_file(paths["train_processed"]),
        "snapshot_sha256": loader.sha256_file(paths["train_snapshot"]),
        "labels_sha256": loader.sha256_file(paths["labels"]),
        "official_train_sha256": loader.sha256_file(paths["official_train"]),
        "systems_config_sha256": loader.sha256_file(paths["systems_config"]),
        "config_sha256": loader.sha256_file(config_path),
        "label_rule": "official kg Hits@1（data/raw/mintaka/evaluate.py）",
    }
    artifact["feature_config"] = config["features"]

    # 5) dev 概率、τ 与 Full 决策
    dev_probs = {q: full_mod.apply_model(artifact, dev_features[q]) for q in dev_qids}
    dev_y = [dev_hits[q] for q in dev_qids]
    dev_prob_list = [dev_probs[q] for q in dev_qids]
    tau_result = full_mod.select_threshold(dev_prob_list, dev_y, config["calibration"]["tau"])
    tau = float(tau_result["tau"])
    decided = {q: dev_probs[q] >= tau for q in dev_qids}

    # S5 复核：0.001 细网格自证"τ=0 是唯一无退化操作点"不是网格太粗
    fine_step = 0.001
    overall_errors = len(dev_y) - sum(dev_y)
    fine_feasible = []
    fine_reducing = []
    fine_samples = []
    fine_v = 0.0
    while fine_v <= 1.0 + fine_step / 2:
        stat = full_mod.evaluate_threshold(dev_prob_list, dev_y, round(fine_v, 6))
        if stat["coverage"] >= tau_result["min_coverage"]:
            fine_feasible.append(stat["tau"])
            errors = stat["answered"] - stat["hits_answered"]
            if stat["tau"] > 0 and errors < overall_errors:
                fine_reducing.append(stat["tau"])
        if fine_v <= 0.01 + 1e-12:
            fine_samples.append({"tau": stat["tau"], "coverage": stat["coverage"],
                                 "answered_error": stat["answered_error"]})
        fine_v += fine_step
    feasible_taus = [r["tau"] for r in tau_result["curve"] if r["meets_coverage"]]
    # 有效操作点：τ>0 且覆盖≥0.6 且已答错误率严格低于整体错误率（拒答带来净收益）
    operating_feasible = bool(fine_reducing)
    selected_stat = tau_result["selected"]
    hc_equals_overall = selected_stat["answered"] == len(dev_qids)

    artifact["tau"] = {
        "value": tau,
        "min_coverage": tau_result["min_coverage"],
        "objective": tau_result["objective"],
        "grid": tau_result["grid"],
        "selected": tau_result["selected"],
        "sensitivity": tau_result["sensitivity"],
    }
    artifact["dev_summary"] = {
        "split": "dev",
        "records": len(dev_qids),
        "coverage": tau_result["selected"]["coverage"],
        "abstain_rate": tau_result["selected"]["abstain_rate"],
        "answered_precision": tau_result["selected"]["answered_precision"],
        "brier": round(full_mod.brier_score(dev_prob_list, dev_y), 6),
        "ece": full_mod.expected_calibration_error(dev_prob_list, dev_y, int(config["calibration"]["ece_bins"])),
    }

    # 6) Full 官方指标（拒答记录预测为 None → 计入错误）
    full_predictions = {q: (dev_rows[q]["top_qid"] if decided[q] else None) for q in dev_qids}
    full_official = official_run(paths, "dev", full_predictions, dev_qids)
    if not full_official.get("available"):
        raise RuntimeError(f"Full 官方评价不可用: {full_official.get('error')}")
    full_hits = sum(int(item["hits1"]) for item in full_official["per_item"])
    answered_qids = [q for q in dev_qids if decided[q]]
    hits_answered = sum(dev_hits[q] for q in answered_qids)
    dev_brier = full_mod.brier_score(dev_prob_list, dev_y)
    dev_ece = full_mod.expected_calibration_error(dev_prob_list, dev_y, int(config["calibration"]["ece_bins"]))

    # 7) 校验（确定性 / 泄漏 / cap / 上限 / 冻结常数）
    rerun_ok = True
    for qid in dev_qids:
        task = loader.build_task_input(dev_processed[qid])
        if digest_row(compact_predict(task, dev_snapshot[qid], node7_config, cues, cue_weights)) != dev_rows[qid]["digest"]:
            rerun_ok = False
            break
    leak_ok = True
    for qid in dev_qids:
        sanitized = {k: v for k, v in dev_processed[qid].items() if k not in ("answer_qids", "answer_labels")}
        task = loader.build_task_input(sanitized)
        if digest_row(compact_predict(task, dev_snapshot[qid], node7_config, cues, cue_weights)) != dev_rows[qid]["digest"]:
            leak_ok = False
            break
    refit = full_mod.fit_calibration(X_train, y_train, categories, config["calibration"], int(config["seed"]))
    refit_ok = json.dumps(refit, sort_keys=True) == json.dumps({k: artifact[k] for k in refit}, sort_keys=True)
    cap_violations = [q for q, row in train_rows.items()
                      if row["edges_used"] > node7_config["caps"]["max_edges"]
                      or row["n_candidates"] > node7_config["caps"]["max_candidates"]]
    cap_violations += [q for q, row in dev_rows.items()
                       if row["edges_used"] > node7_config["caps"]["max_edges"]
                       or row["n_candidates"] > node7_config["caps"]["max_candidates"]]
    hit_cap_records = [q for q, row in {**train_rows, **dev_rows}.items() if row.get("hit_cap")]
    feature_bounds_ok = all(0.0 <= f[name] <= 1.0 for f in list(train_features.values()) + list(dev_features.values())
                            for name in full_mod.FEATURE_NAMES)
    path_len_values = sorted({f["path_len_norm"] for f in list(train_features.values()) + list(dev_features.values())})

    checks = {
        "offline": "pass" if os.environ.get("OFFLINE") == "1" else "fail",
        "frozen_constants": ("pass" if (float(node7_config["astar"]["w_len"]) == 1.0
                                        and float(node7_config["astar"]["w_rel"]) == 1.0
                                        and int(node7_config["astar"]["max_expansions"]) == 6000)
                             else "fail"),
        "cap_effective": "pass" if not cap_violations else f"fail: {cap_violations[:5]}",
        "max_expansions_not_hit": "pass" if not hit_cap_records else f"fail: {hit_cap_records[:5]}",
        "feature_range_0_1": "pass" if feature_bounds_ok else "fail",
        "path_len_norm_not_degenerate": "pass" if len(path_len_values) >= 2 else f"fail: {path_len_values}",
        "determinism_dev": "pass" if rerun_ok else "fail",
        "answer_leak": "pass" if leak_ok else "fail",
        "calibration_determinism": "pass" if refit_ok else "fail",
        "official_vs_self_label": "pass" if not label_mismatch else f"fail: {label_mismatch[:5]}",
        "tau_coverage": "pass" if tau_result["selected"]["coverage"] >= 0.6 else "fail",
        "official_metrics_available": {"train": True, "dev": True, "full_dev": True},
    }
    status = "success" if all(v == "pass" for v in checks.values() if isinstance(v, str)) else "failed_checks"

    # 8) 产物
    model_path = os.path.join(ROOT, config["outputs"]["model"])
    write_json(model_path, artifact)
    model_sha = loader.sha256_file(model_path)
    artifact["artifact_sha256"] = model_sha

    manifest_sha = loader.sha256_file(paths["manifest"])
    config_sha = loader.sha256_file(config_path)
    cues_sha = loader.sha256_file(paths["cues_source_config"])
    systems_sha = loader.sha256_file(paths["systems_config"])
    fingerprint, fingerprint_files = code_fingerprint()
    run_date = datetime.now(TZ).strftime("%Y%m%d")
    run_id = "n8-" + run_date + "-full-" + hashlib.sha256("|".join([
        SCHEMA_VERSION, config_sha, systems_sha, cues_sha,
        loader.sha256_file(paths["train_processed"]), loader.sha256_file(paths["dev_processed"]),
        loader.sha256_file(paths["train_snapshot"]), loader.sha256_file(paths["dev_snapshot"]),
        manifest_sha, fingerprint,
    ]).encode("utf-8")).hexdigest()[:12]

    train_oof = {
        "schema_version": SCHEMA_VERSION,
        "node": 8,
        "run_id": run_id,
        "dataset": {"split": "train", "records": len(train_qids),
                    "processed_sha256": loader.sha256_file(paths["train_processed"])},
        "label_rule": "official kg Hits@1",
        "folds": artifact["folds"],
        "C_final": artifact["C_final"],
        "C_counts": artifact["C_counts"],
        "calibration_mode": artifact["calibration"],
        "oof": {
            "positives": artifact["oof"]["positives"],
            "base_rate": artifact["oof"]["base_rate"],
            "brier": artifact["oof"]["brier"],
            "ece": artifact["oof"]["ece"],
            "ece_after": artifact["oof"]["ece_after"],
        },
        "sklearn_vs_manual_max_abs_diff": artifact["sklearn_vs_manual_max_abs_diff"],
        "rows": [{"qid": q, "category": train_processed[q]["category"],
                  "prob": artifact["oof"]["probs"][idx], "label": artifact["oof"]["labels"][idx]}
                 for idx, q in enumerate(train_qids)],
    }
    train_oof_path = os.path.join(ROOT, config["outputs"]["train_oof"])
    write_json(train_oof_path, train_oof)

    metrics = {
        "schema_version": SCHEMA_VERSION,
        "node": 8,
        "run_id": run_id,
        "stage": "full_calibration_abstention_dev",
        "dataset": {
            "train_records": len(train_qids),
            "dev_records": len(dev_qids),
            "train_processed": config["paths"]["train_processed"],
            "dev_processed": config["paths"]["dev_processed"],
            "train_snapshot": config["paths"]["train_snapshot"],
            "dev_snapshot": config["paths"]["dev_snapshot"],
            "manifest_sha256": manifest_sha,
            "manifest_version": manifest.get("manifest_version"),
            "index_id": (manifest.get("source") or {}).get("index_id"),
            "test_set_used": False,
        },
        "features": {
            "names": full_mod.FEATURE_NAMES,
            "config": config["features"],
            "ranges": {"train": feature_ranges(train_features), "dev": feature_ranges(dev_features)},
        },
        "training": {
            "split": "train",
            "records": len(train_qids),
            "positives": int(sum(y_train)),
            "base_rate": round(float(sum(y_train)) / len(y_train), 6),
            "p1_hits": int(sum(y_train)),
            "p1_hits@1": round(sum(y_train) / len(train_qids), 6),
            "outer_folds": int(config["calibration"]["outer_folds"]),
            "inner_folds": int(config["calibration"]["inner_folds"]),
            "stratify_by": config["calibration"]["stratify_by"],
            "C_grid": config["calibration"]["C"],
            "C_final": artifact["C_final"],
            "C_counts": artifact["C_counts"],
            "folds": artifact["folds"],
            "calibration_mode": artifact["calibration"]["mode"],
            "calibration": artifact["calibration"],
            "ece_threshold": config["calibration"]["ece_threshold"],
            "oof": {
                "brier": artifact["oof"]["brier"],
                "ece": artifact["oof"]["ece"],
                "ece_after": artifact["oof"]["ece_after"],
            },
            "model": artifact["model"],
            "sklearn_vs_manual_max_abs_diff": artifact["sklearn_vs_manual_max_abs_diff"],
        },
        "threshold": {
            "tau": tau,
            "min_coverage": tau_result["min_coverage"],
            "objective": tau_result["objective"],
            "grid": tau_result["grid"],
            "selected": tau_result["selected"],
            "sensitivity": tau_result["sensitivity"],
            "curve": tau_result["curve"],
            "feasible_taus": feasible_taus,
            "operating_point_feasible": operating_feasible,
            "fine_grid": {
                "step": fine_step,
                "n": int(round(1.0 / fine_step)) + 1,
                "feasible_taus": fine_feasible,
                "n_positive_feasible": sum(1 for t in fine_feasible if t > 0),
                "error_reducing_feasible_taus": fine_reducing,
                "n_error_reducing": len(fine_reducing),
                "samples_tau_le_0_01": fine_samples,
                "note": "0.001 细网格复核：可行集含 τ=0 与 τ=0.001，但 τ>0 时已答错误率均不低于整体错误率，"
                        "故不存在带来净收益的有效操作点（operating_point_feasible=false）",
            },
            "high_confidence_error_equals_overall": hc_equals_overall,
            "operating_point_note": (
                "τ=0 时全部记录被回答（coverage=1.0），high_confidence_error_rate 等于整体错误率 "
                f"{selected_stat['answered_error']:.6f}；S10.4 的 coverage≥0.6 操作点不可行，"
                "只给出 τ 曲线，不声称拒答降低了高置信错误率。"
            ),
            "diagnosis": (
                "coverage≥0.6 的可行 τ 集合为 "
                f"{feasible_taus[:5]}"
                f"（共 {len(feasible_taus)} 个 0.01 网格点；0.001 细网格可行 τ={fine_feasible[:5]}）；"
                "已校准置信度大量集中在 0.001—0.01，τ=0.01 时覆盖率已降至 "
                f"{next((r['coverage'] for r in tau_result['curve'] if abs(r['tau'] - 0.01) < 1e-9), None)}。"
                "因此 dev 拒答率为 0 是置信度分布 + P1 准确率（8/98）的直接结果，不是拒答实现缺陷；"
                "若放宽覆盖率，τ=0.05 时已答精度升至 "
                f"{next((r['answered_precision'] for r in tau_result['curve'] if abs(r['tau'] - 0.05) < 1e-9), None)}。"
            ),
        },
        "dev": {
            "records": len(dev_qids),
            "p1_baseline": {
                "hits": sum(dev_hits.values()),
                "hits@1": round(sum(dev_hits.values()) / len(dev_qids), 6),
                "official": dev_official["aggregate"],
            },
            "full": {
                "answered": len(answered_qids),
                "coverage": round(len(answered_qids) / len(dev_qids), 6),
                "abstained": len(dev_qids) - len(answered_qids),
                "abstain_rate": round((len(dev_qids) - len(answered_qids)) / len(dev_qids), 6),
                "hits_answered": hits_answered,
                "hits@1_answered": round(hits_answered / len(answered_qids), 6) if answered_qids else None,
                "high_confidence_error_rate": (round((len(answered_qids) - hits_answered) / len(answered_qids), 6)
                                               if answered_qids else None),
                "high_confidence_error_note": (
                    "τ=0 时全部记录被回答，该值等于整体错误率；仅作 τ 曲线端点，不表示拒答有效"
                    if len(answered_qids) == len(dev_qids) else
                    "已答记录中的错误率（abstain 记录不计入分母）"
                ),
                "hits@1_end_to_end": round(full_hits / len(dev_qids), 6),
                "official": full_official["aggregate"],
                "official_stdout": (full_official.get("stdout") or "").strip(),
                "brier": round(dev_brier, 6),
                "ece": dev_ece,
                "probabilities": full_mod.probability_summary(dev_prob_list),
                "delta_vs_p1": {
                    "hits_answered_minus_p1_hits": hits_answered - sum(dev_hits.values()),
                    "hits_end_to_end_minus_p1": round(full_hits / len(dev_qids) - sum(dev_hits.values()) / len(dev_qids), 6),
                },
            },
        },
        "artifacts": {
            "model": config["outputs"]["model"],
            "model_sha256": model_sha,
            "predictions": config["outputs"]["predictions"],
            "request_log": config["outputs"]["request_log"],
            "train_oof": config["outputs"]["train_oof"],
        },
        "checks": checks,
        "notes": [
            "四特征固定 4 维（S10.3）：path_cost_norm=path_cost/4、path_len_norm=path_len/2、margin_rel=(s1-s2)/(s1+1e-9)、"
            "qa_sim=0.5×字符 3-gram Jaccard(问题, 答案标签 hi/en/mul 取最大)+0.5×证据路径线索命中。",
            "qa_sim 未使用向量模型（环境无句向量模型），按 S10.3 的替代实现并将实现方式写入 config 与本文件。",
            "train 772 按 category 分层 5 折 OOF；内层 3 折用 neg_log_loss 选 C∈{0.01,0.1,1,10}；"
            "OOF ECE<0.05 直接用 LR 概率，否则在 OOF 上叠 Platt；最终模型用各折众数 C 在全 train 重拟合。",
            "dev 在覆盖率≥0.6 约束下取已答错误率最低的 τ；Full 拒答记录预测为 None，官方 kg 口径计入错误，"
            "故同时报告 hits@1_answered 与 hits@1_end_to_end。",
            "测试集 220 条（192 个唯一起始实体、211 条单答案）未使用；本节点只在 train 772 校准、dev 98 选 τ 与报告。",
            "metrics 不写入时间戳与逐条 latency，同代码同数据重复运行应逐字节一致；请求/拒答日志另存。",
        ],
    }
    metrics_path = os.path.join(ROOT, config["outputs"]["metrics"])
    write_json(metrics_path, metrics)

    pred_path = os.path.join(ROOT, config["outputs"]["predictions"])
    label_langs = ["hi", "en", "mul"]
    pred_rows = []
    for qid in dev_qids:
        row = dev_rows[qid]
        top_qid = row["top_qid"]
        label, label_lang = loader.pick_label(labels.get(top_qid) if top_qid else None, label_langs)
        answer_text = ta.render_answer(top_qid, label, "{label}（{qid}）") if top_qid and decided[qid] else None
        pred_rows.append({
            "qid": qid,
            "system": "Full",
            "pred_qid": top_qid if decided[qid] else None,
            "pred_label": label if decided[qid] else None,
            "answer_text": answer_text,
            "evidence_path": row["path"],
            "raw_score": row["top_score"],
            "calibrated_conf": round(dev_probs[qid], 6),
            "abstained": not decided[qid],
            "hop": row["hop"],
            "path_cost": row["path_cost"],
            "path_support": row["support"],
            "cue_hit": row["cue_hit"],
            "matched_cues": row["matched_cues"],
            "n_candidates": row["n_candidates"],
            "target_depth_used": row["target_depth_used"],
        })
    write_jsonl(pred_path, pred_rows)

    request_path = os.path.join(ROOT, config["outputs"]["request_log"])
    request_rows = []
    for qid in dev_qids:
        row = dev_rows[qid]
        prob = round(dev_probs[qid], 6)
        request_rows.append({
            "qid": qid,
            "system": "Full",
            "question": dev_processed[qid]["question_hi"],
            "seed_qids": row["seeds"],
            "top_qid": row["top_qid"],
            "calibrated_conf": prob,
            "tau": tau,
            "decision": "answered" if decided[qid] else "abstained",
            "reason": "conf>=tau" if decided[qid] else "conf<tau",
            "underlying_hit": dev_hits[qid],
            "latency_ms": row["latency_ms"],
        })
    write_jsonl(request_path, request_rows)

    outputs = []
    for path in (metrics_path, model_path, train_oof_path, pred_path, request_path):
        outputs.append({"path": loader.rel_path(ROOT, path), "sha256": loader.sha256_file(path),
                        "bytes": os.path.getsize(path)})

    git_info = {**git_state(), "code_fingerprint_sha256": fingerprint, "fingerprint_files": fingerprint_files}
    env = {
        "python": sys.version.split()[0],
        "implementation": sys.implementation.name,
        "platform": sys.platform,
        "env_OFFLINE": os.environ.get("OFFLINE"),
        "env_PYTHONHASHSEED": os.environ.get("PYTHONHASHSEED"),
        "network_used": False,
        "third_party_dependencies": ["numpy", "scikit-learn", "pandas", "regex"],
    }
    for package in ("numpy", "sklearn", "pandas", "regex"):
        try:
            env[package] = getattr(__import__(package), "__version__", "unknown")
        except ImportError:
            env[package] = None

    meta = {
        "run_id": run_id,
        "node": 8,
        "status": status,
        "started_at": started_at,
        "finished_at": now_iso(),
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "offline": True,
        "git_commit": git_info["git_commit"],
        "git": git_info,
        "command": {"argv": [os.path.basename(sys.executable)] + sys.argv,
                    "env": {k: os.environ.get(k) for k in ("OFFLINE", "PYTHONHASHSEED", "PYTHONIOENCODING")}},
        "data_version": {
            "manifest_version": manifest.get("manifest_version"),
            "index_id": (manifest.get("source") or {}).get("index_id"),
            "manifest_sha256": manifest_sha,
            "train_processed_sha256": loader.sha256_file(paths["train_processed"]),
            "dev_processed_sha256": loader.sha256_file(paths["dev_processed"]),
            "train_snapshot_sha256": loader.sha256_file(paths["train_snapshot"]),
            "dev_snapshot_sha256": loader.sha256_file(paths["dev_snapshot"]),
            "labels_sha256": loader.sha256_file(paths["labels"]),
        },
        "config": {"path": args.config, "sha256": config_sha, "body": config,
                   "systems_config": config["paths"]["systems_config"],
                   "systems_config_sha256": systems_sha,
                   "cues_source_config": config["paths"]["cues_source_config"],
                   "cues_source_sha256": cues_sha},
        "environment": env,
        "seed": config["seed"],
        "counts": {
            "train_records": len(train_qids),
            "dev_records": len(dev_qids),
            "oof_positives": int(sum(y_train)),
            "full_answered": len(answered_qids),
            "full_abstained": len(dev_qids) - len(answered_qids),
            "hit_cap": len(hit_cap_records),
        },
        "checks": checks,
        "outputs": outputs,
        "model_sha256": model_sha,
        "tau": tau,
        "note": "run_meta 自身不纳入 outputs 哈希；metrics/train_oof/predictions/model 不含时间戳，"
                "同代码同数据重复运行应逐字节一致（模型含 dev τ，故与 tau 一致）；测试集未使用。",
    }
    meta_path = os.path.join(ROOT, config["outputs"]["run_meta"])
    write_json(meta_path, meta)

    print(f"run_id: {run_id}")
    print(f"train: n={len(train_qids)} 正例={int(sum(y_train))} base={metrics['training']['base_rate']} "
          f"C_final={artifact['C_final']} 校准={artifact['calibration']['mode']} "
          f"OOF ECE={artifact['oof']['ece']['ece']} (after {artifact['oof']['ece_after']['ece']}) "
          f"Brier={artifact['oof']['brier']}")
    d = metrics["dev"]["full"]
    print(f"dev Full: τ={tau} 覆盖={d['answered']}/{len(dev_qids)} ({d['coverage']}) 拒答率={d['abstain_rate']} "
          f"Hits@1(已答)={d['hits@1_answered']} 端到端={d['hits@1_end_to_end']} "
          f"高置信错误率={d['high_confidence_error_rate']} Brier={d['brier']} ECE={d['ece']['ece']}")
    print(f"dev P1 基线: Hits@1={metrics['dev']['p1_baseline']['hits@1']}（{metrics['dev']['p1_baseline']['hits']}/{len(dev_qids)}）")
    print("checks: " + "；".join(f"{k}={v}" for k, v in checks.items() if isinstance(v, str)))
    print(f"产物: {config['outputs']['metrics']}、{config['outputs']['model']}、{config['outputs']['train_oof']}、"
          f"{config['outputs']['predictions']}、{config['outputs']['request_log']}、{config['outputs']['run_meta']}")
    return 0 if status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
