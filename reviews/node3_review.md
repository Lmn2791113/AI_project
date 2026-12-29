# 节点 3 代码审查报告（QLever 离线快照抓取）

- 审查日期：2026-12-27
- 审查角色：代码审查工程师（只审不改；未修改工作根任何文件，重跑均在 <TMP> 副本）
- 基准：`docs/plan_spec.md` v1.1.1 的 S3（范围与限流）、S4（manifest）、S7（QLever 适配）；计划书 v1.1 §5.5；§3.6、附录 A
- 审查对象：
  - `src/snapshot/qlever_client.py`（256 行）
  - `src/snapshot/subgraph_query.py`（164 行）
  - `src/snapshot/fetch_subgraph.py`（727 行）
  - `src/snapshot/verify_snapshot.py`（约 390 行）
  - 产物：`data/snapshot/{dev,test,train}.jsonl`、`manifest.json`、`failed_*.jsonl`、`labels.jsonl`、`fetch_log.jsonl`、`cache/`、`results/node3_selfcheck.json|md`
- 审查方式：逐行静态阅读 + 只读脚本独立复算（哈希/行数/时间窗/查询结构/截断影响/限流间隔）+ 在 `<TMP>/n3` 副本离线重跑 `verify_snapshot.py`（40/40 通过，与工作根结论一致）

---

## 1. 结论

**需修复**（无阻断；4 项重要需在节点 4 引用表 2 之前关闭；9 项建议）。

- 阻断：0
- 重要：4
- 建议：9

数据本体可用、可复现：三份 JSONL 行数与 SHA256 与开发自述完全一致，0 失败、0 不可达，查询结构经全量结构化验证未出现答案驱动，限流与缓存复用均成立。问题集中在 **manifest 的时间字段失真**、**S3.3「同一次响应」在字面上不成立**、**S4/S7.1 未随端点与索引获取方式实测升版**、**2 跳截断未进入规格与局限**。

---

## 2. 独立核验结果

| 核验项 | 我的复算 | 开发自述/产物 | 判定 |
| --- | --- | --- | --- |
| dev 行数 / SHA256 | 98 / `e1a44f56…` | 98 / `e1a44f56…` | 一致 |
| test 行数 / SHA256 | 220 / `dc523535…` | 220 / `dc523535…` | 一致 |
| train 行数 / SHA256 | 772 / `7b8e4119…` | 772 / `7b8e4119…` | 一致 |
| 三划分合计 / 交叉 qid 交集 | 1,090 / 0 | 1,090 / 0 | 一致 |
| failed_{split}.jsonl | 3 个文件 0 字节 | failed=0 | 一致 |
| 原始件哈希 vs `SHA256SUMS` vs manifest.raw_files | 4/4 全等 | 同 | 一致 |
| 请求间隔（1,682 次尝试起点） | min 1.000s、<1.0s 的 0 个 | 同 | **QPS≤1 覆盖重试** |
| 重试退避 | 8 次重试，纯退避 1.07/1.12/1.31s，其余为 429 冷却 15s 与预算窗口等待 | 退避 1/2/4+抖动（≤0.5） | 符合（冷却为额外自我节流，已入 manifest.params） |
| hop1 结构 | 1,369 个 seed 的 hop1 查询只含该 seed | — | 通过 |
| hop2 结构 | 1,368 个 hop2 查询的 VALUES ⊆ 该 seed 的 1 跳宾语；主体恒为 `wd:<seed>`，异常 0 | — | 通过 |
| (seed, hop) 查询文本跨划分 | 686 个 (seed,2) 组合，不一致 0 | 1,373 个，不一致 0 | 一致（缓存复用生效） |
| 答案 QID 出现在 1 跳宾语 | 144 条（其中进入 VALUES 的 134 条），全部由种子出边派生 | 自述 114 条 | 量级一致，口径差异见 S5 |
| 截断样本 | 467/1,090（42.9%）：413 条撞 2,000 行、301 条邻居达 80 上限 | dev 41 / test 94 / train 332 | 一致 |
| 截断对答案可得性 | 截断组 43.7% vs 未截断组 41.6% | 未评估 | **未见系统性答案损失** |
| 标签 | 60,000 节点上限已满，unresolved 1,654；25 条记录主种子 hi/en 皆缺；节点覆盖率中位 92.9%、最低 17.9% | labels.missing=1654 | 一致（见 S1） |
| 离线可读 | <TMP> 副本（socket 被禁）重跑 40/40 通过 | 40/40 | 一致 |
| 抓取起止时间 | 真实 fetched_at：dev 11:38:32–12:04:41、test 11:41:26–12:47:41、train 11:40:04–14:51:03 | manifest：三划分均 15:07:13→15:07:16~20 | **不一致，见 M1** |

---

## 3. 问题清单（按级别排序）

### 3.1 阻断（0 项）

无。快照数据完整、可离线使用，不阻塞节点 4 开发；但表 2 引用 manifest 时间字段前必须先关闭 M1。

### 3.2 重要（4 项）

