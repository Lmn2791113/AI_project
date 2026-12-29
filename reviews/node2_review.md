# 节点 2 代码审查报告（Mintaka 数据筛选与统计）

- 审查日期：2026-12-27
- 审查角色：代码审查工程师（只审不改，未修改任何被审文件）
- 基准：《人工智能期末项目详细执行计划书 v1.1》§3.1、§3.2（五条件 + 样本量兜底）、§3.4 表 9 字段映射、§7.3 表 1、§3.6 数据验收；团队《01_范围冻结与交付清单》§3、§5、§8
- 审查对象：
  - `scripts/download_mintaka.py`（86 行）
  - `scripts/filter_mintaka.py`（492 行）
  - `reports/table1_stats.md`（150 行，由 filter 脚本生成）
  - `reports/download_manifest.json`（44 行，由 download 脚本生成）
  - 抽样核对 `data/processed/{train,dev,test}.jsonl`（772 / 98 / 220 条）
- 审查方式：逐行静态阅读 + 以只读脚本对 `data/raw/*.json` 独立重算全部统计，并与已落盘 JSONL 逐字节比对（未写回工作根）。

---

## 1. 结论

**需修复**（无阻断项，2 项重要需在节点 3 开工前关闭）。

- 阻断：0
- 重要：2
- 建议：12

核心判断：五条件实现、排除顺序与互斥计数、统计的"纯数据驱动 + 可复现"三项均经独立重算验证成立（漏斗 772/98/220、三份 JSONL SHA256 与我重建结果完全一致）；问题集中在**排除原因归类粒度**与**表 9 字段映射被静默收窄**两处，另有一批健壮性与文档一致性问题。

---

## 2. 独立复核结果（用于判定"是否真有错"）

| 复核项 | 我的重算值 | 报告/产物值 | 判定 |
| --- | --- | --- | --- |
| 原始条数 train/dev/test | 14,000 / 2,000 / 4,000 | 同 | 一致 |
| 五条件保留数 | 772 / 98 / 220 | 772 / 98 / 220 | 一致 |
| not_multihop | 12,600 / 1,800 / 3,600 | 同 | 一致 |
| non_entity_answer | 586 / 99 / 171 | 同 | 一致 |
| no_question_entity_qid | 2 / 1 / 0 | 同 | 一致 |
| no_answer_qid | 40 / 2 / 9 | 同 | 一致 |
| missing_hi_translation | 0 / 0 / 0 | 同 | 一致 |
| 各原因之和 + 保留 = 输入 | 14,000 / 2,000 / 4,000 | 同 | 互斥计数成立 |
| complexityType 取值数 | 9 类（generic 2,800/400/800，其余 8 类各 1,400/200/400） | 9 类 | 一致 |
| id 唯一性（分划分内） | 重复 0 | unique_qid = lines | 一致 |
| id 跨划分重叠（筛选后） | 0 / 0 / 0 | 0 / 0 / 0 | 一致 |
| id 跨划分重叠（原始 20,000 条） | 0 / 0 / 0 | 未检查 | 见 S3 |
| processed JSONL 逐行重建比对 | train `60142458…`、dev `5a56578d…`、test `901b0019…` | 与报告 §10 完全相同 | **可复现成立** |
| answer_labels 与 answer_qids 对齐 | 长度不一致 0，label 为 null 0 | 报告声称一一对齐 | 一致 |
| NFC 规范化 | 912/1,090（645/772、84/98、183/220） | 同 | 一致 |
| label.hi 缺失 | 809 中 378；104 中 47；231 中 122 | 同 | 一致 |
| 含非 QID entity 的样本 | train 7 / dev 0 / test 2 | 同 | 一致 |
| `answer.answer` 为 null 的 multihop+entity 记录 | train 41 / dev 2 / test 9 | 未单列 | 见 M1 |
| 非 QID 答案元素（保留集内） | 0 / 0 / 0 | 同 | 一致 |

结论：表 1 的所有统计数字确由数据计算得出，运行命令可复现，未见硬编码伪造数值。

---

## 3. 六个审查点逐项结论

1. **五条件与排除顺序**：`check()` 严格按 1) hi → 2) multihop → 3) answerType → 4) questionEntity QID → 5) answer QID 顺序判断，首个未通过条件归因，互斥计数正确；"不按 category 再筛""不按是否有印地语标签筛"均遵守。**通过**（呈现顺序与说明文字问题见 S2）。
2. **字段映射与 id 检查**：9 个数据字段名、顺序与表 9 一致（`predictions` 为系统输出，未混入数据文件，属合理），id 唯一性与跨划分重叠有检查且实测为 0。**部分通过**——`gold_entities`/`answer_qids` 两处比表 9 原文收窄（M2），重叠检查只覆盖筛选后集合（S3）。
3. **统计是否纯数据计算、命令可复现**：成立，见第 2 节。**通过**（少量计划书常量以字面量写入正文，见 S5）。
4. **异常与边界**：`answer` 为 null / 非 list、`questionEntity` 含非 dict 元素、元素 `name` 为 None 等情况均被 `isinstance` 判空安全跳过，未抛异常、未误计；`translations` 缺失也被 `or {}` 兜住。**通过**（脚本自身在 0 条/None 类型场景的边界防御见 S4）。
5. **兜底规则（test<150 两级放宽）**：test=220≥150，报告明确写"未触发，官方划分未改动"，满足"实现或明确不触发"的最低要求；但代码只算布尔量、无任何放宽实现，触发时会形成"报告要求放宽、数据未放宽"的静默不一致（S1）。
6. **开发自述 4 个口径与计划书一致性**：
   - ① 实测 9 类复杂度：与 §3.1"以脚本 enumerate 实测为准"一致，处理正确（计划书 A2 的"8 类"本身有误，属计划书待修订，不计开发问题）。
   - ② 条件 4 严格"且"：与原文"至少有一个 entityType == \"entity\" 且 name 以 Q 开头的 QID"的直读一致，且与 §3.1"dev 98 条"记录吻合。**通过**（但"宽松口径 = 兜底第②条"的类比不准确，见 S6）。
   - ③ `gold_entities` 仅收 QID：与表 9 字面（`questionEntity[].name（entityType=entity）`）不一致，属字段契约收窄（M2）。
   - ④ `answer_qids` 仅收 QID：与表 9 字面（`answer.answer[].name`）不一致，当前剔除 0 条、无数据影响，但仍属契约收窄（M2）。

