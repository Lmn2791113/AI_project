#!/usr/bin/env bash
# 节点 15 演示视频合成：裁剪到 55 秒 + 烧录中文字幕 + H.264/yuv420p/25fps/faststart。
#
# 用法：
#   bash demo/build_video.sh /tmp/demo_raw2.mp4        # 输入为 demo/record_demo.sh 录制的原始文件
# 前置：python3 demo/build_subtitles.py 已生成 demo/subtitles/filter.txt（本脚本会自动重建）
set -euo pipefail
cd "$(dirname "$0")/.."

RAW="${1:-/tmp/demo_raw2.mp4}"
OUT="demo/demo_node15.mp4"

python3 demo/build_subtitles.py

ffmpeg -hide_banner -loglevel warning -y -ss 0 -t 55 -i "$RAW" \
  -filter_script:v demo/subtitles/filter.txt \
  -r 25 -c:v libx264 -preset medium -crf 22 -pix_fmt yuv420p \
  -movflags +faststart -an "$OUT"

ffprobe -v error -show_entries \
  format=filename,format_name,duration,size,bit_rate:stream=codec_name,profile,width,height,pix_fmt,avg_frame_rate,nb_frames \
  -of default=nw=1 "$OUT" | tee demo/ffprobe.txt
sha256sum "$OUT"