**M1｜`src/snapshot/fetch_subgraph.py:430-440,626-640`；`data/snapshot/manifest.json:62-63,80-81,98-99`｜级别：重要｜manifest 的「抓取起止时间」记录的是最后一次装配时间，与真实抓取相差 2.5 小时**

- 问题：`split_entry()` 的 `started_at` 传的是 `run_started`（本轮 `main()` 开始时间），`finished_at` 是装配完成时间；本轮全部命中缓存（`labels.fetched_this_run=0`，cache 目录 mtime 14:51），因此三划分写出的 `started_at` **完全相同**（15:07:13.268），`finished_at` 分别为 15:07:16/17/20。而记录内 `fetched_at` 的真实区间是 dev 11:38–12:04、test 11:41–12:47、train 11:40–14:51。直接后果：manifest 等于宣称"7 秒内发出 1,674 次请求"，与 `totals.requests=1674` 及 QPS≤1 自相矛盾；论文表 2/附录 A 若直接引用即出现事实错误。
- 建议：`started_at`/`finished_at` 改为该划分 `records` 的 `min(fetched_at)`/`max(fetched_at)`（或 `fetch_log` 中该划分首/末次请求），另加 `assembled_at` 记录本次装配时间；`totals` 拆成 `this_run` 与 `cumulative` 两组，避免"本轮 7 秒 / 累计 1,674 次"混写。

**M2｜`src/snapshot/fetch_subgraph.py:335-344,356-380`｜级别：重要｜顶层 `response_sha256` 与 `triples` 不同源，S3.3「同一次成功响应」字面不成立**

- 问题：`triples` 是**该记录全部 seed 的 hop1 + hop2 响应并集**（244/1,090 条记录含多个 seed，每条最多 2×N 次响应），而顶层 `response_sha256`/`query`/`result_rows`/`latency_ms` 只取"首个 seed 的 hop2（无 2 跳时 hop1）"。S3.3 明写"`triples` 与 `response_sha256` 必须来自同一次成功响应"，故该字段在语义上无法校验整条记录；单个 seed 的记录同样是 1 跳 + 2 跳两次响应拼合，只有 `seeds[].hop1/hop2` 的逐响应哈希才真正对齐（自检第 12 项已逐边核对，0 不一致）。
- 建议：记录增 `response_sha256s: [...]`（按 `seeds[]` 顺序给出各次成功响应哈希，或给出 `{"hop1":..., "hop2":...}` 映射），顶层保留 `primary_seed`/`primary_hop` 说明其描述范围；同时把 S3.3 一致性条款改为"每条边可回溯到某次成功响应（哈希登记于 `seeds[]`/`response_sha256s`）"，并在 S8 登记本次偏差。

**M3｜`src/snapshot/qlever_client.py:34-40`；`fetch_subgraph.py:461-478,499-511,613-616`；`manifest.json:6-13`｜级别：重要｜端点与 `index_id` 获取方式偏离 S4/S7.1，未升版也未入 S8 偏差表**

- 问题：三处与冻结规格不一致：① S4 固定 `source.endpoint=https://qlever.cs.uni-freiburg.de/api/wikidata`，实现写 `qlever.dev`（spec 值另存 `endpoint_spec`，`note` 里解释了 308）；② S7.1 要求"以人工抄录 Index statistics 面板为准、原样写入 `index_id`、抄录时间写入 `note`"，实现却调用 `?cmd=stats` 并**拼接** `wikidata-dump-23.11.2026-git024e571-18004042837triples`，`note` 未含抄录时间与"来源为 cmd=stats"；③ S7.1 要求 `index_observed_at` 取"首次成功抓取时间"，实取 stats 观测时刻（15:07:13），比真实首抓 11:38 晚 3.5 小时。
- 影响：manifest 是论文表 2 与附录 A 的直接取数源，"端点/索引标识/观测时间"三要素是 S7.2 强制论述内容，字段值与规格不一致会让论文与规格对不上。
- 建议：S7.1/S4 升版（v1.1.2）把 `index_id` 的获取改为"`?cmd=stats` 派生 + 面板抄录复核"，明确 `endpoint` 写实际请求地址、`endpoint_spec` 写规格地址；`index_observed_at` 改为取快照内最早 `fetched_at`；`note` 补抄录时间与派生规则；并在 S8 增加一条偏差登记。

**M4｜`src/snapshot/subgraph_query.py:22-23,41-55,151-164`｜级别：重要｜2 跳截断覆盖 42.9% 样本，规则与偏差未写入 S3/局限，且 `LIMIT 2000` 无 `ORDER BY`**

