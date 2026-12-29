# Mintaka 印地语多跳知识图谱问答（v0.1）

一条**完全离线可运行**的印地语多跳 KGQA 链路：Mintaka 印地语实体子集（772/98/220）+
离线 Wikidata 1—2 跳证据快照 + 模板/路径/校准三类系统 + FastAPI/Streamlit 演示服务。

**默认运行链路 = B3**（无 A\*、无校准、无拒答，`cue→support→hop` 排序，depth2 池）。
test 220 上 B3 Hits@1 **7.27%** 高于 Full **5.45%**（+1.82pp，95% CI [+0.45, +3.64]）；
A\* 与校准保留为 P1/Full 可选开关与消融配置（DEC-02，见 `docs/decisions.md`）。
P1 低于 B3 的负面结果如实报告，不做包装。

本 README 按十个问题组织；所有命令均在**仓库根目录**执行，使用**相对路径**，不依赖任何个人绝对路径。

---

## 1. 项目是什么、解决什么问题

- **任务**：给定印地语多跳问题与种子实体 QID，在知识图谱中给出答案实体，并给出可核对的证据路径。
- **问题**：Wikidata 官方端点在构建期不可达 → 用 QLever 全量索引镜像离线抓取 1—2 跳邻域，
  让"同一问题、同一快照、同一预算"下的比较可复现；多跳问题的瓶颈往往在**排序**与**证据覆盖**，
  而非单跳检索。
- **系统**（同一快照、cap 4,000 边 / 1,200 候选）：
  - B0 无检索（取首个金标实体单值作答）；B1 1 跳邻域；B2 1—2 跳子图；B3 B2 + 关系线索加权（**默认**）；
  - P1 多源 A\* 证据路径搜索（可选开关）；Full = P1 + 四特征校准 + dev 冻结 τ 拒答（可选开关与完整方法）；
  - Abl-1（P1 池 + B3 排序 + 两特征校准）、Abl-2（P1 排序、不校准不拒答）为消融配置。
- **交付**：官方 kg 口径 Hits@1/EM/F1、逐条 predictions、配对 bootstrap CI、失败分类、效率、run_meta，
  以及可交互的 API 与前端。

## 2. 目录结构

```
configs/                    # 冻结配置：node5 冒烟、node7 系统、node8 服务/校准、node9 评价
data/processed/             # 五条件筛选后的 train/dev/test JSONL（772/98/220，已入库；脚本可重建）
data/snapshot/              # 离线 1—2 跳快照 + manifest（dev.jsonl 已入库；train/test/labels.jsonl 不入库）
data/smoke/dev_smoke20.jsonl# 20 条冒烟样例（入库小样例）
data/raw/                   # Mintaka 原始数据与官方 evaluate.py（不入库，下载脚本自动获取）
frontend/streamlit_app.py   # Streamlit 前端（真实 HTTP 调后台）
src/api/app.py              # FastAPI 后台（/api/health、/api/ask、/api/config）
src/pipeline/               # 装载、子图、A*、排序、校准、各节点运行入口
src/snapshot/               # QLever 抓取、快照重组装、自检
src/data/                   # Mintaka 下载与五条件筛选
scripts/                    # 下载/快照/冒烟/复现/服务入口（见 §7、§8）
tests/                      # 单测、API 契约、前端冒烟、独立验收脚本
results/                    # 指标、模型、predictions、run_meta、人评数据
docs/                       # 计划书、决策（DEC-02）、验收门槛、系统说明、人工评价
assets/  reports/           # 字体资产与生成清单
paper/  course_materials/   # 论文与课程材料（外部交付，不随本仓库提交）
```

## 3. 环境与安装

- Python 3.13（开发环境 3.13.5）；全部依赖见 `requirements.txt`（API/前端/测试同表）。
- **随仓库发布，克隆即有**：`data/processed/mintaka_{train,dev,test}_hi_multihop_entity.jsonl` 与
  `data/processed/ids/`、`data/snapshot/dev.jsonl`、`data/snapshot/manifest.json`、`data/smoke/dev_smoke20.jsonl`。
- **不随仓库发布，需本地重建**（命令见 §7）：`data/snapshot/{train,test}.jsonl`、`data/snapshot/labels.jsonl`、
  `data/raw/mintaka/*`。其中 `data/raw` 由下载脚本自动获取，sha256 与 `reports/download_manifest.json` 记录一致。
