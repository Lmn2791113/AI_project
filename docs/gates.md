# gates.md — 阶段门槛判定记录

- 用途：记录每个阶段"是否可进入下一阶段"的判定、证据来源与遗留项去向。判定只认可复算的证据（真实运行产物 + 审查/测试结论），不认口头结论。
- 判定口径：**通过** = 计划书该阶段硬门槛全部满足且无阻断项；**有条件通过** = 数据可用但存在重要级偏差，需指定关闭时点；**不通过** = 存在阻断项。
- 维护：技术负责人；每条记录含日期、证据路径、指标、参数与 carry 项去向。

---

## G6　节点 6 门槛判定：**通过**（2026-12-27）

### 1. 判定结论

节点 6 门槛满足：**在真实运行、官方 kg 口径下产出 Hits@1 / EM / F1 = 0.30 / 0.30 / 0.30（n=20）**，数值由官方 `evaluate.py` 子进程 stdout 与本项目自实现逐条对账一致（20/20 无失配）。节点 5 复查结论为"M1、M2、M3 关闭"，遗留 R1—R4 均为建议级，不构成阻断。据此**允许进入节点 7**。

### 2. 证据

| 证据 | 路径/来源 | 关键值 |
|---|---|---|
| 首版指标产物 | `results/first_metrics.json`（`schema_version 1.1.0`） | `run_id = n5-20261227-cuepath-v0-cb2535a10c11`；`stage = smoke_end_to_end_first_metrics` |
| 节点 5 复查报告 | `reviews/node5_review.md` §6.3 | M1/M2/M3 关闭；官方 kg 三指标另起子进程重跑一致；双向对账 20/20 |
| 官方 stdout | `first_metrics.json` → `metric.official.stdout` | `Exact Match: 0.3000` / `F1: 0.3000` / `Hits@1: 0.3000` |
| 官方脚本 | `data/raw/mintaka/evaluate.py` | `sha256 = 383e470ebe2cd37ad19d4ecd09991c413249a5c0d928c60f7cc6b9e6d094369b` |
| 运行元数据 | `results/run_meta.json` | `offline = true`；`git_commit = null`（`git_state=unversioned`，双指纹替代，见 `plan_spec.md` S8-11） |

数据指纹（本次判定所依据的输入，任何人复算须一致）：
`smoke20 d4034672…`、`processed dev 5f4e0a13…`、`snapshot dev b977c3dc…`、`manifest 39ff42e4…`、`labels f2de3adf…`、`code_fingerprint 8df02247…`。

### 3. 官方 kg 指标

| 指标 | 值 | 口径 |
|---|---|---|
| Hits@1 | **0.30**（6/20） | 官方 kg 模式，预测 QID 列表与金标准 QID 列表精确匹配 |
| EM | **0.30** | 同上 |
| F1 | **0.30** | 同上（kg 模式下与 EM 同值） |
| 对账 | 一致 | 官方 vs 自实现（`strip_upper` 归一化、多答案 any）逐条比对，`mismatches = []` |
| 结构上限 | 0.45（9/20） | `candidate_coverage`：金标 QID 出现在 cap 后候选集中的比例 |
| 线索覆盖 | 0.80（16/20） | `cue_coverage`；有线索组命中率 0.375，无线索组见产物 |

### 4. 候选预算（cap，全系统共用）

| 项 | 值 |
|---|---|
| `max_edges` | **4,000**（实际使用 33,402 / 33,614） |
| `max_candidates` | **1,200**（实际保留 19,336 / 25,587） |
| 受 cap 影响记录 | 边 1 条、候选 8 条 |
| 金标被 cap 丢弃 | `gold_dropped_by_cap = []`（0 条） |

### 5. 失败分类（8 类，互斥，和 = 20）

`hit 6` / `no_subgraph 0` / `cap_dropped 0` / `truncated 7` / `beyond_2hop_or_nontruthy 4` / `in_nodes_not_on_path 0` / `ranking_error 3` / `other 0`；7+4+3+6 = 20，与 `reviews/node5_review.md` 独立重算逐键相同。

### 6. Carry 项（R1—R4 带入后续）