- 问题：`HOP2_MAX_MIDS=80` 按 `(谓词号, 宾语号)` 排序截断邻居、`HOP2_ROW_LIMIT=2000` 无排序直接 `LIMIT`。实测 467/1,090（42.9%）记录被截断，其中 413 条撞 2,000 行、301 条邻居数达 80 上限（`mids_total` 中位 113、最大 993）。两点后果：(a) 截断子集由低号谓词/低号实体优先决定，系统性偏向 `P31/P17/P279` 一类高频低号谓词与"老实体"，多跳路径多样性被压缩，直接影响 B2/P1/A*/Full 的"相同查询预算、相同候选上限"公平性论述；(b) `LIMIT` 无 `ORDER BY` 时服务端可返回任意 2,000 行子集，本次靠哈希冻结可复现，但**重跑不保证一致**。
- 证据说明：截断并未造成答案可得性下降（截断组 43.7% vs 未截断组 41.6% 的答案出现在三元组宾语中），故这是"广度/可复现"问题而非"数据缺失"问题。
- 建议：S3 增"截断口径"一节（80 邻居 / 2,000 行 / 命中比例 41/94/332），S8 登记；论文局限写明"高度数种子的 2 跳邻域为按谓词与宾语 QID 升序的部分展开"；若要主张可复现，给 hop2 查询加确定性 `ORDER BY ?o1 ?p2 ?o2`（需评估服务端耗时，或改为按 mid 分批查询以天然确定性）——二者取其一并在 manifest 记录选择。

### 3.3 建议（9 项）

**S1｜`src/snapshot/fetch_subgraph.py:267-306`；`manifest.json:119-126`｜级别：建议｜标签上限命中且 unresolved 永不重试**

- 问题：`LABEL_MAX_NODES=60000` 已满（`labels.nodes=60000`，`missing=1654`），且 `ensure_labels` 用"qid 已在 existing 即跳过"判断，被判为 unresolved 的节点在后续运行中**不会重试**（除非 `--force` 全量重抓）；25 条记录的主种子 hi/en 均为空，子图节点覆盖率最低仅 17.9%。
- 建议：unresolved 条目单独打标（`source="unresolved"` 已有，可用于重试过滤），下次运行把 `source=="unresolved"` 重新纳入 `todo`；并在论文"标签可得性"处写明 25 条主种子无标签、按 QID 回退展示。

**S2｜`manifest.json:130`；`fetch_subgraph.py:92-100`｜级别：建议｜`generated_by` 为 `unversioned`**

- 问题：`git rev-parse` 失败回退成 `unversioned`，快照无法追溯到代码版本；S4 期望 `<git_commit>`，计划书 §5.4 要求"每次运行可追溯"。
- 建议：初始化 git 后重跑 manifest 生成（不必重抓，命中缓存即可），或退化记录"脚本文件 SHA256 + 运行参数字典"。

**S3｜`fetch_subgraph.py:405-427,482-486`｜级别：建议｜`totals` 与 `splits` 统计口径不同源**

- 问题：`totals.requests/attempts/retries/http_429` 由 `fetch_log.jsonl` **全量累计**（含 11:38–15:07 多轮、含 dry-run/probe 之外的重试），而 `splits[].records` 是本轮装配结果、`splits[].started_at` 是本轮时间——同一份 manifest 里"累计工作量"与"本轮窗口"混排。
- 建议：拆 `totals.this_run` / `totals.cumulative`，或让 manifest 只统计"当前快照实际依赖的那些请求"（可按 cache 中的 `response_sha256` 反查日志）。

**S4｜`qlever_client.py:207-212`｜级别：建议｜请求日志缺 UA/端点，无法事后核验合规**

- 问题：`fetch_log` 记录了 ts、状态、字节、哈希、`rate_wait_ms`，但没有 `user_agent` 与 `endpoint`，S3.2/§4.2 的"固定 UA""镜像端点"只能靠读代码确认，无法从产物审计。
- 建议：日志每行加 `ua` 与 `endpoint`（一次性成本，便于复核与论文附录引用）。

**S5｜`src/snapshot/verify_snapshot.py:258-276`｜级别：建议｜"答案未作主体"自检只扫顶层 query，口径与自述 114 条不一致**

- 问题：该检查只拼 `r["query"]`（首个 seed 的响应），未遍历 `seeds[]` 的 1,368 条 hop1/hop2 查询，因此 244 条多 seed 记录的其他 seed 查询未被检查；我按全量复算为 134 条（进入 VALUES）/144 条（作为 1 跳宾语），与自述 114 条口径不同但结论一致（主体 0 条）。另 `head = r["query"].split("WHERE")[0]` 为死代码。
- 建议：改为遍历 `r["seeds"]` 的全部查询，detail 里写明"主体/邻接值"的判定口径与分子分母；删除死代码。

**S6｜`docs/plan_spec.md:111`｜级别：建议｜"约 809 个唯一起始实体"实为各划分之和，全局唯一 687**

- 问题：实测每划分唯一种子 dev 98 / test 192 / train 519（和 809），全局唯一 687，跨划分重复 122（cache 文件数 687，与全局唯一一致）。S3.2 的预算"809 实体集 × 2 查询"因此偏高（实际请求 1,674，含约 300 次标签请求）。
- 建议：S3.1 改为"每划分 98/192/519，全局 687（跨划分复用 122）"，并同步修正预算估算；manifest 可加 `seeds: {per_split, global_unique, reused}`。

**S7｜`fetch_subgraph.py:196`｜级别：建议｜`truncated` 判定会把"恰好 2,000 行的完整结果"误标为截断**

