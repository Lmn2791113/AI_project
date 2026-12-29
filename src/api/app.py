#!/usr/bin/env python3
"""FastAPI 后台：/api/health、/api/ask、/api/config（plan_spec v1.1.8 S10.5；计划书 §5.3）。

约束：
  - 只读本地快照与节点 8 校准产物，**不发任何网络请求**；进程必须以 `OFFLINE=1` 启动；
  - 同一配置下 `/api/ask` 的 answer/path/raw_score 可复现（latency 除外）；
  - 错误统一 `{error:{code,message,request_id}}`，不返回密钥与绝对路径；
  - 每次请求与拒答决定追加到 `service.log_path`（逐行 JSON）。

模式：默认 `B3`（无 A*、无校准，cue→support→hop 排序，depth2 池）；B1/B2/P1 复用节点 7 预测链；
Full（A* + 四特征校准 + 拒答）与 P1（A* 路径）保留为可选开关与消融配置。未校准模式
calibrated_confidence 为 null，符合 S10.1。请求可用 `system` 或 `system_mode` 指定，缺省走 default_system。
"""

import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pipeline"))

import full as full_mod
import loader
import run_node7
import template_answer as ta

ROOT = run_node7.ROOT
TZ = timezone(timedelta(hours=8))
DEFAULT_CONFIG = os.path.join(ROOT, "configs", "node8_full.json")
LABEL_LANGS = ["hi", "en", "mul"]
SOURCE_FIELDS = ["endpoint", "spec_endpoint", "stats_url", "index_id",
                 "index_description", "index_observed_at"]


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="milliseconds")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class AskRequest(BaseModel):
    question: str = ""
    system_mode: Optional[str] = None
    system: Optional[str] = None  # 与 system_mode 等价的别名；优先级更高
    language: str = "hi"
    seed_qids: Optional[List[str]] = None


