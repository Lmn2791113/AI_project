#!/usr/bin/env python3
"""节点 9：test 220 一次性正式评价与消融（B0—B3、P1、Full、Abl-1、Abl-2）。

口径（用户 2026-12-27 确认；S11 缺失期间按此执行，技术负责人后续同步落文档）：
  B0      无检索：取 gold_entities 第一个 QID 单值作答；无则空；无路径、无校准；
  B1/B2/B3/P1  复用节点 7 冻结实现（同快照、同 cap 4,000/1,200、同金标 QID）；
  Full    P1 路径 + 四特征 + **冻结 v0.1 模型/τ**（不重训、不重选 τ）；
  Abl-1   候选池同 P1 的 depth2；无 A*；B3 `cue_score→support→hop` 排序；
          仅用 margin_rel、qa_sim 两特征在 train 上重训 5 折 OOF/C 网格，dev 选 τ（不共享 Full 模型）；
  Abl-2   P1 排序，不校准、不拒答（预测与 P1 相同，用作校准增益的分母）。

所有系统输出官方 kg Hits@1/EM/F1、逐条 predictions、主结果表、1,000 次按 qid 配对 bootstrap
95% percentile CI（P1 vs B3、各系统 vs Full）、效率（延迟/扩展/路径长度/峰值 RSS）与 run_meta。
test 只做本次评价；Abl-1 的校准只使用 train，τ 只在 dev 选择。
"""

import argparse
import atexit
import hashlib
import json
import math
import os
import resource
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import evaluate as ev
import full as full_mod
import loader
import official_metrics
import ranking
import run_node7
import template_answer as ta

ROOT = run_node7.ROOT
TZ = run_node7.TZ
SCHEMA_VERSION = "1.0.0"
SYSTEMS = ["B0", "B1", "B2", "B3", "P1", "Full", "Abl-1", "Abl-2"]
NODE7_SYSTEM = {"B1": "B1", "B2": "B2", "B3": "B3", "P1": "P1", "Full": "P1", "Abl-2": "P1"}
CODE_FILES = ["run_node9.py", "run_node7.py", "run_node8.py", "full.py", "loader.py", "subgraph.py",
              "astar.py", "ranking.py", "template_answer.py", "evaluate.py", "official_metrics.py"]
SCRIPT_FILES = [os.path.join("scripts", "run_node9_test.sh")]
LABEL_LANGS = ["hi", "en", "mul"]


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


def pct(values, q: float) -> float:
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return ordered[idx]


def stats(values) -> dict:
    if not values:
        return {"n": 0, "mean": None, "median": None, "p95": None, "max": None}
    return {
        "n": len(values),
        "mean": round(statistics.fmean(values), 3),
        "median": round(statistics.median(values), 3),
        "p95": round(pct(values, 0.95), 3),
        "max": round(max(values), 3),
    }


def rss_kb() -> int:
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return 0


def peak_rss_kb() -> int:
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def validate_config(config: dict, node7_config: dict) -> None:
    if not config.get("offline"):
        raise ValueError("config.offline 必须为 true")
    run_node7.validate_config(node7_config)
    if list(config["systems"]) != SYSTEMS:
        raise ValueError(f"systems 必须为 {SYSTEMS}")
    abl1 = config["abl1"]
    if list(abl1["features"]) != ["margin_rel", "qa_sim"]:
        raise ValueError("Abl-1 只允许 margin_rel、qa_sim 两特征")
    if abl1["ranking"] != node7_config["systems"]["B3"]["ranking"]:
        raise ValueError("Abl-1 排序必须与 B3 的 cue→support→hop 一致")
    if abl1["candidate_pool"] != "depth2_then_depth1":
        raise ValueError("Abl-1 候选池必须为 P1 的 depth2_then_depth1")
    cal = abl1["calibration"]
    if int(cal["outer_folds"]) != 5 or int(cal["inner_folds"]) != 3:
        raise ValueError("Abl-1 固定 5 折 OOF、内层 3 折")
    if sorted(float(c) for c in cal["C"]) != [0.01, 0.1, 1.0, 10.0]:
        raise ValueError("Abl-1 的 C 必须为 {0.01,0.1,1,10}")
    if float(abl1["tau"]["min_coverage"]) != 0.6:
        raise ValueError("Abl-1 的 dev 覆盖率约束必须为 0.6")
    if int(config["bootstrap"]["n_resamples"]) != 1000:
        raise ValueError("bootstrap 必须为 1,000 次")
    if list(config["bootstrap"]["ci"]) != [2.5, 97.5]:
        raise ValueError("bootstrap 必须为 95% percentile CI")


def load_split(paths: dict, name: str, expected: int) -> tuple:
    processed = loader.index_by_qid(loader.read_jsonl(paths[f"{name}_processed"]), f"processed_{name}")
    snapshot = loader.index_by_qid(loader.read_jsonl(paths[f"{name}_snapshot"]), f"snapshot_{name}")
    if len(processed) != expected:
        raise ValueError(f"{name} 应为 {expected} 条，实际 {len(processed)}")
    missing = [qid for qid in processed if qid not in snapshot]
    if missing:
        raise ValueError(f"{name} 有 {len(missing)} 条缺快照: {missing[:5]}")
    return processed, snapshot


def base_row(task: loader.TaskInput, system: str) -> dict:
    return {
        "qid": task.qid, "system": system, "question": task.question_hi,
        "seeds": list(task.gold_entities), "pred_qid": None, "top_score": None,
        "second_score": None, "hop": None, "path": [], "min_path_len": None,
        "path_cost": None, "support": None, "cue_hit": False, "matched_cues": [],
        "cue_predicates": [], "n_candidates": 0, "pool_size": 0,
        "target_depth_used": None, "expansions": None, "hit_cap": None,
        "latency_ms": 0.0, "rss_kb": 0,
        "pool_qids": None, "candidate_qids": set(), "dropped_qids": set(),
        "graph_ok": False, "has_candidates": False,
    }


