# 节点 4 离线快照验收单

- 验收日期：初验 2026-12-27；复核 2026-12-27（X1/X2/X3 修复后）
- 验收角色：测试工程师
- 验收基准：`docs/plan_spec.md` v1.1.4（S3 / S4 / S7，含 X2 的 `index_id` 修订）、计划书 v1.1 §5.5 / §6.4-7、`reviews/node3_review.md`
- 验收对象：`data/snapshot/{dev,test,train}.jsonl`、`manifest.json`、`labels.jsonl`、`failed_*.jsonl`、`fetch_log.jsonl`、`cache/`
- 验收方式：工作根只读；初验 `<TMP>/node4/base`、复核 `<TMP>/node4b/base`，socket 层断网实测（`unshare -n` 被容器拒绝，EPERM）；独立审计 96 项（95 PASS + 1 WARN + 0 FAIL）+ 官方 `verify_snapshot.py` 68 项 + 初验 3 个负向用例 + 复核 9 项
- 详细记录：`tests/node4_test_report.md`
- 当前结论：**条件关闭，通过**（X1/X2/X3 已关闭；X4 滚动；待技术负责人补签）

---

## 一、验收清单

| # | 验收项（依据） | 通过判据 | 实测 | 结论 |
|---|---|---|---|---|
| A1 | 三份 JSONL 规模（S3.1） | 772 / 98 / 220，合计 1,090 | train 772、dev 98、test 220，合计 1,090 | 通过 |
| A2 | qid 唯一且与 processed/ids 完全一致（S6-1、S9） | 划分内无重复；集合与 processed、ids 三方相等；全局唯一 1,090 | 98/220/772 全唯一；三方相等；两两交集 0/0/0，并集 1,090 | 通过 |
| A3 | 种子来源（S3.3） | `seed_qid` 与 `seed_qids` ⊆ `gold_entities` | 1,090 条 0 越界 | 通过 |
| A4 | 每样本字段（S3.3） | 7 个必填字段 + 补充字段齐备、类型合法 | 0 缺失；哈希 64 位 hex、时间带时区；`response_sha256s` 与 `seeds[]` 展平 1,090/1,090 一致 | 通过 |
| A5 | 三元组与跳数（S3.1） | triples 全 Q/P；hop 1—2 | 1,740,834 条边 0 非法；hop 全为 2 且与 hop2 响应存在性一致 | 通过 |
| A6 | 2 跳截断四分类（S3.4） | both 346 / rows 121 / neighbors 18 / none 605 | 完全一致；和=1,090；`truncated` 467、`neighbor_capped` 364、`any_truncated` 485 | 通过 |
| B1 | manifest 状态与版本（S4） | `status=complete`；`manifest_version=1.2.0` | `complete`；`1.2.0` | 通过（X1 关闭） |
| B2 | 分划分计数（S4） | records == expected == 98/220/772，failed=0，合计 1,090 | 三项全部满足 | 通过 |
| B3 | 时间口径（S4 硬规则 3） | fetch_window 为记录内 `fetched_at` 真实极值；assembly_window 分离且晚于抓取结束 | fetch `11:38:29.469—14:51:03.373`；assembly `16:30:30.391—16:30:35.680`；分划分窗口逐项一致 | 通过 |
| B4 | 数据源字段与 `index_id` 口径（S4 硬规则 2、S7.1 v1.1.4） | endpoint、spec_endpoint、stats_url、index_id、index_description、index_observed_at 齐备；`index_id` 不含三元组数；triples 数单列 | endpoint=qlever.dev；spec=qlever.cs.uni-freiburg.de；stats_url 带 `?cmd=stats`；index_id=`wikidata-dump-2026-11-23-git024e571`（无 triples 后缀）；description 含 2026-11-23 / 18,002,750,367 triples / LIVE；observed_at=`2026-12-27T13:17:41.607+08:00`；`index_num_triples=18002750367`、`index_num_triples_latest=18004042837` | 通过（X2 核心关闭；`note` 措辞 WARN 见 X2 残留） |
| B5 | 截断汇总（S4 硬规则 4） | 顶层 `truncated_records` 41/94/332=467；`truncated_by` 四分类；`splits[].truncation` 对账 | 全部一致，逐划分 `rows+neighbors+both+none` 等于记录数 | 通过 |
| B6 | 标签元数据（S4 硬规则 6） | labels 的 sha256/records/bytes/window 与文件一致；补抓窗口单列并晚于子图抓取 | sha256 `f2de3adf…`、60,000 条、14,100,838 B、window `11:39:30.695—15:17:41.668`；refresh `14:51:03.460—15:17:41.662`，287 次（278+9） | 通过 |
| B7 | 文件指纹（S4、附录 A） | 三份 JSONL 哈希与 manifest 及交接值一致；manifest 新基线 `39ff42e4…` | dev `b977c3dc…`、test `b1c18802…`、train `c5e57a6c…` 不变；manifest `ade86963…` → `39ff42e4…`，全部一致 | 通过（X1 关闭） |
| B8 | 参数口径（S4 硬规则 5） | `params.hop2_order_by` 为布尔 false；qps/min_interval/retries 合规 | `false`；qps=1、min_interval_s=1.0、max_retries=3 | 通过 |
| B9 | `source.note` 固定五要素（S7.1） | 五项措辞齐备 | 缺 `panel cross-checked at`、`triples count kept out of index_id`（WARN，文档级） | WARN |
| C1 | 失败样本与不可达（S6-7） | `failed_*.jsonl` 为空；`unreachable=0` | 3 个文件均 0 字节；1,090 条 0 不可达 | 通过 |
| C2 | 限流（S3.2） | 请求起始间隔 ≥ 1.000 s | 1,691 次请求，min=1.000 s，中位 1.729 s，<1.0 s 的 0 个 | 通过 |
| C3 | 请求标识（S3.2） | 每条日志含 endpoint 与固定 UA | 1,708 行全含；endpoint 唯一为 qlever.dev；UA 唯一固定串 | 通过 |
| C4 | 答案不泄漏入查询（S6-5） | 答案 QID 不作查询主体；邻居口径可复算 | 作主体 0 条；为一跳邻居 144 条；进入 2 跳 VALUES 134 条（10 条被邻居上限挡在查询外） | 通过 |
| D1 | 断网可读（S6 追加项） | 仅用 `data/snapshot/` 可构造非空 1—2 跳子图 | dev 98/98、test 220/220、train 772/772 非空；候选节点均值 1,015.9 / 1,075.9 / 1,060.7 | 通过 |
| D2 | 冒烟集（S6-6） | 20 条 smoke 可加载并与 processed 对齐 | 20/20；qid 全在 dev，问题/金标/种子/快照子图均可 join | 通过 |
| E1 | 离线缓存重组装（S3.2、§6.4-7） | 入口 `--offline` 重跑不调用 stats、fetch_log 不新增、三份哈希不变 | 687 种子全命中、0 新请求；fetch_log 1,708→1,708；dev/test/train 与 labels 哈希逐字节不变；manifest 仅装配时间戳变化，latest 索引字段保留 | 通过（X3 关闭） |
| E2 | 重组装后自检 | `verify_snapshot` 全部通过 | 68/68，退出码 0 | 通过 |
| E3 | 缓存不完整（新增） | 非零退出、报缺失清单、不写产物 | 删除 `cache/seed_Q1028.json` 后 exit 3，输出 `缓存缺少 1 个种子（例：['Q1028']）`；快照/日志哈希全部不变 | 通过（X3 关闭） |
| F1 | 负向：删记录 | 非零退出且不改写快照数据 | dev 98→97，退出 1，14 项 FAIL；快照零写入、无新增文件 | 通过 |
| F2 | 负向：篡改 manifest SHA | 非零退出 | 退出 1，SHA256 一致性 FAIL；快照零写入 | 通过 |
| F3 | 负向：篡改 triple | 非零退出 | 退出 1，文件哈希与缓存边集 2 项 FAIL；快照零写入 | 通过 |

