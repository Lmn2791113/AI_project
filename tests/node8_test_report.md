# 节点 8 独立验收测试报告（只验不改）

- 验收对象：`<WORK>`，冻结 tag `v0.1` → commit `7a6f0d0`，冻结产物 `run_meta.git_commit = 103dd8b`。
- 验收方式：把工作树整体复制到 `<TMP>/node8_verify`（177 MB，排除 `.venv`，复用同一虚拟环境），在副本内重跑全流程、独立复算指标、真实起服务做 HTTP 验收；工作根只读，仅新增本报告与两个验证脚本/结果。
- **结论：通过。** 指标、接口、冻结对象、单测四组验收全部符合；唯一不满足的验收子项是「工作树干净」（见 §8.1，文档级偏差，不影响 tag、提交与指标产物）。
- 自动化检查通过率：复算脚本 33/33、API 脚本 9/9、单元测试 66/66、前端冒烟 3/3，合计 **111/111**；验收子项 25/26 符合（1 项见 §8）。

---

## 1. 环境与副本

| 项 | 值 |
|---|---|
| 时间 | 2026-12-27（Asia/Shanghai） |
| Python | 3.13.5（`.venv`，CPython linux） |
| 依赖 | numpy 2.5.3、scikit-learn 1.9.1、pandas 3.0.5、regex 2026.12.10、fastapi 0.141.1、uvicorn 0.44.0、streamlit 1.57.0、httpx 0.28.1 |
| 副本 | `<TMP>/node8_verify`（`tar` 拷贝工作树，`.venv` 不复制，通过 `PYTHON=<WORK>/.venv/bin/python` 复用同一环境） |
| 数据 | train 772 / dev 98 / test 220 = 1,090 条；`manifest` sha256 `39ff42e4…3875` |
| 离线 | 所有复跑命令 `OFFLINE=1`；API 验收在 `unshare -rn`（仅 loopback）网络命名空间内执行 |
| 冻结标识 | `run_id = n8-20261227-full-53e33e522e12`、`model_sha256 = 14f4033e…734d` |

副本与工作根在验收开始时内容一致（副本初始 `git status` 只显示 `M reviews/node8_review.md`，与工作根相同）。

---

## 2. 验收项对照（计划书验收标准 → 实测）

