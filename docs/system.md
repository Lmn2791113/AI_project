# system.md — 系统说明（默认链路与可选项）

> 面向：验收者/答辩者。口径来源：`plan_spec.md` S10/S11、`docs/decisions.md` DEC-02；数值来源：`results/node9_metrics.json`。
> 一句话：**默认链路 = B3（无 A\*、无校准、无拒答）**；A\* 与校准保留为可选开关与消融配置。

## 1. 数据与输入

| 项 | 内容 |
|---|---|
| 数据集 | Mintaka 印地语多跳子集（train 772 / dev 98 / test 220） |
| 图谱 | 离线 Wikidata 快照（QLever 索引 `wikidata-dump-23.11.2026-git024e571`，1—2 跳 truthy 边） |
| 输入 | 印地语问题 + **给定起始实体 QID**（受控设定，实体链接不在研究范围） |
| 预算 | `max_edges=4000`、`max_candidates=1200`，cap 先于排序，全系统共用 |

## 2. 系统一览

| 系统 | 候选池 | 路径 | 排序 | 校准/拒答 | 角色 |
|---|---|---|---|---|---|
| B0 | 无 | 无 | `gold_entities[0]` 直接作答 | 无 | 零检索下限 |
| B1 | 1 跳 | 无 | 支持度 | 无 | 基线 |
| B2 | 1—2 跳 | 无 | 支持度 | 无 | 基线 |
| **B3（默认）** | 1—2 跳 | 无 | 关系线索加权 | 无 | **默认运行链路** |
| P1 | 同 B3 | **A\***（可选） | 线索分+路径代价+2 跳先验 | 无 | 方法对照 |
| Full | 同 P1 | A\* | 同 P1 | 四特征校准 + τ 拒答 | 完整方法 |
| Abl-1 | 同 P1（depth2） | 无 | B3 排序 | `margin_rel`+`qa_sim` 两特征 | 去路径消融（指标与 B3 等价） |
| Abl-2 | 同 P1 | A\* | 同 P1 | 无 | 去校准消融（与 P1 逐条相同） |

## 3. 默认与开关

| 开关 | 打开方式 | 效果 |
|---|---|---|
| A\* | `system_mode=P1` / `Full` | 启用多源 A\* 路径搜索（S10.2） |
| 校准 + 拒答 | `system_mode=Full` | 四特征 OOF/Platt 概率 + dev 冻结 τ |
| 消融 | `Abl-1` / `Abl-2` | 去路径 / 去校准 |
| 默认 | `system_mode=B3`（文档口径） | 无 A\*、无校准、`calibrated_confidence=null` |

- 代码侧默认值**已落地（`9b2cf41`）**：`src/api/app.py` 缺省走 `service.default_system`（`configs/node8_full.json` = `"B3"`），`/api/config` 回显 `default_system`、`astar_enabled=false`、`calibration_enabled=false`；Streamlit 下拉默认项同步为 B3。请求仍可用 `system` 或 `system_mode` 显式覆盖。
- 启动硬条件：`OFFLINE=1`；推理期不联网。

## 4. 为什么默认是 B3（不是 Full）

| 对比（test 220，官方 kg，Hits@1） | 值 |
|---|---|
| B3 | 7.27%（95% CI [3.64, 10.92]） |
| Full | 5.45%（95% CI [2.73, 8.64]） |
| B3 − Full | **+1.82pp**（95% CI [+0.45, +3.64]，不含 0） |
| P1 vs B3 | −1.82pp（95% CI [−4.09, −0.45]，不含 0 → P1 显著更低） |

结论：在冻结快照与现有实现下，"A\* + 四特征校准"未带来增益；默认链路选 B3 属**工程取舍**。
**表述纪律**：不得写成"B3 是最优方法"或"方法超过基线"；P1<B3、拒答 0%、`operating_point_feasible=false` 必须如实写入报告与演示。

## 5. 产物与服务

| 层 | 入口 | 产物 |
|---|---|---|
| 快照 | `scripts/`（节点 3/4） | `data/snapshot/*.jsonl` + `manifest.json`（基线 `39ff42e4…`） |
| 实验 | `scripts/run_node7_dev.sh`、`run_node8_dev.sh`、`run_node9_test.sh` | `results/node{7,8,9}_*.json`、`predictions_*` |
| 服务 | `scripts/run_node8_api.sh`（FastAPI）、`scripts/run_streamlit.sh` | `/api/health`、`/api/ask`、`/api/config` |

详见 `README.md`「默认链路与切换」「启动后台与前端」。
