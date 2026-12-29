# 节点 2 测试报告：Mintaka 数据筛选与统计（独立运行验证）

- 报告版本：v1.0（2026-12-27）
- 测试对象：节点 2 数据筛选与表 1 统计，工作根 `<WORK>`
- 基准文件：《人工智能期末项目详细执行计划书 v1.1》（上传件 `file_x.ugo1cq6wy2p-`）§3.2、表 1；`docs/plan_spec.md` v1.1.0 S1 / S2.1 / S2.2 / S5 / S6
- 测试方式：在 `<TMP>` 干净副本执行 `bash scripts/run_node2_pipeline.sh`（复用 raw 缓存），另做全新下载、重跑与负向用例
- 执行人：测试工程师

---

## 0. 结论（先行）

| 项 | 结果 |
|---|---|
| 总体判定 | **通过（PASS）** |
| 通过率 | **59 / 59 = 100.0%**（51 项功能与字段契约断言 + 8 项可复现/负向用例） |
| 失败用例 | 0 |
| 阻塞项 | 0 |
| 与基准一致性 | 筛选条数 772 / 98 / 220、排除原因 6 码（`missing_gold_answer` 40/2/9、`no_answer_qid` 0/0/0）、id 并集 20000 / 1090、字段契约 9 字段，与计划书 §3.2 及 plan_spec S1/S2/S5 全部命中 |
| 产物可复现性 | 4 个独立运行目录（复用缓存重跑、同目录二次重跑、全新下载、篡改后自愈）产物 SHA256 完全一致，且与工作根现有产物逐字节相同 |
| 范围声明 | **只验证节点 2**；未进入节点 3（未抓取快照、未建子图、未产出任何指标） |
| 工作根改动 | 除本报告文件（`tests/node2_test_report.md`）外无改动。工作根产物 mtime 仍为 `2026-12-27 01:50:16`，`sha256sum -c` 全部 OK；所有运行只在 `<TMP>/n2t/` 下进行 |

结论：节点 2 的下载与哈希、五条件筛选、漏斗与排除归因、字段契约、id 泄漏核对、产物与文档均经独立复算与实跑验证通过，可作为节点 3 的输入基线。

---

## 1. 环境信息

| 项 | 值 |
|---|---|
| 执行日期 | 2026-12-27（Asia/Shanghai） |
| 操作系统 | Linux（容器，非交互 shell） |
| Python | 3.13.5 |
| 第三方依赖 | 无。被测脚本与验证脚本均为标准库 |
| 网络 | GitHub `raw.githubusercontent.com` 可达（HTTP 200，0.64s），用于全新下载用例 |
| 工作根（只读验证） | `<WORK>` |
| 实际执行目录 | `<TMP>/n2t/run1`（主用例）、`<TMP>/n2t/run2`（全新副本重跑）、`<TMP>/n2t/dl0`（全新下载）、`<TMP>/n2t/neg1..neg4`（负向用例） |
| raw 缓存复用方式 | 复制 `data/raw/mintaka/` 与 `reports/download_manifest.json` 到副本，下载层按 manifest 哈希判定一致后 `skip`，不产生网络请求（日志："skip（哈希与既有 manifest 一致）"） |
| 验证脚本 | `tests/node2_verify.py`（本次执行的副本，独立实现、不复用被测脚本任何函数；逐条结果 `tests/node2_verify_result.json`）；运行目录内另有 `<TMP>/n2t/verify.py` |

---

## 2. 判定口径（用例与验收项映射）

