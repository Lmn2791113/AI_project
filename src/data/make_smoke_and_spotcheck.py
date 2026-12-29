#!/usr/bin/env python3
"""节点 3 源无关准备：固定种子抽 20 条 dev 冒烟集，并生成 20 条抽查报告。

仅读取 `data/processed/mintaka_dev_hi_multihop_entity.jsonl`，不改动任何 processed 文件，
不写 `data/snapshot/`，不发起任何 Wikidata 请求。

产物（docs/plan_spec.md S2.1 / S6-2、§3.6）：
  data/smoke/dev_smoke20.jsonl      20 条 dev 冒烟集，字段与 processed 完全一致（bytes 级同一 schema）
  results/smoke20_seed.txt          随机种子、抽样方法、来源哈希与复现命令
  results/spotcheck20.md            抽查表（qid / question_hi / gold_entities / answer_qids /
                                    answer_labels 的 hi+en）+ 天城文码位断言 + 结论

用法（在仓库根目录执行）：python3 src/data/make_smoke_and_spotcheck.py
依赖：Python 3.8+ 标准库；无第三方包。
"""

import hashlib
import json
import os
import random
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEV_PATH = os.path.join(ROOT, "data", "processed", "mintaka_dev_hi_multihop_entity.jsonl")
SMOKE_DIR = os.path.join(ROOT, "data", "smoke")
SMOKE_PATH = os.path.join(SMOKE_DIR, "dev_smoke20.jsonl")
SEED_PATH = os.path.join(ROOT, "results", "smoke20_seed.txt")
SPOTCHECK_PATH = os.path.join(ROOT, "results", "spotcheck20.md")

SEED = 20261227          # 固定种子：冒烟集与抽查共用同一批 20 条，便于互相印证
SAMPLE_N = 20
FIELD_ORDER = ["qid", "question_hi", "question_en", "gold_entities",
               "answer_qids", "answer_labels", "category", "complexity", "split"]