**统计：27/27 验收项（26 项通过 + 1 项 WARN `note` 措辞）；初验功能用例 35/35；复核 9 项（7 PASS + 1 WARN + 1 滚动）；独立审计 95 PASS + 1 WARN + 0 FAIL；官方自检 68/68（初验、复核各一次）；初验负向 3/3。**

---

## 二、数据指纹（验收基线）

| 文件 | SHA256 | 规模 |
|---|---|---|
| `dev.jsonl` | `b977c3dcf93a4c18fcfc0f61c379c303aea73718e5a69e48dc8f6aae27aae2d5` | 98 行 / 5,297,421 B |
| `test.jsonl` | `b1c188028fb9ebc912cb120d487c5b74efefbd790d358818648e92262224e6c1` | 220 行 / 11,883,493 B |
| `train.jsonl` | `c5e57a6c5610363203808c5e3c1f5cacfff7e513155e03c7d1fb5fa14b576162` | 772 行 / 41,116,894 B |
| `manifest.json` | `39ff42e488f62e668e1b6687e00cec66a82d8aab20e1e74be24d876a46e93875` | 9,125 B（初验 `ade86963…` → 复核 `39ff42e4…`） |
| `labels.jsonl` | `f2de3adf6196030d8d6a5ba7273fd94e518f7d6540bdbcbb92d23e34b2c22054` | 60,000 行 / 14,100,838 B |
| `fetch_log.jsonl` | `ea66990a574b63c173f98002bfb66fa0e3d730ab81456765ef2dd625ef0c08b5` | 1,708 行（1,691 次非 stats 请求） |