---

## 4. 问题清单（按级别排序）

### 4.1 阻断（0 项）

无。数据与统计本身可用，不阻塞节点 3。

### 4.2 重要（2 项）

**M1｜`scripts/filter_mintaka.py:98-99`（连带 `reports/table1_stats.md:53`）｜级别：重要｜条件 5 的排除原因归类掩盖"官方答案缺失"**

- 问题：`no_answer_qid` 的 51 条（train 40 / dev 2 / test 9）经复核 **100% 是 `answer.answer == null`**，不是"答案列表里混有非 QID 文本"（非 QID 答案元素在保留集内为 0）。报告表 4 的原因文字写作"answer.answer 中没有以 Q 开头的 QID"，读者无法区分"官方未给答案"与"答案非实体"。这与计划书 §3.5/§12.1"不可达/知识缺失样本保留标签、单独归类报告，不悄悄从测试分母移除"以及 §6.3 失败分类要求冲突：test 有 9 条被排除后，论文既不能解释其性质，也无法在"知识缺失"失败类型中引用。
- 建议：拆成两个互斥原因码分别计数与呈现——`missing_gold_answer`（`answer.answer` 为 null/空列表）与 `no_answer_qid`（有非空答案但无 QID）；表 1 增一句"test 9 条为官方金标准答案缺失而被排除，未计入分母"，并将这批 qid 清单落盘（如 `reports/excluded_missing_answer.jsonl`），供后续失败分析与拒答评价引用。

**M2｜`scripts/filter_mintaka.py:121,126-129`（连带 `reports/table1_stats.md:112-116`）｜级别：重要｜表 9 字段映射被静默收窄，属冻结范围变更**

- 问题：三处收窄均未经计划书修订：① `gold_entities` 只保留 `entityType=entity` 且 `name` 为 QID 的元素，丢弃 train 7 / dev 0 / test 2 条样本中的非 QID entity（如 `name=None`、`name=4` 的实体），起始实体列表因此短于数据实际提供；② `answer_qids` 只保留 QID（表 9 写 `answer.answer[].name`）；③ `answer_labels` 按 QID 对齐裁切，非 QID 答案的标签被一并丢弃（当前 0 条影响）。报告 §9 口径 B/C 已披露，但字段契约变更应走《范围冻结与交付清单》§8 的变更流程（升版 v1.2），不能只写在脚本生成的统计表脚注里。
- 建议：由技术负责人确认后二选一——(a) 计划书 v1.2 将表 9 措辞改为"`questionEntity[].name` 中 entityType=entity 且为 QID 的元素"，并在表 1 声明；或 (b) JSONL 保留原样字段（如 `question_entities_raw`、`answer_names_raw`），QID 过滤只在下游读取时做。②③ 同批处理，并在表 1 写明"剔除数 0"以留证。

### 4.3 建议（12 项）

**S1｜`scripts/filter_mintaka.py:237-239,398-400`｜级别：建议｜兜底规则只报不做**

- 问题：`fallback_triggered = selfcheck["test"]["lines"] < 150` 仅用于生成"未触发/**需要**放宽"文案，代码中没有两级放宽的任何实现。若未来 test<150，报告会写"需要放宽规则"而数据仍是严格口径，形成静默不合规。
- 建议：触发时 `raise SystemExit` 给出明确提示（要求人工确认后施工），或实现 ①答案别名匹配、②questionEntity 放宽为"至少一个实体带标签"两条分支，并在报告中记录"放宽级别 + 受影响条数"。

**S2｜`scripts/filter_mintaka.py:35-41,341-343`（连带 `reports/table1_stats.md:57`）｜级别：建议｜排除原因的呈现顺序与执行顺序不一致**

- 问题：`REASON_LABELS` 顺序为 not_multihop→non_entity→no_question_entity→no_answer→missing_hi，与 `check()` 实际判断顺序（hi 第 1）相反；表 4 标题写"顺序执行、互斥计数"，读者会误判"缺印地语翻译"是最后才判。`table1_stats.md:57` 又把条件 5 并入"无实体 QID"一句表述，进一步混淆。
- 建议：`REASON_LABELS` 按条件 1→5 排序（或增 `order` 列），说明句改为逐条对应："missing_hi_translation→条件1、not_multihop→条件2、non_entity_answer→条件3、no_question_entity_qid→条件4、no_answer_qid→条件5"。

