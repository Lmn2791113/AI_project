#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成论文图 1—5（灰度、300 dpi）。

数据全部取自 data/paper_numbers.json（由 build_paper_data.py 从项目产物抽取）。
图 1 为流程示意（按 plan_spec S11.1 的系统定义绘制）；图 2—5 为数据图。
"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

plt.rcParams["font.family"] = ["Noto Serif CJK SC"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["font.size"] = 9
plt.rcParams["savefig.dpi"] = 300

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "paper_numbers.json")
FIG = os.path.join(HERE, "..", "figures")
os.makedirs(FIG, exist_ok=True)
D = json.load(open(DATA, encoding="utf-8"))

GRAYS = ["#000000", "#3d3d3d", "#6e6e6e", "#9a9a9a", "#c2c2c2", "#e0e0e0", "#f2f2f2", "#ffffff"]
HATCH = ["", "///", "...", "xxx", "\\\\\\", "---", "+++", "OO"]


def save(fig, name):
    path = os.path.join(FIG, name)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", path)


# ---------------- 图 1：系统框架与实验流程 ----------------
fig, ax = plt.subplots(figsize=(6.9, 3.6))
ax.set_xlim(0, 14)
ax.set_ylim(0, 8)
ax.axis("off")


def box(x, y, w, h, text, fs=7.4, ls="-"):
    ax.add_patch(Rectangle((x, y), w, h, facecolor="white", edgecolor="black", linewidth=0.9, linestyle=ls))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, linespacing=1.6)


def arrow(x1, y1, x2, y2, ls="-"):
    ax.add_patch(
        FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=7,
                        linewidth=0.8, color="black", linestyle=ls, shrinkA=1, shrinkB=1)
    )


box(0.2, 5.5, 3.0, 1.4, "Mintaka 印地语子集\n五条件筛选\n772 / 98 / 220")
box(0.2, 3.2, 3.0, 1.4, "QLever Wikidata\n离线快照\n1,090 条 · 1—2 跳")
box(3.9, 4.3, 3.0, 1.6, "候选子图构建\ncap 4,000 边\n1,200 候选")
box(3.9, 1.9, 3.0, 1.2, "B1 / B2\n支持度排序基线")
box(7.7, 6.0, 3.0, 1.2, "B3 关系线索加权\n（默认链路）")
box(7.7, 4.1, 3.0, 1.2, "P1 多源 A* 路径\n（可选）")
box(7.7, 2.0, 3.0, 1.2, "Full 四特征校准\n+ τ 拒答（可选）")
box(11.3, 4.5, 2.5, 1.6, "评测\n官方 kg 指标\n配对 bootstrap")
box(11.3, 2.1, 2.5, 1.3, "消融\nAbl-1 / Abl-2")
box(11.3, 6.5, 2.5, 1.2, "人工评价\n50 + 20 条")

arrow(2.3, 5.5, 4.2, 5.9)
arrow(2.3, 3.9, 4.2, 4.55)
arrow(5.4, 4.3, 5.4, 3.1)
arrow(6.9, 5.6, 7.7, 6.55)
arrow(6.9, 5.1, 7.7, 4.7)
arrow(6.9, 4.4, 7.7, 2.65)
arrow(10.7, 6.55, 11.3, 5.75)
arrow(10.7, 4.7, 11.3, 5.35)
arrow(10.7, 2.65, 11.3, 5.0)
arrow(10.7, 2.4, 11.3, 2.75, ls="--")
arrow(12.55, 6.5, 12.55, 6.11, ls="--")
ax.text(0.2, 0.55, "注：实线为主实验链路；虚线为可选或独立环节。B0 为无检索下限（直接把首个给定实体作为答案），未单列。",
        ha="left", va="center", fontsize=6.8)
save(fig, "fig2_framework.png")

# ---------------- 图 2：数据筛选瀑布 ----------------
t1 = D["table1"]
stages = ["官方划分", "多跳", "实体答案", "实体含 QID", "答案含 QID"]
vals = {
    "train": [14000, 1400, 814, 812, 772],
    "dev": [2000, 200, 101, 100, 98],
    "test": [4000, 400, 229, 229, 220],
}
fig, ax = plt.subplots(figsize=(6.4, 3.1))
w = 0.26
xs = range(len(stages))
for i, (split, color, hatch) in enumerate(zip(["train", "dev", "test"], GRAYS[:3], HATCH[:3])):
    offs = (i - 1) * w
    bars = ax.bar([x + offs for x in xs], vals[split], width=w, color="white",
                  edgecolor="black", hatch=hatch, linewidth=0.8, label=split)
    for b, v in zip(bars, vals[split]):
        ax.text(b.get_x() + b.get_width() / 2, v * 1.06, f"{v:,}", ha="center", va="bottom", fontsize=6.6, rotation=90)
ax.set_yscale("log")
ax.set_ylim(30, 60000)
ax.set_xticks(list(xs))
ax.set_xticklabels(stages, fontsize=8)
ax.set_ylabel("样本数（对数刻度）", fontsize=8)
ax.legend(frameon=False, fontsize=7.5, ncol=3, loc="upper right")
ax.grid(axis="y", linestyle=":", linewidth=0.5, color="#999999")
ax.set_axisbelow(True)
save(fig, "fig1_filter_funnel.png")

# ---------------- 图 3：主结果 Hits@1 与 95% CI ----------------
rows = D["table3"]
names = [r["system"] for r in rows]
hits = [r["hits1"] for r in rows]
lo = [r["hits1"] - r["hits1_ci"][0] for r in rows]
hi = [r["hits1_ci"][1] - r["hits1"] for r in rows]
fig, ax = plt.subplots(figsize=(6.4, 3.1))
bars = ax.bar(range(len(names)), hits, width=0.6, color="white", edgecolor="black",
              hatch=[HATCH[i % len(HATCH)] for i in range(len(names))], linewidth=1.0)
