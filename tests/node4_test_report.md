# 节点 4 离线快照独立验收测试报告

- 报告日期：初验 2026-12-27；复核 2026-12-27（X1/X2/X3 修复后第二次验收）
- 角色：测试工程师（只读工作根数据；全部运行在 `<TMP>` 副本，初验 `<TMP>/node4/`、复核 `<TMP>/node4b/`）
- 基准：`docs/plan_spec.md` v1.1.4（S3 / S4 / S7，含 X2 的 `index_id` 修订）、计划书 v1.1 §5.5 / §6.4-7、`reviews/node3_review.md`
- 被测对象：`data/snapshot/{dev,test,train}.jsonl`、`manifest.json`、`labels.jsonl`、`failed_*.jsonl`、`fetch_log.jsonl`、`data/snapshot/cache/`
- 结论：**条件关闭，通过**。初验用例 35/35；复核 9 项（7 PASS + 1 WARN + 1 滚动）；独立审计 95 PASS + 1 WARN + 0 FAIL（96 项）；`verify_snapshot.py` 68/68（复核副本）；初验负向用例 3/3。X1、X2、X3 已关闭，X4 仍滚动（建议级），技术负责人补签后完成关闭。

---

## 1. 测试环境

| 项 | 值 |
|---|---|
| 操作系统 | Linux（团队沙箱），时区 Asia/Shanghai |
| Python | 3.13.5（标准库，无第三方依赖） |
| 工作根 | `<WORK>`（只读，未修改任何文件） |
| 初验副本 | `<TMP>/node4/base`（完整快照 + processed + ids + src + scripts + docs + raw SHA256SUMS） |
| 复核副本 | `<TMP>/node4b/base`（同上，取自 X1/X3 修复后的工作根） |
| 断网方式 | 容器内 `unshare -n` 返回 EPERM（`不允许的操作`），改用 Python `sitecustomize.py` 在 socket 层拒绝 `connect/connect_ex/create_connection/getaddrinfo`（抛 `OSError`，与客户端 `except` 匹配） |
| 断网金丝雀 | 初验 `URLError: node4 offline test: network disabled`；复核 `URLError: node4b offline test: network disabled`（确认断网生效） |
| 审计脚本 | 初验 `<TMP>/node4/audit.py`（96 条断言）；复核 `<TMP>/node4b/audit.py`（96 条，新增 X1/X2 断言，WARN 单列） |
| 日志/证据 | 初验 `<TMP>/node4/*`；复核 `<TMP>/node4b/{audit_base.json,verify_base.log,reasm_*.sha,reasm_run.log,negcache_run.log}` |

数据指纹（工作根实算；复核基线 `manifest` 已由 X1 更新，其余不变）：

| 文件 | SHA256 | 大小 / 行数 |
|---|---|---|
| `dev.jsonl` | `b977c3dcf93a4c18fcfc0f61c379c303aea73718e5a69e48dc8f6aae27aae2d5` | 5,297,421 B / 98 |
| `test.jsonl` | `b1c188028fb9ebc912cb120d487c5b74efefbd790d358818648e92262224e6c1` | 11,883,493 B / 220 |
| `train.jsonl` | `c5e57a6c5610363203808c5e3c1f5cacfff7e513155e03c7d1fb5fa14b576162` | 41,116,894 B / 772 |
| `manifest.json` | `39ff42e488f62e668e1b6687e00cec66a82d8aab20e1e74be24d876a46e93875` | 9,125 B（初验基线 `ade86963…` → 复核基线 `39ff42e4…`） |
| `labels.jsonl` | `f2de3adf6196030d8d6a5ba7273fd94e518f7d6540bdbcbb92d23e34b2c22054` | 14,100,838 B / 60,000 |
| `fetch_log.jsonl` | `ea66990a574b63c173f98002bfb66fa0e3d730ab81456765ef2dd625ef0c08b5` | 1,708 行（1,691 次非 stats 请求；复核前后不变） |

---

## 2. 用例与结果总览

