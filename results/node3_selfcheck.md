# 节点 3 快照自检报告（v1.1.3）

- 生成时间：2026-12-27T16:30:35.890+08:00
- 结论：**68/68 项通过**（全部通过）
- 索引：`wikidata-dump-2026-11-23-git024e571` @ 2026-12-27T13:17:41.607+08:00
- 抓取窗口 fetch_window：2026-12-27T11:38:29.469+08:00 ~ 2026-12-27T14:51:03.373+08:00
- 装配窗口 assembly_window：2026-12-27T16:30:30.391+08:00 ~ 2026-12-27T16:30:35.680+08:00（**论文表 2 只引用 fetch_window**）

## 逐项结果

| # | 检查项 | 结果 | 证据 |
|---|---|---|---|
| 1 | dev 行数 == 98 | PASS | 98 |
| 2 | dev (split,qid) 唯一 | PASS | rows=98 unique=98 |
| 3 | dev qid 集合与 processed/ids 一致 | PASS | snapshot=98 processed=98 ids=98 |
| 4 | dev 记录顺序与 processed 一致 | PASS | 按 processed 顺序落盘 |
| 5 | dev seed_qid/seed_qids ⊆ gold_entities | PASS | 越界 0 条 |
| 6 | dev triples 全为 Q/P 形式 | PASS | 非法结构 0，非 Q/P 0，总边 158112 |
| 7 | dev 五字段（含 primary_response_sha256）+ 补充字段齐备 | PASS | 缺失 0 项 |
| 8 | dev failed 为空 | PASS | failed=0 条 |
| 9 | dev response_sha256s 与 seeds[] 展平一致、primary 对应主 seed | PASS | 不一致 0 条 |
| 10 | dev fetched_at=最早 / fetched_at_last=最晚（逐记录断言） | PASS | 98/98 条一致 |
| 11 | dev truncated_by 四分类自洽且总数=记录数 | PASS | {'rows': 12, 'neighbors': 1, 'both': 29, 'none': 56}（rows+neighbors+both+none=98） |
| 12 | dev truncated/neighbor_capped 与 seeds[] 实测一致 | PASS | truncated=41（行上限），neighbor_capped=30（邻居上限），口径不符 0 条 |
| 13 | test 行数 == 220 | PASS | 220 |
| 14 | test (split,qid) 唯一 | PASS | rows=220 unique=220 |
| 15 | test qid 集合与 processed/ids 一致 | PASS | snapshot=220 processed=220 ids=220 |
| 16 | test 记录顺序与 processed 一致 | PASS | 按 processed 顺序落盘 |
| 17 | test seed_qid/seed_qids ⊆ gold_entities | PASS | 越界 0 条 |
| 18 | test triples 全为 Q/P 形式 | PASS | 非法结构 0，非 Q/P 0，总边 356887 |
| 19 | test 五字段（含 primary_response_sha256）+ 补充字段齐备 | PASS | 缺失 0 项 |
| 20 | test failed 为空 | PASS | failed=0 条 |
| 21 | test response_sha256s 与 seeds[] 展平一致、primary 对应主 seed | PASS | 不一致 0 条 |
| 22 | test fetched_at=最早 / fetched_at_last=最晚（逐记录断言） | PASS | 220/220 条一致 |
| 23 | test truncated_by 四分类自洽且总数=记录数 | PASS | {'rows': 27, 'neighbors': 5, 'both': 67, 'none': 121}（rows+neighbors+both+none=220） |
| 24 | test truncated/neighbor_capped 与 seeds[] 实测一致 | PASS | truncated=94（行上限），neighbor_capped=72（邻居上限），口径不符 0 条 |
| 25 | train 行数 == 772 | PASS | 772 |
| 26 | train (split,qid) 唯一 | PASS | rows=772 unique=772 |
| 27 | train qid 集合与 processed/ids 一致 | PASS | snapshot=772 processed=772 ids=772 |
| 28 | train 记录顺序与 processed 一致 | PASS | 按 processed 顺序落盘 |
| 29 | train seed_qid/seed_qids ⊆ gold_entities | PASS | 越界 0 条 |
| 30 | train triples 全为 Q/P 形式 | PASS | 非法结构 0，非 Q/P 0，总边 1225835 |
| 31 | train 五字段（含 primary_response_sha256）+ 补充字段齐备 | PASS | 缺失 0 项 |
| 32 | train failed 为空 | PASS | failed=0 条 |
| 33 | train response_sha256s 与 seeds[] 展平一致、primary 对应主 seed | PASS | 不一致 0 条 |
| 34 | train fetched_at=最早 / fetched_at_last=最晚（逐记录断言） | PASS | 772/772 条一致 |
| 35 | train truncated_by 四分类自洽且总数=记录数 | PASS | {'rows': 82, 'neighbors': 12, 'both': 250, 'none': 428}（rows+neighbors+both+none=772） |
| 36 | train truncated/neighbor_capped 与 seeds[] 实测一致 | PASS | truncated=332（行上限），neighbor_capped=262（邻居上限），口径不符 0 条 |
| 37 | 三划分合计 == 1090 | PASS | 1090 |
| 38 | 三划分 qid 两两交集为 0 | PASS | (0, 0, 0) |
| 39 | 三划分 qid 并集 == 1090 | PASS | 1090 |
| 40 | 行上限截断记录数 == 467/1090（M4 基准） | PASS | 467（分划分 [41, 94, 332]） |
| 41 | N2 截断四分类计数 == both 346 / rows 121 / neighbors 18 / none 605 | PASS | {'rows': 121, 'neighbors': 18, 'both': 346, 'none': 605}；rows+both=467，neighbors+both=364 |
| 42 | manifest 顶层字段齐备（含 fetch_window / assembly_window） | PASS | 缺失 [] |
| 43 | manifest.source 字段齐备（M3 口径） | PASS | 缺失 [] |
| 44 | manifest source.endpoint / spec_endpoint 正确 | PASS | https://qlever.dev/api/wikidata | https://qlever.cs.uni-freiburg.de/api/wikidata |
| 45 | manifest index_id / index_description / index_observed_at / stats_url 非空 | PASS | wikidata-dump-2026-11-23-git024e571 @ 2026-12-27T13:17:41.607+08:00 |
| 46 | M1 分划分 fetch_window/started_at/finished_at 取真实抓取时间 | PASS | dev: 2026-12-27T11:38:29.469+08:00~2026-12-27T12:04:51.686+08:00 一致=True；test: 2026-12-27T11:41:21.078+08:00~2026-12-27T12:47:43.953+08:00 一致=True；train: 2026-12-27T11:40:02.038+08:00~2026-12-27T14:51:03.373+08:00 一致=True |
| 47 | M1 总体 fetch_window 为三划分 min/max | PASS | {'first': '2026-12-27T11:38:29.469+08:00', 'last': '2026-12-27T14:51:03.373+08:00'} vs 2026-12-27T11:38:29.469+08:00~2026-12-27T14:51:03.373+08:00 |
| 48 | M1 assembly_window 独立记录且不早于 fetch_window | PASS | fetch=2026-12-27T11:38:29.469+08:00~2026-12-27T14:51:03.373+08:00；assembly=2026-12-27T16:30:30.391+08:00~2026-12-27T16:30:35.680+08:00 |
| 49 | manifest 各划分 records+failed==expected 且 SHA256 与文件一致 | PASS | dev: records=98 failed=0 sha_match=True；test: records=220 failed=0 sha_match=True；train: records=772 failed=0 sha_match=True |
| 50 | R1 manifest 顶层 truncated_records == splits[].truncation 汇总（含 total 467） | PASS | {'dev': 41, 'test': 94, 'train': 332, 'total': 467} |
| 51 | R1 manifest 顶层 truncated_by 四分类 == 各划分之和 == 346/121/18/605 | PASS | {'both': 346, 'rows': 121, 'neighbors': 18, 'none': 605}（和=1090） |
| 52 | N2 manifest splits[].truncation 四分类与实测一致 | PASS | manifest=[{'rows': 12, 'neighbors': 1, 'both': 29, 'none': 56, 'total_records': 98, 'truncated_records': 41, 'any_truncated': 42}, {'rows': 27, 'neighbors': 5, 'both': 67, 'none': 121, 'total_records': 220, 'truncated_records': 94, 'any_truncated': 99}, {'rows': 82, 'neighbors': 12, 'both': 250, 'none': 428, 'total_records': 772, 'truncated_records': 332, 'any_truncated': 344}] |
| 53 | N2 命名与 S4 对齐：fetch_window / splits[].assembly_window / params.hop2_order_by=false | PASS | hop2_order_by=False |
| 54 | M4 manifest 分划分 truncated_records 与实测一致 | PASS | [41, 94, 332]；neighbor_capped=[30, 72, 262] |
| 55 | manifest status=complete | PASS | complete |
| 56 | manifest totals.records == 1090 且 failed == 0 | PASS | records=1090 failed=0 |
| 57 | manifest totals 区分累计与本轮 | PASS | 累计 requests=1683，本轮=0 |
| 58 | N3 labels.jsonl 元数据：sha256 / 条数 / 生成时间窗与文件一致 | PASS | sha256=f2de3adf6196030d… records=60000 window={'first': '2026-12-27T11:39:30.695+08:00', 'last': '2026-12-27T15:17:41.668+08:00'} |
| 59 | N3 manifest.labels_refresh_window 单列且晚于子图 fetch_window | PASS | labels=2026-12-27T14:51:03.460+08:00~2026-12-27T15:17:41.662+08:00；子图 fetch 结束=2026-12-27T14:51:03.373+08:00；fetched_this_run=0（仅指本轮装配新取标签：0） |
| 60 | manifest generated_by 含代码版本 | PASS | src/snapshot/fetch_subgraph.py@v1.1.3 (git unversioned) |
| 61 | 断网可读：三划分全部记录可构造非空 1—2 跳子图 | PASS | dev: 98/98；test: 220/220；train: 772/772 |
| 62 | 断网可读：加载快照并与 processed 样本 join 成功 | PASS | {"split": "dev", "qid": "6821b3e2", "question_hi": "Eat Pray Love में मुख्‍य किरदार निभाने वाली अभिनेत्री कहां क", "seed_qid": "Q304030", "seed_label": "Eat Pray Love", "label_lang": "en", "triples": 1904, "reachable_within_2hop": 1418, "answer_qids_not_used": true} |
| 63 | 请求间隔 >= 1.0s（全量 + 抽样 30 个） | PASS | 请求 1691 次，相邻间隔 min=1.0s median=1.729s，<1.0s 的 0 个 |
| 64 | fetch_log 每条含 endpoint / user_agent | PASS | 1708 行 |
| 65 | 答案 QID 未作为查询主体（种子/过滤主体）出现 | PASS | 作主体 0 条；为一跳邻居 144 条，其中进入 2 跳 VALUES 134 条，被邻居上限拦在查询外 10 条 |
| 66 | 同一 (seed, hop) 的查询文本跨记录/跨划分一致 | PASS | 共 1373 个 (seed,hop)，不一致 0 个 |
| 67 | triples 与缓存中各次成功响应边集/哈希一致 | PASS | 核对 1090 条，不一致 0 条 |
| 68 | dryrun 样例已移出正式目录 | PASS | data/snapshot/dryrun_sample.jsonl 不存在；样例见 results/node3_dryrun_sample.jsonl |

