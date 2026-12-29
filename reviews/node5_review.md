# 节点 5 代码审查报告（端到端冒烟 + 首版指标）

- 审查日期：2026-12-27
- 审查角色：代码审查工程师（只审不改；工作根只读，复跑全部在 `<TMP>/n5` 副本）
- 基准：计划书 v1.1 §3.5（评价口径）、§3.6（输入不含金标）、§4.2/§4.5（候选子图与模板答案）、§5.3/§5.4（接口与验收）、附录 A（实验记录表）、附录 B（评价：官方 kg 模式 Hits@1/EM/F1 + bootstrap）；`plan_spec` v1.1.4；`data/snapshot/manifest.json`
- 审查对象：`src/pipeline/{run_node5,loader,subgraph,template_answer,evaluate}.py`、`configs/node5_smoke.json`、`scripts/run_node5_smoke.sh`、产物 `results/{first_metrics.json,failure_cases.md,run_meta.json}`
- 独立复核方式：重算 20 条冒烟的候选可达性/Hits@1/失败分类；在 `<TMP>/n5` 连跑两次比对产物；删去 `answer_qids/answer_labels` 后复跑比对预测摘要

---

## 1. 结论

**需修复**（冒烟目标已达成，可交付节点 5；3 项重要须在节点 6 全量实验前关闭）

- 阻断：0
- 重要：3
- 建议：10

自测数字全部复核通过：Hits@1 6/20=30%、候选覆盖 9/20=45%、失败 11/3/0、run_id `n5-131daec47a18fdac`、两次运行 `first_metrics.json` 与 `failure_cases.md` 逐字节一致、删答案字段后预测零变化。问题集中在**评价口径未接官方脚本（缺 EM/F1）**、**候选子图无节点/边上限（与 §4.2/§6.1 冲突）**、**失败归因把 4 条非截断样本错记为"截断所致"**。

---

## 2. 独立复核结果

| 复核项 | 我的复算 | 开发自测/产物 | 判定 |
| --- | --- | --- | --- |
| Hits@1（top1 ∈ 金标归一集合） | 6/20 = 30% | 6/20 | 一致 |
| 候选覆盖（金标 ∈ 1—2 跳候选） | 9/20 = 45% | 9/20 | 一致 |
| 失败分类 | hit 6 / answer_not_in_candidates 11 / ranking_error 3 / no_subgraph 0 | 同 | 一致 |
| 逐条一致性 | 20/20 条的 `gold_in_candidates`、`hit`、`candidates.n_total`、`failure_type` 与我独立重建的候选图完全一致（0 处不符） | — | 通过 |
| 候选数分布 | min 37 / 中位 1,072 / 最大 3,026（无上限） | — | 见 M2 |
| 两次运行 | `first_metrics.json`、`failure_cases.md` 逐字节一致；run_id 稳定 | 一致 | 通过 |
| 删答案字段复跑 | 预测块与候选块 **0 处变化**（hits 归零仅为无金标可比） | run_meta `answer_leak=pass` | 通过（外部复现） |
| 多答案样本 | 0/20（该口径未被实测覆盖） | — | 见 S9 |
| 关系线索命中 | 16/20（4 条无线索） | 未统计 | 见 S2 |
| 预测跳数分布 | 1 跳 14 / 2 跳 6；命中 6 条中 1 跳 2、2 跳 4 | 未统计 | 见 S1 |

---

## 3. 问题清单（按级别排序）

### 3.1 阻断（0 项）

无。20 条冒烟端到端跑通、指标可复现、金标隔离成立。

### 3.2 重要（3 项）

**M1｜`src/pipeline/evaluate.py:42-56`；`results/first_metrics.json:410-424`｜级别：重要｜主评价未接官方 `evaluate.py` 的 kg 模式，且缺 EM/F1**