| 用户要求 | 对应用例组 | 基准条款 |
|---|---|---|
| 1 下载与哈希 | T1.1—T1.5 | 计划书 §3.2 输入段、§3.6；plan_spec S1 输入、S2.1 |
| 2 筛选计数、漏斗、6 个排除原因 | T2.1—T2.10 | 计划书 §3.2 五条件与兜底；plan_spec S1、S5 |
| 3 字段契约 | T3.1—T3.16 | 计划书 §3.4 表 9；plan_spec S2.2（v1.1.0 冻结口径） |
| 4 id 唯一/交集/并集 | T4.1—T4.6 | 计划书 §3.6-4；plan_spec S5 泄漏核对、S6-4 |
| 5 产物与文档 | T5.1—T5.12 | 计划书 §3.6、§7.3；plan_spec S2.1、S5、S6-1 |
| 6 可复现与负向 | R1—R4、N1—N4 | 计划书 §6.4-5；plan_spec S9 |

---

## 3. 执行命令与结果

| # | 命令（均在副本内执行） | 退出码 | 关键输出 / 日志 |
|---|---|---|---|
| E1 | `cd <TMP>/n2t/run1 && bash scripts/run_node2_pipeline.sh` | 0 | 4 个文件全部 `skip`（哈希命中缓存）；`strict_counts: train=772 dev=98 test=220`；`real 1.408s`（日志 `<TMP>/n2t/run1.log`） |
| E2 | `cd <TMP>/n2t/dl0 && bash scripts/run_node2_pipeline.sh`（无 raw、无 manifest，全新下载） | 0 | 4 个文件真实下载（33,642,833 / 4,864,482 / 9,607,585 / 8,009 bytes），`head_commit_observed=b6146ffb41562803c45df3c028b4cdad8c09dd4d`（日志 `<TMP>/n2t/dl0_fresh_download.log`） |
| E3 | `cd <TMP>/n2t/dl0/data/raw/mintaka && sha256sum -c SHA256SUMS` | 0 | `mintaka_train.json: OK` / `dev: OK` / `test: OK` / `evaluate.py: OK` |
| E4 | `python3 <TMP>/n2t/verify.py <TMP>/n2t/run1` | 0 | `通过 51/51（100.0%）` |
| E5 | `python3 verify.py` 依次对 `run2` / `dl0` / `neg3` | 0 | 三个目录均 `51/51（100.0%）` |
| E6 | `python3 src/data/filter_mintaka.py`（`neg1`，raw 被删 1 条） | **1** | `自检失败，未写出任何产物…- train 条数 771 != 规格期望 772 - 原始 id 并集 19999 != 计划书官方总数 20000`，`data/processed/ids` 与 `results` 均为空 |
| E7 | `http_proxy=…:9 https_proxy=…:9 python3 src/data/download_mintaka.py`（`neg2`，raw 被改 1 字节 + 网络不可达） | **1** | `RuntimeError: 下载失败（已重试 3 次）`；无 `.part`/`.tmp` 残留；被篡改文件与 manifest 哈希均未变化 |
| E8 | `http_proxy=…:9 bash scripts/run_node2_pipeline.sh`（`neg2`） | **1** | 入口包装正确传递失败；`data/processed`、`results` 均未创建 |
| E9 | `bash scripts/run_node2_pipeline.sh`（`neg3`，raw 被改 1 字节 + 网络正常） | 0 | `downloaded …/mintaka_test.json`（其余 skip）；篡改文件哈希恢复为 `d2c94a73…`，产物哈希与 run1 一致 |

---

## 4. 功能与字段契约用例（预期 vs 实际）

说明：本表 51 条全部为**独立复算**结果——验证脚本按 plan_spec S1 表达式重写五条件，从 `data/raw/mintaka/*.json` 重新算出漏斗、排除原因、`gold_entities`、`answer_qids`、`answer_labels`、缺失答案清单与 id 集合，再与被测产物逐条比对。


#### 下载与哈希

