# 占位符与作者信息替换清单（模板版，v4）

> 版本：**占位符稿 v4**（v3 的 7 类占位符 → 本轮回填 GitHub 仓库链接与源代码清单，剩 6 类作者信息占位符）；不含任何真实姓名、邮箱或历史身份。
> 交付文件：
> - Word：`【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.docx`（32 页，sha256 `863651cf03ca23b1ca61a94679651aa6e63ebc2ffe3903cdc62fbcfd18419847`）
> - PDF：同名 `.pdf`（32 页，sha256 `e8d3a494865ebc04c923bb3893c6fa4ee88fb16a18c5d8cc6eed6803e14cafa5`）
> - 源文件：`paper.md`；排版脚本：`scripts/build_docx_template.py`
> - 发布仓库（本轮回填值）：<https://github.com/Lmn2791113/AI_project>（公开仓库；main 以干净历史发布，内容与本地 `d208a07` 一致）

## 1. 占位符现状：已回填 2 项，剩余 6 类 7 处

| 占位符 | 含义 | 状态 | 说明 |
|---|---|---|---|
| `【GitHub 仓库链接】` | 封面仓库链接 | **已回填** | 值为 `https://github.com/Lmn2791113/AI_project`，封面第 1 页 |
| `【源代码清单】` | 文末代码清单 | **已回填** | 按仓库真实目录列出（详见 §3），第 31 页 |
| `【姓名】` | 作者姓名 | **待填（2 处）** | 封面 + 第 2 页作者行；全角方括号，替换时连括号一并删除 |
| `【学号】` | 学号 | **待填（1 处）** | 封面 |
| `【通讯邮箱】` | 通讯作者邮箱 | **待填（1 处）** | 第 2 页作者行 |
| `【专业】` | 作者专业 | **待填（1 处）** | 封面 |
| `【指导教师】` | 指导教师姓名 | **待填（1 处）** | 封面（模板示例"示例作者"已清除） |
| `【职称】` | 指导教师职称 | **待填（1 处）** | 封面（模板示例"副教授"已清除） |

PDF 全文实测：`【姓名】` 2、`【学号】` 1、`【通讯邮箱】` 1、`【专业】` 1、`【指导教师】` 1、`【职称】` 1（合计 **7 处**）；`【GitHub 仓库链接】` 与 `【源代码清单】` 均为 **0**（已回填）。模板无页眉，故不逐页重复。

## 2. 逐项位置清单

| # | 文件 | 页码 / 位置 | 上下文 | 占位符 | 处理 / 替换说明 |
|---|---|---|---|---|---|
| 1 | docx / pdf | 第 1 页·封面第 1 行 | 「学    院:       数学与信息学院（软件学院）」 | 无（**模板原值，未改**） | **O4 处理：保留模板原值、不做占位符**；提交前请按本人学院核对，若不符直接改这一行文字即可 |
| 2 | docx / pdf | 第 1 页·封面 | 「专    业:       【专业】」 | **【专业】** | 待填：替换为专业全称（如"计算机科学与技术"） |
| 3 | docx / pdf | 第 1 页·封面 | 「姓    名:       【姓名】」 | **【姓名】** | 待填：15 pt 宋体加粗，替换后保持单行 |
| 4 | docx / pdf | 第 1 页·封面 | 「学    号:       【学号】」 | **【学号】** | 待填：替换为学号，与姓名冒号对齐 |
| 5 | docx / pdf | 第 1 页·封面 | 「指导教师:      【指导教师】    职称: 【职称】」 | **【指导教师】+【职称】** | 待填：同一行两处；职称建议用简称（副教授/教授/讲师），避免折行 |
| 6 | docx / pdf | 第 1 页·封面 | 「Github网址：」+ 下一行「https://github.com/Lmn2791113/AI_project」 | 无（**已回填**） | **本轮回填**：完整 URL 超出字段行宽，单独占一行并与字段标签左对齐；封面仍为 1 页（为此多压缩 1 个模板空行） |
| 7 | docx / pdf | 第 2 页·作者行 | 「【姓名】（通讯作者：【通讯邮箱】）」 | **【姓名】+【通讯邮箱】** | 待填：通讯作者通常为指导教师；若作者本人即通讯作者，改邮箱即可 |
| 8 | docx / pdf | 第 31 页·文末（参考文献后） | 「项目源代码：https://github.com/Lmn2791113/AI_project（公开仓库）。目录清单：…」 | 无（**已回填**） | **本轮回填**：按仓库真实目录列出 `configs/`、`src/data/`、`src/snapshot/`、`src/pipeline/`、`src/api/`、`frontend/`、`scripts/`、`tests/`、`assets/fonts/` 的关键入口文件（详见 §3），未编造任何不存在的路径 |
| 9 | 文件名 | 两个交付文件 | `【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.docx/.pdf` | **【学号】+【姓名】** | 按说明 PDF 命名为「学号_姓名_论文名」；两文件保持同名 |

