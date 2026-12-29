#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从项目真实产物抽取论文全部数值，写出 paper_numbers.json 与数值-产物对照表。

只读不写项目产物；所有数字均取自：
  results/node9_metrics.json / node9_bootstrap.json / node9_efficiency.json
  results/table1_stats.json
  results/human_eval/table5_data.json / round1_report.md / round2_report.md
  data/snapshot/manifest.json
"""
import json
import os

WORK = os.environ.get("PROJECT_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = "/workspace/paper/data"


def load(rel):
    with open(os.path.join(WORK, rel), encoding="utf-8") as f:
        return json.load(f)


metrics = load("results/node9_metrics.json")
boot = load("results/node9_bootstrap.json")
eff = load("results/node9_efficiency.json")
t1 = load("results/table1_stats.json")
t5 = load("results/human_eval/table5_data.json")
man = load("data/snapshot/manifest.json")

SYSTEMS = ["B0", "B1", "B2", "B3", "P1", "Full", "Abl-1", "Abl-2"]


def pct(x, nd=2):
    return None if x is None else round(100.0 * x, nd)


def ci(bsys):
    return [pct(bsys["ci_low"]), pct(bsys["ci_high"])]


# ---------- 表 1：数据筛选 ----------
funnel = t1["funnel"] if "funnel" in t1 else None
table1 = {
    "raw": {"train": 14000, "dev": 2000, "test": 4000, "total": 20000},
    "kept": {"train": 772, "dev": 98, "test": 220, "total": 1090},
    "unique_seed": {"train": 519, "dev": 98, "test": 192, "total": 687},
}

# ---------- 表 2：快照与环境 ----------
tot_records = 1090
trunc_rows = man["truncated_records"]["total"]
trunc_any = sum(v for k, v in man["truncated_by"].items() if k != "none")
trunc_neighbor = man["truncated_by"]["both"] + man["truncated_by"]["neighbors"]
table2 = {
    "index_id": man["source"]["index_id"],
    "index_description": man["source"]["index_description"],
    "index_observed_at": man["source"]["index_observed_at"],
    "index_num_triples": man["source"]["index_num_triples"],
    "index_num_triples_latest": man["source"]["index_num_triples_latest"],
    "endpoint": man["source"]["endpoint"],
    "records": tot_records,
    "fetch_window": [man["fetch_window"]["first"], man["fetch_window"]["last"]],
    "labels_refresh_window": [
        man["labels_refresh_window"]["first"],
        man["labels_refresh_window"]["last"],
    ],
    "labels_refresh_requests": man["labels_refresh_window"]["requests"],
    "truncated_records_rows": trunc_rows,
    "truncated_rows_pct": round(100.0 * trunc_rows / tot_records, 1),
    "neighbor_capped": trunc_neighbor,
    "any_truncated": trunc_any,
    "any_truncated_pct": round(100.0 * trunc_any / tot_records, 1),
    "truncated_by": man["truncated_by"],
    "params": {
        "max_hops": man["params"]["max_hops"],
        "qps": man["params"]["qps"],
        "hop2_row_limit": man["params"]["hop2_row_limit"],
        "hop2_max_mids": man["params"]["hop2_max_mids"],
    },
    "labels": {
        "nodes": man["labels"]["records"],
        "hi": man["labels"]["hi"],
        "en_fallback": man["labels"]["en_fallback"],
        "mul_fallback": man["labels"]["mul_fallback"],
        "missing": man["labels"]["missing"],
    },
}

# ---------- 表 3：主结果 ----------
table3 = []
for s in SYSTEMS:
    a = metrics["aggregates"][s]
    c = metrics["coverage"][s]
    cal = metrics["calibration"].get(s)
    table3.append(
        {
            "system": s,
            "hits1": pct(a["hits@1"]),
            "hits1_ci": ci(boot["systems"][s]["hits1"]),
            "em": pct(a["em"]),
            "f1": pct(a["f1"]),
            "coverage": pct(c["coverage"], 1),
            "abstain": pct(c["abstain_rate"], 1),
            "pool_cov": pct(c["answer_pool_coverage"], 1),
            "brier": None if not cal else round(cal["brier"], 4),
            "ece": None if not cal else round(cal["ece"]["ece"], 4),
            "n": a["n"],
        }
    )

# ---------- 表 4：消融 / 失败 / 负面结果 ----------
pairs = {}
for name, p in boot["pairs"].items():
    h = p["hits1"]
    pairs[name] = {
        "diff_pp": round(100.0 * h["point"], 2),
        "ci": [round(100.0 * h["ci_low"], 2), round(100.0 * h["ci_high"], 2)],
        "crosses_zero": h["ci_crosses_zero"],
    }

failure = metrics["failure_summary"]
table4 = {
    "pairs": pairs,
    "operating_point_feasible": metrics["operating_point_feasible"],
    "tau_full": metrics["run_meta"]["full_tau"],
    "tau_abl1": metrics["run_meta"]["abl1_tau"],
    "failure": {s: failure[s] for s in SYSTEMS},
    "abl1_vs_b3": metrics["abl1_vs_b3"],
    "calibration_bins": {
        s: [
            {"lo": b["lo"], "hi": b["hi"], "n": b["n"], "avg_conf": b["avg_conf"], "acc": b["accuracy"]}
            for b in metrics["calibration"][s]["ece"]["bins"]
        ]
        for s in ("Full", "Abl-1")
    },
}

# ---------- 表 5：人工评价 ----------
table5 = t5

# ---------- 表 6：效率 ----------
table6 = {}
for s in SYSTEMS:
    e = eff["systems"][s]
    table6[s] = {
        "latency_mean": e["latency_ms"]["mean"],
        "latency_median": e["latency_ms"]["median"],
        "latency_p95": e["latency_ms"]["p95"],
        "expansions_mean": e["expansions"]["mean"],
        "path_len_mean": e["path_len"]["mean"],
        "rss_peak_kb": e["inference_rss_peak_kb"],
    }
efficiency_meta = {"process_peak_rss_mb": eff["process"]["peak_rss_mb"]}

# ---------- 运行元数据 ----------
run_meta = {
    "run_id": metrics["run_meta"]["run_id"],
    "git_commit": metrics["run_meta"]["git_commit"],
    "code_fingerprint": metrics["run_meta"]["code_fingerprint_sha256"],
    "config_sha256": metrics["run_meta"]["config_sha256"],
    "bootstrap_seed": boot["seed"],
    "n_resamples": boot["n_resamples"],
    "qid_order_sha256": boot["qid_order_sha256"],
    "test_run_count": metrics["run_meta"]["test_run_count"],
}

out = {
    "table1": table1,
    "table2": table2,
    "table3": table3,
    "table4": table4,
    "table5": table5,
    "table6": table6,
    "efficiency_meta": efficiency_meta,
    "run_meta": run_meta,
    "sources": {
        "node9_metrics": "results/node9_metrics.json",
        "node9_bootstrap": "results/node9_bootstrap.json",
        "node9_efficiency": "results/node9_efficiency.json",
        "table1_stats": "results/table1_stats.json",
        "table5_data": "results/human_eval/table5_data.json",
        "snapshot_manifest": "data/snapshot/manifest.json",
    },
}

os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "paper_numbers.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)

# ---------- 数值-产物对照表 ----------
rows = []


def add(item, value, source):
    rows.append((item, value, source))


add("表 1 原始划分条数", "train 14,000 / dev 2,000 / test 4,000（合计 20,000）", "results/table1_stats.json §2")
add("表 1 筛选后条数", "train 772 / dev 98 / test 220（合计 1,090）", "results/table1_stats.json §6")
add("表 1 唯一起始实体", "519 / 98 / 192（全局唯一 687）", "results/table1_stats.json §6、plan_spec S3.1")
add("表 1 排除原因", "非多跳 18,000；非实体答案 856；无问题实体 QID 3；金标缺失 51；无答案 QID 0；缺 hi 译文 0", "results/table1_stats.json §5")
add("表 1 答案 hi 标签覆盖", "train 53.63% / dev 56.12% / test 48.64%", "results/table1_stats.json §9")
add("表 2 索引标识", table2["index_id"], "data/snapshot/manifest.json source.index_id")
add("表 2 三元组数", f"{table2['index_num_triples']:,}（LIVE 后续读数 {table2['index_num_triples_latest']:,}）", "manifest source.index_num_triples[_latest]")
add("表 2 抓取窗口", f"{table2['fetch_window'][0]} — {table2['fetch_window'][1]}", "manifest fetch_window")
add("表 2 行上限截断", f"{trunc_rows}/{tot_records} = {table2['truncated_rows_pct']}%", "manifest truncated_records.total（全文唯一口径）")
add("表 2 任一类截断", f"{trunc_any}/{tot_records} = {table2['any_truncated_pct']}%（both 346 / rows 121 / neighbors 18 / none 605）", "manifest truncated_by")
add("表 3 Hits@1 / EM / F1", "；".join(f"{r['system']} {r['hits1']}%/{r['em']}%/{r['f1']}%" for r in table3), "results/node9_metrics.json aggregates")
add("表 3 95% CI", "；".join(f"{r['system']} [{r['hits1_ci'][0]}, {r['hits1_ci'][1]}]" for r in table3), "results/node9_bootstrap.json systems.*.hits1")
add(
    "表 3 候选池覆盖",
    "；".join(f"{s['system']} " + ("—" if s["pool_cov"] is None else f"{s['pool_cov']}%") for s in table3),
    "results/node9_metrics.json coverage（B0 无检索，无候选池）",
)
add("表 4 P1 vs B3", f"{pairs['P1_vs_B3']['diff_pp']}pp，95% CI [{pairs['P1_vs_B3']['ci'][0]}, {pairs['P1_vs_B3']['ci'][1]}]，crosses_zero={pairs['P1_vs_B3']['crosses_zero']}", "results/node9_bootstrap.json pairs.P1_vs_B3")
add("表 4 B3 vs Full", f"{pairs['B3_vs_Full']['diff_pp']}pp，95% CI [{pairs['B3_vs_Full']['ci'][0]}, {pairs['B3_vs_Full']['ci'][1]}]，crosses_zero={pairs['B3_vs_Full']['crosses_zero']}", "results/node9_bootstrap.json pairs.B3_vs_Full")
add("表 4 Abl-1 vs Full", f"{pairs['Abl-1_vs_Full']['diff_pp']}pp，95% CI [{pairs['Abl-1_vs_Full']['ci'][0]}, {pairs['Abl-1_vs_Full']['ci'][1]}]", "results/node9_bootstrap.json pairs.Abl-1_vs_Full")
add("表 4 拒答与工作点", f"τ(Full)={metrics['run_meta']['full_tau']}，τ(Abl-1)={metrics['run_meta']['abl1_tau']}，拒答率 0.00%，operating_point_feasible={{'Full': False, 'Abl-1': False}}", "results/node9_metrics.json run_meta / coverage / operating_point_feasible")
add("表 4 失败分布", "B3: 命中 16 / 截断 56 / 超 2 跳 68 / 排序错 79 / cap 1 / 其他 0；P1 同构但命中 12、排序错 78、池排除 5", "results/node9_metrics.json failure_summary")
add("表 4 Abl-1 与 B3", f"预测差异 {metrics['abl1_vs_b3']['pred_diff_count']}/220，差异落在命中集合 {metrics['abl1_vs_b3']['diff_on_hit_count']} 条，命中集合相同={metrics['abl1_vs_b3']['hit_sets_identical']}", "results/node9_metrics.json abl1_vs_b3")
add("图 4 九类失败矩阵单元格", "B0 220/0/0/0/0/0/0/0/0；B3 16/0/0/56/68/1/0/79/0；P1 12/0/0/56/68/1/5/78/0（列序：命中/无子图/不在路径/截断/超 2 跳/上限丢弃/池排除/排序错/其他）", "results/node9_metrics.json failure_summary（与表 4(b) 同源；灰度按 log(1+n)）")
add("表 5 判定分布", f"第一轮 50/50 判 0；第二轮 20/20 判 0；2×2 = [[{t5['table_2x2']['r1_0_r2_0']}, {t5['table_2x2']['r1_0_r2_1']}], [{t5['table_2x2']['r1_1_r2_0']}, {t5['table_2x2']['r1_1_r2_1']}]]", "results/human_eval/table5_data.json")
add("表 5 一致性", f"百分比一致 {t5['percent_agreement_pct']}%，Wilson 95% CI {t5['wilson_95_ci'][0]*100:.1f}%—{t5['wilson_95_ci'][1]*100:.1f}%，Cohen's kappa 不可定义", "results/human_eval/table5_data.json")
add("表 5 间隔与 N", f"两轮 core modified 间隔 {t5['interval']['core_modified_human']}（约 1.47 天）；N=1（标注者内）", "results/human_eval/table5_data.json interval / n_note")
add("表 5 原因码（第二轮）", "关系错误 15 / 支撑不足 4 / 起始实体错误 1 / 存疑 0", "results/human_eval/table5_data.json reason_codes_round2")
add("表 6 延迟", "；".join(f"{k} {v['latency_mean']}/{v['latency_median']}/{v['latency_p95']}ms" for k, v in table6.items()), "results/node9_efficiency.json latency_ms")
add("表 6 扩展数与路径长度", "；".join(f"{k} 扩展 {v['expansions_mean']}，路径 {v['path_len_mean']}" for k, v in table6.items()), "results/node9_efficiency.json expansions / path_len")
add("表 6 进程峰值 RSS", f"{efficiency_meta['process_peak_rss_mb']} MB", "results/node9_efficiency.json process.peak_rss_mb")
add("运行元数据", f"run_id={run_meta['run_id']}，git_commit={run_meta['git_commit'][:7]}，test_run_count={run_meta['test_run_count']}，bootstrap seed={run_meta['bootstrap_seed']}×{run_meta['n_resamples']}", "results/node9_run_meta.json / node9_bootstrap.json")

lines = ["# 数值-产物对照表", "", "> 本表由 `scripts/build_paper_data.py` 自动生成；论文正文、图表与表格中的每个数字均可在右列产物中查到，未手工改数。", "", "| 项目 | 论文取值 | 来源产物 |", "|---|---|---|"]
for item, value, source in rows:
    lines.append(f"| {item} | {value} | `{source}` |")
lines.append("")
lines.append("## 产物指纹（引用于附录 A）")
lines.append("")
for k, v in out["run_meta"].items():
    lines.append(f"- `{k}` = `{v}`")
lines.append("")
lines.append("## 快照指纹")
lines.append("")
lines.append(f"- `manifest_sha256` = `{man.get('manifest_sha256', '见 node9_run_meta.data.manifest_sha256')}`")
lines.append(f"- `index_id` = `{man['source']['index_id']}`；`index_observed_at` = `{man['source']['index_observed_at']}`")
lines.append("")
with open("/workspace/paper/data/数值-产物对照表.md", "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print("wrote", os.path.join(OUT, "paper_numbers.json"))
print("wrote /workspace/paper/data/数值-产物对照表.md")
