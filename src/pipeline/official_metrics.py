#!/usr/bin/env python3
"""官方评价接入：调用 `data/raw/mintaka/evaluate.py` 的 kg 模式计算 Hits@1 / EM / F1。

做法（与用户/审查 M1 要求一致）：
  1. 从官方 `data/raw/mintaka/mintaka_dev.json` 中筛出冒烟 20 条的原始记录，写成子集测试文件；
  2. 把本系统预测写成官方要求的 `{id: pred}` JSON；
  3. 以子进程调用官方脚本 `--mode kg`，解析其 stdout 的 Exact Match / F1 / Hits@1；
  4. 逐条另用官方模块内的 `calculate_em` / `calculate_f1` / `calculate_h1` 计算，供失败分析与对账。

官方 kg 口径：预测为单 QID 时被包成单元素列表；EM 为列表完全相等，F1 为元素级 Counter 重叠，
Hits@1 为"任一预测元素与金标元素重合"。官方脚本依赖 pandas 与 regex，缺依赖时返回不可用状态。
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

METRIC_LINE = re.compile(r"^(Exact Match|F1|Hits@1):\s*([0-9.]+)\s*$", re.MULTILINE)


def _load_official_module(script_path: str):
    spec = importlib.util.spec_from_file_location("official_mintaka_evaluate", script_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def official_answers(record: dict):
    """官方 kg 口径的金标：answer.answer 为 null → None，否则取 name 列表（保序）。"""
    answer = record.get("answer") or {}
    if answer.get("answer") is None:
        return None
    return [ent["name"] for ent in answer["answer"]]


def run_official(script_path: str, dev_path: str, predictions: dict, qids) -> dict:
    """返回 {available, per_item, aggregate, command, stdout, error}。"""
    try:
        module = _load_official_module(script_path)
    except Exception as exc:  # 缺 pandas/regex 等依赖
        return {"available": False, "error": f"{type(exc).__name__}: {exc}", "per_item": [], "aggregate": None}

    with open(dev_path, "r", encoding="utf-8") as f:
        dev_records = json.load(f)
    wanted = set(qids)
    subset = [rec for rec in dev_records if rec.get("id") in wanted]
    if len(subset) != len(wanted):
        missing = sorted(wanted - {rec.get("id") for rec in subset})
        return {"available": False, "error": f"官方 dev 缺少 qid: {missing}", "per_item": [], "aggregate": None}

    tmpdir = tempfile.mkdtemp(prefix="node5_official_")
    test_file = os.path.join(tmpdir, "smoke20_dev_subset.json")
    pred_file = os.path.join(tmpdir, "smoke20_predictions.json")
    try:
        with open(test_file, "w", encoding="utf-8") as f:
            json.dump(subset, f, ensure_ascii=False)
        with open(pred_file, "w", encoding="utf-8") as f:
            json.dump({qid: predictions.get(qid) for qid in qids}, f, ensure_ascii=False)

        cmd = [sys.executable, script_path, "--mode", "kg",
               "--path_to_test_set", test_file, "--path_to_predictions", pred_file, "--lang", "hi"]
        # 展示用命令去掉随机临时目录与绝对路径，保证重复运行产物逐字节一致且不含本机路径
        script_display = os.path.relpath(script_path) if os.path.isabs(script_path) else script_path
        if script_display.startswith(".."):
            script_display = os.path.basename(script_path)
        display_cmd = " ".join([
            "python3", script_display, "--mode", "kg",
            "--path_to_test_set", "<tmp>/smoke20_dev_subset.json",
            "--path_to_predictions", "<tmp>/smoke20_predictions.json", "--lang", "hi"])
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        except subprocess.SubprocessError as exc:
            return {"available": False, "error": f"官方脚本执行失败: {exc}", "per_item": [], "aggregate": None,
                    "command": display_cmd}
        if proc.returncode != 0:
            return {"available": False, "error": f"官方脚本退出码 {proc.returncode}: {proc.stderr[-500:]}",
                    "per_item": [], "aggregate": None, "command": display_cmd}

        parsed = {name: float(value) for name, value in METRIC_LINE.findall(proc.stdout)}
        if set(parsed) != {"Exact Match", "F1", "Hits@1"}:
            return {"available": False, "error": f"官方输出无法解析: {proc.stdout[-300:]}",
                    "per_item": [], "aggregate": None, "command": display_cmd}

        per_item = []
        for rec in subset:
            gold = official_answers(rec)
            pred = predictions.get(rec["id"])
            pred_fmt = module.format_predictions(pred, "kg")
            per_item.append({
                "qid": rec["id"],
                "pred": pred,
                "gold": gold,
                "em": int(module.calculate_em(pred_fmt, gold, "kg")),
                "f1": float(module.calculate_f1(pred_fmt, gold, "kg")),
                "hits1": int(module.calculate_h1(pred_fmt, gold, "kg")),
            })
        agg = {
            "hits@1": parsed["Hits@1"],
            "em": parsed["Exact Match"],
            "f1": parsed["F1"],
            "n": len(per_item),
        }
        # 官方 stdout 聚合值必须与逐条函数结果一致
        checks = {
            "hits@1": abs(agg["hits@1"] - sum(i["hits1"] for i in per_item) / len(per_item)) < 1e-9,
            "em": abs(agg["em"] - sum(i["em"] for i in per_item) / len(per_item)) < 1e-9,
            "f1": abs(agg["f1"] - sum(i["f1"] for i in per_item) / len(per_item)) < 1e-9,
        }
        return {
            "available": True,
            "per_item": per_item,
            "aggregate": agg,
            "stdout": proc.stdout,
            "command": display_cmd,
            "consistent": all(checks.values()),
            "consistency_detail": checks,
        }
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