## 3. 本轮两处回填的取值与来源

回填值直接写在 `scripts/build_docx_template.py` 的 `REPO_URL` / `SRC_LIST` 常量中，由构建脚本注入 docx（`paper.md` 不含这两处文本，避免与正文重复）。

- **仓库链接**：`https://github.com/Lmn2791113/AI_project`。封面「Github网址：」与文末「项目源代码：」两处同源。
- **源代码清单**（逐项对照 `git ls-tree -r HEAD`，HEAD = `d208a07`）：

| 目录 | 清单中列出的文件 |
|---|---|
| `configs/` | `node5_smoke.json`、`node7_systems.json`、`node8_full.json`、`node9_test.json` |
| `src/data/` | `download_mintaka.py`、`filter_mintaka.py`、`make_smoke_and_spotcheck.py` |
| `src/snapshot/` | `qlever_client.py`、`fetch_subgraph.py`、`subgraph_query.py`、`verify_snapshot.py` |
| `src/pipeline/` | `astar.py`、`full.py`、`subgraph.py`、`ranking.py`、`evaluate.py`、`official_metrics.py`、`run_node8.py`、`run_node9.py` |
| `src/api/` | `app.py` |
| `frontend/` | `streamlit_app.py` |
| `scripts/` | `run_node2_pipeline.sh`、`run_node3_snapshot.sh`、`run_node5_smoke.sh`、`run_node7_dev.sh`、`run_node8_api.sh`、`run_node9_test.sh`、`run_streamlit.sh` |
| `tests/` | `node2_verify.py`、`node5_pipeline_test.py`、`node7_test.py`、`node8_api_test.py`、`node8_default_b3_verify.py`、`node9_test.py` |
| `assets/fonts/` | `NotoSansDevanagari-Regular.ttf`（天城文渲染依赖） |

清单为「关键入口」而非全量：`src/pipeline/` 未逐条列出的辅助模块（`loader.py`、`template_answer.py`、`run_node5.py`、`run_node7.py`、`run_node9_rebuild.py`、各 `__init__.py`）、`tests/` 中的报告类文件（`*_test_report.md`、`*_result.json`）均未列出，以控制篇幅；仓库内文件齐全。

## 4. v3 → v4 变化（仅两处回填，正文数值未动）

| 项 | v3 | v4 |
|---|---|---|
| 封面 Github | `【GitHub 仓库链接】`（1 处占位） | 已填真实公开仓库 URL（跨 2 行显示） |
| 文末项目源代码 | `【源代码清单】`（1 处占位） | 已填按仓库真实目录的清单（10 行） |
| 封面空行 | 压缩 2 个模板空行 | 压缩 3 个（补 URL 折行所占高度，封面仍 1 页） |
| 页数 | 31 页 | **32 页**（文末清单增 9 行，附录 A 表格续到第 32 页） |
| 正文 2—30 页 | — | **与上一版逐页像素一致**（本轮未改任何正文文字与数值） |

## 5. 替换后可能影响分页的提示

1. **封面**：现为稳定 1 页；若指导教师姓名+职称过长，第 5 行可能折行，或 URL 行再折一次，需复核封面仍为 1 页。
2. **第 2 页作者行**：邮箱过长会把「摘  要」挤到下一行，替换后请复核第 2 页版式。
3. **页码**：全文 32 页，页脚「第 X 页」为自动域；若替换导致换行，后续页码整体平移，须同步更新 `模板要求对照表.md`、`字体与天城文检查记录.md`、`节点13-14完成报告.md` 中的页码证据。
4. **文件名**：若提交系统限制长度，可截短论文名为「面向印地语的Wikidata多跳问答系统」。
5. **文末清单**：源码清单位于参考文献之后、附录 A 之前；替换作者信息不会移动该段，但若压缩参考文献行距可能改变附录 A 的起始页。
6. **替换后自检**：`pdftotext 文件.pdf - | grep "【"` 应只剩 7 处作者信息占位符。

## 6. 不在占位符范围内

论文题目、副标题、摘要、六章正文、图 1—5、表 1—6、参考文献 `[1]—[12]`、附录 A、文末源代码清单均为定稿内容，不随作者信息替换而改动；课程名「《人工智能》期末课程论文」与校徽来自模板，保留。
