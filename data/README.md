# data 目录说明

本目录存放 Mintaka 原始数据与节点 2 的筛选产物。**所有文件由脚本生成，不要手工编辑**；条数与哈希重跑 `python3 src/data/filter_mintaka.py` 后会自动刷新。

## 来源与许可

- 数据集：Mintaka (Sen, Aji & Saffari, COLING 2022)
- 仓库：https://github.com/amazon-science/mintaka（原 `amazon-research/mintaka` 已 301 迁移，脚本指向新地址）
- 许可：CC BY 4.0；论文需引用 Sen, P., Aji, A. F., & Saffari, A. (2022). Mintaka: A Complex, Natural, and Multilingual Dataset for End-to-End Question Answering. COLING 2022, pp. 1604–1619.
- 下载日期：2026-12-27；评价脚本 `evaluate.py` 同为官方原文件

## 原始数据（只读，不改写）

| 文件 | 字节数 | SHA256 |
| --- | --- | --- |
| `raw/mintaka/mintaka_train.json` | 33,642,833 | `c417cdb0631ae075ff366ec814a7c09bf8542c3aeb0d2a5483e33c7a50f1dff7` |
| `raw/mintaka/mintaka_dev.json` | 4,864,482 | `2970c155e656d3d869afa79137c67ba7b6c07ec17c40cdd0ffc4eacf00488148` |
| `raw/mintaka/mintaka_test.json` | 9,607,585 | `d2c94a7363d6374c67dacec3bd0ff26ab47c974d9fc5d85de91b555a89163221` |
| `raw/mintaka/evaluate.py` | - | `383e470ebe2cd37ad19d4ecd09991c413249a5c0d928c60f7cc6b9e6d094369b` |

校验：`cd data/raw/mintaka && sha256sum -c SHA256SUMS`

## 筛选规则（计划书 §3.2 五条件，官方划分不动）

1. `translations.hi` 非空；2. `complexityType == "multihop"`；3. `answer.answerType == "entity"`；4. `questionEntity` 含 entityType=entity 且 name 以 Q 开头的元素；5. `answer.answer` 含 name 以 Q 开头的元素。不按 category 再筛，不按答案是否有印地语标签筛。

字段（plan_spec S2.2）：`qid`、`question_hi`（NFC）、`question_en`（仅调试）、`gold_entities`（以 Q 开头的 name，**保序、重复保留**，去重由建图侧按集合处理）、`answer_qids`（以 Q 开头的 name，保序、不去重，金标准）、`answer_labels`（dict，键序列与 `answer_qids` 一致）、`category`、`complexity`、`split`。**测试时只能把 `qid + question_hi + gold_entities` 交给系统**，`answer_qids`/`answer_labels` 属金标准，不得进入建图、检索或特征。

## 筛后条数

| 划分 | 官方条数 | 筛选后 | 唯一起始实体 | 文件 |
| --- | --- | --- | --- | --- |
| train | 14,000 | 772 | 519 | `processed/mintaka_train_hi_multihop_entity.jsonl` |
| dev | 2,000 | 98 | 98 | `processed/mintaka_dev_hi_multihop_entity.jsonl` |
| test | 4,000 | 220 | 192 | `processed/mintaka_test_hi_multihop_entity.jsonl` |
| 合计 | 20,000 | 1,090 | - | - |

唯一起始实体按集合去重计数；JSONL 内 `gold_entities` 保留原始重复（含义见上）。

- 因官方金标准答案缺失（`answer.answer` 为 null/空）被排除：train 40 / dev 2 / test 9，清单见 `results/excluded_missing_answer.jsonl`。
- 兜底规则：`fallback_applied = false`（test=220 >= 150）。

## 目录结构

```text
data/
├── README.md                                  本文件（脚本生成）
├── raw/mintaka/                               官方原文件 + SHA256SUMS，只读
└── processed/
    ├── mintaka_{train,dev,test}_hi_multihop_entity.jsonl   筛选结果
    └── ids/{train,dev,test}_ids.txt            升序 qid 清单，用于泄漏核对
```

统计与论文表 1 的唯一数据源：`results/table1_stats.json`（可读版 `results/table1_stats.md`；缺失答案清单 `results/excluded_missing_answer.jsonl`）。