抓取窗口与装配窗口：`fetch_window 2026-12-27T11:38:29.469+08:00 — 2026-12-27T14:51:03.373+08:00`；`assembly_window 2026-12-27T16:30:30.391+08:00 — 2026-12-27T16:30:35.680+08:00`。论文表 2 只引用前者。三份 JSONL 与 labels 的指纹与初验完全一致，仅 manifest 因 X1 升版重生成而更新。

---

## 三、索引观测证据（S7.1 留档）

`data/snapshot/index_observation.json` 原文要点（抓取窗口内 `?cmd=stats` 读数，锁定为 manifest 的 `index_observed_at` 基准）：

```json
{
  "observed_at": "2026-12-27T13:17:41.607+08:00",
  "name_index": "Complete Wikidata, TTL from https://dumps.wikimedia.org/wikidatawiki/entities (latest-all.ttl.bz2 from 23.11.2026 munged, latest-lexemes.ttl.bz2 from 27.11.2026), updated LIVE",
  "git_hash": "024e571",
  "num_triples": 18002750367,
  "server_version": "v0.7.0-159-g024e57107e",
  "pinned_note": "抓取窗口内的一次 stats 读数（2026-12-27T13:17:41+08:00，与 manifest v1.1.0 版本记录一致）；该索引标注 updated LIVE，三元组数会随后续更新增长，故锁定为索引观测基准"
}
```

说明：该端点为第三方全量 Wikidata 索引镜像（非 `query.wikidata.org`）；索引 LIVE，后续读数增长记录在 manifest 的 `source.index_num_triples_latest`（18,004,042,837）与 `source.index_latest_observed_at`（`2026-12-27T15:30:05.138+08:00`）。按 S7.1 v1.1.4，`index_id` 仅由 dump 日期与 git 短哈希组成（`wikidata-dump-2026-11-23-git024e571`），**不追加三元组数**；18,002,750,367 单列在 `source.index_num_triples`。上方 `pinned_note` 中"manifest v1.1.0"为历史读数说明，早于 X1 升版，不影响 `index_id` / `index_observed_at` 取值。

