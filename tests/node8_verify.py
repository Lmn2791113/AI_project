#!/usr/bin/env python3
"""节点 8 独立复算（只读）：不调用 run_node8 的推理/校准函数，按其配置自行重算四特征、OOF、ECE、τ。

用法：在仓库根目录执行 .venv/bin/python tests/node8_verify.py（只读，不修改 results/）
输出：tests/node8_verify_result.json（控制台同时打印每项 pass/fail）
"""
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "pipeline"))

import numpy as np

import evaluate as ev
import full as F
import loader
import official_metrics
import run_node7
import template_answer as ta

RESULT = {"checks": {}, "numbers": {}, "notes": []}


def check(name, ok, detail):
    RESULT["checks"][name] = {"pass": bool(ok), "detail": detail}
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def sha(path):
    return loader.sha256_file(path)


DATA_OPENS = []
sys.addaudithook(lambda event, args: DATA_OPENS.append(os.fspath(args[0]))
                 if event == "open" and isinstance(args[0], (str, bytes))
                 and os.fspath(args[0]).startswith(ROOT + os.sep + "data") else None)

cfg = loader.read_json(os.path.join(ROOT, "configs", "node8_full.json"))
paths = {k: os.path.join(ROOT, v) for k, v in cfg["paths"].items()}
node7cfg = loader.read_json(paths["systems_config"])
metrics = loader.read_json(paths["results_dir"] + "/node8_dev_metrics.json")
model = loader.read_json(os.path.join(ROOT, cfg["outputs"]["model"]))
train_oof_art = loader.read_json(os.path.join(ROOT, cfg["outputs"]["train_oof"]))
run_meta = loader.read_json(os.path.join(ROOT, cfg["outputs"]["run_meta"]))
manifest = loader.read_json(paths["manifest"])

cue_cfg = loader.read_json(paths["cues_source_config"])["template_answer"]
cues = ta.build_cues(cue_cfg["answer_cues"])
cue_weights = cue_cfg["weights"]

train_processed = loader.index_by_qid(loader.read_jsonl(paths["train_processed"]), "train")
dev_processed = loader.index_by_qid(loader.read_jsonl(paths["dev_processed"]), "dev")
train_snapshot = loader.index_by_qid(loader.read_jsonl(paths["train_snapshot"]), "train_snap")
dev_snapshot = loader.index_by_qid(loader.read_jsonl(paths["dev_snapshot"]), "dev_snap")

check("counts train/dev", len(train_processed) == 772 and len(dev_processed) == 98,
      f"train={len(train_processed)} dev={len(dev_processed)}")

# ---------------------------------------------------------------- 数据指纹
check("manifest sha = metrics = run_meta",
      sha(paths["manifest"]) == metrics["dataset"]["manifest_sha256"] == run_meta["data_version"]["manifest_sha256"],
      sha(paths["manifest"]))
check("train/dev data sha 与 run_meta 一致",
      sha(paths["train_processed"]) == run_meta["data_version"]["train_processed_sha256"]
      and sha(paths["dev_processed"]) == run_meta["data_version"]["dev_processed_sha256"]
      and sha(paths["train_snapshot"]) == run_meta["data_version"]["train_snapshot_sha256"]
      and sha(paths["dev_snapshot"]) == run_meta["data_version"]["dev_snapshot_sha256"]
      and sha(paths["labels"]) == run_meta["data_version"]["labels_sha256"],
      "4 个数据文件 + labels 全部一致")