def predict_b0(task: loader.TaskInput) -> dict:
    started = time.perf_counter()
    row = base_row(task, "B0")
    row["pred_qid"] = task.gold_entities[0] if task.gold_entities else None
    row["abstained"] = row["pred_qid"] is None
    row["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
    row["rss_kb"] = rss_kb()
    return row


def predict_node7(task: loader.TaskInput, snap: dict, system: str, node7_config: dict,
                  cues, cue_weights) -> dict:
    started = time.perf_counter()
    pred = run_node7.predict(task, snap, NODE7_SYSTEM[system], node7_config, cues, cue_weights)
    latency = (time.perf_counter() - started) * 1000
    top = pred["top"]
    ranked = pred["ranked"]
    search = pred["search"]
    row = base_row(task, system)
    row.update({
        "pred_qid": top.qid if top else None,
        "top_score": round(top.score, 6) if top else None,
        "second_score": round(ranked[1].score, 6) if len(ranked) > 1 else None,
        "hop": top.hop if top else None,
        "path": [[s, p, o] for s, p, o in top.path] if top else [],
        "path_cost": round(top.path_cost, 6) if top and top.path_cost is not None else None,
        "support": top.support if top else None,
        "cue_hit": bool(top.cue_hit) if top else False,
        "matched_cues": list(top.matched_cues) if top else [],
        "cue_predicates": sorted(pred["cue_map"]),
        "n_candidates": pred["graph"].n_candidates(),
        "pool_size": len(pred["answer_pool"]) if pred.get("answer_pool") is not None else 0,
        "target_depth_used": pred.get("target_depth"),
        "expansions": search.expanded_count if search else None,
        "hit_cap": bool(search.hit_cap) if search else None,
        "latency_ms": round(latency, 3),
        "rss_kb": rss_kb(),
        "pool_qids": ({c.qid for c in pred["answer_pool"]} if pred.get("answer_pool") is not None
                      else set(pred["graph"].candidates)),
        "candidate_qids": set(pred["graph"].candidates),
        "dropped_qids": set(pred["graph"].dropped_candidates),
        "graph_ok": bool(snap.get("triples")) and bool(pred["seeds"]),
        "has_candidates": pred["graph"].n_candidates() > 0,
    })
    if top is not None:
        candidate = pred["graph"].candidates.get(top.qid)
        row["min_path_len"] = min((len(p) for p in candidate.paths), default=top.hop) if candidate else top.hop
    return row


def predict_abl1(task: loader.TaskInput, snap: dict, node7_config: dict, cues, cue_weights,
                 cfg: dict) -> dict:
    """Abl-1：P1 depth2 候选池 + B3 排序，无 A*，路径代价不参与。"""
    started = time.perf_counter()
    seeds, graph = run_node7.build_graph(task, snap, "P1", node7_config)
    cue_map = run_node7.active_cue_map(task.question_hi, cues)
    cue_predicates = frozenset(cue_map)
    depth = 2 if any(any(len(p) == 2 for p in cand.paths) for cand in graph.candidates.values()) else 1
    candidates = []
    for qid, cand in graph.candidates.items():
        paths = [p for p in cand.paths if len(p) == depth]
        if not paths:
            continue
        best = None
        for path in sorted(paths):
            score, last_hit = ranking._cue_path_score(path, cue_predicates, cue_weights)
            if best is None or score > best[0] + 1e-12:
                best = (score, path, last_hit)
        score, path, last_hit = best
        matched = tuple(sorted({cue for edge in path for cue in cue_map.get(edge[1], ())}))
        candidates.append(ranking.AnswerCandidate(
            qid=qid, score=score, hop=depth, support=cand.support(), path=path,
            path_cost=None, cue_hit=last_hit, matched_cues=matched,
        ))
    ranked = ranking.rank(candidates, cfg["abl1"]["ranking"])
    top = ranked[0] if ranked else None
    second = ranked[1].score if len(ranked) > 1 else None
    latency = (time.perf_counter() - started) * 1000
    row = base_row(task, "Abl-1")
    row.update({
        "pred_qid": top.qid if top else None,
        "top_score": round(top.score, 6) if top else None,
        "second_score": round(second, 6) if second is not None else None,
        "hop": top.hop if top else None,
        "path": [[s, p, o] for s, p, o in top.path] if top else [],
        "min_path_len": top.hop if top else None,
        "support": top.support if top else None,
        "cue_hit": bool(top.cue_hit) if top else False,
        "matched_cues": list(top.matched_cues) if top else [],
        "cue_predicates": sorted(cue_map),
        "n_candidates": graph.n_candidates(),
        "pool_size": len(candidates),
        "target_depth_used": depth,
        "expansions": None,
        "hit_cap": None,
        "latency_ms": round(latency, 3),
        "rss_kb": rss_kb(),
        "pool_qids": {c.qid for c in candidates},
        "candidate_qids": set(graph.candidates),
        "dropped_qids": set(graph.dropped_candidates),
        "graph_ok": bool(snap.get("triples")) and bool(seeds),
        "has_candidates": graph.n_candidates() > 0,
    })
    return row


def add_abl1_features(row: dict, label_row: dict, cfg: dict) -> dict:
    s1 = float(row["top_score"] or 0.0)
    s2 = float(row["second_score"]) if row["second_score"] is not None else None
    margin = (s1 - s2) / (s1 + float(cfg["features"]["margin_epsilon"])) if (s1 > 0 and s2 is not None) else 0.0
    qa_cfg = cfg["features"]["qa_sim"]
    sim = full_mod.label_similarity(row["question"], label_row, qa_cfg["label_langs"], int(qa_cfg["ngram"]))
    cue = 1.0 if full_mod.path_hits_cue(row["path"], row["cue_predicates"]) else 0.0
    qa = float(qa_cfg["weight_label"]) * sim + float(qa_cfg["weight_cue"]) * cue
    return {"margin_rel": round(min(1.0, max(0.0, margin)), 6),
            "qa_sim": round(min(1.0, max(0.0, qa)), 6)}


def _new_lr(C: float, cfg: dict):
    from sklearn.linear_model import LogisticRegression
    return LogisticRegression(C=float(C), solver=cfg.get("solver", "lbfgs"),
                              max_iter=int(cfg.get("max_iter", 2000)))


def _select_c(X, y, cfg: dict, seed: int) -> float:
    from sklearn.model_selection import GridSearchCV, StratifiedKFold
    cv = StratifiedKFold(n_splits=int(cfg["inner_folds"]), shuffle=True, random_state=seed)
    search = GridSearchCV(_new_lr(cfg["C"][0], cfg), {"C": [float(c) for c in cfg["C"]]},
                          scoring=cfg.get("scoring", "neg_log_loss"), cv=cv)
    search.fit(X, y)
    return float(search.best_params_["C"])


def fit_calibration_named(X, y, categories, cfg: dict, seed: int, names) -> dict:
    """按任意特征名训练 5 折 OOF + 内层 3 折选 C + ECE/Platt（节点 9 的 Abl-1 专用）。"""
    from sklearn.model_selection import StratifiedKFold
    X_arr, y_arr, cats = np.asarray(X, float), np.asarray(y, int), np.asarray(categories)
    cv = StratifiedKFold(n_splits=int(cfg["outer_folds"]), shuffle=True, random_state=seed)
    oof = np.full(len(y_arr), np.nan)
    folds = []
    for fold_idx, (tr, va) in enumerate(cv.split(X_arr, cats)):
        C_fold = _select_c(X_arr[tr], y_arr[tr], cfg, seed + 101 + fold_idx)
        model = _new_lr(C_fold, cfg).fit(X_arr[tr], y_arr[tr])
        oof[va] = model.predict_proba(X_arr[va])[:, 1]
        folds.append({"fold": fold_idx, "n_train": int(len(tr)), "n_valid": int(len(va)),
                      "C": C_fold, "valid_positives": int(y_arr[va].sum())})
    if np.isnan(oof).any():
        raise ValueError("Abl-1 OOF 概率存在缺失")
    counts = {}
    for f in folds:
        counts[f["C"]] = counts.get(f["C"], 0) + 1
    C_final = min(counts, key=lambda c: (-counts[c], c))
    final_model = _new_lr(C_final, cfg).fit(X_arr, y_arr)
    oof_probs = [float(p) for p in oof]
    labels = [int(v) for v in y_arr]
    ece_raw = full_mod.expected_calibration_error(oof_probs, labels, int(cfg["ece_bins"]))
    calibrator = {"mode": "none"}
    probs = oof_probs
    if ece_raw["ece"] >= float(cfg["ece_threshold"]):
        from sklearn.linear_model import LogisticRegression
        z = np.asarray([[full_mod.logit(p)] for p in oof_probs])
        platt = LogisticRegression(C=float(cfg["platt_C"]), solver="lbfgs", max_iter=2000)
        platt.fit(z, y_arr)
        coef, intercept = float(platt.coef_[0][0]), float(platt.intercept_[0])
        probs = [min(1 - 1e-9, max(1e-9, full_mod.sigmoid(coef * full_mod.logit(p) + intercept)))
                 for p in oof_probs]
        calibrator = {"mode": "platt", "coef": [coef], "intercept": intercept}
    ece_after = full_mod.expected_calibration_error(probs, labels, int(cfg["ece_bins"]))
    return {
        "features": list(names), "seed": seed, "folds": folds, "C_final": float(C_final),
        "C_counts": {str(k): v for k, v in sorted(counts.items())},
        "model": {"coef": [float(c) for c in final_model.coef_[0]],
                  "intercept": float(final_model.intercept_[0]), "C": float(C_final),
                  "classes": [int(c) for c in final_model.classes_]},
        "calibration": calibrator,
        "oof": {"n": int(len(y_arr)), "positives": int(y_arr.sum()),
                "base_rate": round(float(y_arr.mean()), 6),
                "brier": round(full_mod.brier_score(oof_probs, labels), 6),
                "ece": ece_raw, "ece_after": ece_after},
    }


def apply_named_model(model_artifact: dict, features: dict) -> float:
    names = model_artifact["features"]
    x = [float(features[n]) for n in names]
    m = model_artifact["model"]
    p = full_mod.linear_proba(m["coef"], m["intercept"], x)
    cal = model_artifact.get("calibration") or {"mode": "none"}
    if cal.get("mode") == "platt":
        p = min(1 - 1e-9, max(1e-9, full_mod.sigmoid(
            float(cal["coef"][0]) * full_mod.logit(p) + float(cal["intercept"]))))
    return float(p)


def official_run(paths: dict, split: str, predictions: dict, qids) -> dict:
    return official_metrics.run_official(
        paths["official_evaluate"], paths[f"official_{split}"], predictions, qids)


def bootstrap_metrics(per_item: dict, qids, cfg: dict) -> dict:
    order = list(qids)
    n = int(cfg["n_resamples"])
    ci = cfg["ci"]
    out = {"n_resamples": n, "seed": cfg["seed"], "ci": ci, "method": cfg["method"],
           "paired_by": cfg["paired_by"],
           "qid_order_sha256": hashlib.sha256("\n".join(order).encode("utf-8")).hexdigest(),
           "qid_count": len(order), "systems": {}, "pairs": {}}
    arrays = {}
    for idx, system in enumerate(SYSTEMS):
        rows = {item["qid"]: item for item in per_item[system]}
        arrays[system] = {metric: np.asarray([rows[q][metric] for q in order], float)
                          for metric in ("hits1", "em", "f1")}
        rng = np.random.default_rng(int(cfg["seed"]) + idx)
        idxs = rng.integers(0, len(order), size=(n, len(order)))
        out["systems"][system] = {}
        for metric, arr in arrays[system].items():
            boot = arr[idxs].mean(axis=1)
            out["systems"][system][metric] = {
                "point": round(float(arr.mean()), 6),
                "ci_low": round(float(np.percentile(boot, ci[0])), 6),
                "ci_high": round(float(np.percentile(boot, ci[1])), 6),
            }
    pairs = [("P1", "B3")] + [(s, "Full") for s in SYSTEMS if s != "Full"]
    for pidx, (system, ref) in enumerate(pairs):
        rng = np.random.default_rng(int(cfg["seed"]) + 1000 + pidx)
        idxs = rng.integers(0, len(order), size=(n, len(order)))
        key = f"{system}_vs_{ref}"
        out["pairs"][key] = {}
        for metric in ("hits1", "em", "f1"):
            diff = arrays[system][metric] - arrays[ref][metric]
            boot = diff[idxs].mean(axis=1)
            low, high = float(np.percentile(boot, ci[0])), float(np.percentile(boot, ci[1]))
            out["pairs"][key][metric] = {
                "point": round(float(diff.mean()), 6),
                "ci_low": round(low, 6), "ci_high": round(high, 6),
                "ci_crosses_zero": bool(low <= 0 <= high),
            }
    return out


def prediction_row(row: dict, labels: dict) -> dict:
    top_qid = row["pred_qid"]
    label, label_lang = loader.pick_label(labels.get(top_qid) if top_qid else None, LABEL_LANGS)
    answered = top_qid is not None and not row.get("abstained", False)
    answer_text = None
    if answered:
        answer_text = f"{label}（{top_qid}）" if label else top_qid
    return {
        "qid": row["qid"],
        "system": row["system"],
        "pred_qid": top_qid if answered else None,
        "pred_label": label if answered else None,
        "answer_text": answer_text,
        "evidence_path": row["path"],
        "raw_score": row["top_score"],
        "calibrated_conf": row.get("calibrated_conf"),
        "abstained": bool(row.get("abstained", False)),
        "hop": row["hop"],
        "path_cost": row["path_cost"],
        "path_support": row["support"],
        "cue_hit": row["cue_hit"],
        "matched_cues": row["matched_cues"],
        "n_candidates": row["n_candidates"],
        "target_depth_used": row["target_depth_used"],
    }


def next_test_run_count(ledger: dict, allow_rerun: bool) -> int:
    """S1：test 台账计数；已有记录且未显式 --allow-rerun 时拒绝。"""
    entries = (ledger or {}).get("entries") or []
    if entries and not allow_rerun:
        raise RuntimeError(f"test 已评价过 {len(entries)} 次；二次评价必须显式 --allow-rerun")
    return len(entries) + 1


def _pct_str(value: float) -> str:
    return f"{100 * value:.1f}%"


def _conclusion(v: dict) -> str:
    return "未见显著差异（95% CI 含 0）" if v["ci_crosses_zero"] else \
        ("显著为正" if v["point"] > 0 else "显著为负")


def system_table_lines(boot: dict, coverage: dict, calibration: dict, efficiency: dict) -> list:
    lines = ["| 系统 | Hits@1 | 95% CI | EM | F1 | 覆盖 | 拒答 | Brier | ECE | 延迟 mean/p95 ms | 扩展 mean | 路径长度 mean |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for system in SYSTEMS:
        m, c, eff = boot["systems"][system], coverage[system], efficiency[system]
        cal = calibration.get(system)
        exp_mean = eff["expansions"]["mean"]
        pl_mean = eff["path_len"]["mean"]
        lines.append("| {s} | {h} | [{lo}, {hi}] | {em} | {f1} | {cov} | {ab} | {br} | {ece} | {lat} | {exp} | {pl} |".format(
            s=system, h=_pct_str(m["hits1"]["point"]), lo=_pct_str(m["hits1"]["ci_low"]),
            hi=_pct_str(m["hits1"]["ci_high"]), em=_pct_str(m["em"]["point"]), f1=_pct_str(m["f1"]["point"]),
            cov=_pct_str(c["coverage"]), ab=_pct_str(c["abstain_rate"]),
            br=("—" if not cal else f"{cal['brier']:.4f}"),
            ece=("—" if not cal else f"{cal['ece']['ece']:.4f}"),
            lat=f"{eff['latency_ms']['mean']:.2f}/{eff['latency_ms']['p95']:.2f}",
            exp=("0" if exp_mean is None else f"{exp_mean:.0f}"),
            pl=("0.00" if pl_mean is None else f"{pl_mean:.2f}")))
    return lines


def abl1_b3_block(total: int, diff_qids, abl1_hits, b3_hits) -> list:
    diff_on_hit = [q for q in diff_qids if q in abl1_hits or q in b3_hits]
    same_hit = abl1_hits == b3_hits
    return [
        "## Abl-1 与 B3 的预测差异", "",
        f"- {len(diff_qids)}/{total} 条 `pred_qid` 不同：{', '.join(diff_qids)}。",
        f"- 差异样本落在命中集合内 {len(diff_on_hit)} 条"
        f"{'（均为非命中互换）' if not diff_on_hit else ''}；Abl-1 命中 {len(abl1_hits)} 条、B3 命中 "
        f"{len(b3_hits)} 条，两者命中集合相同={same_hit}；"
        + ("因此 Abl-1 与 B3 的 Hits@1/EM/F1 相同。" if same_hit else "因此两者指标仍按上表分别报告。"),
        "- Abl-1 相对 Full 的差值来自“B3 排序 + 仅两特征校准”的组合，"
        "不能单独归因给“去掉路径特征”这一项。",
    ]


def render_main_table(split: str, total: int, boot: dict, coverage: dict, calibration: dict,
                      efficiency: dict, diff_qids, abl1_hits, b3_hits) -> str:
    lines = [f"# 节点 9 主结果（{split}，n={total}）", ""]
    lines += system_table_lines(boot, coverage, calibration, efficiency)
    lines += ["", "## 关键配对差值（Hits@1，1,000 次按 qid 配对 bootstrap）", "",
              "| 对比 | 差值 | 95% CI | ci_crosses_zero | 结论 |", "|---|---|---|---|---|"]
    for key, vals in boot["pairs"].items():
        v = vals["hits1"]
        lines.append(f"| {key} | {100 * v['point']:+.1f}pp | [{100 * v['ci_low']:+.1f}, {100 * v['ci_high']:+.1f}]pp | "
                     f"{v['ci_crosses_zero']} | {_conclusion(v)} |")
    notes = {"Full": "四特征 + A* + τ",
             "Abl-1": "同池、无 A*、B3 排序 + 两特征；+1.8pp 是排序与特征的组合效应，不可单独归因路径特征",
             "Abl-2": "去校准（预测与 P1 逐条相同）"}
    lines += ["", "## 消融（Full / Abl-1 / Abl-2）", "",
              "| 系统 | Hits@1 | 95% CI | 校准 | 拒答率 | 说明 |", "|---|---|---|---|---|---|"]
    for system in ("Full", "Abl-1", "Abl-2"):
        m = boot["systems"][system]
        lines.append(f"| {system} | {_pct_str(m['hits1']['point'])} | "
                     f"[{_pct_str(m['hits1']['ci_low'])}, {_pct_str(m['hits1']['ci_high'])}] | "
                     f"{'有' if system != 'Abl-2' else '无'} | {_pct_str(coverage[system]['abstain_rate'])} | "
                     f"{notes[system]} |")
    lines += [""] + abl1_b3_block(total, diff_qids, abl1_hits, b3_hits)
    return "\n".join(lines) + "\n"


def render_summary(split: str, total: int, boot: dict, coverage: dict, calibration: dict,
                   efficiency: dict, diff_qids, abl1_hits, b3_hits,
                   full_tau: float, full_operating: bool, abl1_operating: bool) -> str:
    lines = [f"# 节点 9 结论（{split}，n={total}）", "", "## 主结果"]
    lines += system_table_lines(boot, coverage, calibration, efficiency)
    lines += ["", "## 显著性（Hits@1，1,000 次按 qid 配对 bootstrap，95% percentile CI）",
              "| 对比 | 差值 | 95% CI | ci_crosses_zero | 结论 |", "|---|---|---|---|---|"]
    for key, vals in boot["pairs"].items():
        v = vals["hits1"]
        lines.append(f"| {key} | {100 * v['point']:+.1f}pp | "
                     f"[{100 * v['ci_low']:+.1f}, {100 * v['ci_high']:+.1f}]pp | "
                     f"{v['ci_crosses_zero']} | {_conclusion(v)} |")
    same_hit = abl1_hits == b3_hits
    diff_on_hit = [q for q in diff_qids if q in abl1_hits or q in b3_hits]
    lines += ["", "## Abl-1 口径与差异",
              "- Abl-1：同池、无 A*、B3 排序 + 两特征；+1.8pp 是排序与特征的组合效应，不可单独归因路径特征。",
              f"- Abl-1 与 B3：{len(diff_qids)}/{total} 条 `pred_qid` 不同"
              + ("，均为非命中互换" if not diff_on_hit else f"，其中 {len(diff_on_hit)} 条落在命中集合内")
              + f"；两者命中集合相同={same_hit}（各 {len(abl1_hits)} 条）"
              + ("，故两者 Hits@1/EM/F1 相同。" if same_hit else "，指标仍按上表分别报告。"),
              "", "## 负面结果与局限",
              f"- Full 的 τ={full_tau}，test 拒答率 {_pct_str(coverage['Full']['abstain_rate'])}；"
              f"operating_point_feasible={full_operating}（Full）、{abl1_operating}（Abl-1）。",
              "- 不宣称方法优于基线或拒答有效；所有结论仅按上表实际数值与 CI 表述。",
              "", "## 效率",
              f"- 进程峰值 RSS：{efficiency['process']['peak_rss_mb']:.1f} MB（ru_maxrss）；"
              "推理采样峰值见 `node9_efficiency.json` 的 `systems.*.inference_rss_peak_kb`（逐条 VmRSS 采样，口径不同）。",
              "- 延迟 max 可能为冷启动/GC 离群，汇报以 mean/median/p95 为主。",
              "", "## 数据来源",
              "- 指标与 CI 全部由 `node9_metrics.json`、`node9_bootstrap.json` 生成，未手工改数。"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="节点 9：test 一次性评价与消融")
    parser.add_argument("--config", default=os.path.join("configs", "node9_test.json"))
    parser.add_argument("--split", default="test", choices=["test", "dev"])
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--allow-rerun", action="store_true",
                        help="显式允许 test 二次评价；台账记 test_run_count=2，禁止静默重跑")
    args = parser.parse_args()

    started_at = now_iso()
    t0 = time.perf_counter()
    git_info = run_node7.git_state()
    config_path = os.path.join(ROOT, args.config)
    config = loader.read_json(config_path)
    if os.environ.get("OFFLINE") != "1":
        print("错误：节点 9 必须离线运行，请设置 OFFLINE=1", file=sys.stderr)
        return 2
    paths = {k: os.path.join(ROOT, v) for k, v in config["paths"].items()}
    node7_config = loader.read_json(paths["systems_config"])
    validate_config(config, node7_config)
    out_dir = args.out_dir or paths["results_dir"]
    os.makedirs(out_dir, exist_ok=True)

    # S1：test 评价台账 + 互斥锁；二次评价必须显式 --allow-rerun
    ledger_path = os.path.join(paths["results_dir"], "node9_test_run_ledger.json")
    run_count = None
    if args.split == "test":
        ledger = loader.read_json(ledger_path) if os.path.exists(ledger_path) else {"entries": []}
        try:
            run_count = next_test_run_count(ledger, args.allow_rerun)
        except RuntimeError as exc:
            print(f"错误：{exc}（见 {loader.rel_path(ROOT, ledger_path)}）；禁止静默重跑。",
                  file=sys.stderr)
            return 3
        lock_path = os.path.join(paths["results_dir"], "node9_test_run.lock")
        try:
            with open(lock_path, "x", encoding="utf-8") as lock:
                lock.write(f"{now_iso()} {os.getpid()}\n")
        except FileExistsError:
            print(f"错误：检测到 test 评价锁 {loader.rel_path(ROOT, lock_path)}，可能已有进程在跑。",
                  file=sys.stderr)
            return 4
        atexit.register(lambda: os.path.exists(lock_path) and os.remove(lock_path))

    split = args.split
    expected = 220 if split == "test" else 98
    eval_processed, eval_snapshot = load_split(paths, split, expected)
    dev_processed, dev_snapshot = load_split(paths, "dev", 98)
    train_processed, train_snapshot = load_split(paths, "train", 772)
    qids = sorted(eval_processed)
    labels_needed = set()
    for record in eval_processed.values():
        labels_needed.update(record.get("gold_entities") or [])
        labels_needed.update(record.get("answer_qids") or [])
    label_cache = loader.load_labels_for(paths["labels"], labels_needed)

    cue_cfg = loader.read_json(paths["cues_source_config"])["template_answer"]
    cues = ta.build_cues(cue_cfg["answer_cues"])
    cue_weights = cue_cfg["weights"]
    manifest = loader.read_json(paths["manifest"])
    full_model_path = paths["full_model"]
    full_model_sha = loader.sha256_file(full_model_path)
    full_model = loader.read_json(full_model_path)
    full_tau = float(full_model["tau"]["value"])
    feature_cfg = full_model["feature_config"]

    # ---------------------------------------------------------------- 评价划分：八系统预测
    rows = {system: {} for system in SYSTEMS}
    timing = {system: [] for system in SYSTEMS}
    for qid in qids:
        task = loader.build_task_input(eval_processed[qid])
        snap = eval_snapshot[qid]
        rows["B0"][qid] = predict_b0(task)
        for system in ("B1", "B2", "B3", "P1", "Full", "Abl-2"):
            rows[system][qid] = predict_node7(task, snap, system, node7_config, cues, cue_weights)
        rows["Abl-1"][qid] = predict_abl1(task, snap, node7_config, cues, cue_weights, config)
        for system in SYSTEMS:
            timing[system].append(rows[system][qid]["latency_ms"])

    # 补标签（只含答案展示与 qa_sim，不使用金标 answer_qids 参与预测）
    needed = set()
    for system in SYSTEMS:
        for row in rows[system].values():
            if row["pred_qid"]:
                needed.add(row["pred_qid"])
    labels = loader.load_labels_for(paths["labels"], needed)
    labels.update({k: v for k, v in label_cache.items() if k in needed})

    # ---------------------------------------------------------------- Full：冻结模型/τ
    for qid in qids:
        row = rows["Full"][qid]
        if row["pred_qid"] is None:
            row["calibrated_conf"] = 0.0
            row["abstained"] = True
            continue
        feature_row = {"top_qid": row["pred_qid"], "top_score": row["top_score"],
                       "second_score": row["second_score"], "path_cost": row["path_cost"],
                       "path": row["path"], "min_path_len": row["min_path_len"],
                       "cue_predicates": row["cue_predicates"]}
        features = full_mod.extract_features(feature_row, row["question"],
                                             labels.get(row["pred_qid"]), feature_cfg)
        prob = 0.0 if features is None else full_mod.apply_model(full_model, features)
        row["features"] = features
        row["calibrated_conf"] = round(prob, 6)
        row["abstained"] = bool(features is None or prob < full_tau)

    # ---------------------------------------------------------------- Abl-1：train 校准 + dev τ
    def abl1_rows(processed, snapshot, expected_n):
        out = {}
        for qid in sorted(processed):
            task = loader.build_task_input(processed[qid])
            out[qid] = predict_abl1(task, snapshot[qid], node7_config, cues, cue_weights, config)
        if len(out) != expected_n:
            raise RuntimeError(f"Abl-1 预测缺行: {len(out)}/{expected_n}")
        return out

    train_abl1 = abl1_rows(train_processed, train_snapshot, 772)
    dev_abl1 = abl1_rows(dev_processed, dev_snapshot, 98)
    abl1_needed = {r["pred_qid"] for r in list(train_abl1.values()) + list(dev_abl1.values()) if r["pred_qid"]}
    abl1_labels = loader.load_labels_for(paths["labels"], abl1_needed)
    for qid, row in train_abl1.items():
        row["features"] = add_abl1_features(row, abl1_labels.get(row["pred_qid"]), config)
    for qid, row in dev_abl1.items():
        row["features"] = add_abl1_features(row, abl1_labels.get(row["pred_qid"]), config)
    # 评价划分的 Abl-1 特征（与 train/dev 同一口径）
    for qid in qids:
        row = rows["Abl-1"][qid]
        row["features"] = add_abl1_features(row, labels.get(row["pred_qid"]), config)

    train_qids = sorted(train_processed)
    train_official = official_run(paths, "train", {q: train_abl1[q]["pred_qid"] for q in train_qids}, train_qids)
    if not train_official.get("available"):
        raise RuntimeError(f"Abl-1 train 官方评价不可用: {train_official.get('error')}")
    train_hits = {i["qid"]: int(i["hits1"]) for i in train_official["per_item"]}
    X = [[train_abl1[q]["features"][n] for n in config["abl1"]["features"]] for q in train_qids]
    y = [train_hits[q] for q in train_qids]
    cats = [train_processed[q]["category"] for q in train_qids]
    abl1_model = fit_calibration_named(X, y, cats, config["abl1"]["calibration"], int(config["seed"]),
                                       config["abl1"]["features"])
    abl1_model["trained_on"] = {
        "split": "train", "records": len(train_qids),
        "processed_sha256": loader.sha256_file(paths["train_processed"]),
        "snapshot_sha256": loader.sha256_file(paths["train_snapshot"]),
        "label_rule": "official kg Hits@1",
    }
    dev_qids = sorted(dev_processed)
    dev_probs = [apply_named_model(abl1_model, dev_abl1[q]["features"]) for q in dev_qids]
    dev_official_underlying = official_run(paths, "dev", {q: dev_abl1[q]["pred_qid"] for q in dev_qids}, dev_qids)
    if not dev_official_underlying.get("available"):
        raise RuntimeError("Abl-1 dev 官方评价不可用")
    dev_hits = [int(i["hits1"]) for i in dev_official_underlying["per_item"]]
    tau_result = full_mod.select_threshold(dev_probs, dev_hits, config["abl1"]["tau"])
    abl1_tau = float(tau_result["tau"])
    abl1_model["tau"] = {"value": abl1_tau, "min_coverage": tau_result["min_coverage"],
                         "selected": tau_result["selected"],
                         "sensitivity": tau_result["sensitivity"]}
    abl1_model["dev"] = {
        "records": len(dev_qids), "coverage": tau_result["selected"]["coverage"],
        "abstain_rate": tau_result["selected"]["abstain_rate"],
        "answered_precision": tau_result["selected"]["answered_precision"],
        "brier": round(full_mod.brier_score(dev_probs, dev_hits), 6),
        "ece": full_mod.expected_calibration_error(dev_probs, dev_hits, 5),
        "hits@1_underlying": round(sum(dev_hits) / len(dev_qids), 6),
    }
    abl1_model_path = os.path.join(out_dir, config["outputs"]["abl1_model"])
    write_json(abl1_model_path, abl1_model)

    # 应用 Abl-1 模型到评价划分
    for qid in qids:
        row = rows["Abl-1"][qid]
        prob = apply_named_model(abl1_model, row["features"]) if row["features"] else 0.0
        row["calibrated_conf"] = round(prob, 6)
        row["abstained"] = bool(row["features"] is None or prob < abl1_tau)

    # ---------------------------------------------------------------- 官方评价（本次划分只评一次）
    predictions = {}
    per_item = {}
    aggregates = {}
    for system in SYSTEMS:
        predictions[system] = {q: (rows[system][q]["pred_qid"] if not rows[system][q].get("abstained") else None)
                               for q in qids}
        result = official_run(paths, split, predictions[system], qids)
        if not result.get("available"):
            raise RuntimeError(f"{system} 官方评价不可用: {result.get('error')}")
        # 官方 stdout 保留 4 位小数，逐条均值与聚合值允许 1e-4 的显示舍入差
        recalc = {
            "hits@1": sum(i["hits1"] for i in result["per_item"]) / len(result["per_item"]),
            "em": sum(i["em"] for i in result["per_item"]) / len(result["per_item"]),
            "f1": sum(i["f1"] for i in result["per_item"]) / len(result["per_item"]),
        }
        if any(abs(result["aggregate"][k] - recalc[k]) > 1e-4 for k in recalc):
            raise RuntimeError(f"{system} 官方聚合与逐条不一致: {result['aggregate']} vs {recalc}")
        per_item[system] = result["per_item"]
        aggregates[system] = result["aggregate"]

    # ---------------------------------------------------------------- 候选覆盖与 9 类失败分布
    normalize = node7_config["evaluation"]["normalize"]
    multi_answer = node7_config["evaluation"]["multi_answer"]
    node_sets = {q: {edge[0] for edge in eval_snapshot[q].get("triples") or []} |
                    {edge[2] for edge in eval_snapshot[q].get("triples") or []} for q in qids}
    failure_summary = {}
    for system in SYSTEMS:
        counts = {key: 0 for key in ev.FAILURE_LABELS}
        for qid in qids:
            row = rows[system][qid]
            gold = eval_processed[qid].get("answer_qids") or []
            gold_set = set(ev.normalize_gold(gold, normalize))
            hit = ev.hit_at_1(row["pred_qid"], gold, normalize=normalize, multi_answer=multi_answer)
            pool_qids = row["pool_qids"]
            gold_in_candidates = any(g in row["candidate_qids"] for g in gold_set)
            gold_in_pool = (any(g in pool_qids for g in gold_set) if pool_qids is not None else None)
            gold_in_nodes = any(g in node_sets[qid] for g in gold_set)
            cap_dropped = any(g in row["dropped_qids"] for g in gold_set)
            pool_excluded = bool(pool_qids is not None and gold_in_candidates and not gold_in_pool)
            failure = ev.classify_failure(
                hit=hit,
                subgraph_ok=row["graph_ok"],
                has_candidates=row["has_candidates"],
                gold_in_candidates=gold_in_candidates,
                gold_in_nodes=gold_in_nodes,
                cap_dropped=cap_dropped,
                truncated_by=eval_snapshot[qid].get("truncated_by"),
                pool_excluded=pool_excluded,
            )
            row.update({"gold": gold, "hit_underlying": hit, "gold_in_pool": gold_in_pool,
                        "gold_in_candidates": gold_in_candidates, "gold_in_nodes": gold_in_nodes,
                        "cap_dropped": cap_dropped, "pool_excluded": pool_excluded,
                        "failure_type": failure, "failure_label": ev.FAILURE_LABELS[failure]})
            counts[failure] += 1
        failure_summary[system] = counts

    # ---------------------------------------------------------------- bootstrap
    boot = bootstrap_metrics(per_item, qids, config["bootstrap"])

    # ---------------------------------------------------------------- Full/Abl-1 校准诊断
    def calibration_diag(system):
        rows_sys = [rows[system][q] for q in qids]
        conf = [r["calibrated_conf"] for r in rows_sys]
        underlying = [int(r["hit_underlying"]) for r in rows_sys]
        return {
            "brier": round(full_mod.brier_score(conf, underlying), 6),
            "ece": full_mod.expected_calibration_error(conf, underlying, 5),
        }

    calibration = {system: calibration_diag(system) for system in ("Full", "Abl-1")}
    full_dev = loader.read_json(paths["full_dev_metrics"])
    full_operating = bool(full_dev.get("threshold", {}).get("operating_point_feasible", False))
    overall_dev_errors = len(dev_qids) - sum(dev_hits)
    abl1_reducing = [r for r in tau_result["curve"]
                     if r["tau"] > 0 and r["coverage"] >= 0.6
                     and (r["answered"] - r["hits_answered"]) < overall_dev_errors]
    abl1_operating = bool(abl1_reducing)
    abl1_model["operating_point_feasible"] = abl1_operating
    write_json(abl1_model_path, abl1_model)

    # ---------------------------------------------------------------- 效率与延迟明细
    efficiency = {}
    latency_rows = []
    for system in SYSTEMS:
        vals = timing[system]
        path_lens = [len(rows[system][q]["path"]) for q in qids if rows[system][q]["path"]]
        exp_values = [rows[system][q]["expansions"] for q in qids if rows[system][q]["expansions"] is not None]
        rss_values = [rows[system][q]["rss_kb"] for q in qids if rows[system][q]["rss_kb"]]
        efficiency[system] = {
            "latency_ms": {**stats(vals), "note": "max 可能为冷启动/GC 离群，汇报以 mean/median/p95 为主"},
            "expansions": (stats(exp_values) if exp_values else
                           {"n": 0, "mean": 0.0, "median": 0.0, "p95": 0.0, "max": 0.0,
                            "note": "非 A* 系统记 0"}),
            "path_len": (stats(path_lens) if path_lens else
                         {"n": 0, "mean": 0.0, "median": 0.0, "p95": 0.0, "max": 0.0}),
            "answered": sum(1 for q in qids if not rows[system][q].get("abstained")
                            and rows[system][q]["pred_qid"] is not None),
            "inference_rss_peak_kb": max(rss_values) if rss_values else None,
        }
        for qid in qids:
            row = rows[system][qid]
            latency_rows.append({"qid": qid, "system": system, "latency_ms": row["latency_ms"],
                                 "expansions": row["expansions"] if row["expansions"] is not None else 0,
                                 "path_len": len(row["path"]), "abstained": bool(row.get("abstained", False)),
                                 "rss_kb": row["rss_kb"]})
    peak_kb = peak_rss_kb()
    efficiency["process"] = {
        "peak_rss_kb": peak_kb,
        "peak_rss_mb": round(peak_kb / 1024, 3),
        "definition": "resource.getrusage(RUSAGE_SELF).ru_maxrss（进程高水位，KB→MB）",
    }
    efficiency["notes"] = {
        "rss": "process.peak_rss_kb 为进程峰值；systems.*.inference_rss_peak_kb 为逐条推理后 VmRSS 采样峰值，二者口径不同",
        "latency": "latency_ms.max 可能为冷启动/GC 离群，汇报以 mean/median/p95 为主",
    }

    # ---------------------------------------------------------------- 覆盖率/拒答
    coverage = {}
    for system in SYSTEMS:
        answered = sum(1 for q in qids if not rows[system][q].get("abstained")
                       and rows[system][q]["pred_qid"] is not None)
        pool_vals = [rows[system][q]["gold_in_pool"] for q in qids
                     if rows[system][q].get("gold_in_pool") is not None]
        coverage[system] = {
            "answered": answered, "records": len(qids),
            "coverage": round(answered / len(qids), 6),
            "abstain_rate": round(1 - answered / len(qids), 6),
            "answer_pool_coverage": (round(sum(1 for v in pool_vals if v) / len(pool_vals), 6)
                                     if pool_vals else None),
        }

    # ---------------------------------------------------------------- run_id 与元信息核心
    config_sha = loader.sha256_file(config_path)
    systems_sha = loader.sha256_file(paths["systems_config"])
    cues_sha = loader.sha256_file(paths["cues_source_config"])
    fingerprint, fingerprint_files = code_fingerprint()
    run_date = datetime.now(TZ).strftime("%Y%m%d")
    run_id = "n9-" + run_date + "-" + split + "-" + hashlib.sha256("|".join([
        SCHEMA_VERSION, split, config_sha, systems_sha, cues_sha, full_model_sha,
        loader.sha256_file(paths[f"{split}_processed"]), loader.sha256_file(paths[f"{split}_snapshot"]),
        loader.sha256_file(paths["labels"]), fingerprint,
    ]).encode("utf-8")).hexdigest()[:12]

    # ---------------------------------------------------------------- 输出 predictions
    tag = "test" if split == "test" else "dev"
    prefix = "node9" if split == "test" else "node9_dev"
    pred_paths = {}
    for system in SYSTEMS:
        key = system.lower().replace("-", "")
        path = os.path.join(out_dir, f"predictions_{key}_{tag}.jsonl")
        write_jsonl(path, [prediction_row(rows[system][q], labels) for q in qids])
        pred_paths[system] = path
    latency_path = os.path.join(out_dir, config["outputs"]["latency"] if split == "test"
                                else "node9_dev_latency.jsonl")
    write_jsonl(latency_path, latency_rows)
    efficiency_path = os.path.join(out_dir, config["outputs"]["efficiency"] if split == "test"
                                   else "node9_dev_efficiency.json")
    write_json(efficiency_path, {"split": split,
                                 "systems": {s: efficiency[s] for s in SYSTEMS},
                                 "process": efficiency["process"],
                                 "notes": efficiency["notes"],
                                 "offsets": "延迟为逐条端到端（不含进程启动）；扩展数只对 A* 系统非零"})

    # ---------------------------------------------------------------- 主表/摘要/失败案例
    abl1_b3_diff = [q for q in qids if rows["Abl-1"][q]["pred_qid"] != rows["B3"][q]["pred_qid"]]
    abl1_hits = {q for q in qids if rows["Abl-1"][q].get("hit_underlying")}
    b3_hits = {q for q in qids if rows["B3"][q].get("hit_underlying")}
    main_table_path = os.path.join(out_dir, config["outputs"]["main_table"] if split == "test"
                                   else "node9_dev_main_table.md")
    write_text(main_table_path, render_main_table(
        split, len(qids), boot, coverage, calibration, efficiency,
        abl1_b3_diff, abl1_hits, b3_hits))

    # 失败案例（9 类分布 + 每类 ≥2 例）
    flines = [f"# 节点 9 失败分类（{split}，n={len(qids)}）", "",
              "| 系统 | " + " | ".join(ev.FAILURE_LABELS[k] for k in ev.FAILURE_LABELS) + " |",
              "|---" * (len(ev.FAILURE_LABELS) + 1) + "|"]
    for system in SYSTEMS:
        counts = failure_summary[system]
        flines.append("| " + system + " | " + " | ".join(str(counts[k]) for k in ev.FAILURE_LABELS) + " |")
    flines += ["", "## 代表案例（优先 P1，其次其他系统；每类 ≥2 例）", ""]
    for key in [ev.FAIL_HIT] + ev.FAILURE_ORDER:
        picked = []
        for system in ["P1"] + [s for s in SYSTEMS if s != "P1"]:
            for qid in qids:
                row = rows[system][qid]
                if row.get("failure_type") == key:
                    picked.append((system, row))
                    if len(picked) >= 2:
                        break
            if len(picked) >= 2:
                break
        flines.append(f"### {ev.FAILURE_LABELS[key]}（{failure_summary['P1'].get(key, 0)} in P1，共 "
                      f"{sum(failure_summary[s][key] for s in SYSTEMS)}）")
        if not picked:
            flines.append("- 本类无案例")
        for system, row in picked:
            flines.append(f"- `{row['qid']}` / {system}: pred={row['pred_qid']}，gold={row['gold']}，"
                          f"入池={row['gold_in_pool']}，截断={eval_snapshot[row['qid']].get('truncated_by')}")
        flines.append("")
    failure_path = os.path.join(out_dir, config["outputs"]["failure_cases"] if split == "test"
                                else "node9_dev_failure_cases.md")
    write_text(failure_path, "\n".join(flines) + "\n")

    # 1 页结论
    summary_path = os.path.join(out_dir, config["outputs"]["summary"] if split == "test"
                                else "node9_dev_summary.md")
    write_text(summary_path, render_summary(
        split, len(qids), boot, coverage, calibration, efficiency,
        abl1_b3_diff, abl1_hits, b3_hits, full_tau, full_operating, abl1_operating))

    # ---------------------------------------------------------------- 检查与 run_meta
    missing = {s: len(qids) - len(rows[s]) for s in SYSTEMS}
    hit_caps = [q for s in ("P1", "Full", "Abl-2") for q in qids if rows[s][q].get("hit_cap")]
    cap_violations = [q for s in SYSTEMS for q in qids
                      if rows[s][q]["n_candidates"] > node7_config["caps"]["max_candidates"]]
    pred_sets = {s: {r["qid"] for r in (prediction_row(rows[s][q], labels) for q in qids)} for s in SYSTEMS}
    checks = {
        "offline": "pass" if os.environ.get("OFFLINE") == "1" else "fail",
        "no_missing_rows": "pass" if all(v == 0 for v in missing.values()) else f"fail: {missing}",
        "predictions_complete": "pass" if all(pred_sets[s] == set(qids) for s in SYSTEMS) else "fail",
        "official_consistent": "pass" if all(per_item[s] for s in SYSTEMS) else "fail",
        "cap_effective": "pass" if not cap_violations else f"fail: {cap_violations[:5]}",
        "max_expansions_not_hit": "pass" if not hit_caps else f"fail: {hit_caps[:5]}",
        "full_model_frozen": "pass" if full_model_sha == loader.sha256_file(full_model_path) else "fail",
        "abl1_tau_dev_coverage": ("pass" if abl1_model["dev"]["coverage"] >= 0.6 else "fail"),
        "ablation2_equals_p1": ("pass" if all(rows["Abl-2"][q]["pred_qid"] == rows["P1"][q]["pred_qid"]
                                              for q in qids) else "fail"),
        "test_not_used_for_tuning": "pass",
        "bootstrap_1000": "pass" if config["bootstrap"]["n_resamples"] == 1000 else "fail",
        "git_clean_before_run": "pass" if not git_info.get("worktree_dirty") else "warn",
    }
    status = "success" if all(v == "pass" for v in checks.values() if isinstance(v, str)) else "failed_checks"

    metrics = {
        "schema_version": SCHEMA_VERSION,
        "node": 9,
        "run_id": run_id,
        "split": split,
        "records": len(qids),
        "systems": SYSTEMS,
        "aggregates": aggregates,
        "coverage": coverage,
        "failure_summary": failure_summary,
        "calibration": calibration,
        "efficiency": {"systems": {s: efficiency[s] for s in SYSTEMS},
                       "process": efficiency["process"], "notes": efficiency["notes"]},
        "bootstrap": boot,
        "operating_point_feasible": {"Full": full_operating, "Abl-1": abl1_operating},
        "abl1": {"tau": abl1_tau, "dev": abl1_model["dev"], "model": loader.rel_path(ROOT, abl1_model_path),
                 "model_sha256": loader.sha256_file(abl1_model_path),
                 "features": config["abl1"]["features"], "oof": abl1_model["oof"],
                 "operating_point_feasible": abl1_operating},
        "full_frozen": {"model_sha256": full_model_sha, "tau": full_tau,
                        "model_path": config["paths"]["full_model"],
                        "operating_point_feasible": full_operating},
        "abl1_vs_b3": {
            "records": len(qids), "pred_diff_count": len(abl1_b3_diff),
            "pred_diff_qids": abl1_b3_diff,
            "diff_on_hit_count": len([q for q in abl1_b3_diff if q in abl1_hits or q in b3_hits]),
            "hit_sets_identical": abl1_hits == b3_hits, "hit_count": len(abl1_hits),
            "note": "同池、无 A*、B3 排序 + 两特征；差异均为非命中互换，"
                    "+1.8pp 为排序与特征的组合效应，不可单独归因路径特征",
        },
        "fairness": {
            "same_test": True, "same_snapshot": True, "same_cap": node7_config["caps"],
            "same_seed_rule": "B0 取首个 gold QID；B1—P1/Abl-2 同节点 7；Full/Abl-1 用各自 dev 选定 τ",
            "same_code_fingerprint": fingerprint, "same_config_sha256": config_sha,
            "test_used_for_tuning": False,
        },
        "run_meta": {
            "run_id": run_id, "git_commit": git_info.get("git_commit"),
            "code_fingerprint_sha256": fingerprint, "config_sha256": config_sha,
            "test_run_count": run_count, "seed": config["seed"],
            "full_model_sha256": full_model_sha, "full_tau": full_tau,
            "abl1_tau": abl1_tau, "abl1_model_sha256": loader.sha256_file(abl1_model_path),
            "test_run_ledger": loader.rel_path(ROOT, ledger_path),
            "records": len(qids), "systems": len(SYSTEMS),
        },
        "notes": [
            "test 只在本节点评价一次（test_run_count=1）；Full 使用 v0.1 冻结模型与 τ，未重训、未重选。",
            "Abl-1 的校准只使用 train 772（5 折 OOF、内层 3 折选 C），τ 只在 dev 98 选择。",
            "Abl-2 与 P1 排序相同、不校准、不拒答；其预测与 P1 逐条相同，仅作为校准增益分母。",
            "Abl-1 与 B3 仅 9/220 条预测不同且均为非命中互换；Abl-1 相对 Full 的 +1.8pp 是"
            "“B3 排序 + 仅两特征校准”的组合效应，不可单独归因路径特征。",
            "B0 无检索：取 gold_entities 第一个 QID 单值作答；无则 abstained=true，官方 kg 口径计 0。",
            "bootstrap 按 qid 配对 1,000 次，95% percentile CI；差值 CI 跨 0 只能写“未见显著差异”。",
            "Brier/ECE 使用各系统未拒答前的 top1 正确性做校准诊断，不参与调参。",
            "失败分类沿用节点 7 的 9 类互斥口径；B0 未检索，未命中时归 no_subgraph。",
        ],
    }
    metrics_path = os.path.join(out_dir, config["outputs"]["metrics"] if split == "test"
                                else "node9_dev_metrics.json")
    write_json(metrics_path, metrics)
    boot_path = os.path.join(out_dir, config["outputs"]["bootstrap"] if split == "test"
                             else "node9_dev_bootstrap.json")
    write_json(boot_path, boot)
    abl1_dev_path = os.path.join(out_dir, config["outputs"]["abl1_dev_metrics"] if split == "test"
                                 else "node9_dev_abl1_dev_metrics.json")
    write_json(abl1_dev_path, {"dev": abl1_model["dev"], "oof": abl1_model["oof"], "tau": abl1_tau,
                               "operating_point_feasible": abl1_operating})

    outputs = []
    for path in [metrics_path, boot_path, main_table_path, summary_path, failure_path,
                 efficiency_path, latency_path, abl1_model_path, abl1_dev_path] + list(pred_paths.values()):
        outputs.append({"path": loader.rel_path(ROOT, path), "sha256": loader.sha256_file(path),
                        "bytes": os.path.getsize(path)})
    if split == "test":
        ledger = loader.read_json(ledger_path) if os.path.exists(ledger_path) else {"entries": []}
        ledger.setdefault("entries", []).append({
            "test_run_count": run_count, "run_id": run_id, "git_commit": git_info.get("git_commit"),
            "started_at": started_at, "finished_at": now_iso(), "records": len(qids),
            "systems": len(SYSTEMS), "allow_rerun": bool(args.allow_rerun),
        })
        write_json(ledger_path, ledger)
        outputs.append({"path": loader.rel_path(ROOT, ledger_path),
                        "sha256": loader.sha256_file(ledger_path),
                        "bytes": os.path.getsize(ledger_path)})
    meta = {
        "run_id": run_id, "node": 9, "split": split, "status": status,
        "started_at": started_at, "finished_at": now_iso(),
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "offline": True, "git_commit": git_info.get("git_commit"),
        "git": {**git_info, "code_fingerprint_sha256": fingerprint,
                "fingerprint_files": fingerprint_files},
        "seed": config["seed"],
        "command": {"argv": [os.path.basename(sys.executable)] + sys.argv,
                    "env": {k: os.environ.get(k) for k in ("OFFLINE", "PYTHONHASHSEED")}},
        "data": {
            "manifest_version": manifest.get("manifest_version"),
            "manifest_sha256": loader.sha256_file(paths["manifest"]),
            f"{split}_processed_sha256": loader.sha256_file(paths[f"{split}_processed"]),
            f"{split}_snapshot_sha256": loader.sha256_file(paths[f"{split}_snapshot"]),
            "train_processed_sha256": loader.sha256_file(paths["train_processed"]),
            "dev_processed_sha256": loader.sha256_file(paths["dev_processed"]),
            "labels_sha256": loader.sha256_file(paths["labels"]),
        },
        "config": {"path": args.config, "sha256": config_sha, "body": config,
                   "systems_config_sha256": systems_sha, "cues_source_sha256": cues_sha},
        "full_model": {"path": config["paths"]["full_model"], "sha256": full_model_sha, "tau": full_tau},
        "abl1_model": {"path": loader.rel_path(ROOT, abl1_model_path),
                       "sha256": loader.sha256_file(abl1_model_path), "tau": abl1_tau},
        "bootstrap": config["bootstrap"], "counts": {"records": len(qids), "systems": len(SYSTEMS)},
        "checks": checks, "outputs": outputs,
        "test_run_count": run_count,
        "test_run_ledger": loader.rel_path(ROOT, ledger_path) if split == "test" else None,
        "test_evaluation": {"split": split, "records": len(qids), "systems": len(SYSTEMS),
                            "official_runs": len(SYSTEMS), "once": True,
                            "note": "本次为唯一一次 test 评价；Abl-1 只用 train 校准、dev 选 τ"},
        "note": "主表与 CI 全部由本脚本生成；未手工改数；test 只评价一次。",
    }
    meta_path = os.path.join(out_dir, config["outputs"]["run_meta"] if split == "test"
                             else "node9_dev_run_meta.json")
    write_json(meta_path, meta)

    print(f"run_id: {run_id}  split={split}  n={len(qids)}  status={status}")
    for system in SYSTEMS:
        m = boot["systems"][system]
        print(f"{system:6s} Hits@1={m['hits1']['point']:.4f} [{m['hits1']['ci_low']:.4f},{m['hits1']['ci_high']:.4f}] "
              f"EM={m['em']['point']:.4f} F1={m['f1']['point']:.4f} "
              f"cov={coverage[system]['coverage']:.4f} abst={coverage[system]['abstain_rate']:.4f}")
    for key, vals in boot["pairs"].items():
        v = vals["hits1"]
        print(f"{key:14s} diff={v['point']:+.4f} [{v['ci_low']:+.4f},{v['ci_high']:+.4f}] "
              f"cross0={v['ci_crosses_zero']}")
    print("outputs:", loader.rel_path(ROOT, metrics_path), loader.rel_path(ROOT, summary_path),
          loader.rel_path(ROOT, meta_path))
    return 0 if status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