| 用例 | 验收项 | 预期 | 实际 | 结果 |
|---|---|---|---|---|
| T1.1 | 四个原始文件存在且非空 | 4 个文件均存在、字节数 > 0 | mintaka_train.json=33642833, mintaka_dev.json=4864482, mintaka_test.json=9607585, evaluate.py=8009 | PASS |
| T1.2 | 实测 SHA256 与 SHA256SUMS 一致 | 4/4 一致 | mintaka_train.json.OK, mintaka_dev.json.OK, mintaka_test.json.OK, evaluate.py.OK | PASS |
| T1.3 | 实测 SHA256 与 reports/download_manifest.json 一致 | 4/4 一致 | mintaka_train.json.OK, mintaka_dev.json.OK, mintaka_test.json.OK, evaluate.py.OK | PASS |
| T1.4 | SHA256SUMS 条数 = manifest 条数 = 4 | 4 / 4 | 4 / 4 | PASS |
| T1.5 | 副本 SHA256SUMS 与工作根基准完全一致 | 与 <WORK>/data/raw/mintaka/SHA256SUMS 相同（4 条） | 副本 4 条 / 基准 4 条，完全相同 | PASS |

#### 筛选与统计

| 用例 | 验收项 | 预期 | 实际 | 结果 |
|---|---|---|---|---|
| T2.1 | 三份 JSONL 行数 | 772 / 98 / 220 | 772 / 98 / 220 | PASS |
| T2.1b | 行数与独立复算条数一致 | 独立复算同值 | 772 / 98 / 220 | PASS |
| T2.2 | 漏斗固定六步且顺序正确 | total, cond1_hi, cond2_multihop, cond3_entity, cond4_question_entity_qid, cond5_answer_qid | total,cond1_hi,cond2_multihop,cond3_entity,cond4_question_entity_qid,cond5_answer_qid | PASS |
| T2.3 | 漏斗各级取交集且单调不增 | 逐级下降，末级 = 筛后条数 | train=14000<=14000<=1400<=814<=812<=772; dev=2000<=2000<=200<=101<=100<=98; test=4000<=4000<=400<=229<=229<=220 | PASS |
| T2.4 | 漏斗各级与独立复算一致（含 total=官方条数） | train=14000/14000/1400/814/812/772; dev=2000/2000/200/101/100/98; test=4000/4000/400/229/229/220 | train=14000/14000/1400/814/812/772; dev=2000/2000/200/101/100/98; test=4000/4000/400/229/229/220 | PASS |
| T2.5 | 官方划分条数 | 14000 / 2000 / 4000 | 14000 / 2000 / 4000 | PASS |
| T2.6 | 排除原因为 6 个原因码且顺序 = 执行顺序（1→5） | 6 个：missing_hi_translation/not_multihop/non_entity_answer/no_question_entity_qid/missing_gold_answer/no_answer_qid | 6 个：missing_hi_translation/not_multihop/non_entity_answer/no_question_entity_qid/missing_gold_answer/no_answer_qid | PASS |
| T2.7 | missing_gold_answer / no_answer_qid 计数 | 40/2/9 与 0/0/0 | 40/2/9 与 0/0/0 | PASS |
| T2.8 | 各原因之和 + 保留 = 输入（互斥归因） | train 14000 / dev 2000 / test 4000 | train=13228+772=14000; dev=1902+98=2000; test=3780+220=4000 | PASS |
| T2.9 | 每个原因码与独立复算一致 | train=0/12600/586/2/40/0; dev=0/1800/99/1/2/0; test=0/3600/171/0/9/0 | train=0/12600/586/2/40/0; dev=0/1800/99/1/2/0; test=0/3600/171/0/9/0 | PASS |
| T2.10 | 兜底规则未触发 | fallback_applied=false、reason 含 "220 >= 150" | fallback_applied=False、reason=test=220 >= 150 | PASS |

#### 字段契约

