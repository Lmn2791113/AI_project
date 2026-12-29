# 从零复现记录（Mintaka 印地语多跳 KGQA v0.1）— 第 2 轮

- **复现日期**：2026-12-29（Asia/Shanghai）
- **仓库地址**：https://github.com/Lmn2791113/AI_project.git
- **分支 / commit**：`main` / **`e2d4081`**（完整 `e2d4081832d09c87cd3ca3efd39b313a326ca1eb`）
- **commit 时间 / 标题**：2026-12-29 15:37:06 +0800 — `feat(repro): 发布 dev/test/labels 快照与官方对账所需 raw 文件，按干净克隆实测修正 README`
- **复现目录**：`<CLONE>`（上一轮的 clone 已整体删除后重新克隆，未复用任何本地文件、缓存或凭据）
- **凭据**：全程匿名 `https://` 克隆，未使用 token / SSH key / 本地配置
- **纪律**：只读远端；未 commit、未 push、未修改远端。运行产生的唯一被跟踪文件改动是冒烟脚本本身会重写的 `results/run_meta.json`（见 §7.2），未提交
- **原则**：结论只依据实际运行输出；不通过的地方照实写

---

## 0. 结论

本轮 README 声明的"干净克隆默认可跑"**在被要求的三项测试上全部成立**：

| 被要求的项目 | README 期望 | 本轮实测 | 结论 |
|---|---|---|---|
| ① 安装依赖 | `pip install -r requirements.txt` 成功 | 成功，44 个包，287.6 s，7 个直接依赖版本全部精确命中 | ✅ 通过 |
| ② FastAPI `/api/health` `/api/config` `/api/ask` | 三者正常回包 | 均 **HTTP 200**，config 回显与 README §4 逐项一致，ask 返回答案 + 2 跳证据路径 | ✅ 通过 |
| ② Streamlit 前端提问 | 显示答案/置信度/证据路径 | 答案 `संयुक्त राज्य（Q30）`、置信度「未校准」、2 跳证据路径、3 条引用节点全部正确渲染 | ✅ 通过 |
| ③ **86 项单测** | 全绿 | **86 / 86 通过**（`Ran 86 tests ... OK`，17.07 s） | ✅ 通过 |
| ④ **20 条 dev 冒烟（含官方 kg 对账）** | 产出 Hits@1 且对账一致 | **退出码 0**，官方 kg Hits@1/EM/F1 均 0.300（n=20），官方 vs 自实现对账 `pass`，确定性 `pass`，金标隔离 `pass` | ✅ 通过 |
| ⑤ **前端冒烟 4 项** | 4 项通过 | **4 / 4 通过**（`Ran 4 tests ... OK`，12.18 s） | ✅ 通过 |

补充运行（README §8 ③ 别名单跑）：API 契约 19 项 **19/19 通过**（4.04 s）；`node8_default_b3_verify.py` 按 README 新说明"不可直接运行"仍然失败（缺 `results/predictions_b3_test.jsonl`），与 README 描述一致，不计入本次要求项。

**与上一轮（commit `aa2f0bde`）的差异**：上一轮 86 项单测为 69 通过 / 11 失败 / 6 错误，冒烟与前端冒烟完全跑不起来（均因 `data/snapshot/dev.jsonl`、`labels.jsonl`、`data/raw/mintaka/*` 未入库）。本轮这些文件随仓库发布，**上述 4 处阻塞全部消失**，无新增失败。

---

## 1. 环境

| 项 | 值 |
|---|---|
| OS | Debian GNU/Linux 13 (trixie)，内核 `Linux-6.18.5-x86_64-with-glibc2.41` |
| 系统 Python / venv Python | 3.13.5 / 3.13.5（`[GCC 14.2.0]`，与 README §3 声明一致） |
| pip | 25.1.1 |
| 包索引 | `https://mirrors.volces.com/pypi/simple/`（环境预置镜像，非仓库提供） |
| 实装关键依赖 | fastapi 0.141.1 / uvicorn 0.44.0 / streamlit 1.57.0 / httpx 0.28.1 / scikit-learn 1.9.1 / numpy 2.5.3 / pandas 3.0.5 —— 与 `requirements.txt` 完全一致 |
| 时区 | Asia/Shanghai |

---

## 2. 命令与结果总表

