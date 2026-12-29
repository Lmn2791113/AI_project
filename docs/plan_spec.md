# plan_spec.md — 开发可直接执行的规格（节点 2/3 开工依据）

- 版本：v1.2.1（2026-12-27，默认运行链路切至 B3，A\*/校准降为可选；实验矩阵与指标不变）
- 用途：把计划书 v1.1 中"要做什么"翻译成"按什么字段、什么命名、什么顺序、什么断言做"。本文不新增范围，只做可执行化。
- 约定：每条规格后标注计划书章节号；标 **[待确认]** 的条目在用户确认前不得当作最终口径写进论文（当前无遗留待确认项）；文中 `<WORK>` 指项目根（他人复现时替换为本机路径），`<REPO>` 指 GitHub 仓库 `Lmn2791113/My-Repository`。
- 环境事实：Python 3.13.5；GitHub / PyPI 可达；`www.wikidata.org` 与 `query.wikidata.org` 超时不可达；QLever 可用，实际请求地址 `https://qlever.dev/api/wikidata`（旧地址 `https://qlever.cs.uni-freiburg.de/api/wikidata` 现 308，见 S7.1、S8-9）。

**修订记录**

| 版本 | 日期 | 变更 | 依据 |
|---|---|---|---|
| v1.0.0 | 2026-12-27 | 首版：S1—S9 | 节点 1 |
| v1.1.0 | 2026-12-27 | ① S2.2 把 `gold_entities`、`answer_qids`、`answer_labels` 三条字段契约写死为"仅 QID / 按 QID 同序对齐"；② S5 排除原因新增 `missing_gold_answer` 子类并说明其与五条件的关系；③ S8 增 S8-7（字段收窄解释与受影响条数）、S8-8（产物路径以 S2.1 为准）；④ S9 增对应自检项 | 审查报告 `reviews/node2_review.md` M1、M2、S11 |
| v1.1.1 | 2026-12-27 | ① S7 标题与 S8-4 去掉 [待确认]，记录用户确认日期 2026-12-27；② S7 增 `index_id` / `index_observed_at` 的获取方式与写入位置（manifest 的 `source`，按 S4），并同步 S4 硬规则 2；③ S7 增论文写法示例（第三方镜像 + 索引时间戳，不写官方端点）；④ S9 自检项由"待确认"改为"已确认" | 用户 2026-12-27 确认数据源采用 QLever |
| v1.1.2 | 2026-12-27 | ① S3.3 允许 `triples` 为多条 `(seed,hop)` 响应并集，新增 `seeds[]`、`response_sha256s`，顶层 `response_sha256` 改名 `primary_response_sha256` 并限定其描述范围；② S3 新增 S3.4 2 跳截断口径（2,000 行 / 80 邻居 / `truncated` / manifest `truncated_records`）与排序不确定性、论文局限写法（467/1,090=42.9%）；③ S4 manifest 增 `fetch_window`、`assembly_window`、`truncated_records`、`source.spec_endpoint/stats_url/index_description`，`index_observed_at` 明确为 stats 读取时刻；④ S7.1 端点改 `qlever.dev`、index 字段经 `?cmd=stats` 获取并补 dump 描述，S7.2 论文写法加截断局限；⑤ S8 增 S8-9（308 端点）、S8-10（全局唯一 687 而非 809）；⑥ S3.1 实体数与预算、S9 自检项同步 | 审查报告 `reviews/node3_review.md` M1—M4、S6 |
| v1.1.3 | 2026-12-27 | ① S3.4 `truncated_by` 枚举改为 `both/rows/neighbors/none`，四分类实测 **both 346 / rows 121 / neighbors 18 / none 605**，并写明三个定论口径：`truncated_records`=467（行上限）、`neighbor_capped`=364、`any_truncated`=485（撤销"待复核"表述）；② S4 `params.hop2_order_by` 改布尔 `false`；③ S4 顶层用 `truncated_by`（非 `truncated_records.by_type`），`truncated_records` 仅 `{dev,test,train,total}`；④ S4 增 `splits[].truncation`、`labels`（file/sha256/records/bytes/window）与 `labels_refresh_window`（14:51:03—15:17:41，287 次）；⑤ S4 硬规则扩至 9 条并与示例同步 | 节点 3 终验：字段与实现对齐（不改范围） |
| v1.1.4 | 2026-12-27 | ① S7.1 `index_id` 改为 `wikidata-dump-<dump日期>-git<hash>`，**不再追加 triples 后缀**；② 三元组数改用 `index_num_triples` / `index_num_triples_latest` 单列，并写明 LIVE 索引读数会漂移、故不并入 ID（`note` 增第五项）；③ S4 示例与硬规则 2 同步（`index_id` 实值 + 两个读数 + `index_description`）；④ 关闭节点 4 X2（`index_id` 缺后缀） | 节点 4 X2 规格修订；`docs/snapshot_acceptance.md` X2 |
| v1.1.5 | 2026-12-27 | 新增 **S8-11**：未 git 化期间 `run_meta` 以 `code_fingerprint_sha256` + `config_sha256` 替代 `git_commit`（`git_commit: null` + `git_state: "unversioned"`）；节点 8 冻结前完成 `git init` 并打 `v0.1` tag；推送 My-Repository 的清理与 `private → public` 切换归节点 15 | 节点 5 修复后运行元数据无法取 commit；计划书 §5.4、§10.2、附录 A |
| v1.1.6 | 2026-12-27 | 新增 **S10**（1 页）：S10.1 B1/B2/B3 候选子图定义与"唯一差异"、S10.2 P1 A\* 状态/转移/代价/可采纳启发式/h=0 sanity 与 3 个最小单测（含关闭节点 5 R1）、S10.3 四特征与取值范围、S10.4 5 折 OOF + dev 选 τ + test 一次、S10.5 `/api/health|ask|config` 契约与错误码 | 节点 6 门槛通过（kg 0.30/0.30/0.30）；只补计划书未写死处 |
| v1.1.7 | 2026-12-27 | ① S10.1 增"B1/B2 的 0% 为预期基线现象"定性（无问题线索的纯支持度基线，保留 0%）；② S10.2 目标改为"只接受 depth=2 目标，无 2 跳目标才回退 1 跳并打标 `target_depth_used`，且收集全部目标、不得首个即停"；③ 目标排序改为"线索分 + 路径代价 + 2 跳先验"并记录三项分量；④ h 可采纳性说明限定"目标为 depth=2"；⑤ 单测③改为目标深度规则断言 | 节点 7 首轮实测 B1/B2=0%、B3=9.18%、P1=1.02% |
| v1.1.8 | 2026-12-27 | ① S10.1 输出字段表改为 predictions 16 字段（**去 `latency_ms`**，延迟另存 `node7_latency.jsonl`/`node7_timing.json`），并列配套产物（metrics / failure_cases / astar_runs / trace[.gz] / run_meta）；② S10.2 增"入池与排除"（`from_search_pool`=存在 depth=2 路径、`pool_size`/`gold_in_pool`/`pool_excluded`、`pool_mode_counts`/`cue_split`）与 **9 类失败（含 `pool_excluded`）**；③ 补 R2：trace 默认 gzip、`--full-trace` 写全量并按采样口径标注；test 全量断言 `hit_cap=0`、fail-loud；④ S8-12 登记 `gold_in_pool` 改名与产物字段变更 | 节点 7 复查 `reviews/node7_review.md` R1、R2 |
| v1.1.9 | 2026-12-27 | ① S10.3 `path_len_norm` 改 **`min_path_len(candidate)/2`**（有 1 跳替代路径=0.5，否则 1.0），原 `path_len/2` 对 2 跳目标恒为 1.0 致该维退化；Full 按新定义重训、重算 OOF 与 τ；② S8-13 登记 **`v0.1` tag 重打**（未推送、允许重打，旧 `7bc0e5e` → 新 hash）与 **tag 消息 `0.30` 为节点 6 冒烟值（n=20）、Full dev 8.16% 单列**；③ S8-14 登记 **`run_meta.git_commit`（`1cb443f`，产出指标提交）≠ tag 冻结提交** 的口径 | 节点 8 复查（2 项重要） |
| v1.1.10 | 2026-12-27 | 登记**用户决定**「P1<B3 与拒答失效按原样保留、不救正结果」的数值事实与节点 9/13/DEMO 约束（详见 S11.7 与 `docs/gates.md` UD-2026-12-27-01）；同步 S8-13/S8-14 为实际值（tag `7a6f0d0`、run_meta `103dd8b`）；统一 S8-11 执行口径中的 tag 文案指向 S8-13 | 用户 2026-12-27 决定 |
| v1.2.0 | 2026-12-27 | 新增 **S11 节点 9 实验矩阵**（1 页）：B0 必做定义、B1/B2/B3/P1/Full/Abl-1/Abl-2 精确定义与唯一差异、"1/3"=1 月 3 日、Abl 跑全 test 220、test 一次性、官方 kg 指标、按 qid 配对 1,000 次 bootstrap（95% percentile CI，P1 vs B3 及各自 vs Full）、效率四项、公平性约束、输出表与 predictions 字段 | 节点 9 开工前口径冻结 |
| v1.2.1 | 2026-12-27 | **默认运行链路切至 B3**（无 A\*、无校准、无拒答；与 Abl-1 指标等价）：S10.1 增"默认 vs 可选"说明、S10.2 标注 A\* 为可选模块、S11 声明实验系统与指标**不变**；依据 test B3 7.27% vs Full 5.45%（+1.82pp，95% CI [+0.45,+3.64]）。详见 `docs/decisions.md` DEC-02、`gates.md` UD-2026-12-27-02 | 用户 2026-12-27 决定（工程取舍，不改实验结论） |

---

## S1　数据筛选（§3.2 五条件）

