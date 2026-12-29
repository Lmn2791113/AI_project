#!/usr/bin/env python3
"""Full：四特征、OOF 校准与拒答阈值（plan_spec v1.1.8 S10.3 / S10.4）。

四特征固定 4 维，不得扩维（S10.3）：
  f1 `path_cost_norm` = path_cost / (2·(w_len+w_rel))            ∈ [0,1]
  f2 `path_len_norm`  = min_path_len(candidate) / 2              ∈ {0.5,1.0}
     候选在 cap 后子图中的**最短**证据路径长度：存在 1 跳替代路径时为 0.5，否则为 1.0
     （v1.1.9 修订：原 `len(top.path)/2` 在 depth=2 池内恒为 1.0，导致该维退化）
  f3 `margin_rel`     = (s1-s2)/(s1+ε)，s1/s2 = 候选 Top1/Top2 分数 ∈ [0,1]
  f4 `qa_sim`         = 问题与答案标签的相似度；无向量模型时按 S10.3 的
                        「字符 n-gram Jaccard + 线索命中」替代实现（权重写入 config）

校准（S10.4）：
  - 按 `category` 分层 5 折 OOF；每折 L2 逻辑回归 `C∈{0.01,0.1,1,10}` 内层 3 折选参；
  - OOF 上算 5 箱 ECE；`ECE<0.05` 直接用 LR 概率，否则在 OOF 上叠 Platt 校准；
  - dev 在覆盖率 ≥0.6 约束下选使"已答错误率"最低的 τ，并输出 τ±0.05 敏感性。

本模块只处理候选排序结果与答案标签，不读取金标 `answer_qids`；金标只在 run_node8 中用于打标签。
"""

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

FEATURE_NAMES = ["path_cost_norm", "path_len_norm", "margin_rel", "qa_sim"]
EPS = 1e-12


# ---------------------------------------------------------------- 文本相似度

def normalize_text(text: str) -> str:
    """去空白并转小写；保留天城文组合符号（不使用 isalnum，避免丢掉元音符）。"""
    return "".join(str(text or "").lower().split())


def char_ngrams(text: str, n: int) -> set:
    text = normalize_text(text)
    if len(text) < n:
        return {text} if text else set()
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def char_jaccard(a: str, b: str, n: int = 3) -> float:
    ga, gb = char_ngrams(a, n), char_ngrams(b, n)
    if not ga or not gb:
        return 0.0
    inter = len(ga & gb)
    union = len(ga | gb)
    return inter / union if union else 0.0


def label_similarity(question: str, label_row: Optional[dict], langs: Sequence[str], n: int = 3) -> float:
    """问题与答案各语言标签的最大字符 n-gram Jaccard。"""
    if not label_row:
        return 0.0
    best = 0.0
    for lang in langs:
        value = label_row.get(lang)
        if isinstance(value, str) and value.strip():
            best = max(best, char_jaccard(question, value, n))
    return best


def path_hits_cue(path: Sequence[Sequence[str]], cue_predicates: Sequence[str]) -> bool:
    cues = set(cue_predicates)
    return any(edge[1] in cues for edge in path)


# ---------------------------------------------------------------- 四特征

def extract_features(
    row: dict,
    question: str,
    label_row: Optional[dict],
    feature_cfg: dict,
) -> Optional[dict]:
    """由 P1 紧凑结果行提取四特征；无 top1 时返回 None（Full 直接拒答）。"""
    if not row or not row.get("top_qid"):
        return None
    w_len = float(feature_cfg["w_len"])
    w_rel = float(feature_cfg["w_rel"])
    denom = 2.0 * (w_len + w_rel)
    cost = row.get("path_cost")
    path = row.get("path") or []
    min_len = row.get("min_path_len")
    if min_len is None:
        min_len = len(path)
    s1 = float(row.get("top_score") or 0.0)
    s2 = float(row["second_score"]) if row.get("second_score") is not None else None
    eps = float(feature_cfg.get("margin_epsilon", 1e-9))

    qa_cfg = feature_cfg["qa_sim"]
    sim = label_similarity(
        question,
        label_row,
        qa_cfg["label_langs"],
        int(qa_cfg["ngram"]),
    )
    cue = 1.0 if path_hits_cue(path, row.get("cue_predicates") or []) else 0.0
    qa_sim = float(qa_cfg["weight_label"]) * sim + float(qa_cfg["weight_cue"]) * cue

    features = {
        "path_cost_norm": round(min(1.0, max(0.0, float(cost if cost is not None else denom) / denom)), 6),
        "path_len_norm": round(min(1.0, max(0.0, float(min_len) / 2.0)), 6),
        "margin_rel": round(min(1.0, max(0.0, (s1 - s2) / (s1 + eps) if (s1 > 0 and s2 is not None) else 0.0)), 6),
        "qa_sim": round(min(1.0, max(0.0, qa_sim)), 6),
    }
    return features


