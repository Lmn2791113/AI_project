# 表 1 数据集统计（Mintaka 印地语多跳实体子集）

- 生成时间：2026-12-27T01:50:16+08:00（Asia/Shanghai）
- 生成脚本：`src/data/filter_mintaka.py`；本文件由脚本生成，所有数字均为计算值，无手工填写
- 计数来源：`results/table1_stats.json`（同一数据源）；依据：计划书 v1.1 §3.1/§3.2/§3.4/§7.3；docs/plan_spec.md S1/S2.2/S5
- 落盘顺序：先在内存完成筛选、统计与全部断言，校验通过后才写临时文件并原子替换（审查 N4）

## 1. 数据集元信息

| 项 | 值 |
| --- | --- |
| 目标语言 | 印地语（hi），问题文本取 `translations.hi`（NFC 规范化 + 首尾空白压缩） |
| 数据集 | Mintaka (Sen, Aji & Saffari, COLING 2022) |
| 许可 | CC BY 4.0 |
| 官方仓库 | https://github.com/amazon-science/mintaka（由 `amazon-research/mintaka` 301 迁移） |
| 下载日期 | 2026-12-27 |
| 筛选规则 | 计划书 §3.2 五条件；不按 category 再筛；不按答案是否有印地语标签筛 |

| 原始文件 | 字节数 | SHA256 |
| --- | --- | --- |
| `mintaka_train.json` | 33,642,833 | `c417cdb0631ae075ff366ec814a7c09bf8542c3aeb0d2a5483e33c7a50f1dff7` |
| `mintaka_dev.json` | 4,864,482 | `2970c155e656d3d869afa79137c67ba7b6c07ec17c40cdd0ffc4eacf00488148` |
| `mintaka_test.json` | 9,607,585 | `d2c94a7363d6374c67dacec3bd0ff26ab47c974d9fc5d85de91b555a89163221` |
| `evaluate.py` | - | `383e470ebe2cd37ad19d4ecd09991c413249a5c0d928c60f7cc6b9e6d094369b` |

## 2. 官方划分（筛选前）

| 划分 | 原始条数 |
| --- | --- |
| train | 14,000 |
| dev | 2,000 |
| test | 4,000 |
| 合计 | 20,000 |

## 3. complexityType 实测清单

| complexityType | train | dev | test | 合计 |
| --- | --- | --- | --- | --- |
| comparative | 1,400 | 200 | 400 | 2,000 |
| count | 1,400 | 200 | 400 | 2,000 |
| difference | 1,400 | 200 | 400 | 2,000 |
| generic | 2,800 | 400 | 800 | 4,000 |
| intersection | 1,400 | 200 | 400 | 2,000 |
| multihop | 1,400 | 200 | 400 | 2,000 |
| ordinal | 1,400 | 200 | 400 | 2,000 |
| superlative | 1,400 | 200 | 400 | 2,000 |
| yesno | 1,400 | 200 | 400 | 2,000 |
| **合计** | 14,000 | 2,000 | 4,000 | 20,000 |

实测共 **9 类**。计划书 §3.1 写“8 类”，但同表注明“类型数量与取值一律以脚本对三个划分 enumerate 的结果为准，若与 8 类不一致，以实测清单为准并在论文中说明”。本表按该条执行：论文表 1 写 9 类并引用本清单（plan_spec S8-1）。

## 4. 筛选瀑布（顺序固定、逐级取交集）

| 步骤 | 条件 | train | dev | test |
| --- | --- | --- | --- | --- |
| total | 输入（官方划分原样） | 14,000 | 2,000 | 4,000 |
| cond1_hi | 条件 1：translations.hi 非空 | 14,000 | 2,000 | 4,000 |
| cond2_multihop | 条件 2：complexityType == multihop | 1,400 | 200 | 400 |
| cond3_entity | 条件 3：answer.answerType == entity | 814 | 101 | 229 |
| cond4_question_entity_qid | 条件 4：questionEntity 含 entityType=entity 且以 Q 开头的 name | 812 | 100 | 229 |
| cond5_answer_qid | 条件 5：answer.answer 含以 Q 开头的 name（最终条数） | 772 | 98 | 220 |

## 5. 排除原因（按瀑布中“首次失败”归因，互斥；各行之和 + 筛后条数 = 输入条数）

原因码共 6 个，键名逐字取自 plan_spec S5（条件 5 的失败按 S5 拆为 `missing_gold_answer` 与 `no_answer_qid` 两支）；呈现顺序与执行顺序一致，条件 1→5。