---

## 四、验收结论

**条件关闭，通过。**

- 数据本体完整、结构合规：1,090 条记录、qid 与 processed/ids 三方一致、7 个必填字段 + 补充字段齐备、三元组全 Q/P、答案 QID 未进入查询主体。
- manifest 可支撑论文表 2：抓取/装配时间分离、六字段数据源信息齐备、`index_id` 与三元组数分列、截断三口径自洽（467 / 364 / 485）、标签与补抓窗口完整；三份 JSONL、labels 指纹与初验逐项一致，manifest 新基线 `39ff42e4…`。
- 离线可用：断网下 1,090/1,090 子图非空，smoke 20/20 可加载，`verify_snapshot` 68/68。
- 可复现：入口 `--offline` 全缓存重跑 0 请求、fetch_log 不新增、三份 JSONL 与 labels 哈希不变；缺缓存 exit 3 并报缺失清单且不写产物；负向篡改全部被非零退出拦截，校验器对快照只读。

未通过项：**无**。X1、X2、X3 已关闭，X2 余 1 项 WARN，X4 仍滚动：

| 编号 | 级别 | 位置 | 复核结论 | 证据 |
|---|---|---|---|---|
| X1 | 重要（文档级） | [fetch_subgraph.py:574](src/snapshot/fetch_subgraph.py#L574)；`plan_spec.md:182` | **关闭** | `manifest_version=1.2.0`；manifest `ade86963…`→`39ff42e4…`；JSONL/labels 不变；68/68 |
| X2 | 建议（文档级） | [fetch_subgraph.py:580](src/snapshot/fetch_subgraph.py#L580)；S7.1 v1.1.4 | **关闭（核心）** | `index_id` 无 triples 后缀；`index_num_triples`/`latest` 单列；S7.1 与 S4 硬规则 2 已同步。残留 WARN：`note` 缺 2 项固定措辞，S4 示例日期写法 `23.11.2026` 与 manifest ISO 日期不一（不影响取数） |
| X3 | 重要（工具行为） | [fetch_subgraph.py:647](src/snapshot/fetch_subgraph.py#L647)、[:845](src/snapshot/fetch_subgraph.py#L845) | **关闭** | `--offline` 跳过 stats/标签补抓；fetch_log 1,708→1,708；三份哈希不变；latest 字段保留；缺缓存 exit 3 + 清单 |
| X4 | 建议（工具行为） | [verify_snapshot.py:546](src/snapshot/verify_snapshot.py#L546)、[:601](src/snapshot/verify_snapshot.py#L601) | **滚动** | 仍写 `results/node3_selfcheck.*`（诊断输出，不改快照）；无 `--no-write` |

---

## 五、签署

| 角色 | 结论 | 日期 |
|---|---|---|
| 测试工程师（复核） | **条件关闭，通过**（验收项 27：26 通过 + 1 WARN；初验 35/35；复核 9 项 7 PASS + 1 WARN + 1 滚动；0 FAIL） | 2026-12-27 |
| 技术负责人复核 | **条件关闭，通过**（X1/X3 经测试复核关闭；X2 核心关闭、余 1 项 WARN 非阻断；X4 滚动并书面接受；数据与哈希未变） | 2026-12-27 |

**复核意见（补签）**

1. 原"有条件通过"的两项前置已按标准关闭：X1 置 `manifest_version=1.2.0` 并缓存重生成，manifest 由 `ade86963…` 更新为 `39ff42e4…`，三份 JSONL 与 labels 哈希不变；X3 增 `--offline`，0 请求重跑、`fetch_log` 1,708→1,708、latest 字段保留、缺缓存 exit 3 且不写产物。据此结论转为**条件关闭，通过**。
2. 验收基线正式更新为：三份 JSONL 与 labels 沿用原指纹（`b977c3dc…` / `b1c18802…` / `c5e57a6c…` / `f2de3adf…`），**manifest 新基线 `39ff42e4…`**；旧 `ade86963…` 仅作历史记录。表 2、附录 A 与 README 一律引用 `manifest_version="1.2.0"` 与新基线。
3. **X2 残留 WARN 作非阻断登记**：`source.note` 缺 `panel cross-checked at` 与 `triples count kept out of index_id` 两项固定措辞，且 S4 示例日期写作 `23.11.2026`、manifest 用 ISO `2026-11-23`，二者写法不一。判定不影响任何机器可读字段与论文取数（`index_id`、`index_num_triples`、`index_num_triples_latest`、`index_description` 均已正确单列）；处置为**下次重生成 manifest 时一并补 note 与日期写法**，本轮不改产物、不改哈希。
4. **X4 继续滚动并书面接受现状**：校验失败仍写 `results/node3_selfcheck.*`（诊断输出，不改写快照）；若节点 5 要求"负向零写入"，届时补 `--no-write`，本轮不设关闭时点。
5. 本次补签仅改签署与结论表述，**未改任何数据、未改任何哈希、未改验收计数**：初验 26/26 验收项、35/35 用例、96/96 独立断言、68/68 官方自检、3/3 负向；复核 27 项（26 通过 + 1 WARN）、9 项复核 7 PASS + 1 WARN + 1 滚动、0 FAIL。

**条件关闭记录（原"有条件通过"前置项）**

| 编号 | 原关闭标准 | 复核证据 | 状态 |
|---|---|---|---|
| X1（`manifest_version`） | 置 `1.2.0` 并缓存重生成；更新指纹基线并由测试复跑 | `manifest_version=1.2.0`；manifest `ade86963…`→`39ff42e4…`；三份 JSONL/labels 哈希不变；68/68 | **关闭** |
| X3（离线重组装仍尝试 stats） | 增 `--offline`；stats 跳过、fetch_log 不增；断网重跑三份哈希不变 | `bash scripts/run_node3_snapshot.sh --offline` 退出 0；0 请求、fetch_log 1,708→1,708、三份与 labels 哈希不变、latest 字段保留；缺缓存 exit 3 + 缺失清单且不写产物 | **关闭** |
| X2（`index_id` 后缀） | 补后缀或登记派生规则（已由技术负责人选定后者） | S7.1 升 v1.1.4、S4 硬规则 2 同步：`index_id` 不含三元组数，`index_num_triples`/`latest` 单列 | **关闭（核心）**；`note` 两项固定措辞待补（WARN） |
| X4（校验失败仍写 `results/`） | 增 `--no-write` 或书面登记接受现状 | 未加开关，仍写诊断文件；不改写快照 | **滚动** |

**放行口径（更新）**

- 验收数据基线更新为：三份 JSONL 与 labels 不变，manifest 新基线 `39ff42e4…`；旧 `ade86963…` 仅作历史记录。表 2、附录 A、README 引用 `manifest_version="1.2.0"` 与新基线。
- X1、X3 关闭已由测试工程师复跑确认，技术负责人已于 2026-12-27 补签，结论为**条件关闭，通过**（最终结论）。
- X2 已登记为非阻断 WARN：`index_id` / 三元组数口径已定；`source.note` 两项固定措辞与 S4 示例日期写法（`23.11.2026` vs `2026-11-23`）在**下次重生成 manifest 时补齐**，不影响机器可读字段与论文取数，本轮不改产物。
- X4 仍滚动：诊断输出不改写快照；若节点 5 要求"负向零写入"，再加 `--no-write`。
- 本节签署不改变数据：初验 35/35、复核 7 PASS + 1 WARN、独立审计 95 PASS + 1 WARN + 0 FAIL、自检 68/68、负向 3/3。