| 编号 | 验收点 | 预期 | 实际 | 结果 |
|---|---|---|---|---|
| TC-4-01 | 三份 JSONL 行数 | 772 / 98 / 220，合计 1,090 | 772 / 98 / 220，合计 1,090 | PASS |
| TC-4-02 | qid 唯一性 | 划分内无重复；全局唯一 1,090 | 98/98、220/220、772/772；全局唯一 1,090 | PASS |
| TC-4-03 | qid 与 processed / ids 一致 | 三划分集合完全相等 | snapshot == processed == ids（98 / 220 / 772） | PASS |
| TC-4-04 | 记录顺序 | 与 processed 顺序一致 | 三划分顺序全部一致 | PASS |
| TC-4-05 | `seed_qid` / `seed_qids` ⊆ `gold_entities` | 0 条越界 | 0 条越界（1,090 条全查） | PASS |
| TC-4-06 | 7 个必填字段 | `seed_qid`、`seeds`、`triples`、`query`、`fetched_at`、`primary_response_sha256`、`response_sha256s` 全存在 | 0 项缺失 | PASS |
| TC-4-07 | 补充字段 | `qid/split/hop/http_status/attempts/latency_ms/result_rows/source/labels/truncated/truncated_by/neighbor_capped/unreachable` | 0 项缺失 | PASS |
| TC-4-08 | 字段类型与格式 | `fetched_at` 为带时区 ISO 8601；两个哈希为 64 位 hex；`seeds[]` 每响应含 `query/response_sha256/result_rows/fetched_at` | 0 项异常 | PASS |
| TC-4-09 | 响应哈希与 seeds 对应 | `response_sha256s` == `seeds[]` 按 hop1→hop2 展平；`primary_response_sha256` 属主 seed | 1,090/1,090 一致 | PASS |
| TC-4-10 | triples 全 Q/P | s=Q、p=P、o=Q，无 URI 前缀残留 | 1,740,834 条边，0 条非法 | PASS |
| TC-4-11 | hop 取值 | 1—2 | 全部 hop=2（={2}），且 hop=2 ⇔ 存在 hop2 响应 | PASS |
| TC-4-12 | `truncated_by` 四分类 | both 346 / rows 121 / neighbors 18 / none 605，和=1,090 | 完全一致，和=1,090 | PASS |
| TC-4-13 | 截断三口径 | `truncated` 41/94/332=467；`neighbor_capped` 364；`any_truncated` 485 | 467 / 364 / 485，逐划分自洽 | PASS |
| TC-4-14 | `unreachable` | 0 | 0/1,090 | PASS |
| TC-4-15 | manifest 状态与计数 | status=complete；records==expected==98/220/772；failed=0；合计 1,090 | 全部满足 | PASS |
| TC-4-16 | `fetch_window` | 记录真实 `fetched_at` 极值 11:38:29.469—14:51:03.373 | 与实算完全一致；分划分窗口亦一致 | PASS |
| TC-4-17 | `assembly_window` 分离（初验） | 独立记录且晚于抓取结束 | 15:30:08.977—15:30:13.822，晚于 14:51:03.373；复核后为 16:30:30.391—16:30:35.680（TC-4R-01..09） | PASS |
| TC-4-18 | `source` 六字段 | endpoint=qlever.dev、spec_endpoint、stats_url、index_id、index_description、index_observed_at | 六字段齐备且非空，取值见 §4.2 | PASS |
| TC-4-19 | manifest 截断汇总 | `truncated_records` 41/94/332=467；顶层 `truncated_by` 四分类；`splits[].truncation` 对账 | 全部一致 | PASS |
| TC-4-20 | labels 元数据 | sha256 / records=60,000 / window 与文件一致 | `f2de3adf…`、60,000、11:39:30.695—15:17:41.668 | PASS |
| TC-4-21 | `labels_refresh_window` | 14:51:03.460—15:17:41.662，287 次（晚于子图抓取） | 一致（278+9 两轮） | PASS |
| TC-4-22 | 文件 SHA256 与 manifest | dev/test/train 三个哈希双端一致，且等于任务给定值 | 三份完全一致（见 §1） | PASS |
| TC-4-23 | manifest 自身 SHA256（初验） | `ade86963…` | `ade869639594fcf8d16b7d76358666f4a1591ad1de9fb2155ca615ad9b74cda3`；复核新基线 `39ff42e4…`（TC-4R-02） | PASS |
| TC-4-24 | `data_version.processed_files` | 与 processed 三文件实算一致 | 三份一致 | PASS |
| TC-4-25 | `failed_*.jsonl` | 三个文件均空 | 3×0 字节 / 0 行 | PASS |
| TC-4-26 | fetch_log 限流 | 相邻请求起始间隔 ≥ 1.000 s | 1,691 次请求，min=1.000 s，中位 1.729 s，<1.0 s 的 0 个 | PASS |
| TC-4-27 | fetch_log UA/endpoint | 全部非空且固定 | 1,708 行全含；endpoint 唯一 `https://qlever.dev/api/wikidata`；UA 唯一 | PASS |
| TC-4-28 | 答案 QID 不作查询主体 | 0 条 | 0 条 | PASS |
| TC-4-29 | 答案 QID 邻居口径可复算 | 邻居 144 条、进入 2 跳 VALUES 134 条 | 144 / 134（另 10 条被 80 邻居上限挡在 VALUES 外） | PASS |
| TC-4-30 | 断网三划分子图非空 | 1,090/1,090 | dev 98/98、test 220/220、train 772/772 | PASS |
| TC-4-31 | 断网 join processed + smoke20 | 20/20 可加载 | 20/20（qid 全在 dev，问题/金标/种子/子图均可 join） | PASS |
| TC-4-32 | 断网运行 `verify_snapshot` | 全部通过 | 68/68，退出码 0 | PASS |
| TC-4-33 | 缓存重组装一致性 | 三份 JSONL 哈希不变 | 三份哈希逐字节不变（labels 亦不变） | PASS |
| TC-4-34 | 重组装副本再自检 | 全部通过 | 68/68，退出码 0 | PASS |
| TC-4-35 | 负向用例 | ≥2 个，verify 非零退出且不改写数据 | 3 个（删记录 / 篡改 manifest SHA / 篡改 triple），均退出 1，快照零写入 | PASS |