| # | 命令（仓库根目录） | 退出码 | 耗时 | 结果 |
|---|---|---|---|---|
| 1 | `git clone https://github.com/Lmn2791113/AI_project.git <dir>` | 0 | **9.81 s** | 190 个被跟踪文件 / 55 MB（含快照与 raw） |
| 2 | `sha256sum data/snapshot/{dev,test,labels}.jsonl` | 0 | — | 三者与 `manifest.json` 记录**逐字节一致** |
| 3 | `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` | 0 | **287.6 s** | 44 个包安装成功 |
| 4 | `bash scripts/run_node8_api.sh`（后台） | 运行中 | — | uvicorn 启动，快照加载成功 |
| 5 | `curl /api/health` | 0 | 0.144 s | **200** `{"status":"ok","version":"0.1.0","offline":true,"default_system":"B3",...}` |
| 6 | `curl /api/config` | 0 | 0.002 s | **200**，`default_system=B3`、`available_systems=["B1","B2","B3","P1","Full"]`、`astar_enabled=false`、`calibration_enabled=false` |
| 7 | `curl -X POST /api/ask`（B3，Q304030） | 0 | 0.025 s | **200**，答案 `Q30`，2 跳路径，`raw_score=2.0`，`calibrated_confidence=null` |
| 8 | `bash scripts/run_streamlit.sh`（后台）+ 浏览器提问 | — | — | 页面正常，"后台在线（0.1.0，offline=True）"，问答渲染完整 |
| 9 | `OFFLINE=1 .venv/bin/python -m unittest discover -s tests -p "*_test.py"` | **0** | 17.07 s（墙钟 18.42 s） | **86 项全通过** |
| 10 | `bash scripts/run_node5_smoke.sh`（20 条冒烟） | **0** | 7.92 s（墙钟 9.19 s） | 官方 kg Hits@1=0.3 / EM=0.3 / F1=0.3（n=20），对账 pass |
| 11 | `OFFLINE=1 .venv/bin/python -m unittest tests.node8_frontend_smoke` | **0** | 12.18 s（墙钟 12.97 s） | **4 项全通过** |
| 12 | `OFFLINE=1 .venv/bin/python -m unittest tests.node8_api_test` | **0** | 4.04 s | 19 项全通过 |
| 13 | `OFFLINE=1 .venv/bin/python tests/node8_default_b3_verify.py` | **1** | 0.7 s | 缺 `results/predictions_b3_test.jsonl`（README 已注明不可直接运行） |

---

## 3. 数据前置核查（本轮已随仓库发布）

| 文件 | 大小 / 行数 | sha256 | 与 `manifest.json` |
|---|---|---|---|
| `data/snapshot/dev.jsonl` | 5,297,421 B / 98 行 | `b977c3dc…22aae2d5` | ✅ 一致 |
| `data/snapshot/test.jsonl` | 11,883,493 B / 220 行 | `b1c18802…2224e6c1` | ✅ 一致 |
| `data/snapshot/labels.jsonl` | 14,100,838 B / 60,000 行 | `f2de3adf…2c22054` | ✅ 一致（manifest `labels.records=60000`、`bytes=14100838`） |
| `data/snapshot/manifest.json` | 9,125 B | — | `manifest_version=1.2.0` |
| `data/raw/mintaka/evaluate.py` | 8,009 B | `383e470e…6b9e6d094369b` | ✅ 与 `data_version.raw_files` 一致 |
| `data/raw/mintaka/mintaka_dev.json` | 4,864,482 B | `2970c155…c4eacf00488148` | ✅ 一致 |
| `data/processed/*.jsonl` | 772 / 98 / 220 行 | — | 已入库 |
| `data/smoke/dev_smoke20.jsonl` | 20 行 | — | 已入库 |
| `data/snapshot/train.jsonl` | — | — | 未入库（README §3/§7 已声明，仅训练与完整重建需要） |

结论：本轮被测链路（API / 前端 / 20 条冒烟 / 86 项单测）**不需要** `train.jsonl`，`dev+test+labels` 已足够，实测印证。

---

## 4. 逐项详细记录

### 4.1 克隆（干净目录，无缓存无凭据）

```
$ rm -rf <CLONE_ROOT> && mkdir -p <CLONE_ROOT>
$ git clone https://github.com/Lmn2791113/AI_project.git <CLONE>
正在更新文件: 100% (190/190), 完成.
$ git log -1 --format='%H %ci %s'
e2d4081832d09c87cd3ca3efd39b313a326ca1eb 2026-12-29 15:37:06 +0800
feat(repro): 发布 dev/test/labels 快照与官方对账所需 raw 文件，按干净克隆实测修正 README
$ git rev-parse --abbrev-ref HEAD → main
$ git ls-files | wc -l → 190
```