**S3｜`scripts/filter_mintaka.py:208-235,457-459`｜级别：建议｜自检只打印不断言，且未校验原始划分**

- 问题：id 重叠、字段顺序、唯一 qid、必填非空等检查失败时脚本仍 `exit 0` 并写出 md/CSV，唯一防线是人工读表；重叠检查用的是内存 `kept` 集合，未校验原始 20,000 条 id 是否本身重叠（即"官方划分无泄漏"这一更强前提）。
- 建议：改为断言式（不满足即 `raise`/非零退出），并补一条原始 id 跨划分重叠统计（我实测原始亦为 0，可直接固化进脚本）。

**S4｜`scripts/filter_mintaka.py:230,320,404`｜级别：建议｜边界场景会崩溃**

- 问题：`kept[s]` 在某划分 0 条时 KeyError；`sorted({complexityType})` 在出现 `None` 或混合类型时 TypeError；`label_hi_missing / labels_total` 在 0 条时除零。当前数据不触发，但兜底放宽或换数据版本后可能触发。
- 建议：`kept.setdefault(split, [])`、`sorted(..., key=str)`、分母为 0 时输出 "n/a"。

**S5｜`scripts/filter_mintaka.py:238,361-366`｜级别：建议｜计划书常量以字面量写进报告正文**

- 问题：150、98、200 三个计划书常量硬编码在代码与生成的正文里，而报告首行声明"本文件所有数字均由脚本计算，无手工填写"；"本次脚本结果为 98 条"这一句的 98 同时是计算值与手打比较值，读者无法分辨。
- 建议：提取 `PLAN_DEV_MULTIHOP = 200`、`PLAN_DEV_STRICT = 98`、`FALLBACK_TEST_MIN = 150` 并注明出处（计划书 §3.1/§3.2），正文改为"计划书记录值 X / 本次计算值 Y（脚本生成）/ 差异 Y−X"三列表述。

**S6｜`scripts/filter_mintaka.py:174-178`（连带 `reports/table1_stats.md:112`）｜级别：建议｜宽松口径诊断高估可纳入样本**

- 问题：诊断用 `e.get("label") or e.get("mention")` 判"带有标签"，把 train `9e31ba37`、dev `9d4dccb3` 这两条 `label=None`、仅有 mention 的记录计为"宽松可再纳入 1 条"。这两条实体的 `name` 也为 None，兜底②"至少一个实体带有标签"并不成立，且即便纳入也无法作为起始实体 QID 使用，"可再纳入"的结论偏高、会误导是否启用放宽。
- 建议：改为仅以 `label` 非空判定，并在报告中注明这两条记录 `name=None`、不可用于"给定 QID"设定。

**S7｜`scripts/filter_mintaka.py:117-127`｜级别：建议｜gold_entities 未去重**

- 问题：train 6 / dev 1 / test 2 条样本的 `gold_entities` 出现同一 QID 重复（如两跳问题把同一实体列两次），建图时会重复种子节点、也会让"起始实体个数"统计偏大（表 1 的 1/2/3/4 分布含重复）。
- 建议：去重保序，或保留原样但在表 1 注明含重复的条数，避免起始实体个数分布虚高。

**S8｜`scripts/filter_mintaka.py:471`｜级别：建议｜复现命令含个人绝对路径**

- 问题：生成的复现命令写死 `cd <WORK>`。该段若被复制进 README 或论文附录，违反计划书 §5.4、§10.2、§12.2"启动/复现命令无个人绝对路径"。
- 建议：改为 `cd <repo-root>` 或说明"在仓库根目录执行"，个人路径只保留在本地临时说明中。

**S9｜`scripts/download_mintaka.py:41-47,50-82`｜级别：建议｜下载无重试、无原子写、manifest 未固定提交**

- 问题：单次 `urlopen` 失败即整体中断；直接写目标文件，中断会留下半截文件；重跑无条件覆盖，不与既有 manifest 哈希比对；manifest 只记 `branch_or_ref: "main"` 这一可变引用，未记录解析后的 commit SHA；`license` 字段写"evaluate.py 沿用仓库许可"而未写明许可证名称。
- 建议：3 次指数退避重试；写 `.part` 后 `os.replace`；已存在且 SHA256 与 manifest 一致则跳过；manifest 增 `resolved_commit`（GitHub API 取 main 的 SHA）与 `http_content_length`；许可证字段写明具体名称。

**S10｜`scripts/filter_mintaka.py:304-308`｜级别：建议｜表 1 缺"语言"行**

- 问题：计划书 §7.3 表 1 要求含"语言、许可、官方划分、复杂度类型实测清单、筛选前后样本量、类别分布"，当前 md §1 有许可、仓库、URL、哈希，但"目标语言 = 印地语（hi），取 translations.hi"只在标题里隐含。
- 建议：在 §1 增一行"目标语言｜印地语（hi）｜问题文本取 `translations.hi`；本表不按答案是否有印地语标签筛选"。

**S11｜`scripts/` 与 `reports/` 目录选择｜级别：建议｜与冻结清单/计划书建议路径不一致**

- 问题：计划书 §5.2 建议数据处理放 `src/data/`、表格放 `results/`；《范围冻结与交付清单》D6 也写"`src/data/`、`results/table1_stats.*`"。实际为 `scripts/filter_mintaka.py` 与 `reports/table1_stats.*`。内容完整，但路径与交付清单、后续 README 复现命令会对不上。
- 建议：节点 3 开工前二选一——统一迁移到约定路径，或在冻结清单 §6 登记路径变更并同步 README。