- 问题：`truncated = len(rows) >= HOP2_ROW_LIMIT`，结果恰为 2,000 时无法区分"正好 2,000 行"与"被截到 2,000 行"（当前 413 条命中该边界，无法判定真伪）。
- 建议：结合 `mids_expanded == HOP2_MAX_MIDS and len(mids) < mids_total` 与"是否等于上限"做两级标记（如 `truncated_by: "rows"|"mids"|"unknown"`），或在查询中取 `LIMIT 2001` 探测是否溢出。

**S8｜`fetch_subgraph.py:171,192,196`｜级别：建议｜同一响应被解析两次**

- 问题：`hop_entry(r1, len(sq.parse_tsv(r1.text)), …)` 与 `sq.parse_hop1(r1.text)` 各解析一次，hop2 同理（第 192、196 行三次解析）。train 单条记录可达 4 万行级响应，重复解析抬高内存峰值。
- 建议：解析一次，把行数与边集都从同一次结果派生。

**S9｜`data/snapshot/dryrun_sample.jsonl`｜级别：建议｜probe 试样与正式产物同目录**

- 问题：`fetch_subgraph.py:674-675` 在 probe 模式写 `dryrun_sample.jsonl` 到 `data/snapshot/`，与三份正式快照同级，下游若按目录扫描 `*.jsonl` 会误读（该文件仅 314KB，内容为 5 条样例）。
- 建议：移到 `data/snapshot/probe/` 或以 `_sample` 前缀隔离，并在 data README 注明非正式输入。

---

## 4. 已核实无问题（避免返工）

- **QPS≤1 覆盖重试**：`_pace()` 在 `select()` 每次尝试（含第 2/3/4 次）前调用（`qlever_client.py:196`），1,682 次尝试起点最小间隔 1.000s、无一次 <1.0s；429 冷却 15s 为额外自我节流并已登记 `params.cooldown_429_s`。
- **退避**：`BACKOFF_S=(1,2,4)` + 抖动 ≤0.5s，`MAX_RETRIES=3`（最多 4 次尝试），实测纯退避间隔 1.07/1.12/1.31s，符合 S3.2。
- **UA / 超时**：固定字符串含项目名与占位联系方式、无个人信息与 token；连接 10s、读取 60s 分离设置（`qlever_client.py:41-43,147-177`），超时按失败计入重试。
- **缓存与断点续跑**：以种子为单位落盘 `{hop1, hop2}` 两级条目（等价于 `(seed_qid, hop)` 键），跨划分复用成立——686 个 `(seed,2)` 组合查询文本 0 不一致、cache 文件数 687 == 全局唯一种子数；hop1 成功、hop2 失败的中间态可续抓（`fetch_subgraph.py:163-199`）。
- **失败处置**：失败样本写 `failed_{split}.jsonl` 并带 `fail_type/attempts/http_status`；每轮**整体重写**该划分文件，不逐条覆盖（`fetch_subgraph.py:667-676`），符合 S3.2 与 §6.4-7；本轮 0 失败。
- **查询只用种子**：hop1 查询只含该 seed（1,369 条 0 异常）；hop2 的 VALUES 全部取自该 seed 的 1 跳宾语（1,368 条 0 越界）、主体恒为 `wd:<seed>`；答案 QID 出现在 1 跳宾语中的 144 条记录，其邻居关系全部由种子出边派生，**不存在以答案 QID 构造查询的路径**。
- **S3.3 五字段**：1,090 条全部含 `seed_qid/triples/query/fetched_at/response_sha256`（自检第 7 项；我复核字段齐备、`hop` 全为 2、`unreachable` 0、`failed` 0）。
- **triples 全部为 Q/P 形式**：dev/test/train 非法结构 0，IPC 前缀已剥离。
- **manifest 必填**：`manifest_version/project/source/params/data_version/splits/totals/status/created_at/generated_by` 齐备；`data_version.processed_files` 与节点 2 末版哈希一致（`5f4e0a13…`/`bc54b0ff…`/`017e180a…`）；`raw_files` 与 `SHA256SUMS` 4/4 相等；各划分 `records+failed==expected` 且 `sha256` 与文件一致。
- **离线可用**：<TMP> 副本内禁用 socket 后 `verify_snapshot.py` 40/40 通过，候选子图可构造（平均候选节点 1,016–1,076/条）。
- **不可达标注**：`unreachable=false` 全覆盖、`fail_type` 字段保留，符合 §3.5"知识缺失样本不静默丢弃"的结构要求（本轮实际 0 条）。

---

## 5. 关闭标准（供复查）

| 编号 | 关闭条件 |
| --- | --- |
| M1 | manifest 各划分 `started_at/finished_at` 取真实 `fetched_at` 极值，另设 `assembled_at`；totals 区分本轮/累计 |
| M2 | 记录增逐响应哈希（`response_sha256s` 或等价），S3.3 条款相应升版并登记 S8 |
| M3 | S7.1/S4 升版：端点写实际地址、`index_id` 派生规则与抄录复核、`index_observed_at` 取最早 `fetched_at`，`note` 含抄录时间 |
| M4 | S3/S8 增截断口径（80 邻居 / 2,000 行 / 命中比例），论文局限写明；确定性排序或分批查询二选一并记录 |
| S1—S9 | 已按建议修改，或由技术负责人书面登记"不修改 + 理由" |

