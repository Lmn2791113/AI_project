# decisions.md — 关键决策记录（ADR 简版）

> 用途：登记**改变默认行为或交付口径**的决策，保证"为什么这么做、怎么回滚"可追溯。
> 与 `gates.md` 的关系：门槛记录"过没过"，本文记录"改了什么默认、凭什么改、如何撤销"。
> 与 `plan_spec.md` 的关系：plan_spec 是可执行规格，本文是其默认值变更的依据来源。

---

## DEC-02　默认运行链路切至 B3（A\* 与校准降为可选）

| 项 | 内容 |
|---|---|
| 决策编号 | **DEC-02**（对应 `gates.md` UD-2026-12-27-02） |
| 日期 | 2026-12-27 |
| 状态 | **已生效（含代码默认值）**；代码提交 **`9b2cf41`**（T-B3-1 已关闭） |
| 决策人 | 用户；执行人：技术负责人 |

### 1. 决定

- **默认运行链路 = B3**：候选子图同 B2（1—2 跳、cap 4,000/1,200）+ 关系线索加权排序；**无 A\*、无校准、无拒答**。
- **A\* 与校准保留为可选开关**：`system_mode=P1`（启用 A\*）、`system_mode=Full`（A\* + 四特征校准 + τ 拒答）仍可用；`Abl-1`/`Abl-2` 保留为消融配置；代码、配置、冻结常数（`w_len=1.0`、`w_rel=1.0`、`max_expansions=6000`）**一律不删不改**。
- **实验系统不变**：八系统矩阵、test 220 一次性评价、官方 kg 指标、bootstrap 结果**全部保持原样**，本决策不产生任何新数值。

### 2. 依据

| 证据 | 值 |
|---|---|
| B3 Hits@1（test 220，官方 kg） | **7.27%**（95% CI [3.64, 10.92]） |
| Full Hits@1 | 5.45%（95% CI [2.73, 8.64]） |
| **B3 − Full** | **+1.82pp**，95% CI **[+0.45, +3.64]**，`ci_crosses_zero=false` |
| Abl-1 | 7.27%（与 B3 等价：同 P1 depth2 池、无 A\*、B3 排序、`margin_rel`+`qa_sim` 两特征重训），Abl-1 − Full 同为 +1.82pp |
| P1 vs B3 | −1.82pp，95% CI [−4.09, −0.45]（负面结果，按 UD-2026-12-27-01 保留） |
| 来源文件 | `results/node9_metrics.json`（`bootstrap.pairs.B3_vs_Full`、`P1_vs_B3`） |

结论：在冻结快照与现有实现下，"A\* + 四特征校准"相对 B3 没有带来增益且显著更低；默认链路据此选择 B3，属**工程取舍**，不构成对方法优劣的学术主张。

### 3. 影响面

| 区域 | 影响 | 是否需改动 |
|---|---|---|
| 实验结论 / 指标 / 表 3、表 4 / bootstrap | **无影响**（数值不回改） | 否 |
| README「默认链路」「快速开始」「curl 示例」 | 默认 `system_mode` 由 `Full` 改 `B3`；置信度字段为 `null` | **本次已改（文档）** |
| plan_spec S10.1/S10.2/S11 | 默认链路描述改 B3；A\*/校准标注"可选"；实验矩阵不变 | **本次已改（v1.2.1）** |
| API `src/api/app.py` 的 `system_mode` 默认值 | 已改：缺省走 `service.default_system`（配置 `"B3"`），并接受 `system` 别名；`/api/config` 回显 `default_system`、`astar_enabled=false`、`calibration_enabled=false` | **已改（commit `9b2cf41`）** |
| Streamlit `frontend/streamlit_app.py` 下拉默认项 | 已改：从 `/api/config` 读 `default_system` 作为下拉默认（缺省回退 `B3`），界面显示"默认系统：B3" | **已改（commit `9b2cf41`）** |
| 论文 / PPT / DEMO | 默认演示用 B3；仍须如实写 P1<B3 与拒答 0% | 节点 11/13/14 遵守 |
| 数据、快照、tag `v0.1`、冻结常数 | **不动** | 否 |

**T-B3-1（已关闭，2026-12-27，commit `9b2cf41`）**：`app.py` 缺省系统改由 `service.default_system` 决定（`configs/node8_full.json` 置 `"B3"`），`/api/config` 回显 `default_system`/`astar_enabled`/`calibration_enabled`，Streamlit 下拉默认项同步；验收：`tests/node8_default_b3_verify.py` 9/9 检查通过（默认 B3、20/220 条与 `predictions_b3_test.jsonl` 一致、P1/Full 仍可用）、pytest **86 passed**、前端冒烟 **4/4**。文档与代码口径现已一致，不再需要"显式传 B3"的临时约定。

### 4. 落地方式（当前可用）

```bash
# 默认（B3）：请求显式指定
curl -X POST http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"…","system_mode":"B3","language":"hi","seed_qids":["Q326246"]}'
```

### 5. 回滚方式（切回 Full 为默认）

| 场景 | 操作 |
|---|---|
| 仅单次调用 | 请求体改 `"system_mode":"Full"`（或 `P1` 只看 A\*、`Abl-1`/`Abl-2` 做消融） |
| 恢复文档默认（撤销 DEC-02） | 在 `gates.md` 追加 UD 撤销条目、把 `plan_spec` 升版（S10.1/S10.2 默认改回 Full）、README 默认改回 Full，并在本文档把 DEC-02 状态置为「已撤销（日期 + 原因）」 |
| 代码侧默认（若 T-B3-1 已落地） | `app.py` 默认值改回 `"Full"`；Streamlit 下拉 `index` 改回 `Full`；`/api/config` 的 `default_system` 同步 |
| 影响评估 | 回滚**不影响**任何已产出的指标与预测文件（默认值只影响"未显式指定时选哪个系统"） |

### 6. 关联

- `gates.md` UD-2026-12-27-01（P1<B3 与拒答失效保留）、UD-2026-12-27-02（本决策）、G10（test 主结果）
- `plan_spec.md` v1.2.1 S10.1/S10.2/S11
- `docs/env_baseline.md` §5 指标锚点
