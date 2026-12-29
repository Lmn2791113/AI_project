#!/usr/bin/env python3
"""节点 2 独立验证脚本（不复用被测脚本的任何函数，全部按 plan_spec 重新实现口径）。

用法：python3 verify.py <项目根> [输出 json 路径]
输出：逐条用例结果 + 汇总通过率。
"""
import collections
import hashlib
import json
import os
import sys
import unicodedata

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
OUT = sys.argv[2] if len(sys.argv) > 2 else None
SPLITS = ["train", "dev", "test"]
CATS = ["movies", "music", "sports", "books", "geography", "politics", "videogames", "history"]
FIELDS = ["qid", "question_hi", "question_en", "gold_entities",
          "answer_qids", "answer_labels", "category", "complexity", "split"]
REASONS = ["missing_hi_translation", "not_multihop", "non_entity_answer",
           "no_question_entity_qid", "missing_gold_answer", "no_answer_qid"]
HOME_PREFIX = "/" + "home/"
TMP_PREFIX = "/" + "tmp/"
RESULTS = []


def rec(cid, item, expected, actual, ok, note=""):
    RESULTS.append({"id": cid, "item": item, "expected": expected,
                    "actual": actual, "pass": bool(ok), "note": note})


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def jl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def load(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return json.load(f)


# ---------------- 独立复算五条件（plan_spec S1 表达式逐字实现） ----------------
def conds(rec_):
    hi = (rec_.get("translations") or {}).get("hi")
    b1 = str(hi or "").strip() != ""
    b2 = rec_.get("complexityType") == "multihop"
    b3 = (rec_.get("answer") or {}).get("answerType") == "entity"
    ents = [e for e in (rec_.get("questionEntity") or [])
            if isinstance(e, dict) and e.get("entityType") == "entity"
            and isinstance(e.get("name"), str) and e["name"].startswith("Q")]
    b4 = len(ents) > 0
    ans = (rec_.get("answer") or {}).get("answer")
    ans_list = ans if isinstance(ans, list) else None
    b5 = ans_list is not None and any(
        isinstance(a, dict) and isinstance(a.get("name"), str) and a["name"].startswith("Q")
        for a in ans_list)
    reason = None
    if not b1:
        reason = "missing_hi_translation"
    elif not b2:
        reason = "not_multihop"
    elif not b3:
        reason = "non_entity_answer"
    elif not b4:
        reason = "no_question_entity_qid"
    elif not b5:
        reason = "missing_gold_answer" if not ans_list else "no_answer_qid"
    return (b1, b2, b3, b4, b5), reason


raw, expected_rows, expected_reasons, expected_funnel = {}, {}, {}, {}
for s in SPLITS:
    raw[s] = load(f"data/raw/mintaka/mintaka_{s}.json")
    rows, reasons = [], collections.Counter()
    cum = [0] * 6
    for r in raw[s]:
        cum[0] += 1
        flags, reason = conds(r)
        for i in range(5):
            if all(flags[:i + 1]):
                cum[i + 1] += 1
        if reason:
            reasons[reason] += 1
            continue
        gold = [e["name"] for e in (r.get("questionEntity") or [])
                if isinstance(e, dict) and e.get("entityType") == "entity"
                and isinstance(e.get("name"), str) and e["name"].startswith("Q")]
        aq, al = [], {}
        for a in ((r.get("answer") or {}).get("answer") or []):
            if isinstance(a, dict) and isinstance(a.get("name"), str) and a["name"].startswith("Q"):
                aq.append(a["name"])
                al[a["name"]] = a.get("label")
        rows.append({"qid": r["id"],
                     "question_hi": unicodedata.normalize("NFC", r["translations"]["hi"]).strip(),
                     "gold_entities": gold, "answer_qids": aq, "answer_labels": al,
                     "category": r.get("category")})
    expected_rows[s] = rows
    expected_reasons[s] = reasons
    expected_funnel[s] = cum

# ---------------- C1 下载与哈希 ----------------
sums = {}
with open(os.path.join(ROOT, "data/raw/mintaka/SHA256SUMS"), encoding="utf-8") as f:
    for line in f:
        line = line.rstrip("\n")
        if line:
            digest, name = line.split("  ", 1)
            sums[name] = digest
man = load("reports/download_manifest.json")
man_by_name = {os.path.basename(it["file"]): it for it in man["files"]}
NAMES = ["mintaka_train.json", "mintaka_dev.json", "mintaka_test.json", "evaluate.py"]

rec("T1.1", "四个原始文件存在且非空",
    "4 个文件均存在、字节数 > 0",
    ", ".join(f"{n}={os.path.getsize(os.path.join(ROOT, 'data/raw/mintaka', n))}"
              for n in NAMES),
    all(os.path.exists(os.path.join(ROOT, "data/raw/mintaka", n))
        and os.path.getsize(os.path.join(ROOT, "data/raw/mintaka", n)) > 0 for n in NAMES))

actual_sha = {n: sha256(os.path.join(ROOT, "data/raw/mintaka", n)) for n in NAMES}
rec("T1.2", "实测 SHA256 与 SHA256SUMS 一致",
    "4/4 一致", ", ".join(f"{n}.{'OK' if actual_sha[n] == sums.get(n) else 'MISMATCH'}" for n in NAMES),
    all(actual_sha[n] == sums.get(n) for n in NAMES))
rec("T1.3", "实测 SHA256 与 reports/download_manifest.json 一致",
    "4/4 一致",
    ", ".join(f"{n}.{'OK' if actual_sha[n] == (man_by_name.get(n) or {}).get('sha256') else 'MISMATCH'}"
              for n in NAMES),
    all(actual_sha[n] == (man_by_name.get(n) or {}).get("sha256") for n in NAMES))
rec("T1.4", "SHA256SUMS 条数 = manifest 条数 = 4",
    "4 / 4", f"{len(sums)} / {len(man['files'])}",
    len(sums) == 4 and len(man["files"]) == 4 and set(sums) == set(man_by_name) == set(NAMES))
BASE = os.environ.get("BASELINE_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
base_sums = {}
if os.path.exists(os.path.join(BASE, "data/raw/mintaka/SHA256SUMS")):
    with open(os.path.join(BASE, "data/raw/mintaka/SHA256SUMS"), encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if line:
                digest, name = line.split("  ", 1)
                base_sums[name] = digest
rec("T1.5", "副本 SHA256SUMS 与工作根基准完全一致",
    f"与 {BASE}/data/raw/mintaka/SHA256SUMS 相同（4 条）",
    f"副本 {len(sums)} 条 / 基准 {len(base_sums)} 条，"
    f"{'完全相同' if sums == base_sums else '存在差异'}",
    bool(base_sums) and sums == base_sums)

# ---------------- C2 筛选 ----------------
cnt = {s: len(jl(os.path.join(ROOT, f"data/processed/mintaka_{s}_hi_multihop_entity.jsonl")))
       for s in SPLITS}
rec("T2.1", "三份 JSONL 行数", "772 / 98 / 220",
    f"{cnt['train']} / {cnt['dev']} / {cnt['test']}",
    cnt == {"train": 772, "dev": 98, "test": 220})
rec("T2.1b", "行数与独立复算条数一致", "独立复算同值",
    " / ".join(str(len(expected_rows[s])) for s in SPLITS),
    all(cnt[s] == len(expected_rows[s]) for s in SPLITS))

stats = load("results/table1_stats.json")
fun = stats["filter_funnel"]
fun_steps = [x["step"] for x in fun["train"]]
rec("T2.2", "漏斗固定六步且顺序正确",
    "total, cond1_hi, cond2_multihop, cond3_entity, cond4_question_entity_qid, cond5_answer_qid",
    ",".join(fun_steps),
    fun_steps == ["total", "cond1_hi", "cond2_multihop", "cond3_entity",
                  "cond4_question_entity_qid", "cond5_answer_qid"]
    and all(len(fun[s]) == 6 for s in SPLITS))
funnel_vals = {s: [x["count"] for x in fun[s]] for s in SPLITS}
rec("T2.3", "漏斗各级取交集且单调不增",
    "逐级下降，末级 = 筛后条数",
    "; ".join(f"{s}={'<='.join(str(v) for v in funnel_vals[s])}" for s in SPLITS),
    all(all(a >= b for a, b in zip(v, v[1:])) for v in funnel_vals.values())
    and all(funnel_vals[s][-1] == cnt[s] for s in SPLITS))
rec("T2.4", "漏斗各级与独立复算一致（含 total=官方条数）",
    "; ".join(f"{s}={'/'.join(str(v) for v in expected_funnel[s])}" for s in SPLITS),
    "; ".join(f"{s}={'/'.join(str(v) for v in funnel_vals[s])}" for s in SPLITS),
    all(funnel_vals[s] == expected_funnel[s] for s in SPLITS))
rec("T2.5", "官方划分条数", "14000 / 2000 / 4000",
    " / ".join(str(stats["official_counts"][s]) for s in SPLITS),
    stats["official_counts"] == {"train": 14000, "dev": 2000, "test": 4000}
    and all(len(raw[s]) == stats["official_counts"][s] for s in SPLITS))

exl = stats["excluded_by_reason"]
rec("T2.6", "排除原因为 6 个原因码且顺序 = 执行顺序（1→5）",
    "6 个：" + "/".join(REASONS),
    "6 个：" + "/".join(list(exl["train"].keys())),
    all(list(exl[s].keys()) == REASONS for s in SPLITS))
rec("T2.7", "missing_gold_answer / no_answer_qid 计数",
    "40/2/9 与 0/0/0",
    f"{exl['train']['missing_gold_answer']}/{exl['dev']['missing_gold_answer']}/"
    f"{exl['test']['missing_gold_answer']} 与 "
    f"{exl['train']['no_answer_qid']}/{exl['dev']['no_answer_qid']}/{exl['test']['no_answer_qid']}",
    [exl[s]["missing_gold_answer"] for s in SPLITS] == [40, 2, 9]
    and [exl[s]["no_answer_qid"] for s in SPLITS] == [0, 0, 0])
rec("T2.8", "各原因之和 + 保留 = 输入（互斥归因）",
    "train 14000 / dev 2000 / test 4000",
    "; ".join(f"{s}={sum(exl[s].values())}+{cnt[s]}={sum(exl[s].values()) + cnt[s]}" for s in SPLITS),
    all(sum(exl[s].values()) + cnt[s] == stats["official_counts"][s] for s in SPLITS))
rec("T2.9", "每个原因码与独立复算一致",
    "; ".join(f"{s}=" + "/".join(str(expected_reasons[s][r]) for r in REASONS) for s in SPLITS),
    "; ".join(f"{s}=" + "/".join(str(exl[s][r]) for r in REASONS) for s in SPLITS),
    all(all(exl[s][r] == expected_reasons[s][r] for r in REASONS) for s in SPLITS))
rec("T2.10", "兜底规则未触发",
    'fallback_applied=false、reason 含 "220 >= 150"',
    f"fallback_applied={stats['fallback_applied']}、reason={stats['fallback_reason']}",
    stats["fallback_applied"] is False and "220" in str(stats["fallback_reason"])
    and "150" in str(stats["fallback_reason"]))

# ---------------- C3 字段契约 ----------------
rows = {s: jl(os.path.join(ROOT, f"data/processed/mintaka_{s}_hi_multihop_entity.jsonl"))
        for s in SPLITS}
bad_order = [(s, i) for s in SPLITS for i, r in enumerate(rows[s]) if list(r.keys()) != FIELDS]
rec("T3.1", "9 字段名称与顺序（全部记录）",
    " -> ".join(FIELDS),
    f"{sum(len(rows[s]) for s in SPLITS)} 条全部匹配" if not bad_order else f"{len(bad_order)} 条不符",
    not bad_order)

gold_dup = {s: sum(1 for r in rows[s] if len(set(r["gold_entities"])) < len(r["gold_entities"]))
            for s in SPLITS}
rec("T3.2", "gold_entities 保留重复（含重复 QID 的样本数）",
    "train 6 / dev 1 / test 2（plan_spec S2.2 第 1 条）",
    f"{gold_dup['train']} / {gold_dup['dev']} / {gold_dup['test']}",
    [gold_dup[s] for s in SPLITS] == [6, 1, 2])
gdist = stats["gold_entity_count_distribution"]
rec("T3.3", "gold_entities 个数分布（含重复）train 594/155/21/2",
    'train {"1":594,"2":155,"3":21,"4":2}',
    json.dumps(gdist["train"], ensure_ascii=False),
    gdist["train"] == {"1": 594, "2": 155, "3": 21, "4": 2}
    and all(sum(gdist[s].values()) == cnt[s] for s in SPLITS))
same_gold = all(rows[s][i]["gold_entities"] == expected_rows[s][i]["gold_entities"]
                for s in SPLITS for i in range(cnt[s]))
rec("T3.4", "gold_entities 内容/保序与原始数据独立复算一致", "逐条相同",
    "一致" if same_gold else "存在差异", same_gold)
bad_gold = [(s, r["qid"]) for s in SPLITS for r in rows[s]
            if not r["gold_entities"]
            or any(not (isinstance(q, str) and q.startswith("Q")) for q in r["gold_entities"])]
rec("T3.5", "gold_entities 全为 Q 开头字符串且非空", "0 例违例",
    f"{len(bad_gold)} 例违例", not bad_gold)

bad_aq = [(s, r["qid"]) for s in SPLITS for r in rows[s]
          if not r["answer_qids"]
          or any(not (isinstance(q, str) and q.startswith("Q")) for q in r["answer_qids"])]
rec("T3.6", "answer_qids 仅 QID、非空", "0 例违例", f"{len(bad_aq)} 例违例", not bad_aq)
rec("T3.7", "answer_qids 内容/顺序与原始数据独立复算一致",
    "逐条相同",
    "一致" if all(rows[s][i]["answer_qids"] == expected_rows[s][i]["answer_qids"]
                 for s in SPLITS for i in range(cnt[s])) else "存在差异",
    all(rows[s][i]["answer_qids"] == expected_rows[s][i]["answer_qids"]
        for s in SPLITS for i in range(cnt[s])))
bad_lab = [(s, r["qid"]) for s in SPLITS for r in rows[s]
           if not isinstance(r["answer_labels"], dict)
           or list(r["answer_labels"].keys()) != r["answer_qids"]
           or len(r["answer_labels"]) != len(r["answer_qids"])]
rec("T3.8", "answer_labels 键序 = answer_qids、键数相等", "0 例违例",
    f"{len(bad_lab)} 例违例", not bad_lab)
bad_labval = [(s, r["qid"]) for s in SPLITS for r in rows[s]
              for k, v in r["answer_labels"].items()
              if not (isinstance(v, dict) and set(v.keys()) >= {"en", "hi"})]
rec("T3.9", "answer_labels 值形如 {en, hi}", "0 例违例", f"{len(bad_labval)} 例违例", not bad_labval)
bad_nfc = [(s, r["qid"]) for s in SPLITS for r in rows[s]
           if not unicodedata.is_normalized("NFC", r["question_hi"])
           or r["question_hi"] != r["question_hi"].strip() or not r["question_hi"]]
rec("T3.10", "question_hi 全 NFC、无首尾空白、非空", "0 例违例",
    f"{len(bad_nfc)} 例违例", not bad_nfc)
dev_mismatch = sum(1 for s in SPLITS for i in range(cnt[s])
                   if rows[s][i]["question_hi"] != expected_rows[s][i]["question_hi"])
rec("T3.11", "question_hi 与原始 hi 的 NFC+strip 结果一致（逐条）", "0 条差异",
    f"{dev_mismatch} 条差异", dev_mismatch == 0)
rec("T3.12", "category / complexity / split 取值",
    "category ∈ 8 类；complexity 全 multihop；split 与文件名一致",
    "; ".join(f"{s}:cat={len({r['category'] for r in rows[s]})}类,"
              f"cx={set(r['complexity'] for r in rows[s])},split={set(r['split'] for r in rows[s])}"
              for s in SPLITS),
    all(set(r["category"] for r in rows[s]) <= set(CATS) for s in SPLITS)
    and all(r["complexity"] == "multihop" for s in SPLITS for r in rows[s])
    and all(r["split"] == s for s in SPLITS for r in rows[s]))
rec("T3.13", "类别分布合计 = 筛后条数（8 类全列、缺失写 0）",
    "; ".join(f"{s}=" + "/".join(str(v) for v in
                                 [stats["category_distribution"][s][c] for c in CATS]) for s in SPLITS),
    "; ".join(f"{s}sum={sum(stats['category_distribution'][s].values())}" for s in SPLITS),
    all(list(stats["category_distribution"][s].keys()) == CATS
        and sum(stats["category_distribution"][s].values()) == cnt[s] for s in SPLITS))


def has_deva(text):
    return any("\u0900" <= ch <= "\u097f" for ch in text)


deva_ok = all(has_deva(r["question_hi"]) for s in SPLITS for r in rows[s])
rec("T3.14", "question_hi 含天城文码位（U+0900–U+097F）", "1090 条全部命中",
    "全部命中" if deva_ok else "存在不含天城文的记录", deva_ok)
lab_same = all(rows[s][i]["answer_labels"] == expected_rows[s][i]["answer_labels"]
               for s in SPLITS for i in range(cnt[s]))
rec("T3.15", "answer_labels 与原始 label 逐条相同（不改写）", "0 条差异",
    "一致" if lab_same else "存在差异", lab_same)
latin_hi = [(s, r["qid"], q, v["hi"]) for s in SPLITS for r in rows[s]
            for q, v in r["answer_labels"].items()
            if v.get("hi") is not None and not has_deva(str(v.get("hi")))]
rec("T3.16", "answer_labels.hi 中的非天城文值（专有名词原样保留，观察项）",
    "允许存在，但必须与原始 label 相同（不改写）",
    f"{len(latin_hi)} 条，均为拉丁字母专有名词/外来词："
    + "; ".join(f"{s}/{q}={h}" for s, _, q, h in latin_hi[:4]) + ("..." if len(latin_hi) > 4 else ""),
    lab_same and all(isinstance(h, str) and h.strip() for _, _, _, h in latin_hi))

# ---------------- C4 id ----------------
uniq = {s: len({r["qid"] for r in rows[s]}) == cnt[s] for s in SPLITS}
rec("T4.1", "qid 分划分唯一", "三划分均无重复",
    "; ".join(f"{s}={uniq[s]}" for s in SPLITS), all(uniq.values()))
sets_p = {s: {r["qid"] for r in rows[s]} for s in SPLITS}
inter_p = {"train_dev": len(sets_p["train"] & sets_p["dev"]),
           "train_test": len(sets_p["train"] & sets_p["test"]),
           "dev_test": len(sets_p["dev"] & sets_p["test"])}
rec("T4.2", "筛选后跨划分交集", "train∩dev=0 / train∩test=0 / dev∩test=0",
    f"{inter_p['train_dev']} / {inter_p['train_test']} / {inter_p['dev_test']}",
    set(inter_p.values()) == {0} and stats["id_overlap"] == inter_p)
sets_r = {s: {r["id"] for r in raw[s]} for s in SPLITS}
inter_r = {"train_dev": len(sets_r["train"] & sets_r["dev"]),
           "train_test": len(sets_r["train"] & sets_r["test"]),
           "dev_test": len(sets_r["dev"] & sets_r["test"])}
rec("T4.3", "原始划分跨划分交集", "0 / 0 / 0",
    f"{inter_r['train_dev']} / {inter_r['train_test']} / {inter_r['dev_test']}",
    set(inter_r.values()) == {0})
union_r = len(sets_r["train"] | sets_r["dev"] | sets_r["test"])
rec("T4.4", "原始 id 并集 = 20000 = 各划分之和", "20000",
    f"{union_r}（和={sum(len(raw[s]) for s in SPLITS)}，stats={stats['union_ids']}）",
    union_r == 20000 and sum(len(raw[s]) for s in SPLITS) == 20000 and stats["union_ids"] == 20000)
union_p = len(sets_p["train"] | sets_p["dev"] | sets_p["test"])
rec("T4.5", "筛选后 id 并集 = 1090", "1090",
    f"{union_p}（stats.processed_union_ids={stats['processed_union_ids']}）",
    union_p == 1090 and stats["processed_union_ids"] == 1090)
subset = all(sets_p[s] <= sets_r[s] for s in SPLITS)
rec("T4.6", "筛选后 id 均为同划分原始 id 的子集（未跨划分搬样本）", "三划分均成立",
    "; ".join(f"{s}={len(sets_p[s] - sets_r[s])}例越界" for s in SPLITS), subset)

# ---------------- C5 产物 ----------------
ids_ok, ids_note = True, []
for s in SPLITS:
    p = os.path.join(ROOT, f"data/processed/ids/{s}_ids.txt")
    if not os.path.exists(p):
        ids_ok = False
        ids_note.append(f"{s} 缺失")
        continue
    lines = [x.strip() for x in open(p, encoding="utf-8").read().split("\n") if x.strip()]
    same = lines == sorted(sets_p[s]) and len(lines) == cnt[s]
    ids_ok = ids_ok and same
    ids_note.append(f"{s}:{len(lines)}行,{'升序一致' if same else '不一致'}")
rec("T5.1", "data/processed/ids 三份存在、升序、内容 = JSONL 的 qid 集合",
    "train 772 / dev 98 / test 220 行且升序一致", "; ".join(ids_note), ids_ok)

names = sorted(os.listdir(os.path.join(ROOT, "data/processed")))
rec("T5.2", "data/processed 命名符合 S2.1",
    "mintaka_{split}_hi_multihop_entity.jsonl + ids/",
    ", ".join(names),
    names == ["ids", "mintaka_dev_hi_multihop_entity.jsonl",
              "mintaka_test_hi_multihop_entity.jsonl",
              "mintaka_train_hi_multihop_entity.jsonl"])
lower_ok = all(n == n.lower() and "-" not in n and " " not in n
               for n in names + os.listdir(os.path.join(ROOT, "data/processed/ids")))
rec("T5.3", "命名硬规则（全小写、下划线、无空格/破折号/中文）", "全部符合",
    "符合" if lower_ok else "存在违例", lower_ok)

need = ["language", "license", "dataset", "repo_url", "download_date", "evaluate_script_sha256",
        "official_counts", "complexity_types", "filter_funnel", "excluded_by_reason",
        "category_distribution", "answer_qid_count_distribution", "strict_counts",
        "unique_seed_entities", "id_overlap", "union_ids", "official_total_sum",
        "fallback_applied", "fallback_reason", "answer_hi_label_coverage"]
miss = [k for k in need if k not in stats]
rec("T5.4", "table1_stats.json 含 S5 全部关键块", f"{len(need)} 个键齐备",
    "缺失：" + (",".join(miss) if miss else "无"), not miss)
rec("T5.5", "table1_stats.json 可解析且 md 版存在",
    "json 可解析 + table1_stats.md 非空",
    f"json OK，md={'有' if os.path.getsize(os.path.join(ROOT, 'results/table1_stats.md')) > 0 else '无'}",
    os.path.getsize(os.path.join(ROOT, "results/table1_stats.md")) > 0)
rec("T5.5b", "table1_stats 元信息取值",
    "language=hi；license=CC BY 4.0；repo=amazon-science/mintaka；download_date=2026-12-27 等",
    f"{stats['language']} / {stats['license']} / {stats['repo_url']} / {stats['download_date']}",
    stats["language"] == "hi" and stats["license"] == "CC BY 4.0"
    and "amazon-science/mintaka" in stats["repo_url"] and bool(stats["download_date"]))
ct = stats["complexity_types"]
rec("T5.6", "complexity_types 实测 9 类", "三个划分各 9 类",
    "; ".join(f"{s}={len(ct[s])}类" for s in SPLITS),
    all(len(ct[s]) == 9 for s in SPLITS))
uniq_seed = {s: len({q for r in rows[s] for q in r["gold_entities"]}) for s in SPLITS}
rec("T5.7", "唯一起始实体数 519/98/192", "519 / 98 / 192",
    f"{uniq_seed['train']} / {uniq_seed['dev']} / {uniq_seed['test']}"
    f"（stats={stats['unique_seed_entities']}）",
    [uniq_seed[s] for s in SPLITS] == [519, 98, 192]
    and stats["unique_seed_entities"] == uniq_seed)

miss_rows = jl(os.path.join(ROOT, "results/excluded_missing_answer.jsonl"))
per = collections.Counter(r["split"] for r in miss_rows)
rec("T5.8", "results/excluded_missing_answer.jsonl 51 行、分划分 40/2/9",
    "51 行（train 40 / dev 2 / test 9）",
    f"{len(miss_rows)} 行（train {per['train']} / dev {per['dev']} / test {per['test']}）",
    len(miss_rows) == 51 and [per[s] for s in SPLITS] == [40, 2, 9])
keys_ok = all({"split", "qid", "category"} <= set(r) for r in miss_rows)
rec("T5.9", "excluded_missing_answer 每条含 split/qid/category", "全部含三键",
    "符合" if keys_ok else "存在缺失", keys_ok)
exp_miss_qids = {(s, r["id"]) for s in SPLITS for r in raw[s]
                 if conds(r)[1] == "missing_gold_answer"}
got_miss_qids = {(r["split"], r["qid"]) for r in miss_rows}
rec("T5.10", "缺失答案清单 qid 与独立复算一致", f"{len(exp_miss_qids)} 条且集合相同",
    f"{len(got_miss_qids)} 条，{'相同' if got_miss_qids == exp_miss_qids else '不同'}",
    got_miss_qids == exp_miss_qids)

readme = open(os.path.join(ROOT, "data/README.md"), encoding="utf-8").read()
four = {"来源": "amazon-science/mintaka" in readme or "Mintaka" in readme,
        "许可": "CC BY 4.0" in readme,
        "下载日期": "下载日期" in readme and "2026-12-27" in readme,
        "SHA256": readme.count("sha256") > 2 or "SHA256" in readme,
        "筛选规则": "五条件" in readme or "translations.hi" in readme,
        "筛后条数": "772" in readme and "220" in readme and "98" in readme}
rec("T5.11", "data/README.md 四要素（来源/许可/下载日期/SHA256）+ 筛选规则 + 筛后条数",
    "来源、许可、下载日期、SHA256、筛选规则、筛后条数 齐备",
    ", ".join(f"{k}={'有' if v else '缺'}" for k, v in four.items()), all(four.values()))
rec("T5.12", "data/README.md 不含个人绝对路径",
    "不含 home 或临时目录绝对路径",
    f"{HOME_PREFIX} 出现 {readme.count(HOME_PREFIX)} 次，{TMP_PREFIX} 出现 {readme.count(TMP_PREFIX)} 次",
    HOME_PREFIX not in readme and TMP_PREFIX not in readme)

# ---------------- 汇总 ----------------
passed = sum(1 for r in RESULTS if r["pass"])
total = len(RESULTS)
print(f"通过 {passed}/{total}（{passed / total:.1%}）")
for r in RESULTS:
    print(f"[{'PASS' if r['pass'] else 'FAIL'}] {r['id']} {r['item']}\n"
          f"        预期：{r['expected']}\n        实际：{r['actual']}")
if OUT:
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"root": ROOT, "passed": passed, "total": total,
                   "rate": round(passed / total, 4), "results": RESULTS},
                  f, ensure_ascii=False, indent=2)