| 用例 | 验收项 | 预期 | 实际 | 结果 |
|---|---|---|---|---|
| T3.1 | 9 字段名称与顺序（全部记录） | qid -> question_hi -> question_en -> gold_entities -> answer_qids -> answer_labels -> category -> complexity -> split | 1090 条全部匹配 | PASS |
| T3.2 | gold_entities 保留重复（含重复 QID 的样本数） | train 6 / dev 1 / test 2（plan_spec S2.2 第 1 条） | 6 / 1 / 2 | PASS |
| T3.3 | gold_entities 个数分布（含重复）train 594/155/21/2 | train {"1":594,"2":155,"3":21,"4":2} | {"1": 594, "2": 155, "3": 21, "4": 2} | PASS |
| T3.4 | gold_entities 内容/保序与原始数据独立复算一致 | 逐条相同 | 一致 | PASS |
| T3.5 | gold_entities 全为 Q 开头字符串且非空 | 0 例违例 | 0 例违例 | PASS |
| T3.6 | answer_qids 仅 QID、非空 | 0 例违例 | 0 例违例 | PASS |
| T3.7 | answer_qids 内容/顺序与原始数据独立复算一致 | 逐条相同 | 一致 | PASS |
| T3.8 | answer_labels 键序 = answer_qids、键数相等 | 0 例违例 | 0 例违例 | PASS |
| T3.9 | answer_labels 值形如 {en, hi} | 0 例违例 | 0 例违例 | PASS |
| T3.10 | question_hi 全 NFC、无首尾空白、非空 | 0 例违例 | 0 例违例 | PASS |
| T3.11 | question_hi 与原始 hi 的 NFC+strip 结果一致（逐条） | 0 条差异 | 0 条差异 | PASS |
| T3.12 | category / complexity / split 取值 | category ∈ 8 类；complexity 全 multihop；split 与文件名一致 | train:cat=8类,cx={'multihop'},split={'train'}; dev:cat=8类,cx={'multihop'},split={'dev'}; test:cat=8类,cx={'multihop'},split={'test'} | PASS |
| T3.13 | 类别分布合计 = 筛后条数（8 类全列、缺失写 0） | train=58/52/118/99/108/120/108/109; dev=4/5/14/12/16/17/14/16; test=15/13/34/26/33/41/31/27 | trainsum=772; devsum=98; testsum=220 | PASS |
| T3.14 | question_hi 含天城文码位（U+0900–U+097F） | 1090 条全部命中 | 全部命中 | PASS |
| T3.15 | answer_labels 与原始 label 逐条相同（不改写） | 0 条差异 | 一致 | PASS |
| T3.16 | answer_labels.hi 中的非天城文值（专有名词原样保留，观察项） | 允许存在，但必须与原始 label 相同（不改写） | 7 条，均为拉丁字母专有名词/外来词：train/Q128309=drums; train/Q128309=drums; train/Q182642=John Glenn; train/Q94=Android... | PASS |

#### id 唯一性与泄漏核对

| 用例 | 验收项 | 预期 | 实际 | 结果 |
|---|---|---|---|---|
| T4.1 | qid 分划分唯一 | 三划分均无重复 | train=True; dev=True; test=True | PASS |
| T4.2 | 筛选后跨划分交集 | train∩dev=0 / train∩test=0 / dev∩test=0 | 0 / 0 / 0 | PASS |
| T4.3 | 原始划分跨划分交集 | 0 / 0 / 0 | 0 / 0 / 0 | PASS |
| T4.4 | 原始 id 并集 = 20000 = 各划分之和 | 20000 | 20000（和=20000，stats=20000） | PASS |
| T4.5 | 筛选后 id 并集 = 1090 | 1090 | 1090（stats.processed_union_ids=1090） | PASS |
| T4.6 | 筛选后 id 均为同划分原始 id 的子集（未跨划分搬样本） | 三划分均成立 | train=0例越界; dev=0例越界; test=0例越界 | PASS |

#### 产物与文档