**输入**：官方 `data/mintaka_{train,dev,test}.json`，原样存放于 `data/raw/mintaka/`，同目录 `SHA256SUMS`（本节点已实测，见 `01` 第 3 节）。

**规则**：对每个划分独立执行以下 5 条，全部满足才保留。**不得重划划分、不得跨划分搬样本、不得按 category 再筛、不得按答案是否有印地语标签筛。**

| # | 条件 | 判定表达式（Mintaka 原始字段） | 章节 |
|---|---|---|---|
| 1 | 印地语问题非空 | `str(rec["translations"].get("hi") or "").strip() != ""` | §3.2-1 |
| 2 | 任务为多跳 | `rec["complexityType"] == "multihop"` | §3.2-2 |
| 3 | 答案为实体型 | `rec["answer"]["answerType"] == "entity"` | §3.2-3 |
| 4 | 问题实体含 QID | 存在 `e ∈ rec["questionEntity"]`，`e` 为 dict 且 `e["entityType"] == "entity"` 且 `str(e["name"]).startswith("Q")` | §3.2-4 |
| 5 | 答案含 QID | 存在 `a ∈ rec["answer"]["answer"]`，`a` 为 dict 且 `str(a["name"]).startswith("Q")` | §3.2-5 |

**实现注意**（实测踩坑点）：
- `answer.answer` 中的元素**不保证是 dict**（部分样本为 int/str），条件 5 必须先做 `isinstance(a, dict)` 判断，否则抛 `AttributeError`。
- `questionEntity` 可能为空列表；`answer.answer` 可能为 `None`。
- 只做 Unicode NFC 规范化与首尾空白压缩，**不翻译、不改写**问题文本（§4.2 预处理）。

**兜底规则（§3.2 末段，C3）**：若严格筛选后 **test < 150**，按序放宽一次并只在表 1 声明：① 答案允许 QID 或官方别名匹配；② `questionEntity` 允许"至少一个实体带标签"。
**本节点实测 test = 220 ≥ 150 → 兜底不触发，代码中不得预置放宽开关。**

**期望计数（必须命中）**：

| 划分 | 官方 | multihop | 严格筛选后 | 唯一起始实体 |
|---|---|---|---|---|
| train | 14000 | 1400 | 772 | 519 |
| dev | 2000 | 200 | 98 | 98 |
| test | 4000 | 400 | 220 | 192 |

条数不等即视为实现错误：**查代码，不改口径**。

---

## S2　数据文件命名与统一字段

### S2.1 文件命名（§3.6、§5.2）

| 类别 | 路径 | 说明 |
|---|---|---|
| 原始数据 | `data/raw/mintaka/mintaka_{train,dev,test}.json` | 只读，进 `.gitignore` 前先确认仓库体积策略 |
| 原始校验 | `data/raw/mintaka/SHA256SUMS` | 三文件 + `evaluate.py` 的 SHA256 |
| 筛选结果 | `data/processed/mintaka_{split}_hi_multihop_entity.jsonl` | `split ∈ {train,dev,test}`，一行一条样本 |
| ID 清单 | `data/processed/ids/{split}_ids.txt` | 每行一个 `id`，升序，用于泄漏核对 |
| 统计表 | `results/table1_stats.json`、`results/table1_stats.md` | 表 1 的唯一数据源 |
| 冒烟集 | `data/smoke/dev_smoke20.jsonl` | 20 条 dev，仅排错用（§3.6） |
| 快照 | `data/snapshot/{split}.jsonl`、`data/snapshot/manifest.json`、`data/snapshot/failed_{split}.jsonl` | 见 S3/S4 |
| 数据说明 | `data/README.md` | 来源、许可 CC BY 4.0、下载日期、SHA256、筛选规则、筛后条数 |

命名硬规则：全小写、下划线分词、不含空格/中文/破折号；`split` 只用 `train|dev|test`；时间戳一律 ISO 8601 带时区（`2026-12-27T01:40:00+08:00`）。

### S2.2 JSONL 字段（§3.4 字段映射）

每行一个 JSON 对象，字段与类型固定：

| 字段 | 类型 | 来源 | 约束 |
|---|---|---|---|
| `qid` | str | `id` | 唯一键，贯穿数据/预测/评价 |
| `question_hi` | str | `translations.hi` | NFC 规范化后；**系统唯一测试输入** |
| `question_en` | str | `question` | 仅调试与错误分析，标注 `debug_only: true` 语义，禁止作为测试输入 |
| `gold_entities` | list[str] | `questionEntity[].name`，**仅收 `entityType == "entity"` 且 `name` 以 `Q` 开头的元素**（保序，重复 QID 保留原样，由建图侧按集合处理） | 第一阶段作为给定输入；非 QID 实体（`name` 为 None/整数/非 Q 字符串）一律不进入此字段，也不另设原始字段；受影响条数与解释见 S8-7 |
| `answer_qids` | list[str] | `answer.answer[].name`，**仅收以 `Q` 开头的字符串元素**（保序） | **金标准，严禁进入建图/检索/特征**；`answer.answer` 为 null/空时不产出本字段内容，此类样本在读入层即被排除（见 S5 `missing_gold_answer`） |
| `answer_labels` | dict[str, dict] | `answer.answer[].label`，**键为 `answer_qids` 中的 QID，且与 `answer_qids` 同序对齐（按序构造，长度必须相等）** | 形如 `{"Q53945": {"en": "...", "hi": null}}`；`hi` 为 null 时回退英文并标注语言；非 QID 答案的标签按同一收窄规则丢弃（当前影响 0 条） |
| `category` | str | `category` | 8 类，原值保留 |
| `complexity` | str | `complexityType` | 本子集恒为 `multihop` |
| `split` | str | 文件名 | `train/dev/test` |

字段名一律 snake_case、英文；不允许额外塞入预测字段（预测另存，见 §3.4 的 `predictions` 约定）。

**字段契约（v1.1.0 冻结，替换表 9 的字面表述）**

1. `gold_entities`：只保留 `entityType == "entity"` 且 `name` 以 `Q` 开头的元素，保持原顺序（重复 QID 不删，见审查 S7：train 6 / dev 1 / test 2 条含重复）。理由：本项目的实验设定是"给定起始实体 QID"，非 QID 实体（`name=None`、`name=4` 等）无法作为起始节点建图，留在字段内会让下游反复做二次过滤。受影响条数 train 7 / dev 0 / test 2（见 S8-7），表 1 必须声明。
2. `answer_qids`：只保留以 `Q` 开头的字符串元素。理由：主评价是 kg 模式 QID 匹配（§3.5），非 QID 答案元素无法计入 Hits@1；当前保留集内非 QID 答案元素为 0，剔除数为 0，同样在表 1 留证。
3. `answer_labels`：以 `answer_qids` 为序构造 `{QID: {"en": ..., "hi": ...}}`，**长度必须与 `answer_qids` 相等**；不得出现"有 QID 无标签键"或"有标签键无 QID"。校验方式：`len(answer_labels) == len(answer_qids)` 且 `list(answer_labels) == answer_qids`。
4. 上述三条属**字段契约收窄**，不是数据清洗的临时处理；变更须改本节并升版，不得在脚本里静默改口径（S8-7）。

**示例（结构示意，数值非真实样本）**：

```json
{"qid":"6821b3e2","question_hi":"...","question_en":"...","gold_entities":["Q24871"],"answer_qids":["Q42574"],"answer_labels":{"Q42574":{"en":"James Cameron","hi":"जेम्स कैमरून"}},"category":"movies","complexity":"multihop","split":"dev"}
```

---

## S3　离线快照范围与限流（§5.5，C2）

### S3.1 抓取范围（按实测校正）

| 划分 | 条数 | 唯一起始实体 | 说明 |
|---|---|---|---|
| dev | 98（全量） | 98 | 严格子集全部 |
| test | 220（全量） | 192 | 严格子集全部 |
| train | **772（全量）** | 519 | 原 §5.5 写"按 category 分层抽样 1,000"，但严格筛选后 train 仅 772，**抽样上限即全量**；论文表 1/表 2 注明 |
| 合计 | 1,090 条 | **全局唯一 687**（跨划分复用 122） | 按 `(split, qid)` 建索引；687 与缓存文件数一致，见 S8-10 |

跳数：**1—2 跳**；不抓 3 跳以上；不下载 Wikidata 全量转储（§2.3）。

### S3.2 请求策略（硬约束）

| 项 | 值 | 章节 |
|---|---|---|
| QPS | ≤ 1（请求间隔 ≥ 1.0s，含对镜像端点） | §5.5 |
| 重试 | 指数退避，最多 3 次（1s/2s/4s + 抖动） | §5.5 |
| User-Agent | 固定字符串，含项目名与联系方式占位，不含个人信息与 token | §5.5、§4.2 |
| 超时 | 连接 10s、读取 60s；超时计一次失败 | §5.5 |
| 执行窗口 | 夜间批量；失败样本写 `failed_{split}.jsonl`，次日补抓 | §5.5 |
| 失败处置 | 补抓后**整体重跑该划分**，不得逐条覆盖个别样本 | §6.4-7 |
| 缓存 | 以 `(seed_qid, hop)` 为键本地去重，跨划分命中即复用，减少请求数 | §4.2 |
| 预算 | 687 个全局唯一种子 × 2 查询 ≈ 1,374 次 + 约 300 次标签请求 ≈ 1,674 次（低于 §5.5 的 2,600 估计；实测累计 1,674 次尝试） | §5.5 |

### S3.3 每样本落盘内容（§5.5 五项已并入；v1.1.2 起 7 个必填字段）

