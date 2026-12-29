# 节点 7 独立验收测试报告（只验不改）

- 验收日期：2026-12-27
- 工作根：`<WORK>`（只读）；执行副本：`<TMP>/n7_verify`
- 运行环境：Python 3.13.5；pandas 3.0.5；regex 2026.12.10；OFFLINE=1、PYTHONHASHSEED=0
- 验收方式：副本内 `bash scripts/run_node7_dev.sh` 连跑两次；官方 kg 指标由独立子进程直接调用 `data/raw/mintaka/evaluate.py`；池/失败分类/cap/h=0 由本脚本按题独立重建后核对
- 验收范围：dev 98 条（B1/B2/B3/P1）；未使用 test；**不进入节点 8**
- 用例覆盖：正常流程（四系统 kg 指标）、边界（depth=1 回退与双路径入池）、异常/失败归因（无子图、cap、截断、超 2 跳）、确定性、答案隔离、元数据与指纹
- 通过率：**14/14（100%）**；单测 31 项全部通过（node7 17 + node5 14）
- 结论：**通过**（全部验收项通过）

## 1. 逐项结果

| 编号 | 验收项 | 期望 | 实测 | 判定 | 备注 |
|---|---|---|---|---|---|
| R0 | 副本两次运行退出码 | 两次 rc=0 | 0 / 0 | **PASS** |  |
| D1 | 两次运行逐字节一致（稳定产物 8 个） | 0 差异 | 差异=无 | **PASS** | timing/latency 设计内含耗时，一致={'timing': False, 'latency': False}，不计入稳定集 |
| D2 | 副本复跑与工作根既有产物一致 | 0 差异 | 差异=无 | **PASS** |  |
| K1 | 官方 evaluate.py kg 指标 | B1/B2/B3/P1 = 0/0/0.0918/0.0816 | 0.0000 / 0.0000 / 0.0918 / 0.0816 | **PASS** | B1: 0/98；B2: 0/98；B3: 9/98；P1: 8/98 |
| K2 | 答案池：存在 2 跳路径即入池 | 金标入池 38/98；池排除 4；depth2=98 | 入池 38/98；排除 4；depth2=98 | **PASS** | 排除=['165527c2', '2652ec2b', '9afa8edd', '9ed43646']；6 条双路径均在池=['02edf56a', '1dcacf3d', '1dd67401', '5308a78a', '795c7599', 'c0d02e79'] |
| K3 | 失败 9 类互斥（以 P1 为准） | 8+4+29+27+30=98，其余 0 | {"hit": 8, "no_subgraph": 0, "cap_dropped": 0, "pool_excluded": 4, "truncated": 29, "beyond_2hop_or_nontruthy": 27, "in_nodes_not_on_path": 0, "ranking_error": 30, "other": 0} 合计 98 | **PASS** | 9 类重算逐条一致；排序错 30 条均在池内=True |
| K4 | cap 4,000/1,200 同图同预算 | 0 违规；B2/B3/P1 同图；金标 cap 丢弃 0 | 违规 0；同图差异 0；重建差异 0；金标丢弃 {'B1': 0, 'B2': 0, 'B3': 0, 'P1': 0} | **PASS** | B2 均值 edges=1600.622 candidates=968.857（metrics 记录 1600.622/968.857） |
| K5 | h=0 与独立 Dijkstra 失配 0 | 0/0/0 | h对h0=0；h0对Dijkstra=0；top1代价=0 | **PASS** | 逐题对全部可达节点的 best_cost 比对，容差 1e-9 |
| K6 | 逐节点 trace 与 expanded_count 对齐 | 126,947 行；逐题相等；seq/f/g/h 成立 | 行数 126947；runs 合计 126947；逐题不符 0 | **PASS** |  |
| K7 | run_meta 与双指纹 | fingerprint/config/数据/产物哈希全部复算一致；unversioned | 指纹一致=True；run_id 一致=True；产物哈希一致=True；checks 全 pass=True | **PASS** |  |
| K8 | 未使用 test 划分 | test_set_used=false；dev 98 条 | test_set_used=False；records=98 | **PASS** |  |
| K9 | 官方 vs 自实现逐条对账 | 四系统 agreement=true，mismatches=[] | agreement=True；mismatches={'B1': 0, 'B2': 0, 'B3': 0, 'P1': 0} | **PASS** |  |
| K10 | 答案隔离（删 processed 答案字段复跑） | 四系统 predictions 逐字节不变；answer_leak=pass | pred 不变={'B1': True, 'B2': True, 'B3': True, 'P1': True}；answer_leak=pass；rc=0 | **PASS** | official_vs_self 在删答案后预期为 false（自实现无金标），不影响隔离判定 |
| K11 | 单元测试 | 31 项通过 | Ran 31 tests；rc=0 | **PASS** |  |

## 2. 关键数值

### 2.1 官方 kg 指标（独立子进程 stdout）