| 用例 | 验收项 | 预期 | 实际 | 结果 |
|---|---|---|---|---|
| T5.1 | data/processed/ids 三份存在、升序、内容 = JSONL 的 qid 集合 | train 772 / dev 98 / test 220 行且升序一致 | train:772行,升序一致; dev:98行,升序一致; test:220行,升序一致 | PASS |
| T5.2 | data/processed 命名符合 S2.1 | mintaka_{split}_hi_multihop_entity.jsonl + ids/ | ids, mintaka_dev_hi_multihop_entity.jsonl, mintaka_test_hi_multihop_entity.jsonl, mintaka_train_hi_multihop_entity.jsonl | PASS |
| T5.3 | 命名硬规则（全小写、下划线、无空格/破折号/中文） | 全部符合 | 符合 | PASS |
| T5.4 | table1_stats.json 含 S5 全部关键块 | 20 个键齐备 | 缺失：无 | PASS |
| T5.5 | table1_stats.json 可解析且 md 版存在 | json 可解析 + table1_stats.md 非空 | json OK，md=有 | PASS |
| T5.5b | table1_stats 元信息取值 | language=hi；license=CC BY 4.0；repo=amazon-science/mintaka；download_date=2026-12-27 等 | hi / CC BY 4.0 / https://github.com/amazon-science/mintaka / 2026-12-27 | PASS |
| T5.6 | complexity_types 实测 9 类 | 三个划分各 9 类 | train=9类; dev=9类; test=9类 | PASS |
| T5.7 | 唯一起始实体数 519/98/192 | 519 / 98 / 192 | 519 / 98 / 192（stats={'train': 519, 'dev': 98, 'test': 192}） | PASS |
| T5.8 | results/excluded_missing_answer.jsonl 51 行、分划分 40/2/9 | 51 行（train 40 / dev 2 / test 9） | 51 行（train 40 / dev 2 / test 9） | PASS |
| T5.9 | excluded_missing_answer 每条含 split/qid/category | 全部含三键 | 符合 | PASS |
| T5.10 | 缺失答案清单 qid 与独立复算一致 | 51 条且集合相同 | 51 条，相同 | PASS |
| T5.11 | data/README.md 四要素（来源/许可/下载日期/SHA256）+ 筛选规则 + 筛后条数 | 来源、许可、下载日期、SHA256、筛选规则、筛后条数 齐备 | 来源=有, 许可=有, 下载日期=有, SHA256=有, 筛选规则=有, 筛后条数=有 | PASS |
| T5.12 | data/README.md 不含个人绝对路径 | 不含 home 或临时目录绝对路径 | home 出现 0 次，临时目录前缀出现 0 次 | PASS |

### 4.1 可复现与负向用例

| ID | 用例 | 操作 | 预期 | 实际 | 结果 |
|---|---|---|---|---|---|
| R1 | 同目录二次重跑哈希一致 | 在 `run1` 再次执行 `bash scripts/run_node2_pipeline.sh` | 7 个产出文件 SHA256 不变 | `diff run1_hashes.txt run2_hashes.txt` 无差异 | PASS |
| R2 | 全新副本重跑哈希一致 | 新建 `<TMP>/n2t/run2`（仅 src/scripts/reports/raw），全量跑 | 产物 SHA256 与 run1 相同 | diff 无差异 | PASS |
| R3 | 全新下载（无缓存） | `<TMP>/n2t/dl0` 无 raw、无 manifest，全量下载后重算 | 4 文件 SHA256 = 基准；产物哈希与 run1 相同 | `sha256sum -c` 4/4 OK；`SHA256SUMS` 与工作根逐行一致；产物 diff 无差异 | PASS |
| R4 | 与工作根产物一致性 | 比对 `<TMP>/n2t/run1` 与 `<WORK>` 的 7 个产出文件 | SHA256 全同；`table1_stats.json` 除 `generated_at` 外全等 | 7/7 同哈希；`stats` 除时间戳全等；`table1_stats.md`/`data/README.md` 除生成时间外一致 | PASS |
| N1 | 篡改 raw → 筛选自检失败 | `neg1`：从 `mintaka_train.json` 删除 1 条（id `7d4531cc`，14000→13999），直跑筛选 | 非零退出 + 不写产物 | 退出码 1，报 2 条断言失败，`data/processed/ids`、`results` 为空（零文件） | PASS |
| N2 | 篡改 raw + 断网 → 下载失败 | `neg2`：`mintaka_dev.json` 追加 1 字节，代理指向 `127.0.0.1:9` | 非零退出 + 无半截文件 + 不改写原文件 | 退出码 1，重试 3 次后抛错；无 `.part`/`.tmp`；篡改文件与 manifest 哈希未变 | PASS |
| N3 | 篡改后联网重跑 → 下载层自愈 | `neg3`：`mintaka_test.json` 追加 1 字节，网络正常，跑完整入口 | 下载层按 manifest 哈希重抓，产物回到基准 | 仅 test 重下载；文件哈希恢复 `d2c94a73…`；产物哈希与 run1 一致 | PASS |
| N4 | 入口包装退出码传递 | `neg2` 内改跑 `bash scripts/run_node2_pipeline.sh`（断网） | 非零退出，且不进入筛选阶段 | 退出码 1；`data/processed`、`results` 目录未创建 | PASS |