# ---------------------------------------------------------------- 标签（官方 kg）
def labels_and_rows(split, processed, snapshot):
    qids = sorted(processed)
    rows = {}
    for qid in qids:
        task = loader.build_task_input(processed[qid])
        pred = run_node7.predict(task, snapshot[qid], "P1", node7cfg, cues, cue_weights)
        top = pred["top"]
        min_len = None
        if top is not None:
            cand = pred["graph"].candidates.get(top.qid)
            min_len = min((len(p) for p in cand.paths), default=top.hop) if cand else top.hop
        rows[qid] = {
            "top_qid": top.qid if top else None,
            "top_score": top.score if top else None,
            "second_score": pred["ranked"][1].score if len(pred["ranked"]) > 1 else None,
            "path_cost": top.path_cost if top else None,
            "path": [list(e) for e in (top.path if top else [])],
            "min_path_len": min_len,
            "cue_predicates": sorted(pred["cue_map"]),
        }
    official = official_metrics.run_official(
        paths["official_evaluate"], paths[f"official_{split}"],
        {q: rows[q]["top_qid"] for q in qids}, qids)
    assert official["available"], official.get("error")
    hits = {item["qid"]: int(item["hits1"]) for item in official["per_item"]}
    selfc = {q: int(ev.hit_at_1(rows[q]["top_qid"], processed[q]["answer_qids"],
                                normalize=node7cfg["evaluation"]["normalize"],
                                multi_answer=node7cfg["evaluation"]["multi_answer"])) for q in qids}
    mismatch = [q for q in qids if hits[q] != selfc[q]]
    return qids, rows, hits, official, mismatch


needed = set()
for proc in (train_processed, dev_processed):
    for rec in proc.values():
        needed.update(rec.get("answer_qids") or [])
train_qids, train_rows, train_hits, train_official, train_mis = labels_and_rows(
    "train", train_processed, train_snapshot)
dev_qids, dev_rows, dev_hits, dev_official, dev_mis = labels_and_rows(
    "dev", dev_processed, dev_snapshot)
for q in train_qids:
    if train_rows[q]["top_qid"]:
        needed.add(train_rows[q]["top_qid"])
for q in dev_qids:
    if dev_rows[q]["top_qid"]:
        needed.add(dev_rows[q]["top_qid"])
labels = loader.load_labels_for(paths["labels"], needed)

check("官方 kg 标签与自实现 hit_at_1 一致", not train_mis and not dev_mis,
      f"train mismatch={train_mis[:3]} dev mismatch={dev_mis[:3]}")
check("dev P1 官方 Hits@1=8/98", sum(dev_hits.values()) == 8,
      f"{sum(dev_hits.values())}/98 = {round(sum(dev_hits.values())/98, 6)}")
check("train 官方正例=28", sum(train_hits.values()) == 28, f"{sum(train_hits.values())}/772")

# ---------------------------------------------------------------- test 未读取
data_opens = DATA_OPENS
test_opens = [p for p in data_opens if "test" in p.replace(ROOT, "").lower()]
check("推理过程未打开任何 data/test* 文件", not test_opens, f"命中={test_opens[:3]}")
check("推理过程确实打开了 train/dev 快照（正向对照）",
      any("data/snapshot/train.jsonl" in p for p in data_opens)
      and any("data/snapshot/dev.jsonl" in p for p in data_opens),
      f"data 目录打开 {len(data_opens)} 次")
check("配置未引用 test 划分",
      all("test" not in v for k, v in cfg["paths"].items() if k != "official_evaluate")
      and metrics["dataset"]["test_set_used"] is False,
      "paths 无 test 键；metrics.test_set_used=false")

# ---------------------------------------------------------------- 四特征
def features_for(processed, rows):
    out = {}
    for qid, row in rows.items():
        feats = F.extract_features(row, processed[qid]["question_hi"],
                                   labels.get(row["top_qid"]), cfg["features"])
        out[qid] = feats
    return out


train_feats = features_for(train_processed, train_rows)
dev_feats = features_for(dev_processed, dev_rows)


def ranges(feats):
    return {n: {"n": len(feats), "min": round(min(f[n] for f in feats.values()), 6),
                "max": round(max(f[n] for f in feats.values()), 6),
                "mean": round(float(np.mean([f[n] for f in feats.values()])), 6)}
            for n in F.FEATURE_NAMES}


