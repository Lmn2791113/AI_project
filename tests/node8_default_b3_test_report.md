# 节点 8 级独立验收报告：默认运行链路切至 B3（只验不改）

- 验收对象：`<WORK>`（团队仓库工作树），默认链路变更提交 `9b2cf41`；验收期末 HEAD `0d95f59`（仅文档收口，见 §7）。
- 验收方式：**独立实现**验收脚本（不复用 `tests/node8_default_b3_verify.py`），真实启动 API 与 Streamlit；20 条抽样固定步长覆盖 test 220；503 在 `/tmp` 独立副本内实测，工作根只读。
- **结论：通过。** 4 组验收要求全部满足；自动化检查 **36/36**、单测 **86/86**、前端冒烟 **4/4**。遗留 1 项建议级（`/tmp` 历史绝对路径）与 2 项说明，均不阻断，见 §8。
- 结构化结果：[node8_default_b3_test_report.json](./node8_default_b3_test_report.json)。

---

## 1. 环境与口径

| 项 | 值 |
|---|---|
| 时间 | 2026-12-27（Asia/Shanghai） |
| Python | 3.13.5（`.venv`） |
| 依赖 | fastapi 0.141.1、uvicorn 0.44.0、streamlit 1.57.0、httpx 0.28.1、numpy 2.5.3、scikit-learn 1.9.1、pandas 3.0.5 |
| 启动条件 | API/前端启动环境均 `OFFLINE=1`；所有请求只到 `127.0.0.1` |
| 数据 | test 220 条；`results/predictions_b3_test.jsonl` 220 行、qid 唯一 220 |
| 默认链路 | `configs/node8_full.json → service.default_system = "B3"`：无 A\*、无校准、无拒答 |
| 代码提交 | 默认 B3 落地 `9b2cf41`（`src/api/app.py`、`frontend/streamlit_app.py`、`configs/node8_full.json`） |

---

## 2. 验收结果总表

| 组 | 要求 | 实测 | 判定 |
|---|---|---|---|
| 1 | `OFFLINE=1` 启动 API 与前端；`/api/health`、`/api/ask` 不传 system 默认 B3、`/api/config` 回显 `default_system=B3`/`available_systems`/`astar_enabled=false`/`calibration_enabled=false` | 全部满足（§3.1、§3.2） | **通过** |
| 2 | `system=full`/`p1` 可切且正常；未知 system 400；503 脱敏不含绝对路径 | 全部满足（§3.3、§3.4） | **通过** |
| 3 | 抽查 20 条 B3 答案与 `results/predictions_b3_test.jsonl` 一致；前端默认下拉 B3，真实 HTTP 请求到后台且 `request_id` 对账 | 答案 20/20、路径 20/20；下拉 B3；日志同 `request_id`（§4、§5） | **通过** |
| 4 | 86 单测 + 4 前端冒烟通过；仓库无密钥/绝对路径；节点 9 实验产物未被改动 | 86/86、4/4；无密钥、无个人/工作根绝对路径（`/tmp` 历史路径见 §8 O1）；节点 9 18/18 产物哈希一致 | **通过（含非阻断遗留）** |

自动化明细：API/前端断言 **36/36**（A/B/C/D/E/F 六组）；单测 `Ran 86 tests … OK`（14.843 s）；前端冒烟 `Ran 4 tests … OK`（10.351 s）。

---

## 3. 服务验收（真实进程）

### 3.1 `/api/health`（200）

```json
{"status":"ok","version":"0.1.0","offline":true,"default_system":"B3",
 "snapshot":{"loaded":true,"manifest_version":"1.2.0",
 "index_id":"wikidata-dump-2026-11-23-git024e571",
 "index_observed_at":"2026-12-27T13:17:41.607+08:00"}}
```

### 3.2 `/api/config` 回显与 `/api/ask` 缺省

| 字段 | 实测 |
|---|---|
| `default_system` | **B3** |
| `available_systems` / `modes` | `[B1, B2, B3, P1, Full]` |
| `astar_enabled` | **false** |
| `calibration_enabled` | **false** |
| `switches.astar` | `default=false`，`enable_with=[P1, Full]` |
| `switches.calibration` | `default=false`，`enable_with=[Full]` |
| `caps` | `max_edges=4000`、`max_candidates=1200` |
| 响应体绝对路径 | 无工作根、无 `/home/` |