def feature_vector(features: dict) -> List[float]:
    return [float(features[name]) for name in FEATURE_NAMES]


# ---------------------------------------------------------------- 概率与指标

def sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def linear_proba(coef: Sequence[float], intercept: float, x: Sequence[float]) -> float:
    z = float(intercept) + sum(float(c) * float(v) for c, v in zip(coef, x))
    return min(1.0 - 1e-9, max(1e-9, sigmoid(z)))


def logit(p: float) -> float:
    p = min(1.0 - 1e-9, max(1e-9, float(p)))
    return math.log(p / (1.0 - p))


def brier_score(probs: Sequence[float], labels: Sequence[int]) -> float:
    if not probs:
        return 0.0
    return sum((float(p) - float(y)) ** 2 for p, y in zip(probs, labels)) / len(probs)


def calibration_bins(probs: Sequence[float], labels: Sequence[int], n_bins: int = 5) -> List[dict]:
    bins = []
    for i in range(n_bins):
        lo = i / n_bins
        hi = (i + 1) / n_bins
        idx = [j for j, p in enumerate(probs)
               if (lo <= p < hi) or (i == n_bins - 1 and p == hi)]
        n = len(idx)
        if n == 0:
            bins.append({"lo": round(lo, 6), "hi": round(hi, 6), "n": 0,
                         "avg_conf": None, "accuracy": None})
            continue
        bins.append({
            "lo": round(lo, 6),
            "hi": round(hi, 6),
            "n": n,
            "avg_conf": round(sum(float(probs[j]) for j in idx) / n, 6),
            "accuracy": round(sum(int(labels[j]) for j in idx) / n, 6),
        })
    return bins


def expected_calibration_error(probs: Sequence[float], labels: Sequence[int], n_bins: int = 5) -> dict:
    """5 箱 ECE：Σ (n_b/N)·|acc_b - conf_b|；同时返回每箱 n。"""
    bins = calibration_bins(probs, labels, n_bins)
    total = len(probs)
    ece = 0.0
    for b in bins:
        if b["n"]:
            ece += (b["n"] / total) * abs(b["accuracy"] - b["avg_conf"])
    return {"ece": round(ece, 6), "bins": bins, "n": total, "n_bins": n_bins}


# ---------------------------------------------------------------- 阈值（拒答）

def evaluate_threshold(probs: Sequence[float], labels: Sequence[int], tau: float) -> dict:
    answered = [j for j, p in enumerate(probs) if float(p) >= tau]
    n = len(probs)
    hits = sum(int(labels[j]) for j in answered)
    n_ans = len(answered)
    return {
        "tau": round(float(tau), 6),
        "coverage": round(n_ans / n, 6) if n else 0.0,
        "abstain_rate": round((n - n_ans) / n, 6) if n else 0.0,
        "answered": n_ans,
        "hits_answered": hits,
        "answered_precision": round(hits / n_ans, 6) if n_ans else None,
        "answered_error": round((n_ans - hits) / n_ans, 6) if n_ans else 1.0,
        "hits_end_to_end": round(hits / n, 6) if n else 0.0,
    }