耗时 9.81 s，55 MB（含 dev/test 快照 16 MB、labels 14 MB、processed 与 paper 等）。

### 4.2 依赖安装

```
$ python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
Successfully installed ... fastapi-0.141.1 ... numpy-2.5.3 pandas-3.0.5
scikit-learn-1.9.1 streamlit-1.57.0 uvicorn-0.44.0 ...
```

退出码 0，耗时 **287.6 s**。7 个直接依赖版本（fastapi/uvicorn/streamlit/httpx/scikit-learn/numpy/pandas）与 `requirements.txt` 逐一精确匹配，无降级、无依赖冲突告警。

### 4.3 FastAPI 自检（README §4）

```
$ bash scripts/run_node8_api.sh
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000

$ curl http://127.0.0.1:8000/api/health          # HTTP 200，0.144 s
{"status":"ok","version":"0.1.0","offline":true,"default_system":"B3",
 "snapshot":{"loaded":true,"manifest_version":"1.2.0",
             "index_id":"wikidata-dump-2026-11-23-git024e571",
             "index_observed_at":"2026-12-27T13:17:41.607+08:00"}}
```

`/api/config`（HTTP 200，0.002 s）逐项核对 README §4 的声明：

| README 声明 | 实际回显 | 一致 |
|---|---|---|
| `default_system=B3` | `B3` | ✅ |
| `available_systems=["B1","B2","B3","P1","Full"]` | `["B1","B2","B3","P1","Full"]` | ✅ |
| `astar_enabled=false` | `false` | ✅ |
| `calibration_enabled=false` | `false` | ✅ |
| 含 `switches` | `{"astar":{"default":false,"enable_with":["P1","Full"]},"calibration":{"default":false,"enable_with":["Full"]}}` | ✅ |

另外回显 `snapshot.records=318`（= dev 98 + test 220，与 `snapshot_splits=["dev","test"]` 吻合）、`caps={max_edges:4000,max_candidates:1200}`、`calibration.tau=0.0`、`index_id=wikidata-dump-2026-11-23-git024e571`，均与 README §3/§9/§10 一致。

### 4.4 `/api/ask`（README §6 原样命令）

```
$ curl -X POST http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"Eat Pray Love में मुख्‍य किरदार निभाने वाली अभिनेत्री कहां कॉलेज गई थी?","language":"hi","seed_qids":["Q304030"]}'
HTTP 200（0.025 s）
{
  "request_id": "req-719b3cc90594",
  "answer": {"qid":"Q30","label":"संयुक्त राज्य","label_lang":"hi"},
  "citations": [
    {"qid":"Q304030","label":"Eat Pray Love","label_lang":"en","role":"seed"},
    {"qid":"Q186941","label":"कोलम्बिया पिक्चर्स","label_lang":"hi","role":"evidence"},
    {"qid":"Q30","label":"संयुक्त राज्य","label_lang":"hi","role":"answer"}
  ],
  "path": [
    {"s":"Q304030","p":"P272","o":"Q186941"},
    {"s":"Q186941","p":"P17","o":"Q30"}
  ],
  "raw_score": 2.0,
  "calibrated_confidence": null,
  "abstained": false,
  "threshold": null,
  "system_mode": "B3",
  "latency_ms": 10.954,
  "snapshot_version": "1.2.0",
  "low_confidence": false
}
```

与 README §5 的 B3 定义吻合：默认不传 system → `system_mode=B3`；`calibrated_confidence=null`（未校准）；`abstained=false`；`threshold=null`；证据路径为 2 跳（`Q304030 -P272-> Q186941 -P17-> Q30`）。

**可复现性抽查**：同一请求连发两次，`answer` / `path` / `raw_score` 完全一致，只有 `latency_ms` 不同（87.346 ms 与 7.963 ms），符合 README §6 "`latency_ms` 除外"的说法。

### 4.5 Streamlit 前端提问（README §6 前端步骤）

```
$ bash scripts/run_streamlit.sh
Uvicorn server started on 127.0.0.1:8501
```

浏览器实际操作与页面实际显示：

