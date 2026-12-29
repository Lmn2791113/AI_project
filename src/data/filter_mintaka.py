#!/usr/bin/env python3
"""按计划书 v1.1 §3.2 五条件筛选 Mintaka 印地语多跳实体子集，并生成表 1 统计。

五条件（docs/plan_spec.md S1，对每个官方划分独立执行，全部满足才保留）：
  1) translations.hi 非空（str(translations.hi or "").strip() != ""）
  2) complexityType == "multihop"
  3) answer.answerType == "entity"
  4) questionEntity 中存在 entityType == "entity" 且 name 以 "Q" 开头的元素
  5) answer.answer 中存在 dict 元素且 name 以 "Q" 开头

条件 5 的失败按 plan_spec S5 拆成两个互斥原因码：
  missing_gold_answer —— answer.answer 为 null 或空列表（官方金标准缺失）
  no_answer_qid      —— 答案列表非空但无 QID

QID 判定（plan_spec S2.2 / S1 表达式 str(name).startswith("Q")）：只认以 "Q" 开头的字符串，
不做正则收紧；另以 `^Q\\d+$` 作诊断计数 `q_prefixed_non_numeric`（实测 0），不用于过滤。

去重口径（plan_spec S2.2 字段契约第 1、2 条）：
  - gold_entities 保序、**重复 QID 保留原样**，去重交给建图侧按集合处理；
  - answer_qids 保序、不做人为去重；answer_labels 按同一顺序构造为 dict，
    因此若将来出现重复答案 QID，dict 长度会小于列表长度，自检会直接报错，需回到规格确认。

产物（docs/plan_spec.md S2.1 / S5）：
  data/processed/mintaka_{split}_hi_multihop_entity.jsonl
  data/processed/ids/{split}_ids.txt                 升序 id 清单
  results/table1_stats.json                          S5 全部统计块（表 1 唯一数据源）
  results/table1_stats.md                            同内容可读版，脚本生成
  results/excluded_missing_answer.jsonl              被判 missing_gold_answer 的 {split, qid, category}
  data/README.md                                     来源/许可/日期/哈希/规则/条数

写入顺序（审查 N4）：先在内存完成筛选、统计与全部断言，校验通过后才写临时文件并 os.replace
原子替换；任何断言失败都不会留下 processed/ 或 results/ 的中间态。

用法（在仓库根目录执行）：python3 src/data/filter_mintaka.py
依赖：Python 3.8+ 标准库；无第三方包。

字段：9 个数据字段（plan_spec S2.2）。计划书表 9 的第 10 行 `predictions` 属系统输出，
另行落盘，不写入本脚本产出的数据文件。
"""

import collections
import hashlib
import json
import os
import unicodedata
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data", "raw", "mintaka")
PROCESSED_DIR = os.path.join(ROOT, "data", "processed")
IDS_DIR = os.path.join(PROCESSED_DIR, "ids")
RESULTS_DIR = os.path.join(ROOT, "results")
REPORTS_DIR = os.path.join(ROOT, "reports")
DATA_README = os.path.join(ROOT, "data", "README.md")
SPLITS = ["train", "dev", "test"]
CATEGORIES = ["movies", "music", "sports", "books", "geography", "politics", "videogames", "history"]

# ---- 计划书/规格常量（S5：出处显式，不得与计算值混写）----
FALLBACK_TEST_MIN = 150          # 计划书 §3.2 兜底规则；plan_spec S1
PLAN_DEV_MULTIHOP = 200          # 计划书 §3.1“dev 2,000 条中 multihop 200 条”
PLAN_DEV_STRICT = 98             # 计划书 §3.1 / §13“严格筛选 98 条”
OFFICIAL_TOTAL = 20000           # 计划书 §3.1 官方 20,000 条（plan_spec S5 泄漏核对）
SPEC_EXPECTED_STRICT = {"train": 772, "dev": 98, "test": 220}          # plan_spec S1 期望计数
SPEC_EXPECTED_UNIQUE_SEED = {"train": 519, "dev": 98, "test": 192}     # plan_spec S1 / S5

# 排除原因：与条件 1→5 同序（S5 末条要求），键名逐字取自 plan_spec S5
REASON_ORDER = [
    ("missing_hi_translation", "条件 1：translations.hi 为空"),
    ("not_multihop", "条件 2：complexityType != multihop"),
    ("non_entity_answer", "条件 3：answer.answerType != entity"),
    ("no_question_entity_qid", "条件 4：questionEntity 无 entityType=entity 且以 Q 开头的 name"),
    ("missing_gold_answer", "条件 5a：answer.answer 为 null 或空列表（官方金标准缺失）"),
    ("no_answer_qid", "条件 5b：answer.answer 非空但没有以 Q 开头的 name"),
]

FIELD_ORDER = ["qid", "question_hi", "question_en", "gold_entities",
               "answer_qids", "answer_labels", "category", "complexity", "split"]


def sha256_of_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_q_prefixed(value):
    """plan_spec S1 条件 4/5 的判定式 str(name).startswith("Q")（仅字符串可能命中）。"""
    return isinstance(value, str) and value.startswith("Q")


def is_strict_qid(value):
    """诊断用：Q + 纯数字。不参与过滤，仅用于统计 q_prefixed_non_numeric。"""
    return isinstance(value, str) and len(value) > 1 and value[0] == "Q" and value[1:].isdigit()


def question_entity_qids(record):
    """条件 4 命中的实体 name 列表：保序，重复保留（S2.2 字段契约第 1 条）。"""
    out = []
    for ent in record.get("questionEntity") or []:
        if not isinstance(ent, dict):
            continue
        if ent.get("entityType") == "entity" and is_q_prefixed(ent.get("name")):
            out.append(ent["name"])
    return out


def question_entity_nonqid(record):
    """entityType == "entity" 但 name 非 Q 开头：不进入 gold_entities（S2.2 收窄声明）。"""
    out = []
    for ent in record.get("questionEntity") or []:
        if not isinstance(ent, dict):
            continue
        if ent.get("entityType") == "entity" and not is_q_prefixed(ent.get("name")):
            out.append(ent.get("name"))
    return out