- 问题：计划书 §3.5 明确"主评价调用官方 `evaluate/evaluate.py` 的 kg 模式，比较预测 QID 与金标准 QID，报告 Hits@1（主）、EM、F1"；附录 B 评价行同。当前 `evaluate.py` 为自实现（`hit_at_1` + `normalize_gold`），`first_metrics.json` 的 `metric` 只有 `Hits@1` 与 `candidate_coverage`，**没有 EM/F1**，也没有调用 `data/raw/mintaka/evaluate.py`。自实现的归一化（去空白+大写）与官方 kg 模式的判分细节（多答案集合匹配、空预测处理）未做等价性验证。
- 影响：30% 这个数字目前是**自定义口径**，不能直接与官方 kg 结果或后续 B0/B1/P1/Full 对照表并列；节点 6 起若仍用自实现，论文主表口径将与计划书不一致。
- 建议：节点 6 全量前把主评价切到官方 `evaluate.py` 的 kg 模式（子进程调用或按其逻辑对齐并附等价性单测），指标块补 `EM`、`F1`（多答案集合的精确匹配/部分匹配）；节点 5 的 30% 在 `notes` 里标注"自实现 Hits@1，仅作冒烟参考，非官方 kg 口径"。

**M2｜`src/pipeline/subgraph.py:51-99`；`configs/node5_smoke.json:15-22`｜级别：重要｜候选子图未设节点/边上限，与 §4.2 与 §6.1 公平性要求冲突**

- 问题：计划书 §4.2 候选子图检索要求"按关系/实体语义相关性筛选并**限制节点与边数**"，且"必须记录：节点/边上限、关系白名单、Recall、快照版本"；§6.1 公平原则要求各系统"相同查询预算与**答案候选上限**"。当前 `build_subgraph` 不做任何裁剪，`config.subgraph` 也没有 `max_nodes`/`max_edges`/关系白名单字段；实测单条候选数中位 1,072、最大 3,026，且排序对全量候选进行。
- 影响：(a) 与计划书要求的记录项不符；(b) 后续 B1/B2/P1/Full 对照若沿用不同候选规模，"同等预算"结论无法成立；(c) 候选规模越大，`relation_cue_path_match_v0` 越容易被无关 1 跳节点干扰（见 S1）。
- 建议：`config.subgraph` 增 `max_nodes`/`max_edges`（或按路径分数 + 跳数截断）并让代码读取；在 `first_metrics.dataset` 或 `metric` 块记录实际上限与命中率；论文表 2 写明候选上限。

**M3｜`results/failure_cases.md:14,19`｜级别：重要｜"答案不在候选集"的归因把 4 条非截断样本错记为"2 跳截断所致"，未按 §3.5 区分知识缺失/路径不可达**

- 问题：报告写"11 条的金标节点完全未出现在快照三元组中（**快照覆盖/2 跳截断所致**）"。我的逐条复核：11 条里 **4 条 `truncated_by=none`**（`16e3c6d4`、`19c7c396`、`463cd9b2`、`9fb558f2`），即行数与邻居数都未触上限、1—2 跳邻域已完整展开，金标仍不在三元组中；`463cd9b2` 全样本仅 51 条三元组、8 条 1 跳边。真正原因是**金标不在该 seed 的 1—2 跳 truthy（`wdt:`）邻域内**（可能 >2 跳、或 Mintaka 路径含非 truthy 语句），与"截断"是两类问题。§3.5 要求把"知识缺失/路径不可达"作为独立失败类型记录，当前分类只有 `answer_not_in_candidates` 一档。
- 影响：失败分析是要进论文的定性结论；把结构性不可达写成"截断"会低估快照口径问题（truthy-only 边 + 2 跳上限），也会掩盖节点 6 需要补的检索策略。
- 建议：把 `answer_not_in_candidates` 细分为 ①`truncated`（`truncated_by∈{rows,neighbors,both}`）②`beyond_2hop_or_nontruthy`（`none` 且金标完全不在节点集合）③`in_nodes_not_on_path`；`failure_cases.md` 按子类给条数与样例，并在局限中写明本快照只含 `wdt:` truthy 边。

### 3.3 建议（10 项）

