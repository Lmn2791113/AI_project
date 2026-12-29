# 节点 9 独立验收测试报告

- 验收对象：节点 9「test 220 一次性正式评价 + 消融 + 配对 bootstrap」
- 验收角色：测试工程师（独立验收，**只验证不修改**）
- 验收日期：2026-12-27
- 被验版本：`8b8ff9d`（评价产物产生于 `b91c360`；`8b8ff9d` 仅复用 predictions 做只读重建）
- 执行位置：`<TMP>/n9v`（源仓库只读副本；`<WORK>` 工作根未被修改）
- **结论：通过**。4 项验收点全部满足，68/68 检查通过（通过率 100%）；4 项未关闭项均为建议级/追溯性，不阻断。
- 结构化结果：`tests/node9_test_result.json`（与本报告同目录；含 68 项断言、指标、CI、未关闭项）

---

## 0. 验收点结论

| 验收点 | 要求 | 实测 | 判定 |
|---|---|---|---|
| 1 | test 只评价一次（`test_run_count=1` + 台账/锁）；八系统各 220 条无缺行；B0/Abl-1/Abl-2/Full 定义正确 | 台账 1 条、计数 1、二次评价被拒（exit=3）；8×220 无缺行无重复；四项定义 220/220 对上 | **通过** |
| 2 | 官方 kg 指标 0 / 1.8 / 0.9 / 7.3 / 5.5 / 5.5 / 7.3 / 5.5；配对 bootstrap 1,000 次 95% CI，P1 vs B3 显著负、B3 vs Full 显著正 | 8 次独立子进程复算逐项相同；bootstrap 全部数值逐位复现；−1.818pp [−4.091,−0.455]、+1.818pp [+0.455,+3.636] | **通过** |
| 3 | cap/test/金标准一致、无手改、无缺行；Abl-1 与 B3 的 9/220 差异如实说明；结论不得宣称方法优越或拒答有效 | cap 4,000/1,200 全系统一致；金标 220/220 与官方一致；18/18 产物哈希自校验通过、重建逐字节复现；9/220 与命中集合相同已写明；未出现"提升"类表述 | **通过** |
| 4 | 82 项单测与 3 项前端冒烟通过；产物哈希自校验 | pytest 82 passed；前端冒烟 3/3 OK；run_meta 18 个产物 sha256/bytes 全部一致 | **通过** |

---

## 1. 验收环境与数据锚点

| 项 | 值 |
|---|---|
| OS / Python | Linux 6.18.5 / Python 3.13.5 |
| 依赖 | numpy 2.5.3、scikit-learn 1.9.1、pytest 9.1.1 |
| 运行方式 | `OFFLINE=1`、`PYTHONHASHSEED=0`；官方评价按系统各起一次子进程 |
| 被验提交 | `8b8ff9d3c409c7e176dbd69e4eb5663dd7aa4ad0` |
| 评价产物提交 | `b91c360a379451c0555fee63d34574c7340d4c39`（run_meta 记录） |
| manifest | `39ff42e488f6…`（v1.2.0） |
| test processed / snapshot | `bc54b0ff9a51…` / `b1c188028fb9…` |
| labels | `f2de3adf6196…` |
| 官方 `evaluate.py` | `383e470ebe2c…`（与 `docs/gates.md` G6 记录一致） |
| config | `107a5e7c5669…`（`configs/node9_test.json`） |
| Full 冻结模型 | `14f4033e9f90…`，τ = 0.0 |
| Abl-1 重训模型 | `6e60f8a03dee…`（2 特征，train 772） |

---

## 2. 用例设计与通过率

用例按验收点分 6 组、共 68 项断言，全部在只读副本内实际执行；明细见附录 A 与 JSON 的 `checks.items`。

| 组 | 覆盖内容 | 项数 | 通过 |
|---|---|---|---|
| A | 数据规模与八系统行集合（220×8） | 10 | 10 |
| B | 系统定义（B0 / Abl-1 / Abl-2 / Full / τ） | 15 | 15 |
| C | 官方 kg 指标独立复算与对账 | 18 | 18 |
| D | 配对 bootstrap 复刻与显著性 | 5 | 5 |
| E | cap / 公平性 / 台账 / Abl-1 差异 / 重建 / 哈希 | 15 | 15 |
| F | 金标准、结构自洽、失败分类、措辞 | 5 | 5 |
| **合计** | | **68** | **68（100%）** |