**初验通过率：35/35 = 100%**。复核轮 9 项：7 项 PASS、1 项 WARN（X2 `note` 措辞）、1 项滚动（X4）。复核独立审计 95 PASS + 1 WARN + 0 FAIL；`verify_snapshot.py` 初验与复核均 68/68。

---

## 3. 断网方式与有效性

- `unshare -n true` → `unshare: unshare failed: 不允许的操作`（容器无 CAP_SYS_ADMIN），无法使用网络命名空间。
- 采用 `PYTHONPATH=<TMP>/node4/offline` 注入 `sitecustomize.py`，在解释器启动时把 `socket.socket.connect`、`connect_ex`、`socket.create_connection`、`socket.getaddrinfo` 替换为抛 `OSError("node4 offline test: network disabled")`。
- 负向验证：同一环境下 `urllib.request.urlopen` 立即失败（`URLError`），说明审计、`verify_snapshot`、`fetch_subgraph` 的全部运行均在断网条件下完成。
- 该方式对被测代码是"真实失败"而非 mock：客户端原生的 `except (OSError…` 分支生效，行为与断网一致。

---

## 4. 关键独立复算

### 4.1 结构与截断

| 项 | dev | test | train | 合计 |
|---|---|---|---|---|
| 记录数 | 98 | 220 | 772 | 1,090 |
| 唯一种子 | 98 | 192 | 519 | 全局 687 |
| 唯一 qid | 98 | 220 | 772 | 1,090（两两交集 0/0/0） |
| 三元组边数 | 158,112 | 356,887 | 1,225,835 | 1,740,834 |
| 多 seed 记录 | 24 | 47 | 173 | 244 |
| `truncated`（行上限） | 41 | 94 | 332 | 467 |
| `neighbor_capped` | 30 | 72 | 262 | 364 |
| `any_truncated` | 42 | 99 | 344 | 485 |