for i, (b, v, e_lo, e_hi) in enumerate(zip(bars, hits, lo, hi)):
    ax.errorbar(b.get_x() + b.get_width() / 2, v, yerr=[[e_lo], [e_hi]], fmt="none",
                ecolor="black", elinewidth=1.0, capsize=3)
    ax.text(b.get_x() + b.get_width() / 2, v + e_hi + 0.35, f"{v:.2f}", ha="center", fontsize=7.2)
ax.set_xticks(range(len(names)))
ax.set_xticklabels(names, fontsize=8.5)
ax.set_ylabel("Hits@1（%）", fontsize=8)
ax.set_ylim(0, 13)
ax.axhline(0, color="black", linewidth=0.8)
ax.grid(axis="y", linestyle=":", linewidth=0.5, color="#999999")
ax.set_axisbelow(True)
ax.text(0.01, 0.96, "误差棒为 1,000 次按 qid 配对 bootstrap 的 95% percentile CI；n=220",
        transform=ax.transAxes, fontsize=7, va="top")
save(fig, "fig3_main_hits1.png")

# ---------------- 图 4：九类失败计数矩阵（含小类放大） ----------------
import numpy as np
fail = D["table4"]["failure"]
cls = ["hit", "no_subgraph", "in_nodes_not_on_path", "truncated", "beyond_2hop_or_nontruthy",
       "cap_dropped", "pool_excluded", "ranking_error", "other"]
lab = ["命中", "无子图", "不在路径", "截断", "超 2 跳", "上限丢弃", "池排除", "排序错", "其他"]
sys_order = ["B0", "B1", "B2", "B3", "P1", "Full", "Abl-1", "Abl-2"]
M = np.array([[fail[s][c] for c in cls] for s in sys_order], dtype=float)
vmax = M.max()
shade = np.log1p(M) / np.log1p(vmax)
fig, ax = plt.subplots(figsize=(6.0, 3.0))
im = ax.imshow(shade, cmap="Greys", vmin=0, vmax=1, aspect="auto")
for i in range(M.shape[0]):
    for j in range(M.shape[1]):
        v = int(M[i, j])
        ax.text(j, i, str(v), ha="center", va="center", fontsize=9.0,
                color="white" if shade[i, j] > 0.62 else "black")
ax.set_xticks(range(len(cls)))
ax.set_xticklabels(lab, fontsize=7.6, rotation=30, ha="right", rotation_mode="anchor")
ax.set_yticks(range(len(sys_order)))
ax.set_yticklabels(sys_order, fontsize=8.6)
ax.set_xticks(np.arange(-0.5, len(cls), 1), minor=True)
ax.set_yticks(np.arange(-0.5, len(sys_order), 1), minor=True)
ax.grid(which="minor", color="white", linewidth=1.2)
ax.tick_params(which="minor", length=0)
cb = fig.colorbar(im, ax=ax, fraction=0.026, pad=0.015)
cb.set_label("灰度 ∝ log(1+n)", fontsize=7.0)
cb.ax.tick_params(labelsize=6)
fig.text(0.5, -0.17, "注：单元格为条数（n=220，逐系统互斥，九类之和=220）；「截断」为快照截断，「超 2 跳」含非 truthy，\n"
         "「上限丢弃」为候选上限丢弃，「池排除」为答案池排除；灰度按 log(1+n) 映射，故 1 条、5 条等小类亦可辨；Abl-2 与 P1 逐项相同。",
         ha="center", va="top", fontsize=6.2)
save(fig, "fig4_failure_types.png")

# ---------------- 图 5：校准可靠性（Full / Abl-1） ----------------
# 分箱数据取自 node9_metrics.json calibration.*.ece.bins（经 paper_numbers.json 转存）
cb = D["table4"]["calibration_bins"]
bins_full = [(b["avg_conf"], b["acc"], b["n"]) for b in cb["Full"] if b["n"] > 0]
bins_abl1 = [(b["avg_conf"], b["acc"], b["n"]) for b in cb["Abl-1"] if b["n"] > 0]
fig, ax = plt.subplots(figsize=(3.9, 3.5))
ax.plot([0, 1], [0, 1], color="black", linewidth=0.8, linestyle="--")
ax.plot([b[0] for b in bins_full], [b[1] for b in bins_full], marker="o", markersize=5,
        color="black", linewidth=1.0, label="Full")
ax.plot([b[0] for b in bins_abl1], [b[1] for b in bins_abl1], marker="s", markersize=5,
        color="black", linewidth=1.0, linestyle=":", markerfacecolor="white", label="Abl-1")
for b in bins_full[1:]:
    ax.annotate(f"n={b[2]}", (b[0], b[1]), textcoords="offset points", xytext=(8, 6), fontsize=7)
for b in bins_abl1[1:]:
    ax.annotate(f"n={b[2]}", (b[0], b[1]), textcoords="offset points", xytext=(8, 6), fontsize=7)
ax.set_xlim(-0.02, 1.0)
ax.set_ylim(-0.07, 1.0)
ax.set_xlabel("平均置信度", fontsize=8)
ax.set_ylabel("实际准确率", fontsize=8)
ax.legend(frameon=False, fontsize=7.5, loc="upper left")
ax.grid(linestyle=":", linewidth=0.5, color="#999999")
ax.set_axisbelow(True)
ax.text(0.98, 0.03, "ECE：Full 0.031 / Abl-1 0.028\nBrier：Full 0.0368 / Abl-1 0.0618",
        transform=ax.transAxes, fontsize=6.8, ha="right", va="bottom")
save(fig, "fig5_calibration.png")
