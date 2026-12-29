#!/usr/bin/env python3
"""节点 5 端到端冒烟 + 首版指标（离线，OFFLINE=1）。

流程（对 data/smoke/dev_smoke20.jsonl 的 20 个 qid 逐条执行）：
  processed 记录 → 离线快照子图（1—2 跳，受节点/边上限约束）→ 候选子图 → 模板答案
  → 官方 evaluate.py kg 模式算 Hits@1/EM/F1，并用自实现归一化口径逐条对账。

产物：
  results/first_metrics.json             总体 Hits@1/EM/F1、逐条结果、候选预算、配置
  results/failure_cases.md               失败分类（无子图/cap 丢弃/截断/超 2 跳或在节点不在路径/排序错/其他）
  results/predictions_cuepath-v0_dev.jsonl  独立预测文件（表 9 字段 + latency）
  results/run_meta.json                  run_id、git_commit(null 登记)、data_version、快照哈希、配置、环境、seed、命令、errors、outputs、status

用法：
  OFFLINE=1 python3 src/pipeline/run_node5.py [--config configs/node5_smoke.json]
  bash scripts/run_node5_smoke.sh

金标隔离：预测链路只接收 qid / question_hi / gold_entities（loader.TaskInput）；
answer_qids / answer_labels 只在评价阶段读取，并在运行末尾做"删去答案字段后预测不变"的运行时校验。
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import evaluate as ev
import loader
import official_metrics
import subgraph as sg
import template_answer as ta

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TZ = timezone(timedelta(hours=8))
SCHEMA_VERSION = "1.1.0"
CODE_FILES = ["run_node5.py", "loader.py", "subgraph.py", "template_answer.py", "evaluate.py",
              "official_metrics.py"]
SCRIPT_FILES = [os.path.join("scripts", "run_node5_smoke.sh")]
ALLOWED_NORMALIZE = {"strip_upper", "none"}
ALLOWED_MULTI_ANSWER = {"any", "exact_set"}


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="milliseconds")


def code_fingerprint() -> tuple:
    """覆盖 src/pipeline/*.py 与入口脚本，返回 (sha256, 文件清单)。"""
    h = hashlib.sha256()
    here = os.path.dirname(os.path.abspath(__file__))
    files = []
    for name in CODE_FILES:
        path = os.path.join(here, name)
        with open(path, "rb") as f:
            h.update(name.encode("utf-8") + b"\0" + f.read() + b"\0")
        files.append(loader.rel_path(ROOT, path))
    for rel in SCRIPT_FILES:
        path = os.path.join(ROOT, rel)
        with open(path, "rb") as f:
            h.update(rel.encode("utf-8") + b"\0" + f.read() + b"\0")
        files.append(rel.replace(os.sep, "/"))
    return h.hexdigest(), files


def git_state() -> dict:
    try:
        commit = subprocess.run(
            ["git", "-C", ROOT, "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", ROOT, "status", "--porcelain"],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout.strip()
        return {"is_git_repo": True, "git_commit": commit, "worktree_dirty": bool(dirty)}
    except (subprocess.SubprocessError, OSError):
        return {
            "is_git_repo": False,
            "git_commit": None,
            "worktree_dirty": None,
            "note": "工作根不是 git 工作树（团队仓库仍为空占位），git_commit 登记为 null；"
                    "以 code_fingerprint_sha256（含入口脚本）+ config sha256 作为代码版本替代口径",
        }


def validate_config(config: dict) -> None:
    """校验被代码读取的开关取值，配置与实现不一致时直接失败（审查 S8）。"""
    sub = config["subgraph"]
    if sub.get("max_hops") != 2:
        raise ValueError("subgraph.max_hops 目前只实现 2")
    for key in ("dedup_seeds", "exclude_seed_from_candidates", "require_simple_path"):
        if not isinstance(sub.get(key), bool):
            raise ValueError(f"subgraph.{key} 必须为布尔值")
    if not isinstance(sub.get("max_edges"), int) or sub["max_edges"] <= 0:
        raise ValueError("subgraph.max_edges 必须为正整数（节点 5 起强制候选预算）")
    if not isinstance(sub.get("max_candidates"), int) or sub["max_candidates"] <= 0:
        raise ValueError("subgraph.max_candidates 必须为正整数")
    evaluation = config["evaluation"]
    if evaluation.get("normalize") not in ALLOWED_NORMALIZE:
        raise ValueError(f"evaluation.normalize 仅支持 {sorted(ALLOWED_NORMALIZE)}")
    if evaluation.get("multi_answer") not in ALLOWED_MULTI_ANSWER:
        raise ValueError(f"evaluation.multi_answer 仅支持 {sorted(ALLOWED_MULTI_ANSWER)}")
    if config["template_answer"]["weights"]["first_hop_match"] >= config["template_answer"]["weights"]["last_hop_match"]:
        raise ValueError("first_hop_match 必须小于 last_hop_match（多跳题优先 2 跳末跳）")


def load_context(config: dict):
    paths = {key: os.path.join(ROOT, value) for key, value in config["paths"].items()}
    processed = loader.index_by_qid(loader.read_jsonl(paths["processed"]), "processed")
    snapshot = loader.index_by_qid(loader.read_jsonl(paths["snapshot"]), "snapshot")
    smoke = loader.read_jsonl(paths["smoke"])
    manifest = loader.read_json(paths["manifest"])
    return paths, processed, snapshot, smoke, manifest


def predict(task: loader.TaskInput, snap: dict, cues, config: dict) -> dict:
    """纯预测：入参只有问题、给定实体与快照子图，不读任何金标字段。"""
    sub_cfg = config["subgraph"]
    seeds = [qid for qid in task.gold_entities if loader.is_qid(qid)]
    if sub_cfg["dedup_seeds"]:
        seeds = list(dict.fromkeys(seeds))
    triples = snap.get("triples") or []
    graph = sg.build_subgraph(
        triples,
        seeds,
        max_hops=sub_cfg["max_hops"],
        dedup_seeds=sub_cfg["dedup_seeds"],
        exclude_seed_from_candidates=sub_cfg["exclude_seed_from_candidates"],
        require_simple_path=sub_cfg["require_simple_path"],
        max_edges=sub_cfg["max_edges"],
        max_candidates=sub_cfg["max_candidates"],
    )
    active_cues = ta.match_cues(task.question_hi, cues)
    ranked = ta.rank(
        graph,
        active_cues,
        config["template_answer"]["weights"],
        multihop_first=config["template_answer"]["ranking"].get("multihop_first", True),
    )
    top = ranked[0] if ranked else None
    return {
        "seeds": seeds,
        "graph": graph,
        "ranked": ranked,
        "top": top,
        "active_cues": [cue.cue_id for cue in active_cues],
    }


def digest_prediction(pred: dict) -> str:
    """只把与答案/耗时无关的预测结果做摘要，用于确定性/泄漏校验。"""
    top = pred["top"]
    payload = {
        "seeds": pred["seeds"],
        "n_candidates": pred["graph"].n_candidates(),
        "edges_used": pred["graph"].edges_used,
        "active_cues": pred["active_cues"],
        "top": None if top is None else {
            "qid": top.candidate.qid,
            "score": top.score,
            "hop": top.candidate.hop,
            "support": top.candidate.support(),
            "paths": [[list(edge) for edge in path] for path in top.candidate.sorted_paths()[:3]],
        },
        "order": [r.candidate.qid for r in pred["ranked"][:10]],
    }
    return loader.sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def evaluate_item(task, record, snap, pred, labels, config, official_item) -> dict:
    """在预测完成后读取金标并给出逐条结果（金标只在这里出现）。"""
    evaluation = config["evaluation"]
    normalize = evaluation["normalize"]
    multi_answer = evaluation["multi_answer"]
    gold = record.get("answer_qids") or []
    gold_norm = ev.normalize_gold(gold, normalize)
    top = pred["top"]
    pred_qid = top.candidate.qid if top else None
    hit = ev.hit_at_1(pred_qid, gold, normalize=normalize, multi_answer=multi_answer)

    graph = pred["graph"]
    gold_set = set(gold_norm)
    gold_in_candidates = any(g in graph.candidates for g in gold_set)
    gold_cap_dropped = any(g in graph.dropped_candidates for g in gold_set)
    gold_rank = None
    if gold_in_candidates:
        for idx, item in enumerate(pred["ranked"], 1):
            if item.candidate.qid in gold_set:
                gold_rank = idx
                break

    nodes = set()
    seed_set = set(pred["seeds"])
    hop1_nodes = set()
    hop2_nodes = set()
    for s, p, o in (snap.get("triples") or []):
        nodes.add(s)
        nodes.add(o)
        if s in seed_set:
            hop1_nodes.add(o)
        else:
            hop2_nodes.add(o)
    gold_nodes = [g for g in gold_norm if g in nodes]

    failure = ev.classify_failure(
        hit=hit,
        subgraph_ok=bool(snap.get("triples")) and bool(pred["seeds"]),
        has_candidates=graph.n_candidates() > 0,
        gold_in_candidates=gold_in_candidates,
        gold_in_nodes=bool(gold_nodes),
        cap_dropped=gold_cap_dropped,
        truncated_by=snap.get("truncated_by"),
    )

    label_row = labels.get(pred_qid) if pred_qid else None
    label, label_lang = loader.pick_label(label_row, config["template_answer"]["label_langs"])
    answer_text = ta.render_answer(pred_qid, label, config["template_answer"]["answer_template"]) if pred_qid else None

    gold_labels = record.get("answer_labels") or {}
    gold_view = []
    for qid in gold:
        info = gold_labels.get(qid) or {}
        gold_view.append({"qid": qid, "label_en": info.get("en"), "label_hi": info.get("hi")})

    return {
        "qid": task.qid,
        "question_hi": task.question_hi,
        "seeds": pred["seeds"],
        "snapshot": {
            "triples": len(snap.get("triples") or []),
            "result_rows": snap.get("result_rows"),
            "truncated_by": snap.get("truncated_by"),
            "truncated": snap.get("truncated"),
            "neighbor_capped": snap.get("neighbor_capped"),
            "seed_qids": snap.get("seed_qids"),
        },
        "candidates": {
            "cap": graph.cap,
            "n_kept": graph.n_candidates(),
            "n_hop1": sum(1 for c in graph.candidates.values() if c.hop == 1),
            "n_hop2": graph.n_hop2_candidates(),
            "matched_cues": pred["active_cues"],
        },
        "prediction": {
            "qid": pred_qid,
            "label": label,
            "label_lang": label_lang,
            "answer_text": answer_text,
            "score": top.score if top else None,
            "hop": top.candidate.hop if top else None,
            "path_support": top.candidate.support() if top else 0,
            "two_hop_supported": top.two_hop_supported if top else False,
            "matched_cues": top.matched_cues if top else [],
            "evidence_paths": ta.evidence_payload(top, config["template_answer"]["max_evidence_paths"]) if top else [],
        },
        "gold": {
            "answer_qids": gold,
            "answers": gold_view,
        },
        "hit": hit,
        "metrics": {
            "hits1_official": official_item["hits1"] if official_item else None,
            "em_official": official_item["em"] if official_item else None,
            "f1_official": official_item["f1"] if official_item else None,
        },
        "gold_in_candidates": gold_in_candidates,
        "gold_dropped_by_cap": gold_cap_dropped,
        "gold_rank": gold_rank,
        "gold_evidence": {
            "as_node_in_triples": gold_nodes,
            "reachable_hop1": [g for g in gold_norm if g in hop1_nodes],
            "reachable_hop2": [g for g in gold_norm if g in hop2_nodes],
        },
        "failure_type": failure,
        "failure_label": ev.FAILURE_LABELS[failure],
    }


def fmt_paths(paths) -> str:
    out = []
    for path in paths:
        if not path:
            continue
        parts = [path[0]["from"]]
        for edge in path:
            parts.append(f"-{edge['predicate']}->")
            parts.append(edge["to"])
        out.append(" ".join(parts))
    return "；".join(out) if out else "（无）"


def build_failure_md(per_item, summary, run_id, config, budget) -> str:
    total = len(per_item)
    hits = sum(1 for i in per_item if i["hit"])
    lines = [
        "# 节点 5 首版失败用例分析（dev 冒烟 20 条）",
        "",
        f"- run_id：`{run_id}`",
        f"- 冒烟集：`{config['paths']['smoke']}`（种子 {config['seed']}）",
        f"- 主指标（官方 kg 口径）：Hits@1 = {hits}/{total}",
        f"- 候选预算：max_edges={budget['max_edges']}、max_candidates={budget['max_candidates']}；"
        f"受边上限影响 {budget['records_capped_edges']} 条、受候选上限影响 {budget['records_capped_candidates']} 条",
        "- 失败分类规则（互斥，按序归因）：命中 → 无子图 → 候选上限丢弃 → 快照截断 → 超出 2 跳或非 truthy → "
        "在节点集但不在路径 → 排序错 → 其他",
        "- 证据字段口径：`candidates.n_kept` 为 cap 后候选数；`truncated_by` 取自快照 2 跳截断四分类；"
        "`reachable_hop1/2` 为金标在快照子图中的最短可达跳数；`gold_rank` 为金标在完整候选排序中的名次。",
        "- 快照局限：离线快照只抓 `wdt:`（truthy）直接语句，不含限定符与引用型（`p:` / `ps:` / `pq:`）语句；"
        "金标路径若依赖非 truthy 语句或超过 2 跳，则在本快照下结构性不可达（与截断是两类问题）。",
        "",
        "## 失败分布",
        "",
        "| 类别 | 条数 | 占比 | 说明 |",
        "|---|---|---|---|",
    ]
    notes = {
        ev.FAIL_HIT: "预测 top1 命中金标",
        ev.FAIL_NO_SUBGRAPH: "快照无 triples 或无有效 seed，候选子图为空",
        ev.FAIL_CAP_DROPPED: "金标在 cap 前的候选集中，但被 max_candidates/max_edges 预算丢弃",
        ev.FAIL_POOL_EXCLUDED: "金标在 cap 后候选集中，但不存在 2 跳路径（被节点 7 的 depth=2 答案池排除）",
        ev.FAIL_TRUNCATED: "快照 truncated_by∈{rows,neighbors,both} 且金标不在候选集中",
        ev.FAIL_BEYOND_2HOP: "truncated_by=none 且金标完全不在三元组节点中（超出 2 跳或路径含非 truthy 语句）",
        ev.FAIL_IN_NODES_NOT_ON_PATH: "金标在节点集合中，但不存在 1—2 跳简单路径到达",
        ev.FAIL_RANKING: "金标在候选集中但未排到第 1",
        ev.FAIL_OTHER: "单条运行异常或数据缺字段等未归类问题",
    }
    for key in ev.FAILURE_ORDER:
        count = summary.get(key, 0)
        lines.append(f"| {ev.FAILURE_LABELS[key]} | {count} | {count / total:.0%} | {notes[key]} |")
    lines.append(f"| 命中 | {summary.get(ev.FAIL_HIT, 0)} | {summary.get(ev.FAIL_HIT, 0) / total:.0%} | {notes[ev.FAIL_HIT]} |")

    truncated_items = [i for i in per_item if i["failure_type"] == ev.FAIL_TRUNCATED]
    beyond_items = [i for i in per_item if i["failure_type"] == ev.FAIL_BEYOND_2HOP]
    lines += [
        "",
        f"- 截断类证据：{len(truncated_items)} 条的 `truncated_by` 分别为 "
        + ("、".join(f"{i['qid']}={i['snapshot']['truncated_by']}" for i in truncated_items) or "无"),
        f"- 非截断不可达证据：{len(beyond_items)} 条 `truncated_by=none`（1—2 跳邻域已完整展开）但金标不在三元组节点中："
        + ("、".join(f"{i['qid']}（triples={i['snapshot']['triples']}）" for i in beyond_items) or "无"),
    ]

    for key in ev.FAILURE_ORDER:
        items = [i for i in per_item if i["failure_type"] == key]
        lines += ["", f"## {ev.FAILURE_LABELS[key]}（{len(items)} 条）", ""]
        if not items:
            lines.append("无。")
            continue
        for item in items:
            top = item["prediction"]
            gold_names = "；".join(
                f"{g['qid']} {g['label_en'] or g['label_hi']}" if (g["label_en"] or g["label_hi"]) else g["qid"]
                for g in item["gold"]["answers"]
            )
            cap = item["candidates"]["cap"]
            lines += [
                f"### {item['qid']} — {item['question_hi']}",
                "",
                f"- 金标：{gold_names or '（无）'}",
                f"- 候选：cap 后 {cap['candidates_kept']}（cap 前 {cap['candidates_total']}，丢弃 {cap['candidates_dropped']}）；"
                f"边 {cap['edges_used']}/{cap['edges_total']}；seed：{', '.join(item['seeds']) or '（空）'}",
                f"- 快照：triples={item['snapshot']['triples']}，result_rows={item['snapshot']['result_rows']}，"
                f"truncated_by={item['snapshot']['truncated_by']}",
                f"- 金标可达性：候选集中={item['gold_in_candidates']}，被 cap 丢弃={item['gold_dropped_by_cap']}，"
                f"出现在三元组节点={item['gold_evidence']['as_node_in_triples'] or '无'}，"
                f"1 跳可达={item['gold_evidence']['reachable_hop1'] or '无'}，"
                f"2 跳可达={item['gold_evidence']['reachable_hop2'] or '无'}",
            ]
            if item["failure_type"] in (ev.FAIL_RANKING, ev.FAIL_CAP_DROPPED):
                lines += [
                    f"- 预测 top1：{top['qid']}（{top['label'] or '无标签'}），score={top['score']}，"
                    f"hop={top['hop']}，路径支持={top['path_support']}，2 跳末跳支持={top['two_hop_supported']}，"
                    f"命中线索={top['matched_cues'] or '无'}",
                    f"- top1 证据路径：{fmt_paths(top['evidence_paths'])}",
                    f"- 金标名次：{item['gold_rank']}",
                ]
            lines.append("")

    return "\n".join(lines) + "\n"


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


def main() -> int:
    parser = argparse.ArgumentParser(description="节点 5 端到端冒烟 + 首版 Hits@1/EM/F1")
    parser.add_argument("--config", default=os.path.join("configs", "node5_smoke.json"))
    args = parser.parse_args()

    started_at = now_iso()
    t0 = time.perf_counter()
    config_path = os.path.join(ROOT, args.config)
    config = loader.read_json(config_path)
    errors = []

    if os.environ.get("OFFLINE") != "1":
        print("错误：节点 5 规定离线运行，请设置 OFFLINE=1（例如 bash scripts/run_node5_smoke.sh）", file=sys.stderr)
        return 2
    if not config.get("offline"):
        print("错误：配置文件 offline 必须为 true", file=sys.stderr)
        return 2
    validate_config(config)

    paths, processed, snapshot, smoke, manifest = load_context(config)
    results_dir = paths["results_dir"]
    os.makedirs(results_dir, exist_ok=True)

    smoke_qids = [row["qid"] for row in smoke]
    if len(smoke_qids) != 20 or len(set(smoke_qids)) != 20:
        print(f"错误：冒烟集应为 20 条且 qid 唯一，实际 {len(smoke_qids)}/{len(set(smoke_qids))}", file=sys.stderr)
        return 1
    missing = [qid for qid in smoke_qids if qid not in processed or qid not in snapshot]
    if missing:
        print(f"错误：以下 qid 在 processed 或 snapshot 中缺失：{missing}", file=sys.stderr)
        return 1

    cues = ta.build_cues(config["template_answer"]["answer_cues"])

    # 第一遍：预测（只喂白名单字段），逐条捕获异常落到 other
    predictions = {}
    latencies = {}
    per_item_errors = {}
    for qid in smoke_qids:
        item_start = time.perf_counter()
        try:
            task = loader.build_task_input(processed[qid])
            predictions[qid] = predict(task, snapshot[qid], cues, config)
        except Exception as exc:  # 单条异常不终止全量，归入 other 并登记
            per_item_errors[qid] = f"{type(exc).__name__}: {exc}"
            errors.append({"qid": qid, "error": per_item_errors[qid]})
        latencies[qid] = round((time.perf_counter() - item_start) * 1000, 3)

    # 官方 kg 评价（Hits@1 / EM / F1）
    valid_qids = [qid for qid in smoke_qids if qid in predictions]
    official = official_metrics.run_official(
        paths["official_evaluate"],
        paths["official_dev"],
        {qid: (predictions[qid]["top"].candidate.qid if predictions[qid]["top"] else None) for qid in valid_qids},
        valid_qids,
    )
    official_by_qid = {row["qid"]: row for row in official.get("per_item", [])}

    needed = {pred["top"].candidate.qid for pred in predictions.values() if pred["top"]}
    for row in smoke:
        needed.update(row.get("answer_qids") or [])
    labels = loader.load_labels_for(paths["labels"], needed)

    per_item = []
    for qid in smoke_qids:
        if qid in per_item_errors:
            per_item.append({
                "qid": qid,
                "question_hi": processed[qid]["question_hi"],
                "seeds": [],
                "snapshot": {},
                "candidates": {"cap": {}, "n_kept": 0, "n_hop1": 0, "n_hop2": 0, "matched_cues": []},
                "prediction": {"qid": None, "label": None, "label_lang": None, "answer_text": None,
                               "score": None, "hop": None, "path_support": 0, "two_hop_supported": False,
                               "matched_cues": [], "evidence_paths": []},
                "gold": {"answer_qids": processed[qid].get("answer_qids") or [], "answers": []},
                "hit": False,
                "metrics": {"hits1_official": None, "em_official": None, "f1_official": None},
                "gold_in_candidates": False,
                "gold_dropped_by_cap": False,
                "gold_rank": None,
                "gold_evidence": {"as_node_in_triples": [], "reachable_hop1": [], "reachable_hop2": []},
                "failure_type": ev.FAIL_OTHER,
                "failure_label": ev.FAILURE_LABELS[ev.FAIL_OTHER],
                "error": per_item_errors[qid],
            })
            continue
        record = processed[qid]
        task = loader.build_task_input(record)
        per_item.append(evaluate_item(task, record, snapshot[qid], predictions[qid], labels, config,
                                      official_by_qid.get(qid)))

    # 校验 1：重复运行一致（重建预测并比较摘要）
    first_digests = {qid: digest_prediction(predictions[qid]) for qid in valid_qids}
    rerun_digests = {}
    for qid in valid_qids:
        task = loader.build_task_input(processed[qid])
        rerun_digests[qid] = digest_prediction(predict(task, snapshot[qid], cues, config))
    determinism_ok = rerun_digests == first_digests

    # 校验 2：金标泄漏（删去 answer 字段后预测不变）
    leak_ok = True
    for qid in valid_qids:
        sanitized = {k: v for k, v in processed[qid].items() if k not in ("answer_qids", "answer_labels")}
        task = loader.build_task_input(sanitized)
        if digest_prediction(predict(task, snapshot[qid], cues, config)) != first_digests[qid]:
            leak_ok = False
            break

    hits = sum(1 for item in per_item if item["hit"])
    total = len(per_item)
    summary = ev.summarize(per_item)
    coverage = sum(1 for item in per_item if item["gold_in_candidates"])

    # 官方 vs 自实现对账
    mismatches = [item["qid"] for item in per_item
                  if official_by_qid.get(item["qid"]) and bool(official_by_qid[item["qid"]]["hits1"]) != item["hit"]]
    official_ok = bool(official.get("available")) and not mismatches

    # 线索覆盖（S2）
    cue_items = [i for i in per_item if i["candidates"].get("matched_cues")]
    nocue_items = [i for i in per_item if not i["candidates"].get("matched_cues")]

    # 候选预算汇总（M2）
    budget = {
        "max_edges": config["subgraph"]["max_edges"],
        "max_candidates": config["subgraph"]["max_candidates"],
        "records_capped_edges": sum(1 for i in per_item if i["candidates"].get("cap") and
                                    i["candidates"]["cap"]["edges_dropped"] > 0),
        "records_capped_candidates": sum(1 for i in per_item if i["candidates"].get("cap") and
                                         i["candidates"]["cap"]["candidates_dropped"] > 0),
        "gold_dropped_by_cap": [i["qid"] for i in per_item if i["gold_dropped_by_cap"]],
        "edges_total_sum": sum(i["candidates"].get("cap", {}).get("edges_total", 0) for i in per_item),
        "edges_used_sum": sum(i["candidates"].get("cap", {}).get("edges_used", 0) for i in per_item),
        "candidates_total_sum": sum(i["candidates"].get("cap", {}).get("candidates_total", 0) for i in per_item),
        "candidates_kept_sum": sum(i["candidates"].get("cap", {}).get("candidates_kept", 0) for i in per_item),
        "note": config["subgraph"]["cap_note"],
    }

    manifest_sha = loader.sha256_file(paths["manifest"])
    smoke_sha = loader.sha256_file(paths["smoke"])
    processed_sha = loader.sha256_file(paths["processed"])
    config_sha = loader.sha256_file(config_path)
    labels_sha = loader.sha256_file(paths["labels"])
    dev_sha = loader.sha256_file(paths["snapshot"])
    fingerprint, fingerprint_files = code_fingerprint()
    run_date = datetime.now(TZ).strftime("%Y%m%d")
    run_id = f"n5-{run_date}-{config['system_id']}-" + hashlib.sha256(
        "|".join([SCHEMA_VERSION, config_sha, smoke_sha, manifest_sha, processed_sha, labels_sha,
                  dev_sha, fingerprint]).encode("utf-8")
    ).hexdigest()[:12]

    official_agg = official.get("aggregate") or {}
    metrics = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "node": 5,
        "stage": "smoke_end_to_end_first_metrics",
        "dataset": {
            "smoke_file": config["paths"]["smoke"],
            "smoke_sha256": smoke_sha,
            "records": total,
            "split": "dev",
            "seed": config["seed"],
            "processed_file": config["paths"]["processed"],
            "processed_sha256": processed_sha,
            "snapshot_file": config["paths"]["snapshot"],
            "snapshot_sha256": dev_sha,
            "manifest_sha256": manifest_sha,
            "labels_sha256": labels_sha,
        },
        "metric": {
            "name": "Hits@1",
            "mode": "kg",
            "source": "official data/raw/mintaka/evaluate.py（calculate_h1 / calculate_em / calculate_f1，kg 模式）",
            "source_sha256": loader.sha256_file(paths["official_evaluate"]),
            "official_command": official.get("command"),
            "official_available": bool(official.get("available")),
            "official": {
                "hits@1": official_agg.get("hits@1"),
                "em": official_agg.get("em"),
                "f1": official_agg.get("f1"),
                "n": official_agg.get("n"),
                "stdout": (official.get("stdout") or "").strip(),
                "per_item_consistent": official.get("consistent"),
            },
            "self_implemented": {
                "name": "Hits@1",
                "normalize": config["evaluation"]["normalize"],
                "multi_answer": config["evaluation"]["multi_answer"],
                "numerator": hits,
                "denominator": total,
                "value": round(hits / total, 6),
            },
            "reconciliation": {
                "metric": "Hits@1",
                "agreement": not mismatches,
                "mismatches": mismatches,
                "note": "官方 kg 口径（精确 QID 列表匹配）与自实现 strip_upper 归一化口径逐条比对",
            },
            "hits@1": official_agg.get("hits@1"),
            "em": official_agg.get("em"),
            "f1": official_agg.get("f1"),
            "numerator": hits,
            "denominator": total,
            "value": round(hits / total, 6),
            "candidate_coverage": {
                "definition": "金标 QID 出现在 cap 后候选集中的样本比例（Hits@1 的结构上限）",
                "numerator": coverage,
                "denominator": total,
                "value": round(coverage / total, 6),
            },
            "cue_coverage": {
                "definition": "问题命中至少一条关系线索的样本比例；另报有/无线索两组命中率",
                "matched": len(cue_items),
                "value": round(len(cue_items) / total, 6),
                "hit_rate_with_cue": round(sum(1 for i in cue_items if i["hit"]) / len(cue_items), 6) if cue_items else None,
                "hit_rate_without_cue": round(sum(1 for i in nocue_items if i["hit"]) / len(nocue_items), 6) if nocue_items else None,
            },
        },
        "candidate_budget": budget,
        "failure_summary": summary,
        "config": config,
        "per_item": per_item,
        "notes": [
            "主指标由官方 evaluate.py kg 模式计算，自实现归一化 Hits@1 仅用于对账；两者不一致时 reconciliation.agreement=false。",
            "候选子图受 max_edges / max_candidates 预算约束，该 cap 供节点 6 的 B1/B2/P1/Full 复用。",
            "答案 QID 只在评价阶段读取，未进入候选生成与排序。",
            "predictions_*.jsonl 含逐条 latency，重复运行仅该字段可不同。",
        ],
    }

    metrics_path = os.path.join(ROOT, config["outputs"]["metrics"])
    failures_path = os.path.join(ROOT, config["outputs"]["failures"])
    predictions_path = os.path.join(ROOT, config["outputs"]["predictions"])
    meta_path = os.path.join(ROOT, config["outputs"]["run_meta"])

    write_json(metrics_path, metrics)
    write_text(failures_path, build_failure_md(per_item, summary, run_id, config, budget))

    # 独立预测文件（表 9 字段）
    pred_rows = []
    for item in per_item:
        pred = item["prediction"]
        pred_rows.append({
            "qid": item["qid"],
            "system": config["system_id"],
            "pred_qid": pred["qid"],
            "pred_label": pred["label"],
            "answer_text": pred["answer_text"],
            "evidence_path": pred["evidence_paths"][0] if pred["evidence_paths"] else None,
            "raw_score": pred["score"],
            "calibrated_conf": None,
            "abstained": False,
            "latency_ms": latencies.get(item["qid"]),
            "hop": pred["hop"],
            "path_support": pred["path_support"],
            "matched_cues": pred["matched_cues"],
        })
    write_jsonl(predictions_path, pred_rows)

    outputs = []
    for path in (metrics_path, failures_path, predictions_path):
        outputs.append({
            "path": loader.rel_path(ROOT, path),
            "sha256": loader.sha256_file(path),
            "bytes": os.path.getsize(path),
        })

    duration_ms = int((time.perf_counter() - t0) * 1000)
    splits = manifest.get("splits", {})
    git_info = {**git_state(), "code_fingerprint_sha256": fingerprint, "fingerprint_files": fingerprint_files}
    env = {
        "python": sys.version.split()[0],
        "implementation": sys.implementation.name,
        "platform": sys.platform,
        "cwd_relative_to_root": os.path.relpath(os.getcwd(), ROOT),
        "env_OFFLINE": os.environ.get("OFFLINE"),
        "env_PYTHONHASHSEED": os.environ.get("PYTHONHASHSEED"),
        "network_used": False,
    }
    for package in ("pandas", "regex"):
        try:
            module = __import__(package)
            env[package] = getattr(module, "__version__", "unknown")
        except ImportError:
            env[package] = None

    meta = {
        "run_id": run_id,
        "node": 5,
        "status": "success" if (determinism_ok and leak_ok and official_ok) else "failed_checks",
        "started_at": started_at,
        "finished_at": now_iso(),
        "duration_ms": duration_ms,
        "offline": True,
        "git_commit": git_info["git_commit"],
        "git": git_info,
        "command": {
            "argv": [os.path.basename(sys.executable)] + sys.argv,
            "env": {k: os.environ.get(k) for k in ("OFFLINE", "PYTHONHASHSEED", "PYTHONIOENCODING")},
        },
        "errors": errors,
        "data_version": {
            "manifest_version": manifest.get("manifest_version"),
            "index_id": (manifest.get("source") or {}).get("index_id"),
            "data_version": manifest.get("data_version"),
            "snapshot_splits": {
                name: {"file": info.get("file"), "records": info.get("records"),
                       "sha256": info.get("sha256"), "bytes": info.get("bytes")}
                for name, info in splits.items()
            },
            "manifest_sha256": manifest_sha,
            "labels_sha256": labels_sha,
            "smoke_sha256": smoke_sha,
            "processed_sha256": processed_sha,
        },
        "snapshot_hashes": {
            "manifest": manifest_sha,
            "labels": labels_sha,
            "dev": dev_sha,
            "test": (splits.get("test") or {}).get("sha256"),
            "train": (splits.get("train") or {}).get("sha256"),
        },
        "config": {"path": args.config, "sha256": config_sha, "body": config},
        "config_sha256": config_sha,
        "candidate_budget": budget,
        "environment": env,
        "seed": config["seed"],
        "counts": {"records_expected": 20, "records_run": total, "hits": hits,
                   "failures": total - hits, "errors": len(errors)},
        "checks": {
            "determinism": "pass" if determinism_ok else "fail",
            "determinism_method": "同进程内重建全部预测并比较摘要（seed/边数/候选数/排序前 10/证据路径）",
            "answer_leak": "pass" if leak_ok else "fail",
            "answer_leak_method": "删去 processed 记录的 answer_qids/answer_labels 后重算，预测摘要必须完全一致",
            "official_metrics": "pass" if official.get("available") else f"unavailable: {official.get('error')}",
            "official_vs_self": "pass" if not mismatches else f"fail: {mismatches}",
            "official_internal_consistency": "pass" if official.get("consistent") else "fail",
        },
        "outputs": outputs,
        "note": "run_meta 自身不纳入 outputs 哈希；first_metrics.json 与 failure_cases.md 不含时间戳，"
                "同代码同数据重复运行应逐字节一致；predictions jsonl 仅 latency_ms 可随运行变化。",
    }
    write_json(meta_path, meta)

    print(f"run_id: {run_id}")
    print(f"官方 kg: Hits@1={official_agg.get('hits@1')} EM={official_agg.get('em')} F1={official_agg.get('f1')}"
          f"（n={official_agg.get('n')}）")
    print(f"自实现 Hits@1: {hits}/{total} = {hits / total:.2%}（候选覆盖 {coverage}/{total}，"
          f"线索覆盖 {len(cue_items)}/{total}）")
    print("失败分布: " + "，".join(f"{ev.FAILURE_LABELS[k]} {summary[k]}" for k in ev.FAILURE_ORDER))
    print(f"候选预算: max_edges={budget['max_edges']}（影响 {budget['records_capped_edges']} 条），"
          f"max_candidates={budget['max_candidates']}（影响 {budget['records_capped_candidates']} 条）")
    print(f"耗时: {duration_ms} ms；确定性 {'pass' if determinism_ok else 'FAIL'}；"
          f"金标隔离 {'pass' if leak_ok else 'FAIL'}；官方对账 {'pass' if not mismatches else 'FAIL'}")
    print(f"产物: {loader.rel_path(ROOT, metrics_path)}、{loader.rel_path(ROOT, failures_path)}、"
          f"{loader.rel_path(ROOT, predictions_path)}、{loader.rel_path(ROOT, meta_path)}")
    return 0 if (determinism_ok and leak_ok and official_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