| 编号 | 内容 | 去向 | 关闭标准 |
|---|---|---|---|
| **R1** | `two_hop_supported` 对"同时存在 1 跳与 2 跳路径"的候选也置 True，**"2 跳优先"在 3 条排序错里 0 条生效** | **带入节点 7 排序设计（P1 A\*）**：把"路径长度偏好"从布尔标记改为可解释的路径代价/启发式项，并在单测里构造"1 跳与 2 跳同时存在"的样例验证偏好确实生效 | 节点 7 单测含该样例且排序结果可解释 |
| R2 | 预测文件每次运行 `latency_ms` 变动，"逐字节一致"只对 metrics/failures 成立 | 节点 7 产物设计：预测文件增加稳定字段区（`qid/system/pred_qid/evidence_path/score`），延迟单列 | 忽略延迟列时预测文件可哈希复现 |
| R3 | 线索词表未覆盖导致金标得 0 分，未单列原因 | 节点 7 失败分类增"线索未覆盖"子项或并入排序错并注明 | 失败表中可单独统计 |
| R4 | `configs/node5_smoke.json` 的描述性键（`edge_order`/`candidate_order`/`cap_note`/`spec_note`）不被代码读取 | 节点 7 配置加载器做 schema 校验（未知键报错或 warn） | 配置校验有单测 |

### 7. 判定要点

- 门槛判定以"真实运行 + 官方脚本 stdout"为准，不以自实现指标替代；本次两口径一致，故可直接写论文表 3 的 B 线起点。
- 0.30 是**20 条冒烟集**的首版数值，仅用于证明流程可跑通与门槛达成，**不得**当作最终结果写进论文主表；正式指标在 test 220 条上一次评（`plan_spec.md` S10.4）。
- R1 属"方法层面偏好未生效"，虽不阻断，但直接关系 RQ1（A\* 是否优于候选子图），故强制带入节点 7，不作为可选建议。

---

## 用户决定（User Decisions）

> 本节记录用户对"是否修复/是否扩范围"的显式决定，作为后续节点（9/13/DEMO）的约束来源，未经用户再次确认不得推翻。

### UD-2026-12-27-01　P1 < B3 与拒答失效：**按原样保留，不救正结果**

**决定原文（用户，2026-12-27）**

> "P1<B3（8.16% vs 9.18%）与 τ=0/拒答 0%/operating_point_feasible=false 按原样保留，不尝试修复或扩大范围救成正结果。节点 9 跑完后按配对 bootstrap 结论定性；节点 13 论文写作时把 P1 与 B3 的对比（含置信区间与归因）和拒答 0%、operating_point_feasible=false 作为负面结果与局限如实写入；摘要、结论和 DEMO 脚本都不得宣称方法超过基线或拒答有效。"

**登记事实（dev，n=98）**

| 项 | 值 | 来源 |
|---|---|---|
| B3 Hits@1 | 9.18% | `results/node7_dev_metrics.json` |
| P1 Hits@1 | 8.16% | 同上 |
| τ | 0（选 τ 过程未产生可用阈值） | 同上 |
| 拒答率 | 0% | 同上 |
| `operating_point_feasible` | `false` | 同上 |

**由此产生的执行约束（详见 `plan_spec.md` S11）**

| 节点 | 约束 |
|---|---|
| 节点 9 | 只做配对 bootstrap（1,000 次，95% CI）；**CI 跨 0 只能写"未见显著差异"**，不得写"接近/略优/略劣"；不因结果重调冻结常数、不改 f2 定义、不重选 τ、不增范围 |
| 节点 13 | 论文表 4 必列 B3 与 P1 差值 + CI + 归因三项；拒答 0% 与 `operating_point_feasible=false` 必须写入失败分析与局限；摘要与结论不得宣称超越基线或拒答有效 |
| DEMO | 解说词与字幕不得宣称"超过基线""拒答有效"；必须口播 P1 低于 B3、拒答 0%、工作点不可用；展示数字须与 `results/` 文件一致 |
| 终检 | 论文/PPT/DEMO 中出现"显著提升/优于基线/拒答有效"等表述即判不合格并打回 |

**关闭状态**：不设关闭条件（负面结果按原样交付）；本条在节点 9 结论出具后仅追加 bootstrap 数值，不改结论。

---

## G7　节点 7 复查门槛：**通过**（2026-12-27）

### 1. 判定结论

