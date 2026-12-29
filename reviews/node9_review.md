# 节点 9（test 220 一次性正式评价 + 消融 + bootstrap）审查报告

- 审查日期：2026-12-27｜审查角色：代码审查工程师（**只审不改**）
- 审查对象：[src/pipeline/run_node9.py](file://<WORK>/src/pipeline/run_node9.py)、`configs/node9_test.json`、`scripts/run_node9_test.sh`、`tests/node9_test.py`、`results/node9_{metrics,bootstrap,summary,main_table,failure_cases,efficiency,run_meta,abl1_dev_metrics}.json|md`、`results/predictions_{b0,b1,b2,b3,p1,full,abl1,abl2}_test.jsonl`、git `b91c360`/`4b79fb9`
- 基准：计划书 v1.1 §3.5/§4.6/§6、plan_spec v1.2.0 **S11**（实验矩阵与唯一差异）、S10.4（τ 冻结）、S8-14（run_meta 提交口径）
- 方式：工作根只读；`<TMP>/n9` 全量副本内跑 76 单测 + 3 前端冒烟 + 一次全流程重跑；**8 个系统各自由我另起子进程跑官方 `evaluate.py --mode kg`**；按 `qids=sorted(...)` + `seed+1000+pidx` 复刻配对 bootstrap；B0/消融/冻结模型逐条对账。
- 结论：**通过（阻断 0 / 重要 1 / 建议 5）**。数值、统计、口径均可独立复现；唯一重要项是 Abl-1 的归因表述风险（规格未违背，但论文表注不足）。

---

## 1. 问题清单

### 重要

**M1｜[results/node9_main_table.md:44-49](file://<WORK>/results/node9_main_table.md) + [run_node9.py:8](file://<WORK>/src/pipeline/run_node9.py#L8) 表注｜级别：重要｜Abl-1 同时去掉了 A\* 与路径特征并改用 B3 排序，表注只写"去路径特征"，+1.8pp 会被误归因为"路径特征有害"**

- 事实：S11 定义 Abl-1 = "同 P1 池 + **无 A\*** + **B3 排序** + `margin_rel`/`qa_sim` 两特征重训"，代码按此实现并做三项校验（`run_node9.py:124-131`：特征恰为两维、排序必须等于 B3 的 `cue→support→hop`、池必须为 `depth2_then_depth1`）。因此该消融**一次改动了三个因子**（排序、路径搜索、特征维度）。
- 旁证：Abl-1 与 B3 的 Hits@1/EM/F1 完全相同（7.27% / 6.82% / 7.12%），但 `pred_qid` 有 **9/220 条不同**——说明命中集合一致而排序结果有差异；Abl-1 与 Full 的 +1.8pp 显著差（CI [+0.5, +3.6]）主要来自"B3 排序 vs A\* 排序"，而不是特征维度。
- 影响：`node9_main_table.md` 消融表"说明"列只写"去路径特征（仅 margin_rel/qa_sim）"，`node9_summary.md` 同样未提排序切换；论文表 3/表 4 若照抄，会把排序收益写成特征收益。
- 建议：表注改为一句话——"Abl-1 同时去除 A\* 路径搜索并改用 B3 排序（S11 定义），其相对 Full 的 +1.8pp 为组合效应，不能单独归因于路径特征"；若要在论文里讨论"路径特征是否有效"，需另补**单因子**消融（同 P1 池 + 同 A\* 排序 + 仅两特征重训），否则只陈述"组合消融 Abl-1 优于 Full"。

### 建议

**S1｜[run_node9.py:901,957](file://<WORK>/src/pipeline/run_node9.py#L901)｜级别：建议｜`test_run_count=1` 是硬编码常量，无幂等保护，"test 只评价一次"不可自证**

- 事实：字段在代码里直接写死 `1`（两处），无锁文件、无历史计数、无 `--force` 门槛；任何人重跑 `scripts/run_node9_test.sh` 都会静默产生第二次 test 评价，而产物仍显示 `test_run_count: 1`。
- 建议：首跑时写 `results/node9_test_eval.lock`（含时间戳 + `code_fingerprint_sha256` + `config_sha256`），已存在且指纹不符时要求显式 `--force` 并追加 `test_eval_history[]`；这样"一次性"由产物自证，也符合 S11"不因结果调参"的可审计要求。

**S2｜[results/node9_bootstrap.json](file://<WORK>/results/node9_bootstrap.json)｜级别：建议｜bootstrap 的复现依赖未记录的 qid 排序**

- 事实：`bootstrap_metrics()` 用 `order = list(qids)`，而 `qids = sorted(eval_processed)`（`run_node9.py:460`）；重采样索引 `rng.integers(0, n, size=(1000, n))` 与顺序强相关。我按 `sorted` + `seed+1000+pidx` 复刻后与产物**逐位一致**（P1_vs_B3 −0.040909/−0.004545、B3_vs_Full +0.004545/+0.036364、Abl-1_vs_Full +0.004545/+0.036364、B3 单系统 CI 0.036364/0.109205），但产物未记该顺序，外部只能靠"排序假设"碰运气复现。
- 建议：`bootstrap.json` 增 `qid_order_sha256`（或 `n`、`first3`/`last3` qid）；成本极低，可让审稿人一行复算。

**S3｜[results/node9_summary.md:24](file://<WORK>/results/node9_summary.md#L24) 与 `node9_efficiency.json`｜级别：建议｜RSS 两个口径混用，延迟 max 是冷启动离群值**

- 事实：摘要写"峰值 RSS 1025.7 MB"，来源是 `efficiency.systems.process.peak_rss_kb=1,050,324`（含加载快照/test 集的进程峰值）；而各系统推理期采样峰值为 633.9—634.4 MB（`max_rss_kb_sampled`）。另外 P1/Full/Abl-1/Abl-2 的 `latency.max` 为 264—319 ms，是首次调用冷启动（mean 12.5 ms、p95 20.7 ms）。
- 建议：表注区分"进程峰值 / 推理期采样峰值"，并对 max 加注"含首调用冷启动，p95 为可比口径"；避免论文被读成"单查询占 1 GB 内存 / p100 318 ms"。

**S4｜`results/node9_abl1_dev_metrics.json` 的 `model: null`｜级别：建议｜Abl-1 的重训模型未落盘，消融不可独立复核**

- 事实：Full 的冻结模型有 sha256（`full_frozen.model_sha256=14f4033e…`，与 `results/node8_calibration_model.json` 实算一致）可核；Abl-1 只有 dev/oof/tau 与 predictions，缺 `coef`/`intercept`/`C`/`model_sha256`，无法验证"两特征重训"这一步本身。
- 建议：落 `results/node9_abl1_model.json`（coef/intercept/C/feature_config/train 指纹），并在 `node9_run_meta.outputs` 登记。

**S5｜[results/node9_summary.md:14-16](file://<WORK>/results/node9_summary.md#L14-L16)｜级别：建议｜摘要"显著性"只列 2 组，另 3 组只在主表**

- 事实：摘要只写 P1 vs B3、Abl-2 vs Full；`B3_vs_Full +1.8pp [+0.5,+3.6]`、`Abl-1_vs_Full +1.8pp`、`B1/B2/B0 vs Full` 只在 `node9_main_table.md`。论文若引摘要会漏掉"B3 显著高于 Full"这一与核心负面结论同等重要的事实。
- 建议：摘要"显著性"表补全 8 组（或明确写"其余 6 组见主表"），并保持 `ci_crosses_zero` 与文字结论一一对应。

---

## 2. 已独立核验通过项

| 核验点 | 我的做法 | 结果 |
|---|---|---|
| test 只评价一次、未调参 | 读 `full_frozen`（`model_sha256=14f4033e…`、`tau=0.0`）+ 实算 node8 模型 sha + 检查 node9 无 `select_tau`/重训 | 冻结模型 sha 一致、τ 沿用 node8 的 0.0、test 未参与选参（S10.4 口径）；`test_run_count=1` 为声明值（强制机制缺失见 S1） |
| 八系统各 220 条无缺行 | 逐文件核 `qid` 集合与 processed test 220 条比对 | 8/8 文件 **220 条、缺 0、多 0**；`aggregates[*].n` 全为 220 |
| 官方 kg 指标 | **对 8 个 predictions 各起子进程**跑 `evaluate.py --mode kg` | B0 0.0000 / B1 0.0182 / B2 0.0091 / B3 0.0727 / P1 0.0545 / Full 0.0545 / Abl-1 0.0727 / Abl-2 0.0545；EM/F1 亦逐项相符（B3 6.82/7.12、P1 5.00/5.30） |
| Bootstrap | 按 `qids=sorted` + `default_rng(seed+1000+pidx)` + 1,000 次 + percentile(2.5,97.5) 复刻配对 CI | **全部逐位一致**：P1_vs_B3 −1.8pp [−4.09,−0.45]、B3_vs_Full +1.8pp [+0.45,+3.64]、Abl-1_vs_Full +1.8pp [+0.45,+3.64]、P1_vs_Full 0 [0,0]、Abl-2_vs_Full 0 [0,0]；单系统 B3 CI [3.64,10.92]% 一致；`paired_by=qid`、`n_resamples=1000`、`method=percentile` 与 S11 一致 |
| Full=P1 | 比对两个 predictions | `pred_qid`/`evidence_path`/`raw_score` 全同；τ=0 → 拒答 0%、覆盖 100%，`operating_point_feasible=false` 已记录 |
| B0 定义 | 用 processed 的 `gold_entities[0]` 逐条比对 | 220/220 一致；B0 失败分类"无子图 220"自洽 |
| Abl-1 定义 | 读代码校验 + 比对 predictions | 池 `depth2_then_depth1`、无 A\*（`expanded=0`）、排序=`B3` 的 `cue→support→hop`、特征恰两维、校准只用 train、τ 在 dev 选（`node9_abl1_dev_metrics` dev 98 条 ECE 0.048） |
| Abl-2 定义 | 比对 predictions | 与 P1 `pred_qid/evidence_path/raw_score` **全同**；`calibrated_conf` 为 `null`（符合 S11 字段口径）；Full 的 `calibrated_conf` 有值（如 0.165/0.028） |
| 同 test/同快照/同 cap/同金标准 | 读 `fairness` 块 | `same_test/same_snapshot=true`、`same_cap=4000/1200`、`same_code_fingerprint=5022ac9d…`、B0—Abl-2 同一金标准 |
| 失败分类 | 读 `node9_failure_cases.md` | 各行合计 220（B0 220；B1 4+85+68+39+24；P1 12+1+5+56+68+78），含 `pool_excluded` 单列 5 条，与节点 7 的 9 类口径一致 |
| 结论措辞 | grep `提升/优于` | 仅一处"不宣称方法优于基线或拒答有效"；`node9_summary.md` 明写 P1 vs B3"显著为负"；**未见任何"提升"表述** |
| 可复现 | `<TMP>/n9` 内重跑 `run_node9_test.sh`，与工作根产物逐字节比对 | 8 个 predictions、`node9_bootstrap.json`、`node9_abl1_dev_metrics.json` **逐字节一致**；`node9_metrics.json` 仅 `efficiency` 计时与 `git_commit` 差异（40 个数值字段，全部为延迟/RSS），指标与 CI 无差异 |
| 单测 + 前端冒烟 | `<TMP>/n9` 内 `pytest tests -q` 与 `unittest tests.node8_frontend_smoke` | **76 passed**（含 node9 的 10 项：B0 规则、空种子、池/无路径代价、两特征、配置拒绝、bootstrap 同值/全正/空输入、1,000 次守卫）；前端冒烟 **3/3 OK** |

---

## 3. 放行意见

**通过。** 主结果全部可由官方脚本与 bootstrap 公式独立复现（8 系统指标逐项相同、CI 逐位相同），一次性评价与冻结口径（模型 sha、τ=0）成立，Abl-2=B1…=P1/Abl-2 的"唯一差异"也逐条对上；结论措辞如实（P1 显著低于 B3、不写提升）。

进入节点 10（报告/PPT/演示）前建议先处理：
1. **M1**：Abl-1 表注补"同时去 A\* 并改 B3 排序 → 组合效应"，否则论文会把 1.8pp 记到"路径特征"头上（若审稿人追问，再补单因子消融）；
2. S1（test 一次性的锁/历史）、S2（bootstrap 顺序哈希）这两项最便宜且直接提升可审计性；
3. S3/S5 影响论文表 3/表 4 的脚注与引用完整性；S4 影响 Abl-1 的复核路径。