不传 `system` / `system_mode` 的 `/api/ask`（问题取 test 首条）：

```json
{"request_id":"req-e47db627048f","system_mode":"B3",
 "answer":{"qid":"Q432473","label":"मेलानिया ट्रम्प","label_lang":"hi"},
 "calibrated_confidence":null,"threshold":null,"abstained":false,
 "raw_score":2.0,"snapshot_version":"1.2.0"}
```

即：缺省请求走 B3，置信度/阈值为 `null`（未校准），与 `predictions_b3_test.jsonl` 的 `pred_qid=Q432473` 一致。

### 3.3 可选系统切换与未知 system

| 用例 | 请求 | 实测 |
|---|---|---|
| Full | `{"system":"full"}` | 200，`system_mode=Full`，`calibrated_confidence=0.165049`，`threshold=0.0` |
| P1 | `{"system_mode":"P1"}` | 200，`system_mode=P1`，`calibrated_confidence=null`，`threshold=null` |
| 未知 | `{"system":"B9"}` | **400** `{"error":{"code":"unknown_system_mode","message":"system 仅支持 ['B1','B2','B3','P1','Full']（默认 B3）","request_id":"req-…"}}` |

说明：A\* 与校准未被删除，`Full` 仍在 A\* 路径上叠加校准与 τ 拒答；`P1` 仅启用 A\*。

### 3.4 503 脱敏（坏配置独立副本）

在 `/tmp` 下复制 `src/`、`configs/`，把 `paths.manifest` 改为 `/nonexistent/dir/manifest.json` 后启动（避免向工作根写启动日志）：

| 端点 | 状态 | 响应体 |
|---|---|---|
| `GET /api/health` | 503 | `{"error":{"code":"snapshot_not_loaded","message":"离线资源不可用（manifest.json）","request_id":"req-bcb62edad73d"}}` |
| `GET /api/config` | 503 | 同上结构 |
| `POST /api/ask` | 503 | 同上结构 |

三端点响应体均**不含** `/`、`\`、`nonexistent` 与工作根；绝对路径只落副本内 `results/api_startup_error.log`。

---

## 4. 20 条 B3 抽样对账

抽样方式：test 220 条按 qid 排序后固定步长 `len//20` 取 20 条（可复现），全部**不传 system**，走缺省链路。

| # | qid | API answer | predictions_b3_test pred_qid | 答案 | 路径 |
|---|---|---|---|---|---|
| 1 | 00823c3a | Q432473 | Q432473 | 一致 | 一致 |
| 2 | 0f78281a | Q1860 | Q1860 | 一致 | 一致 |
| 3 | 1e37b049 | Q1775415 | Q1775415 | 一致 | 一致 |
| 4 | 286d66d0 | Q123527578 | Q123527578 | 一致 | 一致 |
| 5 | 376635f2 | Q148 | Q148 | 一致 | 一致 |
| 6 | 462136e5 | Q105970894 | Q105970894 | 一致 | 一致 |
| 7 | 4ded8418 | Q235539 | Q235539 | 一致 | 一致 |
| 8 | 5bd63af8 | Q602358 | Q602358 | 一致 | 一致 |
| 9 | 6b28a5cc | Q1235697 | Q1235697 | 一致 | 一致 |
| 10 | 7b5fc631 | Q30 | Q30 | 一致 | 一致 |
| 11 | 839ae432 | Q1545217 | Q1545217 | 一致 | 一致 |
| 12 | 906b8b7f | Q30 | Q30 | 一致 | 一致 |
| 13 | 9e2e84fb | Q145 | Q145 | 一致 | 一致 |
| 14 | a82c3239 | Q1033 | Q1033 | 一致 | 一致 |
| 15 | b35b218e | Q1065571 | Q1065571 | 一致 | 一致 |
| 16 | bcae6ee8 | Q237251 | Q237251 | 一致 | 一致 |
| 17 | c3e5e7b8 | Q30 | Q30 | 一致 | 一致 |
| 18 | d2121d0c | Q1121436 | Q1121436 | 一致 | 一致 |
| 19 | db07d841 | Q1860 | Q1860 | 一致 | 一致 |
| 20 | f46f9461 | Q1860 | Q1860 | 一致 | 一致 |