系统矩阵（B1/B2/B3/P1）在 dev 98 上真实运行、官方 kg 口径出指标、产物可复现；复查提出的 R1、R2 已由 plan_spec v1.1.8 同步（产物字段表、9 类失败含 `pool_excluded`、trace 默认 gzip 与 `--full-trace`、test 全量断言 `hit_cap=0`）。**允许进入节点 8**。

### 2. 证据

| 证据 | 路径/值 |
|---|---|
| 复查报告 | `reviews/node7_review.md`（R1、R2 已登记 S10.1/S10.2） |
| 指标 | `results/node7_dev_metrics.json`（B1/B2 0%、B3 9.18%、P1 1.02%） |
| 预测与产物 | `results/predictions_{sys}_dev.jsonl`、`node7_p1_astar_runs.jsonl`、`node7_latency.jsonl`、`node7_timing.json` |
| 规格版本 | plan_spec v1.1.7（首轮修订）、v1.1.8（R1/R2 同步） |

### 3. 判定要点

- B1/B2 = 0% 属**预期基线现象**（无问题线索的纯支持度基线），已在 S10.1 定性，不作为失败。
- P1 首轮 1.02% 已由 S10.2 修正目标深度规则（只认 depth=2、无 2 跳才回退）与目标排序（线索分 + 路径代价 + 2 跳先验）。

---

## G8　节点 8 复查门槛：**通过（有条件）**（2026-12-27）

### 1. 判定结论

校准、拒答曲线、API 契约、前端真实 HTTP、git 冻结与可复现性均通过；复查 2 项重要（M1 `path_len_norm` 退化、M2 503 泄漏绝对路径）已在 `103dd8b` 修复并复跑，`run_meta` 指向该提交；plan_spec v1.1.9/v1.2.0 已登记 `path_len_norm` 新定义、tag 口径与提交口径。**允许进入节点 9**。

### 2. 证据

| 证据 | 路径/值 |
|---|---|
| 复查报告 | `reviews/node8_review.md`（阻断 0 / 重要 2 / 建议 6） |
| 修复提交 | `103dd8b`（去退化 + 503 脱敏 + 产物卫生） |
| 冻结 tag | `v0.1` → `7a6f0d0`（消息含 smoke 0.30(n=20) 与 Full dev 8.16%） |
| 指标 | `results/node8_dev_metrics.json`（Full dev Hits@1 8.16%） |
| 运行元数据 | `results/node8_run_meta.json`（`git_commit=103dd8b`、`run_id=n8-20261227-full-53e33e522e12`） |
| 环境基线 | `docs/env_baseline.md`（双指纹算法、两类提交口径、数据锚点） |

### 3. 条件（非阻断，随节点 9/13 关闭）

| 编号 | 内容 | 关闭时点 |
|---|---|---|
| C1 | plan_spec v1.1.9 已完成 `path_len_norm` 定义更新，Full 需按新定义重训（节点 8 已重跑） | 已关闭 |
| C2 | 仓库内绝对路径残留（`reviews/`、`tests/`、`docs/`）以 `<WORK>` 占位清理后提交 | 节点 9 开工前（本次清理 commit） |
| C3 | tag 消息与 `run_meta` 提交的数值口径歧义（0.30 冒烟 vs 8.16% dev） | 已由 S8-13/S8-14 与 `env_baseline.md` 登记关闭 |

---

## G9　节点 9 复查门槛：**通过**（2026-12-27）

### 1. 判定结论

节点 9（test 220 一次性正式评价 + 消融 + bootstrap）经独立审查**通过**：阻断 0 / 重要 1 / 建议 5；唯一重要项 **M1（Abl-1 归因与表注表述）** 已在 **`8b8ff9d`** 修复（配置与代码校验一致：Abl-1 = 同 P1 池 + 无 A\* + B3 排序 `cue→support→hop` + `margin_rel`/`qa_sim` 两特征重训）。**允许进入节点 10**。

### 2. 证据

| 证据 | 路径/值 |
|---|---|
| 审查报告 | `reviews/node9_review.md`（结论：通过；阻断 0 / 重要 1 / 建议 5） |
| 修复提交 | `8b8ff9d`（M1/S1—S5 修复并复用既有 predictions 重建产物） |
| 指标与统计 | `results/node9_metrics.json`（8 系统 × 220；`bootstrap.pairs` 含 `P1_vs_B3` 等） |
| 独立验收 | `tests/node9_test_report.md` + `tests/node9_test_result.json`（68/68） |
| 人评材料 | `docs/human_eval/`（`manual.md`、`sampling.json`、`eval_50.md`、`relabel_20.md`；PDF 留工作区不入库） |