**S12｜`scripts/filter_mintaka.py:12`｜级别：建议｜docstring 字段数与表 9 不符**

- 问题：docstring 写"字段严格按计划书表 9（9 个字段）"，表 9 实际为 10 行（含 `predictions`）。当前只写 9 个数据字段是正确的（`predictions` 是系统输出），但表述会让人以为漏字段。
- 建议：改为"9 个数据字段；表 9 的 `predictions` 属系统输出，另行落盘"。

---

## 5. 已核实无问题（避免重复返工）

- 五条件顺序、互斥计数、`input = kept + Σexcluded` 三划分均自洽（14,000 / 2,000 / 4,000）。
- 不按 category 二次筛选（8 类全保留）；不按答案印地语标签筛选（仅统计 46.7% / 45.2% / 52.8% 作为局限）。
- 官方划分未被改动：原始与筛选后 id 跨划分重叠均为 0；分划分内无重复 id。
- `answer.answer` 为 null（train 41 / dev 2 / test 9）、`questionEntity` 含非 dict 元素、实体 `name` 为 None 等异常输入均被安全跳过，不抛异常、不误计。
- 表 1 所需各项齐备：筛选前后量、类别分布、答案 QID 数量分布、三类排除原因数量、复杂度类型实测清单、文件哈希、复现命令。
- dev 98 条与计划书 §3.1 记录一致；报告对该一致的说明有据（我独立重算亦为 98）。
- 9 类复杂度的处理方式符合 §3.1"以实测为准"的授权条款，未擅自改数据。
- sha256 记录（原始件与筛选件）与磁盘文件一致，`download_manifest.json` 与 `table1_stats.md` §1 相互吻合。

---

## 6. 关闭标准（供复查）

| 编号 | 关闭条件 |
| --- | --- |
| M1 | 排除原因拆分为 null 答案与非 QID 答案两类，表 1 有对应说明与 qid 清单 |
| M2 | 计划书 v1.2 修订表 9 措辞（或 JSONL 增补原样字段），且表 1 声明受影响条数 |
| S1—S12 | 代码或文档已按建议修改，或由技术负责人书面登记"不修改 + 理由" |

复查时以 `python3 scripts/filter_mintaka.py` 重跑 + 与本报告第 2 节数值比对为准。

---

## 7. 复查（2026-12-27，节点 2 修复后）

### 7.1 复查方式与可复现证据

- 工作根：`<WORK>`（只读，未改动任何文件）；重跑在副本 `<TMP>/node2_recheck`（`cp -a`）执行，避免污染工作根。
- 重跑命令：`bash scripts/run_node2_pipeline.sh`（在副本根目录），**退出码 0**；日志显示 4 个原始文件"skip（哈希与既有 manifest 一致）"，`resolve_commit` 首次遇 `HTTP 403 rate limit exceeded` 后重试成功（resolved_commit = `b6146ffb4156…`），未触发重新下载。
- 逐字节比对（副本重跑 vs 工作根）：

| 产物 | 重跑 SHA256 | 与工作根一致 |
| --- | --- | --- |
| `data/processed/mintaka_train_hi_multihop_entity.jsonl` | `68c2a96dfcda9c2674d36bdf889481e1637828db778190ea83fedddb0954d3aa` | 是（772 行） |
| `data/processed/mintaka_dev_hi_multihop_entity.jsonl` | `fbbb5e4117e39a200bef2b224fe5e248a674c336dd04deabb39a79fe4dc25cb5` | 是（98 行） |
| `data/processed/mintaka_test_hi_multihop_entity.jsonl` | `697d58f202682bcdf0be08a96d0e6eac658c2d2680dcd848fafc90831115a840` | 是（220 行） |
| `data/processed/ids/{train,dev,test}_ids.txt` | `1f68de9b…` / `eb585ca9…` / `7279cc7e…` | 是 |
| `reports/excluded_missing_answer.jsonl` | 51 行 | 是（`cmp` 内容完全相同） |
| `results/table1_stats.json` | 除 `generated_at` 外逐块相等 | 是（Python 深度比较） |

- 独立复算（另写只读脚本直接读 `data/raw/mintaka/*.json` 与 `data/processed/*.jsonl`）：
  - 漏斗：train 14,000→14,000→1,400→814→812→**772**；dev 2,000→2,000→200→101→100→**98**；test 4,000→4,000→400→229→229→**220**（与 `filter_funnel` 六个步骤逐格一致）。
  - 排除原因：train 0/12,600/586/2/**40**/0、dev 0/1,800/99/1/**2**/0、test 0/3,600/171/0/**9**/0；各行之和 + 保留 = 输入，互斥成立。
  - `unique_seed_entities` = 519 / 98 / 192；`ids` 升序、与 JSONL qid 集合完全一致。
  - 原始 id 交集 0/0/0、原始并集 20,000；筛选后交集 0/0/0、并集 1,090。
  - 字段契约：字段名与顺序、`gold_entities`/`answer_qids` 全为 QID、`answer_labels` 键序列 == `answer_qids`、`question_hi` 全 NFC 且无首尾空白——异常计数均为 0。
  - `sha256sum -c SHA256SUMS` 四个文件全部 OK。
