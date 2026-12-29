#!/usr/bin/env python3
"""计算口径 A 人工评价的 N=1 隔日重标一致率。

读取两轮填写件（CSV，或直接读取填写后的 Markdown 卡片），按 sampling.json
的 E/R 匿名 ID 映射解盲，输出 2×2 表、一致率 (a+d)/20、Wilson 95% CI 与
不一致清单。

约束：
  - 只读取填写件与 sampling.json，不修改任何文件；
  - 不生成、不猜测任何 0/1；空值、漏填、一条多勾、未知 ID 均报错退出；
  - 所有错误在输出统计结果之前抛出，避免产生“部分计算”的假结果。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path
from typing import Dict, List, Sequence

ID_ALIASES = {"anon_id", "id", "匿名id", "匿名_id", "匿名编号", "编号"}
SCORE_ALIASES = {"score", "label", "judgment", "judgement", "0/1", "判定", "判定结果", "结果", "判定(0/1)", "判定（0/1）"}
CARD_RE = re.compile(r"^###\s+([ER]\d{2})\b")
CHECK_MARK = r"(?:☑|☒|✓|✔|■|●|\[[xX]\])"


class InputError(Exception):
    """输入不完整或格式错误；调用方应终止且不输出统计结果。"""


def read_sampling(path: Path) -> tuple[List[dict], List[dict]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InputError(f"找不到 sampling.json：{path}") from exc
    except json.JSONDecodeError as exc:
        raise InputError(f"sampling.json 不是合法 JSON：{exc}") from exc

    main = data.get("main_50")
    relabel = data.get("relabel_20")
    if not isinstance(main, list) or not isinstance(relabel, list):
        raise InputError("sampling.json 缺少 main_50 或 relabel_20 列表")
    if len(main) != 50:
        raise InputError(f"sampling.json main_50 应为 50 条，实际 {len(main)} 条")
    if len(relabel) != 20:
        raise InputError(f"sampling.json relabel_20 应为 20 条，实际 {len(relabel)} 条")

    main_ids = [str(x.get("anon_id", "")).strip() for x in main]
    relabel_ids = [str(x.get("anon_id", "")).strip() for x in relabel]
    if len(set(main_ids)) != 50 or "" in main_ids:
        raise InputError("sampling.json main_50 的匿名 ID 不唯一或有空值")
    if len(set(relabel_ids)) != 20 or "" in relabel_ids:
        raise InputError("sampling.json relabel_20 的匿名 ID 不唯一或有空值")

    main_qid = {str(x["anon_id"]).strip(): str(x["qid"]).strip() for x in main}
    for row in relabel:
        rid = str(row.get("anon_id", "")).strip()
        eid = str(row.get("main_anon_id", "")).strip()
        qid = str(row.get("qid", "")).strip()
        if eid not in main_qid:
            raise InputError(f"sampling.json {rid} 的 main_anon_id={eid!r} 不在 main_50 中")
        if main_qid[eid] != qid:
            raise InputError(f"sampling.json {rid} 的 qid 与 {eid} 不一致")
    return main, relabel


def _pick_column(fieldnames: Sequence[str], aliases: set[str]) -> str | None:
    normalized = {str(name).strip().lower(): name for name in fieldnames}
    for alias in aliases:
        if alias in normalized:
            return normalized[alias]
    return None


def read_csv_labels(path: Path, expected_ids: Sequence[str], label: str) -> Dict[str, int]:
    try:
        f = path.open("r", encoding="utf-8-sig", newline="")
    except FileNotFoundError as exc:
        raise InputError(f"找不到{label}文件：{path}") from exc
    with f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise InputError(f"{label} CSV 缺少表头（至少需要 anon_id, score）")
        id_col = _pick_column(reader.fieldnames, ID_ALIASES)
        score_col = _pick_column(reader.fieldnames, SCORE_ALIASES)
        if not id_col or not score_col:
            raise InputError(
                f"{label} CSV 表头需包含匿名 ID 与 0/1 两列；当前表头：{reader.fieldnames}"
            )
        rows: Dict[str, int] = {}
        for line_no, row in enumerate(reader, 2):
            rid = (row.get(id_col) or "").strip()
            raw = (row.get(score_col) or "").strip()
            if not rid:
                raise InputError(f"{label} CSV 第 {line_no} 行匿名 ID 为空")
            if rid not in expected_ids:
                raise InputError(f"{label} CSV 第 {line_no} 行出现未知匿名 ID：{rid}")
            if rid in rows:
                raise InputError(f"{label} CSV 匿名 ID 重复：{rid}（第 {line_no} 行）")
            if raw == "":
                raise InputError(f"{label} {rid} 的 0/1 为空，不能计算")
            if raw not in {"0", "1"}:
                raise InputError(f"{label} {rid} 的 0/1 必须为 0 或 1，实际为：{raw!r}")
            rows[rid] = int(raw)
    missing = [rid for rid in expected_ids if rid not in rows]
    if missing:
        raise InputError(f"{label} 漏填 {len(missing)} 条：{', '.join(missing)}")
    return rows


def _parse_judgment(line: str, rid: str) -> int:
    """从判定行中取出唯一的 0 或 1；空/多勾/非法值直接报错。"""
    text = line.strip()
    # 统一去掉 Markdown 列表符号和强调符号
    text = re.sub(r"^[-*]\s*", "", text).replace("**", "")
    if "判定" not in text:
        raise InputError(f"{rid} 的卡片中找不到“判定（0/1）”行")

    after = re.split(r"判定[^：:]*[：:]", text, maxsplit=1)
    value_part = after[1].strip() if len(after) == 2 else text

    # 1) 冒号后只有 0 或 1
    m = re.fullmatch(r"([01])", value_part)
    if m:
        return int(m.group(1))

    # 2) 勾选标记与 0/1 相邻（支持“☑ 0”“0 ☑”“[x] 1”）
    marked = re.findall(CHECK_MARK + r"\s*([01])", value_part)
    marked += re.findall(r"([01])\s*" + CHECK_MARK, value_part)
    marked = sorted(set(marked))
    if len(marked) == 1:
        return int(marked[0])
    if len(marked) > 1:
        raise InputError(f"{rid} 同时勾选了多个值：{marked}")

    # 3) 冒号后直接写 0/1，后面可带原因（如“0（断：...）”“1 路径成立”）
    m = re.match(r"([01])(?:\s|（|\(|$)", value_part)
    if m:
        return int(m.group(1))

    raise InputError(f"{rid} 的判定为空或无法识别：{line.strip()!r}")


def read_md_labels(path: Path, expected_ids: Sequence[str], label: str) -> Dict[str, int]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise InputError(f"找不到{label}文件：{path}") from exc

    blocks: Dict[str, List[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        m = CARD_RE.match(line.strip())
        if m:
            rid = m.group(1)
            if rid in blocks:
                raise InputError(f"{label} 出现重复卡片：{rid}")
            current = rid
            blocks[rid] = []
        elif current is not None:
            blocks[current].append(line)

    if not blocks:
        raise InputError(f"{label} 未找到任何“### E01 / ### R01”卡片")

    unknown = [rid for rid in blocks if rid not in expected_ids]
    if unknown:
        raise InputError(f"{label} 出现未知卡片：{', '.join(unknown)}")

    rows: Dict[str, int] = {}
    for rid in expected_ids:
        if rid not in blocks:
            raise InputError(f"{label} 缺少卡片：{rid}")
        judgment_lines = [ln for ln in blocks[rid] if "判定" in ln]
        if not judgment_lines:
            raise InputError(f"{rid} 缺少“判定（0/1）”行")
        if len(judgment_lines) > 1:
            raise InputError(f"{rid} 出现多条“判定”行，无法确定唯一值")
        rows[rid] = _parse_judgment(judgment_lines[0], rid)
    return rows


def read_labels(path: Path, expected_ids: Sequence[str], label: str) -> Dict[str, int]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return read_csv_labels(path, expected_ids, label)
    if suffix in {".md", ".markdown"}:
        return read_md_labels(path, expected_ids, label)
    raise InputError(f"{label} 只支持 .csv 或 .md 文件：{path}")


def wilson_ci(p: float, n: int, z: float = 1.96) -> tuple[float, float]:
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def compute(round1: Dict[str, int], round2: Dict[str, int], relabel: List[dict]) -> dict:
    a = b = c = d = 0
    disagreements = []
    for row in relabel:
        rid = str(row["anon_id"]).strip()
        eid = str(row["main_anon_id"]).strip()
        qid = str(row["qid"]).strip()
        x = round1[eid]
        y = round2[rid]
        if x == 1 and y == 1:
            a += 1
        elif x == 1 and y == 0:
            b += 1
        elif x == 0 and y == 1:
            c += 1
        else:
            d += 1
        if x != y:
            disagreements.append({"r": rid, "e": eid, "qid": qid, "round1": x, "round2": y})

    n = len(relabel)
    if n != 20:
        raise InputError(f"relabel_20 应为 20 条，实际 {n} 条")
    agree = a + d
    p = agree / n
    lo, hi = wilson_ci(p, n)
    return {
        "a": a,
        "b": b,
        "c": c,
        "d": d,
        "n": n,
        "agree": agree,
        "agreement": p,
        "ci_low": lo,
        "ci_high": hi,
        "disagreements": disagreements,
    }


def render(result: dict) -> str:
    a, b, c, d = result["a"], result["b"], result["c"], result["d"]
    n = result["n"]
    agree = result["agree"]
    lines = [
        "# 人工评价一致性（口径 A）",
        "",
        "- 口径：证据路径是否成立且足以支撑系统答案（faithfulness）；不判断答案对错、不使用金标。",
        "- 设计：N=1；第二轮 20 条为隔日重标，只能报告同一评价者自身一致性（intra-rater），不能当作评分者间信度。",
        f"- 有效对齐：{n} 条；一致 {agree} 条；不一致 {len(result['disagreements'])} 条。",
        "",
        "## 2×2 列联表",
        "",
        "|  | 第二轮 = 1 | 第二轮 = 0 | 合计 |",
        "|---|---:|---:|---:|",
        f"| **第一轮 = 1** | {a} | {b} | {a + b} |",
        f"| **第一轮 = 0** | {c} | {d} | {c + d} |",
        f"| **合计** | {a + c} | {b + d} | {n} |",
        "",
        "## 一致率与 95% CI",
        "",
        f"- 一致数 a + d = {agree} / {n}",
        f"- 一致率 = ({a} + {d}) / {n} = **{result['agreement'] * 100:.1f}%**",
        f"- Wilson 95% CI = **[{result['ci_low'] * 100:.1f}%, {result['ci_high'] * 100:.1f}%]**",
        "",
        "## 不一致清单",
        "",
    ]
    if result["disagreements"]:
        lines += [
            "| R 匿名 ID | E 匿名 ID | qid（内部） | 第一轮 | 第二轮 |",
            "|---|---|---|---:|---:|",
        ]
        for row in result["disagreements"]:
            lines.append(
                f"| {row['r']} | {row['e']} | {row['qid']} | {row['round1']} | {row['round2']} |"
            )
    else:
        lines.append("无：20 条两轮判定全部一致。")
    lines += [
        "",
        "> N=1 限制：本结果仅反映同一评价者隔日重标的稳定性，不是评分者间一致性；不得写成“两名评价者一致率”。",
    ]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="按口径 A 计算 50 条主评价 + 20 条隔日重标的 N=1 一致率"
    )
    parser.add_argument("--round1", required=True, help="第一轮填写件（.csv 或 .md）")
    parser.add_argument("--round2", required=True, help="第二轮填写件（.csv 或 .md）")
    parser.add_argument(
        "--sampling",
        default=str(Path(__file__).with_name("sampling.json")),
        help="sampling.json 路径（默认与本脚本同目录）",
    )
    parser.add_argument("--out", help="可选：把结果写入 Markdown 文件")
    args = parser.parse_args(argv)

    try:
        main_rows, relabel_rows = read_sampling(Path(args.sampling))
        main_ids = [str(x["anon_id"]).strip() for x in main_rows]
        relabel_ids = [str(x["anon_id"]).strip() for x in relabel_rows]
        round1 = read_labels(Path(args.round1), main_ids, "第一轮")
        round2 = read_labels(Path(args.round2), relabel_ids, "第二轮")
        result = compute(round1, round2, relabel_rows)
    except InputError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        print("未生成任何一致率或判定；请补齐/核对填写件后重跑。", file=sys.stderr)
        return 2

    text = render(result)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"已写入：{args.out}")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