- **B1**：`Exact Match: 0.0000 / F1: 0.0000 / Hits@1: 0.0000`；自实现逐条 0/98（期望 0/98）
- **B2**：`Exact Match: 0.0000 / F1: 0.0000 / Hits@1: 0.0000`；自实现逐条 0/98（期望 0/98）
- **B3**：`Exact Match: 0.0918 / F1: 0.0918 / Hits@1: 0.0918`；自实现逐条 9/98（期望 9/98）
- **P1**：`Exact Match: 0.0816 / F1: 0.0816 / Hits@1: 0.0816`；自实现逐条 8/98（期望 8/98）

### 2.2 指标与失败分布（run1 产物）

| 系统 | Hits@1 | EM | F1 | 覆盖 | 失败分布 |
|---|---|---|---|---|---|
| B1 | 0.0 | 0.0 | 0.0 | 10/98 | truncated=37、beyond_2hop_or_nontruthy=27、in_nodes_not_on_path=24、ranking_error=10 |
| B2 | 0.0 | 0.0 | 0.0 | 42/98 | truncated=29、beyond_2hop_or_nontruthy=27、ranking_error=42 |
| B3 | 0.0918 | 0.0918 | 0.0918 | 42/98 | hit=9、truncated=29、beyond_2hop_or_nontruthy=27、ranking_error=33 |
| P1 | 0.0816 | 0.0816 | 0.0816 | 42/98 | hit=8、pool_excluded=4、truncated=29、beyond_2hop_or_nontruthy=27、ranking_error=30 |

### 2.3 答案池（存在 2 跳路径即入池）

- 金标入池：**38/98**；池排除：**4** 条 （`165527c2`, `2652ec2b`, `9afa8edd`, `9ed43646`）
- pool_mode：depth2=98、depth1_fallback=0；池规模逐题与 per_item 不一致 0 条
- 同时存在 1 跳与 2 跳路径的金标（6 条）均在池：['02edf56a', '1dcacf3d', '1dd67401', '5308a78a', '795c7599', 'c0d02e79']

### 2.4 trace 与 A* 扩展

- trace 行数 **126947**；runs 的 Σexpanded_count **126947**；metrics 汇总 **126947.0**
- 逐题不符 0 条；seq 连续=True；f=g+h=True；h=2-depth=True

### 2.5 h=0 对账

- h>0 与 h=0 的 best_cost 失配 **0**；h=0 与独立 Dijkstra 失配 **0**；top1 路径代价与 h=0 同深度状态失配 **0**

### 2.6 run_meta 与双指纹

- run_id：`n7-20261227-b1b2b3p1-083c7faae359`（复算一致=True）
- code_fingerprint_sha256：`aaeba85ad3293c46d3c416c4f00af6100515bea25e3b564bd8168a6e12a32ebf`（一致=True）
- config_sha256 一致=True；cues_sha256 一致=True；数据哈希一致=True；产物哈希一致=True
- git_state=`unversioned`、git_commit=`None`（符合 S8-11 未 git 化口径）

### 2.7 答案隔离与确定性

- 删答案复跑 predictions 逐字节不变：{'B1': True, 'B2': True, 'B3': True, 'P1': True}；运行时 checks.answer_leak=`pass`；复跑 rc=0
- 删答案复跑时 official_vs_self 变为 false（自实现无金标 0/98 vs 官方 9/98、8/98）属预期；因 status 聚合只统计字符串型 checks，故 rc 仍为 0（见未关闭项 4）
- 两次完整运行稳定产物 0 差异：见 D1；与工作根既有产物 0 差异：见 D2
- timing/latency 两次有差异属设计（含耗时），不计入逐字节一致范围

## 3. 未关闭项

- 无阻断项。
- 建议级、不阻塞本节点验收：
  1. `docs/plan_spec.md` 仍为 v1.1.7，未按审查 R1 升版登记 `pool_excluded` 归类、`from_search_pool` 入池定义与 predictions 去 `latency_ms`（文档滞后于产物）。
  2. `results/node7_p1_astar_trace.jsonl` 26.1 MB / 126,947 行（审查 R2），test 全量同口径约 75 MB，节点 8 入库前需定 gzip/开关与大文件策略。
  3. `max_expansions=6000` 仅在 dev 验证（98 条 hit_cap=0），test 220 条待全量断言（超出本次 dev 验收范围）。
  4. 观察（低风险）：`run_node7.py` 的 `status` 只聚合字符串型 checks，字典型 `official_vs_self` 为 false 时仍可 `status=success`、退出码 0（删答案复跑即触发）；正常运行时该字典四系统均为 true，不影响本次结论。

## 4. 证据与复现

- 验收脚本：`tests/node7_verify.py`（本报告即由其生成）
- 结构化结果：`tests/node7_verify_result.json`
- 副本第 1 次产物：`<TMP>/n7_verify/keep_run1/`；原始工作根产物：`results/node7_*`、`results/predictions_*_dev.jsonl`
- 复现：`cd <WORK> && python3 tests/node7_verify.py`
- 说明：本任务只验不改，未修改 `src/`、`configs/`、`data/` 与既有 `results/`；副本位于 `<TMP>`，工作根仅新增本报告与验收脚本/结果 JSON。