四分类逐划分：dev `rows 12 / neighbors 1 / both 29 / none 56`；test `27 / 5 / 67 / 121`；train `82 / 12 / 250 / 428`；合计 `121 / 18 / 346 / 605`，和=1,090，与 manifest 顶层完全一致。`truncated` 与 `any(hop2.result_rows >= 2000)` 逐记录一致；`truncated + none`、`any_truncated + none` 均自洽。

### 4.2 manifest（初验 `ade86963…`；复核更新见 4.5 / 5）

| 块 | 实测 |
|---|---|
| status / created_at | `complete` / `2026-12-27T15:30:14.021+08:00` |
| fetch_window | `2026-12-27T11:38:29.469+08:00` — `2026-12-27T14:51:03.373+08:00` |
| assembly_window | `2026-12-27T15:30:08.977+08:00` — `2026-12-27T15:30:13.822+08:00` |
| 分划分 fetch_window | dev `11:38:29.469—12:04:51.686`；test `11:41:21.078—12:47:43.953`；train `11:40:02.038—14:51:03.373` |
| source.endpoint | `https://qlever.dev/api/wikidata` |
| source.spec_endpoint | `https://qlever.cs.uni-freiburg.de/api/wikidata` |
| source.stats_url | `https://qlever.dev/api/wikidata?cmd=stats` |
| source.index_id | `wikidata-dump-2026-11-23-git024e571` |
| source.index_description | Wikidata dump 2026-11-23（latest-all 2026-11-23 + latest-lexemes 2026-11-27），18,002,750,367 triples，`updated LIVE` |
| source.index_observed_at | `2026-12-27T13:17:41.607+08:00`（落在 fetch_window 内） |
| truncated_records | `{dev:41, test:94, train:332, total:467}` |
| truncated_by | `{both:346, rows:121, neighbors:18, none:605}` |
| totals | requests 1,683 / attempts 1,691 / retries 8 / http_429 2 / response_bytes 119,231,526 / records 1,090 / failed 0 |
| labels | sha256 `f2de3adf…`、records 60,000、bytes 14,100,838、window `11:39:30.695—15:17:41.668` |
| labels_refresh_window | `14:51:03.460—15:17:41.662`，requests 287（278+9） |
| params | qps=1、min_interval_s=1.0、max_retries=3、`hop2_order_by=false`（布尔） |

`data_version.processed_files` 三份哈希与 `data/processed/` 实算一致；三份 JSONL 文件哈希与 `splits[].sha256` 及任务给定值三方一致。

### 4.3 请求日志与答案口径

- `fetch_log.jsonl` 共 1,708 行，其中非 `index_stats` 请求 1,691 次；相邻起始间隔最小值 **1.000 s**，中位 1.729 s，<1.0 s 的 **0** 个；全部条目含 endpoint 与固定 UA，无缺项。
- 答案 QID 审计（用 `processed.answer_qids` 与 cache 的 1 跳边复算）：作为查询主体 **0** 条；答案为一跳邻居 **144** 条；进入 2 跳 `VALUES ?o1` **134** 条；被 80 邻居上限拦在查询外 **10** 条。与节点 3 审查报告口径一致，可复算。

### 4.4 断网加载与 smoke

| 划分 | 记录 | 非空子图 | 候选节点总数 | 平均候选 |
|---|---|---|---|---|
| dev | 98 | 98 | 99,561 | 1,015.9 |
| test | 220 | 220 | 236,706 | 1,075.9 |
| train | 772 | 772 | 818,829 | 1,060.7 |

仅读 `data/snapshot/` 构造 1—2 跳邻域，1,090/1,090 非空；与 `processed` join 成功（示例 dev `6821b3e2`：种子 Q304030，标签 `Eat Pray Love`@en，1,904 条边，2 跳可达 1,418 节点）。`data/smoke/dev_smoke20.jsonl` 20 条全部可加载：qid 均在 dev、`question_hi`/`gold_entities` 非空、快照记录三元组非空、种子 ⊆ 金标实体。