## 三划分概况

| 划分 | 记录 | 失败 | SHA256 | 大小 | fetch_window | hop 分布 | 不可达 | 行上限截断 | 邻居上限截断 | 平均边数 | 种子数 | 主标签 hi | 主标签仅 mul | 无标签 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev | 98 | 0 | `b977c3dcf93a4c18fcfc0f61c379c303aea73718e5a69e48dc8f6aae27aae2d5` | 5.30 MB | 11:38:29~12:04:51 | {'0': 0, '1': 0, '2': 98} | 0 | 41 | 30 | 1613.4 | 98 | 67 | 2 | 0 |
| test | 220 | 0 | `b1c188028fb9ebc912cb120d487c5b74efefbd790d358818648e92262224e6c1` | 11.88 MB | 11:41:21~12:47:43 | {'0': 0, '1': 0, '2': 220} | 0 | 94 | 72 | 1622.2 | 192 | 162 | 4 | 0 |
| train | 772 | 0 | `c5e57a6c5610363203808c5e3c1f5cacfff7e513155e03c7d1fb5fa14b576162` | 41.12 MB | 11:40:02~14:51:03 | {'0': 0, '1': 0, '2': 772} | 0 | 332 | 262 | 1587.9 | 519 | 549 | 19 | 0 |