def raw_answer_items(record):
    """answer.answer 原样列表；None 表示 null 或非列表。"""
    items = (record.get("answer") or {}).get("answer")
    return items if isinstance(items, list) else None


def answer_entries(record):
    """返回 [(name, label)]，只保留 dict 元素（S1 实现注意：答案元素不保证是 dict）。"""
    items = raw_answer_items(record)
    if items is None:
        return []
    return [(item.get("name"), item.get("label")) for item in items if isinstance(item, dict)]


def evaluate_conditions(record):
    """返回 (各条件布尔, 首个失败原因码)。布尔顺序对应条件 1..5。"""
    hi = (record.get("translations") or {}).get("hi")
    b1 = isinstance(hi, str) and hi.strip() != ""
    b2 = record.get("complexityType") == "multihop"
    b3 = (record.get("answer") or {}).get("answerType") == "entity"
    b4 = len(question_entity_qids(record)) > 0
    entries = answer_entries(record)
    b5 = any(is_q_prefixed(name) for name, _ in entries)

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
        # N7：missing_gold_answer 严格按“null 或空列表”判定（不看元素是否 dict）
        items = raw_answer_items(record)
        reason = "missing_gold_answer" if not items else "no_answer_qid"
    return (b1, b2, b3, b4, b5), reason


def to_row(record, split):
    """plan_spec S2.2 的 9 个字段；question_hi 做 NFC + 首尾空白压缩。"""
    gold = question_entity_qids(record)          # 保序、保留重复（S2.2 第 1 条）
    answer_qids = []
    answer_labels = {}
    for name, label in answer_entries(record):
        if not is_q_prefixed(name):
            continue
        answer_qids.append(name)                 # 保序、不去重（S2.2 第 2 条）
        answer_labels[name] = label              # 键序 = answer_qids 序；重复键由自检兜住
    return {
        "qid": record["id"],
        "question_hi": unicodedata.normalize("NFC", record["translations"]["hi"]).strip(),
        "question_en": record.get("question"),
        "gold_entities": gold,
        "answer_qids": answer_qids,
        "answer_labels": answer_labels,
        "category": record.get("category"),
        "complexity": record.get("complexityType"),
        "split": split,
    }


def load_manifest():
    path = os.path.join(REPORTS_DIR, "download_manifest.json")
    if not os.path.exists(path):
        return None, "unknown"
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    dates = sorted({item["downloaded_at"][:10] for item in manifest.get("files", [])
                    if item.get("downloaded_at")})
    return manifest, (dates[0] if dates else "unknown")