---

## 5. 关键实测数字（可直接引用于论文表 1）

### 5.1 筛选瀑布（六步，逐级取交集）

| 步 | 条件 | train | dev | test |
|---|---|---|---|---|
| total | 官方划分原样 | 14,000 | 2,000 | 4,000 |
| cond1_hi | `translations.hi` 非空 | 14,000 | 2,000 | 4,000 |
| cond2_multihop | `complexityType == multihop` | 1,400 | 200 | 400 |
| cond3_entity | `answer.answerType == entity` | 814 | 101 | 229 |
| cond4_question_entity_qid | `questionEntity` 含 entity+QID | 812 | 100 | 229 |
| cond5_answer_qid | `answer.answer` 含 QID（最终） | **772** | **98** | **220** |

### 5.2 排除原因（首次失败互斥归因，6 码）

| 原因码 | train | dev | test |
|---|---|---|---|
| `missing_hi_translation` | 0 | 0 | 0 |
| `not_multihop` | 12,600 | 1,800 | 3,600 |
| `non_entity_answer` | 586 | 99 | 171 |
| `no_question_entity_qid` | 2 | 1 | 0 |
| `missing_gold_answer` | 40 | 2 | 9 |
| `no_answer_qid` | 0 | 0 | 0 |
| 合计 + 保留 | 13,228 + 772 = 14,000 | 1,902 + 98 = 2,000 | 3,780 + 220 = 4,000 |

### 5.3 规模、id 与字段收窄

- 筛选后条数：772 / 98 / 220，合计 1,090；唯一起始实体：519 / 98 / 192。
- id：分划分唯一=真；筛选后交集 0/0/0；原始并集 20,000 = 各划分之和；筛选后并集 1,090。
- `gold_entities` 个数分布（含重复）：train `{"1":594,"2":155,"3":21,"4":2}`、dev `{"1":73,"2":21,"3":3,"4":1}`、test `{"1":172,"2":42,"3":5,"4":1}`；含重复 QID 的样本 6 / 1 / 2（与 plan_spec S2.2 第 1 条一致）。
- 字段收窄受影响条数：非 QID 实体被剔除的样本 train 7 / dev 0 / test 2（元素级 8 / 0 / 2），非 QID 答案剔除 0 / 0 / 0。
- 答案 QID 个数分布：train `{"1":741,"2":25,"3":6}`、dev `{"1":92,"2":6}`、test `{"1":211,"2":7,"3":2}`。
- 类别分布（movies/music/sports/books/geography/politics/videogames/history）：train 58/52/118/99/108/120/108/109，dev 4/5/14/12/16/17/14/16，test 15/13/34/26/33/41/31/27；各划分合计 = 条数。
- 印地语答案标签覆盖（至少一个答案带 hi）：train 414/772、dev 55/98、test 107/220；标签级缺失 train 378/809、dev 47/104、test 122/231。
- `complexity_types` 三划分各 9 类（dev：comparative/count/difference/generic/intersection/multihop/ordinal/superlative/yesno 各 200，generic 400…实测以脚本为准）。
- 兜底：`fallback_applied=false`，`fallback_reason="test=220 >= 150"`。