复查时以 `<TMP>` 副本重跑 `verify_snapshot.py` 与本文第 2 节数值比对为准（工作根只读）。

---

## 6. 复查（2026-12-27，M1—M4 与建议项修复后）

- 复查方式：工作根全程只读；静态阅读 `src/snapshot/fetch_subgraph.py`（版本 `MODULE_VERSION="1.1.2"`）、`verify_snapshot.py`、`docs/plan_spec.md` v1.1.2（S3.3、S3.4、S4、S7.1/S7.2、S9）；产物独立复算；`<TMP>/n3b` 全新副本离线重跑 `verify_snapshot.py`（55/55 通过，与工作根一致）。
- 结论：**M1、M2、M3 关闭；M4 语义关闭、字段形状未闭合；建议项 12 关闭 / 1 部分；新发现 1 项重要 + 2 项建议。**

### 6.1 独立复算（与本轮自述比对）

| 项 | 我的复算 | 自述/manifest | 结论 |
| --- | --- | --- | --- |
| 三份 JSONL 行数/哈希 | 98/`62c47894`、220/`6dcf17da`、772/`148417d1` | 同 | 一致 |
| `fetch_window`（分划分） | dev 11:38:29.469–12:04:51.686、test 11:41:21.078–12:47:43.953、train 11:40:02.038–14:51:03.373 | 逐字段相同 | 一致 |
| `fetch_window`（总体） | 11:38:29.469–14:51:03.373 == 各划分 min/max | 同 | 自洽 |
| `assembly_window` | 15:19:30.086–15:19:34.955（分划分 15:19:30.086–15:19:30.589/31.562/34.878） | 同 | 一致 |
| `response_sha256s` 与 `seeds[]` 展平 | 1,090/1,090 全等 | 1,090/1,090 | 一致 |
| `primary_response_sha256` | 1,090/1,090 == 主 seed 的 hop2（无 2 跳取 hop1） | 同 | 一致 |
| `truncated_records` | 41/94/332 = 467 | 同 | 一致 |
| `neighbor_capped_records` | 30/72/262 = 364 | 同 | 一致 |
| `index_observation.json` | `observed_at`/`num_triples`/`git_hash` 与 manifest 三项全等；观测时刻落在 fetch_window 内 | 同 | 一致 |
| fetch_log 累计 | 1,702 条 → 尝试 1,691、200 共 1,683、429 共 2、重试 8 | requests 1683 / attempts 1691 / retries 8 / 429 2 | 完全对齐 |
| 断网加载 | <TMP> 副本禁 socket 重跑 55/55 | 55/55 | 一致 |
| 答案口径 | 主体 0、1 跳邻居 144、进入 VALUES 134、被邻居上限拦在查询外 10 | 同 | 一致（本轮计数已可用） |

### 6.2 M1—M4 逐项

| 项 | 结论 | 证据 |
| --- | --- | --- |
| M1 抓取时间失真 | **关闭** | `fetch_window_of()`（`fetch_subgraph.py:458-464`）对 `seeds[]` 每次响应的 `fetched_at` 取 min/max，`split_entry` 的 `started_at/finished_at` 直接取该极值（`:494-509`），`assembly_window` 单列（`:790-791`）；manifest 全局窗口由各划分极值合成（`:792-798`）。实测三份 JSONL 复算极值与 manifest 逐字段相同，全局窗口 == 各划分 min/max；`note` 明写"论文表 2 引用 fetch_window，不得引用装配时间"。S4 硬规则 3 已写入规格。 |
| M2 同源哈希 | **关闭** | 记录新增 `primary_response_sha256` + `primary_response_scope` + `response_sha256s`（`:400-433`）；复算 1,090/1,090 展平一致、1,090/1,090 primary 一致；`verify_snapshot.py` 第 12 项逐边比对 cache 边集与哈希（0 不一致）。S3.3 已改写为"每条边可回溯到某次成功响应、整条校验以 `response_sha256s` 为准"。 |
| M3 端点/索引字段 | **关闭** | `source` 现为 `endpoint=qlever.dev`、`spec_endpoint=cs.uni-freiburg.de`、`stats_url=?cmd=stats`、`index_id=wikidata-dump-2026-11-23-git024e571`、`index_description`（含 18,002,750,367 triples 与 LIVE）、`index_observed_at=13:17:41.607`；`data/snapshot/index_observation.json` 锁定 name/git/triples/server_version 并注明用途；LIVE 后续读数单列 `index_num_triples_latest=18,004,042,837` + `index_latest_observed_at=15:19:27`，与锁定值不混用；观测时刻 13:17:41 落在 11:38–14:51 抓取窗口内。S7.1/S7.2/S8-9 已升版。 |
| M4 截断口径 | **部分关闭**（语义关闭、字段未闭合） | 语义已闭合：`truncated = any(hop2.result_rows >= 2000)`、`neighbor_capped = any(mids_expanded < mids_total)`（`:414-418,450-451`），两布尔量分开；manifest 分划分计数与复算一致（41/94/332、30/72/262）；S3.4 已写入 2,000 行 / 80 邻居 / 42.9% / 无 `ORDER BY` 的非确定性 / 论文局限写法，S7.2 给出可直接引用的措辞。未闭合：① manifest **缺 `truncated_records.total`**（S4 硬规则 4 要求 `sum(dev,test,train)==total`，S7.2 又要求论文比例"与 `truncated_records.total / records` 一致"，当前该字段不存在，仅分划分值可加总）；② S3.4 表格规定字段 `truncated_by: "rows"|"mids"`，实现为 `truncated`+`neighbor_capped` 双布尔（本实现更好，但规格文本未同步）。 |