- 因此**仅 dev 快照的干净克隆**可直接跑节点 5/7/8/9 的模型侧单测，但冒烟脚本与 API 还需要
  `labels.jsonl`（金标索引）与 `test.jsonl`（服务按 `snapshot_splits=["dev","test"]` 加载），
  缺失时表现为 503 或 API 契约测试失败——这是数据前置条件，不是代码缺陷，详见 §8。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
source .venv/bin/activate    # 之后 scripts/ 内的 python3 即使用该虚拟环境
```

> 若系统 Python 为 externally-managed（PEP 668），请使用上面的虚拟环境，不要全局 `pip install`。

## 4. OFFLINE=1 启动 API 与前端

后台**必须以 `OFFLINE=1` 启动**（脚本已内置），推理期零网络请求。

```bash
# 终端 1：FastAPI（默认 127.0.0.1:8000）
bash scripts/run_node8_api.sh

# 终端 2：Streamlit（默认 127.0.0.1:8501，通过 HTTP 调后台）
bash scripts/run_streamlit.sh
```

等价的显式命令（便于排查）：

```bash
OFFLINE=1 .venv/bin/python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
API_BASE_URL=http://127.0.0.1:8000 .venv/bin/python -m streamlit run frontend/streamlit_app.py \
  --server.address 127.0.0.1 --server.port 8501 --server.headless true
```

自检：

```bash
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/config
```

`/api/config` 回显 `default_system=B3`、`available_systems=["B1","B2","B3","P1","Full"]`、
`astar_enabled=false`、`calibration_enabled=false`，以及 `switches`（A\*/校准的开启方式）。

## 5. 默认系统 B3 与如何切 P1/Full

请求体可用 `system` 或 `system_mode`（等价，大小写不敏感）；**不传即走 B3**。

| 需求 | 请求字段 | 说明 |
|---|---|---|
| 默认（推荐） | 不传 / `"system_mode":"B3"` | 无 A\*、无校准、无拒答；`calibrated_confidence` 为 `null` |
| 只看 A\* | `"system":"P1"` | 启用 A\* 证据路径，不校准、不拒答 |
| 完整方法 | `"system":"Full"` | A\* + 四特征 OOF/Platt 校准 + dev 冻结 τ 拒答 |
| 消融 | `"system":"Abl-1"` / `"Abl-2"` | 两特征校准；去校准去拒答 |
| 仅基线 | `"system":"B1"` / `"B2"` | 1 跳 / 1—2 跳纯支持度排序 |

- **A\* 开关**：等价于选 `P1`/`Full`；默认链路不调用 A\*。
- **校准开关**：等价于选 `Full`（`Abl-1` 为两特征校准消融），模型为 `results/node8_calibration_model.json`（v0.1 冻结，不重训）。
- **前端**：侧栏「系统模式」默认 B3，可切 B1/B2/P1/Full；切换只影响单次请求，不改实验产物。
- **回滚为 Full 默认**：单次调用显式指定即可；配置级回滚见 `docs/decisions.md` §5。

## 6. 问一个问题（curl / 前端步骤）

curl（默认 B3，不传 system）：

```bash
curl -X POST http://127.0.0.1:8000/api/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"Eat Pray Love में मुख्‍य किरदार निभाने वाली अभिनेत्री कहां कॉलेज गई थी?","language":"hi","seed_qids":["Q304030"]}'
```

显式切 Full / P1：

```bash
curl -X POST http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"…","system":"full","language":"hi","seed_qids":["Q304030"]}'
curl -X POST http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"…","system":"p1","language":"hi","seed_qids":["Q304030"]}'
```

前端步骤：

1. 浏览器打开 `http://127.0.0.1:8501`；
2. 左侧栏确认「后台在线」与「默认系统：B3」；
3. 在「问题（印地语）」粘贴问题，「种子 QID」填 `Q304030`（逗号分隔可多个）；
4. 侧栏「系统模式」保持 B3（或切 P1/Full）；
5. 点击「提问」→ 查看答案、置信度（B3 为未校准）、拒答标记、证据路径、引用节点与延迟。

同一配置下 `answer`/`path`/`raw_score` 可复现（`latency_ms` 除外）；错误统一返回 `{error:{code,message,request_id}}`。

## 7. 数据与快照来源、下载脚本

- **Mintaka**（印地语子集，CC BY 4.0）：下载 + 五条件筛选 + 表 1 统计：

```bash
bash scripts/run_node2_pipeline.sh     # data/raw/mintaka → data/processed/*.jsonl 与 results/table1_stats.*
```