| 编号 | 验收项（要求） | 预期 | 实际 | 判定 |
|---|---|---|---|---|
| 1.1 | train 规模与折法 | 772 条，按 `category` 分层 5 折 OOF | 772；5 折验证集 155/155/154/154/154，逐折 `categories` 计数与产物一致 | 通过 |
| 1.2 | C 网格与内层折数 | `C∈{0.01,0.1,1,10}`、内层 3 折选参 | 5 折均选 `C=10.0`；`C_counts={10.0:5}`、`C_final=10.0`（众数，平局取小） | 通过 |
| 1.3 | OOF 校准质量 | OOF ECE≈0.0073、Brier≈0.0302 | ECE **0.007318**、Brier **0.030197**（独立复算一致，逐条 OOF 概率 max\|Δ\|=4.98e-07） | 通过 |
| 1.4 | dev 校准误差 | dev ECE≈0.0473 | ECE **0.047319**（<0.05，故按 S10.4 不叠 Platt，`mode=none`）、Brier 0.055277 | 通过 |
| 1.5 | 无 test 泄漏 | 训练/选参/选 τ 全程不读 test | 审计钩子记录推理期 data 目录打开：仅 train/dev 快照与 labels，**0 次 test 路径**；配置无 test 键；`metrics.dataset.test_set_used=false`；train/dev/test QID 两两交集 0；删去 dev `answer_*` 字段后 98 条 top1/路径完全不变 | 通过 |
| 1.6 | τ 只在 dev 选 | τ 只用 dev 98 的概率与标签 | 代码 `run_node8.py:337-340` 仅用 `dev_probs/dev_y`；复算在 dev 上选中 τ=0.0 | 通过 |
| 2.1 | Full 官方 kg Hits@1 | 8/98 = 8.16% | 官方 `evaluate.py --mode kg` 复算 **8/98 = 0.081633**（P1 基线同为 8/98） | 通过 |
| 2.2 | τ 与覆盖率 | τ=0、覆盖 100%、拒答 0% | τ=0.0、answered 98/98、coverage 1.0、abstain_rate 0.0 | 通过 |
| 2.3 | 有效操作点 | `operating_point_feasible=false` | false；0.01 网格可行 τ 仅 `{0.0}`；0.001 细网格可行 `{0.0,0.001}`，τ>0 且覆盖≥0.6 且误差严格下降的集合为空（整体 90 错） | 通过 |
| 2.4 | τ 曲线复算 | τ=0.01/0.05 曲线点可复算 | τ=0.01：覆盖 0.479592（47 条）、精度 0.170213（8 中）、错误率 0.829787；τ=0.05：覆盖 0.142857（14 条）、精度 0.5（7 中）、错误率 0.5；与 `metrics` 曲线逐字段一致 | 通过 |
| 3.1 | `/api/health` | 200，status/version/offline/snapshot 字段 | 200；`status=ok`、`offline=true`、`version=0.1.0`、`index_id=wikidata-dump-2026-11-23-git024e571`、`manifest_version=1.2.0` | 通过 |
| 3.2 | `/api/ask` | 契约字段、Full 阈值、证据、可复现 | 200；13 字段齐全；`threshold=0.0`、`abstained=false`、`conf=0.028039`、answer `Q1005`、2 跳路径、citations 含 seed/evidence/answer；同参数两次 `answer/path/raw_score/conf` 完全相同 | 通过 |
| 3.3 | `/api/config` | 回显 source/manifest/cap/τ/模型哈希 | `caps={max_edges:4000,max_candidates:1200}`、`tau=0.0`、`model_sha256=14f4033e…`（=文件实算）、`manifest_sha256=39ff42e4…`、`records=98`、`source` 6 字段齐全且非空、`llm.enabled=false`、无 `paths`、无绝对路径 | 通过 |
| 3.4 | 错误码 | 400/400/400/400/422/503 | 空问题→400 `missing_question`；模式 `B9`→400 `unknown_system_mode`；`language=en`→400 `unsupported_language`；无 seed 且问题不在 dev→400 `missing_seed_qids`；`Q999999999`→422 `snapshot_missing`；坏路径→503 `snapshot_not_loaded`；错误体统一 `{error:{code,message,request_id}}` | 通过 |
| 3.5 | OFFLINE 硬门槛与不联网 | `OFFLINE=1` 才启动；不访问外网 | 未设 `OFFLINE` 时 uvicorn 退出码 1、stderr 含 `OFFLINE=1`；`run_node8.py` 无 `OFFLINE=1` 退出码 2；全部 API 用例在 `unshare -rn`（无外网、仅 lo）内通过，`src/api`、`src/pipeline` 无网络库导入，前端 `httpx` 只打 `127.0.0.1` | 通过 |
| 3.6 | 503 脱敏 | 响应体不含 `/` | 三端点 503 响应体均为 `离线资源不可用（manifest.json）`，**不含 `/`**、不含 `nonexistent`；明细只落 `results/api_startup_error.log`（已忽略） | 通过 |
| 3.7 | 前端真实 HTTP | 前端请求确实到达后台 | 3 条冒烟用 Streamlit `AppTest` 驱动真实 `frontend/streamlit_app.py`，后台为真实 uvicorn 进程；断言后台日志同 `request_id`、同 `question`、`event=ask` | 通过 |
| 4.1 | git status 干净 | 无未提交变更 | **不满足**：`M reviews/node8_review.md`（+45 行，评审复查记录，非代码/产物）。详见 §8.1 | **未通过（文档级）** |
| 4.2 | 跟踪文件 92 | 92 | `git ls-files \| wc -l` = 92 | 通过 |
| 4.3 | 无 raw/snapshot/密钥 | 不入库 | 无 `data/raw/*`、无 `data/snapshot/*.jsonl`（仅 `manifest.json`/`index_observation.json` 元数据）；无 `.env`/secret/key/credential/.pem；tracked manifest 无绝对路径与密钥字段 | 通过 |
| 4.4 | tag 冻结 | annotated `v0.1` → `7a6f0d0` | `git cat-file -t v0.1 = tag`；`v0.1^{} = 7a6f0d023f93…`；HEAD=`7a6f0d0`；`git describe --tags = v0.1` | 通过 |
| 4.5 | run_meta commit | `103dd8b` | 冻结 `results/node8_run_meta.json` 的 `git_commit=103dd8be7cc6…59292f`，且是 tag 提交的祖先 | 通过 |
| 4.6 | 复跑逐字节不变 | 指标/模型/OOF/predictions 不变 | 4 个产物 sha256 与冻结记录完全相同（见 §3） | 通过 |
| 5.1 | 66 单测 | 66 通过 | `Ran 66 tests … OK`（16.1 s） | 通过 |
| 5.2 | 3 前端冒烟 | 3 通过 | `Ran 3 tests … OK`（12.3 s） | 通过 |