class Service:
    """启动时加载快照、标签与校准模型；加载失败时 loaded=False，由接口返回 503。"""

    def __init__(self, config_path: str):
        self.config_path = config_path
        self.loaded = False
        self.error_code = None
        self.error_resource = None
        self._raw_error = None
        self._resource = os.path.basename(config_path)
        self.lock = threading.Lock()
        try:
            self._load()
            self.loaded = True
        except Exception as exc:  # 快照/模型缺失时保留脱敏错误，接口按 503 处理
            self.error_code = "snapshot_not_loaded"
            self._raw_error = f"{type(exc).__name__}: {exc}"
            self.error_resource = os.path.basename(str(getattr(self, "_resource", "unknown")).replace("\\", "/"))
            self._write_startup_error()

    def public_error_message(self) -> str:
        """503 对外文本：只含错误语义与资源 basename，不含任何 `/` 或绝对路径。"""
        resource = os.path.basename(str(self.error_resource or "").replace("\\", "/"))
        resource = resource.replace("/", "")
        return f"离线资源不可用（{resource}）" if resource else "离线资源不可用"

    def _write_startup_error(self) -> None:
        """绝对路径等细节只写本地日志（results/*.log，已被 .gitignore 排除）。"""
        try:
            path = os.path.join(ROOT, "results", "api_startup_error.log")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": now_iso(), "error": self._raw_error,
                                    "resource": self._resource}, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _read_json(self, path: str):
        self._resource = path
        return loader.read_json(path)

    def _read_jsonl(self, path: str):
        self._resource = path
        return loader.read_jsonl(path)

    def _load(self):
        self.config = self._read_json(self.config_path)
        self.paths = {key: os.path.join(ROOT, value) for key, value in self.config["paths"].items()}
        self.node7_config = self._read_json(self.paths["systems_config"])
        run_node7.validate_config(self.node7_config)
        if not self.config.get("offline"):
            raise ValueError("service config offline 必须为 true")

        self.manifest = self._read_json(self.paths["manifest"])
        self.manifest_sha = loader.sha256_file(self.paths["manifest"])
        self.model_path = os.path.join(ROOT, self.config["outputs"]["model"])
        self.model = self._read_json(self.model_path)
        self.model_sha = loader.sha256_file(self.model_path)
        self.tau = float(self.model["tau"]["value"])

        # 默认运行链路与可选开关（A*/校准保留为 P1/Full 可选）
        service_cfg = self.config["service"]
        self.version = service_cfg["version"]
        self.modes = list(service_cfg["modes"])
        self.language = service_cfg["language"]
        self.default_system = str(service_cfg.get("default_system") or "B3")
        if self.default_system not in self.modes:
            raise ValueError(f"service.default_system={self.default_system} 不在 modes {self.modes} 内")
        self.astar_enabled = self.default_system in ("P1", "Full")
        self.calibration_enabled = self.default_system == "Full"

        splits = service_cfg.get("snapshot_splits") or [service_cfg["snapshot_split"]]
        self.splits = list(dict.fromkeys(splits))
        self.processed, self.snapshot = {}, {}
        for split in self.splits:
            part_processed = loader.index_by_qid(
                self._read_jsonl(self.paths[f"{split}_processed"]), f"processed_{split}")
            part_snapshot = loader.index_by_qid(
                self._read_jsonl(self.paths[f"{split}_snapshot"]), f"snapshot_{split}")
            dup = set(part_processed) & set(self.processed)
            if dup:
                raise ValueError(f"快照 qid 跨划分重复: {sorted(dup)[:3]}")
            self.processed.update(part_processed)
            self.snapshot.update(part_snapshot)

        needed = set()
        for record in self.snapshot.values():
            for s, _p, o in (record.get("triples") or []):
                needed.add(s)
                needed.add(o)
        for record in self.processed.values():
            needed.update(record.get("gold_entities") or [])
        self._resource = self.paths["labels"]
        self.labels = loader.load_labels_for(self.paths["labels"], needed)

        self._resource = self.paths["cues_source_config"]
        cue_cfg = loader.read_json(self.paths["cues_source_config"])["template_answer"]
        self.cues = ta.build_cues(cue_cfg["answer_cues"])
        self.cue_weights = cue_cfg["weights"]

        self.log_path = os.environ.get("API_LOG_PATH") or os.path.join(
            ROOT, self.config["service"]["log_path"])
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)

    # ------------------------------------------------------------ 解析请求
    def resolve_mode(self, raw: Optional[str]) -> str:
        """system / system_mode 解析：缺省走 default_system，大小写不敏感，未知返回 400。"""
        text = (raw or "").strip()
        if not text:
            return self.default_system
        lookup = {mode.lower(): mode for mode in self.modes}
        if text.lower() not in lookup:
            raise ApiError(400, "unknown_system_mode",
                           f"system 仅支持 {self.modes}（默认 {self.default_system}）")
        return lookup[text.lower()]

    def _resolve(self, question: str, seed_qids: Optional[List[str]]) -> tuple:
        if seed_qids:
            seeds = [q for q in seed_qids if loader.is_qid(q)]
            if not seeds:
                raise ApiError(400, "invalid_seed_qids", "seed_qids 必须为 Q 开头的 QID 列表")
            seeds = list(dict.fromkeys(seeds))
            seed_set = set(seeds)
            best_qid, best_overlap = None, 0
            for qid in sorted(self.snapshot):
                overlap = len(seed_set & set(self.snapshot[qid].get("seed_qids") or []))
                if overlap > best_overlap:
                    best_qid, best_overlap = qid, overlap
            if best_qid is None:
                raise ApiError(422, "snapshot_missing",
                               "给定种子 QID 不在离线快照中；节点 8 不联网补抓")
            return seeds, self.snapshot[best_qid], best_qid

        text = (question or "").strip()
        matches = [qid for qid in sorted(self.processed)
                   if (self.processed[qid].get("question_hi") or "").strip() == text]
        if not matches:
            raise ApiError(400, "missing_seed_qids",
                           "未提供 seed_qids，且问题不在本地 dev 问题集中；请显式给出种子 QID")
        qid = matches[0]
        seeds = [q for q in self.processed[qid].get("gold_entities") or [] if loader.is_qid(q)]
        if not seeds:
            raise ApiError(422, "snapshot_missing", "该问题没有可用的种子 QID")
        return seeds, self.snapshot[qid], qid

    # ------------------------------------------------------------ 日志
    def log_request(self, payload: dict) -> None:
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        with self.lock:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line)

    # ------------------------------------------------------------ 配置回显
    def public_config(self) -> dict:
        source = self.manifest.get("source") or {}
        return {
            "version": self.version,
            "node": 8,
            "modes": self.modes,
            "default_system": self.default_system,
            "available_systems": self.modes,
            "astar_enabled": self.astar_enabled,
            "calibration_enabled": self.calibration_enabled,
            "switches": {
                "astar": {"default": self.astar_enabled, "enable_with": ["P1", "Full"]},
                "calibration": {"default": self.calibration_enabled, "enable_with": ["Full"]},
            },
            "language": self.language,
            "caps": {
                "max_edges": self.node7_config["caps"]["max_edges"],
                "max_candidates": self.node7_config["caps"]["max_candidates"],
            },
            "astar": {
                "w_len": self.node7_config["astar"]["w_len"],
                "w_rel": self.node7_config["astar"]["w_rel"],
                "max_expansions": self.node7_config["astar"]["max_expansions"],
                "h_mode": self.node7_config["astar"]["h_mode"],
            },
            "calibration": {
                "features": self.model["features"],
                "C": self.config["calibration"]["C"],
                "C_final": self.model["C_final"],
                "tau": self.tau,
                "mode": self.model["calibration"]["mode"],
                "model_sha256": self.model_sha,
                "train_records": self.model["trained_on"]["records"],
                "qa_sim": self.config["features"]["qa_sim"],
            },
            "snapshot": {
                "loaded": self.loaded,
                "manifest_version": self.manifest.get("manifest_version"),
                "manifest_sha256": self.manifest_sha,
                "records": len(self.processed),
                "splits": list(self.splits),
                "index_id": source.get("index_id"),
                "index_observed_at": source.get("index_observed_at"),
                "source": {key: source.get(key) for key in SOURCE_FIELDS},
            },
            "llm": {"enabled": False},
            "offline": True,
        }

    # ------------------------------------------------------------ 回答
    def ask(self, request_id: str, payload: AskRequest) -> dict:
        started = time.perf_counter()
        question = (payload.question or "").strip()
        if not question:
            raise ApiError(400, "missing_question", "question 不能为空")
        mode = self.resolve_mode(payload.system if payload.system is not None else payload.system_mode)
        if (payload.language or "").strip() != self.language:
            raise ApiError(400, "unsupported_language", f"language 仅支持 {self.language}")
        seeds, snapshot_record, matched_qid = self._resolve(question, payload.seed_qids)

        system = "P1" if mode == "Full" else mode
        task = loader.TaskInput(qid=matched_qid or "adhoc", question_hi=question, gold_entities=tuple(seeds))
        pred = run_node7.predict(task, snapshot_record, system, self.node7_config, self.cues, self.cue_weights)
        top = pred["top"]
        top_qid = top.qid if top else None
        path = [[s, p, o] for s, p, o in (top.path if top else [])]
        label, label_lang = loader.pick_label(self.labels.get(top_qid) if top_qid else None, LABEL_LANGS)

        calibrated = None
        abstained = top is None
        threshold = None
        probability = None
        if mode == "Full":
            threshold = self.tau
            features = None
            if top is not None:
                candidate = pred["graph"].candidates.get(top_qid)
                min_path_len = min((len(p) for p in candidate.paths), default=top.hop) if candidate else top.hop
                row = {
                    "top_qid": top_qid,
                    "top_score": top.score,
                    "second_score": pred["ranked"][1].score if len(pred["ranked"]) > 1 else None,
                    "path_cost": top.path_cost,
                    "path": path,
                    "min_path_len": min_path_len,
                    "cue_predicates": sorted(pred["cue_map"]),
                }
                features = full_mod.extract_features(
                    row, question, self.labels.get(top_qid), self.config["features"])
            probability = 0.0 if features is None else full_mod.apply_model(self.model, features)
            calibrated = round(probability, 6)
            abstained = bool(features is None or probability < threshold)

        answer = None
        if top_qid is not None and not abstained:
            answer = {"qid": top_qid, "label": label, "label_lang": label_lang}

        citations = self._citations(seeds, path)
        latency = round((time.perf_counter() - started) * 1000, 3)
        result = {
            "request_id": request_id,
            "answer": answer,
            "citations": citations,
            "path": [{"s": s, "p": p, "o": o} for s, p, o in path],
            "raw_score": round(top.score, 6) if top else None,
            "calibrated_confidence": calibrated,
            "abstained": abstained,
            "threshold": threshold,
            "system_mode": mode,
            "latency_ms": latency,
            "snapshot_version": self.manifest.get("manifest_version"),
            "low_confidence": bool(mode == "Full" and calibrated is not None and calibrated < 0.1),
        }
        self.log_request({
            "ts": now_iso(),
            "request_id": request_id,
            "event": "ask",
            "system_mode": mode,
            "question": question,
            "seed_qids": seeds,
            "matched_qid": matched_qid,
            "answer_qid": answer["qid"] if answer else None,
            "calibrated_confidence": calibrated,
            "threshold": threshold,
            "abstained": abstained,
            "latency_ms": latency,
        })
        return result

    def _citations(self, seeds, path) -> List[dict]:
        order = []
        roles = {}
        for qid in seeds:
            if qid not in roles:
                roles[qid] = "seed"
                order.append(qid)
        for idx, (_s, _p, o) in enumerate(path):
            s = path[idx][0]
            if s not in roles:
                roles[s] = "evidence"
                order.append(s)
            role = "answer" if idx == len(path) - 1 else roles.get(o, "evidence")
            if o not in roles:
                order.append(o)
            roles[o] = role
        out = []
        for qid in order:
            label, lang = loader.pick_label(self.labels.get(qid), LABEL_LANGS)
            out.append({"qid": qid, "label": label, "label_lang": lang, "role": roles[qid]})
        return out