### 5.4 产物哈希（4 次独立运行一致，且与工作根相同）

| 文件 | SHA256 |
|---|---|
| `data/processed/mintaka_train_hi_multihop_entity.jsonl` | `017e180a29dc620994deac9cfc3ede3408ad983d65d9fad685d37c9eda2022ca` |
| `data/processed/mintaka_dev_hi_multihop_entity.jsonl` | `5f4e0a138ec4e49869e8fec8e413c1a1c3415c83968379101c51391bb4297f26` |
| `data/processed/mintaka_test_hi_multihop_entity.jsonl` | `bc54b0ff9a5178336fbf3464c382c7c6251dced6f4b6aa9885d6b68b938ad282` |
| `data/processed/ids/train_ids.txt` | `1f68de9b6d44d813a0e5e81cab37b5e64d8410e371ac88637d630d5918f96ad3` |
| `data/processed/ids/dev_ids.txt` | `eb585ca9e7c1b7422af2a5842e0bee7de5b72f52b9e79f410d62f6d4dc869730` |
| `data/processed/ids/test_ids.txt` | `7279cc7ee0dd835d9e07a1ec31cb3fe9c463d8929c1163759a6308c36515db57` |
| `results/excluded_missing_answer.jsonl` | `97552e5917a1e74d9ece3ff70e0f4c45ed06faa64e6831030c091cfad98c9188` |

原始数据 SHA256（与 `SHA256SUMS` 及 `reports/download_manifest.json` 三方一致）：

| 文件 | SHA256 |
|---|---|
| `mintaka_train.json` | `c417cdb0631ae075…`（33,642,833 bytes） |
| `mintaka_dev.json` | `2970c155e656d3d8…`（4,864,482 bytes） |
| `mintaka_test.json` | `d2c94a7363d6374c…`（9,607,585 bytes） |
| `evaluate.py` | `383e470ebe2cd37a…`（8,009 bytes） |

---

## 6. 失败定位

**无失败用例**，因此无缺陷定位项。

需说明一次**过程中被判为失败、经复核判定为验证脚本自身口径过严**的项，避免后续误读：

| 项 | 情况 | 复核结论 |
|---|---|---|
| T3.15 初版 | 初版断言"`answer_labels.hi` 必须为天城文或 null"，实测 7 条为拉丁字母（如 `train/790659b8/Q128309 = "drums"`、`train/35170ec9/Q182642 = "John Glenn"`、`test/8928be77/Q1722406 = "receptionist"`） | 非产物缺陷：Mintaka 官方 `label.hi` 本身对专有名词/外来词就回填拉丁字母，plan_spec S2.2 要求"原样取用、不改写"，脚本逐条与原始值相同。已将断言改为"与原始 label 逐条一致（不改写）"并保留为观察项 T3.16 → PASS |

---

## 7. 观察与建议（不阻断验收）