| 原因码 | 对应条件 | train | dev | test | 合计 |
| --- | --- | --- | --- | --- | --- |
| `missing_hi_translation` | 条件 1：translations.hi 为空 | 0 | 0 | 0 | 0 |
| `not_multihop` | 条件 2：complexityType != multihop | 12,600 | 1,800 | 3,600 | 18,000 |
| `non_entity_answer` | 条件 3：answer.answerType != entity | 586 | 99 | 171 | 856 |
| `no_question_entity_qid` | 条件 4：questionEntity 无 entityType=entity 且以 Q 开头的 name | 2 | 1 | 0 | 3 |
| `missing_gold_answer` | 条件 5a：answer.answer 为 null 或空列表（官方金标准缺失） | 40 | 2 | 9 | 51 |
| `no_answer_qid` | 条件 5b：answer.answer 非空但没有以 Q 开头的 name | 0 | 0 | 0 | 0 |
| **保留** | 通过全部五条件 | **772** | **98** | **220** | **1,090** |

说明（M1）：`missing_gold_answer` 指 `answer.answer` 为 null 或空列表（严格按此判定，不看元素类型），共 51 条（train 40 / dev 2 / test 9）；其中 **test 9 条因官方金标准答案缺失被排除、未计入评价分母**，清单见 `results/excluded_missing_answer.jsonl`。`no_answer_qid` 指答案列表非空但没有以 Q 开头的 name，两者性质不同，不得合并表述。

## 6. 筛选前后样本量与唯一起始实体

| 划分 | 筛选前 | 筛选后 | 保留率 | 唯一起始实体数 |
| --- | --- | --- | --- | --- |
| train | 14,000 | 772 | 5.51% | 519 |
| dev | 2,000 | 98 | 4.90% | 98 |
| test | 4,000 | 220 | 5.50% | 192 |

唯一起始实体数按集合去重计数（与 S2.2“由建图侧按集合处理”一致）；`gold_entities` 字段本身保留原始重复。

计划书记录值与本次计算值对照（计划书常量为字面量，计算值为脚本生成）：

| 指标 | 计划书记录值 | 本次计算值 | 差异 |
| --- | --- | --- | --- |
| dev multihop 条数 | 200 | 200 | +0 |
| dev 严格筛选条数 | 98 | 98 | +0 |

## 7. 类别分布（筛选后，8 类全列，缺失写 0）

| category | train | dev | test | 合计 |
| --- | --- | --- | --- | --- |
| movies | 58 | 4 | 15 | 77 |
| music | 52 | 5 | 13 | 70 |
| sports | 118 | 14 | 34 | 166 |
| books | 99 | 12 | 26 | 137 |
| geography | 108 | 16 | 33 | 157 |
| politics | 120 | 17 | 41 | 178 |
| videogames | 108 | 14 | 31 | 153 |
| history | 109 | 16 | 27 | 152 |
| **合计** | 772 | 98 | 220 | 1,090 |

## 8. 答案 QID 数量分布 / 起始实体数量分布

| answer_qids 个数 | train | dev | test |
| --- | --- | --- | --- |
| 1 | 741 | 92 | 211 |
| 2 | 25 | 6 | 7 |
| 3 | 6 | 0 | 2 |

起始实体个数分布（`gold_entities` 实际写入值，含原始重复；S2.2 要求“重复 QID 保留原样”）：

| gold_entities 个数（含重复） | train | dev | test |
| --- | --- | --- | --- |
| 1 | 594 | 73 | 172 |
| 2 | 155 | 21 | 42 |
| 3 | 21 | 3 | 5 |
| 4 | 2 | 1 | 1 |

同口径去重后的参考分布（仅供参考，**不是**字段实际内容）：

| gold_entities 个数（去重后） | train | dev | test |
| --- | --- | --- | --- |
| 1 | 599 | 74 | 173 |
| 2 | 151 | 20 | 42 |
| 3 | 20 | 3 | 4 |
| 4 | 2 | 1 | 1 |

## 9. 兜底规则、标签可得性与泄漏核对

- 兜底规则（§3.2，test < 150 才放宽一次）：`fallback_applied = false`，依据 `test=220 >= 150`；官方划分未改动。
- 答案印地语标签覆盖（至少一个答案 QID 带 hi 标签的样本占比）：train 414/772（53.63%）、dev 55/98（56.12%）、test 107/220（48.64%）。按 §3.2 不据此筛样本，仅作“部分答案实体缺印地语标签”的局限说明。
- 标签级缺失：train 378/809（46.7%）、dev 47/104（45.2%）、test 122/231（52.8%）。
- id 泄漏核对：筛选后交集 train∩dev=0、train∩test=0、dev∩test=0；原始 20,000 条交集 train∩dev=0、train∩test=0、dev∩test=0；原始 id 并集 20,000 = 原始各划分之和 20,000 = 计划书官方总数 20,000；筛选后并集 1,090。

## 10. 字段契约与清洗流水账（S2.2 / M2 / N1）