| 字段 | 类型 | 含义 |
|---|---|---|
| `seed_qid` | str | 主起始实体 QID（对应 `primary_*` 字段） |
| `seeds` | list | 该记录涉及的全部 seed 及其逐响应登记（`seed_qid`、`hop1`/`hop2` 的 `query`、`response_sha256`、`result_rows`、`fetched_at`），保序 |
| `triples` | list[[s,p,o]] | 1—2 跳三元组，均为 `Q...`/`P...` 形式（URI 剥离前缀）。**允许多条 `(seed, hop)` 响应的并集**（244/1,090 条记录含多个 seed） |
| `query` | str | 主 seed 的原始查询语句（完整 SPARQL 原样保存） |
| `fetched_at` | str | 该记录抓取时间戳（取该记录各响应中最早者），ISO 8601 带时区 |
| `primary_response_sha256` | str | **仅对应主 seed 的 2 跳响应**（无 2 跳时为主 seed 的 1 跳响应）；不得据此校验整条 `triples` |
| `response_sha256s` | list[str] | **贡献该 `triples` 并集的全部成功响应哈希，与 `seeds[]` 一一对应且保序**（每 seed 按 hop1、hop2 顺序展开） |

补充字段（便于排错，不替代上面字段）：`qid`、`split`、`hop`、`http_status`、`attempts`、`latency_ms`、`result_rows`、`source`、`labels`、`truncated`（见 S3.4）。

**一致性要求（v1.1.2 改写）**：
1. 每条边必须可回溯到**某一次成功响应**：该响应哈希登记在 `seeds[]` 的逐响应条目与 `response_sha256s` 中，且两者顺序、长度一致。
2. `primary_response_sha256` 只描述主 seed 的一次响应，**不再承担"整条记录同源"的校验职责**；整条校验以 `response_sha256s` 为准。
3. 重试后以最终成功响应为准，并记录 `attempts`；同一 `(seed, hop)` 不得混用两次不同响应拼装。

### S3.4　2 跳截断口径（v1.1.2 新增，M4）

高度数种子的 2 跳邻域无法全量展开，抓取按以下硬参数截断，必须在 manifest 与论文中如实记录：

| 项 | 值 | 说明 |
|---|---|---|
| 2 跳行上限 | `HOP2_ROW_LIMIT = 2000` | 单次 hop2 查询最多返回 2,000 行 |
| 2 跳邻居上限 | `HOP2_MAX_MIDS = 80` | 按 `(谓词号, 宾语号)` 排序取前 80 个中间节点展开 |
| 截断标记 | `truncated: true/false`（逐记录）+ `truncated_by: "rows"|"neighbors"|"both"|"none"` | 四分类互斥：仅撞行上限 `rows`、仅撞邻居上限 `neighbors`、两者同时命中 `both`、未截断 `none`；`len(rows) == 2000` 边界须结合 `mids_expanded == 80 and len(mids) < mids_total` 区分"恰好满"与"被截断" |
| manifest 统计 | `truncated_records.{dev,test,train,total}`（行上限口径）+ 顶层 `truncated_by.{both,rows,neighbors,none}`（四分类）+ `splits[].truncation`（结构见 S4） | 供论文表 2 与局限直接引用 |
| 实测命中（v1.1.3） | 记录级 **any_truncated 485 / 1,090 = 44.5%**；四分类 **both 346 / rows 121 / neighbors 18 / none 605** | 节点 3 终验产物实测 |

**三个统计口径（定论，论文与附录 A 引用时不得混用）**

| 口径 | 数值 | 定义 |
|---|---|---|
| `truncated_records` | **467**（dev 41 / test 94 / train 332） | **命中行上限**的记录数 = `both + rows` = 346 + 121 |
| `neighbor_capped` | **364** | **命中邻居上限**（80 个中间节点）的记录数 = `both + neighbors` = 346 + 18 |
| `any_truncated` | **485** | **任一上限命中**的记录数 = `both + rows + neighbors` = 346 + 121 + 18；`none` = 605，合计 1,090 |

说明：`both` 指行上限与邻居上限同时命中，故在 467 与 364 中各计一次；`rows` 为"仅行上限"、`neighbors` 为"仅邻居上限"。四分类互斥，`both + rows + neighbors + none = 1,090`，与 `any_truncated + none = 1,090` 自洽，不存在口径矛盾。

**排序不确定性风险（必须写进论文局限）**：
- `LIMIT 2000` 当前**未加 `ORDER BY`**，服务端可返回任意 2,000 行子集；本次靠响应哈希冻结结果，可复现**本次产物**，但**重跑不保证一致**。
- 邻居截断按 `(谓词号, 宾语号)` 升序，系统性偏向低号谓词（如 `P31/P17/P279`）与低号实体，多跳路径多样性被压缩，影响 B2/P1/Full 的"相同查询预算、相同候选上限"公平性论述。
- 实测截断**未造成答案可得性下降**（截断组 43.7% vs 未截断组 41.6% 的答案出现在三元组宾语中），故定性为"广度与可复现"问题，不是数据缺失问题。
- 处理二选一并写入 manifest `params`：① 给 hop2 加确定性 `ORDER BY ?o1 ?p2 ?o2`（需评估服务端耗时）；② 按 mid 分批查询（天然确定）。**当前实现为"哈希冻结 + 无 ORDER BY"**，须在局限中明确。
- 论文局限建议写法：「高度数种子（如国家、人物）的 2 跳邻域为按谓词与宾语 QID 升序的部分展开，单次 2 跳最多 2,000 行、最多 80 个中间节点，44.5%（485/1,090）的样本受至少一类截断影响（其中撞行上限 467 条、撞邻居上限 364 条）；该截断压低路径多样性，但实测未降低答案在证据中的可得率（43.7% vs 41.6%）。」

---

## S4　manifest 字段（§5.5、§3.6、附录 A）

`data/snapshot/manifest.json` 结构（字段名固定，供表 2 直接引用）。v1.1.3 起 `manifest_version` 取 `1.2.0`（较 1.1.0 增 `truncation`、`labels`、`labels_refresh_window`，并将 `hop2_order_by` 改为布尔），旧快照须按新字段重新生成 manifest（命中缓存即可，无需重抓）：

```json
{
  "manifest_version": "1.2.0",
  "project": "hi-wikidata-multihop-qa",
  "source": {
    "name": "qlever-wikidata",
    "endpoint": "https://qlever.dev/api/wikidata",
    "spec_endpoint": "https://qlever.cs.uni-freiburg.de/api/wikidata",
    "stats_url": "https://qlever.dev/api/wikidata?cmd=stats",
    "index_id": "wikidata-dump-23.11.2026-git024e571",
    "index_num_triples": 18002750367,
    "index_num_triples_latest": 18002750367,
    "index_description": "wikidata-2026-11-23 (18,002,750,367 triples, LIVE)",
    "index_observed_at": "<读取 stats 的时刻，不是首抓时刻>",
    "note": "第三方全量 Wikidata 索引镜像；非官方 query.wikidata.org 端点；见 S7.1"
  },
  "params": {"max_hops": 2, "qps": 1, "max_retries": 3, "user_agent": "<固定 UA>", "timeout_s": [10, 60], "hop2_row_limit": 2000, "hop2_max_mids": 80, "hop2_order_by": false},
  "data_version": {
    "processed_files": {"train": "<sha256>", "dev": "<sha256>", "test": "<sha256>"},
    "raw_files": {"mintaka_train.json": "<sha256>", "mintaka_dev.json": "<sha256>", "mintaka_test.json": "<sha256>", "evaluate.py": "<sha256>"}
  },
  "fetch_window": {"start": "<全部记录 fetched_at 最小值>", "end": "<全部记录 fetched_at 最大值>"},
  "assembly_window": {"start": "<各划分 assembled_at 最小值>", "end": "<各划分 assembled_at 最大值>"},
  "labels": {"file": "labels.jsonl", "sha256": "<sha256>", "records": 60000, "bytes": "<bytes>", "window": {"start": "...", "end": "..."}},
  "labels_refresh_window": {"start": "2026-12-27T14:51:03+08:00", "end": "2026-12-27T15:17:41+08:00", "requests": 287},
  "truncated_records": {"dev": 41, "test": 94, "train": 332, "total": 467},
  "truncated_by": {"both": 346, "rows": 121, "neighbors": 18, "none": 605},
  "splits": {
    "dev": {"file": "dev.jsonl", "records": 98, "expected": 98, "failed": 0, "sha256": "<sha256>", "fetch_window": {"start": "...", "end": "..."}, "assembled_at": "...",
            "truncation": {"rows": "<n>", "neighbors": "<n>", "both": "<n>", "none": "<n>", "total_records": 98, "truncated_records": 41, "any_truncated": true}},
    "test": {"file": "test.jsonl", "records": 220, "expected": 220, "failed": 0, "sha256": "<sha256>", "fetch_window": {"start": "...", "end": "..."}, "assembled_at": "...",
             "truncation": {"rows": "<n>", "neighbors": "<n>", "both": "<n>", "none": "<n>", "total_records": 220, "truncated_records": 94, "any_truncated": true}},
    "train": {"file": "train.jsonl", "records": 772, "expected": 772, "failed": 0, "sha256": "<sha256>", "fetch_window": {"start": "...", "end": "..."}, "assembled_at": "...",
              "truncation": {"rows": "<n>", "neighbors": "<n>", "both": "<n>", "none": "<n>", "total_records": 772, "truncated_records": 332, "any_truncated": true}}
  },
  "totals": {"requests": 1674, "records": 1090, "failed": 0, "scope": "cumulative"},
  "status": "complete",
  "created_at": "...",
  "generated_by": "src/snapshot/fetch_subgraph.py@<git_commit>"
}
```

