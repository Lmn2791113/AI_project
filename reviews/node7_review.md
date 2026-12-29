# 节点 7（B1/B2/B3/P1 基线与 A\*）静态审查报告

- 审查日期：2026-12-27
- 审查对象：`src/pipeline/{astar.py,ranking.py,subgraph.py,run_node7.py,evaluate.py}`、`configs/node7_systems.json`、`scripts/run_node7_dev.sh`、`tests/node7_test.py`、`results/node7_*`、`results/predictions_{b1,b2,b3,p1}_dev.jsonl`、`docs/gates.md`、`docs/plan_spec.md`（v1.1.7 S10）
- 基准：计划书 v1.1 §4.3/§6.1、plan_spec v1.1.7 的 S10.1/S10.2、`data/snapshot/manifest.json`
- 方式：**只审不改**。工作根只读；复跑、删字段复跑、逐条重算均在 `<TMP>/n7` 副本完成；官方指标由我另起子进程调用 `data/raw/mintaka/evaluate.py`，不经开发包装。
- 结论：**需修复（阻断 0 / 重要 2 / 建议 7）**。工程链路、指标、可复现性均通过；两项重要问题集中在"P1 答案池语义与规格不一致"和"负面结果归因被失败分类掩盖"，须在节点 8 论文表定稿前关闭。

---

## 1. 问题清单（按级别排序）

### 重要