**S1｜`src/pipeline/template_answer.py:58-66,86`｜级别：建议｜1 跳候选与 2 跳末跳同分 + 跳数升序，系统性偏向 1 跳**

- 问题：`_path_score` 对 1 跳路径的唯一边给 `last_hop_match=2.0`，对 2 跳路径的末跳同样给 2.0；排序键 `(-score, hop, ...)` 在平分时 1 跳优先。实测 20 条里 14 条 top1 是 1 跳；3 条排序错全部是"1 跳节点拿到 2.0 分、金标 2 跳被压到第 2/3/320 名"（`1dcacf3d` gold_rank 2、`deb72c30` 3、`421971a8` 320，预测均为 `Q30`）。
- 建议：对 1 跳候选降权（如 `first_hop_match` 单独权重 < `last_hop_match`），或要求"目标为多跳问题时优先 2 跳末跳命中"；至少在 `failure_cases.md` 记录"1 跳偏好"这一已知机制，避免把 3 条排序错仅描述为"线索打错方向"。

**S2｜`results/first_metrics.json`（缺线索统计）；`run_node5.py:225-295`｜级别：建议｜4/20 条无任何关系线索命中未在产物中统计**

- 问题：`candidates.matched_cues` 为空的有 4 条（`19c7c396`、`463cd9b2`、`a896bab1`、`c395ab46`），此时全部分数为 0，排序退化为"跳数升序"，结论几乎完全由 S1 的偏置决定。失败分析没有"线索覆盖率"这一行。
- 建议：`first_metrics.metric` 增 `cue_coverage`（命中线索的样本数/占比）与"无线索样本的命中率"，并在失败分析单列该组。

**S3｜`src/pipeline/run_node5.py:390-392`｜级别：建议｜`run_id` 不含日期与系统名，不符合附录 A**

- 问题：附录 A 要求"run_id：唯一编号，**包含日期与系统名**"；当前为 `n5-131daec47a18fdac`（节点号 + 内容哈希前 16 位），无日期、无系统/规则名（`relation_cue_path_match_v0`）。
- 建议：改为 `n5-20261227-cuepath-v0-131daec4` 之类，保持内容哈希作为后缀以兼顾唯一性与可追溯；同步 `failure_cases.md` 的 run_id 引用。

**S4｜`results/run_meta.json`（`git_commit=null`、`git.code_fingerprint_sha256`）｜级别：建议｜非 git 仓库的替代口径需登记，指纹范围偏窄**

- 问题：工作根不是 git 工作树（团队仓库仍为空占位），`git_commit=null`，以 `code_fingerprint_sha256` 代替。附录 A 要求填"代码提交哈希"，两种做法都不算错，但当前只写在 `git.note` 里，未进规格的偏差登记；且指纹只覆盖 5 个 `.py`，不含 `scripts/run_node5_smoke.sh`（`PYTHONHASHSEED=0`、`OFFLINE=1` 等运行环境契约）与 `configs/`（config 另有 sha，可接受）。
- 建议：在 `plan_spec` S8 增一条"S8-11：仓库未 git 化期间以 `code_fingerprint_sha256` + config sha 作为代码版本"，并让指纹覆盖入口脚本；附录 A 的 `git_commit` 栏填 `null (fingerprint 674797ad…)` 并加脚注。

**S5｜`src/pipeline/run_node5.py:454-511`｜级别：建议｜`run_meta` 缺"运行命令"与错误日志，`environment.cwd` 为个人绝对路径**

- 问题：§5.4 要求"每次运行保存配置、输入、输出和**错误**"；`run_meta` 有 config/data_version/outputs/status，但没有 `command`（实际执行命令）与 `error`（异常信息）字段，异常时只能靠 shell 日志；`environment.cwd` 写死 `<WORK>`。
- 建议：增 `command`（`sys.argv` 与关键 env）与 `errors`（空数组或异常栈摘要）；`cwd` 改为相对仓库根或删除，避免交付物出现个人绝对路径（§10.2/§12.2 同类要求）。