`data/raw/mintaka/*`（`mintaka_{train,dev,test}.json` 与官方 `evaluate.py`）不入库，但**可由上述脚本自动获取**：
脚本先调用 `src/data/download_mintaka.py` 从 `amazon-science/mintaka`（`resolved_commit` 逐文件记录）下载，
并把每个文件的 sha256 写入 `reports/download_manifest.json` 与 `data/raw/mintaka/SHA256SUMS`；
本地实测 4 个文件的 sha256 与 `reports/download_manifest.json` 记录**完全一致**，可 `sha256sum -c` 复核。

- **离线证据快照**（QLever Wikidata 公共全量索引镜像，非 query.wikidata.org）：

```bash
bash scripts/run_node3_snapshot.sh     # 在线抓取 1—2 跳（QPS≤1），生成 data/snapshot/*.jsonl 与 manifest
bash scripts/run_node3_snapshot.sh --offline   # 离线：仅用 cache 重组装并自检，不发请求
```

- **只有 `dev.jsonl` 随仓库发布**；完整评价（test 220 指标、`labels.jsonl` 金标索引、train 校准）
  所需的 `train/test/labels.jsonl` 不入库，请用同一脚本**联网重建**：`bash scripts/run_node3_snapshot.sh`
  （离线缓存不足时 `--offline` 不能替代；重建后与 `manifest.json` 中的索引 ID/条数对齐）。

- 快照元信息（索引 ID、三元组数、抓取窗口、截断统计）见 `data/snapshot/manifest.json`：
  `index_id=wikidata-dump-2026-11-23-git024e571`，抓取窗口 2026-12-27，1,090 条样本，cap 4,000/1,200。
- 小样例：`data/smoke/dev_smoke20.jsonl`（20 条 dev，供冒烟脚本使用，已入库）。

**课程材料（不入库）**：课程方提供的 `说明.pdf`、`模板.docx`、`北大核心2019.doc` 等仅用于本地撰写与格式核对，因版权/再分发限制**不纳入本仓库**（`.gitignore` 已排除 `course_materials/` 与 `paper/template/`）。复现论文排版时请自行向课程方获取同名材料并放到 `course_materials/`；论文正文与数据不依赖这些文件。论文成品（`paper/*.docx`、`paper/*.pdf`）与生成脚本（`paper/scripts/`）已入库，可脱离课程材料阅读与重建图表。

## 8. 如何跑冒烟与单测

**前置条件（先读）**：仓库只发布 `data/snapshot/dev.jsonl`，`labels.jsonl` 与 `test.jsonl` 需按 §7 联网重建。
在**仅 dev 快照的干净克隆**（已 `pip install -r requirements.txt`）实测：

- `② 全量单测`：**69 / 86 通过，17 项失败**，失败全部集中在 `tests/node8_api_test.py`（19 项中 17 项）：
  `labels.jsonl`（金标索引，冒烟与 API 共用）与 `test.jsonl`（服务按 `snapshot_splits=["dev","test"]` 加载）
  缺失，API 返回 503 `snapshot_not_loaded`；**补齐 `dev+test+labels` 后同一命令 86 项全绿**（实测）。
- `① 20 条冒烟`：同样需要 `labels.jsonl`，缺失时在 `loader.load_labels_for` 处 `FileNotFoundError`。

```bash
# ① 20 条冒烟（OFFLINE=1）：官方 kg 指标 + 失败分布 + 确定性检查
bash scripts/run_node5_smoke.sh

# ② 全量单测（节点 5/7/8/9 + API 契约，86 项）
OFFLINE=1 .venv/bin/python -m unittest discover -s tests -p "*_test.py"
```

③ 别名单跑：API 契约 19 项 / 前端真实 HTTP 4 项 / 默认 B3 与节点 9 一致性抽查 20 条

```bash
OFFLINE=1 .venv/bin/python -m unittest tests.node8_api_test -v        # 需 test.jsonl + labels.jsonl
OFFLINE=1 .venv/bin/python -m unittest tests.node8_frontend_smoke -v  # 需 test.jsonl + labels.jsonl
# 不可直接运行：额外依赖 results/predictions_b3_test.jsonl（节点 9 产物，默认不在仓库），
# 需先 bash scripts/run_node9_test.sh 再执行；此外同样需要 test.jsonl + labels.jsonl。
OFFLINE=1 .venv/bin/python tests/node8_default_b3_verify.py
```

> 冒烟①会重写 `results/{first_metrics.json,failure_cases.md,run_meta.json,predictions_cuepath-v0_dev.jsonl}`
> （20 条口径的历史产物）；只想验证链路时可先备份或改到临时目录。

复现完整实验（可选）：