def select_threshold(probs: Sequence[float], labels: Sequence[int], cfg: dict) -> dict:
    """在 coverage ≥ min_coverage 约束下取已答错误率最低的 τ（平局取更高覆盖、再取更小 τ）。"""
    lo = float(cfg["min"])
    hi = float(cfg["max"])
    step = float(cfg["step"])
    min_cov = float(cfg["min_coverage"])
    grid = []
    v = lo
    while v <= hi + step / 2:
        grid.append(round(v, 6))
        v += step
    candidates = []
    for tau in grid:
        stat = evaluate_threshold(probs, labels, tau)
        stat["meets_coverage"] = stat["coverage"] >= min_cov
        candidates.append(stat)
    feasible = [s for s in candidates if s["meets_coverage"]]
    if not feasible:  # 理论上 τ=0 时 coverage=1，不会走到这里
        raise ValueError("没有任何 τ 满足覆盖率约束")
    best = min(feasible, key=lambda s: (s["answered_error"], -s["coverage"], s["tau"]))
    sensitivity = []
    for delta in (-0.05, 0.0, 0.05):
        tau = round(min(hi, max(lo, best["tau"] + delta)), 6)
        stat = evaluate_threshold(probs, labels, tau)
        stat["delta"] = delta
        stat["meets_coverage"] = stat["coverage"] >= min_cov
        sensitivity.append(stat)
    return {
        "tau": best["tau"],
        "min_coverage": min_cov,
        "objective": cfg.get("objective", "min_answered_error"),
        "grid": {"min": lo, "max": hi, "step": step, "n": len(grid)},
        "selected": best,
        "sensitivity": sensitivity,
        "curve": candidates,
    }


# ---------------------------------------------------------------- 训练与校准

def _new_lr(C: float, cfg: dict):
    from sklearn.linear_model import LogisticRegression
    kwargs = {
        "C": float(C),
        "solver": cfg.get("solver", "lbfgs"),
        "max_iter": int(cfg.get("max_iter", 2000)),
    }
    # sklearn 1.8+ 将 penalty 标记为弃用；L2 是默认行为，无需显式传参
    if cfg.get("penalty", "l2") != "l2":
        kwargs["penalty"] = cfg["penalty"]
    return LogisticRegression(**kwargs)


def _select_c(X, y, cfg: dict, seed: int) -> float:
    from sklearn.model_selection import GridSearchCV, StratifiedKFold
    inner = int(cfg["inner_folds"])
    cv = StratifiedKFold(n_splits=inner, shuffle=True, random_state=seed)
    search = GridSearchCV(
        _new_lr(cfg["C"][0], cfg),
        {"C": [float(c) for c in cfg["C"]]},
        scoring=cfg.get("scoring", "neg_log_loss"),
        cv=cv,
    )
    search.fit(X, y)
    return float(search.best_params_["C"])


