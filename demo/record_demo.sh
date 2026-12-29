#!/usr/bin/env bash
# 节点 15 演示录屏：真实操作 Streamlit 前端（B3 默认 → 切 Full），x11grab 录制。
#
# 前置条件（真实服务，未做任何造假）：
#   1) bash scripts/run_node8_api.sh     # OFFLINE=1，127.0.0.1:8000
#   2) API_BASE_URL=http://127.0.0.1:8000 bash scripts/run_streamlit.sh   # 127.0.0.1:8501
#   3) 浏览器以应用模式打开 http://127.0.0.1:8501，窗口位于 (2,28)，尺寸 1280x900，页面缩放 80%
#
# 用法：bash demo/record_demo.sh /tmp/demo_raw.mp4
set -euo pipefail

export DISPLAY="${DISPLAY:-:99}"
OUT="${1:-/tmp/demo_raw.mp4}"
mkdir -p "$(dirname "$OUT")"

WID=$(xdotool search --name "Mintaka" | head -1)
xdotool windowactivate "$WID"
sleep 1

# 1280x900 @25fps，H.264 + yuv420p，含鼠标指针；录制 60 秒（成片再裁到 55 秒）
ffmpeg -hide_banner -loglevel warning -y \
  -f x11grab -draw_mouse 1 -framerate 25 -video_size 1280x900 -i :99.0+2,28 \
  -t 60 -c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p "$OUT" &
FF=$!

sleep 6.0
# ① 输入印地语问题（Mintaka 真实 test 样本 d890595a）
xdotool mousemove 573 253 click 1; sleep 0.4
xdotool key ctrl+a; sleep 0.2
xclip -selection clipboard -i <<< "मेट्रोपोलिस के निर्देशक का जन्म कहाँ हुआ था?"
xdotool key ctrl+v; sleep 2.4
# ② 输入种子 QID
xdotool mousemove 573 333 click 1; sleep 0.4
xdotool key ctrl+a; sleep 0.2
xclip -selection clipboard -i <<< "Q151599"
xdotool key ctrl+v; sleep 2.4
# ③ 默认 B3 提问（前端 HTTP 调用 /api/ask）
xdotool mousemove 329 377 click 1
sleep 14
# ④ 侧栏“系统模式”切到 Full（可选开关：A* + 四特征校准）
xdotool mousemove 121 828 click 1; sleep 2.2
xdotool mousemove 47 779 click 1; sleep 2.4
# ⑤ 同一问题再次提问
xdotool mousemove 329 377 click 1
sleep 26
wait $FF
echo "recorded: $OUT"