---

## 3. 副本复跑与逐字节一致性

命令（副本根目录）：

```bash
cd <TMP>/node8_verify
PYTHON=<WORK>/.venv/bin/python bash scripts/run_node8_dev.sh
```

复跑输出（节选）：

```
run_id: n8-20261227-full-53e33e522e12
train: n=772 正例=28 base=0.036269 C_final=10.0 校准=none OOF ECE=0.007318 (after 0.007318) Brier=0.030197
dev Full: τ=0.0 覆盖=98/98 (1.0) 拒答率=0.0 Hits@1(已答)=0.081633 端到端=0.081633 高置信错误率=0.918367 Brier=0.055277 ECE=0.047319
dev P1 基线: Hits@1=0.081633（8/98）
checks: offline=pass；frozen_constants=pass；cap_effective=pass；max_expansions_not_hit=pass；
        feature_range_0_1=pass；path_len_norm_not_degenerate=pass；determinism_dev=pass；answer_leak=pass；
        calibration_determinism=pass；official_vs_self_label=pass；tau_coverage=pass
real 0m41.305s（run_meta 记录 duration_ms=40160）
```

| 产物 | 冻结 sha256（前 16） | 副本复跑 sha256（前 16） | 结论 |
|---|---|---|---|
| `results/node8_dev_metrics.json` | `9b0e5fffff178473` | `9b0e5fffff178473` | 逐字节一致 |
| `results/node8_calibration_model.json` | `14f4033e9f90d3f4` | `14f4033e9f90d3f4` | 逐字节一致 |
| `results/node8_train_oof.json` | `9d487ce47ed8147b` | `9d487ce47ed8147b` | 逐字节一致 |
| `results/predictions_full_dev.jsonl` | `b7942395cad773c4` | `b7942395cad773c4` | 逐字节一致 |
| `results/node8_request_log.jsonl` | `b9bbe858c35330e5` | `fd273d55a8cf28ea` | 仅 `latency_ms` 不同（98 行逐条比较，差异键集合 = `{latency_ms}`，删除该字段后 98/98 完全相同；中位数 11.28→11.23 ms，最大 153.9→150.6 ms） |
| `results/node8_run_meta.json` | `ac595cbe294a3102` | `5183a49fb29de808` | 含时间戳/耗时/运行环境，设计上不承诺逐字节（副本内 `git_commit=7a6f0d0`、`worktree_dirty=true`，冻结值为 `103dd8b`/`false`） |

节点 7 历史产物（`node7_run_meta.json`、`node7_timing.json`、`node7_latency.jsonl`、`node7_dev_metrics.json`）在复跑后与工作根**逐字节一致**，未被节点 8 重写。

---

## 4. 独立指标复算（脚本 `tests/node8_verify.py`，33 项全通过）

复算脚本**不复用** `run_node8` 的推理/校准入口：按配置自行跑 P1、自行取四特征、自行用 `StratifiedKFold(5, shuffle, random_state=20261227)` + 内层 `StratifiedKFold(3, …, seed+101+fold)` + `GridSearchCV(neg_log_loss)` 重建 OOF 与最终模型，再用官方 `evaluate.py` 打标签。

关键结果：

- 四特征范围与 `metrics` 完全一致：train `path_cost_norm 0.5–1.0/mean 0.871114`、`path_len_norm 0.5–1.0/mean 0.954663`、`margin_rel 0–1/mean 0.096503`、`qa_sim 0–0.638298/mean 0.219108`；dev `path_len_norm mean 0.943878`。`path_len_norm` 取值集合 `{0.5,1.0}`，非退化。
- OOF 概率逐条复现（max|Δ|=4.98e-07，来源为产物保留 6 位小数）；全 train 重拟合系数与产物**完全相同**（max|Δcoef|=0，|Δintercept|=0）。
- `C_final=10.0`，`C_counts={"10.0":5}`。
- OOF ECE 0.007318 / Brier 0.030197；dev ECE 0.047319 / Brier 0.055277。
- τ 独立网格复算：覆盖≥0.6 的可行集 `{0.0}`，选中 τ=0.0；τ=0/0.01/0.05 曲线点与 `metrics.threshold.curve` 一致；0.001 细网格无「τ>0 且覆盖≥0.6 且错误条数严格下降」的点。
- Full 决策：98/98 回答、拒答 0、官方 Hits@1 8/98。
- 冻结核对：tag/commit/92 文件/敏感文件/逐字节一致均通过。

复算结论：`33/33` 通过，原始输出在 `tests/node8_verify_result.json`。