## M4 截断口径与不确定性

- 行上限截断（truncated）：**467/1090**，分划分 {'dev': 41, 'test': 94, 'train': 332}
- 邻居上限截断（neighbor_capped）：{'dev': 30, 'test': 72, 'train': 262}
- 四分类 truncated_by：both 346 / rows 121 / neighbors 18 / none 605
- hop2 响应行数达到 HOP2_ROW_LIMIT=2000 记 truncated；参与展开的邻居数小于一键邻居总数记 neighbor_capped。2 跳查询无 ORDER BY，达到上限时返回子集取决于 QLever 执行计划与索引状态（索引 updated LIVE），故截断样本的子图不保证跨时间可复现；可复现的是 response_sha256s 对应的那几次响应。

## 答案 QID 审计

- 作为查询主体/过滤主体：0 条
- 答案实体是一跳邻居：144 条；其中进入 2 跳 VALUES 134 条，被邻居上限拦在查询外 10 条
- 答案实体只能由种子出边自然遍历到；任何查询的种子/过滤主体均不含答案 QID

## 断网可读

方法：socket 连接被禁用后仅用 data/snapshot/ 构造候选子图

| 划分 | 记录 | 非空子图 | 候选节点总数 | 平均候选 |
|---|---|---|---|---|
| dev | 98 | 98 | 99561 | 1015.9 |
| test | 220 | 220 | 236706 | 1075.9 |
| train | 772 | 772 | 818829 | 1060.7 |

join 示例：

```json
{
  "split": "dev",
  "qid": "6821b3e2",
  "question_hi": "Eat Pray Love में मुख्‍य किरदार निभाने वाली अभिनेत्री कहां क",
  "seed_qid": "Q304030",
  "seed_label": "Eat Pray Love",
  "label_lang": "en",
  "triples": 1904,
  "reachable_within_2hop": 1418,
  "answer_qids_not_used": true
}
```

## 请求间隔核验

- 日志请求数：1691
- 相邻起始间隔：最小 1.0s，中位 1.729s
- 小于 1.0s 的相邻对：0
- 固定种子抽样 30 个间隔（升序，前 5 个）：[1.0, 1.0, 1.0, 1.0, 1.0]