硬规则：
1. `status` 取 `partial|complete`；`partial` 只允许出现在 12/28 之前，且每划分须满足 `records + failed == expected`。
2. `index_id` / `index_num_triples` / `index_description` / `index_observed_at` 不可省略：镜像索引与官方 dump 不等价，必须在论文表 2 与局限章节声明（数据源已确认采用 QLever；`index_id` 由 `?cmd=stats` 派生且**不含三元组数**，获取规则见 S7.1）。
3. `fetch_window` 必须是**记录内 `fetched_at` 的真实极值**，不得用装配时间代替；装配动作另记 `assembly_window` / `assembled_at`。两者混写即视为 manifest 失真（审查 M1）。
4. `truncated_records` 只含 `{dev,test,train,total}` 四个键，`sum(dev,test,train) == total == 467`（**行上限口径**，见 S3.4 三口径表）；四分类单列在顶层 `truncated_by`（`both/rows/neighbors/none`，互斥且 `both+rows+neighbors+none == 总记录数`）。`splits[].truncation` 必须满足 `rows + neighbors + both + none == total_records` 且 `truncated_records == rows + both`、`any_truncated == (rows + neighbors + both > 0)`，并与顶层 `truncated_by` 对账。**`truncated_records` 不得承载四分类子键（无 `by_type`），附录 A 与表 2 抄录时按此结构。**
5. `params.hop2_order_by` 为布尔值，`false` 表示 hop2 查询**未加 `ORDER BY`**（可复现性依赖响应哈希冻结，见 S3.4）；若改为确定性排序须置 `true` 并在 `note` 说明。
6. `labels` 与 `labels_refresh_window` 不可省略：前者登记标签产物（`file`/`sha256`/`records`/`bytes`/`window`），后者登记补标签轮次的真实时间窗与请求数（实测 2026-12-27 14:51:03—15:17:41，287 次）；标签缺失情况须与 S7.2/局限中的"标签可得性"表述一致。
7. `totals.scope` 必须显式标注 `this_run` 或 `cumulative`；若为累计（含多轮补抓），须与 `fetch_window`、`assembly_window`、`labels_refresh_window` 一起解读，禁止用装配耗时反推请求速率。
8. manifest 每次重新生成覆盖写，历史版本以 git 提交保存，不手工编辑。
9. 附录 A 的实验记录表字段 `snapshot` 直接引用本文件 `manifest_version` + 各划分 `sha256`（§附录 A）。

---

## S5　表 1 统计口径（§3.2 末段、§3.1、§7.3 表 1）

`results/table1_stats.json` 必含以下块，`table1_stats.md` 为同内容的可读版（论文表 1 直接取数）：

| 块 | 键 | 口径 |
|---|---|---|
| 数据集元信息 | `language`、`license`、`dataset`、`repo_url`、`download_date`、`evaluate_script_sha256` | 语言 `hi`；许可 `CC BY 4.0`；仓库写 `amazon-science/mintaka`（已迁移，见 `01` D2） |
| 官方划分 | `official_counts.{train,dev,test}` | 14000 / 2000 / 4000，来自文件行数 |
| 复杂度类型实测清单 | `complexity_types.{split}` = `{类型: 条数}` | **实测 9 类**：ordinal / count / generic / superlative / difference / intersection / comparative / multihop / yesno；与计划书"8 类"不一致时以此为准并在正文说明（§3.1） |
| 筛选瀑布 | `filter_funnel.{split}` = 有序 6 项 | 顺序固定：`total` → 保留通过条件 1 后 → 条件 2 后 → 条件 3 后 → 条件 4 后 → 条件 5 后（即最终条数）。**顺序固定、逐级取交集**，不得并行统计导致重复计数 |
| 排除原因 | `excluded_by_reason.{split}` = `{reason: n}` | **6 个原因码，仍按"首次失败"互斥归因**：`missing_hi_translation`（条件 1）、`not_multihop`（条件 2）、`non_entity_answer`（条件 3）、`no_question_entity_qid`（条件 4）、`missing_gold_answer`（条件 5 子类 a）、`no_answer_qid`（条件 5 子类 b）。各原因之和 = total − 筛后条数。条件 5 的拆分口径见下方说明 |
| 官方答案缺失清单 | `results/excluded_missing_answer.jsonl` | 记录被判 `missing_gold_answer` 的 `{split, qid, category}`，供失败分析与拒答评价引用（§3.5、§6.3） |
| 类别分布 | `category_distribution.{split}` = `{category: 筛后条数}` | 8 类全列（movies/music/sports/books/geography/politics/videogames/history），缺失类别写 0 |
| 答案 QID 数量分布 | `answer_qid_count_distribution.{split}` = `{"1": n, "2": n, ...}` | 以筛后集合计；dev 实测 `{"1": 92, "2": 6}` |
| 子集规模 | `strict_counts.{split}`、`unique_seed_entities.{split}` | 772/98/220；519/98/192 |
| 泄漏核对 | `id_overlap` = `{train_dev: 0, train_test: 0, dev_test: 0}`、`union_ids`、`official_total_sum` | 三个都必须为 0；`union_ids == official_total_sum == 20000` |
| 兜底声明 | `fallback_applied` = `false`、`fallback_reason` = `"test=220 >= 150"` | 兜底未触发（§3.2） |
| 标签可得性 | `answer_hi_label_coverage.{split}` = 比例 | 支撑"展示回退英文"的说明；dev 实测 55/98 |

其它口径要求：
- 所有计数由脚本从 JSONL/原始 JSON 直接算出，**禁止手填**；`table1_stats.md` 由脚本生成（§6.4-5"论文不手工改写数值"）。
- 复杂度类型、类别、原因三处枚举必须"缺失即 0"，保证表 1 行列稳定。
- 原因码呈现顺序必须与执行顺序一致（条件 1→5），不得把 `missing_hi_translation` 排到最后、也不得把条件 4 与条件 5 合并成一句表述。

**条件 5 的拆分说明（`missing_gold_answer` vs `no_answer_qid`）**

- 与五条件的关系：`missing_gold_answer` **不是第六条筛选条件**，而是 §3.2 条件 5（"`answer.answer` 中至少有一个以 Q 开头的 QID"）因官方数据缺失而失败的子类；判定顺序、互斥归因、漏斗口径完全不变，只把条件 5 的失败原因细分为两支：
  - `missing_gold_answer`：`answer.answer` 为 `null` 或空列表——官方未给出金标准答案；
  - `no_answer_qid`：`answer.answer` 非空但其中没有以 Q 开头的字符串元素——答案存在但非实体 QID。
- 为什么要拆（§3.5、§12.1）：前者属"数据缺失"，论文必须能说明"这 9 条 test 样本因官方金标准缺失被排除、未计入分母"，且与"Wikidata 不可达/知识缺失"失败类型区分开；若不拆，读者会误读为"答案非实体"。
- 实测（节点 2 产物，审查独立复算一致）：条件 5 失败共 train 40 / dev 2 / test 9 = 51 条，**全部为 `missing_gold_answer`**，故 `no_answer_qid` 当前为 0 / 0 / 0。另 train 有 1 条 `answer.answer` 为 null 的 multihop+entity 记录在条件 4 已先失败（首因归因），不计入条件 5；因此"`answer.answer` 为 null 的 multihop+entity 记录"总数是 train 41 / dev 2 / test 9。
- 表 1 必须增一句："test 9 条（train 40 / dev 2）因官方金标准答案缺失被排除，未计入分母"，并把 `qid` 清单落盘到 `results/excluded_missing_answer.jsonl`。

---

## S6　数据验收检查项（§3.6 七条 → 可执行）

| # | 计划书原文要求 | 可执行检查 | 通过判据 |
|---|---|---|---|
| 1 | 三份 JSONL + 统计表；记录脚本、运行命令、数据版本/下载日期/哈希 | 产物齐备 + `data/README.md` 含四要素 | 文件存在；README 四要素齐全；`results/table1_stats.json` 可解析 |
| 2 | 抽查 20 条印地语、QID、标签；Unicode（天城文）正常 | 固定种子随机抽 20 条，人工过目 + `unicodedata` 断言 | 天城文码位落在 `U+0900–U+097F`；问题与答案对应正确；抽查清单存 `results/spotcheck20.md` |
| 3 | 导出一次含天城文 PDF，确认无方框乱码、字体嵌入 | 生成含 1 页天城文样例 PDF，`pdffonts` 查看嵌入 | 字体非空且 `emb` 列为 yes；画面无方框；缺字体先装 Noto Sans Devanagari |
| 4 | train/dev/test 的 id 无重叠，筛选未造成泄漏 | 读取三个 `ids/{split}_ids.txt` 求交集 | 三个交集均为 0，并集 20000 |
| 5 | 测试时系统输入不含 `answer_qids`、`answer_labels` | 代码断言：预测入口只接收 `question_hi + gold_entities + qid` | 单测覆盖"传入 answer 字段即抛错"或结构上不可达 |
| 6 | 备 20 条 dev 冒烟集，仅用于排错 | `data/smoke/dev_smoke20.jsonl` 从 dev 98 条中固定种子抽取 | 20 行；`id` 与 dev 一致；与最终指标口径隔离 |
| 7 | 保留"Wikidata 不可达/无路径"样本标签 | 快照阶段对空结果样本标 `unreachable: true` 与 `fail_type` | 失败样本仍留在分母，单独归类统计，不删除（§3.5、§11） |

追加两项（本节点提出，不属新增范围）：
- 快照断网可读：断开网络后 `src` 侧仅用 `data/snapshot/` 即可加载，返回非空子图。
- 快照 30 条在线一致性校验：在节点 4（快照验收）执行，结果写入 `results/snapshot_consistency30.md` 并供论文表 2 引用（§5.5）。

---

## S7　数据源适配（已确认：QLever，用户确认日期 2026-12-27，§3.1/§5.5）