1. **篡改 raw 在联网时会被下载层自愈**（N3 实测：仅重下被篡改文件，产物回到基准）。含义是"篡改输入 → 筛选失败"的负向用例不能走完整入口，必须直跑 `src/data/filter_mintaka.py` 或断网（本次 N1/N2 分别覆盖）；节点 3 回归脚本应按此设计，否则会误判为"负向用例不生效"。
2. **下载失败路径直接抛 Python traceback**（`src/data/download_mintaka.py:73`）。退出码与"不写半截文件"都正确，但日志可读性差；建议后续改为捕获后单行报错（低优先级，不影响验收）。
3. **`results/excluded_missing_answer.jsonl` 实际含 6 个字段**（额外 `answer_type`、`answer_raw`、`question_en`），plan_spec S5 只要求 `{split, qid, category}`。多出字段便于失败分析、不违反要求，但建议技术负责人在计划书 v1.2 同步措辞，避免"清单字段"与论文描述不一致。
4. **S8-8 路径归位已落实**：脚本在 `src/data/`、表格在 `results/table1_stats.{json,md}`，`reports/` 仅剩 `download_manifest.json`。但 `docs/02_今日任务单.md` 节点 2 段仍写"`reports/table1_stats.*`"（旧路径），建议更新文档以免交付清单对不上。
5. **本次未覆盖项（超出本次授权范围，不构成失败）**：plan_spec S6-2 的 20 条人工过目抽查、S6-3 天城文 PDF 字体嵌入、S6-6 `data/smoke/dev_smoke20.jsonl`、S6-5 预测入口"传 answer 字段即抛错"的单测——分别属于抽查/文档/节点 5 范畴，本次仅验证到"字段在数据层已分离（`answer_qids`/`answer_labels` 与输入字段物理分开）"。

---

## 8. 复现步骤

```bash
# 1) 干净副本（复用 raw 缓存，避免重复下载）
rm -rf <TMP>/n2t/run1 && mkdir -p <TMP>/n2t/run1/data/raw
cd <WORK>
cp -r src scripts reports <TMP>/n2t/run1/
cp -r data/raw/mintaka <TMP>/n2t/run1/data/raw/

# 2) 执行节点 2 入口
cd <TMP>/n2t/run1 && bash scripts/run_node2_pipeline.sh   # 期望 exit 0，strict_counts: 772 / 98 / 220

# 3) 逐项复核（哈希 / 产物 / 复算）
cd data/raw/mintaka && sha256sum -c SHA256SUMS
sha256sum data/processed/*.jsonl data/processed/ids/*.txt results/excluded_missing_answer.jsonl
wc -l data/processed/*.jsonl results/excluded_missing_answer.jsonl   # 772 / 98 / 220 / 51

# 4) 负向用例（必须在断网或直跑筛选脚本的前提下，避免下载层自愈）
cp -r <TMP>/n2t/run1 <TMP>/n2t/neg1
python3 - <<'PY'
import json
p='<TMP>/n2t/neg1/data/raw/mintaka/mintaka_train.json'
d=json.load(open(p,encoding='utf-8')); json.dump(d[:-1],open(p,'w',encoding='utf-8'),ensure_ascii=False)
PY
cd <TMP>/n2t/neg1 && python3 src/data/filter_mintaka.py   # 期望 exit 1 且 data/processed、results 无产物
```

---

## 附录 A　独立复算方法（为什么结论可信）

- 验证脚本 `tests/node2_verify.py`（= `<TMP>/n2t/verify.py`）**不 import、不复用被测脚本任何函数**，按 plan_spec S1 的判定表达式重写五条件（含"`answer.answer` 元素不保证是 dict"的 `isinstance` 判定、"`answer.answer` 为 null/空"与"非空但无 QID"的拆分支），从原始 JSON 独立重算：
  - 六步漏斗各级计数（逐级取交集）；
  - 6 个原因码的首次失败互斥归因；
  - `gold_entities`（保序、重复保留）、`answer_qids`（仅 Q 开头）、`answer_labels`（键序 = `answer_qids`）；
  - `missing_gold_answer` 的 51 条 `(split, qid)` 集合；
  - 三划分 id 集合、交集、并集（原始 20,000 / 筛选后 1,090）。
- 被测产物与独立复算结果逐条比对（1090 条 × 多字段全量比对，非抽样），因此"条数对"不是唯一证据，"每一条内容都对"也已验证。
- 复现性用 4 个互不影响的目录交叉验证，并与工作根现有产物逐字节对比，排除"只有在某台机器/某次运行才对"的可能。