- 负向测试（在另两份副本上故意破坏输入，验证断言与兜底真实生效）：
  - 删 1 条 dev 原始记录 → `SystemExit` 退出码 1，`results/table1_stats.json` 哈希与 mtime 均未变（未写出 results/）。
  - 把 test 原始数据截成 800 条 generic（严格筛选后 0 条）→ 报"兜底触发：test 严格筛选后仅 0 条 < 150…"，退出码 1，`data/processed/` 全未写。

### 7.2 逐项关闭情况

| 项 | 状态 | 证据 |
| --- | --- | --- |
| M1 条件 5 归类 | **关闭** | `src/data/filter_mintaka.py:145-L146` 按 `entries` 是否为空分流；`REASON_ORDER`（L60-67）含 6 码；`results/table1_stats.md:72-76` 给出 40/2/9 与 0/0/0 并写明"test 9 条未计入分母"；`table1_stats.json` 有 `excluded_missing_gold_answer{40,2,9}`、`selfcheck.missing_gold_answer_records=51`。独立复核：51 条 = 40/2/9，逐条回查原始数据**全部** `answer.answer is None` 且 `complexityType=multihop`、`answerType=entity`；无一条属"答案非空但无 QID"；另确认当前不存在"答案列表非空但元素全为非 dict"的 multihop+entity 记录（即无误判样本）。 |
| M2 字段收窄声明 | **关闭** | `results/table1_stats.md:133-135` 声明受影响样本 7/0/2、元素 8/0/2、非 QID 答案剔除 0/0/0；`table1_stats.json` `contract_notes.non_qid_entity_removed` 同值；`data/README.md:27` 与 `docs/plan_spec.md` S2.2/S8-7 已把收窄写成冻结契约。独立复核：7/0/2 与 8/0/2 复现一致。**但**去重实现与 S2.2 原文冲突，见 N1。 |
| S1 兜底只报不做 | **关闭** | `filter_mintaka.py:288-297`：test<150 时 `raise SystemExit` 并说明"不预置放宽开关"；负向测试已验证：触发即中止且不写任何产物；正常路径 `fallback_applied=false`、`fallback_reason="test=220 >= 150"`。 |
| S2 原因呈现顺序 | **关闭** | `REASON_ORDER` 严格 1→5（5 拆 5a/5b）；`table1_stats.md:66-74` 行序与执行顺序一致；`md:76` 已把 5a/5b 分开表述，不再与条件 4 合并。 |
| S3 自检不断言 | **关闭** | `filter_mintaka.py:324-375` 汇总 `problems` 后 `SystemExit`；新增原始 id 交集、原始并集 == 20,000、`missing_gold_answer` 清单条数一致性断言；负向测试复现退出码 1 且 `results/` 未改写。残留写序问题见 N4、报错文本见 N5。 |
| S4 边界崩溃 | **关闭** | `kept = {s: [] ...}`（L213）、`sorted(..., key=str)`（L404）、`pct()` 分母 0 返回 `None`（L385-386）并在 md 用 `n/a`（L490-494）。 |
| S5 计划书常量硬编码 | **关闭** | 常量集中为 `FALLBACK_TEST_MIN`/`PLAN_DEV_MULTIHOP`/`PLAN_DEV_STRICT`（L49-51，注明章节），新增 `plan_vs_computed` 块与 `table1_stats.md:86-91`"计划书记录值 / 本次计算值 / 差异"三列。 |
| S6 宽松口径诊断高估 | **关闭** | 旧 `_passes_1235`/`loose_cond4_pass` 分支已删除；`table1_stats.md:142` 明确写出删除原因（`label=None`/`name=None` 会高估）。 |
| S7 gold_entities 未去重 | **关闭**（但引出 N1） | `filter_mintaka.py:153-156` 去重保序；输出侧重复样本 0；`md:136` 声明 6/1/2 条含重复已去重。 |
| S8 个人绝对路径 | **关闭** | `table1_stats.md:170-177` 复现命令写"在仓库根目录执行"，无用户主目录绝对路径；`scripts/run_node2_pipeline.sh:6` 用 `cd "$(dirname "$0")/.."`。 |
| S9 下载健壮性 | **关闭** | `src/data/download_mintaka.py`：3 次指数退避（L58-73）、`.part`+`os.replace`（L130-132,163-166）、哈希一致则跳过（L110-127）、`resolved_commit`（L76-83,119,155）、`http_content_length`、`SHA256SUMS`（L147-149）、许可证字段写明"CC BY 4.0（Mintaka 数据集）"。重跑实测 4 文件全部跳过、403 后重试成功。残留字段语义问题见 N6。 |
| S10 表 1 缺语言行 | **关闭** | `table1_stats.md:11` "目标语言｜印地语（hi），问题文本取 translations.hi（NFC + 首尾空白压缩）"；`json.language="hi"`。 |
| S11 目录与交付路径 | **部分关闭** | 脚本已迁 `src/data/`、统计已迁 `results/`，符合 plan_spec S2.1/S8-8；但 `excluded_missing_answer.jsonl` 仍在 `reports/`，S5/S9 指定 `results/`，且 `data/README.md` 未登记该路径映射（见 N3）。 |
| S12 docstring 字段数 | **关闭** | `filter_mintaka.py:26-27` 改为"9 个数据字段；表 9 的第 10 行 predictions 属系统输出，另行落盘"。 |

### 7.3 复查中新发现 / 仍未关闭（按级别）