> 说明：为遵守"test 只评价一次"，本次**未在 test 上重跑任何系统推理**；系统定义以"配置 + 代码路径 + 产物字段 + 单测"核验，指标用官方脚本对**既有 predictions** 重算。

---

## 3. 一次性评价与台账/锁

| 检查 | 预期 | 实际 |
|---|---|---|
| `test_run_count` | 1 | `metrics.run_meta` = 1、`node9_run_meta.json` = 1 |
| 台账条数 | 1 | 1 条，`run_id=n9-20261227-test-16033be3d706`、records 220、systems 8 |
| 二次评价守卫 | 拒绝 | 实跑 `run_node9.py --split test` → 退出码 **3**，提示"已评价过 1 次…必须显式 --allow-rerun"，未创建锁、未写入任何产物 |
| `--allow-rerun` 计数 | 2 | `next_test_run_count(ledger, True)` = 2 |
| 锁机制 | 存在 | 代码 `results/node9_test_run.lock`（`open(...,'x')` + `atexit` 清理）；当前无残留锁 |
| 单次评价证据链 | — | 唯一 run_id；predictions mtime `19:43:05`（原始评价窗口 19:41:57—19:43:05）；`rebuild.test_reevaluated=false / predictions_reused=true`；聚合指标与 bootstrap 与 `4b79fb9` **逐位相同** |

**结论：满足**（台账与锁已生效）。遗留追溯问题见 O1：台账为事后 backfill，评价发生时锁尚未加入。

---

## 4. 八系统定义逐项

| 系统 | 验收要求 | 实测证据 | 判定 |
|---|---|---|---|
| B0 | 取第一个 `gold_entity` QID | `pred_qid == gold_entities[0]` **220/220**；无空 gold；`evidence_path=[]`、`raw_score=null`（设计） | 通过 |
| B1/B2/B3 | 节点 7 口径 | 行集合 220/220、命中 4/2/16，与失败分类一致 | 通过 |
| P1 | 节点 7 A\* | 扩展数 mean 1300.895、max 3794 < 冻结上限 6000；`hit_cap` 检查 pass（`max_expansions_not_hit`） | 通过 |
| Abl-1 ①同 P1 池 | 候选池 `depth2_then_depth1` | `n_candidates` 与 P1 **220/220 相等**；`target_depth_used=2`（220/220） | 通过 |
| Abl-1 ②无 A\* | 不做路径搜索 | `path_cost` **220/220 为 null**；efficiency `expansions.mean=0.0`（P1/Full = 1300.895） | 通过 |
| Abl-1 ③B3 排序 | `cue→support→hop` | `configs/node9_test.json:abl1.ranking` 与 `node7_systems.json:B3.ranking` **完全相同**；`validate_config` 强制校验；单测覆盖 | 通过 |
| Abl-1 ④两特征重训 | 仅 `margin_rel`+`qa_sim` | 模型产物 `features=['margin_rel','qa_sim']`、`coef` 两维；5 折 OOF、`n_train=617/618`（合计 772=train）；τ 在 dev 98 选择为 0.0 | 通过 |
| Abl-2 | =P1、不校准 | `pred_qid/evidence_path/raw_score` **220/220 相同**；`calibrated_conf` **220/220 为 null** | 通过 |
| Full | 冻结模型 + τ=0 | 模型 sha `14f4033e…` 与 `results/node8_calibration_model.json` 实算一致；τ=0.0；`pred_qid/evidence_path` 与 P1 220/220 相同；`calibrated_conf` 220/220 有值；拒答 0/220 | 通过 |

---

## 5. 官方 kg 指标（独立复算）

对 8 个 predictions 各起一个子进程运行 `evaluate.py --mode kg`，并与 `node9_metrics.json` 对账：

