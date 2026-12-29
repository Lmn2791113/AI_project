#!/usr/bin/env python3
"""QLever HTTP 客户端：限流、指数退避重试、固定 UA、连接/读取分离超时、逐次请求日志。

约束出处（docs/plan_spec.md S3.2、计划书 §5.5）：
  - QPS <= 1：相邻请求起始间隔 >= 1.0s（本模块硬性 sleep，实测 >= 1.0s）
  - 重试：指数退避最多 3 次，等待 1s / 2s / 4s + 抖动
  - User-Agent：固定字符串，含项目名与联系方式占位，不含个人信息与 token
  - 超时：连接 10s、读取 60s；超时计一次失败
  - 失败样本不静默丢弃，由调用方写 failed_{split}.jsonl

额外保护（本环境实测得到，不改变上表口径）：
  QLever 公共实例对单 IP 有 "30s 查询时间 / 60s" 的预算，超预算返回 429。
  因此除 1.0s 最小间隔外，再做滚动 60s 查询时间预算（默认 18s，留余量），
  并在收到 429 时做全局冷却（默认 15s）。冷却属于客户端自我节流，不是重试次数。

日志：每行一个 JSON（data/snapshot/fetch_log.jsonl），记录 ts_start / ts_end，
便于事后抽样核验请求间隔。

依赖：Python 3.9+ 标准库。
"""

import http.client
import json
import os
import random
import socket
import ssl
import time
import hashlib
from collections import deque
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode, urlparse

# ---- 端点与请求参数（plan_spec S3.2 / S4）----
# 计划书与规格登记的是 qlever.cs.uni-freiburg.de；实测该地址对 /api/wikidata 返回 308
# 永久重定向到 qlever.dev（同一 QLever 服务、同一索引），且重定向链路 TLS 握手不稳定，
# 故抓取直接请求最终地址，manifest 中同时登记两者。
ENDPOINT = "https://qlever.dev/api/wikidata"
ENDPOINT_SPEC = "https://qlever.cs.uni-freiburg.de/api/wikidata"
USER_AGENT = "hi-wikidata-multihop-qa/0.1 (AI course project; contact: project-owner@example.invalid)"
MIN_INTERVAL_S = 1.0            # QPS <= 1
CONNECT_TIMEOUT_S = 10          # 连接 10s
READ_TIMEOUT_S = 60             # 读取 60s
MAX_RETRIES = 3                 # 最多重试 3 次
BACKOFF_S = (1.0, 2.0, 4.0)     # 1s / 2s / 4s + 抖动
BACKOFF_JITTER_S = 0.5
BUDGET_WINDOW_S = 60.0          # 服务端预算窗口
BUDGET_MAX_QUERY_S = 26.0       # 窗口内允许累计的请求耗时（服务端上限 30s/60s 记的是其自身
                                # 查询时间，通常 0.3s 级；此处按请求墙钟时间保守估，留余量）
COOLDOWN_429_S = 15.0           # 收到 429 后的全局冷却

CST = timezone(timedelta(hours=8))   # 项目统一时区 Asia/Shanghai


def now_iso():
    """ISO 8601 带时区（plan_spec S2.1 时间戳格式）。"""
    return datetime.now(CST).isoformat(timespec="milliseconds")


def from_ts(ts):
    """epoch 秒 → 项目时区 ISO 8601（用于把日志时间戳转成文档口径）。"""
    return datetime.fromtimestamp(ts, CST).isoformat(timespec="milliseconds")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


class Response:
    """一次成功/失败请求的结果。"""

    __slots__ = ("ok", "status", "text", "sha256", "latency_ms", "attempts",
                 "bytes", "error", "fetched_at", "query_time_ms", "url_chars")

    def __init__(self, ok, status, text, sha256, latency_ms, attempts, nbytes,
                 error, fetched_at, query_time_ms, url_chars):
        self.ok = ok
        self.status = status
        self.text = text
        self.sha256 = sha256
        self.latency_ms = latency_ms
        self.attempts = attempts
        self.bytes = nbytes
        self.error = error
        self.fetched_at = fetched_at
        self.query_time_ms = query_time_ms
        self.url_chars = url_chars


