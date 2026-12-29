#!/usr/bin/env python3
"""生成节点 15 演示视频的中文字幕文本与 ffmpeg 滤镜脚本（底部字幕带，不遮挡画面）。

用法：python3 demo/build_subtitles.py
输出：demo/subtitles/s1..s9.txt、demo/subtitles/filter.txt
注意：drawtext 会把 '%' 当作展开符，字幕文本里统一转义为 '\\%'。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # 仓库根：filter.txt 内写仓库相对路径，避免绑定本机绝对路径
OUT = os.path.join(HERE, "subtitles")
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

# (起, 止, 字幕文案)——时间轴与 demo/record_demo.sh 的动作时间一一对应
SUBS = [
    ("0.30", "6.00", "① 离线启动 FastAPI + Streamlit（OFFLINE=1），默认系统 B3"),
    ("6.00", "12.30", "② 输入印地语问题与种子 QID（Mintaka test 集真实样本）"),
    ("12.30", "15.00", "③ 点击提问：前端经 HTTP 调用后台 /api/ask"),
    ("15.00", "21.50", "④ B3 答案 维也纳（Q1741）｜毫秒级延迟｜未校准基线（null）"),
    ("21.50", "26.50", "⑤ 证据路径 Q151599 —P57→ Q19504 —P19→ Q1741"),
    ("26.50", "32.50", "⑥ 切换可选开关：Full（A* 路径 + 四特征校准）"),
    ("32.50", "40.50", "⑦ Full 同一答案，校准置信度 0.2567，冻结 τ=0，未拒答"),
    ("40.50", "49.00", "⑧ 测试集：B3 7.27% 与 Abl-1 并列最高；P1 5.45%；\n　　拒答率 0%、τ=0、工作点不可行"),
    ("49.00", "55.00", "真实运行录屏 · request_id 可与后台日志逐条对账 · 无预写结果"),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    filters = ["pad=1280:1000:0:0:black"]  # 画面下方加 100px 黑底字幕带
    for i, (a, b, text) in enumerate(SUBS, 1):
        path = os.path.join(OUT, f"s{i}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace("%", r"\%"))
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        filters.append(
            f"drawtext=fontfile='{FONT}':textfile='{rel}':fontsize=28:fontcolor=white:"
            f"line_spacing=8:x=(w-text_w)/2:y=900+(100-text_h)/2:"
            f"enable='between(t,{a},{b})'"
        )
    with open(os.path.join(OUT, "filter.txt"), "w", encoding="utf-8") as f:
        f.write(",\n".join(filters))
    print(f"已生成 {len(SUBS)} 条字幕 -> {OUT}")


if __name__ == "__main__":
    main()