**N1｜`src/data/filter_mintaka.py:153-156`；`results/table1_stats.md:140`；`data/README.md:27`｜级别：重要｜`gold_entities` 去重与 plan_spec S2.2 冻结契约相反**

- 问题：`docs/plan_spec.md:77` 与 `:88`（字段契约第 1 条）明确写"**保序，重复 QID 保留原样，由建图侧按集合处理**""重复 QID 不删"，而代码 `to_row` 对 `question_entity_qids` 做了 `if qid not in gold` 去重。结果：输出 JSONL 中重复样本 0 条（原始含重复：train 6 / dev 1 / test 2），`gold_entity_count_distribution` 随之变成 train 599/151/20/2、dev 74/20/3/1、test 173/42/4/1（按 S2.2 应为 594/155/21/2、73/21/3/1、172/42/5/1）。更严重的是 `table1_stats.md:140` 与 `data/README.md:27` 都自称"按 plan_spec S2.2 去重保序"，而 S2.2 原文是"重复不删"——文档引用了标准却与标准相反。
- 影响：节点 3 建图侧按 S2.2 假设"可能收到重复 QID、需自己按集合处理"，实际拿到的是已去重数据，两种实现都不至于错，但**基准与代码不一致会让复查、复现和论文表 1 的口径无法裁定**；同时表 1 的 `gold_entities 个数` 分布已偏离 S2.2 口径。
- 建议：二选一并同步升版，不得两处并存——(a) 代码恢复保留重复（去重交给建图侧，符合 S2.2 第 1 条"由建图侧按集合处理"），表 1 分布回到 594/155/21/2；或 (b) 修改 `docs/plan_spec.md` S2.2 第 1 条与 S9 清单为"去重保序"、升版 v1.1.1，并把 `table1_stats.md:140`、`data/README.md:27` 的"引用 S2.2"改为引用新条款（当前引用是错的）。

**N2｜`src/data/filter_mintaka.py:60-67`；`results/table1_stats.md:64`｜级别：建议｜原因码键名与 plan_spec S5 不一致**

- 问题：S5 固定 6 个键为 `missing_hi_translation`、`not_multihop`、`non_entity_answer`、`no_question_entity_qid`、`missing_gold_answer`、`no_answer_qid`；实现用的是 `no_hi_translation`、`answer_not_entity`（另两个一致）。`table1_stats.md:64` 却写"命名与 S5 其余四项保持一致"，与 S5 原文不符。
- 建议：键名改回 S5 写法（或升版 S5 并说明改名），并更正 md 该句；下游（失败分析脚本、论文表 1 取数）目前只能靠人工对照。

**N3｜`reports/excluded_missing_answer.jsonl`｜级别：建议｜清单路径仍不符合 S5/S9**

- 问题：`docs/plan_spec.md:194` 与 S9 清单指定 `results/excluded_missing_answer.jsonl`，实际在 `reports/`；`data/README.md` 只写"明细见 `reports/excluded_missing_answer.jsonl`"，未按 S8-8 登记路径映射。
- 建议：迁移到 `results/` 并同步脚本、md、README；或在 `data/README.md` 增加"S2.1 路径映射表"登记 `reports/ → results/`，二者取其一。

**N4｜`src/data/filter_mintaka.py:299-322`（写盘）先于 `:324-375`（校验）｜级别：建议｜失败时会留下与 results 不一致的中间产物**

- 问题：`data/processed/*.jsonl`、`ids/*.txt`、`excluded_missing_answer.jsonl` 在校验之前写盘。负向测试复现：删 1 条 dev 原始记录后脚本退出码 1、`results/` 未被改写（这一点正确），但 `data/processed/*.jsonl` 的 mtime 已被刷新为本次运行时间；若被删/被改的记录原本在保留集内，就会形成"processed 已变、results 仍旧"的分裂状态，且 md 标题"不写 results/"的表述容易让读者以为整体未落盘。
- 建议：先写入 `.tmp` 目录或内存，全部断言通过后再 `os.replace` 原子替换；md 标题改为"校验通过后才写全部产物"。

**N5｜`src/data/filter_mintaka.py:369-370`｜级别：建议｜自检报错文本自相矛盾**

- 问题：`if union_ids != official_total_sum or union_ids != 20000:` 两个条件共用一个消息，第二条件失败时打印"原始 id 并集 19999 != 官方总数 19999"（实测原文），读者无法判断到底哪条不满足。
- 建议：拆成两条独立断言与两条独立消息（"并集 != 官方总数之和" / "并集 != 20000"）。

**N6｜`src/data/download_mintaka.py:110-127`｜级别：建议｜manifest 两个字段在"跳过"分支语义不实**

- 问题：① 跳过分支把 `http_content_length` 写成 `os.path.getsize(dest)`（本地字节数，不是 HTTP 头），字段名与实际来源不符；② 跳过分支仍用本次运行解析到的 `resolved_commit`（当前 `main` HEAD），而文件是历史某次下载的字节，一旦上游有提交，manifest 会把旧字节挂到新 commit 上。
- 建议：跳过时 `http_content_length` 置 `null` 或改名 `bytes_local`，并沿用 `prev.get("resolved_commit")`；另可加 `skipped: true` 标志。

**N7｜`src/data/filter_mintaka.py:145-146`｜级别：建议｜`missing_gold_answer` 判定宽于其定义（当前 0 影响）**