### 4.5 复核轮（X1 / X3 / X2，2026-12-27）

| 编号 | 复核项 | 预期 | 实际 | 结果 |
|---|---|---|---|---|
| TC-4R-01 | X1：manifest 版本 | `manifest_version=1.2.0` | `1.2.0` | PASS |
| TC-4R-02 | X1：manifest 新指纹 | `39ff42e4…` | `39ff42e488f62e668e1b6687e00cec66a82d8aab20e1e74be24d876a46e93875` | PASS |
| TC-4R-03 | X1：数据文件不变 | 三份 JSONL + labels 哈希不变 | `b977c3dc…` / `b1c18802…` / `c5e57a6c…` / `f2de3adf…` 全部不变 | PASS |
| TC-4R-04 | X1：自检 | 68/68 | 68/68，退出码 0（`verify_snapshot` 本身不断言版本号，版本由独立审计 B-2 覆盖） | PASS |
| TC-4R-05 | X3：全缓存离线入口 | 不调用 stats、fetch_log 不新增、三份哈希不变 | `bash scripts/run_node3_snapshot.sh --offline` 退出 0；`[index] offline：沿用…`、`[offline] 缓存完整`；fetch_log 1,708→1,708 行；JSONL/labels 哈希不变；manifest 仅装配时间戳变化，`index_num_triples_latest` 保留 `18004042837` | PASS |
| TC-4R-06 | X3：缓存不完整 | exit 3 且报缺失清单、不写产物 | 删除 `cache/seed_Q1028.json` 后脚本退出 **3**，输出 `[offline] 缓存缺少 1 个种子（例：['Q1028']）`；快照/日志哈希全部不变 | PASS |
| TC-4R-07 | X2：index_id 口径 | 不含三元组数、数量单列 | `index_id=wikidata-dump-2026-11-23-git024e571`；`index_num_triples=18002750367`、`index_num_triples_latest=18004042837`；S7.1 v1.1.4、S4 硬规则 2 已同步 | PASS |
| TC-4R-08 | X2：`note` 固定五要素 | 五项齐备 | 缺 `panel cross-checked at`、`triples count kept out of index_id` 两项固定措辞（WARN，文档级） | WARN |
| TC-4R-09 | X4：失败时零写入 | 可关闭诊断写入 | 仍写 `results/node3_selfcheck.{json,md}`，无 `--no-write` | 滚动 |

复核证据要点：

- 断网金丝雀在复核环境仍为 `URLError`；所有命令均在 `PYTHONPATH=<TMP>/node4b/offline` 下执行。
- 全缓存离线入口的 `fetch_log.jsonl` 行数与哈希均不变，说明没有发生任何请求（含 `?cmd=stats`）；`source.index_num_triples_latest` 与 `index_latest_observed_at` 不再被置空（对比初验 X3 现象已消失）。
- 缓存不完整用例在装配前即退出（`return 3`），`data/snapshot` 下 JSONL、manifest、labels、fetch_log 哈希全部不变。
- X2 的 `index_id` 与"三元组数单列"两条核心口径已与 S7.1 v1.1.4 一致；`note` 两项固定措辞缺失记为 WARN，不影响 manifest 机器可读字段与论文表 2 取数。

---

## 5. 缓存重组装一致性（用例 TC-4-33/34，复核更新）

方法：`cp -a <TMP>/node4b/base <TMP>/node4b/reasm` 后，断网执行官方入口的 `--offline` 路径：

```bash
PYTHONPATH=<TMP>/node4b/offline bash scripts/run_node3_snapshot.sh --offline
```

结果：687 个种子全部缓存命中，子图阶段 0 次请求、0 失败；标签 60,000 节点全部命中，`fetched_this_run=0`；脚本末尾自检 68/68。