1. 侧栏「服务状态」：`后台在线（0.1.0，offline=True）`；快照 `1.2.0`；索引 `wikidata-dump-2026-11-23-git024e571`；索引观测时间 `2026-12-27T13:17:41.607+08:00`。
2. 侧栏「运行配置」：`默认系统：B3`、`A* 路径：关；校准：关`、`冻结 τ：0.0`、`校准：none（772 条 train）`、`cap：4000 边 / 1200 候选`。
3. 「问题（印地语）」粘贴 README 示例问题，「种子 QID」填 `Q304030`，侧栏「系统模式」保持 B3，点「提问」。
4. 结果区块实际显示：

```
回答：संयुक्त राज्य（Q30，标签语言 hi）        ← 绿色成功条

指标卡：置信度=未校准 | 是否拒答=否 | 延迟=9.482 ms | 模式=B3

证据路径：
  跳 1   Q304030   P272   Q186941
  跳 2   Q186941   P17    Q30

引用节点：
  Q304030  Eat Pray Love        en  seed
  Q186941  कोलम्बिया पिक्चर्स    hi  evidence
  Q30      संयुक्त राज्य         hi  answer
```

答案、置信度（未校准）、证据路径、引用节点均与 curl 结果一致；页面无任何错误提示。

> 偏差说明（如实记录）：浏览器自动化输入的印地语原文在个别字形上与 README 示例有细微差别（如 `अभिनेत्री`→`अभिनेती`、`कॉलेज`→`कॉलेज`，均为输入法层面的字符差异）。由于请求同时给了 `seed_qids=["Q304030"]`，后台按种子 QID 定位快照记录（`src/api/app.py` `Service._resolve`），答案与路径不依赖问题文本，故不影响结论；但这意味着**本次前端演示验证的是"种子 QID 定位 + 排序 + 渲染"链路，而不是"按问题文本匹配"链路**。

### 4.6 86 项单测（README §8 ②）

```
$ OFFLINE=1 .venv/bin/python -m unittest discover -s tests -p "*_test.py"
.......................................................
----------------------------------------------------------------------
Ran 86 tests in 17.070s

OK
```

退出码 **0**，无 FAIL、无 ERROR。按模块统计：

| 模块 | 用例数 | 结果 |
|---|---|---|
| `tests/node5_pipeline_test.py` | 14 | 全通过 |
| `tests/node7_test.py` | 17 | 全通过 |
| `tests/node8_test.py` | 20 | 全通过 |
| `tests/node9_test.py` | 16 | 全通过 |
| `tests/node8_api_test.py` | 19 | 全通过 |
| **合计** | **86** | **86 通过 / 0 失败** |

（`*_test.py` 通配不包含 `tests/node8_frontend_smoke.py`，后者按 README §8 ③ 单跑，见 §4.8。）

### 4.7 20 条 dev 冒烟 + 官方 kg 对账（README §8 ①）

```
$ bash scripts/run_node5_smoke.sh
run_id: n5-20261229-cuepath-v0-6ef49f033a15
官方 kg: Hits@1=0.3 EM=0.3 F1=0.3（n=20）
自实现 Hits@1: 6/20 = 30.00%（候选覆盖 9/20，线索覆盖 16/20）
失败分布: 无子图 0，候选上限丢弃 0，答案池排除（无 2 跳路径） 0，快照截断 7，超出 2 跳或非 truthy 4，
         在节点集但不在路径 0，排序错 3，其他 0
候选预算: max_edges=4000（影响 1 条），max_candidates=1200（影响 8 条）
耗时: 7920 ms；确定性 pass；金标隔离 pass；官方对账 pass
产物: results/first_metrics.json、results/failure_cases.md、
      results/predictions_cuepath-v0_dev.jsonl、results/run_meta.json
```

退出码 **0**，墙钟 9.19 s（脚本内部计时 7920 ms）。关键校验（取自 `results/run_meta.json`）：

| 检查 | 结果 |
|---|---|
| `determinism`（同进程重建全部预测并比较摘要） | **pass** |
| `answer_leak`（删去 `answer_qids`/`answer_labels` 后预测摘要必须一致） | **pass** |
| `official_metrics`（官方 `evaluate.py` 可用） | **pass** |
| `official_vs_self`（官方 kg 口径与自实现逐条对账一致） | **pass**，`mismatches=[]` |
| `official_internal_consistency` | **pass** |
| `errors`（逐条异常） | 0 |

`results/first_metrics.json` 中记录：`metric.mode=kg`、`official={hits@1:0.3, em:0.3, f1:0.3, n:20}`、官方 stdout 为 `Exact Match: 0.3000 / F1: 0.3000 / Hits@1: 0.3000`、`self_implemented=6/20=0.3`、`candidate_coverage=0.45`、`cue_coverage=0.8`（有线索组命中率 0.375、无线索组 0.0）。