- 问题：判定条件是"答案列表中没有任何 dict 元素"，因此"答案非空但元素全是 str/int"也会落入 `missing_gold_answer`，与 md/JSON 的定义"`answer.answer` 为 null 或空列表"不一致。本轮全量核对这类 multihop+entity 记录为 0 条，故无数据影响。
- 建议：改为显式判 `not items`（None 或 `[]`）走 `missing_gold_answer`，其余无 QID 情形归 `no_answer_qid`，使代码与定义字面一致。

**N8｜`src/data/filter_mintaka.py:81-82,160-163`｜级别：建议（低）｜QID 判定与去重口径未写进 S2.2**

- 问题：实现用 `is_qid`（`Q` + 纯数字），S1/S2.2 的判定表达式写的是 `str(name).startswith("Q")`；`answer_qids` 也做了去重而 S2.2 只写"保序"。两项当前均 0 条差异（全量无"Q 开头但非合法 QID"的 name，无重复答案 QID），但契约未覆盖实现行为。
- 建议：S2.2 明确"QID 形态 = `Q` + 数字"与"`answer_qids` 是否去重"，或代码改用 `startswith("Q")` 与保留原样。

### 7.4 复查结论

**需修复（1 项重要，6 项建议；M1、M2、S1—S10、S12 已关闭，S11 部分关闭）**

- 修复质量：M1、M2 的实质问题已解决且留痕完整（51 条清单可逐条回查原始数据、表 1 声明受影响条数）；S1—S10、S12 均按建议落地，其中 S1/S3 已用负向测试证明"断言真的会中止"而非只打印。
- 数据结论未变：772 / 98 / 220、唯一起始实体 519 / 98 / 192、原始与筛选后 id 交集全 0、并集 20,000 / 1,090，重跑逐字节一致，可复现性成立。
- 唯一需在节点 3 开工前关闭的是 **N1**：`gold_entities` 去重与 `plan_spec` S2.2（重复不删）方向相反，且 md/README 引用了与自身实现相反的标准条款。该问题不需要改数据口径的实质结论，但必须让"代码—规格—表 1"三处口径一致并升版，否则节点 3 的建图侧与论文表 1 无法对齐。
- N2—N8 为一致性与健壮性建议，可随 N1 一并处理，不阻塞节点 3 开工。

---

## 8. 复查（2026-12-27，N1—N8 修复后）

### 8.1 复查方式与重跑证据

- 工作根 `<WORK>` 全程只读；重跑在全新副本 `<TMP>/node2_r3`（`cp -a`）执行 `bash scripts/run_node2_pipeline.sh`，**退出码 0**，4 个原始文件按哈希跳过下载。
- 重跑产物与工作根**逐字节一致**（也与本次要求的目标值一致）：

| 产物 | SHA256 前缀 | 重跑 vs 工作根 |
| --- | --- | --- |
| `mintaka_train_hi_multihop_entity.jsonl` | `017e180a…` | 一致（772 行） |
| `mintaka_dev_hi_multihop_entity.jsonl` | `5f4e0a13…` | 一致（98 行） |
| `mintaka_test_hi_multihop_entity.jsonl` | `bc54b0ff…` | 一致（220 行） |
| `results/excluded_missing_answer.jsonl` | 51 行 | 一致（`cmp` 通过） |
| `results/table1_stats.json` | — | 除 `generated_at` 外深度相等 |

- 负向测试（另建 `<TMP>/node2_r3neg` 副本，删 1 条 dev 原始记录后重跑）：退出码 1，报错"原始 id 并集 19999 != 计划书官方总数 20000"；`data/processed/mintaka_dev_…jsonl` 与 `results/table1_stats.json` 的哈希在前后完全相同（`5f4e0a13…` / `551ee611…`），无 `*.tmp` 残留 → 校验确实前置于落盘。
- 对 `evaluate_conditions` 做了四种 answer 形态的定点调用：`null`→`missing_gold_answer`、`[]`→`missing_gold_answer`、`["text"]`→`no_answer_qid`、`[{"name":"foo"}]`→`no_answer_qid`。

### 8.2 N1—N8 逐项结论