def atomic_write(path, text):
    """先写 .tmp 再 os.replace；异常时清理临时文件，绝不留下半截产物。"""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def main():
    for d in (PROCESSED_DIR, IDS_DIR, RESULTS_DIR, REPORTS_DIR):
        os.makedirs(d, exist_ok=True)

    # ---------- 读原始数据 ----------
    raw, raw_hash, raw_bytes = {}, {}, {}
    for split in SPLITS:
        path = os.path.join(RAW_DIR, f"mintaka_{split}.json")
        if not os.path.exists(path):
            raise SystemExit(f"缺少原始数据：{path}（请先运行 src/data/download_mintaka.py）")
        with open(path, encoding="utf-8") as f:
            raw[split] = json.load(f)
        raw_hash[split] = sha256_of(path)
        raw_bytes[split] = os.path.getsize(path)
    eval_path = os.path.join(RAW_DIR, "evaluate.py")
    eval_sha = sha256_of(eval_path) if os.path.exists(eval_path) else None

    # ---------- 筛选与统计（全部在内存完成）----------
    funnel = {s: [] for s in SPLITS}
    excluded = {s: collections.Counter() for s in SPLITS}
    complexity_all = {s: collections.Counter() for s in SPLITS}
    category_kept = {s: collections.Counter() for s in SPLITS}
    ans_qid_count = {s: collections.Counter() for s in SPLITS}
    gold_count_raw = {s: collections.Counter() for s in SPLITS}
    gold_count_dedup = {s: collections.Counter() for s in SPLITS}
    kept = {s: [] for s in SPLITS}
    missing_answer_rows = []
    extra = {s: {
        "nfc_changed": 0,
        "non_qid_entity_records": 0,
        "non_qid_entity_elements": 0,
        "non_qid_answer_elements": 0,
        "gold_duplicate_records": 0,
        "hi_label_records": 0,
        "label_total": 0,
        "label_hi_missing": 0,
        "q_prefixed_non_numeric": 0,
    } for s in SPLITS}

    for split in SPLITS:
        cum = {"total": 0, "cond1": 0, "cond2": 0, "cond3": 0, "cond4": 0, "cond5": 0}
        for rec in raw[split]:
            cum["total"] += 1
            complexity_all[split][rec.get("complexityType")] += 1
            flags, reason = evaluate_conditions(rec)
            for i, key in enumerate(["cond1", "cond2", "cond3", "cond4", "cond5"]):
                if all(flags[: i + 1]):
                    cum[key] += 1
            if reason is not None:
                excluded[split][reason] += 1
                if reason == "missing_gold_answer":
                    missing_answer_rows.append({
                        "split": split,
                        "qid": rec["id"],
                        "category": rec.get("category"),
                        "answer_type": (rec.get("answer") or {}).get("answerType"),
                        "answer_raw": (rec.get("answer") or {}).get("answer"),
                        "question_en": rec.get("question"),
                    })
                continue

            row = to_row(rec, split)
            kept[split].append(row)
            st = extra[split]

            gold_raw = question_entity_qids(rec)
            if len(set(gold_raw)) != len(gold_raw):
                st["gold_duplicate_records"] += 1
            gold_count_raw[split][len(gold_raw)] += 1
            gold_count_dedup[split][len(dict.fromkeys(gold_raw))] += 1

            non_qid_ent = question_entity_nonqid(rec)
            if non_qid_ent:
                st["non_qid_entity_records"] += 1
                st["non_qid_entity_elements"] += len(non_qid_ent)
            st["non_qid_answer_elements"] += sum(
                1 for name, _ in answer_entries(rec) if not is_q_prefixed(name))
            st["q_prefixed_non_numeric"] += sum(
                1 for value in gold_raw + [n for n, _ in answer_entries(rec)]
                if is_q_prefixed(value) and not is_strict_qid(value))

            category_kept[split][row["category"]] += 1
            ans_qid_count[split][len(row["answer_qids"])] += 1
            if row["question_hi"] != (rec["translations"]["hi"] or "").strip():
                st["nfc_changed"] += 1
            labels = list(row["answer_labels"].values())
            st["label_total"] += len(labels)
            st["label_hi_missing"] += sum(
                1 for lab in labels if not (isinstance(lab, dict) and lab.get("hi")))
            if any(isinstance(lab, dict) and lab.get("hi") for lab in labels):
                st["hi_label_records"] += 1

        funnel[split] = [
            {"step": "total", "condition": "输入（官方划分原样）", "count": cum["total"]},
            {"step": "cond1_hi", "condition": "条件 1：translations.hi 非空", "count": cum["cond1"]},
            {"step": "cond2_multihop", "condition": "条件 2：complexityType == multihop", "count": cum["cond2"]},
            {"step": "cond3_entity", "condition": "条件 3：answer.answerType == entity", "count": cum["cond3"]},
            {"step": "cond4_question_entity_qid",
             "condition": "条件 4：questionEntity 含 entityType=entity 且以 Q 开头的 name", "count": cum["cond4"]},
            {"step": "cond5_answer_qid",
             "condition": "条件 5：answer.answer 含以 Q 开头的 name（最终条数）", "count": cum["cond5"]},
        ]

    # ---------- 兜底规则（S1：只报错，不预置放宽开关）----------
    if len(kept["test"]) < FALLBACK_TEST_MIN:
        raise SystemExit(
            f"兜底触发：test 严格筛选后仅 {len(kept['test'])} 条 < {FALLBACK_TEST_MIN}。\n"
            "计划书 §3.2 要求按序放宽一次（① 答案允许 QID 或官方别名匹配；② questionEntity 允许"
            "至少一个实体带标签），且必须人工确认后在表 1 声明。脚本不预置放宽开关，已中止，"
            "未写出任何产物（全部产物在校验通过后才落盘）。"
            "请与指导教师/技术负责人确认后再实现放宽分支。"
        )

    # ---------- 校验（在落盘之前完成，N4）----------
    problems = []
    for split in SPLITS:
        rows = kept[split]
        ids = [r["qid"] for r in rows]
        if len(rows) != SPEC_EXPECTED_STRICT[split]:
            problems.append(f"{split} 条数 {len(rows)} != 规格期望 {SPEC_EXPECTED_STRICT[split]}")
        if len(set(ids)) != len(ids):
            problems.append(f"{split} 存在重复 qid")
        if any(list(r.keys()) != FIELD_ORDER for r in rows):
            problems.append(f"{split} 字段名或顺序与 S2.2 不符")
        if any(not (r["qid"] and r["question_hi"] and r["gold_entities"] and r["answer_qids"])
               for r in rows):
            problems.append(f"{split} 存在必填字段为空的记录")
        if any(r["complexity"] != "multihop" or r["split"] != split for r in rows):
            problems.append(f"{split} complexity/split 字段异常")
        if any(list(r["answer_labels"].keys()) != r["answer_qids"] for r in rows):
            problems.append(f"{split} answer_labels 键序列与 answer_qids 不一致（可能存在重复答案 QID，需回规格确认）")
        if any(not all(is_q_prefixed(q) for q in r["gold_entities"]) for r in rows):
            problems.append(f"{split} gold_entities 含非 Q 开头的 name")
        if any(not unicodedata.is_normalized("NFC", r["question_hi"]) for r in rows):
            problems.append(f"{split} question_hi 未 NFC 规范化")
        if sum(excluded[split].values()) + len(rows) != len(raw[split]):
            problems.append(f"{split} 排除原因之和 + 保留数 != 输入数，归因不互斥")

    id_sets = {s: {r["qid"] for r in kept[s]} for s in SPLITS}
    processed_overlap = {
        "train_dev": len(id_sets["train"] & id_sets["dev"]),
        "train_test": len(id_sets["train"] & id_sets["test"]),
        "dev_test": len(id_sets["dev"] & id_sets["test"]),
    }
    raw_id_sets = {s: {r["id"] for r in raw[s]} for s in SPLITS}
    raw_overlap = {
        "train_dev": len(raw_id_sets["train"] & raw_id_sets["dev"]),
        "train_test": len(raw_id_sets["train"] & raw_id_sets["test"]),
        "dev_test": len(raw_id_sets["dev"] & raw_id_sets["test"]),
    }
    union_ids = len(raw_id_sets["train"] | raw_id_sets["dev"] | raw_id_sets["test"])
    official_total_sum = sum(len(raw[s]) for s in SPLITS)

    for name, value in processed_overlap.items():
        if value != 0:
            problems.append(f"筛选后 id 交集 {name} = {value}（应为 0）")
    for name, value in raw_overlap.items():
        if value != 0:
            problems.append(f"原始划分 id 交集 {name} = {value}（应为 0，官方划分已泄漏）")
    if union_ids != official_total_sum:
        problems.append(f"原始 id 并集 {union_ids} != 原始各划分条数之和 {official_total_sum}")
    if union_ids != OFFICIAL_TOTAL:
        problems.append(f"原始 id 并集 {union_ids} != 计划书官方总数 {OFFICIAL_TOTAL}")
    if len(missing_answer_rows) != sum(excluded[s]["missing_gold_answer"] for s in SPLITS):
        problems.append("missing_gold_answer 计数与清单条数不一致")
    if problems:
        raise SystemExit("自检失败，未写出任何产物（processed/results 保持上次状态）：\n- "
                         + "\n- ".join(problems))

    # ---------- 序列化（写盘前先算好哈希）----------
    outputs = {}
    processed_text = {}
    ids_text = {}
    for split in SPLITS:
        body = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept[split])
        ids = "".join(qid + "\n" for qid in sorted(r["qid"] for r in kept[split]))
        processed_text[split] = body
        ids_text[split] = ids
        outputs[split] = {
            "file": f"data/processed/mintaka_{split}_hi_multihop_entity.jsonl",
            "ids_file": f"data/processed/ids/{split}_ids.txt",
            "records": len(kept[split]),
            "sha256": sha256_of_bytes(body.encode("utf-8")),
            "ids_sha256": sha256_of_bytes(ids.encode("utf-8")),
        }

    missing_answer_rows.sort(key=lambda r: (SPLITS.index(r["split"]), r["qid"]))
    missing_text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in missing_answer_rows)

    manifest, download_date = load_manifest()

    def pct(num, den):
        return round(num / den, 6) if den else None

    unique_seed = {s: len({q for r in kept[s] for q in r["gold_entities"]}) for s in SPLITS}
    stats = {
        "schema_version": "1.0.1",
        "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "generated_by": "src/data/filter_mintaka.py",
        "plan_ref": "计划书 v1.1 §3.1/§3.2/§3.4/§7.3；docs/plan_spec.md S1/S2.2/S5",
        "language": "hi",
        "license": "CC BY 4.0",
        "dataset": "Mintaka (Sen, Aji & Saffari, COLING 2022)",
        "repo_url": "https://github.com/amazon-science/mintaka",
        "download_date": download_date,
        "evaluate_script_sha256": eval_sha,
        "raw_files": {f"mintaka_{s}.json": {"sha256": raw_hash[s], "bytes": raw_bytes[s]}
                      for s in SPLITS},
        "official_counts": {s: len(raw[s]) for s in SPLITS},
        "complexity_types": {s: dict(sorted(complexity_all[s].items(), key=lambda kv: str(kv[0])))
                             for s in SPLITS},
        "filter_funnel": funnel,
        "excluded_by_reason": {s: {r: excluded[s][r] for r, _ in REASON_ORDER} for s in SPLITS},
        "strict_counts": {s: len(kept[s]) for s in SPLITS},
        "unique_seed_entities": unique_seed,
        "category_distribution": {s: {c: category_kept[s].get(c, 0) for c in CATEGORIES}
                                  for s in SPLITS},
        "answer_qid_count_distribution": {
            s: {str(k): v for k, v in sorted(ans_qid_count[s].items())} for s in SPLITS},
        "gold_entity_count_distribution": {
            s: {str(k): v for k, v in sorted(gold_count_raw[s].items())} for s in SPLITS},
        "gold_entity_count_distribution_dedup": {
            s: {str(k): v for k, v in sorted(gold_count_dedup[s].items())} for s in SPLITS},
        "id_overlap": processed_overlap,
        "raw_id_overlap": raw_overlap,
        "union_ids": union_ids,
        "official_total_sum": official_total_sum,
        "official_total_expected": OFFICIAL_TOTAL,
        "processed_union_ids": len(id_sets["train"] | id_sets["dev"] | id_sets["test"]),
        "fallback_applied": False,
        "fallback_reason": f"test={len(kept['test'])} >= {FALLBACK_TEST_MIN}",
        "fallback_test_min": FALLBACK_TEST_MIN,
        "answer_hi_label_coverage": {
            s: {"with_hi": extra[s]["hi_label_records"], "total": len(kept[s]),
                "ratio": pct(extra[s]["hi_label_records"], len(kept[s]))} for s in SPLITS},
        "label_hi_missing": {
            s: {"missing": extra[s]["label_hi_missing"], "total": extra[s]["label_total"],
                "ratio": pct(extra[s]["label_hi_missing"], extra[s]["label_total"])}
            for s in SPLITS},
        "excluded_missing_gold_answer": {s: excluded[s]["missing_gold_answer"] for s in SPLITS},
        "contract_notes": {
            "gold_entities": "仅收 entityType=entity 且 name 以 Q 开头的元素；保序，重复 QID 保留原样，"
                             "去重由建图侧按集合处理（S2.2 字段契约第 1 条）",
            "answer_qids": "仅收以 Q 开头的 name；保序，不做人为去重（S2.2 字段契约第 2 条）",
            "answer_labels": "dict，按 answer_qids 顺序构造，键序列与 answer_qids 完全一致（S2.2）",
            "qid_form": "QID 形态按 S1 表达式 str(name).startswith(\"Q\") 判定；另统计 "
                        "^Q\\d+$ 不匹配数，实测为 0",
            "non_qid_entity_removed": {
                s: {"records": extra[s]["non_qid_entity_records"],
                    "elements": extra[s]["non_qid_entity_elements"]} for s in SPLITS},
            "non_qid_answer_removed": {s: extra[s]["non_qid_answer_elements"] for s in SPLITS},
            "gold_duplicates_kept": {s: extra[s]["gold_duplicate_records"] for s in SPLITS},
            "q_prefixed_non_numeric": {s: extra[s]["q_prefixed_non_numeric"] for s in SPLITS},
            "nfc_changed": {s: extra[s]["nfc_changed"] for s in SPLITS},
        },
        "plan_vs_computed": {
            "dev_multihop": {"plan_value": PLAN_DEV_MULTIHOP,
                             "computed": complexity_all["dev"]["multihop"],
                             "diff": complexity_all["dev"]["multihop"] - PLAN_DEV_MULTIHOP},
            "dev_strict": {"plan_value": PLAN_DEV_STRICT, "computed": len(kept["dev"]),
                           "diff": len(kept["dev"]) - PLAN_DEV_STRICT},
            "strict_counts_vs_spec": {s: {"spec_value": SPEC_EXPECTED_STRICT[s],
                                          "computed": len(kept[s]),
                                          "diff": len(kept[s]) - SPEC_EXPECTED_STRICT[s]}
                                      for s in SPLITS},
            "unique_seed_vs_spec": {s: {"spec_value": SPEC_EXPECTED_UNIQUE_SEED[s],
                                        "computed": unique_seed[s],
                                        "diff": unique_seed[s] - SPEC_EXPECTED_UNIQUE_SEED[s]}
                                    for s in SPLITS},
        },
        "selfcheck": {
            "validation_before_write": True,
            "assertions_passed": True,
            "processed_file_sha256": {s: outputs[s]["sha256"] for s in SPLITS},
            "ids_file_sha256": {s: outputs[s]["ids_sha256"] for s in SPLITS},
            "field_order": FIELD_ORDER,
            "excluded_missing_answer_list": "results/excluded_missing_answer.jsonl",
            "excluded_missing_answer_records": len(missing_answer_rows),
        },
        "outputs": outputs,
    }

    # ---------- 落盘（临时文件 + 原子替换）----------
    plan_writes = []
    for split in SPLITS:
        plan_writes.append((os.path.join(PROCESSED_DIR, f"mintaka_{split}_hi_multihop_entity.jsonl"),
                            processed_text[split]))
        plan_writes.append((os.path.join(IDS_DIR, f"{split}_ids.txt"), ids_text[split]))
    plan_writes.append((os.path.join(RESULTS_DIR, "excluded_missing_answer.jsonl"), missing_text))
    plan_writes.append((os.path.join(RESULTS_DIR, "table1_stats.json"),
                        json.dumps(stats, ensure_ascii=False, indent=2) + "\n"))
    plan_writes.append((os.path.join(RESULTS_DIR, "table1_stats.md"), render_markdown(stats)))
    plan_writes.append((DATA_README, render_data_readme(stats)))

    for path, text in plan_writes:
        atomic_write(path, text)

    # ---------- 落盘后回读校验 ----------
    for split in SPLITS:
        path = os.path.join(PROCESSED_DIR, f"mintaka_{split}_hi_multihop_entity.jsonl")
        if sha256_of(path) != outputs[split]["sha256"]:
            raise SystemExit(f"写盘校验失败：{path} 哈希与内存计算结果不一致")
        with open(path, encoding="utf-8") as f:
            if sum(1 for _ in f) != SPEC_EXPECTED_STRICT[split]:
                raise SystemExit(f"写盘校验失败：{path} 行数与预期不符")

    print(f"strict_counts: train={len(kept['train'])} dev={len(kept['dev'])} test={len(kept['test'])}")
    for s in SPLITS:
        print(f"  {s} excluded: " + ", ".join(f"{r}={excluded[s][r]}" for r, _ in REASON_ORDER))
    print("unique_seed_entities: " + ", ".join(f"{s}={unique_seed[s]}" for s in SPLITS))
    print(f"-> {os.path.join(RESULTS_DIR, 'table1_stats.json')}")