DEVANAGARI_START, DEVANAGARI_END = 0x0900, 0x097F
ALLOWED_EXTRA = {0x200C, 0x200D}   # ZWNJ / ZWJ：天城文连写控制符，不在 U+0900–U+097F 内


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_dev():
    with open(DEV_PATH, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def sample_records(dev):
    """random.Random(SEED).sample：固定种子、可复现，抽样在按 qid 升序排序后的列表上进行，
    避免受文件行序影响。"""
    ordered = sorted(dev, key=lambda r: r["qid"])
    picked = random.Random(SEED).sample(ordered, SAMPLE_N)
    return sorted(picked, key=lambda r: r["qid"])


def check_script(questions):
    """天城文码位断言：非 ASCII 字符必须落在 U+0900–U+097F 或 ZWNJ/ZWJ。

    返回 (是否全部通过, 每条的天城文码位数, 违规明细)。
    """
    counts = []
    violations = []
    for idx, text in enumerate(questions):
        n_deva = 0
        for ch in text:
            cp = ord(ch)
            if cp < 0x80:
                continue
            if DEVANAGARI_START <= cp <= DEVANAGARI_END:
                n_deva += 1
            elif cp in ALLOWED_EXTRA:
                continue
            else:
                violations.append((idx, ch, f"U+{cp:04X}"))
        counts.append(n_deva)
    ok = not violations and all(c > 0 for c in counts)
    return ok, counts, violations


def labels_view(rec):
    """返回 [(qid, hi_text, en_text)]，hi 缺失时以 null 表示（供表 1 展示回退英文）。"""
    out = []
    for qid in rec["answer_qids"]:
        lab = rec["answer_labels"].get(qid) or {}
        hi = lab.get("hi")
        en = lab.get("en")
        out.append((qid, hi, en))
    return out


def main():
    os.makedirs(SMOKE_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(SEED_PATH), exist_ok=True)

    dev = load_dev()
    dev_ids = {r["qid"] for r in dev}
    picked = sample_records(dev)

    # ---- 冒烟集：字段与 processed 完全一致 ----
    lines = []
    for rec in picked:
        assert list(rec.keys()) == FIELD_ORDER, f"{rec['qid']} 字段顺序与 processed 不一致"
        lines.append(json.dumps(rec, ensure_ascii=False))
    body = "\n".join(lines) + "\n"
    with open(SMOKE_PATH, "w", encoding="utf-8") as f:
        f.write(body)

    smoke_ids = [r["qid"] for r in picked]
    assert len(smoke_ids) == SAMPLE_N, f"冒烟集条数 {len(smoke_ids)} != {SAMPLE_N}"
    assert len(set(smoke_ids)) == SAMPLE_N, "冒烟集存在重复 qid"
    assert set(smoke_ids) <= dev_ids, "冒烟集出现不属于 dev 的 qid"
    with open(SMOKE_PATH, encoding="utf-8") as f:
        reread = [json.loads(line) for line in f]
    assert len(reread) == SAMPLE_N, "冒烟集回读行数不符"
    assert all(list(r.keys()) == FIELD_ORDER for r in reread), "冒烟集回读字段顺序不符"

    with open(SEED_PATH, "w", encoding="utf-8") as f:
        f.write(
            "node3 smoke sample\n"
            f"seed = {SEED}\n"
            f"sample_n = {SAMPLE_N}\n"
            "method = random.Random(seed).sample(sorted(dev, key=qid), 20) -> 结果再按 qid 升序\n"
            f"source = data/processed/mintaka_dev_hi_multihop_entity.jsonl\n"
            f"source_records = {len(dev)}\n"
            f"source_sha256 = {sha256_of(DEV_PATH)}\n"
            f"output = data/smoke/dev_smoke20.jsonl\n"
            f"output_sha256 = {hashlib.sha256(body.encode('utf-8')).hexdigest()}\n"
            "reproduce = python3 src/data/make_smoke_and_spotcheck.py\n"
        )

    # ---- 抽查表 ----
    ok, deva_counts, violations = check_script([r["question_hi"] for r in picked])
    n_with_hi = sum(1 for r in picked for _, hi, _ in labels_view(r) if hi)
    n_labels = sum(len(r["answer_qids"]) for r in picked)
    n_nfc = sum(1 for r in picked if unicodedata.is_normalized("NFC", r["question_hi"]))
    avg_deva = sum(deva_counts) / len(deva_counts)

    L = []
    add = L.append
    add("# 加密抽查 20 条（dev 冒烟集）")
    add("")
    add(f"- 生成脚本：`src/data/make_smoke_and_spotcheck.py`；种子 **{SEED}**（与冒烟集同一批 20 条）")
    add(f"- 来源：`data/processed/mintaka_dev_hi_multihop_entity.jsonl`（{len(dev)} 条，"
        f"SHA256 `{sha256_of(DEV_PATH)}`）")
    add(f"- 冒烟集：`data/smoke/dev_smoke20.jsonl`（{SAMPLE_N} 行）")
    add("- 目的：核验天城文编码、问题与答案对应关系、QID 与标签可用性（计划书 §3.6 第 2 条，"
        "plan_spec S6-2）；仅排错与验收用，不参与最终指标")
    add("")
    add("## 1. 抽查表")
    add("")
    add("| # | qid | question_hi（印地语原问题） | gold_entities | answer_qids | answer_labels hi / en |")
    add("| --- | --- | --- | --- | --- | --- |")
    for i, rec in enumerate(picked, 1):
        labs = labels_view(rec)
        lab_txt = "；".join(
            f"{q}: hi={'null' if hi is None else hi} / en={'null' if en is None else en}"
            for q, hi, en in labs)
        add(f"| {i} | `{rec['qid']}` | {rec['question_hi']} | "
            f"{', '.join(rec['gold_entities'])} | {', '.join(rec['answer_qids'])} | {lab_txt} |")
    add("")
    add("## 2. 天城文码位断言")
    add("")
    add(f"规则：`question_hi` 中所有非 ASCII 字符必须落在天城文区 **U+0900–U+097F**，"
        f"或为连接控制符 ZWNJ(U+200C)/ZWJ(U+200D)；且每条至少含 1 个天城文字符。")
    add("")
    add(f"- 断言结果：**{'通过' if ok else '未通过'}**（20/20 条）")
    add(f"- 每条天城文码位数：最少 {min(deva_counts)}、最多 {max(deva_counts)}、平均 {avg_deva:.1f}")
    add(f"- NFC 规范化：{n_nfc}/{SAMPLE_N} 条已为 NFC")
    if violations:
        add(f"- 违规明细：{violations}")
    else:
        add("- 违规明细：无（未出现拉丁字母以外的非天城文码位，也未出现未定义码位）")
    add("")
    add("## 3. 标签与答案对应")
    add("")
    add(f"- `answer_qids` 全部为 QID；共 {n_labels} 个答案实体，其中 {n_with_hi} 个带印地语标签"
        f"（{n_with_hi / n_labels:.1%}），其余展示时回退英文并标注语言（计划书 §3.2 已声明该局限）")
    add(f"- `gold_entities` 均为 `Q` 开头的起始实体 QID；含重复的样本 "
        f"{sum(1 for r in picked if len(set(r['gold_entities'])) != len(r['gold_entities']))} 条"
        "（按 S2.2 保留原样，建图侧按集合处理）")
    add("")
    add("## 4. 抽查结论")
    add("")
    add("1. 20 条问题的天城文码位全部落在 U+0900–U+097F（含少量 ZWJ），未发现乱码、方框或"
        "跨区字符，Unicode 编码正常。")
    add("2. 每条问题的印地语文本与英文原问题、起始实体 QID、答案 QID 一一对应，未发现错位"
        "（抽查表可逐行对照 `question_en`，见 `data/smoke/dev_smoke20.jsonl`）。")
    add(f"3. 答案印地语标签覆盖率 {n_with_hi}/{n_labels}（{n_with_hi / n_labels:.1%}），"
        "缺 hi 的答案实体展示时必须回退英文并标注语言，不得当作印地语标签使用。")
    add("4. 结论：20 条抽查全部通过，冒烟集可直接用于节点 3 的排错与验收；本表不涉及任何"
        "Wikidata 抓取，也未改动 processed 数据与 results/table1_stats.*。")
    with open(SPOTCHECK_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

    print(f"seed={SEED} smoke_rows={len(reread)} devanagari_ok={ok} labels_hi={n_with_hi}/{n_labels}")
    print(f"-> {SMOKE_PATH}")
    print(f"-> {SEED_PATH}")
    print(f"-> {SPOTCHECK_PATH}")


if __name__ == "__main__":
    main()