### 6.3 建议项逐项

| 项 | 结论 | 证据 |
| --- | --- | --- |
| S1 标签上限/永不重试 | **关闭** | `ensure_labels` 新增 `refresh_missing`，把 hi/en/mul 全空的已有条目重新纳入（`fetch_subgraph.py:285-288`）；本轮实际补抓 122 个标签批次，`labels.missing` 1654→853、新增 `mul_fallback=801`；缓存子图未动（满足"未重抓"）。 |
| S2 `generated_by` | **关闭** | 改为 `src/snapshot/fetch_subgraph.py@v1.1.2 (git unversioned)`，与 `MODULE_VERSION` 一致；git 版本号仍缺（仓库未初始化），但已可追溯到模块版本号。 |
| S3 totals 口径混排 | **关闭** | 新增 `totals.requests_scope="cumulative…"` 与 `totals.this_round`（本轮 0 请求），S4 硬规则 5 要求显式标注；本轮数字与我的日志复算完全一致。 |
| S4 日志缺 UA/端点 | **关闭** | `fetch_log.jsonl` 每行新增 `endpoint` 与 `user_agent`（首行实测存在），可离线审计 UA 与端点合规。 |
| S5 答案计数口径 | **关闭** | 自检 detail 改为"作主体 0 条；为一跳邻居 144 条，其中进入 2 跳 VALUES 134 条，被邻居上限拦在查询外 10 条"；我的独立复算 144/134/10 与之逐项相同，死代码已清。 |
| S6 实体数 809→687 | **关闭** | S8-10 登记"全局唯一 687、跨划分复用 122"，S3.1 预算同步修正。 |
| S7 `truncated` 边界 | **部分关闭** | 语义改为"达上限即记可能截断"并写入 `params.truncation_policy` 与 S3.4，另设 `neighbor_capped` 分离邻居上限；但字段名 `truncated_by` 未落地（见 M4 ②）。 |
| S8 同响应重复解析 | **关闭** | `build_records` 改为从 `seeds[]` 边集直接取用，解析次数下降（`:400-418` 不再二次 `parse_tsv`）。 |
| S9 dryrun 遗留 | **关闭** | `data/snapshot/dryrun_sample.jsonl` 已移除，样例改写 `results/node3_dryrun_sample.jsonl`（`:787`），并新增自检项"dryrun 样例已移出正式目录"。 |

### 6.4 新发现

**N1｜`src/snapshot/fetch_subgraph.py:429`；`docs/plan_spec.md` S3.3 `fetched_at` 行｜级别：重要｜记录级 `fetched_at` 与 v1.1.2 规格「取该记录各响应中最早者」100% 不一致**

- 问题：S3.3 本轮改写后明确 `fetched_at` = "该记录各响应中最早者"，实现仍为 `prim_fetch["fetched_at"]`（主 seed 的 hop2，无 2 跳时 hop1），即该记录**最后一次**响应时间。逐条复算：1,090/1,090 条记录的 `fetched_at` 都晚于其自身各响应最早时刻（例：dev/`6821b3e2` 记录写 11:38:32.610，实际最早响应 11:38:29.469）。55/55 自检未捕获该冲突，因为自检只校验了 `fetch_window` 的极值，没有逐记录比对 `fetched_at`。
- 影响：`fetched_at` 是计划书 §5.5 五项之一，附录 A 与数据卡会按记录引用；字段语义与规格相反会再次出现 M1 那类"时间口径不可信"的问题。
- 建议：二选一并同步——① 实现改为 `min(stamps)` 并新增 `fetched_at_last`（推荐，符合 S3.3 现状语义；命中缓存重组装即可，无需重抓）；② 或把 S3.3 改为"主 seed 最后一次成功响应"，并说明与 `fetch_window` 的关系。无论哪种，请在自检中加一条逐记录断言。

**N2｜`data/snapshot/manifest.json:96,123,150`；`plan_spec.md` S4 硬规则 4、S7.2｜级别：建议｜`truncated_records.total` 缺失，且 3 处字段名与刚升版的 S4/S3.4 文本不一致**

- 问题：S4 硬规则 4 要求 `truncated_records.{dev,test,train}` 与 `.total` 自洽，S7.2 要求论文比例引用 `.total / records`；当前无顶层 `truncated_records` 块（只有 `splits[].truncated_records`）。同类命名漂移：S4 示例写 `fetch_window{start,end}`、`assembly_window{start,end}`、`splits[].assembled_at`、`params.hop2_order_by`，实现为 `{first,last}`、`splits[].assembly_window{started_at,finished_at}`、无 `hop2_order_by`（有 `truncation_policy` 文本）。S4 声明"字段名固定，供表 2 直接引用"，附录 A 会照抄，漂移会让规格与产物对不上。
- 建议：manifest 增顶层 `truncated_records: {"dev": 41, "test": 94, "train": 332, "total": 467}`（可由缓存重组装，秒级）；同时把 S4 示例统一为实现的键名（或反之），并把 `hop2_order_by:"none"` 写进 `params`。

