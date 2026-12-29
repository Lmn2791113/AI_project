#!/usr/bin/env python3
"""节点 5 离线数据装载：processed 记录、离线快照、实体标签、冒烟集与 manifest。

设计约束（用户节点 5 要求 / plan_spec S2.2）：
  - 预测阶段只允许看到 `qid`、`question_hi`、`gold_entities` 三类字段；
    `answer_qids` / `answer_labels` 由 `Evaluation` 单独读取，任何预测函数都不接收整条 processed 记录。
  - 全部只读本地文件，不发任何网络请求（OFFLINE=1）。
"""

import hashlib
import json
import os
import re
from typing import Dict, Iterable, List, NamedTuple, Set

QID_RE = re.compile(r"^Q\d+$")


class TaskInput(NamedTuple):
    """预测阶段唯一允许的输入（结构上排除金标答案字段）。"""

    qid: str
    question_hi: str
    gold_entities: tuple


def build_task_input(record: dict) -> TaskInput:
    """从 processed 记录显式挑选白名单字段，不拷贝整条记录。"""
    return TaskInput(
        qid=record["qid"],
        question_hi=record["question_hi"],
        gold_entities=tuple(record["gold_entities"]),
    )


def is_qid(value) -> bool:
    return isinstance(value, str) and bool(QID_RE.match(value))


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_jsonl(path: str) -> List[dict]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:  # 数据损坏必须显式失败，不静默跳过
                raise ValueError(f"{path}:{line_no} JSON 解析失败: {exc}") from exc
    return rows


def index_by_qid(rows: Iterable[dict], source: str) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for row in rows:
        qid = row.get("qid")
        if not qid:
            raise ValueError(f"{source}: 存在缺少 qid 的记录")
        if qid in out:
            raise ValueError(f"{source}: qid 重复 {qid}")
        out[qid] = row
    return out


def load_labels_for(path: str, needed: Set[str]) -> Dict[str, dict]:
    """流式读取 labels.jsonl，只保留 needed 中的节点，避免整表驻留内存。"""
    labels: Dict[str, dict] = {}
    if not needed:
        return labels
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            qid = row.get("qid")
            if qid in needed:
                labels[qid] = {
                    "hi": row.get("hi"),
                    "en": row.get("en"),
                    "mul": row.get("mul"),
                }
    return labels


def pick_label(label_row: dict, langs: List[str]) -> tuple:
    """按语言优先级取标签，返回 (label, lang)；全缺失返回 (None, None)。"""
    if not label_row:
        return None, None
    for lang in langs:
        value = label_row.get(lang)
        if isinstance(value, str) and value.strip():
            return value.strip(), lang
    return None, None


def rel_path(root: str, path: str) -> str:
    return os.path.relpath(path, root).replace(os.sep, "/")