### 3. 判定要点

- 审查未在 test 上重跑任何系统推理（遵守"test 只评价一次"），系统定义以"配置 + 代码校验"核对。
- 遗留为建议级（如评价时点早于台账锁的事后登记），不影响结论；已随 G10 条件登记。

---

## G10　节点 10 门槛判定：**通过**（2026-12-27，允许进入节点 11）

### 1. 判定结论

主实验（八系统 × test 220 各一次）满足计划书 §6 与 plan_spec S11 的全部门槛条件：**test 仅评价一次、八系统各 220 条齐备、官方 kg 指标、bootstrap 可逐位复现、无手改指标、82 单测 + 3 前端冒烟通过**。**允许进入节点 11（结果整理与图表）**。

### 2. 门槛条件核对

| # | 条件 | 实测 | 判定 |
|---|---|---|---|
| 1 | test 仅评价一次 | `run_meta.test_run_count=1`；审查与验收均未触发 test 推理 | ✅ |
| 2 | 八系统各 220 条 | B0/B1/B2/B3/P1/Full/Abl-1/Abl-2 均 `n=220`，合计 1,760 条预测 | ✅ |
| 3 | 官方 kg 指标 | 由 `data/raw/mintaka/evaluate.py`（kg 模式）产出，非自实现 | ✅ |
| 4 | bootstrap 逐位复现 | 配对 1,000 次、`seed=20261227`、`paired_by=qid`、`qid_order_sha256=14e95288…`；审查独立复算逐位一致 | ✅ |
| 5 | 无手改 | 指标/CI 全部由脚本落盘，`results/node9_metrics.json` 与 predictions 哈希自校验；无人工编辑记录 | ✅ |
| 6 | 单测与前端冒烟 | pytest **82 passed**；前端冒烟 **3/3 OK** | ✅ |
| 7 | 独立验收 | `tests/node9_test_report.md`：**68/68（100%）**，6 组断言 | ✅ |

### 3. 主结果（test 220，官方 kg，Hits@1）

| 系统 | Hits@1 | 95% CI（配对 bootstrap） |
|---|---|---|
| B0 | 0.00% | [0.00, 0.00] |
| B1 | 1.82% | [0.45, 3.64] |
| B2 | 0.91% | [0.00, 2.27] |
| B3 | **7.27%** | [3.64, 10.92] |
| P1 | 5.45% | [2.73, 8.64] |
| Full | 5.45% | [2.73, 8.64] |
| Abl-1 | **7.27%** | [4.09, 10.91] |
| Abl-2 | 5.45% | [2.73, 8.64] |

关键对比：**P1 vs B3 = −1.82pp（95% CI [−4.09, −0.45]，`ci_crosses_zero=false`）** → 如实报告为"**P1 显著低于 B3**"（负面结果，按 `UD-2026-12-27-01` 保留，不救正）；`B0 vs Full = −5.45pp` CI 不含 0；`B1 vs Full = −3.64pp` CI 含 0 → 只能写"未见显著差异"。

### 4. 进入节点 11 的前置说明

- 表 3/表 4 与本表数字必须与 `results/node9_metrics.json` 一致；P1/Full/Abl-2 三者 Hits@1 相同（校准未改变 Top-1），须在表注写明"校准仅改变置信度与拒答，不改变排序首位"。
- 拒答率 0%、`operating_point_feasible=false` 一并进入表 4 与局限（S11.7）。
- 图表不得平滑或隐去 CI；不得出现"提升/优于基线/拒答有效"等表述。

---

### UD-2026-12-27-02　默认运行链路切至 **B3**（A\* 与校准降为可选开关）

**决定原文（用户，2026-12-27）**

> "默认运行链路切到 B3（与 Abl-1 指标等价；无 A\*、无校准），A\* 与校准保留为可选开关/消融配置。"

**依据（test 220，官方 kg，`results/node9_metrics.json`）**