| 文件 | 重组装前 | 重组装后 | 结论 |
|---|---|---|---|
| `dev.jsonl` | `b977c3dc…aae2d5` | `b977c3dc…aae2d5` | 不变 |
| `test.jsonl` | `b1c18802…24e6c1` | `b1c18802…24e6c1` | 不变 |
| `train.jsonl` | `c5e57a6c…b576162` | `c5e57a6c…b576162` | 不变 |
| `labels.jsonl` | `f2de3adf…c22054` | `f2de3adf…c22054` | 不变 |
| `fetch_log.jsonl` | `ea66990a…f0c08b5` | `ea66990a…f0c08b5` | 不变（0 新增请求） |
| `manifest.json` | `39ff42e4…e93875` | `62b0e96a…cb9fe58` | 变化（仅装配时间戳，见下） |

manifest 差异仅限 `assembly_window` / 各 `splits[].assembly_window` / `created_at`（重新装配的必然变化）；`source.index_num_triples_latest`、`source.index_latest_observed_at`、`params.offline`、`manifest_version` 均保持正确值，无字段降级。初验中"离线重跑把 latest 字段写 null、fetch_log 加 1 行"的现象在复核中**未再出现**（X3 关闭）。

---

## 6. 负向用例（用例 TC-4-35）

均在独立副本中施加篡改，再断网运行 `verify_snapshot.py`：

| 编号 | 篡改 | 退出码 | FAIL 项数 | 关键 FAIL | 快照文件被 verify 改写 | 新增文件 |
|---|---|---|---|---|---|---|
| N1 | 删除 `dev.jsonl` 第 1 行（98→97） | 1 | 14 | 行数 97、qid 集合 97≠98、合计 1,089 | 0（篡改前后哈希一致） | 0 |
| N2 | `manifest.splits.dev.sha256` 改为 64 个 `0` | 1 | 1 | SHA256 与文件不一致 | 0 | 0 |
| N3 | `train.jsonl` 首条首边谓语改为 `P999999` | 1 | 2 | 文件 SHA256 不一致；triples 与缓存响应边集不一致（1/1,090） | 0 | 0 |

补充证据：对每个副本，在"篡改后、运行 verify 前"与"运行 verify 后"分别对 `data/snapshot` 顶层文件取 SHA256 并比较，差异行均为 **0**，文件清单差异 **0**；`verify_snapshot` 只写既定的诊断输出 `results/node3_selfcheck.{json,md}`，不写任何快照数据或验收文档。

---

## 7. 文件级问题定位与关闭状态

初验**无失败用例**，复核**无 FAIL**（X2 `note` 为 WARN，X4 仍滚动）。偏差关闭情况如下：

