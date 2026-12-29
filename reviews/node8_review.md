# 节点 8（Full 四特征校准 + τ 拒答 + FastAPI/Streamlit + v0.1 冻结）静态审查报告

- 审查日期：2026-12-27｜审查角色：代码审查工程师（**只审不改**）
- 审查对象：`src/pipeline/full.py`、`src/pipeline/run_node8.py`、`src/api/app.py`、`frontend/streamlit_app.py`、`configs/node8_full.json`、`tests/node8_{test,api_test,frontend_smoke}.py`、`results/node8_*`、`results/predictions_full_dev.jsonl`、git `1cb443f`/tag `v0.1`→`7bc0e5e`、`docs/plan_spec.md`（v1.1.8 S10.3/S10.4/S10.5/S10.6）、`docs/gates.md`
- 基准：计划书 v1.1 §4.4/§5.3/§5.4/§10；plan_spec v1.1.8 的 S10.3（四特征）、S10.4（5 折 OOF + dev 选 τ）、S10.5（API 契约）、S10.6（冻结与 tag 文本）
- 方式：工作根只读；`<TMP>/n8` 全量副本内跑 64 单测 + 3 前端冒烟 + 两次全流程重跑；官方 kg 指标另起子进程；OOF ECE/Brier 与 τ 曲线由 `results/node8_train_oof.json` 逐条复算；503 错误体用坏路径配置实测。
- 结论：**需修复（阻断 0 / 重要 2 / 建议 6）**。校准、拒答曲线、API 契约、前端真实 HTTP、git 冻结与可复现性均通过；两项重要问题为"第四特征退化"和"错误分支泄漏绝对路径"。

---

## 1. 问题清单（按级别排序）

### 重要