for split, feats in (("train", train_feats), ("dev", dev_feats)):
    mine = ranges(feats)
    same = all(mine[n] == metrics["features"]["ranges"][split][n] for n in F.FEATURE_NAMES)
    check(f"{split} 四特征范围与 metrics 一致", same, json.dumps(mine, ensure_ascii=False))

pl = sorted({f["path_len_norm"] for f in list(train_feats.values()) + list(dev_feats.values())})
check("path_len_norm 非退化（取值 0.5/1.0 并存）", pl == [0.5, 1.0], str(pl))
check("四特征均落在 [0,1]",
      all(0.0 <= f[n] <= 1.0 for f in list(train_feats.values()) + list(dev_feats.values())
          for n in F.FEATURE_NAMES), "772+98 条")

# ---------------------------------------------------------------- OOF 独立重算
X = np.asarray([F.feature_vector(train_feats[q]) for q in train_qids], dtype=float)
y = np.asarray([train_hits[q] for q in train_qids], dtype=int)
cats = np.asarray([train_processed[q]["category"] for q in train_qids])
seed = int(cfg["seed"])

from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedKFold

outer = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
oof = np.full(len(y), np.nan)
fold_rows = []
for i, (tr, va) in enumerate(outer.split(X, cats)):
    inner = StratifiedKFold(n_splits=3, shuffle=True, random_state=seed + 101 + i)
    gs = GridSearchCV(LogisticRegression(C=1.0, solver="lbfgs", max_iter=2000),
                      {"C": [float(c) for c in cfg["calibration"]["C"]]},
                      scoring="neg_log_loss", cv=inner)
    gs.fit(X[tr], y[tr])
    m = LogisticRegression(C=float(gs.best_params_["C"]), solver="lbfgs", max_iter=2000).fit(X[tr], y[tr])
    oof[va] = m.predict_proba(X[va])[:, 1]
    fold_rows.append({"fold": i, "C": float(gs.best_params_["C"]), "n_valid": int(len(va)),
                      "n_train": int(len(tr)),
                      "categories": {c: int((cats[va] == c).sum()) for c in sorted(set(cats[va]))}})

art_folds = model["folds"]
check("5 折 OOF 覆盖 772 条、折 C/规模/分层与产物一致",
      all(fold_rows[i]["C"] == art_folds[i]["C"] and fold_rows[i]["n_valid"] == art_folds[i]["n_valid"]
          and fold_rows[i]["categories"] == art_folds[i]["categories"] for i in range(5))
      and len(oof) == 772 and not np.isnan(oof).any(),
      json.dumps([{k: r[k] for k in ("fold", "C", "n_valid")} for r in fold_rows]))

max_oof_diff = float(np.max(np.abs(oof - np.asarray(model["oof"]["probs"]))))
check("OOF 概率逐条复现", max_oof_diff < 1e-5, f"max|Δ|={max_oof_diff:.2e}")

counts = {}
for r in fold_rows:
    counts[r["C"]] = counts.get(r["C"], 0) + 1
c_final = min(counts, key=lambda c: (-counts[c], c))
check("C_final = 各折众数（平局取小）", c_final == model["C_final"],
      f"counts={counts} C_final={c_final}")

final = LogisticRegression(C=c_final, solver="lbfgs", max_iter=2000).fit(X, y)
coef_diff = float(np.max(np.abs(final.coef_[0] - np.asarray(model["model"]["coef"]))))
b_diff = abs(float(final.intercept_[0]) - float(model["model"]["intercept"]))
check("全 train 重拟合系数复现", coef_diff < 1e-9 and b_diff < 1e-9,
      f"max|Δcoef|={coef_diff:.2e} |Δintercept|={b_diff:.2e}")