| 系统 | 期望 Hits@1 | 官方复算 | metrics | EM / F1 | 命中数 |
|---|---|---|---|---|---|
| B0 | 0.0% | 0.0000 | 0.0000 | 0.0 / 0.0 | 0 |
| B1 | 1.8% | 0.0182 | 0.0182 | 1.8 / 1.8 | 4 |
| B2 | 0.9% | 0.0091 | 0.0091 | 0.9 / 0.9 | 2 |
| B3 | 7.3% | 0.0727 | 0.0727 | 6.82 / 7.12 | 16 |
| P1 | 5.5% | 0.0545 | 0.0545 | 5.00 / 5.30 | 12 |
| Full | 5.5% | 0.0545 | 0.0545 | 5.00 / 5.30 | 12 |
| Abl-1 | 7.3% | 0.0727 | 0.0727 | 6.82 / 7.12 | 16 |
| Abl-2 | 5.5% | 0.0545 | 0.0545 | 5.00 / 5.30 | 12 |

- 8/8 系统 `official_hits1_*` 与 `official_matches_metrics_*` 全通过；官方脚本内部"stdout 聚合 vs 逐条均值"最大偏差 **4.5e-5**（恰为官方 stdout 4 位小数舍入；1e-9 容差会误判，见 O3）。
- 指标未使用自实现替代官方脚本；自实现 `hit_at_1` 仅用于命中集合与差异核对。

---

## 6. 配对 bootstrap

配置：`n_resamples=1000`、`seed=20261227`、`ci=[2.5,97.5]`、`method=percentile`、`paired_by=qid`、`qid_count=220`、`qid_order_sha256=14e95288…`。按 `qids=sorted(...)` + `default_rng(seed+idx)`（系统）/`seed+1000+pidx`（配对）独立复刻，**全部数值与 `node9_bootstrap.json` 逐位一致**（0 处差异）。

| 对比 | 差值 | 95% CI | 跨 0 | 结论 |
|---|---|---|---|---|
| **P1 vs B3** | **−1.818pp** | **[−4.091, −0.455]** | 否 | **显著为负**（符合验收点 2） |
| B0 vs Full | −5.455pp | [−8.636, −2.727] | 否 | 显著为负 |
| B1 vs Full | −3.636pp | [−7.273, +0.000] | 是 | 未见显著差异 |
| B2 vs Full | −4.546pp | [−8.182, −1.364] | 否 | 显著为负 |
| **B3 vs Full** | **+1.818pp** | **[+0.455, +3.636]** | 否 | **显著为正**（符合验收点 2） |
| P1 vs Full | 0.000pp | [0.000, 0.000] | 是 | 未见显著差异 |
| Abl-1 vs Full | +1.818pp | [+0.455, +3.636] | 否 | 显著为正 |
| Abl-2 vs Full | 0.000pp | [0.000, 0.000] | 是 | 未见显著差异 |

单系统 Hits@1 95% CI：B0 [0,0]、B1 [0.455,3.636]、B2 [0,2.273]、B3 [3.636,10.921]、P1/Full/Abl-2 [2.727,8.636]、Abl-1 [4.091,10.909]（%）。CI 跨 0 的三组均按规范写"未见显著差异"，未出现"接近/略优/略劣"。

---

## 7. 口径一致性、无手改、无缺行

| 项 | 预期 | 实测 |
|---|---|---|
| 行数与 qid 集合 | 8×220、无缺无重 | 8 个文件均 220 行、`qid` 集合与 processed test 完全一致、重复 0 |
| 字段 | 16 字段一致 | 8 个文件字段集合完全相同 |
| cap | 4,000 边 / 1,200 候选 | `fairness.same_cap` 一致；全部记录 `n_candidates ≤ 1200`（最大恰 1200）；A\* 扩展 max 3794 < 6000 |
| 同 test / 同快照 | true | `fairness.same_test/same_snapshot=true`，数据哈希一致 |
| 金标准 | 同一金标 | 官方 kg 金标与 processed `answer_qids` **220/220 相同**（官方 test 4,000 条中命中 220 条） |
| 失败分母 | 合计 220 | 8 系统失败分类合计均 220（含"候选上限丢弃"1 条与"答案池排除"5 条，未剔除） |
| 产物哈希自校验 | 18/18 | `run_meta.outputs` 的 sha256 与字节数 **18/18** 与磁盘一致；数据/配置/模型锚点亦一致 |
| 只读重建一致性 | 派生文件可复现 | 副本内重跑 `run_node9_rebuild.py`：bootstrap / efficiency / main_table / summary **逐字节相同**；metrics 仅 `rebuild.at` 时间戳不同 |
| 数值未被改动 | 与首次评价相同 | 聚合指标与 8 组 bootstrap 与 `4b79fb9` 提交**逐位相同** |
| 结构自洽 | — | 非 B0 的 `evidence_path` 末元素均等于 `pred_qid`；`answer_text` 均含 `pred_qid`；`pred_label` 与 labels 一致；B0 路径为空、分数为 null |