def render_markdown(stats):
    L = []
    add = L.append
    s3 = ["train", "dev", "test"]

    def fmt_pct(value):
        return "n/a" if value is None else f"{value:.2%}"

    def fmt_ratio(value):
        return "n/a" if value is None else f"{value:.1%}"

    add("# 表 1 数据集统计（Mintaka 印地语多跳实体子集）")
    add("")
    add(f"- 生成时间：{stats['generated_at']}（Asia/Shanghai）")
    add("- 生成脚本：`src/data/filter_mintaka.py`；本文件由脚本生成，所有数字均为计算值，无手工填写")
    add(f"- 计数来源：`results/table1_stats.json`（同一数据源）；依据：{stats['plan_ref']}")
    add("- 落盘顺序：先在内存完成筛选、统计与全部断言，校验通过后才写临时文件并原子替换"
        "（审查 N4）")
    add("")
    add("## 1. 数据集元信息")
    add("")
    add("| 项 | 值 |")
    add("| --- | --- |")
    add("| 目标语言 | 印地语（hi），问题文本取 `translations.hi`（NFC 规范化 + 首尾空白压缩） |")
    add(f"| 数据集 | {stats['dataset']} |")
    add(f"| 许可 | {stats['license']} |")
    add(f"| 官方仓库 | {stats['repo_url']}（由 `amazon-research/mintaka` 301 迁移） |")
    add(f"| 下载日期 | {stats['download_date']} |")
    add("| 筛选规则 | 计划书 §3.2 五条件；不按 category 再筛；不按答案是否有印地语标签筛 |")
    add("")
    add("| 原始文件 | 字节数 | SHA256 |")
    add("| --- | --- | --- |")
    for split in s3:
        name = f"mintaka_{split}.json"
        add(f"| `{name}` | {stats['raw_files'][name]['bytes']:,} | `{stats['raw_files'][name]['sha256']}` |")
    add(f"| `evaluate.py` | - | `{stats['evaluate_script_sha256']}` |")
    add("")
    add("## 2. 官方划分（筛选前）")
    add("")
    add("| 划分 | 原始条数 |")
    add("| --- | --- |")
    for split in s3:
        add(f"| {split} | {stats['official_counts'][split]:,} |")
    add(f"| 合计 | {sum(stats['official_counts'].values()):,} |")
    add("")
    add("## 3. complexityType 实测清单")
    add("")
    types = sorted({t for s in s3 for t in stats["complexity_types"][s]})
    add("| complexityType | train | dev | test | 合计 |")
    add("| --- | --- | --- | --- | --- |")
    for t in types:
        vals = [stats["complexity_types"][s].get(t, 0) for s in s3]
        add(f"| {t} | {vals[0]:,} | {vals[1]:,} | {vals[2]:,} | {sum(vals):,} |")
    add(f"| **合计** | " + " | ".join(f"{sum(stats['complexity_types'][s].values()):,}" for s in s3) +
        f" | {sum(sum(stats['complexity_types'][s].values()) for s in s3):,} |")
    add("")
    add(f"实测共 **{len(types)} 类**。计划书 §3.1 写“8 类”，但同表注明“类型数量与取值一律以脚本"
        "对三个划分 enumerate 的结果为准，若与 8 类不一致，以实测清单为准并在论文中说明”。"
        f"本表按该条执行：论文表 1 写 {len(types)} 类并引用本清单（plan_spec S8-1）。")
    add("")
    add("## 4. 筛选瀑布（顺序固定、逐级取交集）")
    add("")
    add("| 步骤 | 条件 | train | dev | test |")
    add("| --- | --- | --- | --- | --- |")
    for i in range(6):
        row = stats["filter_funnel"]["train"][i]
        vals = [stats["filter_funnel"][s][i]["count"] for s in s3]
        add(f"| {row['step']} | {row['condition']} | {vals[0]:,} | {vals[1]:,} | {vals[2]:,} |")
    add("")
    add("## 5. 排除原因（按瀑布中“首次失败”归因，互斥；各行之和 + 筛后条数 = 输入条数）")
    add("")
    add(f"原因码共 {len(REASON_ORDER)} 个，键名逐字取自 plan_spec S5（条件 5 的失败按 S5 拆为 "
        "`missing_gold_answer` 与 `no_answer_qid` 两支）；呈现顺序与执行顺序一致，条件 1→5。")
    add("")
    add("| 原因码 | 对应条件 | train | dev | test | 合计 |")
    add("| --- | --- | --- | --- | --- | --- |")
    for reason, label in REASON_ORDER:
        vals = [stats["excluded_by_reason"][s][reason] for s in s3]
        add(f"| `{reason}` | {label} | {vals[0]:,} | {vals[1]:,} | {vals[2]:,} | {sum(vals):,} |")
    kept_vals = [stats["strict_counts"][s] for s in s3]
    add(f"| **保留** | 通过全部五条件 | **{kept_vals[0]:,}** | **{kept_vals[1]:,}** | **{kept_vals[2]:,}** | "
        f"**{sum(kept_vals):,}** |")
    add("")
    miss = stats["excluded_missing_gold_answer"]
    add(f"说明（M1）：`missing_gold_answer` 指 `answer.answer` 为 null 或空列表（严格按此判定，"
        f"不看元素类型），共 {sum(miss.values())} 条（train {miss['train']} / dev {miss['dev']} / "
        f"test {miss['test']}）；其中 **test {miss['test']} 条因官方金标准答案缺失被排除、未计入评价分母**，"
        "清单见 `results/excluded_missing_answer.jsonl`。`no_answer_qid` 指答案列表非空但没有以 Q 开头的 "
        "name，两者性质不同，不得合并表述。")
    add("")
    add("## 6. 筛选前后样本量与唯一起始实体")
    add("")
    add("| 划分 | 筛选前 | 筛选后 | 保留率 | 唯一起始实体数 |")
    add("| --- | --- | --- | --- | --- |")
    for split in s3:
        n_in = stats["official_counts"][split]
        n_out = stats["strict_counts"][split]
        add(f"| {split} | {n_in:,} | {n_out:,} | {n_out / n_in:.2%} | {stats['unique_seed_entities'][split]:,} |")
    add("")
    add("唯一起始实体数按集合去重计数（与 S2.2“由建图侧按集合处理”一致）；"
        "`gold_entities` 字段本身保留原始重复。")
    add("")
    pv = stats["plan_vs_computed"]
    add("计划书记录值与本次计算值对照（计划书常量为字面量，计算值为脚本生成）：")
    add("")
    add("| 指标 | 计划书记录值 | 本次计算值 | 差异 |")
    add("| --- | --- | --- | --- |")
    add(f"| dev multihop 条数 | {pv['dev_multihop']['plan_value']} | {pv['dev_multihop']['computed']} | "
        f"{pv['dev_multihop']['diff']:+d} |")
    add(f"| dev 严格筛选条数 | {pv['dev_strict']['plan_value']} | {pv['dev_strict']['computed']} | "
        f"{pv['dev_strict']['diff']:+d} |")
    add("")
    add("## 7. 类别分布（筛选后，8 类全列，缺失写 0）")
    add("")
    add("| category | train | dev | test | 合计 |")
    add("| --- | --- | --- | --- | --- |")
    for cat in CATEGORIES:
        vals = [stats["category_distribution"][s][cat] for s in s3]
        add(f"| {cat} | {vals[0]:,} | {vals[1]:,} | {vals[2]:,} | {sum(vals):,} |")
    add(f"| **合计** | " + " | ".join(f"{stats['strict_counts'][s]:,}" for s in s3) +
        f" | {sum(stats['strict_counts'].values()):,} |")
    add("")
    add("## 8. 答案 QID 数量分布 / 起始实体数量分布")
    add("")
    add("| answer_qids 个数 | train | dev | test |")
    add("| --- | --- | --- | --- |")
    for k in sorted({k for s in s3 for k in stats["answer_qid_count_distribution"][s]}, key=int):
        vals = [stats["answer_qid_count_distribution"][s].get(k, 0) for s in s3]
        add(f"| {k} | {vals[0]:,} | {vals[1]:,} | {vals[2]:,} |")
    add("")
    add("起始实体个数分布（`gold_entities` 实际写入值，含原始重复；S2.2 要求“重复 QID 保留原样”）：")
    add("")
    add("| gold_entities 个数（含重复） | train | dev | test |")
    add("| --- | --- | --- | --- |")
    for k in sorted({k for s in s3 for k in stats["gold_entity_count_distribution"][s]}, key=int):
        vals = [stats["gold_entity_count_distribution"][s].get(k, 0) for s in s3]
        add(f"| {k} | {vals[0]:,} | {vals[1]:,} | {vals[2]:,} |")
    add("")
    add("同口径去重后的参考分布（仅供参考，**不是**字段实际内容）：")
    add("")
    add("| gold_entities 个数（去重后） | train | dev | test |")
    add("| --- | --- | --- | --- |")
    for k in sorted({k for s in s3 for k in stats["gold_entity_count_distribution_dedup"][s]}, key=int):
        vals = [stats["gold_entity_count_distribution_dedup"][s].get(k, 0) for s in s3]
        add(f"| {k} | {vals[0]:,} | {vals[1]:,} | {vals[2]:,} |")
    add("")
    add("## 9. 兜底规则、标签可得性与泄漏核对")
    add("")
    add(f"- 兜底规则（§3.2，test < {stats['fallback_test_min']} 才放宽一次）：`fallback_applied = "
        f"{str(stats['fallback_applied']).lower()}`，依据 `{stats['fallback_reason']}`；官方划分未改动。")
    cov = stats["answer_hi_label_coverage"]
    add(f"- 答案印地语标签覆盖（至少一个答案 QID 带 hi 标签的样本占比）："
        f"train {cov['train']['with_hi']}/{cov['train']['total']}（{fmt_pct(cov['train']['ratio'])}）、"
        f"dev {cov['dev']['with_hi']}/{cov['dev']['total']}（{fmt_pct(cov['dev']['ratio'])}）、"
        f"test {cov['test']['with_hi']}/{cov['test']['total']}（{fmt_pct(cov['test']['ratio'])}）。"
        "按 §3.2 不据此筛样本，仅作“部分答案实体缺印地语标签”的局限说明。")
    lm = stats["label_hi_missing"]
    add(f"- 标签级缺失：train {lm['train']['missing']}/{lm['train']['total']}（{fmt_ratio(lm['train']['ratio'])}）、"
        f"dev {lm['dev']['missing']}/{lm['dev']['total']}（{fmt_ratio(lm['dev']['ratio'])}）、"
        f"test {lm['test']['missing']}/{lm['test']['total']}（{fmt_ratio(lm['test']['ratio'])}）。")
    add(f"- id 泄漏核对：筛选后交集 train∩dev={stats['id_overlap']['train_dev']}、"
        f"train∩test={stats['id_overlap']['train_test']}、dev∩test={stats['id_overlap']['dev_test']}；"
        f"原始 20,000 条交集 train∩dev={stats['raw_id_overlap']['train_dev']}、"
        f"train∩test={stats['raw_id_overlap']['train_test']}、dev∩test={stats['raw_id_overlap']['dev_test']}；"
        f"原始 id 并集 {stats['union_ids']:,} = 原始各划分之和 {stats['official_total_sum']:,} = "
        f"计划书官方总数 {stats['official_total_expected']:,}；筛选后并集 {stats['processed_union_ids']:,}。")
    add("")
    add("## 10. 字段契约与清洗流水账（S2.2 / M2 / N1）")
    add("")
    add("| 项 | train | dev | test | 说明 |")
    add("| --- | --- | --- | --- | --- |")
    ne = stats["contract_notes"]["non_qid_entity_removed"]
    add(f"| 剔除非 QID entity 元素的样本数 | {ne['train']['records']} | {ne['dev']['records']} | "
        f"{ne['test']['records']} | `gold_entities` 仅收 entityType=entity 且以 Q 开头的 name（M2） |")
    add(f"| 剔除的非 QID entity 元素数 | {ne['train']['elements']} | {ne['dev']['elements']} | "
        f"{ne['test']['elements']} | 同上，元素级计数 |")
    na = stats["contract_notes"]["non_qid_answer_removed"]
    add(f"| 剔除的非 QID 答案元素数 | {na['train']} | {na['dev']} | {na['test']} | "
        "`answer_qids` 仅收 Q 开头的 name（M2）；当前为 0，留证 |")
    gd = stats["contract_notes"]["gold_duplicates_kept"]
    add(f"| **保留**重复起始实体 QID 的样本数 | {gd['train']} | {gd['dev']} | {gd['test']} | "
        "S2.2 第 1 条：保序、重复不删，去重交给建图侧（N1） |")
    nc = stats["contract_notes"]["q_prefixed_non_numeric"]
    add(f"| 以 Q 开头但不匹配 `^Q\\d+$` 的 name 数 | {nc['train']} | {nc['dev']} | {nc['test']} | "
        "QID 判定按 S1 表达式只认前缀 Q；此列用于留证（N8） |")
    add(f"| 因 NFC/首尾空白清洗而改动的样本数 | {stats['contract_notes']['nfc_changed']['train']} | "
        f"{stats['contract_notes']['nfc_changed']['dev']} | "
        f"{stats['contract_notes']['nfc_changed']['test']} | 仅规范化与去首尾空白，不翻译、不改写（§4.2） |")
    add("")
    add("字段契约（plan_spec S2.2）：`gold_entities` = `questionEntity` 中 entityType=entity 且 name 以 Q "
        "开头的元素，**保序、重复 QID 保留原样**（去重由建图侧按集合处理）；`answer_qids` = "
        "`answer.answer[]` 中以 Q 开头的 name，**保序、不做人为去重**；`answer_labels` 为 dict，按同一顺序"
        "构造，键序列与 `answer_qids` 完全一致（若未来出现重复答案 QID，自检会因键数不匹配直接报错）。")
    add("")
    add("条件 4 的判定表达式采用 plan_spec S1 的写法（同一元素既 `entityType == \"entity\"` 又 "
        "`str(name).startswith(\"Q\")`），计划书 §3.2 原句的“且”歧义由此固定，脚本不再提供宽松口径分支"
        "（原诊断分支对 `label=None`、`name=None` 的记录会高估可纳入条数，已删除）。")
    add("")
    add("## 11. 自测（断言式；校验全部通过后才写产物，任一失败非零退出且不留中间态）")
    add("")
    add("| 检查项 | 结果 |")
    add("| --- | --- |")
    add(f"| 三份 JSONL 行数 | " + " / ".join(f"{stats['strict_counts'][s]}" for s in s3) +
        "（= 规格期望 772 / 98 / 220） |")
    add("| qid 分划分唯一 | 通过 |")
    add("| 字段名与顺序 = S2.2 | 通过 |")
    add("| 必填字段非空 | 通过 |")
    add("| complexity 全为 multihop、split 正确 | 通过 |")
    add("| answer_labels 键序列 = answer_qids | 通过 |")
    add("| gold_entities 全为 Q 开头的 name | 通过 |")
    add("| question_hi 全为 NFC | 通过 |")
    add("| 筛选后与原始 id 跨划分交集 = 0 | 通过 |")
    add("| 原始 id 并集 = 各划分之和 = 20,000（两条独立断言，N5） | 通过 |")
    add("| 排除原因互斥（之和 + 保留 = 输入） | 通过 |")
    add("| 写盘后回读：行数与 SHA256 与内存计算结果一致 | 通过 |")
    add("")
    add("筛选后文件 SHA256：")
    add("")
    add("| 文件 | SHA256 |")
    add("| --- | --- |")
    for split in s3:
        add(f"| `data/processed/mintaka_{split}_hi_multihop_entity.jsonl` | "
            f"`{stats['outputs'][split]['sha256']}` |")
        add(f"| `data/processed/ids/{split}_ids.txt` | `{stats['outputs'][split]['ids_sha256']}` |")
    add("")
    add("## 12. 复现命令（在仓库根目录执行，不含个人绝对路径）")
    add("")
    add("```bash")
    add("# 在仓库根目录执行")
    add("python3 src/data/download_mintaka.py   # 下载原始数据与 evaluate.py，写 reports/download_manifest.json")
    add("python3 src/data/filter_mintaka.py    # 五条件筛选 + 表 1 统计 + 自检（校验通过后才落盘）")
    add("# 或一次性运行：bash scripts/run_node2_pipeline.sh")
    add("```")
    add("")
    add("依赖：Python 3.8+ 标准库即可，无第三方包。产物：`data/processed/*.jsonl`、"
        "`data/processed/ids/*.txt`、`results/table1_stats.{json,md}`、"
        "`results/excluded_missing_answer.jsonl`、`data/README.md`。")
    return "\n".join(L) + "\n"


