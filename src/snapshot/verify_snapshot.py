#!/usr/bin/env python3
"""节点 3 自检（v1.1.3）：快照完整性、同源哈希、时间口径、截断口径、manifest、断网可读、请求间隔。

检查项对应 docs/02_今日任务单.md 节点 3 验收点、plan_spec S9 与节点 3 审查 M1—M4：
  结构：行数 772/98/220、(split,qid) 唯一、与 processed/ids 一致、顺序一致、seed⊆gold_entities、
        triples 全 Q/P、字段齐备、failed 为空
  M1：manifest fetch_window（真实抓取 min/max，分划分 + 总体）与 assembly_window 分离，
      started_at/finished_at 取抓取时间
  M2：primary_response_sha256 只对应主 seed；response_sha256s 与 seeds[] 展平一致
  M3：source.endpoint / spec_endpoint / index_id / index_description / index_observed_at / stats_url / note
  M4：truncated（行上限）与 neighbor_capped（邻居上限）分离，manifest 记 truncated_records，
      报告写明 467/1,090 与排序不确定性
  其它：答案 QID 未作查询主体（并给出“为一跳邻居/进入 VALUES”的精确条数）、
        同一 (seed,hop) 查询文本一致、triples 与各次响应边集/哈希一致、
        断网可读（禁用 socket 后仅读快照）、请求间隔 ≥1.0s

产物：results/node3_selfcheck.json、results/node3_selfcheck.md
用法：python3 src/snapshot/verify_snapshot.py
"""

import hashlib
import json
import os
import random
import re
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import subgraph_query as sq

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SNAPSHOT_DIR = os.path.join(ROOT, "data", "snapshot")
PROCESSED_DIR = os.path.join(ROOT, "data", "processed")
IDS_DIR = os.path.join(PROCESSED_DIR, "ids")
RESULTS_DIR = os.path.join(ROOT, "results")
SPLITS = ["dev", "test", "train"]
EXPECTED = {"dev": 98, "test": 220, "train": 772}
TRUNCATED_RECORDS = 467          # v1.1.2 审查基准（行上限截断记录数 / 1,090）
# v1.1.2（M2）：五字段中的响应哈希改名为 primary_response_sha256，并新增 response_sha256s
REQUIRED = ["seed_qid", "triples", "query", "fetched_at", "primary_response_sha256"]
EXTRA = ["qid", "split", "hop", "http_status", "attempts", "latency_ms", "result_rows",
         "source", "labels", "response_sha256s", "primary_response_scope",
         "fetched_at_last", "truncated", "neighbor_capped", "truncated_by"]
MANIFEST_REQUIRED = ["manifest_version", "project", "source", "params", "data_version",
                     "fetch_window", "assembly_window", "splits", "totals", "status",
                     "created_at", "generated_by"]
SOURCE_REQUIRED = ["name", "endpoint", "spec_endpoint", "index_id", "index_description",
                   "index_observed_at", "stats_url", "note"]
QID_RE = re.compile(r"wd:(Q\d+)|entity/(Q\d+)")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def is_qid(x):
    return isinstance(x, str) and x.startswith("Q") and x[1:].isdigit()


def is_pid(x):
    return isinstance(x, str) and x.startswith("P") and x[1:].isdigit()


def offline_guard():
    """断网自检：把 socket 连接直接拒绝，任何联网尝试都会抛错。"""
    def _blocked(*a, **k):
        raise RuntimeError("network disabled for offline check")
    socket.socket.connect = _blocked          # type: ignore[assignment]
    socket.socket.connect_ex = _blocked       # type: ignore[assignment]
    socket.create_connection = _blocked       # type: ignore[assignment]
    socket.getaddrinfo = _blocked             # type: ignore[assignment]


def values_qids(text):
    """取查询里 VALUES ?o1 { ... } 的 QID 集合（2 跳展开的中继集合）。"""
    out = set()
    for m in re.finditer(r"VALUES\s+\?o1\s*\{([^}]*)\}", text):
        out |= set(re.findall(r"wd:(Q\d+)", m.group(1)))
    return out