**S6｜`results/first_metrics.json`（仅内嵌 `per_item`）｜级别：建议｜未产出独立 predictions 文件，字段名未对齐表 9**

- 问题：计划书表 9 定义了 `predictions`（`qid`、`system`、`pred_qid`、`evidence_path`、`raw_score`、`calibrated_conf`、`abstained`、`latency`），附录 A 的 `outputs` 要求"预测文件、日志、评价文件和图表路径"。当前预测只内嵌在 `first_metrics.json.per_item`（字段为 `prediction.qid/score/hop/...`），没有 `system`、`calibrated_conf`、`abstained`、`latency`，也没有独立 `results/predictions_*.jsonl`。
- 建议：节点 6 起按表 9 落 `results/predictions_{system}_{split}.jsonl`（缺省字段写 `null` 并注明"未接校准"），`run_meta.outputs` 同步登记；这样 B0/B1/P1/Full 对照与校准阶段可直接复用。

**S7｜`src/pipeline/run_node5.py:385-392`｜级别：建议｜`run_id` 未纳入 `labels.jsonl` 哈希**

- 问题：run_id 由 schema/config/smoke/manifest/processed/fingerprint 组成，未含 `labels_sha256`；而 `answer_text` 依赖标签。节点 3 曾发生"子图未变但标签刷新"的情形，此时两次运行的 run_id 相同、`outputs` 哈希不同，`run_id` 的"唯一编号"语义被削弱。
- 建议：把 `labels_sha256`（以及 `snapshot dev.jsonl` 的直接哈希）加入 run_id 输入列表。

**S8｜`configs/node5_smoke.json:15-22` 对照 `src/pipeline/subgraph.py:51-99`｜级别：建议｜配置里 4 个开关未被代码读取（硬编码）**

- 问题：`subgraph.dedup_seeds`、`exclude_seed_from_candidates`、`require_simple_path` 与 `evaluation.normalize`/`multi_answer` 都只是描述性字段，`build_subgraph`/`hit_at_1` 内为硬编码行为；修改配置不会改变结果。
- 建议：或让代码读取这些开关（至少做参数校验，不一致即报错），或从配置删掉并在 `spec_note` 说明"行为固定"，避免"改配置即改实验"的误解。

**S9｜`data/smoke/dev_smoke20.jsonl`（0 条多答案样本）；`tests/` 无节点 5 用例｜级别：建议｜多答案口径与关键函数未被实测覆盖**

- 问题：20 条冒烟全部是单答案样本，`hit_at_1`/`normalize_gold` 的多答案分支（任一命中即算命中）未被实测覆盖；`tests/` 仅有节点 2/4 的报告，没有 `evaluate`/`subgraph`/`rank` 的单测（§5.4 要求"关键测试通过"）。
- 建议：补 3—5 条多答案冒烟或直接给 `hit_at_1` 写参数化单测（含大小写/空白/重复/空预测）；`rank` 的平局顺序、`build_subgraph` 的自环/回边规则各一条断言。

**S10｜`src/pipeline/evaluate.py:16,59-66`；`run_node5.py:249-252`｜级别：建议｜`other` 失败类别永远不可达**

- 问题：`classify_failure` 只有四条返回路径，`FAIL_OTHER` 从不产生；`failure_cases.md` 仍列出"其他 0 条"，`build_failure_md` 也为它保留小节。联接失败/缺字段目前会直接抛异常终止，而非归入"其他"。
- 建议：要么在 `main` 外围捕获单条异常并落到 `FAIL_OTHER`（更符合"失败原因可追溯"），要么从代码与报告里删掉该类别，避免读者以为系统做过该判定的统计。

---

## 4. 已核实无问题