def render_data_readme(stats):
    s3 = ["train", "dev", "test"]
    L = []
    add = L.append
    add("# data 目录说明")
    add("")
    add("本目录存放 Mintaka 原始数据与节点 2 的筛选产物。**所有文件由脚本生成，不要手工编辑**；"
        "条数与哈希重跑 `python3 src/data/filter_mintaka.py` 后会自动刷新。")
    add("")
    add("## 来源与许可")
    add("")
    add(f"- 数据集：{stats['dataset']}")
    add(f"- 仓库：{stats['repo_url']}（原 `amazon-research/mintaka` 已 301 迁移，脚本指向新地址）")
    add(f"- 许可：{stats['license']}；论文需引用 Sen, P., Aji, A. F., & Saffari, A. (2022). "
        "Mintaka: A Complex, Natural, and Multilingual Dataset for End-to-End Question Answering. "
        "COLING 2022, pp. 1604–1619.")
    add(f"- 下载日期：{stats['download_date']}；评价脚本 `evaluate.py` 同为官方原文件")
    add("")
    add("## 原始数据（只读，不改写）")
    add("")
    add("| 文件 | 字节数 | SHA256 |")
    add("| --- | --- | --- |")
    for split in s3:
        name = f"mintaka_{split}.json"
        add(f"| `raw/mintaka/{name}` | {stats['raw_files'][name]['bytes']:,} | "
            f"`{stats['raw_files'][name]['sha256']}` |")
    add(f"| `raw/mintaka/evaluate.py` | - | `{stats['evaluate_script_sha256']}` |")
    add("")
    add("校验：`cd data/raw/mintaka && sha256sum -c SHA256SUMS`")
    add("")
    add("## 筛选规则（计划书 §3.2 五条件，官方划分不动）")
    add("")
    add("1. `translations.hi` 非空；2. `complexityType == \"multihop\"`；3. `answer.answerType == \"entity\"`；"
        "4. `questionEntity` 含 entityType=entity 且 name 以 Q 开头的元素；"
        "5. `answer.answer` 含 name 以 Q 开头的元素。不按 category 再筛，不按答案是否有印地语标签筛。")
    add("")
    add("字段（plan_spec S2.2）：`qid`、`question_hi`（NFC）、`question_en`（仅调试）、"
        "`gold_entities`（以 Q 开头的 name，**保序、重复保留**，去重由建图侧按集合处理）、"
        "`answer_qids`（以 Q 开头的 name，保序、不去重，金标准）、`answer_labels`（dict，键序列与 "
        "`answer_qids` 一致）、`category`、`complexity`、`split`。**测试时只能把 "
        "`qid + question_hi + gold_entities` 交给系统**，`answer_qids`/`answer_labels` 属金标准，"
        "不得进入建图、检索或特征。")
    add("")
    add("## 筛后条数")
    add("")
    add("| 划分 | 官方条数 | 筛选后 | 唯一起始实体 | 文件 |")
    add("| --- | --- | --- | --- | --- |")
    for split in s3:
        add(f"| {split} | {stats['official_counts'][split]:,} | {stats['strict_counts'][split]:,} | "
            f"{stats['unique_seed_entities'][split]:,} | "
            f"`processed/mintaka_{split}_hi_multihop_entity.jsonl` |")
    add(f"| 合计 | {sum(stats['official_counts'].values()):,} | "
        f"{sum(stats['strict_counts'].values()):,} | - | - |")
    add("")
    add("唯一起始实体按集合去重计数；JSONL 内 `gold_entities` 保留原始重复（含义见上）。")
    add("")
    add(f"- 因官方金标准答案缺失（`answer.answer` 为 null/空）被排除："
        f"train {stats['excluded_missing_gold_answer']['train']} / dev "
        f"{stats['excluded_missing_gold_answer']['dev']} / test "
        f"{stats['excluded_missing_gold_answer']['test']}，清单见 "
        "`results/excluded_missing_answer.jsonl`。")
    add(f"- 兜底规则：`fallback_applied = {str(stats['fallback_applied']).lower()}`（{stats['fallback_reason']}）。")
    add("")
    add("## 目录结构")
    add("")
    add("```text")
    add("data/")
    add("├── README.md                                  本文件（脚本生成）")
    add("├── raw/mintaka/                               官方原文件 + SHA256SUMS，只读")
    add("└── processed/")
    add("    ├── mintaka_{train,dev,test}_hi_multihop_entity.jsonl   筛选结果")
    add("    └── ids/{train,dev,test}_ids.txt            升序 qid 清单，用于泄漏核对")
    add("```")
    add("")
    add("统计与论文表 1 的唯一数据源：`results/table1_stats.json`（可读版 "
        "`results/table1_stats.md`；缺失答案清单 `results/excluded_missing_answer.jsonl`）。")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