结论：**无手改证据充分、无缺行**。预测文件本身未入库（`.gitignore` 忽略 `results/*.jsonl`），见 O4。

---

## 8. Abl-1 与 B3 的 9/220 差异与措辞纪律

- 差异 **9/220**，qid：`04543bc3, 14ee3ef7, 24aca597, 451704fa, 6a65e36f, 78a31f7a, 87781622, afc0cfc2, b68627e9`，与 `metrics.abl1_vs_b3.pred_diff_qids` 完全一致。
- **差异落在命中集合内 0 条**（均为非命中互换）；Abl-1 与 B3 命中集合相同（各 16 条），故 Hits@1/EM/F1 相同。
- 说明已如实写入 `node9_main_table.md`（§Abl-1 与 B3 的预测差异）、`node9_summary.md`（§Abl-1 口径与差异）、`node9_metrics.json`（`notes`、`abl1_vs_b3.note`），并明确"+1.8pp 是排序与特征的组合效应，不可单独归因路径特征"。
- 措辞扫描：`results/node9_*.md` 与 `node9_metrics.json` 中**未出现"提升"**；"优于/拒答有效"**仅出现在否定式声明**（`node9_summary.md:33`）；摘要同时写明 `operating_point_feasible=False`、拒答 0%。主表"B3 vs Full 显著为正"是 CI 事实（Full 低于 B3），不构成对方法优越性的宣称，且为验收点 2 明确要求。

---

## 9. 单测与前端冒烟

| 套件 | 命令 | 结果 |
|---|---|---|
| 单元测试 | `.venv/bin/python -m pytest tests -q` | **82 passed**（node5 14 / node7 17 / node8_api 15 / node8 20 / node9 16），13.3s |
| 前端冒烟 | `.venv/bin/python -m unittest tests.node8_frontend_smoke` | **3/3 OK**（真实启动 FastAPI + Streamlit AppTest：完整请求渲染、低置信拒答、模式切换），9.1s |

> `node8_frontend_smoke.py` 不匹配 pytest 收集规则，故 82 项不含该 3 项，二者分开统计。

---

## 10. 未关闭项

| 编号 | 级别 | 内容 | 影响 | 建议 |
|---|---|---|---|---|
| O1 | 建议 | 台账为事后 backfill；S1 的锁与台账在 test 评价之后才加入，运行期无法自证互斥 | 不阻断：唯一 run_id、predictions mtime、`test_reevaluated=false`、与 `4b79fb9` 逐位相同的指标/CI 共同支持"只评价一次"；且现已被台账守卫拒绝二次评价 | 后续节点首跑即在锁内写台账，保留 lock→run→ledger 时序证据 |
| O2 | 建议 | `run_meta.git_commit=b91c360`、`code_fingerprint=5022ac9d` 描述的是**评价代码**；metrics/主表/摘要由 `8b8ff9d` 的 `run_node9_rebuild.py` 重生成，当前工作树代码指纹为 `d40f71a5` | 不阻断（rebuild 块已记录来源；数值经重放一致）；外部追溯需多读一层 | run_meta 增 `rebuild_git_commit` / `rebuild_code_fingerprint` |
| O3 | 建议 | `run_meta.checks.official_consistent` 只判断逐条结果非空；严格 1e-9 对账会因官方 stdout 4 位小数返回 False（8 系统中 7 个） | 不阻断：本次按 5e-5 容差对账 8/8 一致 | 将该检查改为 5e-5 容差并在字段说明中写清 |
| O4 | 建议 | `results/*.jsonl` 被 `.gitignore` 忽略，8 个 test predictions 与 latency 未入库，仅存本地 + run_meta 哈希 | 不阻断：哈希与重建已证明当前磁盘产物可信；他人复算需重跑推理或依赖副本 | 以 `.jsonl.gz` 或哈希清单随提交留存 |

