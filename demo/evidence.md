# 节点 15 演示视频 · 真实运行证据与校验记录

生成时间：2026-12-29（Asia/Shanghai）；录制会话：`OFFLINE=1` 的 FastAPI(127.0.0.1:8000) + Streamlit(127.0.0.1:8501)。

## 1. 服务状态（录制前由 /api/health、/api/config 实际返回）

| 字段 | 值 |
| --- | --- |
| version | 0.1.0 |
| offline | true（`OFFLINE=1`，不访问外网 Wikidata） |
| snapshot.manifest_version | 1.2.0 |
| snapshot.index_id | wikidata-dump-2026-11-23.gt024e571 |
| default_system | B3 |
| available_systems | B1, B2, B3, P1, Full |
| astar_enabled / calibration_enabled | false / false |
| calibration.tau | 0.0（冻结） |
| calibration.mode / train_records | none / 772 |

## 2. request_id 与后台日志对账

后台每次 `/api/ask` 会向 `results/api_requests.jsonl` 追加一条记录（该文件由服务自身写入，非人工编辑）：

```json
{"ts": "2026-12-29T14:37:12.886+08:00", "request_id": "req-978a6d3366e6", "event": "ask", "system_mode": "B3", "question": "मेट्रोपोलिस के निर्देशक का जन्म कहाँ हुआ था?", "seed_qids": ["Q151599"], "matched_qid": "d890595a", "answer_qid": "Q1741", "calibrated_confidence": null, "threshold": null, "abstained": false, "latency_ms": 9.311}
{"ts": "2026-12-29T14:37:31.875+08:00", "request_id": "req-865e0a586aae", "event": "ask", "system_mode": "Full", "question": "मेट्रोपोलिस के निर्देशक का जन्म कहाँ हुआ था?", "seed_qids": ["Q151599"], "matched_qid": "d890595a", "answer_qid": "Q1741", "calibrated_confidence": 0.256714, "threshold": 0.0, "abstained": false, "latency_ms": 16.488}
```

uvicorn 传输层访问日志（`/tmp/api.log`，录制期间共 2 次提问，均 200）：

```
49:INFO:     127.0.0.1:39284 - "POST /api/ask HTTP/1.1" 200 OK
54:INFO:     127.0.0.1:45640 - "POST /api/ask HTTP/1.1" 200 OK
```

## 3. 画面对账（逐帧抽帧核对，成片时间轴）

| 成片时间 | 画面可见数值 | 对应后台记录 | 结论 |
| --- | --- | --- | --- |
| 约 15–26 s | 模式 **B3**、置信度 **未校准**、延迟 **9.311 ms**、答案 `वियना`（Q1741） | `req-978a6d3366e6`，B3，`calibrated_confidence=null`，`latency_ms=9.311` | 一致 |
| 约 33–49 s | 模式 **Full**、置信度 **0.2567**、延迟 **16.488 ms**、`冻结 τ = 0.0；raw_score = 3.0`、拒答“否” | `req-865e0a586aae`，Full，`calibrated_confidence=0.256714`，`threshold=0.0`，`abstained=false`，`latency_ms=16.488` | 一致 |

即：画面上的延迟/置信度与后台日志逐位吻合（画面保留 3 位/4 位小数），两次提问均可在日志中按 `request_id` 追溯。

## 4. 文件校验

```
$ ffprobe -v error -show_entries format=duration,size:stream=codec_name,width,height,pix_fmt,avg_frame_rate,nb_frames demo/demo_node15.mp4
codec_name=h264
profile=High
width=1280
height=1000
pix_fmt=yuv420p
avg_frame_rate=25/1
nb_frames=1375
duration=55.000000
size=592931

$ sha256sum demo/demo_node15.mp4
71ca2461104a72de8b110f1075af8cbb8df48086331889fcd5b6cc6b49754a79  demo/demo_node15.mp4

$ ffmpeg -v error -i demo/demo_node15.mp4 -f null -     # 全片解码无错误
decode=ok
```

| 检查项 | 结果 |
| --- | --- |
| 时长 | 55.000 s（≤ 60 s，约 55 s 达标） |
| 分辨率 / 帧率 / 编码 | 1280×1000（画面 1280×900 + 100px 字幕带）/ 25 fps / H.264 High、yuv420p、faststart |
| 可播放性 | `ffmpeg -f null` 全片解码无报错；仅 1 条 video 流（无音轨，信息在烧录字幕中） |
| 敏感信息 | 容器层字符串扫描 `home/trae|traeagent|@qq|@gmail|api_key|secret|token|password|Lmn2791113` 无命中；画面逐帧目检无密钥、无本机绝对路径、无真实姓名/学号/邮箱 |
| 论文与仓库 | 未修改 `paper/` 任何文件（该目录为只读），未执行任何 git push |

## 5. 与论文结论的关系（避免误读）

- 演示展示的是**真实系统的可用性与开关生效**，不构成对基线优劣的新证据：B3 与 Abl-1 并列最高（7.27%），P1 为 5.45%（P1−B3 = −1.82pp，95% CI [−4.09, −0.45]）。
- 演示中 Full 的置信度 0.2567 高于冻结 τ=0，因此不拒答；这与论文口径一致：τ=0 → 拒答率 0%，`operating_point_feasible=false`（工作点不可行）。
- 演示未使用任何预写答案：两条答案均来自 `results/api_requests.jsonl` 中对应 `request_id` 的实时响应。