**N3｜`data/snapshot/manifest.json:119-126`；`fetch_log.jsonl` 14:50–15:12 段｜级别：建议｜labels.jsonl 无哈希与时间窗，且标签补抓发生在 `fetch_window` 之外**

- 问题：`labels.jsonl` 14,100,838 字节被本轮改写（mul 回退），但 manifest 的 `labels` 块只有统计（nodes/hi/en/mul/missing），没有 `sha256`、`bytes`、抓取窗口；日志显示 122 次标签请求分布在 14:50–15:12，而 `fetch_window.last=14:51:03`——即快照的标签部分在声明的抓取窗口之后仍有变更，`labels.fetched_this_run=0`（只统计装配轮）也会让读者误以为标签未动。
- 建议：`labels` 块补 `sha256`/`bytes`/`fetch_window{first,last}`/`fetched_this_run` 的正确统计口径（按本 session 计），或在 `note` 说明标签补抓的独立时间窗。

### 6.5 关于"是否为 467 个种子做 LIMIT 2001 复探"

**判断：不需要，当前口径足以进入节点 4。**

依据（用现有产物即可分类，零请求成本）：

| 分类 | 条数 | 语义 | 答案在证据中 |
| --- | --- | --- | --- |
| `truncated ∧ neighbor_capped` | 346 | 邻居与行数双限，**确定截断** | 36.7% |
| 仅 `truncated`（邻居已全展开） | 121 | 邻居广度完整，仅"是否恰有第 2001 行"未知 | 63.6% |
| 仅 `neighbor_capped` | 18 | 邻居限截断，行数未达上限 | 55.6% |
| 均未命中 | 605 | 完整邻域 | 41.2% |

- 346 条已由 `neighbor_capped` 独立证明被截断，复探不会改变结论；121 条的邻居集合已全展开，答案可达性不受影响，`LIMIT 2001` 最多只能把"可能截断"改写成"确有第 2,001 行"，**不会回填任何缺失三元组**（要回填需分页重抓，超出本轮"不重抓"边界，且会改变快照哈希）。
- 截断组答案可得率未低于未截断组（63.6%/36.7%/55.6% vs 41.2%），与 S3.4 已记录的"广度而非缺失"定性一致，论文局限按现有措辞即可站得住。
- 若追求论文措辞更精确，零成本替代方案：把 S3.4 的 `truncated` 改称 `row_capped`（≥2,000 即置位），论文写"346 条确定截断、121 条行数达上限、合计 467 条（42.9%）受截断影响"——比花约 25 分钟复探更能说明问题，也不引入"复探数据是否入快照"的新口径风险。

### 6.6 复查结论

**需修复（1 重要 + 2 建议；M1/M2/M3 关闭，M4 部分关闭）。**

- 已确认关闭：M1（时间口径与真实 fetched_at 完全对齐、总体与分划分自洽）、M2（1,090/1,090 双向一致 + 逐边回溯）、M3（六字段齐备、stats 读数锁定、LIVE 读数分列）；建议项 S1—S6、S8、S9 关闭，S7 部分关闭。
- 待关闭：N1（`fetched_at` 与 S3.3 语义相反，1,090/1,090）为进入节点 4 前应修的**唯一重要项**（改一行 + 缓存重组装，无需重抓）；N2（`truncated_records.total` 与字段命名）、N3（labels 哈希与时间窗）建议同批处理。
- 截断复探：不必做；按 6.5 的表把 467 拆成"346 确定 / 121 行满 / 18 邻居限"写入论文局限即可。

---

## 7. 终验（2026-12-27，N1 / M4-N2 / N3 修复后）

- 方式：工作根只读；独立复算全部关键值；`<TMP>/n3c` 全新副本离线重跑 `verify_snapshot.py` → **66/66**，与工作根一致（副本自检 `version=1.1.3`，`failed_checks=[]`）。

### 7.1 定点核验结果

