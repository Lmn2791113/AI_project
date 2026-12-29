# env_baseline.md — 环境基线与复现锚点

> 用途：固定"代码/配置/数据/版本"的可复现标识，供论文附录 A、表 2 与终检引用。
> 约定：文中 `<WORK>` 指项目根（本机为本地仓库路径），他人复现时替换为自己的路径。

## 1. 运行环境

| 项 | 值 |
|---|---|
| Python | 3.13.5（`.venv` 虚拟环境） |
| 关键依赖 | pandas / numpy / scikit-learn / networkx / fastapi / uvicorn / streamlit / requests / pytest（版本以 `requirements.txt` 为准） |
| 系统字体 | Noto Sans Devanagari（`~/.local/share/fonts/NotoSansDevanagari-Regular.ttf`），用于印地语渲染 |
| 网络 | 构建期可访问 GitHub / PyPI / `qlever.dev`；评测期 `--offline`（0 次外网请求） |

## 2. 双指纹（替代 `git_commit` 的时期）

未 git 化期间，`run_meta` 用两个指纹代替提交哈希（plan_spec S8-11）：

| 字段 | 算法 | 打包范围 |
|---|---|---|
| `code_fingerprint_sha256` | 按代码内**固定清单顺序**（`CODE_FILES`：`run_node8.py`、`full.py`、`run_node7.py`、`loader.py`、`subgraph.py`、`astar.py`、`ranking.py`、`template_answer.py`、`evaluate.py`、`official_metrics.py`；`SCRIPT_FILES`：`scripts/run_node8_dev.sh`），逐文件 `h.update(相对路径 + \0 + 文件字节 + \0)`，整体 sha256 | `src/pipeline/` 下上述模块 + `scripts/run_node8_dev.sh`（不含 `tests/`、`docs/`、`data/`、`results/`） |
| `config_sha256` | 对**本次生效的配置文件字节**直接 `sha256`（`loader.sha256_file`）；另有 `systems_config_sha256` 对应 `configs/systems.json` | 单份配置文件；不包含运行期覆盖项 |

复算方式：`cd <WORK> && python3 -c "from src.pipeline import run_node8; print(run_node8.code_fingerprint())"`（同一工作树应得到与 `run_meta.code_fingerprint_sha256` 相同的值；`run_meta.fingerprint_files` 列出纳入文件）。git 化后仍保留双指纹并写 `git_commit`，三者交叉核对。

## 3. 提交口径（两类提交，可不同）

| 概念 | 值 | 含义 | 查法 |
|---|---|---|---|
| **产出指标的提交** | `run_meta.git_commit = 103dd8b`（节点 8 Full 结果） | 产生该次指标的实际代码提交，用于复现该次运行 | `results/node8_run_meta.json` |
| **冻结提交** | `v0.1` → `7a6f0d0` | 代码冻结锚点（tag 所指），论文引用"版本"时用它 | `git describe --tags` / `git rev-list -n1 v0.1` |
| **文档清理提交** | 见 `git log --oneline -1`（提交信息 `docs(node8-cleanup)`） | 绝对路径改 `<WORK>` 占位、新增本文档、plan_spec v1.2.0 与 gates G7/G8；**tag 未动** | `git log -1 --format='%H'` |

**一句话口径（写进附录 A 脚注）**：`run_meta.git_commit` 记录产出该次指标的提交；`v0.1` tag 指向代码冻结提交（`7a6f0d0`），**二者可以不同**。查指标看 `run_meta`，查冻结版本用 `git describe --tags`，不得互相替代。

## 4. 数据与快照锚点

| 项 | 值 |
|---|---|
| 快照 manifest 基线 | `39ff42e4…`（`manifest_version="1.2.0"`，初验 `ade86963…` → 复核 `39ff42e4…`） |
| 快照条数 | 1,090（dev 98 + test 220 + train 772） |
| 标签文件 | `data/snapshot/labels.jsonl`，`f2de3adf…`（287 次标签补抓，14:51:03—15:17:41） |
| 数据源 | QLever 镜像 `https://qlever.dev/api/wikidata`；索引 `wikidata-dump-23.11.2026-git024e571`（18,002,750,367 triples, LIVE） |
| 截断统计 | `truncated_records` 467（行上限）、`neighbor_capped` 364、`any_truncated` 485（44.5%） |

## 5. 指标锚点（引用时按此）

| 阶段 | 数值 | 来源 |
|---|---|---|
| 节点 6 冒烟（n=20, kg） | Hits@1/EM/F1 = 0.30/0.30/0.30 | `results/first_metrics.json` |
| 节点 8 Full（dev, n=98） | Hits@1 8.16% | `results/node8_dev_metrics.json` |
| 节点 7 dev 对照 | B3 9.18%、P1 8.16%、B1/B2 0% | `results/node7_dev_metrics.json` |

注意：`v0.1` tag 消息中的 `0.30` 是节点 6 的 20 条冒烟值，**不是** Full 的 dev 值（plan_spec S8-13）。

## 6. 维护

- 任何影响 `code_fingerprint_sha256` 的改动（改 `src/`、`scripts/`）须在 `run_meta` 与本文档同步更新说明。
- 本文档由技术负责人维护；与 `plan_spec` S8-11/S8-13/S8-14 冲突时以 `plan_spec` 为准。