def create_app(config_path: Optional[str] = None) -> FastAPI:
    if os.environ.get("OFFLINE") != "1":
        raise RuntimeError("API 必须以 OFFLINE=1 启动（节点 8 要求离线可完整运行）")
    service = Service(config_path or os.environ.get("NODE8_CONFIG") or DEFAULT_CONFIG)

    app = FastAPI(title="Mintaka Hindi Multihop KG-QA API",
                  version=getattr(service, "version", "0.1.0"))
    app.state.service = service

    def error_response(status: int, code: str, message: str, request_id: str) -> JSONResponse:
        return JSONResponse(status_code=status,
                            content={"error": {"code": code, "message": message, "request_id": request_id}})

    @app.get("/api/health")
    def health():
        request_id = "req-" + uuid.uuid4().hex[:12]
        svc: Service = app.state.service
        if not svc.loaded:
            return error_response(503, "snapshot_not_loaded", svc.public_error_message(), request_id)
        source = svc.manifest.get("source") or {}
        return {
            "status": "ok",
            "version": svc.version,
            "offline": True,
            "default_system": svc.default_system,
            "snapshot": {
                "loaded": True,
                "manifest_version": svc.manifest.get("manifest_version"),
                "index_id": source.get("index_id"),
                "index_observed_at": source.get("index_observed_at"),
            },
        }

    @app.get("/api/config")
    def config():
        svc: Service = app.state.service
        if not svc.loaded:
            request_id = "req-" + uuid.uuid4().hex[:12]
            return error_response(503, "snapshot_not_loaded", svc.public_error_message(), request_id)
        return svc.public_config()

    @app.post("/api/ask")
    def ask(payload: AskRequest):
        request_id = "req-" + uuid.uuid4().hex[:12]
        svc: Service = app.state.service
        if not svc.loaded:
            return error_response(503, "snapshot_not_loaded", svc.public_error_message(), request_id)
        try:
            return svc.ask(request_id, payload)
        except ApiError as exc:
            svc.log_request({"ts": now_iso(), "request_id": request_id, "event": "error",
                             "code": exc.code, "status": exc.status,
                             "question": (payload.question or "").strip(),
                             "system_mode": payload.system if payload.system is not None else payload.system_mode})
            return error_response(exc.status, exc.code, exc.message, request_id)
        except Exception as exc:  # 未预期异常也要给统一错误体
            svc.log_request({"ts": now_iso(), "request_id": request_id, "event": "error",
                             "code": "internal_error", "status": 500,
                             "question": (payload.question or "").strip(),
                             "system_mode": payload.system if payload.system is not None else payload.system_mode,
                             "detail": f"{type(exc).__name__}: {exc}"})
            return error_response(500, "internal_error", f"{type(exc).__name__}: {exc}", request_id)

    return app


app = create_app()