| 项 | train | dev | test | 说明 |
| --- | --- | --- | --- | --- |
| 剔除非 QID entity 元素的样本数 | 7 | 0 | 2 | `gold_entities` 仅收 entityType=entity 且以 Q 开头的 name（M2） |
| 剔除的非 QID entity 元素数 | 8 | 0 | 2 | 同上，元素级计数 |
| 剔除的非 QID 答案元素数 | 0 | 0 | 0 | `answer_qids` 仅收 Q 开头的 name（M2）；当前为 0，留证 |
| **保留**重复起始实体 QID 的样本数 | 6 | 1 | 2 | S2.2 第 1 条：保序、重复不删，去重交给建图侧（N1） |
| 以 Q 开头但不匹配 `^Q\d+$` 的 name 数 | 0 | 0 | 0 | QID 判定按 S1 表达式只认前缀 Q；此列用于留证（N8） |
| 因 NFC/首尾空白清洗而改动的样本数 | 127 | 14 | 37 | 仅规范化与去首尾空白，不翻译、不改写（§4.2） |

字段契约（plan_spec S2.2）：`gold_entities` = `questionEntity` 中 entityType=entity 且 name 以 Q 开头的元素，**保序、重复 QID 保留原样**（去重由建图侧按集合处理）；`answer_qids` = `answer.answer[]` 中以 Q 开头的 name，**保序、不做人为去重**；`answer_labels` 为 dict，按同一顺序构造，键序列与 `answer_qids` 完全一致（若未来出现重复答案 QID，自检会因键数不匹配直接报错）。

条件 4 的判定表达式采用 plan_spec S1 的写法（同一元素既 `entityType == "entity"` 又 `str(name).startswith("Q")`），计划书 §3.2 原句的“且”歧义由此固定，脚本不再提供宽松口径分支（原诊断分支对 `label=None`、`name=None` 的记录会高估可纳入条数，已删除）。

## 11. 自测（断言式；校验全部通过后才写产物，任一失败非零退出且不留中间态）

| 检查项 | 结果 |
| --- | --- |
| 三份 JSONL 行数 | 772 / 98 / 220（= 规格期望 772 / 98 / 220） |
| qid 分划分唯一 | 通过 |
| 字段名与顺序 = S2.2 | 通过 |
| 必填字段非空 | 通过 |
| complexity 全为 multihop、split 正确 | 通过 |
| answer_labels 键序列 = answer_qids | 通过 |
| gold_entities 全为 Q 开头的 name | 通过 |
| question_hi 全为 NFC | 通过 |
| 筛选后与原始 id 跨划分交集 = 0 | 通过 |
| 原始 id 并集 = 各划分之和 = 20,000（两条独立断言，N5） | 通过 |
| 排除原因互斥（之和 + 保留 = 输入） | 通过 |
| 写盘后回读：行数与 SHA256 与内存计算结果一致 | 通过 |

筛选后文件 SHA256：

| 文件 | SHA256 |
| --- | --- |
| `data/processed/mintaka_train_hi_multihop_entity.jsonl` | `017e180a29dc620994deac9cfc3ede3408ad983d65d9fad685d37c9eda2022ca` |
| `data/processed/ids/train_ids.txt` | `1f68de9b6d44d813a0e5e81cab37b5e64d8410e371ac88637d630d5918f96ad3` |
| `data/processed/mintaka_dev_hi_multihop_entity.jsonl` | `5f4e0a138ec4e49869e8fec8e413c1a1c3415c83968379101c51391bb4297f26` |
| `data/processed/ids/dev_ids.txt` | `eb585ca9e7c1b7422af2a5842e0bee7de5b72f52b9e79f410d62f6d4dc869730` |
| `data/processed/mintaka_test_hi_multihop_entity.jsonl` | `bc54b0ff9a5178336fbf3464c382c7c6251dced6f4b6aa9885d6b68b938ad282` |
| `data/processed/ids/test_ids.txt` | `7279cc7ee0dd835d9e07a1ec31cb3fe9c463d8929c1163759a6308c36515db57` |

## 12. 复现命令（在仓库根目录执行，不含个人绝对路径）

```bash
# 在仓库根目录执行
python3 src/data/download_mintaka.py   # 下载原始数据与 evaluate.py，写 reports/download_manifest.json
python3 src/data/filter_mintaka.py    # 五条件筛选 + 表 1 统计 + 自检（校验通过后才落盘）
# 或一次性运行：bash scripts/run_node2_pipeline.sh
```

依赖：Python 3.8+ 标准库即可，无第三方包。产物：`data/processed/*.jsonl`、`data/processed/ids/*.txt`、`results/table1_stats.{json,md}`、`results/excluded_missing_answer.jsonl`、`data/README.md`。