**确认结论**：数据源采用 **QLever Wikidata 端点**，实际请求地址为 `https://qlever.dev/api/wikidata`（原 `https://qlever.cs.uni-freiburg.de/api/wikidata` 现返回 308 跳转，保留为 `source.spec_endpoint`）。该确认于 2026-12-27 由用户作出，S7 自此为正式口径（不再挂 [待确认]），可直接写进论文表 2 与局限章节。

**当前索引（2026-12-27 经 `?cmd=stats` 读取）**：`wikidata-2026-11-23`，**18,002,750,367 条三元组**，状态 **LIVE**；派生 `index_id` 形如 `wikidata-dump-23.11.2026-git<hash>-18004042837triples`。

**已实测可用的查询形态**（供开发直接照抄，`PREFIX` 必须显式声明）：

```sparql
PREFIX wd:   <http://www.wikidata.org/entity/>
PREFIX wdt:  <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?x ?lab WHERE {
  wd:Q24871 wdt:P57 ?x .
  ?x rdfs:label ?lab .
  FILTER(lang(?lab) = "hi")
} LIMIT 3
```

- 2 跳实测：`wd:Q24871 wdt:P57 ?x . ?x wdt:P19 ?y` 返回 `Q42574 → Q1027634`，与计划书 §3.1 的验证路径一致。
- **限制**：QLever 不支持 `SERVICE wikibase:label`（返回 400 "Prefix wikibase was not registered"）；标签必须用 `rdfs:label` + `FILTER(lang(...))`，或按 QID 批量取标签后本地补全。

### S7.1　`index_id` / `index_observed_at` 的获取方式（v1.1.4 修订，M3、X2）

基线索引不是官方 dump，四个字段必须落进 manifest 的 `source`（字段名与结构按 S4，不新增文件）：

| 字段 | 获取方式 | 写入要求 |
|---|---|---|
| `endpoint` | 实际请求地址 `https://qlever.dev/api/wikidata`（原 `qlever.cs.uni-freiburg.de` 现返回 308，不再作为请求地址） | 写实际调用值 |
| `spec_endpoint` | 保留原规格地址 `https://qlever.cs.uni-freiburg.de/api/wikidata` | 写常量，供读者对照 308 迁移 |
| `stats_url` | `https://qlever.dev/api/wikidata?cmd=stats`，返回索引描述文本 | 写完整 URL |
| `index_id` | 由 `?cmd=stats` 响应**派生**：取 dump 日期与 git 短哈希拼成 **`wikidata-dump-<dump日期>-git<hash>`**，**不追加三元组数后缀**；并用页面 Index statistics 面板复核 dump 日期与哈希 | 原样写入；派生规则写入 `note` |
| `index_num_triples` | `?cmd=stats` 当前读数（如 18,002,750,367），**单列字段** | 原样写入，不改写数字 |
| `index_num_triples_latest` | 最近一次 `?cmd=stats` 读数，用于记录 LIVE 索引的漂移 | 仅在重新读取 stats 时更新；与 `index_id` 解耦 |
| `index_description` | `?cmd=stats` 原文摘要，如 `wikidata-2026-11-23 (18,002,750,367 triples, LIVE)` | 原样写入，不改写数字 |
| `index_observed_at` | **读取 `?cmd=stats` 的时刻**（不是首次抓取时刻，也不是装配时刻），脚本生成 ISO 8601 带时区 | 与 `fetch_window.start` 区分记录，禁止混用 |
| `note` | 固定含五项：`third-party full Wikidata index`、`not query.wikidata.org`、`index_id derived from ?cmd=stats`、`panel cross-checked at <时间>`、`triples count kept out of index_id (LIVE index drifts)` | 不可省略 |

- **为什么不把三元组数并入 `index_id`（v1.1.4 定论）**：该索引为 LIVE，三元组读数会随编辑持续增长；若把数字并入 ID，同一索引会因读数变化产生不同 ID，破坏"ID 标识索引版本"的语义与跨轮次可比性。故 `index_id` 只承载 dump 日期与 git 哈希，三元组数用 `index_num_triples` / `index_num_triples_latest` 单列表达"读数时刻 + 读数"。
- 兜底规则：若 `?cmd=stats` 不可用，退化为人抄 Index statistics 面板并置 `index_observed_at` 为抄录时刻；两者都拿不到时 `index_id` 写 `unverified:<日期>` 并在 `note` 说明，**禁止编造哈希或日期**。
- 复核证据（stats 原始响应或面板截图）随节点 4 的 `docs/snapshot_acceptance.md` 留档，不新建文件。

### S7.2　论文写法示例（v1.1.2 增补截断局限）

> 本文的证据子图由 QLever Wikidata SPARQL 端点（`https://qlever.dev/api/wikidata`）检索并离线快照化，该端点为第三方维护的 Wikidata 全量索引镜像，索引版本为 `wikidata-2026-11-23`（18,002,750,367 条三元组，LIVE），观测时间为 `⟨index_observed_at⟩`，与 Wikimedia 官方端点（`query.wikidata.org`）的实时结果可能存在版本差异；受 2 跳展开预算限制（单次最多 2,000 行、最多 80 个中间节点），44.5%（485/1,090）的样本其 2 跳邻域为部分展开（其中撞行上限 467 条、撞邻居上限 364 条），路径多样性弱于全量邻域。

- 必须在表 2（环境与参数）与"局限"各出现一次，措辞可压缩但三要素不可省：**第三方镜像 + 索引版本与观测时间 + 截断局限**。
- 截断比例必须与 manifest 的 `truncated_records.total / records` 一致（S3.4、S4 硬规则 4）。
- **禁止写法**："通过 Wikidata 官方 SPARQL 端点实时查询"、"数据实时同步自 Wikidata"、"完整 2 跳邻域"。

### S7.3　实现要求

- 抓取模块把 `endpoint`、`spec_endpoint`、`stats_url`、`index_id`、`index_description`、`index_observed_at`、`note` 写入 manifest 的 `source`（S4），并把该字段原样回显在 `/api/config` 的公开配置中（§5.3，不得回传密钥）。
- 代码层保留 `source.name` 与 `source.endpoint` 两个变量，便于日后切换到官方端点而不动下游；当前默认值即 QLever（`qlever.dev`）。
- 论文层：表 2 与局限章节按 S7.2 写法执行；凡引用"Wikidata 知识缺失/路径不可达"时，须说明该判定基于本镜像索引的观测时间点（§3.5、§11）。

---

## S8　偏差登记（与计划书口径不一致处，开发按本表执行）