- 答案一致 **20/20**；证据路径逐边一致 **20/20**；20 条均 `system_mode=B3` 且 `calibrated_confidence/threshold=null`。
- 预期值来源：`results/predictions_b3_test.jsonl`（sha256 `1fd60664…ebfa7`，220 行，未被本次验收修改）。

---

## 5. 前端验收（真实 Streamlit + AppTest）

1. **真实前端进程**：`OFFLINE=1 API_BASE_URL=http://127.0.0.1:<api>` 启动 `streamlit run frontend/streamlit_app.py`，`GET /` 返回 **200**（5,381 B）。
2. **默认下拉**：`AppTest` 渲染首屏，`selectbox[0].value == "B3"`；侧栏文本含「默认系统：B3」「A* 路径：关；校准：关」。
3. **真实 HTTP 对账**：首屏 `GET /api/health`、`GET /api/config` 均成功（页面出现「后台在线」）；点击「提问」后前端 `session_state.result.request_id = req-a3df4f7b2379`，后台日志存在唯一同 `request_id` 记录：

```json
{"request_id":"req-a3df4f7b2379","event":"ask","system_mode":"B3",
 "question":"35वे US राष्ट्रपति की पत्नी कौन थी?","answer_qid":"Q432473",
 "calibrated_confidence":null,"threshold":null,"abstained":false,"latency_ms":6.952}
```

即请求确实到达后台（非本地演示答案），且缺省模式为 B3、置信度显示「未校准」。

---

## 6. 测试、仓库卫生与节点 9 完整性

### 6.1 单测与冒烟

```text
.venv/bin/python -m unittest tests.node8_test tests.node8_api_test tests.node7_test tests.node5_pipeline_test tests.node9_test -v
Ran 86 tests in 14.843s
OK

.venv/bin/python -m unittest tests.node8_frontend_smoke -v
Ran 4 tests in 10.351s
OK
```

覆盖：节点 8 特征/校准/API 契约（含默认 B3 与 `system` 别名）、节点 7 排序与 A\*、节点 5 流水线、节点 9 统计/守卫、前端默认下拉与真实 HTTP。

### 6.2 仓库卫生

| 检查 | 结果 |
|---|---|
| 受跟踪文件 | 127 |
| 密钥类文件（`.env`/`*.key`/`*.pem`/secret/credential） | **0** |
| 私钥/API Key 内容模式 | **命中 0** |
| `/home/trae`、`/Users`、`C:\Users` 等个人绝对路径 | **0** |
| 仓库工作根 `<WORK>` 出现在正文 | **0** |
| `/tmp/...` 绝对路径 | **21 个受跟踪文件存在**（历史验收记录/构建脚本临时目录），见 §8 O1 |

### 6.3 节点 9 实验产物未被改动

| 检查 | 结果 |
|---|---|
| `results/node9_run_meta.json → outputs` 的 18 个产物 sha256/bytes | **18/18 与磁盘一致** |
| 13 个关键文件（`node9_*.json/md/ledger`、8 个 `predictions_*_test.jsonl`）验收前后 sha256 | **13/13 一致** |
| `git status --porcelain -- results/` | **空**（无跟踪产物变更） |
| `results/predictions_b3_test.jsonl` | 220 行、sha256 `1fd60664c6e997b1aa45d42e79168324dfc66a7eef38a26e722f686f018ebfa7` |
| `git diff --stat HEAD -- results/` | 空 |

结论：节点 9 的指标、bootstrap、效率、predictions 与台账均未被本次默认链路验收触碰。

---

## 7. 验收期间的外部变更（说明）