def fit_calibration(
    X: Sequence[Sequence[float]],
    y: Sequence[int],
    categories: Sequence[str],
    cfg: dict,
    seed: int,
) -> dict:
    """按 category 分层 5 折 OOF；内层 3 折选 C；ECE<阈值直用，否则叠 Platt。"""
    from sklearn.model_selection import StratifiedKFold

    X_arr = np.asarray(X, dtype=float)
    y_arr = np.asarray(y, dtype=int)
    cats = np.asarray(categories)
    outer = int(cfg["outer_folds"])
    cv = StratifiedKFold(n_splits=outer, shuffle=True, random_state=seed)

    oof = np.full(len(y_arr), np.nan, dtype=float)
    folds = []
    for fold_idx, (tr, va) in enumerate(cv.split(X_arr, cats)):
        C_fold = _select_c(X_arr[tr], y_arr[tr], cfg, seed + 101 + fold_idx)
        model = _new_lr(C_fold, cfg).fit(X_arr[tr], y_arr[tr])
        proba = model.predict_proba(X_arr[va])[:, 1]
        oof[va] = proba
        folds.append({
            "fold": fold_idx,
            "n_train": int(len(tr)),
            "n_valid": int(len(va)),
            "C": C_fold,
            "valid_positives": int(y_arr[va].sum()),
            "categories": {c: int((cats[va] == c).sum()) for c in sorted(set(cats[va]))},
        })
    if np.isnan(oof).any():
        raise ValueError("OOF 概率存在缺失，折叠划分不完整")

    # 最终 C：各折被选 C 中出现次数最多者，平局取较小 C
    counts: Dict[float, int] = {}
    for f in folds:
        counts[f["C"]] = counts.get(f["C"], 0) + 1
    C_final = min(counts, key=lambda c: (-counts[c], c))
    final_model = _new_lr(C_final, cfg).fit(X_arr, y_arr)

    oof_probs = [float(p) for p in oof]
    labels = [int(v) for v in y_arr]
    ece_raw = expected_calibration_error(oof_probs, labels, int(cfg["ece_bins"]))
    calibrator = {"mode": "none"}
    probs = oof_probs
    if ece_raw["ece"] >= float(cfg["ece_threshold"]):
        from sklearn.linear_model import LogisticRegression
        z = np.asarray([[logit(p)] for p in oof_probs], dtype=float)
        platt = LogisticRegression(C=float(cfg["platt_C"]), solver="lbfgs", max_iter=2000)
        platt.fit(z, y_arr)
        coef = [float(platt.coef_[0][0])]
        intercept = float(platt.intercept_[0])
        probs = [min(1 - 1e-9, max(1e-9, sigmoid(coef[0] * logit(p) + intercept))) for p in oof_probs]
        calibrator = {
            "mode": "platt",
            "coef": coef,
            "intercept": intercept,
            "C": float(cfg["platt_C"]),
            "note": "在 OOF 概率上拟合 Platt（logistic 回归），dev 用同一变换",
        }
    ece_after = expected_calibration_error(probs, labels, int(cfg["ece_bins"]))

    # 用自实现线性预测复核 sklearn 概率，防系数抄录错误
    max_dev = 0.0
    for x, p in zip(X_arr, final_model.predict_proba(X_arr)[:, 1]):
        max_dev = max(max_dev, abs(linear_proba(final_model.coef_[0], final_model.intercept_[0], x) - float(p)))
    if max_dev > 1e-9:
        raise ValueError(f"线性概率与 sklearn 不一致: {max_dev}")

    return {
        "features": list(FEATURE_NAMES),
        "seed": seed,
        "folds": folds,
        "C_final": float(C_final),
        "C_counts": {str(k): v for k, v in sorted(counts.items())},
        "model": {
            "coef": [float(c) for c in final_model.coef_[0]],
            "intercept": float(final_model.intercept_[0]),
            "C": float(C_final),
            "classes": [int(c) for c in final_model.classes_],
        },
        "calibration": calibrator,
        "oof": {
            "n": int(len(y_arr)),
            "positives": int(y_arr.sum()),
            "base_rate": round(float(y_arr.mean()), 6),
            "brier": round(brier_score(oof_probs, labels), 6),
            "ece": ece_raw,
            "ece_after": ece_after,
            "probs": [round(p, 6) for p in oof_probs],
            "labels": labels,
        },
        "sklearn_vs_manual_max_abs_diff": max_dev,
    }


def apply_model(model_artifact: dict, features: dict) -> float:
    """按产物内的系数与校准参数给单条特征打分（不依赖 sklearn）。"""
    x = feature_vector(features)
    m = model_artifact["model"]
    p = linear_proba(m["coef"], m["intercept"], x)
    cal = model_artifact.get("calibration") or {"mode": "none"}
    if cal.get("mode") == "platt":
        p = min(1 - 1e-9, max(1e-9, sigmoid(float(cal["coef"][0]) * logit(p) + float(cal["intercept"]))))
    return float(p)


def apply_model_rows(model_artifact: dict, feature_rows: Sequence[dict]) -> List[float]:
    return [apply_model(model_artifact, f) for f in feature_rows]


def probability_summary(probs: Sequence[float]) -> dict:
    if not probs:
        return {"n": 0}
    ordered = sorted(float(p) for p in probs)
    def q(frac):
        idx = max(0, min(len(ordered) - 1, math.ceil(frac * len(ordered)) - 1))
        return round(ordered[idx], 6)
    return {
        "n": len(ordered),
        "mean": round(sum(ordered) / len(ordered), 6),
        "min": round(ordered[0], 6),
        "p25": q(0.25),
        "median": q(0.5),
        "p75": q(0.75),
        "max": round(ordered[-1], 6),
    }