```bash
bash scripts/run_node8_dev.sh   # Full 校准与 dev 指标
bash scripts/run_node7_dev.sh   # B1/B2/B3/P1 dev 指标
bash scripts/run_node9_test.sh  # test 220 一次性评价（禁止二次评价，除非显式 --allow-rerun）
```

## 9. 结果与论文对应关系

论文（`paper/`，外部交付，不随本仓库提交）中的每个数字都可在下列产物中核对：

| 论文位置 | 内容 | 仓库产物 |
|---|---|---|
| 表 1 / 图 1 | 五条件筛选与留存 | `results/table1_stats.json`、`results/table1_stats.md`、`data/processed/` |
| 表 2 | 快照与环境 | `data/snapshot/manifest.json`（`source`、`truncated_records`、`truncated_by`） |
| 表 3 / 图 3 | 八系统 Hits@1/EM/F1 + 95% CI | `results/node9_metrics.json`（`aggregates`）、`results/node9_bootstrap.json`（`systems`）、`results/node9_main_table.md` |
| 表 4(a) | 配对差值与显著性 | `results/node9_bootstrap.json`（`pairs`）、`results/node9_summary.md` |
| 表 4(b) / 图 4 | 九类互斥失败分布 | `results/node9_metrics.json`（`failure_summary`）、`results/node9_failure_cases.md` |
| 表 5 | 证据路径人工评价与一致性 | `results/human_eval/table5_data.json`、`docs/human_eval/` |
| 表 6 | 延迟 / 扩展 / 路径长度 / RSS | `results/node9_efficiency.json`、`results/node9_latency.jsonl` |
| 图 5 | Full/Abl-1 可靠性图 | `results/node8_dev_metrics.json`、`results/node9_metrics.json`（`calibration`） |
| 附录 A | run_id、双指纹、bootstrap 种子 | `results/node9_run_meta.json`、`results/node9_bootstrap.json` |

关键数字（test 220，官方 kg 口径）：B0 0.0% / B1 1.8% / B2 0.9% / B3 **7.3%** / P1 5.5% / Full 5.5% /
Abl-1 7.3% / Abl-2 5.5%；P1 vs B3 = −1.8pp（95% CI [−4.1, −0.5]pp，显著为负）。
`results/node9_run_meta.json` 记录 `run_id=n9-20261227-test-16033be3d706`、`test_run_count=1`、
`code_fingerprint`、`config_sha256`；test 只评价一次。

## 10. 已知限制

- **P1 未优于 B3**：test 上 P1 5.45% < B3 7.27%（−1.82pp，95% CI [−4.09, −0.45]，不跨 0）。
  A\* 路径代价排序在本数据上未带来增益，默认链路因此选 B3；不宣称方法优于基线。
- **拒答未真正生效**：dev 选出的 τ=0，Full/Abl-1 在 test 上拒答率 **0%**，
  `operating_point_feasible=false`；校准只体现在 Brier/ECE 与置信度，不能宣称"拒答有效"。
- **快照截断**：1,090 条样本中 **467 条（42.8%）** 撞行上限被截断，任一类截断 44.5%
  （both 346 / rows 121 / neighbors 18 / none 605），是 test 失败的主要证据侧来源（截断 56 条 + 超 2 跳 68 条）。
- **QLever 镜像**：证据来自第三方 QLever 全量索引镜像（`qlever.dev`），非 Wikidata 官方端点；
  索引版本与观测时间已冻结在 manifest，但不同镜像/时点的结果可能不同。
- **数据规模与统计**：test 仅 220 条、只评价一次；人工评价 N=1（标注者内一致性，κ 不可定义）；
  B1/B2 命中低属设计使然（纯支持度排序），应按候选池覆盖率（B3 43.2%、P1 40.9%）一并解读。
- **Abl-1 归因**：Abl-1 与 B3 仅 9/220 条预测不同且均为非命中互换；其相对 Full 的 +1.82pp 是
  "排序键 + 特征子集"的组合效应，**不可**单独归因于去掉路径特征。
- **版本冻结**：节点 8 后以 annotated tag `v0.1` 冻结（manifest `39ff42e4…`、快照 1,090 条、caps 4000/1200）；
  `v0.1` 的 smoke 0.30 来自 dev 冒烟 20 条，与 dev 98 条 Full 0.0816 样本不同，不得混写。

---

参考文档：`docs/plan_spec.md`（口径与验收）、`docs/decisions.md`（DEC-02 默认 B3）、
`docs/gates.md`（节点门槛）、`docs/system.md`（系统说明）、`docs/human_eval/manual.md`（人评手册）。