- 验收开始时 HEAD 为 `9b2cf41`；验收期间技术负责人提交 `0d95f59`（`README.md`、`docs/system.md`、`docs/decisions.md`、`docs/gates.md`、`docs/human_eval/*`），**仅文档**，`git diff 9b2cf41..HEAD -- results/ src/ configs/` 为空。
- 该提交把 README/system.md 的「T-B3-1 待办、默认仍为 Full」旧表述改为「已落地 `9b2cf41`、默认 B3」，与本报告实测一致。
- 工作树仍有其他成员的文档改动（`docs/human_eval/compute_agreement.py`、`manual.md`），不影响代码、配置与节点 9 产物；本报告不处置、不修改这些文件。

---

## 8. 未关闭项（均非阻断）

| 编号 | 级别 | 内容 | 影响 | 建议 |
|---|---|---|---|---|
| **O1** | 建议 | 21 个受跟踪文件仍含 `/tmp/...` 绝对路径（`docs/`、`reviews/`、`tests/` 历史验收记录，`reports/font_manifest.json`，`scripts/build_devanagari_sample.py` 与 `scripts/run_node9_test.sh` 注释） | 无敏感信息、非个人路径、非工作根；严格口径下「无绝对路径」未 100% 满足 | 统一替换为 `<WORK>`/`<TMP>` 占位或 `tempfile`，由技术负责人收口 |
| **O2** | 说明 | 工作树不干净：`M docs/human_eval/compute_agreement.py`、`M docs/human_eval/manual.md`（其他成员进行中的文档工作） | 仅文档/人评材料，与默认 B3 链路无关 | 由文档负责人提交或登记 |
| **O3** | 说明 | 运行 `tests.node8_api_test` 时，坏配置用例会向 `results/api_startup_error.log` 追加一行（`.gitignore` 已排除） | 无跟踪产物变化；本次 503 独立验收在 `/tmp` 副本执行，未写工作根 | 无需处理；如需完全只读可在副本内跑单测 |

---

## 9. 复现命令

```bash
cd <WORK>

# 1) 单测与前端冒烟
.venv/bin/python -m unittest tests.node8_test tests.node8_api_test tests.node7_test \
  tests.node5_pipeline_test tests.node9_test -v
.venv/bin/python -m unittest tests.node8_frontend_smoke -v

# 2) 启动 API（OFFLINE=1）与前端
bash scripts/run_node8_api.sh          # 127.0.0.1:8000
bash scripts/run_streamlit.sh          # 127.0.0.1:8501

# 3) 缺省 B3 / config 回显
curl -s http://127.0.0.1:8000/api/health
curl -s http://127.0.0.1:8000/api/config | python3 -m json.tool | head -20
curl -s -X POST http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"35वे US राष्ट्रपति की पत्नी कौन थी?","language":"hi"}'

# 4) 切换到 Full / P1、未知 system
curl -s -X POST http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"35वे US राष्ट्रपति की पत्नी कौन थी?","system":"full","language":"hi"}'
curl -s -X POST http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"35वे US राष्ट्रपति की पत्नी कौन थी?","system":"B9","language":"hi"}'
```

本次独立验收脚本为 `/tmp/accept_node8_b3.py`（临时目录，未入库，避免改动被测仓库）；机器结果已固化到 `tests/node8_default_b3_test_report.json`。20 条抽样、`request_id` 对账、503 响应体等逐条明细可在该 JSON 中复核。

---

## 10. 放行意见

默认链路切 B3 的功能与运行时行为符合 `docs/decisions.md` DEC-02、`docs/gates.md` UD-2026-12-27-02 与 `docs/plan_spec.md` S10.1/S10.5：

- 缺省即 B3（无 A\*、无校准、无拒答），`/api/config` 与 `/api/health` 回显正确；
- `Full`/`P1` 仍可切换，未知 system 统一 400；
- 503 三端点脱敏，无绝对路径；
- 20/20 抽样与节点 9 B3 预测逐条一致，证据路径亦一致；
- 前端默认下拉 B3，请求真实到达后台且 `request_id` 可对账；
- 86 单测 + 4 前端冒烟全绿，节点 9 的 18 个产物哈希未变。

**建议通过**；O1 为建议级文档清理项，O2/O3 为说明项，均不阻断默认 B3 链路的验收结论。