**值得记录的强证据**：冒烟脚本会重写 `results/{first_metrics.json,failure_cases.md,run_meta.json,predictions_cuepath-v0_dev.jsonl}`。运行后 `git status` 只显示 ` M results/run_meta.json` —— 即 `first_metrics.json` 与 `failure_cases.md` **与仓库中已提交的版本逐字节相同**（`git diff --quiet results/first_metrics.json` 退出 0），说明 20 条口径的指标产物在干净克隆上可完整复现。

### 4.8 前端冒烟 4 项（README §8 ③）

```
$ OFFLINE=1 .venv/bin/python -m unittest tests.node8_frontend_smoke -v
test_default_mode_is_b3 ... ok
test_full_request_reaches_backend_and_renders ... ok
test_low_confidence_or_abstain_on_unsupported_question ... ok
test_mode_switch_to_baseline ... ok
----------------------------------------------------------------------
Ran 4 tests in 12.179s

OK
```

退出码 **0**，墙钟 12.97 s。4 项全部通过（含"请求确实到达后台"的校验）。运行中出现 4 条 `missing ScriptRunContext!` 的 Streamlit 告警，属 AppTest 裸跑模式的已知提示，不影响结果（测试仍为 `OK`）。

### 4.9 别名单跑：API 契约 19 项（README §8 ③）

```
$ OFFLINE=1 .venv/bin/python -m unittest tests.node8_api_test
Ran 19 tests in 4.040s
OK
```

19/19 通过。上一轮同样命令为 2 通过 / 11 失败 / 6 错误。

### 4.10 别名单跑：默认 B3 与节点 9 一致性抽查（README §8 ③）

```
$ OFFLINE=1 .venv/bin/python tests/node8_default_b3_verify.py
File "<CLONE>/tests/node8_default_b3_verify.py", line 34, in load_jsonl
FileNotFoundError: [Errno 2] No such file or directory:
  '<CLONE>/results/predictions_b3_test.jsonl'
```

退出码 **1**。**本轮 README 已如实改写为"不可直接运行：额外依赖 results/predictions_b3_test.jsonl（节点 9 产物，默认不在仓库），需先 bash scripts/run_node9_test.sh 再执行"**，因此这一失败属于**文档已声明的预期行为**，不算偏差。本次未执行 `run_node9_test.sh`（README §8 规定 test 220 只评价一次，且会写 `results/node9_*`），故该抽查在本轮为 **未验证**状态。

---

## 5. 与 README 的偏差与限制（如实列示）

### 5.1 已消除的偏差（相对上一轮）

README 本轮明确写了"随仓库发布 / 不随仓库发布"的清单，实测与文档**一致**：

- `data/snapshot/{dev,test}.jsonl`、`labels.jsonl`、`data/snapshot/manifest.json`：在库，sha256 与 manifest 记录一致；
- `data/raw/mintaka/{evaluate.py,mintaka_dev.json}`：在库，sha256 与 `manifest.data_version.raw_files` 一致；
- `data/snapshot/train.jsonl`：确实不在库，且被测链路不需要它（实测 86 项单测、20 条冒烟、API、前端均通过）。

### 5.2 仍存在的小偏差 / 限制