- **答案隔离（结构性 + 运行时双重）**：`loader.TaskInput` 只含 `qid/question_hi/gold_entities`（`loader.py:19-33`），`predict()` 只接收该结构（`run_node5.py:85-99`）；`answer_qids/answer_labels` 仅在 `evaluate_item` 内读取（`:121-165`）。我把 processed 的答案字段整体删除后复跑，`prediction`/`candidates` 块 **0 处变化**；`run_meta.checks.answer_leak=pass`、`determinism=pass`。金标只用于标签展示（`smoke.answer_qids` → `load_labels_for`）与评价，不回流到排序。
- **可复现**：`<TMP>/n5` 连跑两次，`first_metrics.json`（51,251 B）与 `failure_cases.md`（8,855 B）逐字节一致，run_id 稳定；排序键全确定（`template_answer.py:86`），无随机数，`PYTHONHASHSEED=0` 由入口脚本固定。
- **指标定义与计算**：Hits@1 = top1 ∈ 金标归一集合（多答案任一命中），归一化去空白+大写；我按同一口径独立重算 6/20，与产物一致；候选覆盖 9/20 与"6 命中 + 3 排序错"自洽（无子图 0 条）。
- **失败分类互斥性**：`hit > no_subgraph > answer_not_in_candidates > ranking_error` 优先级正确，逐条复核 20/20 与我的独立重建一致；"无子图"0 条与快照 `unreachable=0` 吻合。
- **离线**：`OFFLINE!=1` 或 `config.offline!=true` 直接拒绝运行（`run_node5.py:323-328`）；流水线无网络代码，`run_meta.environment.network_used=false`、`third_party_dependencies=[]`（仅标准库）。
- **冒烟集固定**：`data/smoke/dev_smoke20.jsonl` 20 条、qid 唯一，选取种子 `20261227` 与算法记录在 `results/smoke20_seed.txt`，符合"固定种子抽取并记录种子"。
- **入口脚本**：`scripts/run_node5_smoke.sh` 使用 `cd "$(dirname "$0")/.."`（无个人绝对路径）、`set -euo pipefail`、强制 `OFFLINE=1`/`PYTHONHASHSEED=0`。
- **run_meta 覆盖度**：run_id、data_version（manifest 版本 + 三划分 sha + labels/processed/smoke sha）、snapshot_hashes、config（路径+sha+全文）、environment、seed、counts、checks、outputs、status 齐备，满足附录 A 的主体字段（缺口见 M1/S3/S5/S6）。

---

## 5. 关闭标准（供节点 6 前复查）

| 编号 | 关闭条件 |
| --- | --- |
| M1 | 主评价切官方 `evaluate.py` kg 模式（或附等价性单测与说明），指标块补 EM/F1，冒烟 30% 标注非官方口径 |
| M2 | `config.subgraph` 落地节点/边上限并在指标与论文表 2 记录；候选规模对后续基线统一 |
| M3 | `answer_not_in_candidates` 拆分为截断/超 2 跳或非 truthy/在节点不在路径三类，`failure_cases.md` 与局限同步 |
| S1—S10 | 已按建议修改，或由技术负责人书面登记"不修改 + 理由" |

复查方式：`bash scripts/run_node5_smoke.sh` 重跑 + 与本报告第 2 节数值比对（工作根只读，改动在副本验证）。

---

## 6. 复查（2026-12-27，M1—M3 与关键建议修复后）

- 方式：工作根只读；`<TMP>/n5b` 全量副本内跑 `pytest`、连跑两次、删答案复跑；官方 kg 评价由我**独立以子进程**调用（不经开发包装）。
- 结论：**M1、M2、M3 关闭（通过，可进入节点 6）**；建议项 7 关闭 / 3 部分；遗留 4 项建议级（R1—R4），均不阻塞。

### 6.1 定点核验