**M1｜[src/pipeline/ranking.py:172-184](file://<WORK>/src/pipeline/ranking.py#L172-L184)｜级别：重要｜"depth=2 目标"被实现为"最优路径长度==2"，比 S10.2 的"只接受 depth=2 的答案候选节点"更窄，导致 6 条本属 depth=2 的金标被排除**

- 事实：`select_answer_pool()` 用 `c.path_cost is not None and c.hop == 2` 建池，而 `hop = len(A* 最优路径)`。若某候选既有 1 跳路径（更便宜）又有 2 跳路径，它满足"depth=2 目标"却不是"最优路径 2 跳"，因此被排除。
- 复算证据（98 条中"金标在 cap 后候选集、但不在 P1 池"共 **10 条**）：
  - **6 条金标确有 2 跳路径**（`gold_reachable_hop2` 非空）：`02edf56a`、`1dcacf3d`、`1dd67401`、`5308a78a`、`795c7599`、`c0d02e79` → 属实现口径收窄，不是数据限制；
  - **4 条确实只有 1 跳**（`gold_reachable_hop2` 为空）：`165527c2`、`2652ec2b`、`9afa8edd`、`9ed43646` → 按 S10.2 排除正确。
  - 因此"10 条仅 1 跳"的表述只在 4 条上成立，另 6 条是池语义造成的。
- 影响量化：我按"存在 2 跳路径即入池、用该 2 跳路径的线索分与代价排序"的口径在 `<TMP>/n7` 重算，P1 由 **7/98（7.14%）升为 8/98（8.16%）**，翻转记录恰为 `795c7599`（B3 命中、P1 未命中）；仍低于 B3 的 9/98（9.18%），负面结果方向不变。
- 建议（二选一，均需升版）：
  1. 改实现：池改为"存在 2 跳路径的候选"，排序时的线索分/代价取该 2 跳路径（`cand.paths` 里筛 `len==2`，代价用 `Σedge_cost`），并在 S10.2 写明"depth=2 目标 = 存在 2 跳路径，而非最优路径为 2 跳"；
  2. 保实现：把 S10.2 目标行改写成"只接受 **A\* 最优路径长度** 为 2 的候选"，并在归因中把上述 6 条单列为"池语义排除"，不再并入"仅 1 跳"。

**M2｜[src/pipeline/evaluate.py:84-110](file://<WORK>/src/pipeline/evaluate.py#L84-L110) + [src/pipeline/run_node7.py:325-334](file://<WORK>/src/pipeline/run_node7.py#L325-L334)｜级别：重要｜失败分类没有"答案池排除"维度，10 条结构不可达被记成"排序错"；S10.2 要求的负面结果三项归因未固化**

- 事实：`classify_failure()` 只有"命中/无子图/cap 丢弃/截断/超 2 跳/在节点不在路径/排序错/其他"8 类，没有 P1 答案池维度。上述 10 条 `gold_in_candidates=True`、`gold_in_answer_pool=False`、`gold_rank=null`，最终落到 `ranking_error`（35 条里 **10 条**如此），使其字面含义失真：这 10 条根本没进入被排序的池。
- 与规格的偏差：S10.2「负面结果处置」要求至少核对①2 跳目标稀缺（含 `target_depth_used` 占比）②回退比例③线索分区分度，并"论文表 3/表 4 与 `failure_cases` 必须引用该归因结论"。当前产物里：①`answer_pool_coverage` 32/98 ✓ 有、`pool_mode` 分布未聚合；②回退 0 次只能从 per_item 逐条数；③`cue_fallback_records=44` ✓ 有、但无"有/无线索两组命中率"；且**没有节点 7 的 failure 文档**（`results/failure_cases.md` 仍是节点 5 的 20 条冒烟）。
- 建议：①`evaluate.py` 增 `FAIL_POOL_EXCLUDED = "pool_excluded"`（标签"答案池排除（depth=2 口径）"），归因顺序插在"在节点不在路径"之后、"排序错"之前，`classify_failure` 增 `gold_in_answer_pool` 参数；②`metric` 块增 `pool_mode_counts{depth2, depth1_fallback}`、`cue_split{cue_hit_hit_rate, no_cue_hit_rate}`；③新建 `results/node7_failure_analysis.md`（结构照节点 5 的 failure_cases），把 M1 的 6/4 拆分、`795c7599`/`cf1988b9` 两条例外、44 条无线索记录写进去，供表 3/表 4 直接引用。

### 建议

**S1｜[src/pipeline/astar.py:14-17](file://<WORK>/src/pipeline/astar.py#L14-L17) 与 `results/node7_dev_metrics.json` 的 `notes`｜级别：建议｜h 的可采纳性说明写反**

- 事实：代码与 notes 都写"`h=(max_hops-depth)` 在目标态（depth=1/2）与种子态都可能高估真实剩余代价"。实际 `c ≥ 1.0`，故到 depth=2 目标至少还需 `(2-depth)` 条边，`h=(2-depth)·1.0` 恰是**下界**（depth=0 时 h=2 ≤ 真实最小 2；depth=2 时 h=0）。只有"depth=1 目标"才不可采纳，这正是 S10.2 限定"目标为 depth=2"的原因。
- 建议：改为"对 depth=2 目标可采纳（下界）；对 depth=1 回退目标不可采纳，故仅在 depth=2 口径下声称该扩展顺序最优"，与 S10.2 措辞对齐，避免论文里被质疑启发式定义。

**S2｜[results/node7_p1_astar_trace.jsonl](file://<WORK>/results/node7_p1_astar_trace.jsonl)（`expansions_sample`）｜级别：建议｜trace 只采样 40 条扩展，S10.2 要求"每个扩展节点的 g/h/f、path、path_cost、耗时"**

- 事实：98 行 trace 中每行 `expansions_sample` 为"前 40 条 + 最多 10 条目标扩展"（`expansions_sample_note` 已声明），而 `expanded_count` 均值 1,295、最大 3,638。采样后的 trace 无法逐节点复核"A\* 是否在首个目标就停"以外的搜索过程。
- 建议：默认采样保留（控制体积），增 `--full-trace` 开关或对"命中/异常/`top1_is_first_goal=true`"的记录写全量；论文附录引用时标注采样口径。

**S3｜[src/pipeline/ranking.py:172](file://<WORK>/src/pipeline/ranking.py#L172) 与 S10.2 字段名不一致｜级别：建议｜规格要求逐记录 `target_depth_used ∈ {2,1}`，实现输出 `answer_pool`（`"depth2"`/`"depth1_fallback"`）**

- 事实：98 条 `answer_pool` 全为 `depth2`（回退 0 次），语义等价但字段名与 S10.2 表格不同；下游按规格取 `target_depth_used` 会取空。
- 建议：per_item 同时输出 `target_depth_used`（2/1），或把 S10.2 字段名改为 `answer_pool ∈ {depth2, depth1_fallback}` 并登记。

**S4｜[results/predictions_p1_dev.jsonl](file://<WORK>/results/predictions_p1_dev.jsonl) 等四个预测文件｜级别：建议｜`latency_ms` 仍内嵌，`gates.md` R2 的"延迟单列"未完成**

- 事实：两次运行中 `latency_ms` 分别有 94/98/98/98 条不同，其余字段 0 差异；`results/node7_timing.json` 已另存耗时，预测文件仍复制了一份。
- 建议：从 predictions 移除 `latency_ms`（保留在 timing.json），使四个预测文件可直接 `sha256sum` 稳定复现；至少需在 README 注明"逐字节一致须忽略 latency 列"。

**S5｜[configs/node7_systems.json](file://<WORK>/configs/node7_systems.json) `astar.max_expansions=6000`｜级别：建议｜上限只在 dev 验证（max 3,638、`hit_cap` 0），test 220 条未验证**

- 事实：`checks.max_expansions_not_hit=pass` 只覆盖 dev；test 子图更大（快照 220 条含更多枢纽），若命中上限会导致池不完整、指标偏低且无告警。
- 建议：全量跑时断言 `hit_cap` 全为 false 并写入 `run_meta.counts`，命中即 fail-loud。

**S6｜`results/node7_dev_metrics.json` 的 `systems.P1`｜级别：建议｜`pool_mode` 分布未聚合，"回退比例 0"与"M1 的 6/4 拆分"只能从 per_item 人工数**

- 建议：补 `answer_pool_stats{pool_mode_counts, pool_excluded_n, pool_excluded_with_2hop_n}` 三项，使 S10.2 的归因① ② 可直接引用（与 M2 一并做即可）。

**S7｜工作根 `tests/__pycache__/`｜级别：建议｜编译缓存进工作区**

- 事实：`tests/__pycache__/node7_test.cpython-313.pyc` 已存在；节点 8 要 `git init`，需在 `.gitignore` 前处理。我在收集单测时也触发了该缓存刷新（未改任何源码/数据）。
- 建议：`.gitignore` 加 `__pycache__/`、`*.pyc`，或跑测时 `PYTHONDONTWRITEBYTECODE=1`。

---

## 2. 已独立核验通过项（不采信自述）

| 核验点 | 我的做法 | 结果 |
|---|---|---|
| 官方 kg 指标 | 对四个 predictions 各起子进程跑 `evaluate.py --mode kg`（98 条 raw dev） | B1 `0.0000`、B2 `0.0000`、B3 `0.0918`、P1 `0.0714`，rc=0，与产物完全一致 |
| 双向对账 | 查 `metric.official_vs_self_agreement` | 四系统均 true、`mismatches=[]` |
| P1 链路 | 用 per-question `active cues` 独立重建子图 + A\* + depth2 池 + 四键排序 | 复现 **7/98**，与 per_item 逐条一致（含两条例外的 pred_qid） |
| h=0 与 Dijkstra | 98 条逐条、每条全部可达节点比对 `astar(best_cost)` vs `dijkstra_best_costs` | **失配 0**；`hit_cap=0` |
| 启发式与代价 | trace 采样逐条校验 + 用边成本统计 | `f=g+h` 100%、`h=(2-depth)` 100%；成本 1.0 边 11,158 / 2.0 边 145,703 → `c≥1.0` 成立 |
| 冻结常数 | 读 `run_node7.py:140-148` 校验逻辑 | `w_len/w_rel` 非 1.0、`max_expansions` 非正、`h_mode` 未知均直接抛错（改配置即报错） |
| 目标规则 | `per_item.answer_pool` / `top1_is_first_goal` | 98/98 `depth2`、回退 0 次；`top1_is_first_goal=0/98` → **未在首个目标停止**，全部目标收集后统一排序 |
| 排序键 | `configs/node7_systems.json` + `ranking.rank` | P1 `cue_score_desc→path_cost_asc→hop_desc→qid_asc`，与 S10.2 一致；池内 hop 恒 2，2 跳先验无害 |
| 同图同预算 | `variant_diff` + `candidate_stats` | 四系统 cap 均 4,000/1,200；B2/B3/P1 的 mean_edges 1,600.622、mean_candidates 968.857、封顶记录 2/41 完全相同；B2/B3 候选集一致；`gold_dropped_by_cap` 四系统均 0 |
| 答案隔离 | 删 processed 的 `answer_qids/answer_labels` 后整链重跑 | 四系统 predictions 除 `latency_ms` 外 **0 差异**，exit 0；单测 `test_task_input_has_no_answer_fields` 亦覆盖 |
| 无 test 使用 | 配置与 run_meta | 仅 dev 98 条；`test_set_used=false`；`data_version` 只引哈希，不读 test 内容 |
| 可复现 | 副本连跑两次 | metrics 去 timing 后深度相等；predictions 除 latency 全等；`run_id=n7-20261227-b1b2b3p1-c724bf96345f` 稳定 |
| 单测 | `pytest tests -q`（副本） | **30 passed**（node7 16 + node5 14），含 S10.2 三个最小单测（最短路最优、h=0=Dijkstra、深度规则）与 gates R1 要求的"1 跳/2 跳并存"用例 |
| B1/B2=0% 定性 | `notes` + S10.1(v1.1.7) + 覆盖率 | 已写明"无线索支持度基线、0% 属口径后果"，并给出结构上限 B1 10/98、B2 42/98 → 定性成立，非实现缺陷 |
| 负面结果归因（数值部分） | 逐条重算 | 池上限 32/98（B3 42/98）；两条例外：`795c7599` 金标被池排除（种子 `Q45875` 有 `P50` 直连边 → A\* 最优路径 1 跳、耗 1.0），`cf1988b9` 金标在池但 cue_score 2.0 < top1 的 3.0（金标路径只有一条线索边、耗 3.0）→ 两条例外均可复算 |

---

## 3. 放行意见

- **未通过（需修复）**：M1、M2 未关闭。两项都直接影响 RQ1（A\* 是否优于候选子图）的表述口径：M1 决定 P1 的分子（7 或 8），M2 决定"P1<B3"的成因数（"池语义排除 6 + 仅 1 跳 4"而不是"10 条仅 1 跳"）。
- 工程侧可沿用：指标由官方脚本产出并对账一致、四系统同预算可比、答案隔离与确定性均经外部复现、30 项单测覆盖规格三个最小集与 gates R1。
- 关闭标准：
  - M1：S10.2 目标行与 `select_answer_pool` 二者一致（升版），并给出对应口径下的 P1 数值（7.14% 或 8.16%）与 6/4 拆分；
  - M2：`pool_excluded` 类别落地 + `pool_mode_counts`/`cue_split` 进 metric + `results/node7_failure_analysis.md` 引用三项归因；
  - S1—S7：修改或由技术负责人书面登记"不修改 + 理由"。
- 复查方式：`bash scripts/run_node7_dev.sh` 在副本重跑，比对本报告第 2 节数值与官方 stdout（工作根只读）。

---

## 4. 复查（2026-12-27，M1/M2 与 S1—S7 修复后，run_id `n7-20261227-b1b2b3p1-083c7faae359`）

- 方式：工作根只读；`<TMP>/n7b` 全量副本内跑 31 单测、连跑两次、删答案复跑；P1 全链路由我用 `from_search_pool` 逐题重建；官方指标另起子进程调用 `evaluate.py`。
- 结论：**通过**。M1、M2、S1—S7 全部关闭；遗留 2 项建议（R1 规格未升版、R2 trace 体积），不阻塞节点 8。

### 4.1 定点核验

| 项 | 我的独立核验 | 自述 | 判定 |
|---|---|---|---|
| M1 池定义 | [ranking.py:143-191](file://<WORK>/src/pipeline/ranking.py#L143-L191) `from_search_pool`：`any(len(path)==2)` 即入池，取 `result.state_best[(qid,2)]`（A\* 最小代价 2 跳路径）；无 2 跳候选才回退 depth=1 | 同 | **关闭** |
| M1 6 条重新入池 | 我逐条复算金标名次：`795c7599` **1**、`5308a78a` 23、`1dcacf3d` 75、`c0d02e79` 83、`02edf56a` 788、`1dd67401` 1041（均非 null → 在池内） | 同 | **关闭** |
| M1 指标 | 独立重建 A\*+池+排序：P1 **8/98 = 0.0816**、池覆盖 **38**；新增命中恰为 `795c7599`，旧 7 条命中全部保留 | 8/98、38 | **关闭** |
| M1 4 条排除 | 名次均为 null，且 `pool_excluded` 恰为 `165527c2`、`2652ec2b`、`9afa8edd`、`9ed43646` | 4 条 | 与"仅 1 跳"一致 |
| 官方指标 | 对四个 predictions 各起子进程跑官方 `evaluate.py --mode kg` | B1 0.0000、B2 0.0000、B3 0.0918、**P1 0.0816** | 一致 |
| M2 分类互斥 | [evaluate.py:84-113](file://<WORK>/src/pipeline/evaluate.py#L84-L113)：命中 > 无子图 > cap 丢弃 > **池排除** > 截断 > 超 2 跳 > 在节点不在路径 > 排序错；P1 失败分布 `8+4+29+27+30=98` | 30/4 | **关闭** |
| M2 无池排除混入 | `ranking_error` 30 条全部 `gold_in_pool=true`（池外 4 条已单列） | 同 | **关闭** |
| M2 三项归因 | `results/node7_failure_cases.md` §4：①2 跳稀缺（仅 1 跳 4 条、不在候选 56=29+27、可争取分母 38、命中 8）②回退 0（`pool_mode_counts depth2=98`）③线索分区分度——我复算 P1 **严格高 14 / 同分>0 33 / 同为 0 51**，与其表逐格一致 | 同 | **关闭** |
| S1 h 说明 | [astar.py:14-19](file://<WORK>/src/pipeline/astar.py#L14-L19) 已明确"对 depth=2 目标是下界、对 depth=1 目标会高估" | 已改 | **关闭** |
| S2 逐节点 trace | `node7_p1_astar_trace.jsonl` 共 **126,947 行** = Σ`expanded_count`，98 条逐条相等；`seq` 连续；`f=g+h` 与 `h=(2-depth)` 全成立 | 126,947 行 | **关闭** |
| S3 字段名 | per_item 与 predictions 均含 `target_depth_used`（98/98 = 2），另有 `pool_size`/`gold_in_pool`/`pool_excluded` | 同 | **关闭** |
| S4 latency 单列 | predictions 16 字段已无 `latency_ms`；`node7_latency.jsonl` **392 行**（98×4）+ `node7_timing.json`（1.4KB） | 同 | **关闭** |
| S5 上限 | 我复算 98 条 `hit_cap=0`；`checks.max_expansions_not_hit=pass` | 同 | 关闭（test 仍待全量断言，见 R2） |
| S6 池聚合 | `metric` 含 `answer_pool_coverage 38/98`、`pool_excluded 4`、`pool_mode_counts`、平均池规模 889.827 | 同 | **关闭** |
| S7 缓存 | 本次副本内 `src/**/__pycache__`、`tests/__pycache__` 已不随产物提交；建议 `.gitignore` 保留 | 同 | 关闭 |
| 可复现 | 副本连跑两次：`node7_dev_metrics.json`、4 个 predictions、全量 trace **逐字节一致**；仅 `node7_timing.json`、`node7_latency.jsonl` 变（设计使然） | 逐字节一致 | **关闭**（gates R2 达成） |
| 单测 | `pytest tests -q` → **31 passed** | 31 | 一致 |
| B1/B2/B3 不变 | 与上一版 predictions 逐条比对 `pred_qid`/`evidence_path`：**0 差异**；官方 Hits@1 0/0/0.0918 不变 | 不变 | 一致 |
| h=0 对账 | 新 `astar`（含 `state_best`）98 条逐节点比对 Dijkstra：**失配 0** | pass | 一致 |
| 答案隔离 | 删 processed 答案字段后重跑，四系统 predictions **逐字节一致**、exit 0 | pass | 一致 |

### 4.2 遗留（建议级）

**R1｜[docs/plan_spec.md:3](file://<WORK>/docs/plan_spec.md#L3)（仍为 v1.1.7）｜级别：建议｜产物字段已变但规格未升版，与 S10.1 输出字段表和页脚"字段变更先改本文件"冲突**

- 事实：`predictions_*` 已移除 `latency_ms`、新增 `target_depth_used`；per_item 的 `gold_in_answer_pool` 改名 `gold_in_pool` 并新增 `pool_size`/`pool_excluded`；失败分类由 8 类扩为 9 类（`pool_excluded`）；新增 `node7_latency.jsonl`、`node7_p1_astar_runs.jsonl`、全量 trace 三个产物。S10.1 仍写"输出字段统一：…/latency_ms"，页脚仍要求"字段名变更必须先改本文件并升版"。
- 建议：升 v1.1.8，在 S10.1 把输出字段改为"predictions 不含 latency（另存 `node7_latency.jsonl`）"，在 S10.2 增 `pool_excluded` 归类与 `from_search_pool` 的入池定义（"存在 2 跳路径"），并在 S8 登记 `gold_in_pool` 改名；否则节点 8 的表 3/表 4 若照抄 S10.1 字段表会与产物不符。

**R2｜[results/node7_p1_astar_trace.jsonl](file://<WORK>/results/node7_p1_astar_trace.jsonl)（26.1 MB / 126,947 行）｜级别：建议｜全量 trace 体积随样本线性增长，打包与仓库策略需提前定**

- 事实：dev 98 条即 26.1 MB；test 220 条按同口径约 2.9 倍（≈75 MB），节点 8 若对五个系统跑全量、并把 `results/` 纳入 git，仓库会迅速膨胀；节点 3 已有"不进 Git 的体积策略"先例。
- 建议：全量 trace 默认 gzip（`node7_p1_astar_trace.jsonl.gz`）或按 `--full-trace` 开关生成、默认只留 `node7_p1_astar_runs.jsonl`；在 `.gitignore`/README 写明大文件处置，并在 test 全量跑时断言 `hit_cap=0`（S5 的延续）。

### 4.3 复查结论

**通过 —— 可进入节点 8。**

- M1 已按"存在 2 跳路径即入池"重写并与 S10.2 字面一致；我独立重建的 P1 数值（8/98 = 0.0816、池覆盖 38、6 条入池、4 条真·仅 1 跳、`795c7599` 名次 1）与产物逐条相等，且旧 7 条命中未丢，B1/B2/B3 完全不变，说明改动是"定点放宽"而非整体漂移。
- M2 已把"答案池排除"从"排序错"里剥离（9 类互斥、命中>池排除>截断的优先序正确），并把 S10.2 要求的三项归因（2 跳稀缺 / 回退 0 / 线索分区分度 14-33-51）落进 `node7_failure_cases.md`，论文表 3/表 4 可直接引用。
- 工程侧：全量 trace 与 `expanded_count` 逐条对齐、h 说明修正为 depth=2 下界、latency 单列、predictions/metrics/trace 两跑逐字节一致、31 单测通过、h=0 与 Dijkstra 失配 0、答案隔离经删字段复跑验证。
- 遗留 R1（规格未升版）与 R2（trace 体积）均为文档/打包事项，建议在节点 8 生成测试集产物前处理，不构成放行阻碍。