| 项 | 结论 | 证据 |
| --- | --- | --- |
| N1 `gold_entities` 保序、重复不删 | **关闭** | `src/data/filter_mintaka.py:102-110` 只过滤不删重，`to_row:166` 直接取用；实测含重复行 train 6 / dev 1 / test 2 且重复 QID 完好。分布：含重复 train **594/155/21/2**、dev **73/21/3/1**、test **172/42/5/1**；`gold_entity_count_distribution_dedup` 参考值 **599/151/20/2**（dev 74/20/3/1、test 173/42/4/1）；`unique_seed_entities` 仍 **519/98/192**（按集合计，不受重复影响）。`results/table1_stats.md:120-133` 明确"含重复=实际写入值、去重=参考"，`:150` 与 `data/README.md:27` 已改为"S2.2 第 1 条：保序、重复不删"，与 `docs/plan_spec.md:77,88` 一致（S2.2 原文未改，代码回退到规格，故无需升版）。 |
| N2 原因码键名 | **关闭** | `filter_mintaka.py:67-74` 六个键与 plan_spec S5 逐字一致（`missing_hi_translation`/`not_multihop`/`non_entity_answer`/`no_question_entity_qid`/`missing_gold_answer`/`no_answer_qid`），顺序即条件 1→5；重跑打印与 `excluded_by_reason` 均用新键；`results/table1_stats.md:73` 已改为"键名逐字取自 plan_spec S5"（与原句相反的错误已消除）。 |
| N3 清单路径 | **关闭** | 落盘路径改为 `RESULTS_DIR/excluded_missing_answer.jsonl`（`filter_mintaka.py:499`）；重跑后 `results/` 下有该文件（51 行）、`reports/` 只剩 `download_manifest.json`，旧的 `reports/excluded_missing_answer.jsonl` 已不存在；`table1_stats.md:77,195` 与 `data/README.md:40,54` 均指向 `results/`。 |
| N4 校验后原子写 | **关闭** | 顺序已改为"内存筛选/统计 → 校验（`filter_mintaka.py:324-378`）→ 序列化并先算哈希（`:380-398`）→ 原子写（`:198-208`、`:493-506`）→ 回读校验行数与 SHA256（`:508-515`）"；负向测试证明失败时 processed 与 results 哈希完全不变、无 `.tmp`；`selfcheck.validation_before_write=true`。 |
| N5 报错文本 | **关闭** | `:370-373` 拆成两条独立断言与独立消息（"!= 原始各划分条数之和" / "!= 计划书官方总数 20000"），实测触发时只输出后者且语义清晰；`OFFICIAL_TOTAL` 常量（`:62`）与 `official_total_expected` 入库。 |
| N6 manifest 跳过分支语义 | **关闭** | `src/data/download_mintaka.py:115-127`：跳过分支 `skipped: true`、`http_content_length: null`、`resolved_commit` 沿用 `prev`、`downloaded_at` 保留原始下载时间；工作根 manifest 实测 `files[].skipped=true`、`http_content_length=null`、`resolved_commit=b6146ffb…`、`downloaded_at=2026-12-27T01:37:20+08:00`；顶层新增 `head_commit_observed` + `head_commit_note`（`:159-160`）说明"文件来源以各条目为准"。 |
| N7 `missing_gold_answer` 判定 | **关闭** | `:158-160` 改用 `raw_answer_items` 判 `not items`（null 或空列表），不再以"有无 dict 元素"代替；四种形态定点验证符合定义；当前 51 条仍全部为 null，计数 40/2/9、`no_answer_qid` 0/0/0 未变；`table1_stats.md:77` 说明已写明"严格按此判定，不看元素类型"。 |
| N8 QID 判定与去重口径 | **关闭** | `is_q_prefixed`（`:92-94`）按 `startswith("Q")` 判定，`is_strict_qid`（`:97-99`）降级为诊断专用；`q_prefixed_non_numeric` 三划分均 0，并写入 `contract_notes.qid_form`（`:456-457`）与 `table1_stats.md:151`；`answer_qids` 保序不去重（`:172`），docstring `:15-21`、`:18-21` 与 md `:156-158` 写明重复答案 QID 会由自检 `:340-341` 拦下并要求回规格。 |

### 8.3 无回归复核

| 复核项 | 结果 |
| --- | --- |
| 严格筛选条数 | 772 / 98 / 220 ✓ |
| 筛选瀑布（test） | 4,000→4,000→400→229→229→220 ✓（与上一版逐格相同） |
| 排除原因 | missing_hi_translation 0/0/0、not_multihop 12,600/1,800/3,600、non_entity_answer 586/99/171、no_question_entity_qid 2/1/0、missing_gold_answer 40/2/9、no_answer_qid 0/0/0 ✓ |
| id 交集 / 并集 | 筛选后 0/0/0、原始 0/0/0、原始并集 20,000、筛选后并集 1,090 ✓ |
| 唯一起始实体 | 519 / 98 / 192 ✓ |
| 答案 QID 数量分布 | 741/25/6、92/6、211/7/2（未受 N1 影响）✓ |
| 类别分布合计 | 772 / 98 / 220 ✓ |
| 标签缺失 | 378/809、47/104、122/231 ✓ |
| 兜底 | `fallback_applied=false`、`test=220 >= 150` ✓ |
| 原始哈希 | `sha256sum -c SHA256SUMS` 四个文件 OK ✓ |

### 8.4 观察项（不判未关闭）

- `reports/download_manifest.json` 顶层键由 `resolved_commit` 改名为 `head_commit_observed`（语义更准，但属 schema 变更）。当前无消费方（节点 3 未开工），`filter_mintaka.py` 也只读 `files[].downloaded_at`；建议在 plan_spec S9 或 README 登记该文件的字段表，避免节点 3 / 论文附录 A 按旧键取值。
- `answer_labels` 为 dict，无法表达"同一答案 QID 出现两次"；当前 0 条，且自检 `:340-341` 会在出现时直接报错，属已被显式兜住的已知边界。

### 8.5 结论

**通过**（N1—N8 全部关闭，无未关闭项；2 项观察建议不影响节点 3 开工）。

- 数据口径回到 plan_spec S2.2 冻结契约（保留重复、保序），三份 JSONL 哈希 `017e180a…` / `5f4e0a13…` / `bc54b0ff…` 与要求一致；重跑可复现、负数路径已验证。
- 一致性收口完成：原因码、路径、报错文本、判定条件、QID 形态与去重口径均与规格逐字对齐，表 1、`data/README.md`、JSON `contract_notes` 三处表述一致。
- 无回归：772 / 98 / 220、id 交集 0、并集 20,000 均保持；可进入节点 3。