| 项 | 我的独立核验 | 自述 | 判定 |
| --- | --- | --- | --- |
| M1 官方 kg 口径 | 我用自己的子进程跑 `data/raw/mintaka/evaluate.py --mode kg`（20 条 raw dev 子集 + `predictions_cuepath-v0_dev.jsonl`），输出 `Exact Match 0.3000 / F1 0.3000 / Hits@1 0.3000`，rc=0，与产物完全一致 | 0.30 | **关闭** |
| M1 逐条对账 | `metric.reconciliation = {agreement: true, mismatches: []}`；`self_implemented`（numerator 6/denominator 20）与 `official.per_item_consistent=true` 并存，非同值替代 | 20/20 | 具备双向口径，**非自实现冒充** |
| M1 EM/F1 | 指标块新增 `hits@1/em/f1` 三键，且 `source_sha256=383e470e…` 锁定官方脚本 | 0.30 | 关闭 |
| M2 上限生效 | `max_edges=4000`、`max_candidates=1200`；边 33,402/33,614、候选 19,336/25,587；`records_capped_edges=1`、`records_capped_candidates=8`，与"1/8 条受影响"一致 | 同 | 关闭 |
| M2 cap 先于排序 | `build_subgraph` 先按 `hop1 → 剩余预算给 hop2` 截边、再按 `(support↓, hop↑, qid↑)` 截候选，之后才 `rank()`（`subgraph.py:99-160`、`template_answer.py:74-98`）；`gold_dropped_by_cap=[]` | 同 | 关闭 |
| M3 失败分类 | 独立按"top1∈金标 → cap 丢弃 → 候选内 → truncated_by"复算：命中 6 / 截断 7 / 超 2 跳或非 truthy 4 / 排序错 3，与产物 `failure_summary` 逐键相同；7+4+3+6=20，互斥 | 7/4/3/0 | 关闭 |
| M3 4 条证据 | 4 条 `truncated_by=none`、金标不在任何三元组节点：16e3c6d4(triples 918)、19c7c396(1099)、463cd9b2(51)、9fb558f2(1088)，报告已逐条列证并写明"只抓 `wdt:` truthy 边"的结构性限制 | 同 | 关闭 |
| 评分规则 | 权重 `first_hop_match=1.0 < last_hop_match=2.0`、`middle_hop_match=1.0`，排序键含 `two_hop_supported` 优先；我用其模块复算 3 条排序错，金标名次 **2 / 304 / 3** 与产物逐一相符 | 2/3/304 | 关闭（原因可复算，见 R1/R3） |
| run_id | `n5-20261227-cuepath-v0-cb2535a10c11`：含日期 + 系统名 `cuepath-v0` + 内容哈希；哈希输入含 `labels_sha256=f2de3adf…`（`run_node5.py:551-557`） | 同 | 关闭 |
| run_meta | `command{argv,env}`、`errors=[]`、`environment.cwd=None`（已去绝对路径）、`git.git_commit=null` 且 `note` 说明、`candidate_budget`、`outputs` 三文件（metrics/failures/predictions）齐备；plan_spec v1.1.5 已登记 **S8-11** | 同 | 关闭 |
| predictions 文件 | `results/predictions_cuepath-v0_dev.jsonl` 20 行，字段 `qid/system/pred_qid/evidence_path/raw_score/calibrated_conf/abstained/latency_ms` 与表 9 对齐 | 同 | 关闭 |
| 答案隔离 | 我把 processed 98 条的 `answer_qids/answer_labels` 全部删除后复跑：predictions 除 `latency_ms` 外 **0 处差异**；脚本以 `official_vs_self=fail` 退出 1（错误退出而非静默），正是"删金标后自实现失配"的预期行为 | pass | 关闭（外部复现） |
| 单测 | `<TMP>/n5b` 内 `python3 -m pytest tests -q` → **14 passed** | 14/14 | 关闭 |
| 可复现 | 连跑两次：`first_metrics.json`、`failure_cases.md` 逐字节一致，run_id 稳定 | 一致 | 部分（见 R2） |

### 6.2 遗留（建议级，不阻塞）

**R1｜`src/pipeline/template_answer.py:80-98`｜级别：建议｜`two_hop_supported` 对"同时存在 1 跳与 2 跳路径"的候选也置 True，"2 跳优先"在 3 条排序错里 0 条生效**