oof_probs = [float(p) for p in oof]
oof_labels = [int(v) for v in y]
ece_oof = F.expected_calibration_error(oof_probs, oof_labels, 5)["ece"]
brier_oof = round(F.brier_score(oof_probs, oof_labels), 6)
check("OOF ECE≈0.0073 且 Brier≈0.0302 复算一致",
      abs(ece_oof - metrics["training"]["oof"]["ece"]["ece"]) < 1e-6
      and abs(brier_oof - metrics["training"]["oof"]["brier"]) < 1e-6,
      f"ECE={ece_oof} Brier={brier_oof}")
check("OOF ECE<0.05 → 校准方式 none（未叠 Platt）",
      ece_oof < 0.05 and model["calibration"]["mode"] == "none", f"mode={model['calibration']['mode']}")

# ---------------------------------------------------------------- dev 概率与 τ
dev_probs = [F.apply_model(model, dev_feats[q]) for q in dev_qids]
dev_labels = [dev_hits[q] for q in dev_qids]
pred_rows = [json.loads(line) for line in open(os.path.join(ROOT, cfg["outputs"]["predictions"]), encoding="utf-8") if line.strip()]
pred_by_qid = {r["qid"]: r for r in pred_rows}
max_dev_diff = max(abs(dev_probs[i] - pred_by_qid[q]["calibrated_conf"]) for i, q in enumerate(dev_qids))
check("dev 校准概率逐条复现", max_dev_diff < 1e-6, f"max|Δ|={max_dev_diff:.2e}")

ece_dev = F.expected_calibration_error(dev_probs, dev_labels, 5)["ece"]
brier_dev = round(F.brier_score(dev_probs, dev_labels), 6)
check("dev ECE≈0.0473、Brier 复算一致",
      abs(ece_dev - metrics["dev"]["full"]["ece"]["ece"]) < 1e-6
      and abs(brier_dev - metrics["dev"]["full"]["brier"]) < 1e-6, f"ECE={ece_dev} Brier={brier_dev}")


def stat(probs, labels_, tau):
    ans = [j for j, p in enumerate(probs) if p >= tau]
    n = len(probs)
    hits = sum(labels_[j] for j in ans)
    return {"tau": round(tau, 6), "coverage": round(len(ans) / n, 6),
            "answered": len(ans), "answered_error": round((len(ans) - hits) / len(ans), 6) if ans else 1.0,
            "answered_precision": round(hits / len(ans), 6) if ans else None}


grid = [round(i / 100, 6) for i in range(101)]
stats = [stat(dev_probs, dev_labels, t) for t in grid]
feasible = [s for s in stats if s["coverage"] >= 0.6]
best = min(feasible, key=lambda s: (s["answered_error"], -s["coverage"], s["tau"]))
check("τ 在 dev 上选得 0.0 且 coverage≥0.6 的可行集仅 {0.0}",
      best["tau"] == 0.0 and best["tau"] == model["tau"]["value"]
      and [s["tau"] for s in feasible] == [0.0] == metrics["threshold"]["feasible_taus"],
      f"selected={best} feasible={[s['tau'] for s in feasible]}")

by_tau = {s["tau"]: s for s in stats}
curve = {round(r["tau"], 6): r for r in metrics["threshold"]["curve"]}
ok_curve = all(abs(curve[t]["coverage"] - by_tau[t]["coverage"]) < 1e-9
               and abs(curve[t]["answered_error"] - by_tau[t]["answered_error"]) < 1e-9
               and curve[t]["answered"] == by_tau[t]["answered"] for t in (0.0, 0.01, 0.05))
check("τ=0/0.01/0.05 曲线点复算一致", ok_curve,
      f"τ=0 cov={by_tau[0.0]['coverage']} err={by_tau[0.0]['answered_error']}; "
      f"τ=0.01 cov={by_tau[0.01]['coverage']} prec={by_tau[0.01]['answered_precision']}; "
      f"τ=0.05 cov={by_tau[0.05]['coverage']} prec={by_tau[0.05]['answered_precision']}")

