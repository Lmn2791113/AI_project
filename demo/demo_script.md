# 节点 15 演示视频 · 录制脚本与说明

- 成片：`demo_node15.mp4`（55.000 s，1280×1000，H.264 High / yuv420p / 25 fps，无音轨，中文字幕烧录在底部黑色字幕带内）
- 原始录像：`demo_node15_raw60s.mp4`（60 s，1280×900，含鼠标指针，未做任何剪辑；成片由它裁 0–55 s 并叠加字幕带得到）
- 项目内未找到计划书第 9 节演示脚本（全仓 grep `§9`/`演示脚本` 无结果），故采用 55 秒标准脚本，节奏见下表。

## 1. 真实运行环境（录制时实际使用的命令）

```bash
cd ai-final-project   # 仓库根目录
# ① 后台：FastAPI（脚本内部 export OFFLINE=1，uvicorn 127.0.0.1:8000）
bash scripts/run_node8_api.sh

# ② 前端：Streamlit（通过 HTTP 调用上一步的后台，非进程内直连）
API_BASE_URL=http://127.0.0.1:8000 bash scripts/run_streamlit.sh

# ③ 浏览器：应用模式打开前端，窗口置于 (2,28)，1280×900，页面缩放 80%（保证答案/指标/证据路径同屏）
DISPLAY=:99 /opt/google/chrome/chrome --app=http://127.0.0.1:8501 \
  --window-size=1280,900 --window-position=0,0 --user-data-dir=/tmp/chrome-demo2 \
  --no-first-run --no-default-browser-check --disable-translate
```

录制与合成：

```bash
# 录屏 + 真实点击（xdotool 驱动鼠标/键盘，ffmpeg x11grab 抓屏）
bash demo/record_demo.sh /tmp/demo_raw2.mp4

# 裁到 55 s + 烧录中文字幕（底部 100px 字幕带，不遮挡画面）
bash demo/build_video.sh /tmp/demo_raw2.mp4
```

`record_demo.sh` 内的录屏参数：`-f x11grab -draw_mouse 1 -framerate 25 -video_size 1280x900 -i :99.0+2,28 -t 60 -c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p`；`build_video.sh` 内合成参数：`pad=1280:1000` + `drawtext`（Noto Sans CJK SC）+ `-r 25 -c:v libx264 -preset medium -crf 22 -pix_fmt yuv420p -movflags +faststart -an`。

## 2. 分镜与字幕（时间轴 = 成片时间轴）

| 时间 | 画面（真实操作） | 中文字幕 |
| --- | --- | --- |
| 0.3–6.0 s | Streamlit 首屏，侧栏“后台在线（0.1.0, offline=True）”、快照 1.2.0、默认系统 B3、A* 关 / 校准关、冻结 τ=0 | ① 离线启动 FastAPI + Streamlit（OFFLINE=1），默认系统 B3 |
| 6.0–12.3 s | 在“问题（印地语）”粘贴 `मेट्रोपोलिस के निर्देशक का जन्म कहाँ हुआ था?`，在“种子 QID”粘贴 `Q151599` | ② 输入印地语问题与种子 QID（Mintaka test 集真实样本） |
| 12.3–15.0 s | 点击“提问”，前端 `httpx.post(/api/ask)` 打到 8000 端口后台 | ③ 点击提问：前端经 HTTP 调用后台 /api/ask |
| 15.0–21.5 s | B3 结果：答案 `वियना`（Q1741，hi）、置信度“未校准”、拒答“否”、延迟 9.311 ms、模式 B3 | ④ B3 答案 维也纳（Q1741）｜毫秒级延迟｜未校准基线（null） |
| 21.5–26.5 s | “证据路径”表：1 Q151599 -P57→ Q19504；2 Q19504 -P19→ Q1741 | ⑤ 证据路径 Q151599 —P57→ Q19504 —P19→ Q1741 |
| 26.5–32.5 s | 侧栏“系统模式”由 B3 改为 Full（右侧提示同步变为“当前系统：Full”） | ⑥ 切换可选开关：Full（A* 路径 + 四特征校准） |
| 32.5–40.5 s | 同一问题再次提问：同一答案 Q1741，置信度 0.2567、延迟 16.488 ms、模式 Full，追加“冻结 τ = 0.0；raw_score = 3.0” | ⑦ Full 同一答案，校准置信度 0.2567，冻结 τ=0，未拒答 |
| 40.5–49.0 s | 保持 Full 结果画面（含引用节点 Q151599 seed / Q19504 evidence） | ⑧ 测试集：B3 7.27% 与 Abl-1 并列最高；P1 5.45%；拒答率 0%、τ=0、工作点不可行 |
| 49.0–55.0 s | 结尾定格 | 真实运行录屏 · request_id 可与后台日志逐条对账 · 无预写结果 |

字幕源文件：`demo/subtitles/s1.txt … s9.txt`；滤镜脚本：`demo/subtitles/filter.txt`（由 `demo/build_subtitles.py` 生成）。

## 3. 与论文口径一致的口径声明

- 演示只断言“默认 B3 返回维也纳、切到 Full 后答案不变而多出校准置信度与 τ”，**未宣称**系统优于基线。
- 字幕 ⑧ 的数字取自论文/`results/node9_metrics.json`：B3 7.27%、Abl-1 7.27%（并列最高）、P1 5.45%、拒答率 0%、τ=0、`operating_point_feasible=false`；P1−B3 = −1.82pp（95% CI [−4.09, −0.45]，显著为负）。
- 视频无音轨，信息全部由画面 + 烧录字幕承载；无预写答案、无非真实运行片段、无剪辑拼接（原始 60 s 录像一并归档，可逐帧比对）。