---

## 5. API 实测（脚本 `tests/node8_api_verify.py`，`unshare -rn` 内 9/9 通过）

真实启动 `uvicorn src.api.app:app`（`OFFLINE=1`、`API_LOG_PATH` 指向临时文件），HTTP 逐项断言：

| # | 用例 | 预期 | 实际 | 判定 |
|---|---|---|---|---|
| A1 | `GET /api/health` | 200 + 字段 | 200，`status=ok`、`version=0.1.0`、`offline=true`、`index_id`/`index_observed_at` 与 manifest 一致 | 通过 |
| A2 | `GET /api/config` | 200 + 回显 | caps 4000/1200、`tau=0.0`、`model_sha256=14f4033e…`（=实算）、`manifest_sha256`、`records=98`、source 6 字段非空、`llm.enabled=false`、无绝对路径 | 通过 |
| A3 | `POST /api/ask`（Full） | 200 + 契约 | `conf=0.028039`、`threshold=0.0`、`abstained=false`、answer `Q1005`、2 跳路径、citations 角色齐全、`latency_ms=48.157` | 通过 |
| A4 | 同参数二次请求 | 除 latency 外一致 | `answer/path/raw_score/conf/abstained/threshold` 完全相同 | 通过 |
| A5 | `POST /api/ask`（B1） | 未校准 | `calibrated_confidence=null`、`threshold=null`、`abstained=false` | 通过 |
| A6 | 400/422 边界 | 统一错误体 | `missing_question`/`unknown_system_mode`/`unsupported_language`/`missing_seed_qids`=400；`snapshot_missing`=422 | 通过 |
| A7 | 请求日志 | 逐行 JSON 落盘 | 8 行（3 次 ask、5 次 error），含 `request_id`、`latency_ms`、`abstained` | 通过 |
| A8 | 坏配置 503 | 三端点 503 且无 `/` | health/config/ask 均 503，`{"code":"snapshot_not_loaded","message":"离线资源不可用（manifest.json）"}`，响应体无 `/`、无 `nonexistent` | 通过 |
| A9 | 缺 `OFFLINE=1` | 拒绝启动 | uvicorn 退出码 1，stderr 含 `OFFLINE=1` | 通过 |

Ask 响应样例（A3，节选）：

```json
{"request_id":"req-35bb864fbf3c","answer":{"qid":"Q1005","label":"गाम्बिया","label_lang":"hi"},
 "citations":[{"qid":"Q304030","role":"seed"},{"qid":"Q1860","role":"evidence"},{"qid":"Q1005","role":"answer"}],
 "path":[{"s":"Q304030","p":"P364","o":"Q1860"},{"s":"Q1860","p":"P17","o":"Q1005"}],
 "raw_score":2.0,"calibrated_confidence":0.028039,"abstained":false,"threshold":0.0,
 "system_mode":"Full","latency_ms":48.157,"snapshot_version":"1.2.0","low_confidence":true}
```

网络隔离说明：整组用例在 `unshare -rn`（新网络命名空间，仅 `lo`）内执行，服务与前端均只访问 `127.0.0.1`；`src/api`、`src/pipeline` 无 `requests/httpx/aiohttp/urllib.request` 导入（仅数据下载脚本 `src/data/download_mintaka.py` 使用 `urllib`，不在服务链路）。

---

## 6. 前端冒烟（3/3 通过）

`tests/node8_frontend_smoke.py` 真实拉起 uvicorn，再用 Streamlit `AppTest` 运行 `frontend/streamlit_app.py`：

```
test_full_request_reaches_backend_and_renders ... ok
test_low_confidence_or_abstain_on_unsupported_question ... ok
test_mode_switch_to_baseline ... ok
Ran 3 tests in 12.331s
OK
```

关键断言：后台日志中出现与前端 `session_state["result"]["request_id"]` 相同的 `request_id`，且 `event=ask`、`system_mode=Full`、`question` 相同 → 证明是**真实 HTTP 调用**而非本地演示答案；同时校验「后台在线」「冻结 τ」侧边栏、四个指标卡（置信度/是否拒答/延迟/模式）、B1 模式显示「未校准」。

说明：前端为 headless `AppTest` 渲染断言，未生成浏览器截图（无 GUI 依赖）。

---

## 7. 单元测试（66/66 通过）

```
.venv/bin/python -m unittest tests.node8_test tests.node8_api_test tests.node7_test tests.node5_pipeline_test -v
Ran 66 tests in 16.070s
OK
```