# 0.001 细网格：τ>0 且覆盖≥0.6 且错误条数严格少于整体错误条数的集合为空（用整数避免舍入误差）
total_errors = len(dev_labels) - sum(dev_labels)
reducing = []
for k in range(1, 1001):
    tau = k / 1000
    ans = [j for j, p in enumerate(dev_probs) if p >= tau]
    if len(ans) / len(dev_labels) >= 0.6:
        errors = len(ans) - sum(dev_labels[j] for j in ans)
        if errors < total_errors:
            reducing.append(tau)
check("0.001 细网格无净收益操作点（operating_point_feasible=false）",
      not reducing and metrics["threshold"]["operating_point_feasible"] is False,
      f"error_reducing={reducing[:5]} total_errors={total_errors}")

# ---------------------------------------------------------------- Full 决策与官方指标
answered = [q for i, q in enumerate(dev_qids) if dev_probs[i] >= 0.0]
full_preds = {q: (dev_rows[q]["top_qid"] if pred_by_qid[q]["abstained"] is False else None) for q in dev_qids}
full_official = official_metrics.run_official(paths["official_evaluate"], paths["official_dev"], full_preds, dev_qids)
full_hits = sum(int(item["hits1"]) for item in full_official["per_item"])
check("Full 覆盖 100%、拒答 0、Hits@1=8/98",
      len(answered) == 98 and sum(1 for r in pred_rows if r["abstained"]) == 0 and full_hits == 8,
      f"answered={len(answered)} abstained={sum(1 for r in pred_rows if r['abstained'])} "
      f"hits={full_hits}/98={round(full_hits/98, 6)}")
check("metrics 记录的 Full 指标与复算一致",
      metrics["dev"]["full"]["hits_answered"] == full_hits == 8
      and metrics["dev"]["full"]["coverage"] == 1.0
      and metrics["dev"]["full"]["abstain_rate"] == 0.0
      and metrics["dev"]["p1_baseline"]["hits"] == sum(dev_hits.values()) == 8,
      "coverage=1.0 abstain_rate=0.0 hits_answered=8 p1=8")

# ---------------------------------------------------------------- 泄漏：删去答案字段后预测不变
leak_diff = []
for qid in dev_qids:
    sanit = {k: v for k, v in dev_processed[qid].items() if k not in ("answer_qids", "answer_labels")}
    task = loader.build_task_input(sanit)
    pred = run_node7.predict(task, dev_snapshot[qid], "P1", node7cfg, cues, cue_weights)
    top = pred["top"]
    if (top.qid if top else None) != dev_rows[qid]["top_qid"] or \
       [list(e) for e in (top.path if top else [])] != dev_rows[qid]["path"]:
        leak_diff.append(qid)
check("dev 删去 answer 字段后 top1/路径不变（无泄漏）", not leak_diff, f"异常={leak_diff[:3]}")

# ---------------------------------------------------------------- 冻结与提交
head = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
tag_target = subprocess.run(["git", "-C", ROOT, "rev-parse", "v0.1^{}"], capture_output=True, text=True).stdout.strip()
tag_type = subprocess.run(["git", "-C", ROOT, "cat-file", "-t", "v0.1"], capture_output=True, text=True).stdout.strip()
tracked = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True).stdout.split()

# 冻结产物以 HEAD 中提交的 run_meta 为准（副本重跑会重写 run_meta 的时间戳/git_commit，属预期）
frozen_meta = json.loads(subprocess.run(
    ["git", "-C", ROOT, "show", "HEAD:results/node8_run_meta.json"],
    capture_output=True, text=True, check=True).stdout)
ancestor = subprocess.run(["git", "-C", ROOT, "merge-base", "--is-ancestor",
                           frozen_meta["git_commit"], "HEAD"]).returncode == 0
check("冻结 run_meta.git_commit=103dd8b 且是 tag 提交祖先",
      frozen_meta["git_commit"].startswith("103dd8b") and ancestor,
      f"{frozen_meta['git_commit']} ancestor={ancestor}")
