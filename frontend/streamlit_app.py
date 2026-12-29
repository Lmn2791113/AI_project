#!/usr/bin/env python3
"""Streamlit 前端：输入印地语问题 + 种子 QID，真实调用 FastAPI 后台（计划书 §5.3/§5.4）。

启动（后台需先运行 scripts/run_node8_api.sh）：
    API_BASE_URL=http://127.0.0.1:8000 streamlit run frontend/streamlit_app.py

展示：答案、校准置信度、是否拒答、证据路径、引用节点、延迟；默认 B3（无 A*、无校准），
侧栏可切换 B1/B2/B3/P1/Full。不做任何写死的演示答案，全部结果来自后台 HTTP 响应。
"""

import os

import httpx
import streamlit as st

API_BASE = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TIMEOUT = float(os.environ.get("API_TIMEOUT", "60"))


def get_json(path: str):
    try:
        resp = httpx.get(API_BASE + path, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        return None, f"无法连接后台 {API_BASE}：{type(exc).__name__}: {exc}"
    if resp.status_code != 200:
        try:
            body = resp.json()
            msg = body.get("error", {}).get("message") or resp.text
        except ValueError:
            msg = resp.text
        return None, f"HTTP {resp.status_code}：{msg}"
    return resp.json(), None


def post_ask(payload: dict):
    try:
        resp = httpx.post(API_BASE + "/api/ask", json=payload, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        return None, f"无法连接后台 {API_BASE}：{type(exc).__name__}: {exc}"
    if resp.status_code != 200:
        try:
            err = resp.json().get("error", {})
            return None, f"HTTP {resp.status_code}｜{err.get('code')}：{err.get('message')}"
        except ValueError:
            return None, f"HTTP {resp.status_code}：{resp.text}"
    return resp.json(), None


def main():
    st.set_page_config(page_title="Mintaka 印地语多跳 KG-QA · v0.1", layout="wide")
    st.title("Mintaka 印地语多跳知识图谱问答 · v0.1")
    st.caption("离线快照 + 默认 B3（cue→support→hop 排序、无 A*、无校准）；P1/Full 保留为可选开关；前端通过 HTTP 真实调用 FastAPI 后台。")

    health, health_err = get_json("/api/health")
    config, config_err = get_json("/api/config")

    with st.sidebar:
        st.header("服务状态")
        if health_err:
            st.error(health_err)
        else:
            st.success(f"后台在线（{health.get('version')}，offline={health.get('offline')}）")
            snap = health.get("snapshot", {})
            st.write(f"快照：{snap.get('manifest_version')}")
            st.write(f"索引：{snap.get('index_id')}")
            st.write(f"索引观测时间：{snap.get('index_observed_at')}")
        if config_err:
            st.error(config_err)
            modes = ["Full"]
            tau = None
            default_system = "Full"
        else:
            modes = config.get("modes", ["Full"])
            default_system = config.get("default_system") or "B3"
            tau = config.get("calibration", {}).get("tau")
            cal = config.get("calibration", {})
            st.divider()
            st.header("运行配置")
            st.write(f"默认系统：{default_system}")
            st.write(f"A* 路径：{'开' if config.get('astar_enabled') else '关'}；"
                     f"校准：{'开' if config.get('calibration_enabled') else '关'}")
            st.write(f"冻结 τ：{tau}")
            st.write(f"校准：{cal.get('mode')}（{cal.get('train_records')} 条 train）")
            st.write(f"模型哈希：`{(cal.get('model_sha256') or '')[:16]}…`")
            caps = config.get("caps", {})
            st.write(f"cap：{caps.get('max_edges')} 边 / {caps.get('max_candidates')} 候选")
            source = config.get("snapshot", {}).get("source", {})
            st.caption(f"数据源：{source.get('index_id')} @ {source.get('endpoint')}")

        st.divider()
        st.header("系统模式")
        default_idx = modes.index(default_system) if default_system in modes else 0
        mode = st.selectbox("系统模式", modes, index=default_idx, key="mode")
        st.caption("默认 B3：cue→support→hop 排序、depth2 池、无 A*、无校准；"
                   "P1/Full 为可选开关（A* 路径 / 四特征校准与拒答）。")

    col_left, col_right = st.columns([3, 2])
    with col_left:
        question = st.text_area(
            "问题（印地语）",
            key="question",
            height=90,
            placeholder="例如：Genie in a Bottle के गायक का जन्म कहाँ हुआ था?",
        )
        seed_text = st.text_input(
            "种子 QID（逗号分隔；留空则按问题文本在本地 dev 集中查种子）",
            key="seed_qids",
            placeholder="Q326246",
        )
    with col_right:
        st.info(f"当前系统：{mode}")
        st.caption("B1/B2/B3/P1 为未校准基线（置信度 null）；Full 为 P1 + 四特征校准 + 拒答。")

    ask_clicked = st.button("提问", key="ask", type="primary")

    if ask_clicked:
        seeds = [s.strip() for s in seed_text.replace("，", ",").split(",") if s.strip()]
        payload = {"question": question, "system_mode": mode, "language": "hi"}
        if seeds:
            payload["seed_qids"] = seeds
        with st.spinner("正在调用后台…"):
            result, err = post_ask(payload)
        if err:
            st.session_state.pop("result", None)
            st.error(err)
        else:
            st.session_state["result"] = result
            st.session_state["last_payload"] = payload

    result = st.session_state.get("result")
    if result:
        st.divider()
        st.subheader("回答")
        answer = result.get("answer")
        abstained = bool(result.get("abstained"))
        if abstained:
            st.warning("已拒答：校准置信度低于冻结阈值 τ，不输出答案。")
        elif answer:
            label = answer.get("label") or answer.get("qid")
            st.success(f"**{label}**（{answer.get('qid')}，标签语言 {answer.get('label_lang')}）")
        else:
            st.warning("无候选答案（证据不足），未输出答案。")

        conf = result.get("calibrated_confidence")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("置信度", "未校准" if conf is None else f"{conf:.4f}")
        c2.metric("是否拒答", "是" if abstained else "否")
        c3.metric("延迟", f"{result.get('latency_ms')} ms")
        c4.metric("模式", result.get("system_mode"))

        if result.get("low_confidence") and not abstained:
            st.info("低置信提示：该答案的校准置信度 < 0.10，请谨慎采信。")
        if result.get("threshold") is not None:
            st.caption(f"冻结 τ = {result.get('threshold')}；原始分数 raw_score = {result.get('raw_score')}")

        st.subheader("证据路径")
        path = result.get("path") or []
        if path:
            rows = [{"跳": i, "主语": e["s"], "谓词": e["p"], "宾语": e["o"]}
                    for i, e in enumerate(path, 1)]
            st.dataframe(rows, width="stretch", hide_index=True)
        else:
            st.info("无证据路径")

        citations = result.get("citations") or []
        if citations:
            st.subheader("引用节点")
            st.dataframe(
                [{"QID": c["qid"], "标签": c.get("label"), "语言": c.get("label_lang"), "角色": c.get("role")}
                 for c in citations],
                width="stretch", hide_index=True,
            )

        with st.expander("原始响应（可追溯 request_id）"):
            st.json(result)


main()