| 编号 | 计划书原文 | 实测/本规格 | 处理 |
|---|---|---|---|
| S8-1 | §3.1、A2："8 类复杂问题" | 三划分实测均 9 个 `complexityType` 取值 | 按 §3.1"以脚本 enumerate 为准"：表 1 写 9 类并说明；不改计划书原文 |
| S8-2 | §5.5："train 按 category 分层抽样 1,000 条" | 严格筛选后 train 仅 772 | 取 772 全量，表 1/表 2/manifest 注明 |
| S8-3 | §3.1 引用 `amazon-research/mintaka` | 已 301 迁移至 `amazon-science/mintaka` | README/论文用新地址并注明迁移；脚本指向新地址 |
| S8-4 | §3.1、§5.5 默认官方 SPARQL 端点 | 官方端点在本环境不可达，QLever 可用 | 已由用户于 **2026-12-27** 确认采用 QLever，按 S7（含 S7.1 索引字段获取、S7.2 论文写法）执行；不再挂待确认 |
| S8-5 | §8 标注 12/26"仓库与环境搭建已完成" | 仓库私有、无项目骨架、依赖零安装 | 状态更正为未完成；改由 `02_今日任务单.md` 的基线缺口跟踪项 G1（转 public）/G2（依赖安装）/G3（天城文字体）闭环，不占节点编号 |
| S8-6 | §1.1、§12.2 要求公开仓库 | 当前 `private: true` | 必须在 1/9 前转 public，收工复查 |
| S8-7 | §3.4 表 9 字面：`gold_entities` 取 `questionEntity[].name（entityType=entity）`、`answer_qids` 取 `answer.answer[].name`、`answer_labels` 取 `answer.answer[].label` | 实现与本节冻结口径一致地**收窄**为"仅 Q 开头 QID、按 QID 同序对齐"（S2.2）。受影响：`gold_entities` 丢弃非 QID 实体的样本 train 7 / dev 0 / test 2；`answer_qids` 与 `answer_labels` 剔除数 0 / 0 / 0 | 解释：表 9 写的是"取值来源"，未规定非 QID 元素的去留；本项目设定为"给定起始实体 QID"+ kg 模式 QID 匹配，非 QID 元素不参与建图与评价，故在字段层收窄，属**契约明确化**而非范围扩大/缩小。处理：以 S2.2 为准，不新增 `question_entities_raw`/`answer_names_raw`；表 1 必须声明 train 7 / dev 0 / test 2 与剔除数 0；计划书原文不改，等 v1.2 一并同步措辞。依据 `reviews/node2_review.md` M2 |
| S8-8 | §5.2 建议 `src/data/`、`results/`；§6 D6 同 | 节点 2 实际落在 `scripts/` 与 `reports/` | **路径以 S2.1 为准**：产物最终归位 `src/data/`（脚本）与 `results/table1_stats.*`（表格）；节点 3 开工前完成迁移或在 `data/README.md` 登记映射，README 复现命令不得出现个人绝对路径（审查 S8、S11）。依据 `reviews/node2_review.md` S11 |
| S8-9 | v1.1.1 S7/S4 固定端点 `https://qlever.cs.uni-freiburg.de/api/wikidata`；`index_id` 采自页面面板人工抄录 | 该地址现返回 **308** 跳转，实际请求地址为 `https://qlever.dev/api/wikidata`；`index_id` 由 `?cmd=stats` 派生并拼接 dump 名/git 短哈希/三元组数，面板仅用于复核 | 端点以 `endpoint`（qlever.dev）为实际请求值、`spec_endpoint` 保留旧地址备查；`index_id` 派生规则与 `stats_url` 写入 manifest（S4、S7.1）；`index_observed_at` 定义为 **stats 读取时刻**，不再取首抓时刻。依据 `reviews/node3_review.md` M3 |
| S8-10 | v1.1.1 S3.1 记"约 809 个唯一起始实体" | 809 为**各划分唯一实体数之和**（98+192+519）；**全局唯一 687**，跨划分复用 122（与缓存文件数 687 一致） | 以 687 为准：S3.1 分列 98/192/519 与全局 687；请求预算按 687×2+标签≈1,674 估算；论文表 2 引用 687，不写 809。依据 `reviews/node3_review.md` S6 |
| S8-11 | §附录 A 的 `git_commit` 字段（每次运行必须记录代码提交哈希） |节点 5 修复期间项目根 `<WORK>` **尚无 `.git`**，`run_meta.git_commit` 不可得；当前以 **`code_fingerprint_sha256`（`src/`+`scripts/` 源码指纹）+ `config_sha256`（生效配置指纹）** 双指纹替代 | ① 未 git 化期间 `run_meta` 必须同时写 `code_fingerprint_sha256`、`config_sha256`，并置 `git_commit: null` + `git_state: "unversioned"`，禁止伪造哈希；② **节点 8 冻结前**完成 `git init`（默认分支 `main`）并打 **`v0.1`** annotated tag，此后 `run_meta` 恢复写真实 `git_commit`，并保留双指纹以便交叉核对；③ 双指纹算法与打包范围须写入 `docs/env_baseline.md`，保证他人可用同一脚本复算；④ 推送 `Lmn2791113/My-Repository` 时的大文件清理（`data/raw` 46MB、`data/snapshot` 100MB 不入库）、无关目录（`checkin-tools/`）移出、`private → public` 切换、干净 clone 复现测试**属节点 15**，本节点与节点 8 均不做；⑤ 论文表 2 / 附录 A 在节点 8 前的运行记录，出处写"双指纹 + 冻结后 commit"，不得写成"已提交 commit"。依据节点 5 修复记录（官方 kg 口径 0.30、cap 4,000/1,200、失败 8 类重分、单测 14/14）与计划书 §5.4、§10.2、附录 A |
| S8-12 | v1.1.7 及以前的 S10.1 输出字段表：`…/abstained/latency_ms`，per_item 用 `gold_in_answer_pool`，失败分类 8 类 | 节点 7 实现已改为：predictions **16 字段且无 `latency_ms`**（另存 `node7_latency.jsonl`/`node7_timing.json`）、新增 `target_depth_used`；per_item 改名 **`gold_in_pool`** 并新增 `pool_size`/`pool_excluded`；失败分类扩为 **9 类**（含 `pool_excluded`）；新增 `node7_p1_astar_runs.jsonl`、`node7_p1_astar_trace.jsonl[.gz]`、`node7_failure_cases.md` | 以 S10.1/S10.2（v1.1.8）为准：表 3/表 4 与附录 A 按新字段表抄录；`gold_in_answer_pool` 为旧名，**不得**在新产物中继续出现；延迟只在 `node7_latency.jsonl`/`node7_timing.json` 读取，预测文件与 trace 用于 `sha256` 复现 |
| S8-13 | `v0.1` tag 为冻结锚点（§12.1），tag 消息记"kg Hits@1 0.30" | **重打已完成**：旧 `7bc0e5e` → 新 **`7a6f0d0`**（tag 未推送远端故允许重打，`git describe --tags` = `v0.1`）；tag 消息中的 **0.30 是节点 6 的 20 条冒烟值（`results/first_metrics.json`, n=20）**，**Full dev 8.16% 单列**，二者非同一数据集 | tag 消息固定为"`v0.1 frozen: manifest 39ff42e4..., snapshot 1,090 recs, smoke kg Hits@1 0.30 (n=20); Full dev Hits@1 8.16% (node8)`"（已落地，本次不改 tag）；论文表 2 引用 Full 时注明来自 dev 全量而非冒烟；README"版本/指标"处同口径一行 |
| S8-14 | 附录 A 仅一个 `git_commit` 字段 | 同一节点 8 存在两类提交：**产出指标的提交 `103dd8b`**（写进 `run_meta.git_commit`）与 **tag 冻结提交 `7a6f0d0`**（`v0.1` 指向），二者不同 | 一句话口径写进 `docs/env_baseline.md` 与附录 A 脚注：**"`run_meta.git_commit` 记录产出该次指标的提交；`v0.1` tag 指向代码冻结提交（`7a6f0d0`），二者可以不同"**；查指标看 `run_meta`，查冻结版本用 `git describe --tags`，不得互相替代 |

**S8-11 执行口径（已确认 2026-12-27，节点 8 照此执行，不再二次确认）**

- **提交身份**：沿用 My-Repository 现有本地配置 `traeagent <traeagent@users.noreply.github.com>`（实测 `git config --get user.name/user.email` 与最近提交作者一致），**不新造邮箱**；不得使用运行环境的 `GIT_COMMITTER_*` 变量覆盖。
- **入库（保留）**：`src/`、`scripts/`、`configs/`、`tests/`、`docs/`、`reports/`、`data/processed/`（744KB）、`data/smoke/`、`data/snapshot/manifest.json`、`results/*.json`、`results/*.md` 汇总、`requirements*.txt`、`README.md`。
- **排除**：`data/raw/`（46MB）、`data/snapshot/*.jsonl`（100MB）、`cache/`、`.venv/`、运行日志（`fetch_log.jsonl` 等逐次日志）、密钥（`*.key`/`.env*`）、`__pycache__/`、`.pytest_cache/`、`*.pyc`、系统文件。
- **步骤**：0 前置（`.gitignore` 落地 + 双指纹可独立复算）→ 1 `git init -b main` 并按上表 `git add -A`、确认无大文件 → 2 首提 → 3 用首提哈希替换 `run_meta.git_commit` 并**复跑一次 evaluate 确认指标不变**（kg Hits@1 0.30 等既有值）→ 4 打 `v0.1` annotated tag。
- **tag 消息固定文本**：**以 S8-13 为准**——`v0.1 frozen: manifest 39ff42e4..., snapshot 1,090 recs, smoke kg Hits@1 0.30 (n=20); Full dev Hits@1 8.16% (node8)`；tag 后禁止 amend/rebase/改写历史，后续走 `feat/*` 且 `--no-ff` 合并。
- **节点 8 验收**：`git status` 干净、`git ls-files` 无 `data/raw` 与 `data/snapshot/*.jsonl`、无密钥；`du -sh .git` 记录在案；`run_meta.git_commit` 为真实哈希且双指纹一致；`git describe --tags` 返回 `v0.1`。
- **明确不做（节点 15）**：`git remote add`/`push`、`checkin-tools/` 迁出、`private → public`、Release 与干净 clone 复现、快照是否作为 release asset 分发。

---

## S9　开工前自检清单（开发照勾）

- [ ] `data/raw/mintaka/` 三文件 + `SHA256SUMS` 就位，哈希与 `01` 第 3 节一致
- [ ] `data/processed/*.jsonl` 行数 772 / 98 / 220
- [ ] `ids` 三文件两两交集为 0，并集 20000
- [ ] `results/table1_stats.json` 含 S5 全部块，`fallback_applied: false`
- [ ] `excluded_by_reason` 为 6 个原因码，且 `missing_gold_answer` 与 `no_answer_qid` 分开计数（实测 51 条全部落在 `missing_gold_answer`）
- [ ] `results/excluded_missing_answer.jsonl` 存在，`qid` 数 = train 40 / dev 2 / test 9
- [ ] `gold_entities` 与 `answer_qids` 全部为 Q 开头字符串；`answer_labels` 键序列与 `answer_qids` 完全相同
- [ ] 产物路径符合 S2.1（`src/data/`、`results/`），或已在 `data/README.md` 登记路径映射
- [ ] `data/snapshot/manifest.json` 含 `source.endpoint` / `spec_endpoint` / `stats_url` / `index_id`（不含三元组数）/ `index_num_triples` / `index_num_triples_latest` / `index_description` / `index_observed_at`，且 `index_observed_at` 为 stats 读取时刻（S7.1）
- [ ] `manifest.fetch_window` 与 `assembly_window` 均存在，`fetch_window` 为记录内 `fetched_at` 真实极值（S4 硬规则 3）
- [ ] `manifest.truncated_records` 逐划分给出且与 `total` 自洽（实测 41/94/332，合计 467）
- [ ] 快照每记录含 `seed_qid / seeds / triples / query / fetched_at / primary_response_sha256 / response_sha256s / truncated`
- [ ] `response_sha256s` 与 `seeds[]` 长度一致、顺序一致，且每条边可回溯到其中某次响应
- [ ] 断网可读快照并可构造候选子图（不下发在线请求）
- [ ] 20 条 dev 冒烟集固定种子抽取并记录种子
- [ ] 天城文 PDF 样例通过（字体已嵌入）
- [ ] 数据源已确认（QLever，2026-12-27）；`manifest.source.index_id` 与 `index_observed_at` 按 S7.1 获取并写入，论文写法按 S7.2

---

## S10　节点 7/8 可执行口径（只补计划书未写死处；§6.1、§4.3、§4.4、§5.3）

**S10.1 三基线定义与差异**（同快照、同 `max_edges=4000`/`max_candidates=1200`、同金标 QID 起点，只改证据获取方式）

| 系统 | 候选子图 | 排序依据 | 与前一档的唯一差异 |
|---|---|---|---|
| B1 | 仅 1 跳 truthy 边（`wdt:` 直连） | 边支持度↓、跳数↑、QID↑ | 隔离"简单邻域" |
| B2 | 1—2 跳 truthy 边，先 hop1 后 hop2 按 `(p,o)` 截到 cap | 同 B1 | 隔离"多跳子图"（唯一差异 = 是否含 2 跳边） |
| B3 | 同 B2 的边集 | **先按关系线索命中过滤/加权**再排序 | 隔离"关系语义检索"（唯一差异 = 是否用线索） |