check("v0.1 tag 提交上的 run_meta.git_commit=103dd8b、run_id 一致",
      run_meta["run_id"] == frozen_meta["run_id"] and run_meta["model_sha256"] == frozen_meta["model_sha256"],
      f"run_id={frozen_meta['run_id']} run_meta.commit={run_meta['git_commit'][:12]} HEAD={head[:12]}")

# 复跑产物与冻结记录逐字节比对：tracked 用 HEAD blob；未跟踪的 predictions 用冻结 run_meta 记录的 sha256
byte_same = {}
for rel in ("results/node8_dev_metrics.json", "results/node8_calibration_model.json",
            "results/node8_train_oof.json"):
    blob = subprocess.run(["git", "-C", ROOT, "show", f"HEAD:{rel}"], capture_output=True).stdout
    byte_same[rel] = hashlib.sha256(blob).hexdigest() == sha(os.path.join(ROOT, rel))
frozen_outputs = {o["path"]: o["sha256"] for o in frozen_meta["outputs"]}
pred_rel = cfg["outputs"]["predictions"]
byte_same[pred_rel] = frozen_outputs[pred_rel] == sha(os.path.join(ROOT, pred_rel))
check("复跑指标/模型/OOF/predictions 与冻结记录逐字节一致",
      all(byte_same.values()), json.dumps(byte_same, ensure_ascii=False))

log_rel = cfg["outputs"]["request_log"]
same_log = frozen_outputs.get(log_rel) == sha(os.path.join(ROOT, log_rel))
RESULT["numbers"]["request_log_identical"] = same_log
check("tag v0.1 为 annotated 且指向 7a6f0d0",
      tag_type == "tag" and tag_target.startswith("7a6f0d0") and head.startswith("7a6f0d0"),
      f"type={tag_type} target={tag_target[:12]} head={head[:12]}")
check("跟踪文件 92 个", len(tracked) == 92, f"{len(tracked)}")

forbidden = [f for f in tracked if f.startswith("data/raw/") or
             (f.startswith("data/snapshot/") and f.endswith(".jsonl")) or
             any(k in f.lower() for k in (".env", "secret", "credential", ".pem", "id_rsa"))]
check("无 raw/snapshot jsonl/密钥入库", not forbidden, f"命中={forbidden[:5]}")

# ---------------------------------------------------------------- 汇总
RESULT["numbers"] = {
    "train": {"n": 772, "positives": int(sum(train_hits.values())),
              "oof_ece": ece_oof, "oof_brier": brier_oof,
              "C_final": c_final, "C_counts": {str(k): v for k, v in counts.items()},
              "calibration_mode": model["calibration"]["mode"]},
    "dev": {"n": 98, "tau": best["tau"], "coverage": best["coverage"],
            "hits": full_hits, "hits@1": round(full_hits / 98, 6),
            "ece": ece_dev, "brier": brier_dev,
            "curve": {str(t): by_tau[t] for t in (0.0, 0.01, 0.05)}},
    "manifest_sha256": sha(paths["manifest"]),
    "run_id": frozen_meta["run_id"],
    "frozen_git_commit": frozen_meta["git_commit"],
    "rerun_git_commit": run_meta["git_commit"],
    "head": head,
}
RESULT["summary"] = {
    "total": len(RESULT["checks"]),
    "passed": sum(1 for v in RESULT["checks"].values() if v["pass"]),
    "failed": [k for k, v in RESULT["checks"].items() if not v["pass"]],
}
with open(os.path.join(ROOT, "tests/node8_verify_result.json"), "w", encoding="utf-8") as f:
    json.dump(RESULT, f, ensure_ascii=False, indent=2)
    f.write("\n")
print(f"\n汇总: {RESULT['summary']['passed']}/{RESULT['summary']['total']} 通过；失败={RESULT['summary']['failed']}")
sys.exit(0 if not RESULT["summary"]["failed"] else 1)