| 系统 | Hits@1 | 95% CI |
|---|---|---|
| B3 | **7.27%** | [3.64, 10.92] |
| Full | 5.45% | [2.73, 8.64] |
| **B3 − Full** | **+1.82pp** | **[+0.45, +3.64]**（`ci_crosses_zero=false`） |
| Abl-1 | 7.27% | 与 B3 等价（同池、无 A\*、B3 排序、两特征校准） |
| Abl-1 − Full | +1.82pp | [+0.45, +3.64] |

即：在 test 上"加 A\* + 四特征校准"相对 B3 未见增益、反而显著更低；默认链路取 B3 更符合实测。

**声明（不改实验结论）**

1. **仅改"默认运行"**：服务/演示/自检的默认系统由 Full 改为 B3；实验矩阵（八系统）、指标、bootstrap、表 3/表 4 **一律不变**。
2. **P1 < B3 仍如实写**（`UD-2026-12-27-01`）：论文、PPT、DEMO 继续报告 `P1 vs B3 = −1.82pp，95% CI [−4.09, −0.45]`，并说明"默认切 B3 是工程结论，不是学术上的方法优越"。
3. **A\* 与校准保留**：`system_mode=P1/Full`、`Abl-1/Abl-2` 与 `h_mode`、校准配置全部保留为可选开关与消融用途，不删除代码、不改冻结常数。
4. **不得反向表述**：不得写"采用 B3 说明 B3 是最优方法"或"放弃 A\* 因方法无效"之外的任何拔高；准确表述为"默认链路按实测选择无 A\*、无校准的 B3 变体"。

**影响面与落地（已落地，`9b2cf41`）**：`docs/decisions.md` DEC-02；配置与命令行切换见 README"默认链路与切换"节；代码侧已改——`src/api/app.py` 缺省走 `service.default_system`（`configs/node8_full.json` = `"B3"`）并支持 `system` 别名，`/api/config` 回显 `default_system`/`astar_enabled=false`/`calibration_enabled=false`，`frontend/streamlit_app.py` 下拉默认项同步为 B3。

**证据（T-B3-1 关闭，`9b2cf41`）**

| 项 | 结果 |
|---|---|
| 默认系统 | `default_system="B3"`；`astar_enabled=false`、`calibration_enabled=false`（`tests/node8_default_b3_verify_result.json` → `checks` 9/9 `true`） |
| `/api/config` 回显 | `default_system`、`available_systems=[B1,B2,B3,P1,Full]`、A\*/校准开关状态均正确回显 |
| 与既有结果一致性 | 抽样 **20/220** 条经 API 走默认链路，答案与 `results/predictions_b3_test.jsonl` **逐条一致**（`b3_matches_node9_20=true`） |
| 可选系统仍可用 | `full_still_available=true`、`p1_still_available=true`（A\* 与校准未被移除） |
| 回归 | pytest **86 passed**（collect 86）；前端冒烟 **4/4** |

---

## 前序门槛索引（便于追溯）

| 门槛 | 结论 | 证据 |
|---|---|---|
| G3 快照验收（节点 3/4） | 条件关闭，通过 | `docs/snapshot_acceptance.md`（manifest 基线 `39ff42e4…`，1,090 条） |
| G5 节点 5 复查 | 通过（M1—M3 关闭，R1—R4 建议级） | `reviews/node5_review.md` §6.3 |
| G6 节点 6 门槛 | **通过**（kg 0.30/0.30/0.30） | 本文档第 1—5 节 |
| G7 节点 7 复查 | **通过**（R1/R2 已入 v1.1.8） | `reviews/node7_review.md`；本文档 G7 节 |
| G8 节点 8 复查 | **通过（有条件）**（2 重要已在 `103dd8b` 修复） | `reviews/node8_review.md`；本文档 G8 节；`docs/env_baseline.md` |
| G9 节点 9 复查 | **通过**（阻断 0 / 重要 1 / 建议 5；M1 已在 `8b8ff9d` 修复） | `reviews/node9_review.md`；本文档 G9 节 |
| G10 节点 10 门槛 | **通过**（test 一次性、8×220、官方 kg、bootstrap 逐位复现、82 单测 + 3 冒烟） | `results/node9_metrics.json`；`tests/node9_test_report.md`（68/68）；本文档 G10 节 |