- 三者必须共用同一 cap 与同一答案候选上限，`gold_dropped_by_cap` 逐系统记录；cap 先于排序生效（沿用节点 5 复查 M2 结论）。
- 输出字段统一（v1.1.8，与实现一致）：`predictions_{system}_{split}.jsonl` 为 **16 字段**——`qid/system/pred_qid/pred_label/answer_text/evidence_path/raw_score/calibrated_conf/abstained/hop/path_cost/path_support/cue_hit/matched_cues/n_candidates/target_depth_used`；**`latency_ms` 不再内嵌**，另存 `results/node7_latency.jsonl`（逐条逐系统）与 `results/node7_timing.json`（汇总），使预测文件可直接 `sha256sum` 稳定复现。
- **`calibrated_conf` 口径（v1.1.8）**：B1/B2/B3/P1 **未校准，统一写 `null`**（**不得复用 `raw_score` 冒充**校准置信度）；Full 写 OOF/Platt 校准概率，`raw_score` 仍另列原始分数。表 3/表 4 与 API `/api/ask` 的 `calibrated_confidence` 同此口径（未校准系统返回 `null`）。
- 配套产物：`results/node7_dev_metrics.json`（指标，含 `pool_mode_counts`/`cue_split`/`answer_pool_coverage`）、`results/node7_failure_cases.md`（失败案例与归因）、`results/node7_p1_astar_runs.jsonl`（每记录搜索摘要：`expanded_count/path_cost/target_depth_used/hit_cap`）、`results/node7_p1_astar_trace.jsonl[.gz]`（扩展节点级 g/h/f 追踪）、`results/node7_run_meta.json`。
- **默认 vs 可选（v1.2.1，`docs/decisions.md` DEC-02）**：**默认运行链路 = B3**（1—2 跳子图 + 关系线索排序，**无 A\*、无校准、无拒答**）；**P1 / Full / Abl-1 / Abl-2 为可选**（`system_mode` 显式指定时才启用）。本表其余定义、cap、冻结常数与上限断言**均不变**；P1/Full 仅在显式选择时按其定义运行。
- **B1/B2 的 0% 为预期基线现象，保留不改**（v1.1.7）：两者都是**无问题线索的纯支持度基线**——只按边支持度/跳数/QID 排序，不使用问题与关系的语义线索；在印地语多跳子集上，金标答案几乎不会偶然落在"支持度最高"的前 1,200 个候选之首，故 Hits@1 为 0 属设计使然，不是实现缺陷。B1/B2 的作用是给出"无检索增强"的下限（与 B0 性质相近但更强），用于证明 B3（线索）与 P1（A\*）的增量确由语义检索与路径搜索贡献；论文中须写明 0% 的性质，并同时报告候选覆盖率，避免读者误认为系统完全不可用。

**S10.2　P1：A\* 证据路径搜索（可选模块；§4.3）**

> **可选开关（v1.2.1，DEC-02）**：默认运行链路为 **B3**，**不启用 A\***。本节仅在 `system_mode=P1`（仅 A\*）或 `system_mode=Full`（A\* + 校准）时生效；默认链路不得调用 A\*、不写 A\* 产物（`node7_p1_astar_*` 仅实验/消融运行时生成）。

| 项 | 定义 |
|---|---|
| 状态 | `n = (qid, depth, path)`；`path` 为已走边序列 |
| 初始化 | 多源：`gold_entities` 全部 QID，`g=0`，`depth=0` |
| 转移 | 候选子图内 truthy 边 `(u,p,v)`，要求 `v ∉ path`（防环）且 `depth+1 ≤ 2` |
| 代价 | `c(u,p,v)= w_len + w_rel·(1 - sim_rel(p,q))`，**`w_len=1.0`、`w_rel=1.0` 为冻结常数（写入 config，节点 7 不做权重搜索）**；`sim_rel∈[0,1]` 取线索命中或关系标签相似度 → **`c ≥ 1.0` 恒成立（非负）**。公平性口径：B1/B2/B3/P1/Full 全部使用同一组固定代价，不因系统不同而调权 |
| g / h | `g(n)=Σc`；`h(n)=(2-depth)·1.0`（因每跳成本 ≥1.0，故 **h 可采纳**），`f=g+h` 用于出队优先序。**可采纳性说明限定"目标为 depth=2"**：h 是"到 2 跳目标还剩的跳数 × 每跳最小成本"的下界，仅当目标深度为 2 时成立；一旦允许 depth=1 目标提前终止，h 不再对该目标可采纳（见"目标"行），此时结果按"搜索到的全部目标"报告，不得声称全局最优 |
| 目标 | **只接受 `depth=2` 的答案候选节点**；**仅当该记录不存在任何 depth=2 目标时**，才回退接受 `depth=1` 目标（回退需逐记录打标 `target_depth_used ∈ {2,1}`）。**收集全部目标后统一排序，不得首个目标即停** |
| 排序 | 目标排序键 = **线索分（`cue_score` ↓）+ 路径代价（`path_cost` ↑）+ 2 跳先验（`depth=2` 优先）**，最终 tie-break `(qid ↑)`；`pred_qid` 取排序首位，`raw_score` 记录该项三项分量 |
| 确定性 | 出队按 `(f, g, qid, p)` 排序；每条记录扩展节点数上限 **`max_expansions` 为冻结常数（写入 config，节点 7 不调参）**，全部系统共用同一上限 |
| 必记 | 每个扩展节点的 `g/h/f`、`expanded_count`、`path`、`path_cost`、耗时 |
| 入池与排除（v1.1.8） | 答案进入"搜索池"的判定为 **`from_search_pool = 存在 depth=2 路径`**；池内候选与池外金标须分开统计：per_item 记 `pool_size`、`gold_in_pool`、`pool_excluded`（`gold_in_pool=false` 且金标命中即为 `pool_excluded`）。`metric` 块记 `answer_pool_coverage`、`pool_excluded`、`pool_mode_counts{depth2,depth1_fallback}`、`cue_split{cue_hit_hit_rate,no_cue_hit_rate}` |
| 失败分类 | **9 类互斥**：`hit` / `no_subgraph` / `cap_dropped` / `truncated` / `beyond_2hop_or_nontruthy` / `in_nodes_not_on_path` / **`pool_excluded`（答案池排除，depth=2 口径）** / `ranking_error` / `other`；`pool_excluded` 的归因顺序位于"在节点不在路径"之后、`ranking_error` 之前，入 `node7_failure_cases.md` 与表 4 |
| trace 体积（v1.1.8，R2） | 扩展节点级 trace **默认写 gzip**（`node7_p1_astar_trace.jsonl.gz`）；需要逐节点复核时用 **`--full-trace`** 开关写**全量**（约 12.7 万行/98 条），否则仅对"命中 / 异常 / `top1_is_first_goal=true`"记录写全量、其余采样并标注采样口径。全量 trace 与预测文件一并纳入 gzip 打包，不入 git（体量按 `plan_spec` S8-11 排除） |
| 上限断言（v1.1.8） | `max_expansions` 虽为冻结常数，但**test 220 条全量跑必须逐记录断言 `hit_cap == false`**，并把 `run_meta.counts.hit_cap` 断言为 **0**；一旦命中即 fail-loud 退出，不得静默截断后继续出指标 |
| h=0 sanity | 置 `h=0` 即退化为 Dijkstra：单测要求同一图上 h=0 与 h>0 的**路径总成本相等**，不等即视为边权/启发式实现错误 |
| 负面结果处置 | **P1 重跑后若仍低于 B3，按真实负面结果保留并归因**：至少核对三项——① 2 跳目标稀缺（`target_depth_used=2` 的记录占比与 `no_subgraph`/`beyond_2hop` 计数）；② 目标深度回退比例（`target_depth_used=1` 占比）；③ 线索分权重（`cue_score` 在排序键中的实际区分度）。**不得为追平 B3 调整冻结常数**（`w_len`/`w_rel`/`max_expansions`）；论文表 3/表 4 与 `failure_cases` 必须引用该归因结论，写成"未见提升 + 原因"而非"略有提升" |

单测最小集（3 个）：① 小图最短路最优；② `h=0` 与 Dijkstra 一致；③ **目标深度规则**：存在 depth=2 目标时，depth=1 候选**不得**因代价更低而胜出（`target_depth_used=2`）；无 depth=2 目标时才回退 1 跳并打标 `target_depth_used=1`（同时覆盖"收集全部目标、不只取首个"的断言）。

**S10.3 四特征**（§4.4-1，固定 4 个，不得扩维）

| # | 特征 | 定义 | 范围 |
|---|---|---|---|
| f1 | `path_cost_norm` | `path_cost / (2·(w_len+w_rel))` | [0,1] |
| f2 | `path_len_norm` | **`min_path_len(candidate) / 2`**：候选存在**任意 1 跳替代路径**（含经 1 跳到达同一候选）则取 `0.5`，否则 `1.0`（v1.1.9 修正：原式 `path_len/2` 对 2 跳目标恒为 1.0，致该维在本数据集上退化；改后 1 跳可达候选为 0.5，四维不再退化）。Full 须按新定义重训、重算 OOF 与 τ | {0.5, 1.0} |
| f3 | `margin_rel` | `(s1-s2)/(s1+ε)`，`s1/s2` 为该记录候选 Top1/Top2 分数 | [0,1] |
| f4 | `qa_sim` | 问题文本与答案标签的语义相似度（无向量模型时用字符 n-gram Jaccard + 线索命中，实现方式写入 config） | [0,1] |