1. **冒烟会改工作树**：README §8 的提示属实。本次运行后 `results/run_meta.json` 被重写（时间戳、`duration_ms`、`git_commit`、`worktree_dirty`、predictions 的 sha256/bytes 变了）。`git status` 因此出现 1 个 ` M`，未提交。若要求"运行后工作树零改动"，需要先把该文件备份或改输出目录。
2. **仓库内 `run_meta.json` 的 `git_commit` 不是 `e2d4081`**：已提交版本记录的是 `0d95f59e…` 且 `worktree_dirty=true`（作者生成该产物时的状态）；本轮重跑后为 `e2d4081…` 且 `worktree_dirty=false`。这是产物生成时点不同造成的元数据差异，不影响 `first_metrics.json` 的指标结论。
3. **`node8_default_b3_verify.py` 不可直接运行**：README 已声明，本次实测确认（§4.10）；未跑 node9，故该项未验证。
4. **前端提问的输入文本**：浏览器自动化输入与 README 示例在个别字形上有差异（§4.5 偏差说明）；因走 `seed_qids` 定位，结论不受影响，但未验证"仅凭问题文本、不给 seed"的分支（该分支依赖 `Service._resolve` 的问题文本精确匹配，需问题与 dev 集原文逐字一致）。
5. **`train.jsonl` 缺失**：`bash scripts/run_node7_dev.sh` / `run_node8_dev.sh` / `run_node9_test.sh` 这类"复现完整实验"的命令未在本次范围内，也未执行；若执行需先联网抓 `train.jsonl`（README §7 已说明）。
6. **安装走的是环境预置 PyPI 镜像**（`mirrors.volces.com`），非官方 pypi.org；版本解析结果与 `requirements.txt` 的 7 个精确 pin 一致，但下载源属于环境差异。
7. **未验证的 README 声明**（超出本次要求，故不判定）：P1/Full/Abl 各系统切换后的输出、拒答行为、§9/§10 中 test 220 的指标数字（B3 7.27%、P1 5.45%、95% CI、拒答率 0%、截断 467/1090 等）。这些依赖 `results/node9_*` 与 test 一次性评价，本次未触碰。

---

## 6. 本轮结论

- **三项被要求的测试全部真实通过**：86 项单测 86/86；20 条 dev 冒烟退出码 0 且官方 kg 对账一致（Hits@1=EM=F1=0.300，n=20）；前端冒烟 4/4。
- **服务链路全部打通**：`/api/health`、`/api/config`、`/api/ask` 均 200，`/api/config` 与 README §4 的字段声明逐项一致；Streamlit 前端在浏览器中真实渲染出答案、未校准置信度、2 跳证据路径与引用节点。
- **复现强度**：20 条冒烟的 `first_metrics.json`、`failure_cases.md` 与仓库已提交版本**逐字节相同**，说明指标产物可确定性重建。
- **残留问题**：仅 `results/run_meta.json` 因运行被重写（时间戳/commit/耗时的天然差异）；`node8_default_b3_verify.py` 依 README 说明不可直接运行，本轮未验证。
- 全程未 commit / 未 push / 未改远端；服务在记录完成后已停止，端口 8000/8501 已释放。

---

## 附录 A：完整命令序列（可照抄）

```bash
# 0) 干净目录 + 克隆
rm -rf <CLONE_ROOT> && mkdir -p <CLONE_ROOT>
git clone https://github.com/Lmn2791113/AI_project.git <CLONE>
cd <CLONE>
git log -1 --format='%H %ci %s'        # e2d4081832d09c87cd3ca3efd39b313a326ca1eb

# 1) 数据完整性
sha256sum data/snapshot/dev.jsonl data/snapshot/test.jsonl data/snapshot/labels.jsonl \
          data/raw/mintaka/evaluate.py data/raw/mintaka/mintaka_dev.json

# 2) 依赖
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3) 服务
bash scripts/run_node8_api.sh          # 终端 1
bash scripts/run_streamlit.sh          # 终端 2
curl -s http://127.0.0.1:8000/api/health
curl -s http://127.0.0.1:8000/api/config
curl -s -X POST http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"Eat Pray Love में मुख्‍य किरदार निभाने वाली अभिनेत्री कहां कॉलेज गई थी?","language":"hi","seed_qids":["Q304030"]}'
# 浏览器 http://127.0.0.1:8501 → 填问题 + Q304030 → 点「提问」

# 4) 三项测试
OFFLINE=1 .venv/bin/python -m unittest discover -s tests -p "*_test.py"   # 86 项
bash scripts/run_node5_smoke.sh                                          # 20 条冒烟
OFFLINE=1 .venv/bin/python -m unittest tests.node8_frontend_smoke -v     # 4 项

# 5) 附加
OFFLINE=1 .venv/bin/python -m unittest tests.node8_api_test              # 19 项
OFFLINE=1 .venv/bin/python tests/node8_default_b3_verify.py              # 预期失败（缺 node9 产物）
```

## 附录 B：证据文件

| 内容 | 路径 |
|---|---|
| 本记录 | `reports/reproduction-2026-12-29.md` |
| 冒烟指标 | `results/first_metrics.json`（与仓库版本逐字节一致） |
| 冒烟失败分析 | `results/failure_cases.md`（同上） |
| 冒烟运行元数据 | `results/run_meta.json`（被重写：时间戳/commit/耗时） |
| 逐条预测 | `results/predictions_cuepath-v0_dev.jsonl`（仅 `latency_ms` 变动） |
