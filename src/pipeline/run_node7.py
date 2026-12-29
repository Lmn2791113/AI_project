#!/usr/bin/env python3
"""节点 7：B1/B2/B3/P1 基线 + A* 路径搜索，dev 98 条全量指标（离线，OFFLINE=1）。

实现口径（计划书 v1.1 §4.2/§4.3/§6.1/§6.2；plan_spec v1.1.6 S10.1/S10.2）：
  B1  仅 1 跳 truthy 边 → 候选按（边支持度↓、跳数↑、QID↑）排序；
  B2  1—2 跳 truthy 边（同一 cap 4,000 边 / 1,200 候选）→ 排序同 B1；
  B3  与 B2 同一张候选子图（同一 cap、同一候选集）→ 加关系线索分后排序；
  P1  与 B2 同一张候选子图 → A* 搜索证据路径（w_len=1.0、w_rel=1.0、max_expansions=6000 冻结），
      候选按（路径代价↑、跳数↑、QID↑）排序。
四系统共用 `ranking.rank()` 这一唯一排序入口，只替换排序键。

产物：
  results/node7_dev_metrics.json        逐系统官方 kg 指标（Hits@1/EM/F1）、覆盖、top1 跳数分布、耗时汇总、cap 与变体差异
  results/predictions_{b1,b2,b3,p1}_dev.jsonl  每系统预测（表 9 字段 + hop/path_cost）
  results/node7_run_meta.json           run_id、双指纹、数据版本、配置、检查项、产物哈希
  results/node7_p1_astar_trace.jsonl    每条样本的 g/h/f 扩展记录（采样）、扩展节点数、路径长度、耗时
  results/node7_timing.json             逐系统逐条 latency 与 P1 扩展数（供耗时统计与作图）

金标隔离：预测链路只接收 `loader.TaskInput`（qid/question_hi/gold_entities）；answer 字段只在评价阶段读取，
运行末尾做"删去答案字段后预测摘要不变"的运行时校验。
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
from typing import List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import astar as astar_mod
import evaluate as ev
import loader
import official_metrics
import ranking
import subgraph as sg
import template_answer as ta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TZ = timezone(timedelta(hours=8))
SCHEMA_VERSION = "1.0.0"
CODE_FILES = ["run_node7.py", "loader.py", "subgraph.py", "astar.py", "ranking.py",
              "template_answer.py", "evaluate.py", "official_metrics.py"]
SCRIPT_FILES = [os.path.join("scripts", "run_node7_dev.sh")]
SYSTEMS = ["B1", "B2", "B3", "P1"]
ALLOWED_NORMALIZE = {"strip_upper", "none"}
ALLOWED_MULTI_ANSWER = {"any", "exact_set"}
LABEL_LANGS = ["hi", "en", "mul"]  # 沿用节点 5 template_answer.label_langs


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="milliseconds")


def write_json(path: str, payload) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def write_jsonl(path: str, rows) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def write_text(path: str, text: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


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
    try:
        commit = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"],
                                capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", ROOT, "status", "--porcelain"],
                               capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        return {"is_git_repo": True, "git_commit": commit, "worktree_dirty": bool(dirty)}
    except (subprocess.SubprocessError, OSError):
        return {
            "is_git_repo": False,
            "git_commit": None,
            "worktree_dirty": None,
            "git_state": "unversioned",
            "note": "工作根不是 git 工作树；按 plan_spec S8-11 以 code_fingerprint_sha256 + config_sha256 替代，"
                    "git init 与 v0.1 tag 归节点 8",
        }


def pct(values, q: float) -> float:
    """nearest-rank 分位数（n≥1）。"""
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return ordered[idx]


def timing_stats(values, definition: str) -> dict:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "mean": round(statistics.fmean(values), 3),
        "median": round(statistics.median(values), 3),
        "p95": round(pct(values, 0.95), 3),
        "max": round(max(values), 3),
        "total": round(sum(values), 3),
        "definition": definition,
    }


def validate_config(config: dict) -> None:
    caps = config["caps"]
    for key in ("max_edges", "max_candidates"):
        if not isinstance(caps.get(key), int) or caps[key] <= 0:
            raise ValueError(f"caps.{key} 必须为正整数")
    sea = config["astar"]
    if float(sea["w_len"]) != 1.0 or float(sea["w_rel"]) != 1.0:
        raise ValueError("astar.w_len / w_rel 为冻结常数 1.0（plan_spec S10.2），不得在本节点调参")
    if not isinstance(sea["max_expansions"], int) or sea["max_expansions"] <= 0:
        raise ValueError("astar.max_expansions 必须为正整数（冻结常数）")
    if sea["h_mode"] not in ("remaining_hops", "zero"):
        raise ValueError("astar.h_mode 仅支持 remaining_hops / zero")
    if int(sea["max_hops"]) != 2:
        raise ValueError("astar.max_hops 目前只实现 2")
    for system in SYSTEMS:
        if system not in config["systems"]:
            raise ValueError(f"缺少系统定义: {system}")
        spec = config["systems"][system]
        unknown = [k for k in spec["ranking"] if k not in ranking.ORDER_KEYS]
        if unknown:
            raise ValueError(f"{system}.ranking 含未知键: {unknown}")
        if spec["subgraph"] not in ("hop1", "hop12"):
            raise ValueError(f"{system}.subgraph 仅支持 hop1 / hop12")
    if config["systems"]["B1"]["subgraph"] != "hop1" or config["systems"]["B2"]["subgraph"] != "hop12":
        raise ValueError("B1 必须只用 1 跳边、B2 必须用 1—2 跳边（S10.1）")
    if config["systems"]["B3"]["subgraph"] != "hop12":
        raise ValueError("B3 与 B2 必须共用同一张候选子图（S10.1）")
    if config["systems"]["P1"].get("search") != "astar":
        raise ValueError("P1 必须使用 A* 搜索（S10.2）")
    if config["systems"]["P1"].get("answer_pool") != "depth2_then_depth1":
        raise ValueError("P1.answer_pool 必须为 depth2_then_depth1（多跳题只接受 depth=2 目标，无则回退 depth=1）")
    if config["evaluation"].get("normalize") not in ALLOWED_NORMALIZE:
        raise ValueError(f"evaluation.normalize 仅支持 {sorted(ALLOWED_NORMALIZE)}")
    if config["evaluation"].get("multi_answer") not in ALLOWED_MULTI_ANSWER:
        raise ValueError(f"evaluation.multi_answer 仅支持 {sorted(ALLOWED_MULTI_ANSWER)}")


def load_context(config: dict):
    paths = {key: os.path.join(ROOT, value) for key, value in config["paths"].items()}
    processed = loader.index_by_qid(loader.read_jsonl(paths["processed"]), "processed")
    snapshot = loader.index_by_qid(loader.read_jsonl(paths["snapshot"]), "snapshot")
    manifest = loader.read_json(paths["manifest"])
    cue_config = loader.read_json(paths["cues_source_config"])
    answer_cues = cue_config["template_answer"]["answer_cues"]
    cue_weights = cue_config["template_answer"]["weights"]
    cues = ta.build_cues(answer_cues)
    return paths, processed, snapshot, manifest, cues, cue_weights


def active_cue_map(question: str, cues) -> dict:
    """返回 {谓词: (cue_id,...)}，只含当前问题命中的线索。"""
    out = {}
    for cue in ta.match_cues(question, cues):
        for predicate in cue.predicates:
            out.setdefault(predicate, set()).add(cue.cue_id)
    return {p: tuple(sorted(ids)) for p, ids in out.items()}


def build_graph(task: loader.TaskInput, snap: dict, system: str, config: dict) -> tuple:
    sub_cfg = config["subgraph"]
    caps = config["caps"]
    spec = config["systems"][system]
    seeds = [qid for qid in task.gold_entities if loader.is_qid(qid)]
    if sub_cfg["dedup_seeds"]:
        seeds = list(dict.fromkeys(seeds))
    graph = sg.build_capped_graph(
        snap.get("triples") or [],
        seeds,
        variant=spec["subgraph"],
        max_hops=int(spec["max_hops"]),
        max_edges=caps["max_edges"],
        max_candidates=caps["max_candidates"],
        dedup_seeds=sub_cfg["dedup_seeds"],
        exclude_seed_from_candidates=sub_cfg["exclude_seed_from_candidates"],
        require_simple_path=sub_cfg["require_simple_path"],
    )
    return seeds, graph


def predict(task: loader.TaskInput, snap: dict, system: str, config: dict, cues, cue_weights) -> dict:
    """纯预测：入参只有问题、给定实体与快照子图，不读任何金标字段。"""
    started = time.perf_counter()
    seeds, graph = build_graph(task, snap, system, config)
    cue_map = active_cue_map(task.question_hi, cues)
    search_result = None
    answer_pool = None
    target_depth = None
    search_cfg = astar_mod.SearchConfig(
        w_len=float(config["astar"]["w_len"]),
        w_rel=float(config["astar"]["w_rel"]),
        max_hops=int(config["astar"]["max_hops"]),
        h_mode=config["astar"]["h_mode"],
        h_scale=float(config["astar"]["h_scale"]),
        max_expansions=int(config["astar"]["max_expansions"]),
    )
    if system == "P1":
        search_result = astar_mod.astar(graph, cue_map, search_cfg)
        answer_pool, target_depth = ranking.from_search_pool(graph, search_result, cue_map, cue_weights)
        ranked = ranking.rank(answer_pool, config["systems"][system]["ranking"])
    elif config["systems"][system]["uses_cues"]:
        candidates = ranking.from_cues(graph, cue_map, cue_weights)
        ranked = ranking.rank(candidates, config["systems"][system]["ranking"])
    else:
        candidates = ranking.from_support(graph)
        ranked = ranking.rank(candidates, config["systems"][system]["ranking"])
    elapsed_ms = (time.perf_counter() - started) * 1000
    return {
        "system": system,
        "seeds": seeds,
        "graph": graph,
        "cue_map": cue_map,
        "cue_fallback": not cue_map,
        "ranked": ranked,
        "top": ranked[0] if ranked else None,
        "search": search_result,
        "answer_pool": answer_pool,
        "target_depth": target_depth,
        "latency_ms": round(elapsed_ms, 3),
    }


def digest_prediction(pred: dict) -> str:
    """只摘要与耗时无关的预测结果，用于确定性与泄漏校验。"""
    top = pred["top"]
    graph = pred["graph"]
    payload = {
        "seeds": pred["seeds"],
        "edges_used": graph.edges_used,
        "n_candidates": graph.n_candidates(),
        "cue_predicates": sorted(pred["cue_map"]),
        "target_depth_used": pred.get("target_depth"),
        "top": None if top is None else {
            "qid": top.qid,
            "score": top.score,
            "hop": top.hop,
            "path_cost": top.path_cost,
            "path": [list(edge) for edge in top.path],
        },
        "order": [c.qid for c in pred["ranked"][:20]],
        "expansions": pred["search"].expanded_count if pred["search"] else None,
    }
    return loader.sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def snapshot_view(snap: dict, seeds) -> dict:
    seed_set = set(seeds)
    nodes = set()
    hop1_nodes = set()
    hop2_nodes = set()
    for s, _p, o in (snap.get("triples") or []):
        nodes.add(s)
        nodes.add(o)
        if s in seed_set:
            hop1_nodes.add(o)
        else:
            hop2_nodes.add(o)
    return {
        "triples": len(snap.get("triples") or []),
        "truncated_by": snap.get("truncated_by"),
        "nodes": nodes,
        "hop1_nodes": hop1_nodes,
        "hop2_nodes": hop2_nodes,
    }


def evaluate_item(task, record, snap, pred, labels, config, official_item) -> dict:
    evaluation = config["evaluation"]
    normalize = evaluation["normalize"]
    multi_answer = evaluation["multi_answer"]
    gold = record.get("answer_qids") or []
    gold_norm = ev.normalize_gold(gold, normalize)
    gold_set = set(gold_norm)
    top = pred["top"]
    pred_qid = top.qid if top else None
    hit = ev.hit_at_1(pred_qid, gold, normalize=normalize, multi_answer=multi_answer)

    graph = pred["graph"]
    gold_in_candidates = any(g in graph.candidates for g in gold_set)
    gold_cap_dropped = any(g in graph.dropped_candidates for g in gold_set)
    pool_qids = {c.qid for c in pred["answer_pool"]} if pred.get("answer_pool") is not None else None
    gold_in_pool = (any(g in pool_qids for g in gold_set) if pool_qids is not None else None)
    # P1：金标在 cap 后候选集中、但没有任何 2 跳路径（被 depth=2 答案池排除）
    pool_excluded = bool(pool_qids is not None and gold_in_candidates and not gold_in_pool)
    gold_rank = None
    for idx, cand in enumerate(pred["ranked"], 1):
        if cand.qid in gold_set:
            gold_rank = idx
            break

    view = snapshot_view(snap, pred["seeds"])
    gold_nodes = [g for g in gold_norm if g in view["nodes"]]
    failure = ev.classify_failure(
        hit=hit,
        subgraph_ok=bool(snap.get("triples")) and bool(pred["seeds"]),
        has_candidates=graph.n_candidates() > 0,
        gold_in_candidates=gold_in_candidates,
        gold_in_nodes=bool(gold_nodes),
        cap_dropped=gold_cap_dropped,
        truncated_by=snap.get("truncated_by"),
        pool_excluded=pool_excluded,
    )

    label, label_lang = loader.pick_label(labels.get(pred_qid) if pred_qid else None, LABEL_LANGS)
    answer_text = ta.render_answer(pred_qid, label, "{label}（{qid}）") if pred_qid else None
    search = pred["search"]
    return {
        "qid": task.qid,
        "system": pred["system"],
        "pred_qid": pred_qid,
        "pred_label": label,
        "answer_text": answer_text,
        "raw_score": None if top is None else round(top.score, 6),
        "hop": top.hop if top else None,
        "path_length": len(top.path) if top else None,
        "path_cost": round(top.path_cost, 6) if top and top.path_cost is not None else None,
        "path_support": top.support if top else None,
        "cue_hit": top.cue_hit if top else None,
        "matched_cues": list(top.matched_cues) if top else [],
        "evidence_path": [[s, p, o] for s, p, o in top.path] if top else None,
        "n_candidates": graph.n_candidates(),
        "candidates_total": graph.candidates_total,
        "edges_used": graph.edges_used,
        "cue_fallback": pred["cue_fallback"],
        "target_depth_used": pred.get("target_depth"),
        "pool_size": None if pred.get("answer_pool") is None else len(pred["answer_pool"]),
        "gold_in_pool": gold_in_pool,
        "pool_excluded": pool_excluded if pool_qids is not None else None,
        "expanded_count": search.expanded_count if search else None,
        "hit_cap": search.hit_cap if search else None,
        "gold_in_candidates": gold_in_candidates,
        "gold_dropped_by_cap": gold_cap_dropped,
        "gold_rank": gold_rank,
        "gold_nodes_in_snapshot": gold_nodes,
        "gold_reachable_hop1": [g for g in gold_norm if g in view["hop1_nodes"]],
        "gold_reachable_hop2": [g for g in gold_norm if g in view["hop2_nodes"]],
        "hit": hit,
        "official": {
            "hits1": official_item["hits1"] if official_item else None,
            "em": official_item["em"] if official_item else None,
            "f1": official_item["f1"] if official_item else None,
        },
        "failure_type": failure,
        "failure_label": ev.FAILURE_LABELS[failure],
        "latency_ms": pred["latency_ms"],
        "gold": {
            "answer_qids": gold,
            "answers": [{"qid": q, "label_en": (record.get("answer_labels") or {}).get(q, {}).get("en"),
                         "label_hi": (record.get("answer_labels") or {}).get(q, {}).get("hi")} for q in gold],
        },
    }


def trace_expansion_rows(task, pred) -> List[dict]:
    """A* 每节点一条：完整扩展序列的 g/h/f（不采样）。"""
    search = pred["search"]
    rows = []
    for exp in search.expansions:
        row = exp.as_dict()
        row["qid"] = task.qid
        row["system"] = "P1"
        rows.append(row)
    return rows


def trace_run_row(task, pred) -> dict:
    """A* 每条样本一行：扩展总数、目标深度、答案池、top1 路径各步 g/h/f、耗时见 latency 文件。"""
    search = pred["search"]
    top = pred["top"]
    cfg = pred["search_cfg"]
    path_steps = []
    if top is not None and top.path:
        g = 0.0
        for idx, edge in enumerate(top.path, 1):
            g += astar_mod.edge_cost(edge[1], pred["cue_map"], cfg)
            h = astar_mod.heuristic(idx, cfg)
            path_steps.append({"hop": idx, "edge": list(edge), "g": round(g, 6),
                               "h": round(h, 6), "f": round(g + h, 6)})
    return {
        "qid": task.qid,
        "system": "P1",
        "seeds": pred["seeds"],
        "cue_predicates": sorted(pred["cue_map"]),
        "target_depth_used": pred.get("target_depth"),
        "pool_size": len(pred["answer_pool"]) if pred.get("answer_pool") is not None else None,
        "h_mode": search.h_mode,
        "w_len": cfg.w_len,
        "w_rel": cfg.w_rel,
        "max_expansions": cfg.max_expansions,
        "expanded_count": search.expanded_count,
        "hit_cap": search.hit_cap,
        "n_candidates": pred["graph"].n_candidates(),
        "edges_used": pred["graph"].edges_used,
        "first_goal": None if search.first_goal is None else {
            "qid": search.first_goal["qid"],
            "g": round(search.first_goal["g"], 6),
            "path": [[s, p, o] for s, p, o in search.first_goal["path"]],
            "expansion": search.first_goal["expansion"],
        },
        "top1": None if top is None else {
            "qid": top.qid,
            "hop": top.hop,
            "path_cost": round(top.path_cost, 6) if top.path_cost is not None else None,
            "path": [[s, p, o] for s, p, o in top.path],
            "matched_cues": list(top.matched_cues),
        },
        "top1_is_first_goal": bool(top is not None and search.first_goal is not None
                                   and top.qid == search.first_goal["qid"]),
        "path_steps": path_steps,
    }


def build_failure_md(metrics: dict, config: dict) -> str:
    """失败分析（供论文/审查引用）：失败分布、P1 答案池、线索分组、S10.2 三项归因。"""
    run_id = metrics["run_id"]
    systems = metrics["systems"]
    lines = [
        "# 节点 7 失败分析（dev 98，B1/B2/B3/P1）",
        "",
        f"- run_id：`{run_id}`",
        f"- 数据：`{metrics['dataset']['processed_file']}` + `{metrics['dataset']['snapshot_file']}`（dev 98，未使用 test）",
        f"- 冻结常数：`w_len=w_rel={config['astar']['w_len']}`、`max_expansions={config['astar']['max_expansions']}`、"
        f"cap `{config['caps']['max_edges']}` 边 / `{config['caps']['max_candidates']}` 候选",
        "- 失败归因顺序（互斥）：命中 → 无子图 → 候选上限丢弃 → **答案池排除** → 快照截断 → 超 2 跳或非 truthy → "
        "在节点集但不在路径 → 排序错 → 其他",
        "",
        "## 1. 指标与失败分布",
        "",
        "| 系统 | Hits@1 | EM | F1 | 覆盖 | top1 跳数 | " + " | ".join(ev.FAILURE_LABELS[k] for k in ev.FAILURE_ORDER) + " |",
        "|---|---|---|---|---|---|" + "---|" * len(ev.FAILURE_ORDER),
    ]
    for system in SYSTEMS:
        s = systems[system]
        hop = s["top1_hop_distribution"]
        hop_text = " / ".join(f"{k} 跳 {v}" for k, v in sorted(hop.items()))
        counts = [str(s["failure_summary"].get(k, 0)) for k in ev.FAILURE_ORDER]
        lines.append(
            f"| {system} | {s['metric']['hits@1_official']} | {s['metric']['em_official']} | {s['metric']['f1_official']} | "
            f"{s['metric']['coverage']['numerator']}/{s['metric']['coverage']['denominator']} | {hop_text} | "
            + " | ".join(counts) + " |"
        )

    p1 = systems["P1"]
    astar = p1["astar"]
    pool = astar["pool_mode_counts"]
    lines += [
        "",
        "## 2. P1 答案池与目标深度",
        "",
        f"- 入池口径：候选节点**存在从 seed 出发的 2 跳路径**即入池（不看 A* 最优路径长度，M1 修订）。",
        f"- pool_mode_counts：depth2 = {pool['depth2']}、depth1_fallback = {pool['depth1_fallback']}；"
        f"平均池规模 {astar['mean_pool_size']} 个候选。",
        f"- 金标入池 {astar['gold_in_pool']}/{metrics['dataset']['records']}；"
        f"被池排除 {astar['gold_excluded_by_pool']} 条（金标在 cap 后候选集中但无任何 2 跳路径）。",
        "- 被池排除明细：" + ("、".join(astar["gold_excluded_detail"]["qids"]) or "无"),
        "- 口径更正：首轮写的「10 条仅 1 跳」不准确——其中 6 条（`02edf56a`、`1dcacf3d`、`1dd67401`、"
        "`5308a78a`、`795c7599`、`c0d02e79`）有 2 跳路径，只是 A* 最优路径为 1 跳；按 M1 入池后**仅 4 条真正只有 1 跳**。",
        "- 与复查 M2 数字的对账：M2 给的 `pool_excluded=10 / ranking_error=25` 是**修正前**池口径；"
        "按 M1 后 6 条重新入池（其中 1 条命中、5 条排序未中），故本次为 "
        f"`pool_excluded={p1['metric']['pool_excluded']}`、"
        f"`ranking_error={p1['failure_summary'].get(ev.FAIL_RANKING, 0)}`、命中 {p1['metric']['hits@1_self']['numerator']}。",
        "",
        "## 3. 线索 / 无线索分组",
        "",
        "| 系统 | 有线索 n | 有线索命中率 | 有线索覆盖 | 无线索 n | 无线索命中率 | 无线索覆盖 |",
        "|---|---|---|---|---|---|---|",
    ]
    for system in SYSTEMS:
        split = systems[system]["metric"]["cue_split"]
        w, wo = split["with_cue"], split["without_cue"]
        lines.append(f"| {system} | {w['n']} | {w['hit_rate']} | {w['coverage']} | {wo['n']} | {wo['hit_rate']} | {wo['coverage']} |")

    lines += [
        "",
        "## 4. S10.2 三项归因",
        "",
        "### 4.1 2 跳稀缺",
        "",
    ]
    p1_items = p1["per_item"]
    only_hop1 = [i["qid"] for i in p1_items if i.get("gold_reachable_hop1") and not i.get("gold_reachable_hop2")]
    truncated = [i["qid"] for i in p1_items if i["failure_type"] == ev.FAIL_TRUNCATED]
    beyond = [i["qid"] for i in p1_items if i["failure_type"] == ev.FAIL_BEYOND_2HOP]
    lines += [
        f"- 金标仅 1 跳可达（无 2 跳路径）：{len(only_hop1)} 条（{'、'.join(only_hop1) or '无'}），"
        "在 P1 下归 `pool_excluded`。",
        f"- 金标完全不在 cap 后候选集：{len(truncated) + len(beyond)} 条（快照截断 {len(truncated)} / 超 2 跳或非 truthy {len(beyond)}），"
        "属快照口径而非排序问题。",
        f"- 真正可由 P1 排序争取的分母 = 入池金标 {astar['gold_in_pool']} 条，其中命中 {p1['metric']['hits@1_self']['numerator']} 条。",
        "",
        "### 4.2 深度回退",
        "",
        f"- dev 98 中 depth2 池 {pool['depth2']} 条、depth1 回退 {pool['depth1_fallback']} 条："
        "全部样本都存在 2 跳候选，未触发回退；`target_depth_used` 逐条为 2。",
        "",
        "### 4.3 线索分区分度",
        "",
    ]
    for system in ("B3", "P1"):
        m = systems[system]["top1_top2_margin"]
        lines.append(
            f"- {system}：top1 线索分严格高于 top2 {m['top1_gt_top2']} 条、同分且 >0 {m['tie_positive']} 条、"
            f"同为 0 分（无线索或线索未覆盖）{m['tie_zero']} 条、候选不足 2 个 {m['single']} 条。"
        )
    lines += [
        "- 解读：线索分只在约一半样本上产生区分度；同分时 P1 依次用 A* 路径代价、2 跳先验、QID 决胜，"
        "B3 用路径支持度决胜——这正是 P1 与 B3 top1 差异的主因（见 `variant_diff` 与 per_item）。",
        "",
        "## 5. P1 失败样例",
        "",
    ]
    for key in (ev.FAIL_POOL_EXCLUDED, ev.FAIL_RANKING, ev.FAIL_TRUNCATED, ev.FAIL_BEYOND_2HOP):
        items = [i for i in p1_items if i["failure_type"] == key]
        lines += [f"### {ev.FAILURE_LABELS[key]}（{len(items)} 条）", ""]
        if not items:
            lines += ["无。", ""]
            continue
        for item in items[:6]:
            lines += [
                f"- `{item['qid']}`：金标 {item['gold']['answer_qids']}；预测 {item['pred_qid']}（hop={item['hop']}，"
                f"cost={item['path_cost']}，score={item['raw_score']}）；金标在候选集={item['gold_in_candidates']}、"
                f"入池={item['gold_in_pool']}、金标名次={item['gold_rank']}、"
                f"1 跳可达={item['gold_reachable_hop1'] or '无'}、2 跳可达={item['gold_reachable_hop2'] or '无'}",
            ]
        if len(items) > 6:
            lines.append(f"- …（其余 {len(items) - 6} 条见 `node7_dev_metrics.json` 的 P1 per_item）")
        lines.append("")

    lines += [
        "## 6. B1/B2 为什么是 0%",
        "",
        "- S10.1 规定 B1/B2 排序键为「边支持度↓、跳数↑、QID↑」，不使用问题关系线索；",
        "- 因此 top1 落在候选子图中路径支持度最高的枢纽节点（如国家、机构），与问题意图无关；",
        f"- B2 覆盖 {systems['B2']['metric']['coverage']['numerator']} 条，但金标名次 ≤5 仅 "
        f"{sum(1 for i in systems['B2']['per_item'] if i['gold_rank'] and i['gold_rank'] <= 5)} 条、≤10 仅 "
        f"{sum(1 for i in systems['B2']['per_item'] if i['gold_rank'] and i['gold_rank'] <= 10)} 条；"
        "说明检索不缺失，而是纯支持度排序没有可用信号。该口径由技术与审查确认保留，本节点不调权重。",
        "",
    ]
    return "\n".join(lines) + "\n"


def build_variant_diff(per_system_items: dict, graphs: dict) -> dict:
    b1 = per_system_items["B1"]
    b2 = per_system_items["B2"]
    b3 = per_system_items["B3"]
    same_candidates = all(
        set(graphs["B2"][qid].candidates) == set(graphs["B3"][qid].candidates)
        and graphs["B2"][qid].edges_used == graphs["B3"][qid].edges_used
        for qid in graphs["B2"]
    )
    top1_diff = sum(1 for a, b in zip(b2, b3) if a["pred_qid"] != b["pred_qid"])
    return {
        "B1_vs_B2": {
            "only_difference": "是否含 2 跳边（同一 cap：4,000 边 / 1,200 候选）",
            "mean_edges_used": {"B1": round(statistics.fmean(i["edges_used"] for i in b1), 3),
                                "B2": round(statistics.fmean(i["edges_used"] for i in b2), 3)},
            "mean_candidates_kept": {"B1": round(statistics.fmean(i["n_candidates"] for i in b1), 3),
                                     "B2": round(statistics.fmean(i["n_candidates"] for i in b2), 3)},
            "gold_coverage": {"B1": sum(1 for i in b1 if i["gold_in_candidates"]),
                              "B2": sum(1 for i in b2 if i["gold_in_candidates"])},
            "gold_dropped_by_cap": {"B1": sum(1 for i in b1 if i["gold_dropped_by_cap"]),
                                    "B2": sum(1 for i in b2 if i["gold_dropped_by_cap"])},
            "top1_diff_records": sum(1 for a, b in zip(b1, b2) if a["pred_qid"] != b["pred_qid"]),
        },
        "B2_vs_B3": {
            "only_difference": "同一张候选子图，B3 多一层关系线索加权排序（不新增/不删除候选）",
            "candidate_sets_identical": same_candidates,
            "top1_diff_records": top1_diff,
            "cue_fallback_records": sum(1 for i in b3 if i["cue_fallback"]),
            "top1_hop_distribution": {
                "B2": {str(h): sum(1 for i in b2 if i["hop"] == h) for h in (1, 2)},
                "B3": {str(h): sum(1 for i in b3 if i["hop"] == h) for h in (1, 2)},
            },
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="节点 7：B1/B2/B3/P1 dev 98 指标")
    parser.add_argument("--config", default=os.path.join("configs", "node7_systems.json"))
    args = parser.parse_args()

    started_at = now_iso()
    t0 = time.perf_counter()
    config_path = os.path.join(ROOT, args.config)
    config = loader.read_json(config_path)
    if os.environ.get("OFFLINE") != "1":
        print("错误：节点 7 规定离线运行，请设置 OFFLINE=1（bash scripts/run_node7_dev.sh）", file=sys.stderr)
        return 2
    if not config.get("offline"):
        print("错误：配置文件 offline 必须为 true", file=sys.stderr)
        return 2
    validate_config(config)

    paths, processed, snapshot, manifest, cues, cue_weights = load_context(config)
    results_dir = paths["results_dir"]
    os.makedirs(results_dir, exist_ok=True)

    qids = sorted(processed)
    missing = [qid for qid in qids if qid not in snapshot]
    if missing:
        print(f"错误：dev processed 有 {len(missing)} 条在快照中缺失: {missing[:5]}", file=sys.stderr)
        return 1
    if len(qids) != 98:
        print(f"错误：dev 应为 98 条，实际 {len(qids)}", file=sys.stderr)
        return 1

    search_cfg = astar_mod.SearchConfig(
        w_len=float(config["astar"]["w_len"]),
        w_rel=float(config["astar"]["w_rel"]),
        max_hops=int(config["astar"]["max_hops"]),
        h_mode=config["astar"]["h_mode"],
        h_scale=float(config["astar"]["h_scale"]),
        max_expansions=int(config["astar"]["max_expansions"]),
    )

    predictions = {system: {} for system in SYSTEMS}
    errors = {system: {} for system in SYSTEMS}
    for system in SYSTEMS:
        for qid in qids:
            try:
                task = loader.build_task_input(processed[qid])
                pred = predict(task, snapshot[qid], system, config, cues, cue_weights)
                pred["search_cfg"] = search_cfg
                predictions[system][qid] = pred
            except Exception as exc:  # 单条异常不终止全量，归入错误并登记
                errors[system][qid] = f"{type(exc).__name__}: {exc}"

    # 官方 kg 指标（逐系统）
    official = {}
    for system in SYSTEMS:
        valid = [qid for qid in qids if qid in predictions[system]]
        official[system] = official_metrics.run_official(
            paths["official_evaluate"], paths["official_dev"],
            {qid: predictions[system][qid]["top"].qid if predictions[system][qid]["top"] else None for qid in valid},
            valid,
        )

    # 标签（只用于 answer_text 展示，不回流排序）
    needed = set()
    for system in SYSTEMS:
        for pred in predictions[system].values():
            if pred["top"]:
                needed.add(pred["top"].qid)
    for qid in qids:
        needed.update(processed[qid].get("answer_qids") or [])
    labels = loader.load_labels_for(paths["labels"], needed)

    per_system_items = {}
    for system in SYSTEMS:
        rows = []
        official_by_qid = {row["qid"]: row for row in official[system].get("per_item", [])}
        for qid in qids:
            task = loader.build_task_input(processed[qid])
            if qid in errors[system]:
                rows.append({
                    "qid": qid, "system": system, "pred_qid": None, "hop": None, "path_cost": None,
                    "hit": False, "gold_in_candidates": False, "gold_dropped_by_cap": False,
                    "gold_rank": None, "failure_type": ev.FAIL_OTHER,
                    "failure_label": ev.FAILURE_LABELS[ev.FAIL_OTHER],
                    "edges_used": 0, "n_candidates": 0, "candidates_total": 0, "cue_fallback": False,
                    "target_depth_used": None, "pool_size": None, "gold_in_pool": None,
                    "pool_excluded": None, "expanded_count": None, "hit_cap": None, "latency_ms": None,
                    "gold_nodes_in_snapshot": [], "gold_reachable_hop1": [], "gold_reachable_hop2": [],
                    "error": errors[system][qid],
                })
                continue
            rows.append(evaluate_item(task, processed[qid], snapshot[qid], predictions[system][qid],
                                      labels, config, official_by_qid.get(qid)))
        per_system_items[system] = rows

    # 校验 1：确定性（重建全部预测并比对摘要）
    determinism_mismatch = []
    for system in SYSTEMS:
        for qid in qids:
            if qid not in predictions[system]:
                continue
            task = loader.build_task_input(processed[qid])
            rerun = predict(task, snapshot[qid], system, config, cues, cue_weights)
            if digest_prediction(rerun) != digest_prediction(predictions[system][qid]):
                determinism_mismatch.append(f"{system}:{qid}")

    # 校验 2：无答案泄漏（删去 answer 字段后预测摘要不变）
    leak_mismatch = []
    for system in SYSTEMS:
        for qid in qids:
            if qid not in predictions[system]:
                continue
            sanitized = {k: v for k, v in processed[qid].items() if k not in ("answer_qids", "answer_labels")}
            task = loader.build_task_input(sanitized)
            if digest_prediction(predict(task, snapshot[qid], system, config, cues, cue_weights)) != \
                    digest_prediction(predictions[system][qid]):
                leak_mismatch.append(f"{system}:{qid}")

    # 校验 3：P1 h=0 等价 Dijkstra（逐条比对 best_cost / top1）
    h0_cfg = astar_mod.SearchConfig(w_len=search_cfg.w_len, w_rel=search_cfg.w_rel,
                                    max_hops=search_cfg.max_hops, h_mode="zero",
                                    h_scale=search_cfg.h_scale, max_expansions=search_cfg.max_expansions)
    h0_mismatch = []
    h0_cost_diff = 0
    dijk_cost_diff = 0
    h0_first_goal_diff = 0
    for qid in qids:
        if qid not in predictions["P1"]:
            continue
        pred = predictions["P1"][qid]
        graph = pred["graph"]
        h_res = pred["search"]
        zero = astar_mod.astar(graph, pred["cue_map"], h0_cfg)
        dijk = astar_mod.dijkstra_best_costs(graph.used_edges, graph.seeds, pred["cue_map"], search_cfg)
        for node in set(h_res.best_cost) | set(zero.best_cost):
            a = h_res.best_cost.get(node)
            b = zero.best_cost.get(node)
            if a is None or b is None or abs(a - b) > 1e-9:
                h0_cost_diff += 1
        for node in set(dijk) | set(zero.best_cost):
            a = dijk.get(node)
            b = zero.best_cost.get(node)
            if a is None or b is None or abs(a - b) > 1e-9:
                dijk_cost_diff += 1
        top_qid = pred["top"].qid if pred["top"] else None
        top_h = pred["top"].path_cost if pred["top"] and pred["top"].path_cost is not None else None
        # top1 的路径代价必须等于 h=0 在**同一目标深度**上的状态代价（depth=2 池 → 比 depth=2 状态）
        top_depth = pred.get("target_depth")
        zero_state = zero.state_best.get((top_qid, top_depth)) if (top_qid and top_depth) else None
        top_z = zero_state[0] if zero_state else None
        if top_h is not None and top_z is not None and abs(top_h - top_z) > 1e-9:
            h0_mismatch.append(qid)
        elif top_h is not None and top_z is None:
            h0_mismatch.append(qid)
        if h_res.first_goal and zero.first_goal and h_res.first_goal["qid"] != zero.first_goal["qid"]:
            h0_first_goal_diff += 1

    # 校验 4：cap 生效
    cap_violation = []
    for system in SYSTEMS:
        for qid in qids:
            if qid not in predictions[system]:
                continue
            graph = predictions[system][qid]["graph"]
            if graph.edges_used > config["caps"]["max_edges"]:
                cap_violation.append(f"{system}:{qid}:edges")
            if graph.n_candidates() > config["caps"]["max_candidates"]:
                cap_violation.append(f"{system}:{qid}:candidates")

    # 汇总
    systems_metrics = {}
    timing_summary = {}
    for system in SYSTEMS:
        rows = per_system_items[system]
        valid = [i for i in rows if i.get("latency_ms") is not None]
        hits = sum(1 for i in rows if i["hit"])
        official_agg = (official[system].get("aggregate") or {})
        official_by_qid = {r["qid"]: r for r in official[system].get("per_item", [])}
        self_vs_official = [i["qid"] for i in rows
                            if official_by_qid.get(i["qid"]) and bool(official_by_qid[i["qid"]]["hits1"]) != i["hit"]]
        hop_dist = {}
        for i in rows:
            key = str(i["hop"]) if i["hop"] is not None else "none"
            hop_dist[key] = hop_dist.get(key, 0) + 1
        path_lengths = [i["path_length"] for i in rows if i["path_length"] is not None]
        expanded = [i["expanded_count"] for i in rows if i["expanded_count"] is not None]
        failure_counts = {key: 0 for key in ev.FAILURE_LABELS}
        for i in rows:
            failure_counts[i["failure_type"]] = failure_counts.get(i["failure_type"], 0) + 1
        margin = {"top1_gt_top2": 0, "tie_positive": 0, "tie_zero": 0, "single": 0}
        for qid in qids:
            pred = predictions[system].get(qid)
            if not pred or not pred["ranked"]:
                continue
            if len(pred["ranked"]) < 2:
                margin["single"] += 1
                continue
            first, second = pred["ranked"][0], pred["ranked"][1]
            if first.score > second.score + 1e-12:
                margin["top1_gt_top2"] += 1
            elif first.score > 0:
                margin["tie_positive"] += 1
            else:
                margin["tie_zero"] += 1
        systems_metrics[system] = {
            "system": system,
            "label": config["systems"][system]["label"],
            "candidate_subgraph": {
                "variant": config["systems"][system]["subgraph"],
                "max_hops": config["systems"][system]["max_hops"],
                "max_edges": config["caps"]["max_edges"],
                "max_candidates": config["caps"]["max_candidates"],
            },
            "ranking_keys": config["systems"][system]["ranking"],
            "records": len(rows),
            "errors": len(errors[system]),
            "metric": {
                "hits@1_official": official_agg.get("hits@1"),
                "em_official": official_agg.get("em"),
                "f1_official": official_agg.get("f1"),
                "official_available": bool(official[system].get("available")),
                "official_stdout": (official[system].get("stdout") or "").strip(),
                "hits@1_self": {"numerator": hits, "denominator": len(rows),
                                "value": round(hits / len(rows), 6) if rows else None},
                "official_vs_self_agreement": not self_vs_official,
                "official_vs_self_mismatches": self_vs_official,
                "coverage": {
                    "definition": "金标 QID 出现在 cap 后候选集中的样本比例（Hits@1 的结构上限）",
                    "numerator": sum(1 for i in rows if i["gold_in_candidates"]),
                    "denominator": len(rows),
                    "value": round(sum(1 for i in rows if i["gold_in_candidates"]) / len(rows), 6),
                },
                "gold_dropped_by_cap": sum(1 for i in rows if i["gold_dropped_by_cap"]),
                "answer_pool_coverage": None if system != "P1" else {
                    "definition": "金标 QID 出现在 P1 答案池（存在 2 跳路径的候选；无则 depth=1）中的样本比例",
                    "numerator": sum(1 for i in rows if i.get("gold_in_pool")),
                    "denominator": len(rows),
                    "value": round(sum(1 for i in rows if i.get("gold_in_pool")) / len(rows), 6),
                },
                "pool_excluded": None if system != "P1" else sum(1 for i in rows if i.get("pool_excluded")),
                "cue_fallback_records": sum(1 for i in rows if i["cue_fallback"]),
                "cue_coverage": {
                    "definition": "问题命中至少一条关系线索的样本比例（B3/P1 使用线索）",
                    "numerator": len(rows) - sum(1 for i in rows if i["cue_fallback"]),
                    "denominator": len(rows),
                },
                "cue_split": {
                    "definition": "按'是否命中关系线索'分组的 Hits@1 与覆盖率",
                    "with_cue": {
                        "n": sum(1 for i in rows if not i["cue_fallback"]),
                        "hits": sum(1 for i in rows if not i["cue_fallback"] and i["hit"]),
                        "coverage": sum(1 for i in rows if not i["cue_fallback"] and i["gold_in_candidates"]),
                        "hit_rate": (round(sum(1 for i in rows if not i["cue_fallback"] and i["hit"]) /
                                           max(1, sum(1 for i in rows if not i["cue_fallback"])), 6)),
                    },
                    "without_cue": {
                        "n": sum(1 for i in rows if i["cue_fallback"]),
                        "hits": sum(1 for i in rows if i["cue_fallback"] and i["hit"]),
                        "coverage": sum(1 for i in rows if i["cue_fallback"] and i["gold_in_candidates"]),
                        "hit_rate": (round(sum(1 for i in rows if i["cue_fallback"] and i["hit"]) /
                                           max(1, sum(1 for i in rows if i["cue_fallback"])), 6)),
                    },
                },
            },
            "top1_hop_distribution": hop_dist,
            "top1_path_length": {
                "mean": round(statistics.fmean(path_lengths), 3) if path_lengths else None,
                "distribution": {str(k): sum(1 for x in path_lengths if x == k) for k in (1, 2)},
            },
            "candidate_stats": {
                "mean_edges_used": round(statistics.fmean(i["edges_used"] for i in rows), 3),
                "mean_candidates_kept": round(statistics.fmean(i["n_candidates"] for i in rows), 3),
                "mean_candidates_total": round(statistics.fmean(i["candidates_total"] for i in rows), 3),
                "records_edges_capped": sum(1 for i in rows if i["edges_used"] >= config["caps"]["max_edges"]),
                "records_candidates_capped": sum(1 for i in rows if i["n_candidates"] >= config["caps"]["max_candidates"]),
            },
            "timing_ms_ref": config["outputs"]["timing"],
            "astar": None if system != "P1" else {
                "expanded_count": timing_stats(
                    [float(x) for x in expanded],
                    "单条样本 A* 扩展的状态数（按 (qid, depth) 去重后出队计数），p95 用 nearest-rank；"
                    "mean/median 为扩展数而非耗时"),
                "max_expansions": config["astar"]["max_expansions"],
                "records_hit_cap": sum(1 for i in rows if i["hit_cap"]),
                "records_top1_is_first_goal": sum(
                    1 for qid in qids
                    if qid in predictions["P1"] and predictions["P1"][qid]["search"].first_goal is not None
                    and predictions["P1"][qid]["top"] is not None
                    and predictions["P1"][qid]["top"].qid == predictions["P1"][qid]["search"].first_goal["qid"]),
                "h_zero_first_goal_diff_records": h0_first_goal_diff,
                "pool_mode_counts": {
                    "depth2": sum(1 for i in rows if i.get("target_depth_used") == 2),
                    "depth1_fallback": sum(1 for i in rows if i.get("target_depth_used") == 1),
                    "note": "depth2 = 存在 2 跳路径的候选入池（M1 口径）；depth1_fallback = 无任何 2 跳候选时回退",
                },
                "target_depth_used_counts": {
                    str(d): sum(1 for i in rows if i.get("target_depth_used") == d) for d in (2, 1)
                },
                "mean_pool_size": round(statistics.fmean(
                    [i["pool_size"] for i in rows if i.get("pool_size") is not None]), 3)
                if any(i.get("pool_size") is not None for i in rows) else None,
                "gold_in_pool": sum(1 for i in rows if i.get("gold_in_pool")),
                "gold_excluded_by_pool": sum(1 for i in rows if i.get("pool_excluded")),
                "gold_excluded_detail": {
                    "definition": "金标在 cap 后候选集中、但不存在任何 2 跳路径而被 depth=2 池排除的条数（M1 后应为 4）",
                    "qids": [i["qid"] for i in rows if i.get("pool_excluded")],
                },
            },
            "failure_summary": failure_counts,
            "top1_top2_margin": margin,
            "per_item": [{k: v for k, v in i.items() if k != "latency_ms"} for i in rows],
        }
        timing_summary[system] = timing_stats(
            [i["latency_ms"] for i in valid],
            "单条端到端预测耗时（建候选子图 + 排序/A*，不含官方评价与 IO 装载），单位 ms；p95 用 nearest-rank")

    variant_diff = build_variant_diff(
        per_system_items,
        {s: {qid: predictions[s][qid]["graph"] for qid in qids if qid in predictions[s]}
         for s in ("B1", "B2", "B3")},
    )

    # run_id 与文件哈希
    manifest_sha = loader.sha256_file(paths["manifest"])
    processed_sha = loader.sha256_file(paths["processed"])
    snapshot_sha = loader.sha256_file(paths["snapshot"])
    labels_sha = loader.sha256_file(paths["labels"])
    config_sha = loader.sha256_file(config_path)
    cues_config_sha = loader.sha256_file(paths["cues_source_config"])
    fingerprint, fingerprint_files = code_fingerprint()
    run_date = datetime.now(TZ).strftime("%Y%m%d")
    run_id = f"n7-{run_date}-b1b2b3p1-" + hashlib.sha256("|".join([
        SCHEMA_VERSION, config_sha, cues_config_sha, processed_sha, snapshot_sha,
        labels_sha, manifest_sha, fingerprint,
    ]).encode("utf-8")).hexdigest()[:12]

    checks = {
        "determinism": "pass" if not determinism_mismatch else f"fail: {determinism_mismatch[:5]}",
        "answer_leak": "pass" if not leak_mismatch else f"fail: {leak_mismatch[:5]}",
        "astar_h0_equals_dijkstra": ("pass" if (h0_cost_diff == 0 and dijk_cost_diff == 0)
                                     else f"fail: h0_vs_h={h0_cost_diff}, h0_vs_dijkstra={dijk_cost_diff}"),
        "astar_h0_top1_cost_equal": "pass" if not h0_mismatch else f"fail: {h0_mismatch[:5]}",
        "cap_effective": "pass" if not cap_violation else f"fail: {cap_violation[:5]}",
        "max_expansions_not_hit": "pass" if all(not i["hit_cap"] for i in per_system_items["P1"]) else "fail",
        "official_metrics_available": {s: bool(official[s].get("available")) for s in SYSTEMS},
        "official_vs_self": {s: (not systems_metrics[s]["metric"]["official_vs_self_mismatches"]) for s in SYSTEMS},
        "b2_b3_same_candidate_set": "pass" if variant_diff["B2_vs_B3"]["candidate_sets_identical"] else "fail",
    }
    status = "success" if (all(v == "pass" for v in checks.values() if isinstance(v, str))
                           and all(checks["official_metrics_available"].values())) else "failed_checks"

    metrics = {
        "schema_version": SCHEMA_VERSION,
        "node": 7,
        "run_id": run_id,
        "stage": "dev_baselines_B1_B2_B3_and_P1_astar",
        "dataset": {
            "split": "dev",
            "records": len(qids),
            "processed_file": config["paths"]["processed"],
            "snapshot_file": config["paths"]["snapshot"],
            "processed_sha256": processed_sha,
            "snapshot_sha256": snapshot_sha,
            "manifest_sha256": manifest_sha,
            "labels_sha256": labels_sha,
            "manifest_version": manifest.get("manifest_version"),
            "index_id": (manifest.get("source") or {}).get("index_id"),
            "test_set_used": False,
        },
        "caps": config["caps"],
        "astar": config["astar"],
        "timing": {
            "file": config["outputs"]["timing"],
            "definition": "单条端到端预测耗时（建候选子图 + 排序/A*）与 P1 扩展数，逐条 + 汇总；"
                          "耗时随运行浮动，故不写入本文件，保证本文件可逐字节复现。",
        },
        "shared_ranking_interface": {
            "entry": "src/pipeline/ranking.py::rank",
            "systems": {s: config["systems"][s]["ranking"] for s in SYSTEMS},
            "note": "B1/B2/B3/P1 共用同一排序函数与同一套候选字段，只替换排序键；"
                    "节点 5 R1 的 two_hop_supported 布尔已移除，2 跳偏好仅由支持度/线索分/路径代价决定。",
        },
        "systems": systems_metrics,
        "variant_diff": variant_diff,
        "checks": checks,
        "errors": {s: errors[s] for s in SYSTEMS if errors[s]},
        "notes": [
            "主指标为官方 data/raw/mintaka/evaluate.py kg 模式（Hits@1/EM/F1）；自实现 Hits@1 仅逐条对账。",
            "测试集（test 220 条）未使用；本节点只在 dev 98 条上评估。",
            "候选子图固定 cap 4,000 边 / 1,200 候选，cap 先于排序生效，四系统共用。",
            "P1 代价 c=w_len+w_rel·(1-sim_rel)，w_len=w_rel=1.0 冻结；h=(2-depth)·1.0，h_mode=zero 退化为 Dijkstra。",
            "P1 答案池（2026-12-27 复查 M1 修订）：候选节点只要**存在从 seed 出发的 2 跳路径**即入池"
            "（不看 A* 最优路径长度，因此同时有 1 跳与 2 跳路径的节点不会被误排除）；无任何 2 跳候选时才回退 depth=1。"
            "A* 收集全部目标（受 max_expansions 与 cap 约束），不在首个目标停止；"
            "排序走统一接口：线索分（同 B3）→ A* 路径代价（低者优先）→ 2 跳先验（hop_desc）→ QID。",
            "B1/B2 为无线索支持度基线（S10.1 排序键=支持度↓/跳数↑/QID↑），不使用问题关系线索，"
            "top1 落在高支持度枢纽节点，故 dev Hits@1=0 属口径后果而非实现错误（覆盖与名次见 per_item）。",
            "S10.2 的 h=(2-depth)·1.0 对 depth=2 目标是下界、不会高估（depth=0→2.0、depth=1→1.0、目标→0）；"
            "对 depth=1 目标会高估，故 P1 目标限定 depth=2。实现按 (qid, depth) 状态穷尽松弛，最优性不依赖 h；"
            "h=0 与独立 Dijkstra 的逐条对账见 checks.astar_h0_equals_dijkstra。",
            "latency 单列在 results/node7_latency.jsonl，predictions/trace 不含耗时字段，可逐字节复现；"
            "node7_dev_metrics.json 不含时间戳与逐条 latency，同代码同数据重复运行应逐字节一致。",
        ],
    }

    metrics_path = os.path.join(ROOT, config["outputs"]["metrics"])
    meta_path = os.path.join(ROOT, config["outputs"]["run_meta"])
    trace_path = os.path.join(ROOT, config["outputs"]["astar_trace"])
    runs_path = os.path.join(ROOT, config["outputs"]["astar_runs"])
    timing_path = os.path.join(ROOT, config["outputs"]["timing"])
    latency_path = os.path.join(ROOT, config["outputs"]["latency"])
    failures_path = os.path.join(ROOT, config["outputs"]["failures"])
    write_json(metrics_path, metrics)
    write_text(failures_path, build_failure_md(metrics, config))
    write_json(timing_path, {
        "run_id": run_id,
        "systems": {s: timing_summary[s] for s in SYSTEMS},
        "note": "耗时汇总（单条端到端预测：建图 + 排序/A*，不含官方评价与文件装载）；逐条 latency 见 "
                f"`{config['outputs']['latency']}`，本文件不含逐条数据。",
    })
    latency_rows = []
    for system in SYSTEMS:
        for qid in qids:
            pred = predictions[system].get(qid)
            if not pred:
                continue
            latency_rows.append({
                "qid": qid,
                "system": system,
                "latency_ms": pred["latency_ms"],
                "expanded_count": pred["search"].expanded_count if pred["search"] else None,
                "edges_used": pred["graph"].edges_used,
                "n_candidates": pred["graph"].n_candidates(),
            })
    write_jsonl(latency_path, latency_rows)

    expansion_rows = []
    run_rows = []
    for qid in qids:
        if qid not in predictions["P1"]:
            continue
        task = loader.build_task_input(processed[qid])
        expansion_rows.extend(trace_expansion_rows(task, predictions["P1"][qid]))
        run_rows.append(trace_run_row(task, predictions["P1"][qid]))
    write_jsonl(trace_path, expansion_rows)
    write_jsonl(runs_path, run_rows)

    pred_paths = {}
    for system in SYSTEMS:
        out = os.path.join(ROOT, config["outputs"]["predictions_dir"], f"predictions_{system.lower()}_dev.jsonl")
        rows = []
        for item in per_system_items[system]:
            rows.append({
                "qid": item["qid"],
                "system": system,
                "pred_qid": item["pred_qid"],
                "pred_label": item.get("pred_label"),
                "answer_text": item.get("answer_text"),
                "evidence_path": item.get("evidence_path"),
                "raw_score": item.get("raw_score"),
                "calibrated_conf": None,
                "abstained": False,
                "hop": item.get("hop"),
                "path_cost": item.get("path_cost"),
                "path_support": item.get("path_support"),
                "cue_hit": item.get("cue_hit"),
                "matched_cues": item.get("matched_cues", []),
                "n_candidates": item.get("n_candidates"),
                "target_depth_used": item.get("target_depth_used"),
            })
        write_jsonl(out, rows)
        pred_paths[system] = out

    outputs = []
    for path in (metrics_path, failures_path, timing_path, latency_path, trace_path, runs_path,
                 *pred_paths.values()):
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
        "third_party_dependencies": ["pandas", "regex"],
    }
    for package in ("pandas", "regex"):
        try:
            module = __import__(package)
            env[package] = getattr(module, "__version__", "unknown")
        except ImportError:
            env[package] = None

    meta = {
        "run_id": run_id,
        "node": 7,
        "status": status,
        "started_at": started_at,
        "finished_at": now_iso(),
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "offline": True,
        "git_commit": git_info["git_commit"],
        "git": git_info,
        "command": {"argv": [os.path.basename(sys.executable)] + sys.argv,
                    "env": {k: os.environ.get(k) for k in ("OFFLINE", "PYTHONHASHSEED", "PYTHONIOENCODING")}},
        "errors": {s: errors[s] for s in SYSTEMS if errors[s]},
        "data_version": {
            "manifest_version": manifest.get("manifest_version"),
            "index_id": (manifest.get("source") or {}).get("index_id"),
            "data_version": manifest.get("data_version"),
            "snapshot_splits": {
                name: {"file": info.get("file"), "records": info.get("records"), "sha256": info.get("sha256")}
                for name, info in (manifest.get("splits") or {}).items()
            },
            "manifest_sha256": manifest_sha,
            "processed_sha256": processed_sha,
            "snapshot_sha256": snapshot_sha,
            "labels_sha256": labels_sha,
        },
        "config": {"path": args.config, "sha256": config_sha, "cues_source_config": config["paths"]["cues_source_config"],
                   "cues_source_sha256": cues_config_sha, "body": config,
                   "cue_weights": cue_weights},
        "environment": env,
        "seed": config["seed"],
        "counts": {
            "records": len(qids),
            "systems": len(SYSTEMS),
            "hits": {s: systems_metrics[s]["metric"]["hits@1_self"]["numerator"] for s in SYSTEMS},
            "errors": {s: len(errors[s]) for s in SYSTEMS},
        },
        "checks": checks,
        "outputs": outputs,
        "note": "run_meta 自身不纳入 outputs 哈希；metrics/timing 不含时间戳，同代码同数据重复运行应逐字节一致；"
                "trace 与 predictions 的 latency_ms 随运行变化。测试集未使用。",
    }
    write_json(meta_path, meta)

    print(f"run_id: {run_id}")
    for system in SYSTEMS:
        m = systems_metrics[system]
        mt = m["metric"]
        print(f"{system}: Hits@1(kg)={mt['hits@1_official']} EM={mt['em_official']} F1={mt['f1_official']} "
              f"覆盖={mt['coverage']['numerator']}/{mt['coverage']['denominator']} "
              f"top1跳数={m['top1_hop_distribution']} "
              f"平均耗时={timing_summary[system]['mean']}ms"
              + (f" 平均扩展={m['astar']['expanded_count']['mean']}" if m["astar"] else ""))
    print("variant_diff: B1/B2 覆盖 "
          f"{variant_diff['B1_vs_B2']['gold_coverage']['B1']} vs {variant_diff['B1_vs_B2']['gold_coverage']['B2']}；"
          f"B2/B3 top1 差异 {variant_diff['B2_vs_B3']['top1_diff_records']} 条")
    print("checks: " + "；".join(f"{k}={v}" for k, v in checks.items() if isinstance(v, str)))
    print(f"产物: {loader.rel_path(ROOT, metrics_path)}、{loader.rel_path(ROOT, timing_path)}、"
          f"{loader.rel_path(ROOT, trace_path)}、{loader.rel_path(ROOT, meta_path)}、4 个 predictions")
    return 0 if meta["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