class QleverClient:
    """带节流与退避的 QLever SPARQL 客户端。"""

    def __init__(self, log_path=None, endpoint=ENDPOINT, user_agent=USER_AGENT,
                 min_interval_s=MIN_INTERVAL_S, budget_max_query_s=BUDGET_MAX_QUERY_S,
                 dry_run=False, verbose=True):
        self.endpoint = endpoint
        self.user_agent = user_agent
        self.min_interval_s = min_interval_s
        self.budget_max_query_s = budget_max_query_s
        self.dry_run = dry_run
        self.verbose = verbose
        self.log_path = log_path
        self._last_start = 0.0
        self._budget = deque()          # (ts_end, query_time_s)
        self._cooldown_until = 0.0
        self.stats = {"requests": 0, "attempts": 0, "failures": 0, "http_429": 0,
                      "retries": 0, "bytes": 0, "query_time_ms": 0}
        if self.log_path:
            os.makedirs(os.path.dirname(self.log_path), exist_ok=True)

    # ---- 日志 ----
    def _log(self, rec):
        if not self.log_path:
            return
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # ---- 节流 ----
    def _pace(self):
        """保证相邻请求起始间隔 >= min_interval_s，且滚动窗口查询耗时不超过预算。"""
        waited = 0.0
        now = time.time()
        if now < self._cooldown_until:
            w = self._cooldown_until - now
            time.sleep(w)
            waited += w
            now = time.time()
        gap = now - self._last_start
        if gap < self.min_interval_s:
            w = self.min_interval_s - gap
            time.sleep(w)
            waited += w
        # 滚动预算：窗口内累计查询时间超过上限则等待最早的记录滑出窗口
        while True:
            now = time.time()
            while self._budget and now - self._budget[0][0] > BUDGET_WINDOW_S:
                self._budget.popleft()
            used = sum(q for _, q in self._budget)
            if used + 0.5 <= self.budget_max_query_s:
                break
            oldest = self._budget[0][0]
            w = max(0.2, BUDGET_WINDOW_S - (now - oldest) + 0.05)
            time.sleep(w)
            waited += w
        self._last_start = time.time()
        return waited

    def _url(self, query):
        return f"{self.endpoint}?{urlencode({'query': query})}"

    # ---- 单次 HTTP ----
    def _http_get(self, path, accept):
        """返回 (status, body_bytes, latency_ms, error)。连接/读取超时分开设置。

        本环境出网走 HTTP 代理（https_proxy 指向本地 127.0.0.1），故 https 请求按
        CONNECT 隧道方式建立：连接超时 10s 作用于代理连接，读取超时 60s 作用于隧道内读取。
        """
        parsed = urlparse(self.endpoint)
        proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
        t0 = time.time()
        conn = None
        try:
            ctx = ssl.create_default_context()
            if proxy and parsed.scheme == "https":
                p = urlparse(proxy)
                conn = http.client.HTTPSConnection(p.hostname, p.port or 80,
                                                   timeout=CONNECT_TIMEOUT_S, context=ctx)
                conn.set_tunnel(parsed.hostname, parsed.port or 443)
            elif parsed.scheme == "https":
                conn = http.client.HTTPSConnection(parsed.hostname, parsed.port or 443,
                                                   timeout=CONNECT_TIMEOUT_S, context=ctx)
            else:
                conn = http.client.HTTPConnection(parsed.hostname, parsed.port or 80,
                                                  timeout=CONNECT_TIMEOUT_S)
            conn.request("GET", path, headers={"Accept": accept,
                                               "User-Agent": self.user_agent,
                                               "Connection": "close"})
            if conn.sock is not None:
                conn.sock.settimeout(READ_TIMEOUT_S)
            resp = conn.getresponse()
            body = resp.read()
            return resp.status, body, int((time.time() - t0) * 1000), None
        except (socket.timeout, TimeoutError) as e:
            return 0, b"", int((time.time() - t0) * 1000), f"timeout: {e}"
        except (http.client.HTTPException, OSError, ssl.SSLError) as e:
            return 0, b"", int((time.time() - t0) * 1000), f"network: {type(e).__name__}: {e}"
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def select(self, query, accept="text/tab-separated-values", kind="sparql", label=""):
        """执行一次 SELECT。失败（超时/网络/5xx/429 用尽重试）返回 ok=False。"""
        if self.dry_run:
            return Response(False, 0, "", "", 0, 0, 0, "dry_run", now_iso(), 0, len(self._url(query)))
        path_with_query = self._url(query)
        attempt = 0
        while True:
            waited = self._pace()
            ts_start = time.time()
            self.stats["attempts"] += 1
            status, body, latency_ms, error = self._http_get(path_with_query, accept)
            ts_end = time.time()
            self._budget.append((ts_end, latency_ms / 1000.0))
            self.stats["bytes"] += len(body)
            self.stats["query_time_ms"] += latency_ms
            qsha = sha256_bytes(query.encode("utf-8"))
            bsha = sha256_bytes(body) if body else ""
            ok = (status == 200)
            rec = {"ts_start": round(ts_start, 3), "ts_end": round(ts_end, 3),
                   "kind": kind, "label": label, "http_status": status,
                   "attempt": attempt, "latency_ms": latency_ms,
                   "bytes": len(body), "response_sha256": bsha,
                   "query_sha256": qsha, "url_chars": len(path_with_query) + len(self.endpoint),
                   "rate_wait_ms": int(waited * 1000), "error": error,
                   "endpoint": self.endpoint, "user_agent": self.user_agent}
            self._log(rec)
            if self.verbose:
                print(f"  [qlever] {kind}/{label} status={status} {latency_ms}ms "
                      f"{len(body)}B attempt={attempt + 1}", flush=True)
            if ok:
                self.stats["requests"] += 1
                return Response(True, status, body.decode("utf-8", "replace"), bsha,
                                latency_ms, attempt + 1, len(body), None, now_iso(), latency_ms,
                                len(path_with_query) + len(self.endpoint))
            # 失败：分类后可重试
            retryable = status == 0 or status == 429 or 500 <= status < 600
            if status == 429:
                self.stats["http_429"] += 1
                self._cooldown_until = max(self._cooldown_until, time.time() + COOLDOWN_429_S)
            if not retryable or attempt >= MAX_RETRIES:
                self.stats["failures"] += 1
                return Response(False, status, body.decode("utf-8", "replace"), bsha,
                                latency_ms, attempt + 1, len(body), error or f"http_{status}",
                                now_iso(), latency_ms, len(path_with_query) + len(self.endpoint))
            jit = random.uniform(0, BACKOFF_JITTER_S)
            time.sleep(BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)] + jit)
            attempt += 1
            self.stats["retries"] += 1

    def get_json(self, cmd):
        """取 QLever 索引统计（?cmd=stats），用于 manifest 的 index_id / index_observed_at。"""
        path = f"{self.endpoint}?cmd={cmd}"
        waited = self._pace()
        ts_start = time.time()
        status, body, latency_ms, error = self._http_get(path, "application/json")
        ts_end = time.time()
        self._budget.append((ts_end, latency_ms / 1000.0))
        self._log({"ts_start": round(ts_start, 3), "ts_end": round(ts_end, 3),
                   "kind": "index_stats", "label": cmd, "http_status": status,
                   "attempt": 0, "latency_ms": latency_ms, "bytes": len(body),
                   "response_sha256": sha256_bytes(body) if body else "",
                   "query_sha256": "", "url_chars": len(path),
                   "rate_wait_ms": int(waited * 1000), "error": error,
                   "endpoint": self.endpoint, "user_agent": self.user_agent})
        if status != 200:
            return None
        try:
            return json.loads(body.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            return None