**S10.4 校准与阈值**（§3.3、§4.4）

- train 772 条全量跑完整推理链取 (4 维特征, 是否正确) → 按 `category` 分层 **5 折**，种子固定入 `run_meta`；每折 L2 逻辑回归 `C∈{0.01,0.1,1,10}` 内层 3 折选参 → 拼成覆盖全 train 的 **OOF 概率**。
- OOF 上算可靠性图/Brier/ECE（5 箱并报每箱 n）；`ECE<0.05` 直接用，否则叠 Platt。
- dev 扫 `τ∈[0,1]`，在**覆盖率 ≥0.6** 约束下取高置信错误率最低者，冻结 τ 并输出 τ±0.05 敏感性曲线。
- test 仅评一次；报告 Hits@1/覆盖率/拒答率/高置信错误率/Brier/ECE + 1,000 次配对 bootstrap 95% CI。

**S10.5 API 契约**（§5.3，前后台最小集）

| 接口 | 请求 | 响应（必含） | 错误 |
|---|---|---|---|
| `GET /api/health` | 无 | `status`、`version`、`offline`、`snapshot{loaded,manifest_version,index_id,index_observed_at}` | 200/503（快照未加载） |
| `POST /api/ask` | `{question, system_mode∈{B1,B2,B3,P1,Full}, language:"hi", seed_qids?:[]}` | `request_id`、`answer{qid,label,label_lang}`、`citations[]`、`path[{s,p,o}]`、`raw_score`、`calibrated_confidence`、`abstained`、`threshold`、`system_mode`、`latency_ms`、`snapshot_version` | 400（缺 question/未知 mode）、422（快照缺失）、503（offline 且无快照） |
| `GET /api/config` | 无 | `modes[]`、`caps{max_edges,max_candidates}`、`calibration{features,C,tau}`、`snapshot{manifest_version,index_id}`、`llm{enabled:false}` | 200 |

- 统一错误体 `{error:{code,message,request_id}}`；**不得**返回密钥、绝对路径；`/api/ask` 在同一 config 下须给出相同 `answer/path/raw_score`（`latency_ms` 除外）。


---

## S11　节点 9 实验矩阵（1 页；test 220 各系统跑一次，§6.1、§4.2、§5.3、§5.4）

> 口径冻结：节点 9 只按本页跑，**不新增系统、不改定义、不调参**。所有系统共用同一快照、同一 test 220、同一 `max_edges=4000` / `max_candidates=1200`、同一金标准 QID 设定；只改变被研究模块。
> **默认链路与实验的关系（v1.2.1，DEC-02）**：默认运行链路已切至 **B3**（无 A\*、无校准），但**本页八系统矩阵、指标口径、bootstrap 与表 3/表 4 数值一律不变**；P1/Full/Abl 仍作为实验系统按原定义全部报告。默认切换属工程取舍，**不得**据此改写任何结论或删减系统。

### S11.1 系统定义与"唯一差异"

| 系统 | 候选池 | 路径/搜索 | 排序 | 校准/拒答 | 与前一档的唯一差异 | 必做 |
|---|---|---|---|---|---|---|
| **B0** | 无检索 | 无 | **取 `gold_entities[0]` 单值作答**（`answer_qids` 同序首个；`gold_entities` 为空则 `abstained=true`） | 无 | — | **本次必做**（计划书 §8 原列可砍；本节点定为必做，理由：给出"零检索"下限，支撑 B1/B2 的 0% 解释） |
| B1 | 1 跳邻域 | 无 | 支持度（边权） | 无 | 见 S10.1：只 1 跳 | 必做 |
| B2 | 1—2 跳子图（hop1 先截） | 无 | 支持度 | 无 | 相对 B1：加 2 跳边 | 必做 |
| B3 | 同 B2 边集 | 无 | 关系线索过滤/加权 | 无 | 相对 B2：加线索 | 必做 |
| P1 | 同 B3 | **A\***（S10.2） | 线索分+路径代价+2 跳先验 | 无 | 相对 B3：加 A\* | 必做 |
| **Abl-1** | **同 P1（depth=2 口径）** | **无 A\*** | **B3 排序** | **有校准：仅用 `margin_rel`+`qa_sim` 两特征重训** | 相对 Full：去路径特征（`path_cost_norm`/`path_len_norm`） | 必做 |
| Abl-2 | 同 P1 | 同 P1 | 同 P1 | **不校准、不拒答** | 相对 Full：去校准模块；**预测与 P1 逐条相同**（用以度量校准增益的分母） | 必做 |
| **Full** | 同 P1 | A\* | 线索分+路径代价+2 跳先验 | 四特征 OOF+Platt、τ 拒答 | — | 必做 |

- **Abl-1/Abl-2 跑全 test 220**（不是抽查子集），与其余系统同分母。
- **术语澄清**：交付排期中的"1/3"为 **1 月 3 日**，不是"三分之一"，不得据此缩小 test 规模。
- **Abl-2 一致性断言**：`predictions_abl2_test.jsonl` 与 `predictions_p1_test.jsonl` 的 `pred_qid` 逐条相等（`diff` 为空），否则视为校准混入排序、结果作废。

### S11.2 划分与一次性

- **指标主表用 test 220 条**，每个系统**只跑一次**；`results/node9_*.json` 的 `run_meta.test_run_count` 必须为 1。
- **test 不参与任何选择**：不调阈值、不选特征、不选权重、不改 f，不改冻结常数（`w_len`/`w_rel`/`max_expansions`）。开跑前 `git status` 干净、`git describe --tags` = `v0.1` 之后的新提交需记录在 `run_meta`。
- dev 98 仅用于早前 Full 训练/选 τ（S10.4 已冻结），节点 9 不再回看 dev 调参。

### S11.3 指标

- 官方口径（`evaluate.py`，kg 模式）：**Hits@1 / EM / F1**，逐系统输出；不得用自实现替代官方脚本。
- 次指标：候选覆盖率（`answer_pool_coverage`）、拒答率（`abstain_rate`）、9 类失败分布、`operating_point_feasible`。
- 表 3（主结果）与表 4（失败/消融）数字必须来自 `results/node9_metrics.json`，一位小数百分比。

### S11.4 显著性（配对 bootstrap）

- **按 `qid` 配对**重采样 **1,000 次**，**95% percentile CI**（对 Hits@1 的 0/1 序列）。
- 必报对比：**P1 vs B3**（核心负面结论）、**其余各系统 vs Full**（含 Abl-1 vs Full、Abl-2 vs Full）。
- 报告形式：差值点估计 + CI 下限/上限 + `ci_crosses_zero` 布尔；**CI 跨 0 只能写"未见显著差异（95% CI 含 0）"**，禁止"接近/略优/略劣/趋势明显"等措辞。
- 种子固定（`seed=20261227`）并写入 `results/node9_bootstrap.json`，保证他人可复算。

### S11.5 效率指标（逐系统）

| 指标 | 采集方式 | 落盘 |
|---|---|---|
| 端到端延迟 `latency_ms` | 逐条计时（不含进程启动） | `results/node9_latency.jsonl` + 汇总 p50/p95 |
| 搜索扩展数 `expansions` | A\* `expanded_count` 均值/中位（非 A\* 系统记 0） | `results/node9_efficiency.json` |
| 平均路径长度 `path_len` | 命中记录的路径跳数均值 | 同上 |
| 峰值 RSS | 运行期 `resource.getrusage(RUSAGE_SELF).ru_maxrss`（MB） | 同上 |

### S11.6 公平性约束（违反即结果作废）

1. 同 test 220、同快照、同 cap（4,000/1,200）、同金标准；2. 不因某系统表现差而调参或换口径；3. Abl 与 Full 同训练/同 τ 选择流程（Abl-1 仅减特征维度重训）；4. 全部系统同一 `code_fingerprint_sha256` 与 `config_sha256`（配置差异只允许出现在 `systems.*` 段）；5. 失败记录计入分母，不得剔除。

### S11.7 负面结果与声明纪律（用户决定 2026-12-27，`docs/gates.md` UD-2026-12-27-01）

- **P1 8.16% < B3 9.18%（dev）与 τ=0、拒答 0%、`operating_point_feasible=false` 按原样保留**，节点 9 不尝试救正、不扩范围；节点 9 跑完以 bootstrap 结论定性（S11.4）。
- 节点 13 论文：表 4 必列 P1 与 B3 差值 + CI + 归因（2 跳目标稀缺 / 深度回退比例 / 线索分权重），拒答 0% 与 `operating_point_feasible=false` 写入失败分析与局限。
- **摘要、结论、PPT、DEMO 脚本（旁白与字幕）均不得宣称"方法超过基线"或"拒答有效"**；出现"显著提升/优于基线/拒答有效"即终检判不合格打回。

### S11.8 输出文件与 predictions 字段

| 文件 | 内容 |
|---|---|
| `results/node9_metrics.json` | 逐系统 Hits@1/EM/F1 + 次指标 + `run_meta`（commit、双指纹、test_run_count） |
| `results/node9_bootstrap.json` | 配对 bootstrap 差值、CI、`ci_crosses_zero`、seed |
| `results/node9_efficiency.json` / `node9_latency.jsonl` | S11.5 四项效率指标 |
| `results/predictions_{sys}_test.jsonl` | 字段同 S10.1（16 字段，`calibrated_conf` 口径见 S10.1：B0/B1/B2/B3/P1/Abl-2 为 `null`；Abl-1/Full 为校准概率） |
| `results/node9_failure_cases.md` | 9 类失败分布 + 每类代表案例（≥2 例） |
| `results/node9_summary.md` | 1 页结论：主表 + 显著性 + 负面结果定性（可直接供节点 13 引用） |

---
维护：技术负责人。任何字段名变更必须先改本文件并升版，再改代码。