| 模块 | 数量 | 覆盖 |
|---|---|---|
| `tests.node8_test` | 20 | 四特征/qa_sim、path_len_norm 去退化、ECE/Brier、τ 选择、校准可复现、无泄漏、配置校验 |
| `tests.node8_api_test` | 15 | health/config/ask 契约、400/422/503、503 脱敏、日志、确定性 |
| `tests.node7_test` | 17 | B1/B2/B3/P1 排序、cap、A* 冻结常数、泄漏 |
| `tests.node5_pipeline_test` | 14 | 子图、评价口径、模板答案 |

---

## 8. 偏差与未关闭项

### 8.1 未关闭项 N1（唯一验收不符）：工作树不干净

- 现象：验收开始时 `git status --porcelain` = `M reviews/node8_review.md`（`git diff --numstat` = `45 0`），即复审记录追加了 45 行，未提交。
- 性质：纯文档变更（评审 §4 复查记录），不改代码、配置、数据、指标；`git diff` 不涉及 `src/`、`configs/`、`data/`、`results/`。
- 影响：`v0.1` tag 仍指向 `7a6f0d0`，冻结产物不变；但「冻结后工作树应干净」这一验收条目当前不成立。
- 建议：由技术负责人在节点 9 前把该文档变更提交（或书面登记「不提交 + 理由」）；本报告与两个验证脚本/结果为验收新增未跟踪文件，同样需要一并处置。
- 复核证据：`git status --porcelain`、`git diff --numstat`、`git show HEAD:results/node8_run_meta.json`（`worktree_dirty=false`，冻结当时确实干净）。

### 8.2 说明级偏差（不作为缺陷）

| 项 | 说明 |
|---|---|
| `node8_request_log.jsonl` 非逐字节 | 含逐条 `latency_ms`；98 条中仅该字段变化，其余完全相同。冻结 `run_meta` 记录了该文件 sha，因此 `run_meta` 本身不承诺逐字节稳定（其 note 已声明） |
| 副本重跑 `run_meta.git_commit` | 副本 HEAD 为 `7a6f0d0` 且工作树含评审改动，故重跑写出 `7a6f0d0` / `worktree_dirty=true`；冻结产物为 `103dd8b` / `false`，属运行环境记录差异，指标文件一致 |
| `operating_point_feasible=false` 的语义 | 覆盖率≥0.6 的约束下确实无有效拒答点；若放宽覆盖率，τ=0.01（覆盖 47.96%、错误率 0.8298）与 τ=0.05（覆盖 14.29%、错误率 0.5）都低于整体错误率 0.9184，但均不满足 S10.4 覆盖约束，故不改变 `false` 结论 |
| 前端无截图 | 以 AppTest 渲染断言 + 后台同 `request_id` 日志为证据 |

---

## 9. 复现命令

```bash
# 0) 副本（工作根只读）
mkdir -p <TMP>/node8_verify
cd <WORK> && tar -cf - --exclude=.venv . | tar -xf - -C <TMP>/node8_verify

# 1) 副本全流程复跑（约 41 s）
cd <TMP>/node8_verify
PYTHON=<WORK>/.venv/bin/python bash scripts/run_node8_dev.sh

# 2) 独立指标复算（33 项，约 40 s）
cd <WORK> && .venv/bin/python tests/node8_verify.py

# 3) API 验收（9 项，仅 loopback 网络命名空间）
cd <WORK>
unshare -rn bash -c 'ip link set lo up && exec .venv/bin/python tests/node8_api_verify.py'

# 4) 单测与前端冒烟
cd <TMP>/node8_verify
<WORK>/.venv/bin/python -m unittest tests.node8_test tests.node8_api_test tests.node7_test tests.node5_pipeline_test -v
<WORK>/.venv/bin/python -m unittest tests.node8_frontend_smoke -v
```

验证脚本与结果：

- `tests/node8_verify.py` → `tests/node8_verify_result.json`（33/33）
- `tests/node8_api_verify.py` → `tests/node8_api_verify_result.json`（9/9）

---

## 10. 放行意见

节点 8 的指标口径（train 772 分层 5 折 OOF、ECE/Brier、dev 选 τ、Full 8/98、拒答曲线）、服务契约（health/ask/config、400/422/503、脱敏、离线）、冻结对象（tag `v0.1`→`7a6f0d0`、`run_meta`→`103dd8b`、92 文件、无敏感数据）与测试（66+3）均与计划书一致，且在本机副本内可逐字节复现。

**建议放行进入节点 9**，前置动作：关闭 §8.1 的文档级未提交变更（提交或书面登记）。按任务边界，本次不进入节点 9。