| 编号 | 级别 | 位置 | 初验现象 | 复核结论 |
|---|---|---|---|---|
| X1 | 重要（文档级） | [fetch_subgraph.py:574](file://<WORK>/src/snapshot/fetch_subgraph.py#L574)；[plan_spec.md:182](file://<WORK>/docs/plan_spec.md#L182) | `manifest_version="1.1.0"`，S4 要求 `1.2.0` | **关闭**：版本 1.2.0，新哈希 `39ff42e4…`；三份 JSONL 与 labels 不变；68/68 |
| X2 | 建议（文档级） | [fetch_subgraph.py:580](file://<WORK>/src/snapshot/fetch_subgraph.py#L580)；`plan_spec.md` S7.1 v1.1.4 | `index_id` 缺 `-<triples>triples` 后缀 | **关闭（核心）**：`index_id` 不含三元组数，`index_num_triples`/`index_num_triples_latest` 单列，S7.1 与 S4 硬规则 2 已同步；残留 WARN：`source.note` 缺 `panel cross-checked at` 与 `triples count kept out of index_id` 两项固定措辞，S4 示例日期 `23.11.2026` 与 manifest ISO 日期 `2026-11-23` 写法不一（不影响机器可读字段） |
| X3 | 重要（工具行为） | [fetch_subgraph.py:647](file://<WORK>/src/snapshot/fetch_subgraph.py#L647)、[:845](file://<WORK>/src/snapshot/fetch_subgraph.py#L845) | 离线重组装仍尝试 stats，latest 字段被置空、日志加 1 行 | **关闭**：`--offline` 跳过 stats 与标签补抓；全缓存时 fetch_log 1,708→1,708、三份哈希不变、latest 字段保留；缺缓存 exit 3 并打印缺失清单且不写产物 |
| X4 | 建议（工具行为） | [verify_snapshot.py:546](file://<WORK>/src/snapshot/verify_snapshot.py#L546)、[:601](file://<WORK>/src/snapshot/verify_snapshot.py#L601) | 校验失败时仍写 `results/node3_selfcheck.*` | **滚动**：未加 `--no-write`；属诊断输出，未改写快照数据，不阻塞验收 |

---

## 8. 结论

- **条件关闭，通过。** 初验的 7 组验收点全部满足；复核轮 X1、X3 关闭，X2 核心口径关闭，X4 作为建议级事项继续滚动。
- 数据本体未变且可离线使用：三份 JSONL 与 labels 哈希与初验逐字节一致；断网下 1,090/1,090 子图非空、smoke 20/20、`verify_snapshot` 68/68。
- X1：`manifest_version=1.2.0`，新哈希 `39ff42e4…`。`verify_snapshot` 的 68 项不包含版本号断言，版本由独立审计 B-2 覆盖。
- X3：全缓存离线入口 0 请求、fetch_log 不新增、数据哈希不变；缓存不完整时 exit 3 且不写产物，缺失清单可定位到具体种子。
- X2：`index_id` 与"三元组数单列"已按 S7.1 v1.1.4 落地；仅 `note` 两项固定措辞为 WARN，建议技术负责人补签时一并补齐。
- **未通过项：无**。待技术负责人补签后完成最终关闭。

---

## 9. 复现命令（复核轮）

```bash
# 0) 建复核副本（工作根只读）
rm -rf <TMP>/node4b && mkdir -p <TMP>/node4b/base/data/raw/mintaka <TMP>/node4b/base/results <TMP>/node4b/offline
cp -a <WORK>/{src,scripts,docs} <TMP>/node4b/base/
cp -a <WORK>/data/{processed,snapshot,smoke} <TMP>/node4b/base/data/
cp -a <WORK>/data/raw/mintaka/SHA256SUMS <TMP>/node4b/base/data/raw/mintaka/
# sitecustomize.py：socket 层抛 OSError，实现断网

# 1) 断网金丝雀 + 独立审计（96 项：95 PASS + 1 WARN）
PYTHONPATH=<TMP>/node4b/offline python3 <TMP>/node4b/audit.py \
  --root <TMP>/node4b/base --json <TMP>/node4b/audit_base.json

# 2) 断网运行官方自检（68 项）
cd <TMP>/node4b/base && PYTHONPATH=<TMP>/node4b/offline python3 src/snapshot/verify_snapshot.py

# 3) X3：全缓存离线入口（0 请求、日志不增、三份哈希不变）
cp -a <TMP>/node4b/base <TMP>/node4b/reasm
cd <TMP>/node4b/reasm
sha256sum data/snapshot/{dev,test,train}.jsonl data/snapshot/labels.jsonl > <TMP>/node4b/reasm_before.sha
wc -l < data/snapshot/fetch_log.jsonl
PYTHONPATH=<TMP>/node4b/offline bash scripts/run_node3_snapshot.sh --offline
sha256sum data/snapshot/{dev,test,train}.jsonl data/snapshot/labels.jsonl > <TMP>/node4b/reasm_after.sha
diff <TMP>/node4b/reasm_before.sha <TMP>/node4b/reasm_after.sha   # 应无差异
wc -l < data/snapshot/fetch_log.jsonl                          # 应仍为 1708

# 4) X3：缓存不完整（exit 3 + 缺失清单 + 不写产物）
cp -a <TMP>/node4b/base <TMP>/node4b/negcache
rm <TMP>/node4b/negcache/data/snapshot/cache/seed_Q1028.json
cd <TMP>/node4b/negcache
PYTHONPATH=<TMP>/node4b/offline bash scripts/run_node3_snapshot.sh --offline; echo "exit=$?"   # 期望 3
```