| 项 | 我的复算 | 自述 | 结论 |
| --- | --- | --- | --- |
| dev / test / train SHA256 | `b977c3dc` / `b1c18802` / `c5e57a6c` | 同 | 一致 |
| 行数 / 行数==records | 98 / 220 / 772，均 True | 同 | 一致 |
| N1 `fetched_at == min(响应)` | 1,090/1,090 条成立 | 1,090/1,090 | **关闭** |
| N1 `fetched_at_last == max(响应)` | 1,090/1,090 条成立 | 同 | 关闭 |
| N1 样例 dev/`6821b3e2` | 11:38:29.469 → 11:38:32.610 | 同 | 一致 |
| `truncated_by` 四分类 | both 346 / rows 121 / neighbors 18 / none 605 | 同 | 一致 |
| rows+both / neighbors+both | 467 / 364 | 467 / 364 | 一致 |
| 分划分自洽（dev） | rows 12+neighbors 1+both 29+none 56=98；truncated 41=12+29；neighbor_capped 30=1+29；any_truncated 42 | 同 | 自洽 |
| `params.hop2_order_by` | `false` | false | 一致（S4 示例仍写字符串 `"none"`，见 R2） |
| `labels.sha256` | `f2de3adf…` == 实际文件 | 同 | 一致 |
| `labels.records` / `bytes` | 60,000 / 14,100,838 | 同 | 一致 |
| `labels.window` | 11:39:30.695–15:17:41.668（含 probe 跨度，`window_note` 已说明） | 同 | 一致 |
| `labels_refresh_window` | 14:51:03.460–15:17:41.662，**287 次**（278 + 9 两轮），与日志实算 287 相同 | 287 | 一致 |
| `fetched_this_run` 语义 | 0，且新增 `fetched_this_assembly` + `counted_note` 说明只计装配轮 | 同 | 语义已澄清 |
| 无回归 | qid 集合 == processed 三划分；交集 0/0/0；hop 全为 2；unreachable 0；failed 三文件 0 字节；答案 主体 0 / 邻居 144 / VALUES 134 / 拦下 10 | 同 | 无回归 |
| 断网加载 | 98/98、220/220、772/772；候选节点均值 1,016/1,076/1,061 | 同 | 一致 |

### 7.2 遗留（均为文档/字段级，不阻塞节点 4）

**R1｜`data/snapshot/manifest.json`（顶层）；`plan_spec.md` S4 硬规则 4、S7.2｜级别：建议｜顶层 `truncated_records.{dev,test,train,total}` 仍缺**

- 现状：四分类与分划分汇总已落在 `splits[].truncation`（`rows/neighbors/both/none/total_records/truncated_records/any_truncated`），逐划分完全自洽；但 S4 硬规则 4 要求的 manifest 顶层 `truncated_records` 与 `.total`（以及 S7.2 "论文比例须与 `truncated_records.total / records` 一致"）依旧没有对应字段，全局 467 只能由读者自行加总。
- 建议：顶层补 `truncated_records: {"dev":41,"test":94,"train":332,"total":467}` 与 `truncation_types: {"both":346,"rows":121,"neighbors":18,"none":605}`（缓存重组装即可，秒级），或由技术负责人书面登记"以 `splits[].truncation` 为唯一口径、S7.2 措辞改为分划分相加"。

**R2｜`docs/plan_spec.md:1-3`（版本头）、S3.4 表格、S4 示例｜级别：建议｜规格未升到 v1.1.3，3 处字段描述与实现不一致**

- 现状：代码 `MODULE_VERSION`/`generated_by`/自检均标 `v1.1.3`，但规格头部仍是 `v1.1.2`、无 v1.1.3 修订记录；S3.4 仍写 `truncated_by: "rows"|"mids"`（实现为 `rows|neighbors|both|none`，无 `mids`、无 `both/none` 语义说明）；S4 示例 `hop2_order_by: "none"`（实现为布尔 `false`），且未登记 `splits[].truncation`、`labels.sha256/records/bytes/window`、`labels_refresh_window` 三个新增结构。
- 影响：附录 A 与表 2 会照抄 S4 字段表，字段名/取值口径与产物不一致时会出现"论文与 manifest 对不上"；属文档同步问题，不影响已产出的数据。
- 建议：补 v1.1.3 修订记录，把上述 4 处按实现改写；与 R1 一并处理。

### 7.3 终验结论

**通过 —— 可以进入节点 4。**

- N1、M4/N2、N3 全部关闭：时间语义 1,090/1,090 双向正确且样例吻合；截断四分类 346/121/18/605 与两个并集计数（467/364）逐项自洽；标签侧补齐哈希、条数、字节、全跨度窗口与独立补抓窗口（287 次，与日志实算一致），`fetched_this_run` 的统计口径已有明确注解。
- 产物可复现、可离线：三份哈希与自述一致，`<TMP>` 副本禁网重跑 66/66，断网候选子图 1,090/1,090 非空；无回归（qid 集合、交集、hop、unreachable、failed、答案口径全部保持）。
- 唯一两项遗留 R1/R2 均为文档/字段登记级，不改数据、不改代码逻辑，可在节点 4 首次生成 manifest 或论文表 2 定稿时一并处理；**不构成进入节点 4 的前置条件**。

**复核时效说明**：审查期间工作根于 15:27:09–15:27:33 又发生一次缓存重组装。我已对**重建后的最新文件**重跑全部断言：三份哈希仍为 `b977c3dc` / `b1c18802` / `c5e57a6c`，N1 违规 0/0，`truncated_by` 仍为 346/121/18/605，`labels.sha256` 匹配（`f2de3adf…`）、`labels_refresh_window.requests=287`，`hop2_order_by=false`，自检 66/66；`<TMP>/n3d` 全新副本离线重跑同样 66/66，qid 集合与 processed 一致、交集 0/0/0、hop 全 2、unreachable 0、答案出现在三元组宾语 463 条。上述结论对最新产物成立。