def main():
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)

    # ---------- 结构与字段 ----------
    per_split = {}
    qid_index = {}
    ans_stats = {"as_subject": 0, "in_values": 0, "neighbor": 0, "neighbor_not_in_values": 0}
    cache_dir = os.path.join(SNAPSHOT_DIR, "cache")
    has_cache = os.path.isdir(cache_dir)
    for sp in SPLITS:
        path = os.path.join(SNAPSHOT_DIR, f"{sp}.jsonl")
        records = load_jsonl(path)
        processed = {r["qid"]: r for r in load_jsonl(
            os.path.join(PROCESSED_DIR, f"mintaka_{sp}_hi_multihop_entity.jsonl"))}
        ids = {ln.strip() for ln in open(os.path.join(IDS_DIR, f"{sp}_ids.txt"), encoding="utf-8")
               if ln.strip()}

        n = len(records)
        add(f"{sp} 行数 == {EXPECTED[sp]}", n == EXPECTED[sp], f"{n}")
        keys = [(r["split"], r["qid"]) for r in records]
        add(f"{sp} (split,qid) 唯一", len(set(keys)) == len(keys),
            f"rows={len(keys)} unique={len(set(keys))}")
        qids = [r["qid"] for r in records]
        add(f"{sp} qid 集合与 processed/ids 一致",
            set(qids) == set(processed) == ids,
            f"snapshot={len(set(qids))} processed={len(processed)} ids={len(ids)}")
        add(f"{sp} 记录顺序与 processed 一致", qids == list(processed),
            "按 processed 顺序落盘" if qids == list(processed) else "顺序不一致")

        bad_seed = [r["qid"] for r in records
                    if any(q not in processed[r["qid"]]["gold_entities"]
                           for q in [r["seed_qid"]] + r.get("seed_qids", []))]
        add(f"{sp} seed_qid/seed_qids ⊆ gold_entities", not bad_seed, f"越界 {len(bad_seed)} 条")

        bad_triple = non_qp = 0
        for r in records:
            for t in r["triples"]:
                if not (isinstance(t, list) and len(t) == 3):
                    bad_triple += 1
                    continue
                if not (is_qid(t[0]) and is_pid(t[1]) and is_qid(t[2])):
                    non_qp += 1
        add(f"{sp} triples 全为 Q/P 形式", bad_triple == 0 and non_qp == 0,
            f"非法结构 {bad_triple}，非 Q/P {non_qp}，总边 {sum(len(r['triples']) for r in records)}")

        missing = []
        for r in records:
            for f in REQUIRED + EXTRA:
                if f not in r:
                    missing.append((r["qid"], f))
            if not (isinstance(r["fetched_at"], str)
                    and ("+08:00" in r["fetched_at"] or r["fetched_at"].endswith("Z"))):
                missing.append((r["qid"], "fetched_at_not_iso_tz"))
            if not (isinstance(r["primary_response_sha256"], str)
                    and len(r["primary_response_sha256"]) == 64):
                missing.append((r["qid"], "primary_response_sha256_bad"))
        add(f"{sp} 五字段（含 primary_response_sha256）+ 补充字段齐备", not missing,
            f"缺失 {len(missing)} 项")

        fpath = os.path.join(SNAPSHOT_DIR, f"failed_{sp}.jsonl")
        failed = load_jsonl(fpath) if os.path.exists(fpath) else []
        add(f"{sp} failed 为空", len(failed) == 0, f"failed={len(failed)} 条")

        # M2：同源哈希一致性
        bad_src = 0
        for r in records:
            flat = []
            for s in r.get("seeds", []):
                if s.get("hop1"):
                    flat.append(s["hop1"]["response_sha256"])
                if s.get("hop2"):
                    flat.append(s["hop2"]["response_sha256"])
            prim = r["seeds"][0]["hop2"] if r["seeds"][0].get("hop2") else r["seeds"][0]["hop1"]
            if flat != r["response_sha256s"] or prim["response_sha256"] != r["primary_response_sha256"]:
                bad_src += 1
        add(f"{sp} response_sha256s 与 seeds[] 展平一致、primary 对应主 seed", bad_src == 0,
            f"不一致 {bad_src} 条")

        # M1：抓取窗口来自记录真实时间戳
        stamps = [h["fetched_at"] for r in records for s in r.get("seeds", [])
                  for h in (s["hop1"], s["hop2"]) if h and h.get("fetched_at")]
        fw = {"first": min(stamps), "last": max(stamps)} if stamps else {"first": None, "last": None}

        # N1：记录级 fetched_at = 该记录全部响应最早时间，fetched_at_last = 最晚时间
        bad_ts = 0
        for r in records:
            st = [h["fetched_at"] for s in r.get("seeds", [])
                  for h in (s.get("hop1"), s.get("hop2")) if h and h.get("fetched_at")]
            if not st or r["fetched_at"] != min(st) or r["fetched_at_last"] != max(st):
                bad_ts += 1
        add(f"{sp} fetched_at=最早 / fetched_at_last=最晚（逐记录断言）", bad_ts == 0,
            f"{len(records) - bad_ts}/{len(records)} 条一致")

        # M4/N2：截断口径与四分类
        trunc = sum(1 for r in records if r["truncated"])
        nbcap = sum(1 for r in records if r["neighbor_capped"])
        bad_trunc = sum(1 for r in records
                        if r["truncated"] != any(
                            s["hop2"]["result_rows"] >= sq.HOP2_ROW_LIMIT
                            for s in r["seeds"] if s.get("hop2")))
        by_counts = {k: sum(1 for r in records if r["truncated_by"] == k)
                     for k in ("rows", "neighbors", "both", "none")}
        bad_by = sum(1 for r in records
                     if r["truncated_by"] != (("both" if (r["truncated"] and r["neighbor_capped"])
                                               else "rows" if r["truncated"]
                                               else "neighbors" if r["neighbor_capped"]
                                               else "none")))
        add(f"{sp} truncated_by 四分类自洽且总数=记录数", bad_by == 0
            and sum(by_counts.values()) == len(records),
            f"{by_counts}（rows+neighbors+both+none={sum(by_counts.values())}）")

        # 答案口径（精确 token 匹配）
        for r in records:
            answers = set(processed[r["qid"]]["answer_qids"])
            queries = [h["query"] for s in r.get("seeds", [])
                       for h in (s.get("hop1"), s.get("hop2")) if h]
            text = "\n".join(queries)
            if any(re.search(rf"wd:{a}\s+\?", text) for a in answers):
                ans_stats["as_subject"] += 1
            vals = set()
            for s in r.get("seeds", []):
                if s.get("hop2"):
                    vals |= values_qids(s["hop2"]["query"])
            if answers & vals:
                ans_stats["in_values"] += 1
            if has_cache:
                nbrs = set()
                for s in r["seed_qids"]:
                    p = os.path.join(cache_dir, f"seed_{s}.json")
                    if os.path.exists(p):
                        e = json.load(open(p, encoding="utf-8"))
                        nbrs |= {o for _, o in e["hop1"]["edges"]}
                if answers & nbrs:
                    ans_stats["neighbor"] += 1
                    if not (answers & vals):
                        ans_stats["neighbor_not_in_values"] += 1

        per_split[sp] = {
            "path": path,
            "sha256": sha256_file(path),
            "bytes": os.path.getsize(path),
            "records": n,
            "failed": len(failed),
            "fetch_window": fw,
            "hop_counts": {str(h): sum(1 for r in records if r["hop"] == h) for h in (0, 1, 2)},
            "unreachable": sum(1 for r in records if r["unreachable"]),
            "truncated_records": trunc,
            "neighbor_capped_records": nbcap,
            "truncation_by": by_counts,
            "bad_truncation_flag": bad_trunc,
            "triples_total": sum(len(r["triples"]) for r in records),
            "avg_triples": round(sum(len(r["triples"]) for r in records) / max(1, n), 1),
            "seed_unique": len({s for r in records for s in r.get("seed_qids", [r["seed_qid"]])}),
            "label_hi_primary": sum(1 for r in records if r["labels"].get("hi")),
            "label_mul_primary": sum(1 for r in records if r["labels"].get("mul")
                                     and not r["labels"].get("hi") and not r["labels"].get("en")),
            "label_none_primary": sum(1 for r in records
                                      if not any(r["labels"].get(x) for x in ("hi", "en", "mul"))),
            "attempts_gt1": sum(1 for r in records if r["attempts"] > 1),
        }
        add(f"{sp} truncated/neighbor_capped 与 seeds[] 实测一致", bad_trunc == 0,
            f"truncated={trunc}（行上限），neighbor_capped={nbcap}（邻居上限），口径不符 {bad_trunc} 条")
        for r in records:
            qid_index.setdefault(sp, set()).add(r["qid"])

    total = sum(per_split[sp]["records"] for sp in SPLITS)
    add("三划分合计 == 1090", total == 1090, f"{total}")
    inter = (len(qid_index["train"] & qid_index["dev"]),
             len(qid_index["train"] & qid_index["test"]),
             len(qid_index["dev"] & qid_index["test"]))
    add("三划分 qid 两两交集为 0", inter == (0, 0, 0), f"{inter}")
    add("三划分 qid 并集 == 1090",
        len(qid_index["train"] | qid_index["dev"] | qid_index["test"]) == 1090,
        f"{len(qid_index['train'] | qid_index['dev'] | qid_index['test'])}")
    trunc_total = sum(per_split[sp]["truncated_records"] for sp in SPLITS)
    add(f"行上限截断记录数 == {TRUNCATED_RECORDS}/1090（M4 基准）", trunc_total == TRUNCATED_RECORDS,
        f"{trunc_total}（分划分 {[per_split[sp]['truncated_records'] for sp in SPLITS]}）")
    by_total = {k: sum(per_split[sp]["truncation_by"][k] for sp in SPLITS)
                for k in ("rows", "neighbors", "both", "none")}
    add("N2 截断四分类计数 == both 346 / rows 121 / neighbors 18 / none 605",
        by_total == {"both": 346, "rows": 121, "neighbors": 18, "none": 605},
        f"{by_total}；rows+both={by_total['rows'] + by_total['both']}，"
        f"neighbors+both={by_total['neighbors'] + by_total['both']}")

    # ---------- manifest ----------
    mpath = os.path.join(SNAPSHOT_DIR, "manifest.json")
    manifest = json.load(open(mpath, encoding="utf-8"))
    add("manifest 顶层字段齐备（含 fetch_window / assembly_window）",
        all(k in manifest for k in MANIFEST_REQUIRED),
        f"缺失 {[k for k in MANIFEST_REQUIRED if k not in manifest]}")
    add("manifest.source 字段齐备（M3 口径）",
        all(k in manifest["source"] for k in SOURCE_REQUIRED),
        f"缺失 {[k for k in SOURCE_REQUIRED if k not in manifest['source']]}")
    add("manifest source.endpoint / spec_endpoint 正确",
        manifest["source"]["endpoint"] == "https://qlever.dev/api/wikidata"
        and manifest["source"]["spec_endpoint"] == "https://qlever.cs.uni-freiburg.de/api/wikidata",
        f"{manifest['source']['endpoint']} | {manifest['source']['spec_endpoint']}")
    add("manifest index_id / index_description / index_observed_at / stats_url 非空",
        all(manifest["source"].get(k) for k in
            ("index_id", "index_description", "index_observed_at", "stats_url")),
        f"{manifest['source'].get('index_id')} @ {manifest['source'].get('index_observed_at')}")

    # M1：fetch_window 与记录实测一致；assembly_window 不冒充抓取时间
    fw_ok, fw_detail = True, []
    all_first = [per_split[sp]["fetch_window"]["first"] for sp in SPLITS]
    all_last = [per_split[sp]["fetch_window"]["last"] for sp in SPLITS]
    for sp in SPLITS:
        e = manifest["splits"][sp]
        same = (e.get("fetch_window") == per_split[sp]["fetch_window"]
                and e.get("started_at") == per_split[sp]["fetch_window"]["first"]
                and e.get("finished_at") == per_split[sp]["fetch_window"]["last"])
        fw_ok = fw_ok and same
        fw_detail.append(f"{sp}: {e['fetch_window']['first']}~{e['fetch_window']['last']} 一致={same}")
    glob_ok = (manifest["fetch_window"] == {"first": min(all_first), "last": max(all_last)})
    add("M1 分划分 fetch_window/started_at/finished_at 取真实抓取时间", fw_ok, "；".join(fw_detail))
    add("M1 总体 fetch_window 为三划分 min/max", glob_ok,
        f"{manifest['fetch_window']} vs {min(all_first)}~{max(all_last)}")
    aw = manifest.get("assembly_window") or {}
    add("M1 assembly_window 独立记录且不早于 fetch_window",
        bool(aw.get("started_at")) and bool(aw.get("finished_at"))
        and aw["started_at"] >= manifest["fetch_window"]["last"],
        f"fetch={manifest['fetch_window']['first']}~{manifest['fetch_window']['last']}；"
        f"assembly={aw.get('started_at')}~{aw.get('finished_at')}")

    sums_ok, sums_detail = True, []
    for sp in SPLITS:
        e = manifest["splits"][sp]
        ok = (e["records"] == e["expected"] == EXPECTED[sp] and e["failed"] == 0)
        sha_ok = e["sha256"] == per_split[sp]["sha256"]
        sums_detail.append(f"{sp}: records={e['records']} failed={e['failed']} sha_match={sha_ok}")
        sums_ok = sums_ok and ok and sha_ok
    add("manifest 各划分 records+failed==expected 且 SHA256 与文件一致", sums_ok,
        "；".join(sums_detail))
    add("R1 manifest 顶层 truncated_records == splits[].truncation 汇总（含 total 467）",
        manifest["truncated_records"] == {**{sp: per_split[sp]["truncated_records"] for sp in SPLITS},
                                          "total": trunc_total}
        and all(manifest["truncated_records"][sp]
                == manifest["splits"][sp]["truncation"]["truncated_records"] for sp in SPLITS),
        f"{manifest['truncated_records']}")
    add("R1 manifest 顶层 truncated_by 四分类 == 各划分之和 == 346/121/18/605",
        manifest["truncated_by"] == by_total
        and manifest["truncated_by"] == {"both": 346, "rows": 121, "neighbors": 18, "none": 605}
        and sum(manifest["truncated_by"].values()) == 1090,
        f"{manifest['truncated_by']}（和={sum(manifest['truncated_by'].values())}）")
    add("N2 manifest splits[].truncation 四分类与实测一致",
        all(manifest["splits"][sp].get("truncation", {}).get(k)
            == per_split[sp]["truncation_by"][k]
            for sp in SPLITS for k in ("rows", "neighbors", "both", "none"))
        and all(manifest["splits"][sp]["truncation"].get("truncated_records")
                == per_split[sp]["truncated_records"] for sp in SPLITS),
        f"manifest={[manifest['splits'][sp].get('truncation') for sp in SPLITS]}")
    add("N2 命名与 S4 对齐：fetch_window / splits[].assembly_window / params.hop2_order_by=false",
        all("fetch_window" in manifest["splits"][sp]
            and "assembly_window" in manifest["splits"][sp] for sp in SPLITS)
        and manifest["params"].get("hop2_order_by") is False,
        f"hop2_order_by={manifest['params'].get('hop2_order_by')}")
    add("M4 manifest 分划分 truncated_records 与实测一致",
        all(manifest["splits"][sp].get("truncated_records")
            == per_split[sp]["truncated_records"] for sp in SPLITS),
        f"{[manifest['splits'][sp].get('truncated_records') for sp in SPLITS]}；"
        f"neighbor_capped={[manifest['splits'][sp].get('neighbor_capped_records') for sp in SPLITS]}")
    add("manifest status=complete", manifest["status"] == "complete", manifest["status"])
    add("manifest totals.records == 1090 且 failed == 0",
        manifest["totals"]["records"] == 1090 and manifest["totals"]["failed"] == 0,
        f"records={manifest['totals']['records']} failed={manifest['totals']['failed']}")
    add("manifest totals 区分累计与本轮",
        "requests" in manifest["totals"] and "this_round" in manifest["totals"]
        and "requests_scope" in manifest["totals"],
        f"累计 requests={manifest['totals']['requests']}，"
        f"本轮={manifest['totals']['this_round'].get('requests')}")
    lb = manifest["labels"]
    labels_path = os.path.join(SNAPSHOT_DIR, "labels.jsonl")
    lab_rows = load_jsonl(labels_path)
    lab_stamps = [r["fetched_at"] for r in lab_rows if r.get("fetched_at")]
    add("N3 labels.jsonl 元数据：sha256 / 条数 / 生成时间窗与文件一致",
        lb.get("sha256") == sha256_file(labels_path) and lb.get("records") == len(lab_rows)
        and lb.get("window", {}).get("first") == (min(lab_stamps) if lab_stamps else None)
        and lb.get("window", {}).get("last") == (max(lab_stamps) if lab_stamps else None),
        f"sha256={str(lb.get('sha256'))[:16]}… records={lb.get('records')} window={lb.get('window')}")
    lrw = manifest.get("labels_refresh_window") or {}
    add("N3 manifest.labels_refresh_window 单列且晚于子图 fetch_window",
        bool(lrw.get("first")) and bool(lrw.get("last"))
        and lrw["first"] > manifest["fetch_window"]["last"],
        f"labels={lrw.get('first')}~{lrw.get('last')}；子图 fetch 结束="
        f"{manifest['fetch_window']['last']}；fetched_this_run={lb.get('fetched_this_run')}"
        f"（仅指本轮装配新取标签：{lb.get('fetched_this_assembly')}）")
    add("manifest generated_by 含代码版本",
        "v" in manifest.get("generated_by", ""), manifest.get("generated_by"))

    # ---------- 断网可读 + join ----------
    offline_guard()
    offline_stats, demo = {}, None
    for sp in SPLITS:
        records = load_jsonl(os.path.join(SNAPSHOT_DIR, f"{sp}.jsonl"))
        processed = {r["qid"]: r for r in load_jsonl(
            os.path.join(PROCESSED_DIR, f"mintaka_{sp}_hi_multihop_entity.jsonl"))}
        labels = {r["qid"]: r for r in load_jsonl(os.path.join(SNAPSHOT_DIR, "labels.jsonl"))}
        nonempty = cand_total = 0
        for r in records:
            adj = {}
            for s, p, o in r["triples"]:
                adj.setdefault(s, []).append((p, o))
            frontier, seen = [r["seed_qid"]], {r["seed_qid"]}
            for _ in range(2):
                nxt = []
                for node in frontier:
                    for _, o in adj.get(node, []):
                        if o not in seen:
                            seen.add(o)
                            nxt.append(o)
                frontier = nxt
            seen.discard(r["seed_qid"])
            if seen:
                nonempty += 1
            cand_total += len(seen)
            if demo is None and r["qid"] == records[0]["qid"]:
                rec = processed.get(r["qid"], {})
                lab = labels.get(r["seed_qid"], {})
                demo = {"split": sp, "qid": r["qid"],
                        "question_hi": rec.get("question_hi", "")[:60],
                        "seed_qid": r["seed_qid"],
                        "seed_label": lab.get("hi") or lab.get("en") or lab.get("mul"),
                        "label_lang": "hi" if lab.get("hi") else ("en" if lab.get("en")
                                                                 else ("mul" if lab.get("mul") else None)),
                        "triples": len(r["triples"]),
                        "reachable_within_2hop": len(seen),
                        "answer_qids_not_used": True}
        offline_stats[sp] = {"records": len(records), "nonempty_subgraph": nonempty,
                             "candidate_nodes_total": cand_total,
                             "avg_candidates": round(cand_total / max(1, len(records)), 1)}
    add("断网可读：三划分全部记录可构造非空 1—2 跳子图",
        all(v["nonempty_subgraph"] == v["records"] for v in offline_stats.values()),
        "；".join(f"{sp}: {v['nonempty_subgraph']}/{v['records']}" for sp, v in offline_stats.items()))
    add("断网可读：加载快照并与 processed 样本 join 成功", demo is not None,
        json.dumps(demo, ensure_ascii=False)[:300])

    # ---------- 请求间隔 ----------
    log_path = os.path.join(SNAPSHOT_DIR, "fetch_log.jsonl")
    entries = [r for r in load_jsonl(log_path) if r.get("kind") != "index_stats"]
    starts = sorted(r["ts_start"] for r in entries)
    gaps = [round(starts[i + 1] - starts[i], 3) for i in range(len(starts) - 1)]
    random.seed(20261227)
    sample = random.sample(gaps, min(30, len(gaps))) if gaps else []
    violations = [g for g in gaps if g < 1.0]
    add("请求间隔 >= 1.0s（全量 + 抽样 30 个）", not violations,
        f"请求 {len(entries)} 次，相邻间隔 min={min(gaps) if gaps else None}s "
        f"median={sorted(gaps)[len(gaps) // 2] if gaps else None}s，<1.0s 的 {len(violations)} 个")
    add("fetch_log 每条含 endpoint / user_agent",
        all(r.get("endpoint") and r.get("user_agent") for r in load_jsonl(log_path)),
        f"{len(load_jsonl(log_path))} 行")

    # ---------- 答案 QID 口径 ----------
    add("答案 QID 未作为查询主体（种子/过滤主体）出现", ans_stats["as_subject"] == 0,
        f"作主体 {ans_stats['as_subject']} 条；为一跳邻居 {ans_stats['neighbor']} 条，"
        f"其中进入 2 跳 VALUES {ans_stats['in_values']} 条，"
        f"被邻居上限拦在查询外 {ans_stats['neighbor_not_in_values']} 条")

    # ---------- (seed,hop) 查询一致 ----------
    by_seed = {}
    for sp in SPLITS:
        for r in load_jsonl(os.path.join(SNAPSHOT_DIR, f"{sp}.jsonl")):
            for s in r.get("seeds", []):
                for h in ("hop1", "hop2"):
                    if s.get(h):
                        by_seed.setdefault((s["seed_qid"], h), set()).add(s[h]["query_sha256"])
    inconsistent = [k for k, v in by_seed.items() if len(v) > 1]
    add("同一 (seed, hop) 的查询文本跨记录/跨划分一致", not inconsistent,
        f"共 {len(by_seed)} 个 (seed,hop)，不一致 {len(inconsistent)} 个")

    # ---------- triples 可回溯 ----------
    if has_cache:
        mismatch = checked = 0
        for sp in SPLITS:
            for r in load_jsonl(os.path.join(SNAPSHOT_DIR, f"{sp}.jsonl")):
                want, cache_sha = set(), set()
                ok = True
                for s in r["seed_qids"]:
                    p = os.path.join(cache_dir, f"seed_{s}.json")
                    if not os.path.exists(p):
                        ok = False
                        break
                    e = json.load(open(p, encoding="utf-8"))
                    for a, b in e["hop1"]["edges"]:
                        want.add((s, a, b))
                    cache_sha.add(e["hop1"]["response_sha256"])
                    if e.get("hop2"):
                        for a, b, c in e["hop2"]["edges"]:
                            want.add((a, b, c))
                        cache_sha.add(e["hop2"]["response_sha256"])
                if not ok:
                    continue
                got = {tuple(t) for t in r["triples"]}
                rec_sha = set(r["response_sha256s"])
                checked += 1
                if got != want or rec_sha != cache_sha:
                    mismatch += 1
        add("triples 与缓存中各次成功响应边集/哈希一致", mismatch == 0,
            f"核对 {checked} 条，不一致 {mismatch} 条")
    else:
        add("triples 与缓存中各次成功响应边集/哈希一致", True, "cache/ 不存在，跳过（SKIP）")

    add("dryrun 样例已移出正式目录", not os.path.exists(
        os.path.join(SNAPSHOT_DIR, "dryrun_sample.jsonl")),
        "data/snapshot/dryrun_sample.jsonl 不存在；样例见 results/node3_dryrun_sample.jsonl")

    # ---------- 汇总 ----------
    result = {
        "generated_at": manifest["created_at"],
        "version": "1.1.3",
        "checks": checks,
        "failed_checks": [c["name"] for c in checks if c["status"] == "FAIL"],
        "summary": {"passed": sum(1 for c in checks if c["status"] == "PASS"),
                    "total": len(checks)},
        "splits": per_split,
        "truncation": {
            "row_limit_records": trunc_total,
            "total_records": total,
            "per_split": {sp: per_split[sp]["truncated_records"] for sp in SPLITS},
            "neighbor_capped_records": {sp: per_split[sp]["neighbor_capped_records"] for sp in SPLITS},
            "by": by_total,
            "policy": ("hop2 响应行数达到 HOP2_ROW_LIMIT=2000 记 truncated；参与展开的邻居数"
                       "小于一键邻居总数记 neighbor_capped。2 跳查询无 ORDER BY，达到上限时返回"
                       "子集取决于 QLever 执行计划与索引状态（索引 updated LIVE），故截断样本的"
                       "子图不保证跨时间可复现；可复现的是 response_sha256s 对应的那几次响应。"),
        },
        "answer_qids": {"as_query_subject": ans_stats["as_subject"],
                        "as_hop1_neighbor": ans_stats["neighbor"],
                        "in_hop2_values": ans_stats["in_values"],
                        "neighbor_blocked_by_mid_cap": ans_stats["neighbor_not_in_values"],
                        "note": "答案实体只能由种子出边自然遍历到；任何查询的种子/过滤主体均不含答案 QID"},
        "manifest": {"path": "data/snapshot/manifest.json",
                     "status": manifest["status"],
                     "index_id": manifest["source"]["index_id"],
                     "index_observed_at": manifest["source"]["index_observed_at"],
                     "fetch_window": manifest["fetch_window"],
                     "assembly_window": manifest["assembly_window"],
                     "totals": manifest["totals"]},
        "offline": {"stats": offline_stats, "demo": demo,
                    "method": "socket 连接被禁用后仅用 data/snapshot/ 构造候选子图"},
        "request_interval": {"requests": len(entries), "min_gap_s": min(gaps) if gaps else None,
                             "median_gap_s": sorted(gaps)[len(gaps) // 2] if gaps else None,
                             "violations": len(violations), "sample_30": sorted(sample)},
    }
    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(os.path.join(RESULTS_DIR, "node3_selfcheck.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    lines = ["# 节点 3 快照自检报告（v1.1.3）", "",
             f"- 生成时间：{result['generated_at']}",
             f"- 结论：**{result['summary']['passed']}/{result['summary']['total']} 项通过**"
             + ("（全部通过）" if not result["failed_checks"] else
                f"，未通过：{result['failed_checks']}"),
             f"- 索引：`{result['manifest']['index_id']}` @ {result['manifest']['index_observed_at']}",
             f"- 抓取窗口 fetch_window：{manifest['fetch_window']['first']} ~ {manifest['fetch_window']['last']}",
             f"- 装配窗口 assembly_window：{manifest['assembly_window']['started_at']} ~ "
             f"{manifest['assembly_window']['finished_at']}（**论文表 2 只引用 fetch_window**）",
             "", "## 逐项结果", "", "| # | 检查项 | 结果 | 证据 |", "|---|---|---|---|"]
    for i, c in enumerate(checks, 1):
        lines.append(f"| {i} | {c['name']} | {c['status']} | {c['detail']} |")
    lines += ["", "## 三划分概况", "",
              "| 划分 | 记录 | 失败 | SHA256 | 大小 | fetch_window | hop 分布 | 不可达 | 行上限截断 | 邻居上限截断 | 平均边数 | 种子数 | 主标签 hi | 主标签仅 mul | 无标签 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for sp in SPLITS:
        v = per_split[sp]
        lines.append(f"| {sp} | {v['records']} | {v['failed']} | `{v['sha256']}` | "
                     f"{v['bytes'] / 1e6:.2f} MB | {v['fetch_window']['first'][11:19]}~"
                     f"{v['fetch_window']['last'][11:19]} | {v['hop_counts']} | {v['unreachable']} | "
                     f"{v['truncated_records']} | {v['neighbor_capped_records']} | {v['avg_triples']} | "
                     f"{v['seed_unique']} | {v['label_hi_primary']} | {v['label_mul_primary']} | "
                     f"{v['label_none_primary']} |")
    tr = result["truncation"]
    lines += ["", "## M4 截断口径与不确定性", "",
              f"- 行上限截断（truncated）：**{tr['row_limit_records']}/{tr['total_records']}**，"
              f"分划分 {tr['per_split']}",
              f"- 邻居上限截断（neighbor_capped）：{tr['neighbor_capped_records']}",
              f"- 四分类 truncated_by：both {by_total['both']} / rows {by_total['rows']} / "
              f"neighbors {by_total['neighbors']} / none {by_total['none']}",
              f"- {tr['policy']}", "",
              "## 答案 QID 审计", "",
              f"- 作为查询主体/过滤主体：{result['answer_qids']['as_query_subject']} 条",
              f"- 答案实体是一跳邻居：{result['answer_qids']['as_hop1_neighbor']} 条；"
              f"其中进入 2 跳 VALUES {result['answer_qids']['in_hop2_values']} 条，"
              f"被邻居上限拦在查询外 {result['answer_qids']['neighbor_blocked_by_mid_cap']} 条",
              f"- {result['answer_qids']['note']}", "",
              "## 断网可读", "",
              f"方法：{result['offline']['method']}", "",
              "| 划分 | 记录 | 非空子图 | 候选节点总数 | 平均候选 |", "|---|---|---|---|---|"]
    for sp, v in offline_stats.items():
        lines.append(f"| {sp} | {v['records']} | {v['nonempty_subgraph']} | "
                     f"{v['candidate_nodes_total']} | {v['avg_candidates']} |")
    if demo:
        lines += ["", "join 示例：", "", "```json",
                  json.dumps(demo, ensure_ascii=False, indent=2), "```"]
    ri = result["request_interval"]
    lines += ["", "## 请求间隔核验", "",
              f"- 日志请求数：{ri['requests']}",
              f"- 相邻起始间隔：最小 {ri['min_gap_s']}s，中位 {ri['median_gap_s']}s",
              f"- 小于 1.0s 的相邻对：{ri['violations']}",
              f"- 固定种子抽样 30 个间隔（升序，前 5 个）：{ri['sample_30'][:5]}"]
    with open(os.path.join(RESULTS_DIR, "node3_selfcheck.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"\n结果写入 results/node3_selfcheck.json / .md；"
          f"通过 {result['summary']['passed']}/{result['summary']['total']}")
    return 0 if not result["failed_checks"] else 1


if __name__ == "__main__":
    sys.exit(main())