已关闭（无需行动）：审查 M1 要求的"Abl-1 为组合消融、9/220 差异如实说明"已在主表/摘要/metrics 三处落实，并经本次独立复算确认。

---

## 11. 复现步骤

```bash
# 只读副本（不改工作根）
mkdir -p <TMP>/n9v && cd <WORK>
tar --exclude='./.venv' --exclude='__pycache__' --exclude='.pytest_cache' -cf - . | tar -xf - -C <TMP>/n9v

# 1) 单测 + 前端冒烟
cd <TMP>/n9v
<WORK>/.venv/bin/python -m pytest tests -q
<WORK>/.venv/bin/python -m unittest tests.node8_frontend_smoke

# 2) 只读重建一致性（不评价 test）
<WORK>/.venv/bin/python src/pipeline/run_node9_rebuild.py

# 3) 二次评价守卫（应 exit=3）
OFFLINE=1 <WORK>/.venv/bin/python src/pipeline/run_node9.py --split test

# 4) 官方 8 系统指标 + bootstrap 复刻 + 68 项断言
<WORK>/.venv/bin/python <TMP>/verify_node9.py
```

---

## 附录 A：68 项检查明细

| # | 检查项 | 实际结果 | 判定 |
|---|---|---|---|
| 1 | `test_220_records` | 220 | 通过 |
| 2 | `snapshot_220` | 220 | 通过 |
| 3 | `qid_set_B0` | rows=220 | 通过 |
| 4 | `qid_set_B1` | rows=220 | 通过 |
| 5 | `qid_set_B2` | rows=220 | 通过 |
| 6 | `qid_set_B3` | rows=220 | 通过 |
| 7 | `qid_set_P1` | rows=220 | 通过 |
| 8 | `qid_set_Full` | rows=220 | 通过 |
| 9 | `qid_set_Abl-1` | rows=220 | 通过 |
| 10 | `qid_set_Abl-2` | rows=220 | 通过 |
| 11 | `B0_equals_first_gold_entity` | mismatch=0 empty_gold=0 | 通过 |
| 12 | `Abl2_equals_P1` | pred=True path=True score=True | 通过 |
| 13 | `Abl2_uncalibrated` | calibrated_conf 全为 null | 通过 |
| 14 | `Full_ranking_equals_P1` |  | 通过 |
| 15 | `Full_calibrated_conf_present` | n=220 | 通过 |
| 16 | `Full_tau_zero` | 0.0 | 通过 |
| 17 | `Full_model_sha_matches_metrics` | 14f4033e9f90 | 通过 |
| 18 | `Full_no_abstain` |  | 通过 |
| 19 | `operating_point_infeasible` | {"Full": false, "Abl-1": false} | 通过 |
| 20 | `Abl1_no_path_cost` | non_null=0 | 通过 |
| 21 | `Abl1_depth2` | [2] | 通过 |
| 22 | `Abl1_calibrated_conf_present` |  | 通过 |
| 23 | `Abl1_ranking_equals_B3_config` | ["cue_score_desc", "support_desc", "hop_asc", "qid_asc"] | 通过 |
| 24 | `Abl1_pool_candidates_equals_P1` |  | 通过 |
| 25 | `Abl1_B3_diff_9` | 9 | 通过 |
| 26 | `Abl1_B3_diff_qids_match_artifact` | ["04543bc3", "14ee3ef7", "24aca597", "451704fa", "6a65e36f", "78a31… | 通过 |
| 27 | `Abl1_B3_diff_non_hit` | diff_on_hit=0 | 通过 |
| 28 | `Abl1_B3_hit_sets_identical` | abl1=16 b3=16 | 通过 |
| 29 | `cap_max_candidates` | 1200 | 通过 |
| 30 | `fairness_cap` |  | 通过 |
| 31 | `fairness_same_test_snapshot` |  | 通过 |
| 32 | `fairness_config_same` |  | 通过 |
| 33 | `no_tuning_on_test` |  | 通过 |
| 34 | `ledger_single_entry` | [1] | 通过 |
| 35 | `ledger_run_id_matches` |  | 通过 |
| 36 | `metrics_test_run_count_1` |  | 通过 |
| 37 | `rebuild_no_reeval` |  | 通过 |
| 38 | `no_lock_leftover` |  | 通过 |
| 39 | `official_available` |  | 通过 |
| 40 | `official_stdout_vs_per_item_5e-5` | {"B0": 0.0, "B1": 1.8e-05, "B2": 9e-06, "B3": 2.7e-05, "P1": 4.5e-0… | 通过 |
| 41 | `official_hits1_B0` | 0.0 | 通过 |
| 42 | `official_matches_metrics_B0` | 0.0/0.0/0.0 vs 0.0/0.0/0.0 | 通过 |
| 43 | `official_hits1_B1` | 0.0182 | 通过 |
| 44 | `official_matches_metrics_B1` | 0.0182/0.0182/0.0182 vs 0.0182/0.0182/0.0182 | 通过 |
| 45 | `official_hits1_B2` | 0.0091 | 通过 |
| 46 | `official_matches_metrics_B2` | 0.0091/0.0091/0.0091 vs 0.0091/0.0091/0.0091 | 通过 |
| 47 | `official_hits1_B3` | 0.0727 | 通过 |
| 48 | `official_matches_metrics_B3` | 0.0727/0.0682/0.0712 vs 0.0727/0.0682/0.0712 | 通过 |
| 49 | `official_hits1_P1` | 0.0545 | 通过 |
| 50 | `official_matches_metrics_P1` | 0.0545/0.05/0.053 vs 0.0545/0.05/0.053 | 通过 |
| 51 | `official_hits1_Full` | 0.0545 | 通过 |
| 52 | `official_matches_metrics_Full` | 0.0545/0.05/0.053 vs 0.0545/0.05/0.053 | 通过 |
| 53 | `official_hits1_Abl-1` | 0.0727 | 通过 |
| 54 | `official_matches_metrics_Abl-1` | 0.0727/0.0682/0.0712 vs 0.0727/0.0682/0.0712 | 通过 |
| 55 | `official_hits1_Abl-2` | 0.0545 | 通过 |
| 56 | `official_matches_metrics_Abl-2` | 0.0545/0.05/0.053 vs 0.0545/0.05/0.053 | 通过 |
| 57 | `bootstrap_reproduced_exactly` | mismatches=[] n=0 | 通过 |
| 58 | `bootstrap_qid_order_sha` |  | 通过 |
| 59 | `bootstrap_1000_paired` |  | 通过 |
| 60 | `P1_vs_B3_negative_sig` | -0.018182 [-0.040909,-0.004545] -> pp [-4.09,-0.45] | 通过 |
| 61 | `B3_vs_Full_positive_sig` | 0.018182 [0.004545,0.036364] -> pp [0.45,3.64] | 通过 |
| 62 | `failure_sums_220` | {"B0": 220, "B1": 220, "B2": 220, "B3": 220, "P1": 220, "Full": 220… | 通过 |
| 63 | `gold_official_equals_processed` | mismatch=0 official_n=4000 | 通过 |
| 64 | `predictions_structurally_consistent` | {"B0": {"path_end": 0, "answer_text": 0, "label": 0}, "B1": {"path_… | 通过 |
| 65 | `abl1_no_astar_expansions` | {"abl1": 0.0, "p1": 1300.895, "full": 1300.895} | 通过 |
| 66 | `wording_no_claim_of_gain` | {} | 通过 |
| 67 | `summary_states_negative_result` |  | 通过 |
| 68 | `artifact_hash_selfcheck` | [] | 通过 |

---

## 附录 B：验收口径说明

- 本报告只对"当前磁盘产物 + 官方脚本复算 + 只读重建"负责；未在 test 上重跑推理（遵守 S11.2 一次性评价）。
- 百分比展示取 1 位小数（与 `node9_metrics.json` 的 4 位小数官方输出一致）；CI 以产物 6 位小数换算为 pp 后展示 3 位。
- 判定标准：任一检查项失败或存在阻断级问题即为"未通过"；本次无失败项、无阻断项，故结论为**通过**。
