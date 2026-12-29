#!/usr/bin/env python3
"""节点 3：按计划书 v1.1 §5.5 抓取 1—2 跳离线快照（QLever），产出 S3/S4 规格产物。

范围（docs/plan_spec.md S3.1、S8-2；docs/02_今日任务单.md 节点 3）：
  dev 98 全量 / test 220 全量 / train 772 全量 = 1,090 条；起始实体取每条的 gold_entities
  （约 809 个唯一 QID）；只抓 1—2 跳，不抓 3 跳，不下载 Wikidata 全量转储。

请求策略（S3.2）：
  QPS<=1（相邻请求起始间隔>=1.0s）、指数退避最多重试 3 次（1s/2s/4s+抖动）、固定 UA、
  连接 10s/读取 60s、按 (seed_qid, hop) 本地缓存并跨划分复用、失败写 failed_{split}.jsonl。

产物（S2.1 / S3.3 / S4）：
  data/snapshot/{split}.jsonl        每样本 1 行，含 S3.3 五字段 + 排错补充字段
  data/snapshot/manifest.json        S4 结构（含 index_id / index_observed_at）
  data/snapshot/failed_{split}.jsonl 失败样本（每条带 fail_type 与 attempts）
  data/snapshot/labels.jsonl         子图节点标签（rdfs:label，hi 优先 / en 回退）
  data/snapshot/fetch_log.jsonl      逐次请求日志（含 ts_start/ts_end，用于核验间隔）
  data/snapshot/cache/seed_{qid}.json  单 (seed_qid, hop) 抓取缓存，支持断点续抓

一记录两请求与同源哈希（v1.1.2 M2）：
  1 跳与 2 跳分别请求（2 跳查询只用 VALUES 限定邻居，避免无界 join；实测单请求合并会超时）。
  记录给出三层证据：
    - primary_response_sha256：主 seed（seed_qid）的 2 跳响应哈希（该 seed 无 2 跳时为 1 跳），
      配合 query / fetched_at / http_status / attempts / latency_ms / result_rows 使用，
      并由 primary_response_scope 注明适用范围；
    - response_sha256s：贡献 triples 的全部 seed/hop 响应哈希，按 seeds[] 顺序展平
      （每个 seed 依次为 hop1、hop2 存在者）；
    - seeds[]：逐 seed 的 hop1/hop2 完整溯源（查询文本、哈希、行数、时延、边数）。
  triples 中每条边都能回溯到上面某次成功响应，不存在跨重试混用。

时间口径（M1，v1.1.3 起记录级 fetched_at = 记录全部响应的最早时间，另一并存 fetched_at_last = 最晚）：manifest 的 fetch_window 取全部记录中真实响应时间戳的 min/max
（分划分与总体各一份），assembly_window 单独记录本次装配起止；论文表 2 只引用 fetch_window。

截断口径（v1.1.2 M4）：truncated 表示 2 跳响应达到行上限（HOP2_ROW_LIMIT，可能被截断），
neighbor_capped 表示参与展开的邻居数小于一键邻居总数（HOP2_MAX_MIDS 截断）。两者均按
seeds[] 实测值判定，不使用抓取时的布尔缓存。2 跳查询无 ORDER BY，达到上限时返回的是
子集，具体子集取决于 QLever 执行计划与索引状态（索引标注 LIVE），因此截断样本的
子图不保证跨时间可复现；可复现的只有 response_sha256 对应的那一次响应。

答案 QID 处理：查询只以 seed_qid 及由其扩展出的邻居 QID 构造，answer_qids 不进入任何
查询构造路径（见 subgraph_query.py 文档串）。答案实体可能作为图邻居被自然遍历到，
这不构成“以答案为输入”，自检会给出精确条数（作主体 0 条 / 为一跳邻居 / 进入 VALUES）。

用法：
  python3 src/snapshot/fetch_subgraph.py --dry-run                 # 只打印计划，不发请求
  python3 src/snapshot/fetch_subgraph.py --probe 5                 # 计划 + 实抓 5 个种子并出样例
  python3 src/snapshot/fetch_subgraph.py --split all               # 全量（dev → test → train）
  python3 src/snapshot/fetch_subgraph.py --split all               # 再跑一次即补抓并整体重写该划分
依赖：Python 3.9+ 标准库；无第三方包。
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import qlever_client as qc
import subgraph_query as sq

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MODULE_VERSION = "1.1.3"      # 规格 plan_spec v1.1.2 + 复查 N1（记录时间）/N2（截断四分类）/N3（标签元数据）
PROCESSED_DIR = os.path.join(ROOT, "data", "processed")
RAW_DIR = os.path.join(ROOT, "data", "raw", "mintaka")
SNAPSHOT_DIR = os.path.join(ROOT, "data", "snapshot")
RESULTS_DIR = os.path.join(ROOT, "results")
CACHE_DIR = os.path.join(SNAPSHOT_DIR, "cache")
SPLITS = ["dev", "test", "train"]          # 执行顺序（02 任务单节点 3）
EXPECTED = {"dev": 98, "test": 220, "train": 772}
ACCEPT = "text/tab-separated-values"
LABEL_MAX_NODES = 60000


# ---------------- 基础工具 ----------------

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def load_processed(split):
    path = os.path.join(PROCESSED_DIR, f"mintaka_{split}_hi_multihop_entity.jsonl")
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def git_commit():
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                             capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return "unversioned"


# ---------------- 缓存 ----------------

class SeedCache:
    """按 (seed_qid, hop) 落盘的抓取缓存：跨划分复用、支持断点续抓。"""

    def __init__(self, cache_dir, force=False, verbose=True):
        self.dir = cache_dir
        self.force = force
        self.verbose = verbose
        os.makedirs(cache_dir, exist_ok=True)
        self._mem = {}

    def path(self, seed_qid):
        return os.path.join(self.dir, f"seed_{seed_qid}.json")

    def get(self, seed_qid):
        if seed_qid in self._mem:
            return self._mem[seed_qid]
        p = self.path(seed_qid)
        if not self.force and os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                self._mem[seed_qid] = json.load(f)
            return self._mem[seed_qid]
        return None

    def put(self, seed_qid, entry):
        self._mem[seed_qid] = entry
        atomic_write(self.path(seed_qid), json.dumps(entry, ensure_ascii=False, sort_keys=True))

    def complete(self, seed_qid):
        e = self.get(seed_qid)
        if not e:
            return False
        if e.get("hop1") is None:
            return False
        if e["hop1"].get("result_rows", 0) == 0:
            return True                      # 无出边：合法空结果，不再请求 2 跳
        return e.get("hop2") is not None


def hop_entry(resp, rows, query, edges=None):
    return {
        "query": query,
        "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
        "response_sha256": resp.sha256,
        "http_status": resp.status,
        "attempts": resp.attempts,
        "latency_ms": resp.latency_ms,
        "result_rows": rows,
        "bytes": resp.bytes,
        "fetched_at": resp.fetched_at,
        "edges": edges or [],
    }


def fetch_seed(client, cache, seed_qid):
    """抓取单种子 1—2 跳；返回 (entry, fail)。fail 为 None 表示成功。"""
    entry = cache.get(seed_qid) or {"seed_qid": seed_qid, "hop1": None, "hop2": None,
                                    "mids_expanded": 0, "truncated": False}

    if entry.get("hop1") is None:
        q1 = sq.hop1_query(seed_qid)
        r1 = client.select(q1, accept=ACCEPT, kind="hop1", label=seed_qid)
        if not r1.ok:
            return entry, {"hop": 1, "fail_type": "http_error" if r1.status else "network_error",
                           "http_status": r1.status, "attempts": r1.attempts,
                           "error": (r1.error or "")[:300]}
        edges1 = sq.parse_hop1(r1.text)
        entry["hop1"] = hop_entry(r1, len(sq.parse_tsv(r1.text)), q1, [list(e) for e in edges1])
        entry["fetched_at_first"] = r1.fetched_at
        cache.put(seed_qid, entry)

    edges1 = [tuple(e) for e in entry["hop1"]["edges"]]
    if not edges1:
        entry["hop2"] = None
        entry["mids_expanded"] = 0
        entry["truncated"] = False
        cache.put(seed_qid, entry)
        return entry, None

    if entry.get("hop2") is None:
        mids = sq.mids_for_expansion(edges1)
        q2 = sq.hop2_query(seed_qid, mids)
        r2 = client.select(q2, accept=ACCEPT, kind="hop2", label=f"{seed_qid}/{len(mids)}mids")
        if not r2.ok:
            return entry, {"hop": 2, "fail_type": "http_error" if r2.status else "network_error",
                           "http_status": r2.status, "attempts": r2.attempts,
                           "error": (r2.error or "")[:300]}
        edges2 = sq.parse_hop2(r2.text)
        entry["hop2"] = hop_entry(r2, len(sq.parse_tsv(r2.text)), q2,
                                  [list(e) for e in edges2])
        entry["mids_expanded"] = len(mids)
        entry["mids_total"] = len({o for _, o in edges1})
        entry["truncated"] = len(sq.parse_tsv(r2.text)) >= sq.HOP2_ROW_LIMIT
        entry["fetched_at_last"] = r2.fetched_at
        cache.put(seed_qid, entry)
    return entry, None


def ensure_seeds(client, cache, seeds, verbose=True):
    """按顺序确保 seeds 全部有缓存；返回失败列表（每条带 fail_type 与 attempts）。"""
    failed = []
    total = len(seeds)
    t0 = time.time()
    for i, seed in enumerate(seeds, 1):
        if cache.complete(seed):
            continue
        entry, fail = fetch_seed(client, cache, seed)
        if fail:
            failed.append({"seed_qid": seed, **fail})
            if verbose:
                print(f"  [fail] {seed}: {fail['fail_type']} status={fail['http_status']} "
                      f"attempts={fail['attempts']}", flush=True)
        else:
            e = cache.get(seed)
            n = len(e["hop1"]["edges"]) + (len(e["hop2"]["edges"]) if e.get("hop2") else 0)
            if verbose:
                print(f"  [{i}/{total}] {seed} edges={n} "
                      f"truncated={e.get('truncated')} elapsed={time.time() - t0:.0f}s", flush=True)
    return failed


# ---------------- 标签 ----------------

def load_existing_labels(path):
    labels = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rec = json.loads(line)
                    labels[rec["qid"]] = rec
    return labels


def collect_nodes(ordered_seeds, cache):
    """按 种子 -> 1 跳邻居 -> 2 跳邻居 的优先级收集子图节点（有上限，防标签请求爆炸）。"""
    ordered, seen = [], set()

    def add(q):
        if q and q not in seen:
            seen.add(q)
            ordered.append(q)
        return len(ordered) >= LABEL_MAX_NODES

    for s in ordered_seeds:
        if add(s):
            return ordered
    for s in ordered_seeds:
        e = cache.get(s)
        if e and e.get("hop1"):
            for _, o in e["hop1"]["edges"]:
                if add(o):
                    return ordered
    for s in ordered_seeds:
        e = cache.get(s)
        if e and e.get("hop2"):
            for _, _, o2 in e["hop2"]["edges"]:
                if add(o2):
                    return ordered
    return ordered


def ensure_labels(client, qids, labels_path, force=False, refresh_missing=False,
                  allow_network=True, verbose=True):
    """批量取 hi/en/mul 标签写入 labels.jsonl；已存在且非 force 的跳过。

    refresh_missing（v1.1.2 审查建议）：已存在但 hi/en/mul 全空的条目重抓一次，
    用于补齐只有语言中立标签（@mul）的种子。
    """
    existing = {} if force else load_existing_labels(labels_path)
    empty = {lang: None for lang in sq.LABEL_LANGS}
    todo = [q for q in qids if q not in existing]
    if refresh_missing:
        retry = [q for q in qids
                 if q in existing and not any(existing[q].get(lang) for lang in sq.LABEL_LANGS)]
        todo = retry + [q for q in todo if q not in set(retry)]
    fetched = {}
    total = len(todo)
    if total and not allow_network:
        if verbose:
            print(f"  [label] offline：跳过 {total} 个未缓存标签，按 unresolved 落盘", flush=True)
        total = 0
        todo = []
    if total:
        batches = math.ceil(total / sq.LABEL_BATCH)
        for bi in range(batches):
            batch = todo[bi * sq.LABEL_BATCH:(bi + 1) * sq.LABEL_BATCH]
            q = sq.label_query(batch)
            r = client.select(q, accept=ACCEPT, kind="label", label=f"batch{bi + 1}/{batches}")
            if not r.ok:
                if verbose:
                    print(f"  [label-fail] batch {bi + 1}/{batches} status={r.status} "
                          f"attempts={r.attempts}", flush=True)
                continue
            fetched.update(sq.parse_labels(r.text))
            fetched_meta = (r.fetched_at, r.sha256)
            for qid in batch:
                lab = fetched.get(qid, empty)
                existing[qid] = {"qid": qid, **{lang: lab.get(lang) for lang in sq.LABEL_LANGS},
                                 "source": "qlever:rdfs:label",
                                 "fetched_at": fetched_meta[0],
                                 "response_sha256": fetched_meta[1]}
            if verbose:
                print(f"  [label] batch {bi + 1}/{batches} rows={len(sq.parse_tsv(r.text))} "
                      f"({(bi + 1) * sq.LABEL_BATCH}/{total})", flush=True)
    # 补齐未请求到的节点（超出上限或批次失败）为空标签，保持 qid 全覆盖
    for qid in qids:
        existing.setdefault(qid, {"qid": qid, **empty,
                                  "source": "unresolved", "fetched_at": None,
                                  "response_sha256": None})
    lines = [json.dumps(existing[q], ensure_ascii=False, sort_keys=True) for q in sorted(existing)]
    atomic_write(labels_path, "\n".join(lines) + ("\n" if lines else ""))

    def first_lang(q):
        for lang in sq.LABEL_LANGS:
            if existing.get(q, {}).get(lang):
                return lang
        return None
    langs = [first_lang(q) for q in qids]
    stats = {"nodes": len(qids),
             "hi": langs.count("hi"),
             "en_fallback": langs.count("en"),
             "mul_fallback": langs.count("mul"),
             "missing": langs.count(None),
             "fetched_this_run": total}
    return existing, stats


# ---------------- 记录装配 ----------------

def tri_key(t):
    s, p, o = t
    return (int(s[1:]) if s[1:].isdigit() else 0,
            int(p[1:]) if p[1:].isdigit() else 0,
            int(o[1:]) if o[1:].isdigit() else 0)


def build_records(split, samples, cache, labels, baseline_path=None):
    """按 processed 顺序装配快照记录；返回 (records, failed)。"""
    records, failed = [], []
    for rec in samples:
        seed_qids = []
        for q in rec["gold_entities"]:
            if q not in seed_qids:
                seed_qids.append(q)
        missing = [s for s in seed_qids if not cache.complete(s)]
        if missing:
            failed.append({"qid": rec["qid"], "split": split, "seed_qid": seed_qids[0],
                           "seed_qids": seed_qids, "missing_seeds": missing,
                           "fail_type": "seed_fetch_failed", "attempts": None,
                           "http_status": None, "error": "cached fetch incomplete",
                           "ts": qc.now_iso()})
            continue

        triples = set()
        seeds_meta = []
        for s in seed_qids:
            e = cache.get(s)
            for p, o in e["hop1"]["edges"]:
                triples.add((s, p, o))
            h2 = e.get("hop2")
            if h2:
                for o1, p2, o2 in h2["edges"]:
                    triples.add((o1, p2, o2))
            seeds_meta.append({
                "seed_qid": s,
                "hop1": {k: v for k, v in e["hop1"].items() if k != "edges"},
                "hop2": {k: v for k, v in h2.items() if k != "edges"} if h2 else None,
                "edges": {"hop1": len(e["hop1"]["edges"]),
                          "hop2": len(h2["edges"]) if h2 else 0},
                "mids_expanded": e.get("mids_expanded", 0),
                "mids_total": e.get("mids_total"),
                "truncated": bool(e.get("truncated")),
            })

        primary = seeds_meta[0]
        prim_fetch = primary["hop2"] or primary["hop1"]
        prim_kind = "hop2" if primary["hop2"] else "hop1"
        primary_seed = primary["seed_qid"]
        lab = labels.get(primary_seed) or {}
        lang_used = next((lang for lang in sq.LABEL_LANGS if lab.get(lang)), None)
        has_hop2 = any(m["hop2"] for m in seeds_meta)
        hop = 2 if has_hop2 else (1 if triples else 0)

        # 同源证据（v1.1.2 M2）：贡献 triples 的全部 seed/hop 响应哈希，按 seeds[] 顺序展平
        response_sha256s = []
        for m in seeds_meta:
            if m["hop1"]:
                response_sha256s.append(m["hop1"]["response_sha256"])
            if m["hop2"]:
                response_sha256s.append(m["hop2"]["response_sha256"])

        # 标签覆盖：本记录子图涉及的实体节点中有多少已写入 labels.jsonl
        nodes = {t[0] for t in triples} | {t[2] for t in triples} | set(seed_qids)
        labeled = sum(1 for n in nodes
                      if any(labels.get(n, {}).get(lang) for lang in sq.LABEL_LANGS))
        hi_n = sum(1 for n in nodes if labels.get(n, {}).get("hi"))

        # 截断语义（v1.1.3 / M4-N2）：行上限、邻居上限分别判定，并给出四分类 truncated_by
        row_capped = any(m["hop2"] and m["hop2"]["result_rows"] >= sq.HOP2_ROW_LIMIT
                         for m in seeds_meta)
        nb_capped = any(m["mids_total"] is not None and m["mids_expanded"] < m["mids_total"]
                        for m in seeds_meta)
        if row_capped and nb_capped:
            truncated_by = "both"
        elif row_capped:
            truncated_by = "rows"
        elif nb_capped:
            truncated_by = "neighbors"
        else:
            truncated_by = "none"

        # 记录级抓取时间（N1）：该记录全部响应的最早/最晚 fetched_at
        stamps = [h["fetched_at"] for m in seeds_meta for h in (m["hop1"], m["hop2"])
                  if h and h.get("fetched_at")]
        fetched_at = min(stamps) if stamps else prim_fetch["fetched_at"]
        fetched_at_last = max(stamps) if stamps else prim_fetch["fetched_at"]

        records.append({
            "qid": rec["qid"],
            "split": split,
            "seed_qid": primary_seed,
            "seed_qids": seed_qids,
            "hop": hop,
            "triples": [list(t) for t in sorted(triples, key=tri_key)],
            "query": prim_fetch["query"],
            "query_hop": prim_kind,
            "fetched_at": fetched_at,
            "fetched_at_last": fetched_at_last,
            "primary_response_sha256": prim_fetch["response_sha256"],
            "primary_response_scope": ("仅主 seed（seed_qid）的 2 跳响应" if prim_kind == "hop2"
                                       else "仅主 seed（seed_qid）的 1 跳响应（该 seed 无 2 跳）"),
            "response_sha256s": response_sha256s,
            "http_status": prim_fetch["http_status"],
            "attempts": prim_fetch["attempts"],
            "latency_ms": prim_fetch["latency_ms"],
            "result_rows": prim_fetch["result_rows"],
            "source": "qlever-wikidata",
            "labels": {lang: lab.get(lang) for lang in sq.LABEL_LANGS},
            "labels_meta": {
                "source": "qlever:rdfs:label",
                "lang_preference": list(sq.LABEL_LANGS),
                "lang_used": lang_used,
                "fallback_en": lang_used == "en",
                "fallback_mul": lang_used == "mul",
                "file": "data/snapshot/labels.jsonl",
                "coverage": {"nodes": len(nodes), "labeled": labeled, "hi": hi_n},
            },
            "seeds": seeds_meta,
            "truncated": row_capped,
            "neighbor_capped": nb_capped,
            "truncated_by": truncated_by,
            "unreachable": not triples,
            "fail_type": "no_edges_1_2hop" if not triples else None,
        })
    return records, failed


def fetch_window_of(records):
    """记录中真实抓取时间戳的 min/max（取 seeds[] 每次响应的 fetched_at，不用装配时间）。"""
    stamps = [h["fetched_at"] for r in records for s in r.get("seeds", [])
              for h in (s["hop1"], s["hop2"]) if h and h.get("fetched_at")]
    if not stamps:
        return {"first": None, "last": None}
    return {"first": min(stamps), "last": max(stamps)}


# ---------------- manifest ----------------

def collect_request_stats(log_path):
    """从抓取日志累计请求数与重试次数（跨轮次累计，反映真实工作量）。"""
    ok, attempts, retries, http429, bytes_total = 0, 0, 0, 0, 0
    if not os.path.exists(log_path):
        return {"requests": 0, "attempts": 0, "retries": 0, "http_429": 0, "bytes": 0}
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("kind") == "index_stats":
                continue
            attempts += 1
            if r.get("attempt", 0) > 0:
                retries += 1
            if r.get("http_status") == 429:
                http429 += 1
            if r.get("http_status") == 200:
                ok += 1
                bytes_total += r.get("bytes", 0)
    return {"requests": ok, "attempts": attempts, "retries": retries,
            "http_429": http429, "bytes": bytes_total}


def split_entry(split, path, records, failed, assembly_window):
    """S4 划分条目：started_at/finished_at 取真实抓取时间，装配时间单列 assembly_window。"""
    fw = fetch_window_of(records)
    return {
        "file": f"{split}.jsonl",
        "records": len(records),
        "expected": EXPECTED[split],
        "failed": len(failed),
        "sha256": sha256_file(path) if os.path.exists(path) else None,
        "bytes": os.path.getsize(path) if os.path.exists(path) else 0,
        "started_at": fw["first"],
        "finished_at": fw["last"],
        "fetch_window": fw,
        "assembly_window": assembly_window,
        "hop_counts": None,
    }


def write_manifest(index_pinned, index_latest, labels_stats, params, splits_running,
                   fetch_window, assembly_window, this_round, verbose=True):
    path = os.path.join(SNAPSHOT_DIR, "manifest.json")
    old = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
    splits = dict(old.get("splits", {}))
    splits.update(splits_running)
    for sp in SPLITS:
        if sp not in splits:
            splits[sp] = {"file": f"{sp}.jsonl", "records": 0, "expected": EXPECTED[sp],
                          "failed": 0, "sha256": None, "bytes": 0,
                          "started_at": None, "finished_at": None,
                          "fetch_window": {"first": None, "last": None},
                          "assembly_window": None, "hop_counts": None}
    log_path = os.path.join(SNAPSHOT_DIR, "fetch_log.jsonl")
    req = collect_request_stats(log_path)
    labels_meta = labels_metadata()
    labels_refresh = labels_refresh_window(log_path, fetch_window.get("last"))
    labels_block = dict(labels_stats)
    labels_block.update(labels_meta)
    labels_block["fetched_this_assembly"] = labels_stats.get("fetched_this_run", 0)
    labels_block["window_note"] = ("window 为标签条目 fetched_at 的全跨度（含 11:39 的 5 种子 probe 轮次）；"
                                   "子图抓取结束后的标签抓取/刷新见 labels_refresh_window")
    labels_block["counted_note"] = ("fetched_this_run 只统计本轮装配新取的标签（子图抓取不计入）；"
                                    "标签实际抓取/刷新发生在 labels_refresh_window，"
                                    "晚于子图 fetch_window。")
    complete = all(splits[sp]["records"] == EXPECTED[sp] and splits[sp]["failed"] == 0
                   for sp in SPLITS)
    pinned = index_pinned or {}
    latest = index_latest or {}
    name = pinned.get("name_index") or latest.get("name-index") or ""
    dates = re.findall(r"from (\d{2})\.(\d{2})\.(\d{4})", name)
    iso = lambda d: f"{d[2]}-{d[1]}-{d[0]}"
    all_dump = iso(dates[0]) if dates else "unknown"
    lex_dump = iso(dates[1]) if len(dates) > 1 else "unknown"
    trip = pinned.get("num_triples") or latest.get("num-triples-normal")
    git = pinned.get("git_hash") or latest.get("git-hash-index")
    manifest = {
        "manifest_version": "1.2.0",
        "project": "hi-wikidata-multihop-qa",
        "source": {
            "name": "qlever-wikidata",
            "endpoint": qc.ENDPOINT,
            "spec_endpoint": qc.ENDPOINT_SPEC,
            "index_id": f"wikidata-dump-{all_dump}-git{git}",
            "index_description": (
                f"Wikidata dump {all_dump}（latest-all.ttl.bz2 {all_dump} + "
                f"latest-lexemes.ttl.bz2 {lex_dump}），{trip:,} triples（index_observed_at 观测），"
                "索引标注 updated LIVE"),
            "index_observed_at": pinned.get("observed_at"),
            "index_num_triples": trip,
            "index_num_triples_latest": (latest.get("num-triples-normal") if latest
                                         else old.get("source", {}).get("index_num_triples_latest")),
            "index_latest_observed_at": (latest.get("_observed_at") if latest
                                         else old.get("source", {}).get("index_latest_observed_at")),
            "stats_url": qc.ENDPOINT + "?cmd=stats",
            "index_name": name,
            "index_git_hash": git,
            "note": ("第三方全量 Wikidata 索引（QLever 公共实例），非官方 query.wikidata.org 端点。"
                     "规格登记地址 spec_endpoint 对 /api/wikidata 返回 308 永久重定向至 endpoint，"
                     "抓取直接请求 endpoint。index_id/index_description/index_observed_at 取自抓取窗口内的一次 stats "
                     "读数并锁定（data/snapshot/index_observation.json）；索引标注 "
                     "updated LIVE，后续读数的三元组数见 index_num_triples_latest。"
                     "论文表 2 引用 fetch_window，不得引用装配时间。"),
        },
        "params": params,
        "data_version": data_version_block(),
        "fetch_window": fetch_window,
        "assembly_window": assembly_window,
        "labels_refresh_window": labels_refresh,
        # R1：截断计数的顶层汇总（与 splits[].truncation 同源，自检交叉断言）
        "truncated_records": {**{sp: splits[sp]["truncated_records"] for sp in SPLITS},
                              "total": sum(splits[sp]["truncated_records"] for sp in SPLITS)},
        "truncated_by": {k: sum(splits[sp]["truncation"][k] for sp in SPLITS)
                         for k in ("both", "rows", "neighbors", "none")},
        "splits": {sp: splits[sp] for sp in SPLITS},
        "totals": {
            "requests": req["requests"],
            "requests_attempts": req["attempts"],
            "retries": req["retries"],
            "http_429": req["http_429"],
            "response_bytes": req["bytes"],
            "requests_scope": "cumulative：fetch_log.jsonl 全量累计（含 probe 与各补抓轮次）",
            "this_round": this_round,
            "records": sum(splits[sp]["records"] for sp in SPLITS),
            "failed": sum(splits[sp]["failed"] for sp in SPLITS),
        },
        "labels": labels_block,
        "status": "complete" if complete else "partial",
        "created_at": qc.now_iso(),
        "generated_by": f"src/snapshot/fetch_subgraph.py@v{MODULE_VERSION} (git {git_commit()})",
    }
    atomic_write(path, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=False))
    if verbose:
        print(f"[manifest] status={manifest['status']} records={manifest['totals']['records']} "
              f"failed={manifest['totals']['failed']} -> {path}", flush=True)
    return manifest


def pin_index_observation(client, force=False, offline=False, verbose=True):
    """锁定本次抓取的索引观测（index_id / 描述 / 观测时刻）。

    索引为 LIVE，三元组数会变；因此把抓取期间的首次 stats 读数落到
    data/snapshot/index_observation.json，后续装配一律沿用，避免 manifest 每次换值。
    同时再读一次最新 stats 记入 index_num_triples_latest 以说明 LIVE 增长。
    """
    state_path = os.path.join(SNAPSHOT_DIR, "index_observation.json")
    state = None
    if os.path.exists(state_path) and not force:
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    if offline:
        # X3：离线装配不请求 stats，沿用已锁定的观测；latest 由 manifest 旧值继承
        if verbose:
            print(f"[index] offline：沿用 index_observation.json（{state.get('observed_at') if state else None}）",
                  flush=True)
        return state, None
    latest = client.get_json("stats")
    if latest:
        latest["_observed_at"] = qc.now_iso()
    if state is None:
        if not latest:
            return None, latest
        state = {"observed_at": latest["_observed_at"],
                 "name_index": latest.get("name-index"),
                 "git_hash": latest.get("git-hash-index"),
                 "num_triples": latest.get("num-triples-normal"),
                 "server_version": latest.get("version-server"),
                 "pinned_note": "抓取期间首次 stats 读数，锁定为 manifest 的索引观测"}
        atomic_write(state_path, json.dumps(state, ensure_ascii=False, indent=2))
        if verbose:
            print(f"[index] 锁定观测 {state['observed_at']} triples={state['num_triples']}", flush=True)
    return state, latest


def labels_metadata():
    """labels.jsonl 的文件级元数据（N3）：SHA256、条数、生成时间窗（由条目的 fetched_at 求）。"""
    path = os.path.join(SNAPSHOT_DIR, "labels.jsonl")
    if not os.path.exists(path):
        return {"file": None, "sha256": None, "records": 0,
                "window": {"first": None, "last": None}}
    stamps = []
    records = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            records += 1
            rec = json.loads(line)
            if rec.get("fetched_at"):
                stamps.append(rec["fetched_at"])
    return {"file": "labels.jsonl", "sha256": sha256_file(path), "records": records,
            "bytes": os.path.getsize(path),
            "window": {"first": min(stamps) if stamps else None,
                       "last": max(stamps) if stamps else None}}


def labels_refresh_window(log_path, fetch_end=None):
    """标签抓取/刷新时间窗（N3）：取子图抓取结束之后发生的标签轮次。

    按请求间隔 > 600s 切分轮次，只保留在子图 fetch 结束之后开始的轮次
    （早期 probe 轮次不计），返回整体窗口 + 各轮明细。
    """
    rounds, cur = [], []
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                if r.get("kind") != "label":
                    continue
                if cur and r["ts_start"] - cur[-1]["ts_end"] > 600:
                    rounds.append(cur)
                    cur = []
                cur.append(r)
        if cur:
            rounds.append(cur)
    if fetch_end:
        rounds = [r for r in rounds if qc.from_ts(r[0]["ts_start"]) >= fetch_end]
    if not rounds:
        return {"first": None, "last": None, "rounds": [],
                "note": "无子图抓取结束后的标签请求记录"}
    first = qc.from_ts(min(r["ts_start"] for rd in rounds for r in rd))
    last = qc.from_ts(max(r["ts_end"] for rd in rounds for r in rd))
    detail = [{"requests": len(rd), "first": qc.from_ts(rd[0]["ts_start"]),
               "last": qc.from_ts(rd[-1]["ts_end"])} for rd in rounds]
    return {"first": first, "last": last,
            "requests": sum(len(rd) for rd in rounds),
            "rounds": detail,
            "note": ("标签在子图抓取完成后单独抓取/刷新，因此晚于 fetch_window；"
                     "labels.fetched_this_run 只统计本轮装配新取的标签，与子图抓取无关。")}


def data_version_block():
    proc = {}
    for sp in SPLITS:
        p = os.path.join(PROCESSED_DIR, f"mintaka_{sp}_hi_multihop_entity.jsonl")
        proc[sp] = sha256_file(p) if os.path.exists(p) else None
    raw = {}
    sums = os.path.join(RAW_DIR, "SHA256SUMS")
    if os.path.exists(sums):
        with open(sums, encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 2:
                    raw[os.path.basename(parts[1])] = parts[0]
    return {"processed_files": proc, "raw_files": raw or None}


# ---------------- 主流程 ----------------

def plan(all_samples, limit_seeds=None):
    rows = []
    seen_global = set()
    for sp in SPLITS:
        samples = all_samples[sp]
        seeds = []
        for rec in samples:
            for q in rec["gold_entities"]:
                if q not in seeds:
                    seeds.append(q)
        new_seeds = [s for s in seeds if s not in seen_global]
        seen_global.update(seeds)
        if limit_seeds:
            new_seeds = new_seeds[:limit_seeds]
        rows.append({"split": sp, "samples": len(samples), "unique_seeds": len(seeds),
                     "new_seeds_this_run": len(new_seeds), "seed_list": new_seeds})
    return rows


def main():
    ap = argparse.ArgumentParser(description="节点 3：QLever 1—2 跳离线快照抓取")
    ap.add_argument("--split", default="all", choices=["all"] + SPLITS)
    ap.add_argument("--dry-run", action="store_true", help="只打印请求计划，不发请求")
    ap.add_argument("--probe", type=int, default=0, help="实抓 N 个种子作为样例（含 dry-run 计划）")
    ap.add_argument("--limit-seeds", type=int, default=0, help="仅抓每划分前 N 个新种子（调试）")
    ap.add_argument("--force", action="store_true", help="忽略缓存与已有标签，全部重抓")
    ap.add_argument("--offline", action="store_true",
                    help="离线装配：不发任何请求（跳过 stats 与标签补抓），仅用 cache/ 与既有 index_observation.json")
    ap.add_argument("--refresh-labels", action="store_true",
                    help="对 hi/en/mul 全空的已有标签条目重抓一次（不动子图缓存）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    verbose = not args.quiet
    targeted = SPLITS if args.split == "all" else [args.split]

    all_samples = {sp: load_processed(sp) for sp in SPLITS}
    for sp in SPLITS:
        if len(all_samples[sp]) != EXPECTED[sp]:
            print(f"[致命] {sp} 处理条数 {len(all_samples[sp])} != 期望 {EXPECTED[sp]}；先查节点 2 产物",
                  file=sys.stderr)
            return 2

    # probe：只取 dev 的前 N 个唯一种子，并挑出这些种子即可覆盖的样本，用于确认字段齐全
    probe_seeds, probe_samples = None, None
    if args.probe > 0:
        targeted = ["dev"]
        dev = all_samples["dev"]
        seeds = []
        for rec in dev:
            for q in rec["gold_entities"]:
                if q not in seeds:
                    seeds.append(q)
        probe_seeds = seeds[:args.probe]
        pset = set(probe_seeds)
        probe_samples = [r for r in dev if all(q in pset for q in r["gold_entities"])][:args.probe]

    rows = plan(all_samples, args.limit_seeds or None)
    total_new = sum(r["new_seeds_this_run"] for r in rows)
    print("=== 节点 3 请求计划（1—2 跳，QPS<=1，重试<=3）===", flush=True)
    for r in rows:
        print(f"  {r['split']:5s} 样本 {r['samples']:4d}  唯一种子 {r['unique_seeds']:4d}  "
              f"本轮待抓种子 {r['new_seeds_this_run']:4d}", flush=True)
    if args.probe > 0:
        total_new = len(probe_seeds)
        print(f"  [probe] 仅实抓 dev 前 {args.probe} 个唯一种子 {probe_seeds}，"
              f"覆盖样本 {len(probe_samples)} 条", flush=True)
    est_subgraph = 2 * total_new
    est_labels = math.ceil(min(total_new * 3, LABEL_MAX_NODES) / sq.LABEL_BATCH)
    print(f"  合计：待抓种子 {total_new}；子图请求 {est_subgraph}"
          f"（每种子 1 跳 + 2 跳各 1 次）；标签请求约 {est_labels}（每批 {sq.LABEL_BATCH}）", flush=True)
    print(f"  限流：起始间隔 >= {qc.MIN_INTERVAL_S}s；超时 连接 {qc.CONNECT_TIMEOUT_S}s / "
          f"读取 {qc.READ_TIMEOUT_S}s；退避 {qc.BACKOFF_S} + 抖动<= {qc.BACKOFF_JITTER_S}s", flush=True)
    print(f"  端点：{qc.ENDPOINT}（规格登记 {qc.ENDPOINT_SPEC} 308 至该地址）", flush=True)
    print(f"  预估耗时：{est_subgraph * (qc.MIN_INTERVAL_S + 2.5) / 60:.0f} 分钟"
          f"（按每次请求约 2.5s + 1s 间隔粗估，仅参考）", flush=True)

    if args.probe <= 0 and args.dry_run:
        print("=== dry-run 结束：未发送任何请求 ===", flush=True)
        return 0

    # 实际抓取
    client = qc.QleverClient(log_path=os.path.join(SNAPSHOT_DIR, "fetch_log.jsonl"),
                             verbose=verbose, dry_run=args.offline)
    index_pinned, index_latest = pin_index_observation(client, force=args.force,
                                                      offline=args.offline, verbose=verbose)
    if index_pinned:
        print(f"[index] {index_pinned.get('name_index', '')[:60]}… "
              f"triples={index_pinned.get('num_triples')} observed_at={index_pinned.get('observed_at')}",
              flush=True)
    else:
        print("[index] 未能取得索引统计（继续，manifest 的 index_id 将为 null）", flush=True)

    cache = SeedCache(CACHE_DIR, force=args.force, verbose=verbose)
    if args.offline:
        missing = []
        for sp in targeted:
            for rec in (probe_samples if probe_samples is not None else all_samples[sp]):
                for q in rec["gold_entities"]:
                    if q not in missing and not cache.complete(q):
                        missing.append(q)
        if missing:
            print(f"[offline] 缓存缺少 {len(missing)} 个种子（例：{missing[:5]}），无法离线装配",
                  file=sys.stderr)
            return 3
        print(f"[offline] 缓存完整，离线装配：不发请求、fetch_log 不新增记录", flush=True)
    split_entries = {}
    per_split_failed = {}

    for sp in targeted:
        seeds = probe_seeds if probe_seeds is not None else []
        if probe_seeds is None:
            for rec in all_samples[sp]:
                for q in rec["gold_entities"]:
                    if q not in seeds:
                        seeds.append(q)
            if args.limit_seeds:
                seeds = seeds[:args.limit_seeds]
        print(f"\n=== {sp}: 种子 {len(seeds)} 个（缓存命中自动跳过）===", flush=True)
        t0 = time.time()
        failed = ensure_seeds(client, cache, seeds, verbose=verbose)
        print(f"  {sp} 抓取阶段结束：{time.time() - t0:.0f}s，失败种子 {len(failed)}", flush=True)
        per_split_failed[sp] = failed

    # 标签：按 种子 -> 1 跳 -> 2 跳 的顺序收集本次涉及的节点
    ordered_seeds = []
    for sp in targeted:
        for rec in (probe_samples if probe_samples is not None else all_samples[sp]):
            for q in rec["gold_entities"]:
                if q not in ordered_seeds:
                    ordered_seeds.append(q)
    nodes = collect_nodes(ordered_seeds, cache)
    print(f"\n=== 标签：待覆盖节点 {len(nodes)}（上限 {LABEL_MAX_NODES}）===", flush=True)
    labels_path = os.path.join(SNAPSHOT_DIR, "labels.jsonl")
    labels, labels_stats = ensure_labels(client, nodes, labels_path, force=args.force,
                                        refresh_missing=args.refresh_labels,
                                        allow_network=not args.offline, verbose=verbose)
    labels_stats["scope"] = "seed + 1-hop + 2-hop nodes（上限内，按此优先级）"
    labels_stats["source"] = "qlever:rdfs:label（lang=hi 优先，缺失回退 en，再回退 mul）"
    print(f"  标签统计：{labels_stats}", flush=True)

    # 装配与落盘
    print("\n=== 装配记录 ===", flush=True)
    global_fetch_window = {"first": None, "last": None}
    assembly_started = qc.now_iso()
    for sp in targeted:
        if probe_samples is not None:
            samples = probe_samples
        elif args.limit_seeds:
            samples = all_samples[sp][:args.limit_seeds]
        else:
            samples = all_samples[sp]
        records, build_failed = build_records(sp, samples, cache, labels)
        failed = build_failed + per_split_failed.get(sp, [])
        # 失败样本单独落盘，成功后整体重写该划分
        fpath = os.path.join(SNAPSHOT_DIR, f"failed_{sp}.jsonl")
        atomic_write(fpath, "".join(json.dumps(f, ensure_ascii=False, sort_keys=True) + "\n"
                                    for f in failed))
        body = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
        target = (os.path.join(RESULTS_DIR, "node3_dryrun_sample.jsonl") if probe_samples is not None
                  else os.path.join(SNAPSHOT_DIR, f"{sp}.jsonl"))
        atomic_write(target, body)
        assembly_window = {"started_at": assembly_started, "finished_at": qc.now_iso()}
        entry = split_entry(sp, target, records, failed, assembly_window)
        fw = entry["fetch_window"]
        if fw["first"] and (global_fetch_window["first"] is None
                            or fw["first"] < global_fetch_window["first"]):
            global_fetch_window["first"] = fw["first"]
        if fw["last"] and (global_fetch_window["last"] is None
                           or fw["last"] > global_fetch_window["last"]):
            global_fetch_window["last"] = fw["last"]
        entry["hop_counts"] = {str(h): sum(1 for r in records if r["hop"] == h) for h in (0, 1, 2)}
        entry["unreachable"] = sum(1 for r in records if r["unreachable"])
        entry["truncated_records"] = sum(1 for r in records if r["truncated"])
        entry["neighbor_capped_records"] = sum(1 for r in records if r["neighbor_capped"])
        by = {k: sum(1 for r in records if r["truncated_by"] == k)
              for k in ("rows", "neighbors", "both", "none")}
        entry["truncation"] = {**by, "total_records": len(records),
                               "truncated_records": entry["truncated_records"],
                               "any_truncated": by["rows"] + by["neighbors"] + by["both"]}
        entry["avg_triples"] = round(sum(len(r["triples"]) for r in records) / max(1, len(records)), 1)
        split_entries[sp] = entry
        print(f"  {sp}: records={entry['records']} failed={entry['failed']} "
              f"sha256={entry['sha256'][:16] if entry['sha256'] else None}... "
              f"size={entry['bytes'] / 1e6:.2f}MB hop={entry['hop_counts']} "
              f"unreachable={entry['unreachable']} truncated={entry['truncated_records']} "
              f"neighbor_capped={entry['neighbor_capped_records']} "
              f"fetch={entry['fetch_window']['first']}~{entry['fetch_window']['last']}", flush=True)
        if args.probe:
            print("\n--- 样例记录（第 1 条，截断展示）---", flush=True)
            if records:
                sample = dict(records[0])
                sample["triples"] = sample["triples"][:5] + [["...", "共", str(len(records[0]["triples"]))]]
                sample["query"] = sample["query"][:400] + " ..."
                print(json.dumps(sample, ensure_ascii=False, indent=2)[:4000], flush=True)

    if args.probe:
        print("\n=== probe 结束（未写正式划分文件；样例见 results/node3_dryrun_sample.jsonl）===",
              flush=True)
        return 0

    params = {
        "offline": bool(args.offline),
        "max_hops": 2,
        "qps": 1,
        "min_interval_s": qc.MIN_INTERVAL_S,
        "max_retries": qc.MAX_RETRIES,
        "backoff_s": list(qc.BACKOFF_S),
        "backoff_jitter_s": qc.BACKOFF_JITTER_S,
        "cooldown_429_s": qc.COOLDOWN_429_S,
        "budget_window_s": qc.BUDGET_WINDOW_S,
        "budget_max_window_s": qc.BUDGET_MAX_QUERY_S,
        "user_agent": qc.USER_AGENT,
        "timeout_s": [qc.CONNECT_TIMEOUT_S, qc.READ_TIMEOUT_S],
        "accept": ACCEPT,
        "hop1_row_limit": sq.HOP1_ROW_LIMIT,
        "hop2_row_limit": sq.HOP2_ROW_LIMIT,
        "hop2_max_mids": sq.HOP2_MAX_MIDS,
        "hop1_order_by": False,
        "hop2_order_by": False,
        "label_batch": sq.LABEL_BATCH,
        "label_langs": list(sq.LABEL_LANGS),
        "label_max_nodes": LABEL_MAX_NODES,
        "truncation_policy": ("truncated = hop2 响应行数达到 hop2_row_limit（可能截断）；"
                              "neighbor_capped = 参与展开的邻居数 < 一键邻居总数；"
                              "truncated_by ∈ {rows, neighbors, both, none} 为二者四分类；"
                              "hop1_order_by/hop2_order_by 均为 false，达上限时返回子集取决于"
                              "执行计划与索引状态（索引 updated LIVE）"),
    }
    this_round = {"requests": client.stats["requests"], "attempts": client.stats["attempts"],
                  "retries": client.stats["retries"], "http_429": client.stats["http_429"],
                  "bytes": client.stats["bytes"],
                  "scope": "本轮装配期间新发的请求（缓存命中不计；含标签补抓与索引统计）"}
    manifest = write_manifest(index_pinned, index_latest, labels_stats, params, split_entries,
                             global_fetch_window,
                             {"started_at": assembly_started, "finished_at": qc.now_iso()},
                             this_round, verbose=verbose)
    print(f"\n完成：status={manifest['status']}；"
          f"totals={manifest['totals']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
