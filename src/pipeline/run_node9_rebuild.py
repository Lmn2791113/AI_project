#!/usr/bin/env python3
"""节点 9 产物重建（复查 M1、S1—S5）：只复用现有 predictions，不重新评价 test。

输入（全部已存在）：
  results/predictions_{b0,b1,b2,b3,p1,full,abl1,abl2}_test.jsonl
  results/node9_metrics.json、node9_bootstrap.json、node9_efficiency.json、node9_run_meta.json
  results/node9_abl1_calibration_model.json
  data/processed 的 test 金标（仅用于核对命中集合，不重跑模型、不调参）

输出：
  node9_bootstrap.json   补 qid_order_sha256 / qid_count（原 1,000 次 CI 数值不变）
  node9_efficiency.json  区分 process.peak_rss_kb 与 systems.*.inference_rss_peak_kb，注明 latency max 离群
  node9_metrics.json     补 Abl-1 模型哈希、test 台账、Abl-1 vs B3 差异、新 efficiency 结构
  node9_run_meta.json    补 abl1 模型哈希、台账路径、rebuild 记录与 outputs 哈希
  node9_main_table.md     M1 文案 + Abl-1/B3 9/220 差异
  node9_summary.md        全 8 组显著性表（含 B3 vs Full 等）+ M1/S3 文案
  node9_test_run_ledger.json  为已完成的一次 test 评价补录台账

本脚本不调用官方评价脚本、不做任何模型推理，因此不会产生第二次 test 评价。
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import evaluate as ev
import loader
import run_node7
import run_node9

ROOT = run_node7.ROOT
SYSTEMS = run_node9.SYSTEMS
TZ = run_node7.TZ
LATENCY_NOTE = "max 可能为冷启动/GC 离群，汇报以 mean/median/p95 为主"


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="milliseconds")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str, payload) -> None:
    run_node7.write_json(path, payload)


def write_text(path: str, text: str) -> None:
    run_node7.write_text(path, text)


def pred_key(system: str) -> str:
    return system.lower().replace("-", "")


def load_predictions(results_dir: str, split: str) -> dict:
    out = {}
    for system in SYSTEMS:
        path = os.path.join(results_dir, f"predictions_{pred_key(system)}_{split}.jsonl")
        rows = loader.read_jsonl(path)
        by_qid = {row["qid"]: row for row in rows}
        if len(rows) != len(by_qid):
            raise RuntimeError(f"{path} 存在重复 qid")
        if any(row.get("system") != system for row in rows):
            raise RuntimeError(f"{path} 的 system 字段与 {system} 不一致")
        out[system] = by_qid
    qids = sorted(out["B0"])
    for system in SYSTEMS:
        if sorted(out[system]) != qids:
            raise RuntimeError(f"{system} 的 qid 集合与其他系统不一致")
    return out, qids


def hit_sets(predictions: dict, qids, processed: dict, normalize: str, multi_answer: str) -> dict:
    out = {}
    for system in SYSTEMS:
        out[system] = {q for q in qids
                       if ev.hit_at_1(predictions[system][q].get("pred_qid"),
                                      (processed[q].get("answer_qids") or []),
                                      normalize=normalize, multi_answer=multi_answer)}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="节点 9 产物重建：复用现有 predictions，不重新评价 test")
    parser.add_argument("--config", default=os.path.join("configs", "node9_test.json"))
    parser.add_argument("--split", default="test", choices=["test"])
    args = parser.parse_args()

    config_path = os.path.join(ROOT, args.config)
    config = read_json(config_path)
    paths = {k: os.path.join(ROOT, v) for k, v in config["paths"].items()}
    results_dir = paths["results_dir"]
    split = args.split
    if split != "test":
        raise RuntimeError("本脚本只重建 test 产物")

    metrics_path = os.path.join(results_dir, config["outputs"]["metrics"])
    boot_path = os.path.join(results_dir, config["outputs"]["bootstrap"])
    eff_path = os.path.join(results_dir, config["outputs"]["efficiency"])
    meta_path = os.path.join(results_dir, config["outputs"]["run_meta"])
    table_path = os.path.join(results_dir, config["outputs"]["main_table"])
    summary_path = os.path.join(results_dir, config["outputs"]["summary"])
    abl1_model_path = os.path.join(results_dir, config["outputs"]["abl1_model"])
    ledger_path = os.path.join(results_dir, "node9_test_run_ledger.json")

    metrics = read_json(metrics_path)
    boot_old = read_json(boot_path)
    eff_old = read_json(eff_path)
    meta_old = read_json(meta_path)

    # 1) 现有 predictions：不重跑模型
    predictions, qids = load_predictions(results_dir, split)
    n = len(qids)
    if n != metrics["records"]:
        raise RuntimeError(f"predictions 行数 {n} 与 metrics.records {metrics['records']} 不一致")

    processed = loader.index_by_qid(loader.read_jsonl(paths["test_processed"]), "test_processed")
    node7_config = read_json(paths["systems_config"])
    normalize = node7_config["evaluation"]["normalize"]
    multi_answer = node7_config["evaluation"]["multi_answer"]
    hits = hit_sets(predictions, qids, processed, normalize, multi_answer)
    for system in SYSTEMS:
        expect = round(metrics["aggregates"][system]["hits@1"] * n)
        if len(hits[system]) != expect:
            raise RuntimeError(f"{system} 本地命中数 {len(hits[system])} 与官方 Hits@1 对应 {expect} 不一致")

    diff_qids = [q for q in qids
                 if predictions["Abl-1"][q].get("pred_qid") != predictions["B3"][q].get("pred_qid")]
    diff_on_hit = [q for q in diff_qids if q in hits["Abl-1"] or q in hits["B3"]]
    if diff_on_hit:
        raise RuntimeError(f"Abl-1 与 B3 的差异样本含命中项，与 9/220 非命中互换说明冲突: {diff_on_hit}")
    if hits["Abl-1"] != hits["B3"]:
        raise RuntimeError("Abl-1 与 B3 命中集合不一致，不能写“指标相同”")

    # 2) bootstrap：只补 qid 顺序指纹，CI 数值完全不改
    boot = {
        "n_resamples": boot_old["n_resamples"], "seed": boot_old["seed"], "ci": boot_old["ci"],
        "method": boot_old["method"], "paired_by": boot_old["paired_by"],
        "qid_order_sha256": sha256_text("\n".join(qids)), "qid_count": n,
        "systems": boot_old["systems"], "pairs": boot_old["pairs"],
    }
    if len(boot["pairs"]) < 6:
        raise RuntimeError(f"bootstrap.pairs 只有 {len(boot['pairs'])} 组，少于要求的 6 组")

    # 3) efficiency：进程峰值 vs 推理采样峰值，latency max 离群说明
    process = metrics["efficiency"]["process"]
    eff_systems = {}
    for system in SYSTEMS:
        entry = dict(eff_old["systems"][system])
        rss = entry.pop("max_rss_kb_sampled", None)
        if rss is None:
            rss = entry.pop("inference_rss_peak_kb", None)
        entry["latency_ms"] = {**entry["latency_ms"], "note": LATENCY_NOTE}
        entry["inference_rss_peak_kb"] = rss
        eff_systems[system] = entry
    eff_notes = {
        "rss": "process.peak_rss_kb 为进程峰值（ru_maxrss）；systems.*.inference_rss_peak_kb 为逐条推理后 "
               "VmRSS 采样峰值，二者口径不同，不可直接比较",
        "latency": LATENCY_NOTE,
    }
    eff_new = {"split": split, "systems": eff_systems, "process": process, "notes": eff_notes,
               "offsets": eff_old["offsets"]}

    # 4) metrics：补哈希、台账、差异说明与新 efficiency 结构
    abl1_sha = loader.sha256_file(abl1_model_path)
    metrics["bootstrap"] = boot
    metrics["efficiency"] = {"systems": eff_systems, "process": process, "notes": eff_notes}
    metrics.setdefault("abl1", {})["model_sha256"] = abl1_sha
    metrics["abl1"]["model"] = loader.rel_path(ROOT, abl1_model_path)
    metrics["abl1_vs_b3"] = {
        "records": n, "pred_diff_count": len(diff_qids), "pred_diff_qids": diff_qids,
        "diff_on_hit_count": len(diff_on_hit),
        "hit_sets_identical": hits["Abl-1"] == hits["B3"], "hit_count": len(hits["Abl-1"]),
        "note": "同池、无 A*、B3 排序 + 两特征；差异均为非命中互换，Abl-1 相对 Full 的 +1.8pp "
                "是排序与特征的组合效应，不可单独归因路径特征",
    }
    metrics["run_meta"].update({
        "abl1_model_sha256": abl1_sha, "test_run_count": 1,
        "test_run_ledger": loader.rel_path(ROOT, ledger_path),
        "bootstrap_qid_order_sha256": boot["qid_order_sha256"],
    })
    abl1_note = ("Abl-1 与 B3 仅 9/220 条预测不同且均为非命中互换；Abl-1 相对 Full 的 +1.8pp 是"
                 "“B3 排序 + 仅两特征校准”的组合效应，不可单独归因路径特征。")
    if abl1_note not in metrics["notes"]:
        metrics["notes"].append(abl1_note)
    rebuild_note = ("主表、摘要、bootstrap 与效率文件由 run_node9_rebuild.py 复用现有 predictions 重建；"
                    "未重新运行任何系统的 test 评价。")
    if rebuild_note not in metrics["notes"]:
        metrics["notes"].append(rebuild_note)
    metrics["rebuild"] = {
        "at": now_iso(), "script": "src/pipeline/run_node9_rebuild.py",
        "source_run_id": meta_old["run_id"], "predictions_reused": True,
        "test_reevaluated": False,
    }

    # 5) 主表与摘要（与 run_node9.py 共用同一渲染函数）
    eff_local = {**eff_systems, "process": process, "notes": eff_notes}
    operating = metrics["operating_point_feasible"]
    full_tau = metrics["full_frozen"]["tau"]
    write_text(table_path, run_node9.render_main_table(
        split, n, boot, metrics["coverage"], metrics["calibration"], eff_local,
        diff_qids, hits["Abl-1"], hits["B3"]))
    write_text(summary_path, run_node9.render_summary(
        split, n, boot, metrics["coverage"], metrics["calibration"], eff_local,
        diff_qids, hits["Abl-1"], hits["B3"], full_tau,
        operating["Full"], operating["Abl-1"]))

    write_json(boot_path, boot)
    write_json(eff_path, eff_new)
    write_json(metrics_path, metrics)

    # 6) S1 台账补录：为已完成的一次 test 评价补一条记录（不新增评价）
    if os.path.exists(ledger_path):
        ledger = read_json(ledger_path)
        if ledger.get("entries"):
            print(f"台账已存在 {len(ledger['entries'])} 条记录，跳过补录：{loader.rel_path(ROOT, ledger_path)}")
        else:
            ledger = {"entries": [], "note": "S1 台账：二次评价必须显式 --allow-rerun"}
    else:
        ledger = {"entries": [],
                  "note": "S1 台账：二次 test 评价必须显式 --allow-rerun，并追加 test_run_count=2；禁止静默重跑"}
    if not ledger["entries"]:
        ledger["entries"].append({
            "test_run_count": 1, "run_id": meta_old["run_id"], "git_commit": meta_old["git_commit"],
            "started_at": meta_old["started_at"], "finished_at": meta_old["finished_at"],
            "records": meta_old["counts"]["records"], "systems": meta_old["counts"]["systems"],
            "allow_rerun": False,
            "source": "backfill：按 node9_run_meta.json 补录，未重新评价 test",
        })
        write_json(ledger_path, ledger)

    # 7) run_meta：补哈希、台账、rebuild 记录，并刷新 outputs 哈希
    meta = meta_old
    meta["abl1_model"] = {"path": loader.rel_path(ROOT, abl1_model_path), "sha256": abl1_sha,
                          "tau": metrics["abl1"]["tau"]}
    meta["test_run_count"] = 1
    meta["test_run_ledger"] = loader.rel_path(ROOT, ledger_path)
    meta["rebuild"] = {
        "at": metrics["rebuild"]["at"], "script": "src/pipeline/run_node9_rebuild.py",
        "source_run_id": meta_old["run_id"], "predictions_reused": True,
        "test_reevaluated": False,
        "regenerated": [loader.rel_path(ROOT, p) for p in
                        (metrics_path, boot_path, eff_path, table_path, summary_path)],
    }
    seen = set()
    meta_rel = loader.rel_path(ROOT, meta_path)
    outputs = []
    for entry in meta.get("outputs", []):
        path = os.path.join(ROOT, entry["path"])
        if entry["path"] == meta_rel or not os.path.exists(path) or entry["path"] in seen:
            continue
        seen.add(entry["path"])
        outputs.append({"path": entry["path"], "sha256": loader.sha256_file(path),
                        "bytes": os.path.getsize(path)})
    for path in (metrics_path, boot_path, eff_path, table_path, summary_path, ledger_path):
        rel = loader.rel_path(ROOT, path)
        if rel in seen or not os.path.exists(path):
            continue
        seen.add(rel)
        outputs.append({"path": rel, "sha256": loader.sha256_file(path), "bytes": os.path.getsize(path)})
    meta["outputs"] = outputs
    write_json(meta_path, meta)

    print(f"rebuild 完成（未重新评价 test）：run_id={meta['run_id']} n={n}")
    print(f"Abl-1 vs B3 预测差异：{len(diff_qids)}/{n}，命中集合相同={hits['Abl-1'] == hits['B3']}"
          f"（各 {len(hits['Abl-1'])} 条），差异落在命中内={len(diff_on_hit)}")
    print(f"bootstrap 组数={len(boot['pairs'])}，qid_order_sha256={boot['qid_order_sha256']}")
    print("输出：", ", ".join(loader.rel_path(ROOT, p) for p in
                          (metrics_path, boot_path, eff_path, table_path, summary_path,
                           meta_path, ledger_path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