- 依据：复算 `deb72c30`，top1 `Q30`（hop=1，score 2.0，two_hop=True）与金标 `Q408`（hop=2，score 2.0，two_hop=True）完全同分同标记，最终由 `hop_asc` 决定，金标落第 3；`1dcacf3d` 则是三个 1 跳候选同分、靠 QID 字典序把金标挤到第 2。20 条里 top1 仍为 1 跳的有 15 条（修复前 14 条）。
- 建议：`two_hop_supported` 改为"**得分最高路径**长度为 2"才置位（而非任意路径长度为 2），或对 1 跳候选引入 `<1.0` 显式降权；并在 `failure_cases.md` 的排序错小节写明这三条各自的判定链（同分-QID、跳数平局、线索未覆盖），避免只写"排序错"。

**R2｜`results/predictions_cuepath-v0_dev.jsonl`（`latency_ms`）；`run_meta.outputs[].sha256`｜级别：建议｜预测文件每次运行都变，"逐字节一致"只对 metrics/failures 成立**

- 依据：两次运行的 predictions 有 19/20 条 `latency_ms` 不同（如 `121be4e6` 7.002 vs 6.779），其余字段全部相同；因此 `run_meta.outputs` 里 predictions 的 sha256 每次运行都变。
- 建议：把 `latency_ms` 移到旁挂 `results/latency_cuepath-v0_dev.jsonl`（或按 0.1s 量化），让 predictions 成为可哈希复现的交付物；若保留现状，请在 `failure_cases.md`/README 明写"逐字节一致仅指 first_metrics 与 failure_cases"。

**R3｜`configs/node5_smoke.json`（`answer_cues`）；`failure_cases.md` 排序错小节｜级别：建议｜线索词表未覆盖导致金标得 0 分，未单列为独立原因**

- 依据：`421971a8`（"where" 线索）金标 `Q21` 得分 **0.0**、名次 304，其金标路径末跳谓词不在线索集内；而 `Q30` 经 1 跳 P17 得 2.0。这不是"排序规则"问题而是"线索→谓词映射缺失"。
- 建议：排序错内部再分 `cue_missed`（金标 score=0）与 `tie_lost`（score 相同、平局落败）两类计数；`cue_coverage` 已在指标里（16/20=0.8、有线索命中率 0.375、无线索 0.0），可直接复用。

**R4｜`configs/node5_smoke.json:15-24`｜级别：建议｜`edge_order`/`candidate_order`/`cap_note`/`spec_note` 等描述性键仍不被代码读取**

- 依据：`build_subgraph` 只接受 `max_hops/dedup_seeds/exclude_seed_from_candidates/require_simple_path/max_edges/max_candidates`；我按配置原样传参会被 `edge_order` 等键拒绝（TypeError），说明这些字段纯文档性质。改了 `candidate_order` 不会改变行为，却有"改配置即改实验"的误导。
- 建议：或在 `run_node5.py` 里做"未知键即报错"的严格校验并在 `spec_note` 声明只读字段，或把描述性键移入 `*_note` 单一字段。

### 6.3 复查结论

**通过 —— 可以进入节点 6。**

- M1/M2/M3 关闭且证据可独立复现：官方 kg 三指标由我另起子进程重跑一致（0.30/0.30/0.30）、双向对账 20/20 无失配；cap 在排序前生效且未丢弃任何金标（1/8 条受影响、`gold_dropped_by_cap=[]`）；失败分类 7/4/3/0 互斥且与我的独立重算逐项相等，4 条非截断证据成立，`wdt:`-only 局限已写入报告。
- 工程侧补齐到位：run_id 含日期+系统+labels 哈希、`command/errors/cwd(None)`、`git:null` 已进 S8-11、predictions 字段对齐表 9、14/14 单测通过、答案隔离经外部删字段验证。
- 遗留 R1—R4 均为"排序精化/产物可哈希/线索映射/配置校验"类建议，属节点 6 迭代范围，不构成进入节点 6 的前置条件；建议在节点 6 的 A* 版本里一并处理 R1、R3，并顺手做 R2、R4。
