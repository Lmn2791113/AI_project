#!/usr/bin/env python3
"""下载 Mintaka 官方数据文件与官方评价脚本，记录来源、下载日期与 SHA256。

实现要点（对应节点 2 审查 S9）：
  - 3 次指数退避重试（1s/2s/4s），超时计一次失败；
  - 先写 `<name>.part` 再 os.replace，避免中断留下半截文件；
  - 已存在且 SHA256 与既有 manifest 一致则跳过下载（可重复运行）；
  - manifest 记录解析后的 commit（GitHub API main 的 SHA）、HTTP Content-Length、明确许可证名称；
  - 生成 data/raw/mintaka/SHA256SUMS，供 `sha256sum -c` 复核。

产物（docs/plan_spec.md S2.1）：
  data/raw/mintaka/mintaka_{train,dev,test}.json
  data/raw/mintaka/evaluate.py
  data/raw/mintaka/SHA256SUMS
  reports/download_manifest.json

用法（在仓库根目录执行）：python3 src/data/download_mintaka.py
依赖：Python 3.8+ 标准库；无第三方包。网络不可达时脚本报错退出，不会写出不完整文件。
"""

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

REPO = "amazon-science/mintaka"
BASE_URL = f"https://raw.githubusercontent.com/{REPO}/main"
REPO_URL = f"https://github.com/{REPO}"
API_COMMIT_URL = f"https://api.github.com/repos/{REPO}/commits/main"

FILES = [
    ("data/mintaka_train.json", "mintaka_train.json"),
    ("data/mintaka_dev.json", "mintaka_dev.json"),
    ("data/mintaka_test.json", "mintaka_test.json"),
    ("evaluate/evaluate.py", "evaluate.py"),
]

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data", "raw", "mintaka")
REPORTS_DIR = os.path.join(ROOT, "reports")
MANIFEST_PATH = os.path.join(REPORTS_DIR, "download_manifest.json")
MAX_RETRIES = 3
TIMEOUT_S = 300
USER_AGENT = "ai-final-project-mintaka-fetch/1.0 (+course project; contact: none)"


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url, retries=MAX_RETRIES):
    """取字节，失败按 1s/2s/4s 退避重试。返回 (bytes, headers)。"""
    last_err = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                return resp.read(), dict(resp.headers)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as err:
            last_err = err
            if attempt == retries:
                break
            wait = 2 ** (attempt - 1)
            print(f"  请求失败（{err}），{wait}s 后重试 {attempt}/{retries - 1}")
            time.sleep(wait)
    raise RuntimeError(f"下载失败（已重试 {retries} 次）：{url}｜最后错误：{last_err}")


def resolve_commit():
    """取 main 分支当前 commit SHA（只记录，不参与文件判定）。"""
    try:
        data, _ = fetch(API_COMMIT_URL, retries=2)
        return json.loads(data.decode("utf-8")).get("sha")
    except Exception as err:  # 网络/限流失败不应阻断数据下载
        print(f"  未能解析 commit（不影响下载）：{err}")
        return None


def load_previous_manifest():
    """返回 {文件名: 上一次 manifest 条目}，用于跳过已下载且哈希一致的文件。"""
    if not os.path.exists(MANIFEST_PATH):
        return {}
    try:
        with open(MANIFEST_PATH, encoding="utf-8") as f:
            manifest = json.load(f)
        return {item["file"].split("/")[-1]: item for item in manifest.get("files", [])}
    except (json.JSONDecodeError, KeyError):
        return {}


def main():
    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(REPORTS_DIR, exist_ok=True)
    tz = timezone(timedelta(hours=8))
    previous = load_previous_manifest()
    commit = resolve_commit()
    records = []

    for rel, name in FILES:
        url = f"{BASE_URL}/{rel}"
        dest = os.path.join(RAW_DIR, name)
        part = dest + ".part"
        if os.path.exists(dest):
            current = sha256_of(dest)
            prev = previous.get(name) or {}
            if prev.get("sha256") == current:
                print(f"skip（哈希与既有 manifest 一致）：{name}")
                # N6：跳过分支不产生任何新的下载事实——commit 沿用上次记录（可能为 null），
                # http_content_length 置 null（本次没有发生 HTTP 响应），只记本地字节数。
                records.append({
                    "file": f"data/raw/mintaka/{name}",
                    "source_url": url,
                    "repo": REPO_URL,
                    "resolved_commit": prev.get("resolved_commit"),
                    "downloaded_at": prev.get("downloaded_at"),
                    "skipped": True,
                    "note": "本次运行跳过下载：本地文件哈希与既有 manifest 一致，沿用上次记录的来源信息",
                    "bytes": os.path.getsize(dest),
                    "http_content_length": None,
                    "sha256": current,
                    "license": "CC BY 4.0（Mintaka 数据集）；evaluate.py 随仓库发布，沿用仓库许可",
                })
                continue

        payload, headers = fetch(url)
        with open(part, "wb") as f:
            f.write(payload)
        os.replace(part, dest)
        digest = sha256_of(dest)
        records.append({
            "file": f"data/raw/mintaka/{name}",
            "source_url": url,
            "repo": REPO_URL,
            "resolved_commit": commit,
            "downloaded_at": datetime.now(tz).isoformat(timespec="seconds"),
            "skipped": False,
            "bytes": len(payload),
            "http_content_length": headers.get("Content-Length"),
            "sha256": digest,
            "license": "CC BY 4.0（Mintaka 数据集）；evaluate.py 随仓库发布，沿用仓库许可",
        })
        print(f"downloaded {url} -> {name}（{len(payload)} bytes）")

    with open(os.path.join(RAW_DIR, "SHA256SUMS"), "w", encoding="utf-8") as f:
        for item in records:
            f.write(f"{item['sha256']}  {os.path.basename(item['file'])}\n")

    manifest = {
        "dataset": "Mintaka (Sen, Aji & Saffari, COLING 2022)",
        "repo": REPO_URL,
        "branch": "main",
        "head_commit_observed": commit,
        "head_commit_note": "本次运行观察到的 main HEAD；文件实际来源以各条目的 resolved_commit 为准，"
                            "跳过下载的条目沿用上次记录",
        "generated_at": datetime.now(tz).isoformat(timespec="seconds"),
        "generated_by": "src/data/download_mintaka.py",
        "license": "CC BY 4.0",
        "checksum_file": "data/raw/mintaka/SHA256SUMS",
        "files": records,
    }
    text = json.dumps(manifest, ensure_ascii=False, indent=2)
    tmp = MANIFEST_PATH + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, MANIFEST_PATH)
    print(f"manifest -> {MANIFEST_PATH}")
    print(f"checksums -> {os.path.join(RAW_DIR, 'SHA256SUMS')}")


if __name__ == "__main__":
    main()