**M1｜[src/pipeline/full.py:6,100](file://<WORK>/src/pipeline/full.py#L100) `path_len_norm = len(path)/2`｜级别：重要｜四特征中的 `path_len_norm` 在 train/dev 上恒为 1.0，S10.3 声称的取值 {0, 0.5, 1} 实际不可达，有效特征只有 3 个**

- 证据：Full 走 P1 的 depth=2 池（节点 7 M1 修复后池定义=存在 2 跳路径），因此 `top.path` 恒为 2 条边。`predictions_full_dev.jsonl` 98/98 条 `hop=2`、`evidence_path` 边数全为 2 → `path_len_norm ≡ 1.0`；train 同理（同一池规则、`target_depth_used=2`）。
- 后果：模型 `coef = [-7.2966, **0.3566**, 1.9413, 2.6644]` 中第二维系数只等价于截距平移，`intercept=0.1424` 与它共线；论文/README 若写"四特征"并列举取值范围，与实际设计矩阵不符（S10.3 明确"四维固定不得扩维"，因此不能靠加维补救）。
- 建议（升版登记，二者择一）：
  1. 保留四维但对退化维改定义，使其在本池内可取 {0,0.5,1}（例如改为"top1 路径长度 − pool 内最短路径长度"、"top1 路径中 1 跳可达成员比例"等，仍取 [0,1]）；
  2. 保留现定义，在 S10.3 增一句"Full 池恒为 depth=2 ⇒ `path_len_norm` 恒 1，实际生效 3 维"，并在论文 §4.4 与 `node8_calibration_model.json` 的 `feature_config.note` 里同步；README"四特征"处加脚注。

**M2｜[src/api/app.py:73](file://<WORK>/src/api/app.py#L73) + `:305-307,313-314,328-333,340-341`｜级别：重要｜503 错误体把异常原文透出，包含服务器绝对路径，违反 S10.5"不得返回密钥、绝对路径"**

- 实测（`<TMP>/n8`，把 `paths.manifest` 指向 `/nonexistent/dir/manifest.json`）：
  `GET /api/health` → `503 {"error":{"code":"snapshot_not_loaded","message":"FileNotFoundError: [Errno 2] No such file or directory: '/nonexistent/dir/manifest.json'","request_id":...}}`；`/api/config`、`/api/ask` 同。
- 根因：`Service.__init__` 把 `f"{type(exc).__name__}: {exc}"` 存进 `self.error`，`health/config/ask` 在未加载分支直接把它当 `message` 返回。
- 建议：`self.error` 只存**脱敏**文本（异常类型 + 相对路径或错误码，例如 `"manifest_not_found: data/snapshot/manifest.json"`），绝对路径细节写进 `results/*.log`；补 1 条契约单测断言"503 响应体不含 `/`"。

### 建议

**S1｜tag `v0.1` 消息（`git cat-file -p v0.1`）｜级别：建议｜"kg Hits@1 0.30" 与 Full dev 8.16% 并非同一数据集，需登记说明（不可重打 tag）**

- 事实：tag 文本 `v0.1 frozen: manifest 39ff42e4..., snapshot 1,090 recs, kg Hits@1 0.30, caps 4000/1200` 是 plan_spec **S10.6 规定的固定文本**（该行同时规定"tag 后禁止 amend/rebase/改写历史"），而 `0.30` 来自节点 6 的 dev 冒烟 20 条（`results/first_metrics.json`），v0.1 主方法 Full 在 dev 98 条上是 **0.0816**。两者都出自官方 kg 口径，但样本不同。
- 建议：不改 tag（规格禁止），在 `README.md` 的"版本/指标"处加一行——`v0.1 tag 中的 kg Hits@1 0.30 = 节点 6 dev 冒烟 20 条；v0.1 主方法 Full = dev 98 条 0.0816`，并在 plan_spec S8 登记该歧义（S8-13）。

**S2｜`results/node8_run_meta.json` 的 `git_commit` 与 tag 指向不同提交｜级别：建议｜需一句话说明，避免被误读为脏树**

- 事实：`run_meta.git_commit = 1cb443f…`（代码提交），tag `v0.1` 指向 `7bc0e5e`（发布提交，改动仅 `results/node7_run_meta.json`、`results/node7_timing.json`、`results/node8_run_meta.json` 的时间戳/提交号）。工作树当前 `git status` 为空，`worktree_dirty=false` 属实（该字段是运行开始时取的）。
- 建议：README/附录 A 注明"1cb443f=代码冻结提交，7bc0e5e=结果文件回填提交"，并在 run_meta 内加 `release_commit` 字段（若不想改产物，至少在文档中说明）。

**S3｜`results/node7_timing.json`、`results/node7_run_meta.json` 被节点 8 运行重写｜级别：建议｜上游节点的耗时/时间戳随下游重跑漂移**

- 事实：`1cb443f→7bc0e5e` 的 diff 显示 node7 的两个文件被改（`started_at 17:30:04 → 18:01:05`、`duration_ms 20682 → 21145`，run_id 未变），原因是 node8 全流程会重跑 P1 并覆盖 timing/run_meta。
- 建议：node8 重跑时把 node7 的 timing 写到独立文件（如 `node7_timing_rerun.json`），或让 node7 两个文件在 node8 阶段只读；至少在 README 说明"这些时间戳不稳定，指标文件稳定"。

**S4｜[src/pipeline/run_node8.py:568](file://<WORK>/src/pipeline/run_node8.py#L568) 的 note 写"test 181/220"｜级别：建议｜181 来源不明，与表 1 的 220/192 不一致**

- 事实：test 处理集实测 220 条、唯一 seed 192、单答案 211、hi 答案标签非空 0 条，均不等于 181。
- 建议：改为"test 220 条（192 唯一实体）未使用"，或注明 181 的具体口径（如某条件下计数），避免论文引用错数。

**S5｜`results/node8_dev_metrics.json` 的 `threshold.selected` / `dev.full.high_confidence_error_rate`｜级别：建议｜τ=0 使拒答退化为空操作，"高置信错误率"实为整体错误率**

- 事实：我复算 τ 曲线与 sensitivity 一致（τ=0：coverage 1.0、answered_error 0.9184；τ=0.05：coverage 0.1633、error 0.5625）。dev 概率分布极端左偏（94/98 < 0.2，p25=0.0011，max 0.2369），我另按 **0.001 步长**重扫，仍只有 τ ≤ 0.001 满足 coverage≥0.6，且 error 同为 0.9184 → **τ=0 是唯一可行点，不与 S10.4 冲突**，但"拒答"在本校准状态下没有生效空间（abstain 0%、coverage 100%）。
- 建议：产物加 `operating_point_feasible: false` + `reason: "p75=0.0255，任何 τ>0 使 coverage<0.6"`，并把 0.001 细网格结果一并固化以自证"不是网格太粗"；论文明确写"拒答仅给出曲线、不声称降低高置信错误"，`high_confidence_error_rate` 改名或在旁注明"τ=0 时等于整体错误率"。

**S6｜被 git 跟踪的文件里仍有绝对路径｜级别：建议｜交付物卫生**

- 命中（`git ls-files` 全扫 `<HOME>`）：`reports/font_manifest.json`（`~/.local/share/fonts/NotoSansDevanagari-Regular.ttf`）、`results/first_metrics.json`（官方脚本命令含 `<HOME>/.../evaluate.py`）、`results/node3_selfcheck.json`（`<HOME>/.../data/snapshot/dev.jsonl`）、`results/node8_run_meta.json`（`command.argv` 含 `.venv/bin/python` 绝对路径）、`docs/snapshot_acceptance.md` 与若干 `tests/*_report.md`。
- 建议：报告类文件脱敏为相对路径；`run_meta.command.argv` 记相对解释器或 `sys.executable` 的 basename；`font_manifest.json` 记字体名+sha 而非绝对路径。

---

## 2. 已独立核验通过项

| 核验点 | 我的做法 | 结果 |
|---|---|---|
| 5 折 OOF 口径 | 读 `node8_train_oof.json`：772 条、正例 28（基率 3.63%）、`stratify_by=category`、5 折逐个 `valid_positives` 3—7、`C_counts={"10.0":5}`（内层 3 折全选 10） | 与 S10.4 一致 |
| OOF ECE / Brier | 用 772 条 `rows` 逐条复算（5 箱） | **ECE 0.007434、Brier 0.030404**，与产物 0.007433/0.030404 一致（1e-6 内） |
| dev ECE | 用 `predictions_full_dev.jsonl` 的 `calibrated_conf` 与命中逐条复算 5 箱 | **0.045868 < 0.05** → 按 S10.4 直接用 LR 概率（`calibration.mode=none`）成立 |
| 无 test 泄漏 | 配置 `paths` 只含 train/dev；代码 `test_set_used:false`；`data_version` 仅引 test 哈希 | 通过（test 内容未被读取） |
| τ 只在 dev 选 | `threshold` 块在 dev 上网格 0—1 步长 0.01，`objective=min_answered_error`、`min_coverage=0.6` | 通过 |
| τ 曲线可复算 | 我按 101 点重扫 | τ=0：coverage 1.0 / error 0.9184；τ=0.05：0.1633 / 0.5625，与 `sensitivity` 逐项一致 |
| Full 是否官方 kg | 我另起子进程跑 `evaluate.py --mode kg`（98 条 raw dev + `predictions_full_dev.jsonl`，abstain 记空） | **EM 0.0816 / F1 0.0816 / Hits@1 0.0816**，与产物 `hits@1_answered=8/98` 一致，`delta_vs_p1=0`（τ=0 无拒答，故与 P1 相同） |
| API 契约（S10.5） | 读 `app.py` + 64 项单测（含 `node8_api_test.py` 契约/错误码/τ 提前拒答/同请求同答案） | `/api/health` 字段齐（含 503 分支）；`/api/ask` 含 `request_id/answer{qid,label,label_lang}/citations/path/raw_score/calibrated_confidence/abstained/threshold/system_mode/latency_ms/snapshot_version`；错误码 400（缺 question、未知 mode、非法 seed）、422（`snapshot_missing`）、503（`snapshot_not_loaded`）、500（统一兜底），统一错误体 `{error:{code,message,request_id}}` |
| OFFLINE / 不联网 | `create_app` 在非 `OFFLINE=1` 直接 `RuntimeError`；前端 `API_BASE` 默认 `http://127.0.0.1:8000` | 通过（无外部主机） |
| config 回显 | `public_config()`：`caps{4000,1200}`、`astar{w_len,w_rel,max_expansions,h_mode}`、`calibration{features,C,C_final,tau,mode,model_sha256,train_records,qa_sim}`、`snapshot{manifest_version,manifest_sha256,records,index_id,index_observed_at,source 六字段}`、`llm{enabled:false}`、`offline:true` | 通过（source/cap/τ/模型哈希齐备） |
| 无密钥 | `git ls-files` 扫 `API_KEY/OPENAI/secret` | 仅 1 处误报（西语书名 `cámara secreta`），无真实密钥 |
| 前端真实 HTTP | 读 `frontend/streamlit_app.py`（`httpx.get/post` 到 `API_BASE`）+ 跑 `tests/node8_frontend_smoke.py`（真起 uvicorn + Streamlit AppTest） | **3/3 通过**，断言"后台日志里出现同一 `request_id` 与同一 `question`"，即请求确实到达后台 |
| 冻结一致性 | `git log/tag/status`、`git ls-files`、`git diff 1cb443f 7bc0e5e` | commit `1cb443f`、annotated tag `v0.1`→`7bc0e5e`、**91 个跟踪文件**、`git status` 干净、`.gitignore` 已排除 `data/raw/`、`data/snapshot/*.jsonl`、`results/*.jsonl`、`__pycache__`、`.env*` |
| 产物可由冻结代码复现 | `<TMP>/n8`（无 git）两次跑 `run_node8_dev.sh`，再与工作根已提交文件逐字节比对 | `node8_dev_metrics.json`、`node8_calibration_model.json`、`node8_train_oof.json`、`predictions_full_dev.jsonl` **两次逐字节一致，且与 1cb443f 提交版本逐字节相同**（唯一差异是 `run_meta` 的 git/时间戳字段，属预期） |
| 单测 | `<TMP>/n8` 内 `pytest tests -q` | **64 passed**（含节点 2/5/7 回归 + node8 校准/API 契约） |
| 前端冒烟 | `python -m unittest tests.node8_frontend_smoke -v` | **3 passed** |

> 说明：为在副本内跑单测，我向 `<WORK>/.venv` 安装了 `pytest`（仅本地环境；`requirements.txt` 未改、未被 git 跟踪、`worktree` 仍为干净）。此外 `<TMP>/n8/...` 内的 `data/` 与 `results/` 是副本，未触碰工作根。

---

## 3. 放行意见

**未通过（需修复），但仅剩 2 项重要，改动面很小。**

- M1（第四特征退化）影响的是**方法表述与论文 §4.4**，不改数值：Full 8.16%、覆盖率、ECE/Brier、τ 全部不受影响，因此可先定稿数据、再补规格与文案。
- M2（503 泄漏绝对路径）影响 S10.5 的硬性条款，改动局限在 `Service.error` 与 3 个未加载分支，补 1 条单测即可。
- S1（tag 文本歧义）按 S10.6 不应重打 tag，只需 README + S8 登记；S2/S3/S4/S5/S6 均为文档/产物卫生事项。
- 关闭标准：M1 在 S10.3 或 `feature_config` 明确"退化维"并同步论文/README；M2 503 响应体不含 `/` 且有单测；S1—S6 修改或由技术负责人书面登记"不修改 + 理由"。复查只需在副本重跑 `scripts/run_node8_dev.sh` + `pytest tests` + 一次 503 实测。

---

## 4. 复查记录（2026-12-27 第二轮，`n8-20261227-full-53e33e522e12`，commit `103dd8b`，tag `v0.1`→`7a6f0d0`）

**结论：通过。阻断 0 / 重要 0 / 建议 4（新增 4 项建议，均不阻塞）。** 工作根只读；`<TMP>/n8c` 全量副本内跑 66 单测、3 前端冒烟、两次全流程重跑与坏路径 503 实测。

### 4.1 逐项关闭

| 项 | 复核方式 | 证据 | 判定 |
|---|---|---|---|
| **M1** 第四特征去退化 | 读 [full.py:86-105](file://<WORK>/src/pipeline/full.py#L86-L105) + 产物统计 + 重算 | 定义改为 `min_path_len(candidate)/2`，`min_path_len = min(len(p) for p in candidate.paths)`（[run_node8.py:166-180](file://<WORK>/src/pipeline/run_node8.py#L166-L180)，由 cap 后子图路径枚举得到，非硬编码）；dev 实测 `min 0.5 / max 1.0 / mean 0.943878`（=87 条 1.0 + 11 条 0.5，整数解自洽），train `mean 0.954663`，`values:[0.5,1.0]` 写入 `feature_config`；系数由 `[-7.2966, 0.3566, 1.9413, 2.6644]/intercept 0.1424` 变为 `[-7.4111, **1.1858**, 1.8895, 2.6682]/intercept -0.5073`，退化共线消失 | **关闭** |
| M1 指标重算 | 用 `node8_train_oof.json` 772 条 rows 复算 5 箱 ECE/Brier；用 dev `calibrated_conf` 复算 | OOF **ECE 0.007318 / Brier 0.030197**（自述 0.0073）；dev **ECE 0.047319 < 0.05**（自述 0.0473）→ 仍按 S10.4 直接用 LR；Full `hits@1_answered 8/98 = 0.081633`；τ=0、coverage 1.0、abstain 0.0；`operating_point_feasible=false`、`feasible_taus=[0.0]`、`fine_grid{step 0.001, n 1001, n_positive_feasible 1}` | **关闭** |
| **M2** 503 脱敏 | 坏路径实测（`manifest`→`/nonexistent/dir/manifest.json`） | `/api/health`、`/api/config`、`/api/ask` 均 `503 {"code":"snapshot_not_loaded","message":"离线资源不可用（manifest.json）"}`，**响应体不含 `/`**；细节只写 `results/api_startup_error.log`（已被 `.gitignore` 的 `*.log` 排除）；新增 `test_bad_path_503_is_sanitized_end_to_end` 真实通过 | **关闭** |
| **S3** node7 产物漂移 | `git diff 1cb443f 7a6f0d0 -- results/node7_{run_meta,timing}.json` + 副本内两次 node8 重跑后再比对 | 差异 **0 行**；重跑后 `node7_run_meta.json`/`node7_timing.json`/`node7_latency.jsonl`/`node7_dev_metrics.json` 与工作根**逐字节一致**，`started_at` 仍为 17:30:04（node8 不再覆盖 node7 计时） | **关闭** |
| **S4** 220/192/211 | 读 [run_node8.py:622](file://<WORK>/src/pipeline/run_node8.py#L622) + 独立统计 test | 注释改为"test 220 条（192 个唯一起始实体、211 条单答案）未使用"；我实测 220 / 192 / 211 完全相符 | **关闭** |
| **S5** τ=0 拒答退化 | 读 metrics | `high_confidence_error_rate = 0.918367`，与 `1-hits@1_answered` 相同，且已加 `high_confidence_error_note`（"τ=0 时全部记录被回答，该值等于整体错误率；仅作曲线端点"）+ `operating_point_feasible:false` + 0.001 细网格 | **关闭** |
| **S6** 绝对路径 | `git ls-files` 全扫 | 我上轮点名的 5 个文件（`reports/font_manifest.json`、`results/first_metrics.json`、`results/node3_selfcheck.json`、`results/node8_run_meta.json`、`docs/snapshot_acceptance.md`）**已无 `<HOME>`** | **关闭（按约定范围）**；仓库其他位置仍有残留，见 N4 |
| **S1** tag 文本歧义 | `git cat-file -p v0.1` + README:121-122 + S8-13/S8-14 | tag 消息 = `... smoke kg Hits@1 0.30 (n=20); Full dev Hits@1 8.16% (node8)`，与 S8-13 规定文本**逐字一致**；README 明确"samples 不同、不得混写"；重打与双 commit 口径已登记 S8-13/S8-14 | **关闭** |
| 冻结与可复现 | `git log/describe/status`、`git ls-files`、副本两次重跑 | commit `103dd8b` → 发布 `7a6f0d0`，`git describe --tags` = **v0.1**，工作树干净，92 个跟踪文件；`run_meta.run_id=n8-20261227-full-53e33e522e12`、`git_commit=103dd8be…`、`worktree_dirty=false`；`node8_dev_metrics/model/train_oof/predictions_full_dev` 两次逐字节一致，**且与工作根（即 103dd8b 产物）逐字节相同** | **通过** |
| 测试 | 副本内 `pytest tests -q` + `unittest tests.node8_frontend_smoke` | **66 passed**；前端冒烟 **3/3 OK**（真起 uvicorn + Streamlit AppTest，断言后台日志同 `request_id`/同 `question`） | **通过** |

### 4.2 新增建议（4 项，均建议级）

**N1｜`docs/env_baseline.md` 不存在｜建议｜S8-11③ 与 S8-14 都指定该文件承载"双指纹算法+打包范围"和"两个 commit 的口径句"，但 `docs/` 下无此文件**

- 证据：`ls docs/` = `01_…`、`02_…`、`gates.md`、`plan_spec.md`、`snapshot_acceptance.md`；`grep -rn env_baseline` 只有 plan_spec 里的要求本身；"记录产出该次指标的提交"一句也只出现在 plan_spec。
- 建议：新建 `docs/env_baseline.md`（双指纹算法、`src`+`scripts` 打包范围、复算命令、S8-14 口径句），或在 plan_spec 把该要求改指 README 对应小节；README 补一句"查指标看 `run_meta.git_commit`，查冻结版本用 `git describe --tags`"。

**N2｜[docs/plan_spec.md:381](file://<WORK>/docs/plan_spec.md#L381) S10.6 未随 v1.1.9 更新｜建议｜仍写"tag 消息固定文本 `… kg Hits@1 0.30, caps 4000/1200`"与"tag 后禁止 amend/rebase/改写历史"，与 S8-13 允许重打、且实际消息已改互相矛盾**

- 建议：把 S10.6 的固定文本改为"见 S8-13"，并把"禁止改写历史"限定为"tag 推送远端后禁止重打；未推送前重打须按 S8-13 记录新旧 hash"。

**N3｜[docs/gates.md](file://<WORK>/docs/gates.md) 门槛表缺 G7/G8｜建议｜`G3/G5/G6` 之后没有节点 7、节点 8 两行**

- 建议：补 `G7 节点 7 复查 | 通过（M1/M2 关闭，R1/R2 建议级）| reviews/node7_review.md §4`、`G8 节点 8 复查 | 通过（M1/M2/S3—S6 关闭）| reviews/node8_review.md §4`。

**N4｜绝对路径残留（范围外）｜建议｜`git ls-files` 仍有 11 个文件、48 处 `<HOME>`**

> 处置（2026-12-27）：已按 `<WORK>` 占位清理 `docs/`、`reviews/`、`tests/` 与测试结果文件；`tests/*_verify.py` 改为相对项目根解析（`BASE = … ) or __file__ 的父目录`）。清理后 `git status` 干净，commit 见 `docs/gates.md` G8-C2。

- 分布：`docs/plan_spec.md`（文档引用）、`tests/node2_test_report.md`、`tests/node4_test_report.md`、`tests/node7_test_report.md`、`tests/node2_verify.py`、`tests/node7_verify.py`、`tests/node2_verify_result.json`，以及 `reviews/node2|5|7|8_review.md`（评审证据，含本文件）。
- 建议：评审文件里的链接属证据，可保留；但 `tests/*_verify.py`（可执行）与 `tests/*_test_report.md`（交付表格来源）建议改相对路径或 `<WORK>` 占位，避免节点 15 公开仓库时暴露本地目录结构。

### 4.3 放行意见

**通过，可进入节点 9（全量 test 一次评价）与终检。** M1/M2 两项重要已从代码、产物、单测三侧闭合，S1—S6 亦已按建议落地；新增 4 项均为文档/范围类建议，不影响指标与冻结一致性。进入节点 9 前提醒两点：(a) test 首跑后 `run_meta` 与新 tag 需按 S8-13/S8-14 口径同步；(b) test 全量需断言 `hit_cap=0`、`OFFLINE=1`、`test_set_used=true`（首次），并把 S5 的 `operating_point_feasible` 口径带入论文表 3。
