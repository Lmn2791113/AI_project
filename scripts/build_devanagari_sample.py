#!/usr/bin/env python3
"""节点 3 源无关准备：天城文字体落地 + 天城文 PDF 样例（一页 20 条 dev 问题）+ 字体嵌入校验。

不做任何 Wikidata 请求，不写 data/snapshot/，不改动 processed 数据与 results/table1_stats.*。

流程：
  1) 下载 Noto Sans Devanagari（OFL-1.1）到 assets/fonts/，记录来源 URL、版本、SHA256；
  2) 安装到用户字体目录并刷新 fontconfig；
  3) 用 Chromium（headless）渲染含 20 条 dev 印地语问题的 HTML → results/devanagari_sample.pdf；
  4) pdffonts 校验 emb 列是否 yes；pdftoppm 转 PNG 供人工目检；
  5) 全部信息写入 reports/font_manifest.json。

用法（在仓库根目录执行）：python3 scripts/build_devanagari_sample.py
依赖：curl 之外无关；运行时需要 chromium / pdffonts / pdftoppm / fc-scan（本环境已具备），
      Python 侧仅用标准库。
"""

import hashlib
import html
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(ROOT, "assets", "fonts")
RESULTS_DIR = os.path.join(ROOT, "results")
REPORTS_DIR = os.path.join(ROOT, "reports")
SMOKE_PATH = os.path.join(ROOT, "data", "smoke", "dev_smoke20.jsonl")

FONT_RELEASE_TAG = "NotoSansDevanagari-v2.006"
FONT_ZIP_URL = (f"https://github.com/notofonts/devanagari/releases/download/"
                f"{FONT_RELEASE_TAG}/{FONT_RELEASE_TAG}.zip")
FONT_URL = ("https://raw.githubusercontent.com/google/fonts/main/ofl/notosansdevanagari/"
            "NotoSansDevanagari%5Bwdth%2Cwght%5D.ttf")
LICENSE_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/notosansdevanagari/OFL.txt"
FONT_FILE = "NotoSansDevanagari-Regular.ttf"
FONT_FAMILY = "Noto Sans Devanagari"

PDF_PATH = os.path.join(RESULTS_DIR, "devanagari_sample.pdf")
PNG_PATH = os.path.join(RESULTS_DIR, "devanagari_sample.png")
MANIFEST_PATH = os.path.join(REPORTS_DIR, "font_manifest.json")
FONT_SOURCE_PATH = os.path.join(ASSETS_DIR, "font_source.json")
HTML_PATH = os.path.join(tempfile.gettempdir(), "devanagari_sample.html")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url, dest):
    subprocess.run(["curl", "-fsSL", "--max-time", "120", "-o", dest, url], check=True)
    return os.path.getsize(dest)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def font_version(path):
    """fc-scan 读 fontversion / family / style；失败返回 None。"""
    out = run(["fc-scan", "--format", "%{family}|%{style}|%{fontversion}", path])
    if out.returncode != 0 or not out.stdout.strip():
        return None
    family, style, version = (out.stdout.split("|") + ["", "", ""])[:3]
    return {"family": family, "style": style, "fontversion_raw": version}


def install_font(src):
    """安装到用户字体目录并刷新缓存，供 Chromium/LibreOffice 按家族名解析。"""
    user_font_dir = os.path.expanduser("~/.local/share/fonts")
    os.makedirs(user_font_dir, exist_ok=True)
    # 清掉旧的可变字体副本，避免同族名冲突
    for stale in ("NotoSansDevanagari-VariableFont_wdth_wght.ttf",):
        stale_path = os.path.join(user_font_dir, stale)
        if os.path.exists(stale_path):
            os.remove(stale_path)
    dest = os.path.join(user_font_dir, os.path.basename(src))
    shutil.copyfile(src, dest)
    run(["fc-cache", "-f", user_font_dir])
    match = run(["fc-match", FONT_FAMILY])
    return dest, match.stdout.strip()


def fetch_static_font(dest):
    """从 notofonts 发布 zip 中取出 Regular 静态字重（TrueType 嵌入比可变字体更稳），
    并把 zip 来源与哈希写入 sidecar，供后续复跑时保留溯源信息。"""
    zip_path = os.path.join(tempfile.gettempdir(), "NotoSansDevanagari.zip")
    download(FONT_ZIP_URL, zip_path)
    import zipfile
    with zipfile.ZipFile(zip_path) as zf:
        candidates = [n for n in zf.namelist()
                      if os.path.basename(n) == FONT_FILE and n.lower().endswith(".ttf")]
        if not candidates:
            raise SystemExit("发布包中未找到 NotoSansDevanagari-Regular.ttf")
        hinted = [n for n in candidates if "/hinted/" in n]
        member = (hinted or candidates)[0]
        with zf.open(member) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)
    info = {
        "zip_url": FONT_ZIP_URL,
        "zip_sha256": sha256_of(zip_path),
        "member": member,
        "downloaded_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
    }
    with open(FONT_SOURCE_PATH, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    return info


def build_html(records):
    rows = []
    for i, rec in enumerate(records, 1):
        rows.append(
            "<div class='row'>"
            f"<div class='idx'>{i:02d}</div>"
            "<div class='body'>"
            f"<div class='hi'>{html.escape(rec['question_hi'])}</div>"
            f"<div class='meta'>{rec['qid']} · {html.escape(rec['question_en'] or '')}</div>"
            "</div></div>"
        )
    body = "\n".join(rows)
    return f"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="utf-8">
<title>Devanagari rendering sample</title>
<style>
  @page {{ size: A4; margin: 12mm 12mm 10mm 12mm; }}
  html, body {{ margin: 0; padding: 0; }}
  body {{ font-family: 'DejaVu Sans', '{FONT_FAMILY}', sans-serif; color: #111; }}
  h1 {{ font-size: 13pt; margin: 0 0 2mm 0; font-weight: 600; }}
  .sub {{ font-size: 7.5pt; color: #555; margin-bottom: 3mm; line-height: 1.4; }}
  .row {{ display: flex; gap: 2mm; border-bottom: 0.3pt solid #ddd; padding: 1.1mm 0; }}
  .idx {{ font-size: 7pt; color: #888; width: 6mm; flex: none; padding-top: 0.6mm; }}
  .hi {{ font-size: 10pt; line-height: 1.5; }}
  .meta {{ font-size: 6.5pt; color: #666; line-height: 1.3; margin-top: 0.4mm; }}
</style></head>
<body>
  <h1>Mintaka Devanagari Rendering Sample (Hindi, hi)</h1>
  <div class="sub">Font: {FONT_FAMILY} {FONT_RELEASE_TAG} (OFL-1.1) · Content: 20 dev questions from
  data/smoke/dev_smoke20.jsonl · Renderer: Chrome headless print-to-pdf · See reports/font_manifest.json</div>
  {body}
</body></html>
"""


def find_chrome():
    """优先用真实二进制；/usr/local/bin/chromium 是只接受 URL 的托管包装脚本，不能用 --print-to-pdf。"""
    for path in ("/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
                 "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        if os.path.exists(path):
            probe = run([path, "--version"])
            if probe.returncode == 0 and "Chrome" in probe.stdout + probe.stderr:
                return path
    return shutil.which("google-chrome-stable") or shutil.which("google-chrome")


def main():
    for d in (ASSETS_DIR, RESULTS_DIR, REPORTS_DIR):
        os.makedirs(d, exist_ok=True)
    tz = timezone(timedelta(hours=8))

    font_path = os.path.join(ASSETS_DIR, FONT_FILE)
    source_info = {}
    if not os.path.exists(font_path):
        try:
            source_info = fetch_static_font(font_path)
            print(f"静态字重已落地（{os.path.getsize(font_path)} bytes）")
        except Exception as err:      # 发布包不可用时退回可变字体
            print(f"静态字重获取失败（{err}），改用 google/fonts 可变字体")
            size = download(FONT_URL, font_path)
            source_info = {"zip_url": None, "fallback_url": FONT_URL}
            print(f"downloaded variable font（{size} bytes）")
    else:
        print("font 已存在，跳过下载")
        if os.path.exists(FONT_SOURCE_PATH):
            with open(FONT_SOURCE_PATH, encoding="utf-8") as f:
                source_info = json.load(f)
        else:                      # 无 sidecar 时补一次下载以取得完整溯源
            source_info = fetch_static_font(font_path)

    license_path = os.path.join(ASSETS_DIR, "NotoSansDevanagari-OFL.txt")
    if not os.path.exists(license_path):
        download(LICENSE_URL, license_path)

    installed_to, fc_match = install_font(font_path)

    with open(SMOKE_PATH, encoding="utf-8") as f:
        records = [json.loads(line) for line in f]
    if len(records) != 20:
        raise SystemExit(f"冒烟集条数 {len(records)} != 20，请先运行 "
                         "src/data/make_smoke_and_spotcheck.py")

    with open(HTML_PATH, "w", encoding="utf-8") as f:
        f.write(build_html(records))

    chromium = find_chrome()
    if not chromium:
        raise SystemExit("未找到可用的 Chrome/Chromium 可执行文件，无法渲染 PDF")
    render = run([chromium, "--headless=new", "--no-sandbox", "--disable-gpu",
                  "--disable-lcd-text", "--no-pdf-header-footer",
                  f"--user-data-dir={os.path.join(tempfile.gettempdir(), 'chrome-pdf-profile')}",
                  f"--print-to-pdf={PDF_PATH}", f"file://{HTML_PATH}"])
    if not os.path.exists(PDF_PATH):
        raise SystemExit(f"PDF 未生成：{render.stderr[-800:]}")
    print(f"pdf -> {PDF_PATH}（{os.path.getsize(PDF_PATH)} bytes）")

    fonts_out = run(["pdffonts", PDF_PATH])
    font_lines = fonts_out.stdout.strip().splitlines()
    rows = []
    for line in font_lines[2:]:
        parts = line.split()
        if len(parts) >= 5:
            rows.append({"name": parts[0], "emb": parts[-4] if len(parts) >= 7 else parts[3],
                         "raw": line})
    noto_rows = [r for r in rows if "Devanagari" in r["name"]]
    embedded = bool(noto_rows) and all(r["emb"] == "yes" for r in noto_rows)
    if not embedded:
        raise SystemExit("字体嵌入校验失败：\n" + fonts_out.stdout)

    run(["pdftoppm", "-r", "120", "-png", "-singlefile", PDF_PATH, PNG_PATH.rsplit(".", 1)[0]])

    page_count = None
    info = run(["pdfinfo", PDF_PATH])
    if info.returncode == 0:
        for line in info.stdout.splitlines():
            if line.startswith("Pages:"):
                page_count = int(line.split()[1])
    if page_count is not None and page_count != 1:
        raise SystemExit(f"PDF 页数 {page_count} != 1")

    chromium_version = run([chromium, "--version"]).stdout.strip()
    version_info = font_version(font_path) or {}
    manifest = {
        "purpose": "节点 3 天城文渲染验收（计划书 §3.6 第 3 条、plan_spec S6-3）",
        "generated_at": datetime.now(tz).isoformat(timespec="seconds"),
        "generated_by": "scripts/build_devanagari_sample.py",
        "font": {
            "family": FONT_FAMILY,
            "file": f"assets/fonts/{FONT_FILE}",
            "source_url": FONT_ZIP_URL,
            "source_detail": source_info,
            "release_tag": FONT_RELEASE_TAG,
            "license": "SIL Open Font License 1.1",
            "license_url": LICENSE_URL,
            "license_file": "assets/fonts/NotoSansDevanagari-OFL.txt",
            "bytes": os.path.getsize(font_path),
            "sha256": sha256_of(font_path),
            "version": version_info,
            "installed_to": installed_to,
            "fc_match": fc_match,
        },
        "renderer": {
            "engine": "chromium --headless=new --print-to-pdf",
            "binary": chromium,
            "version": chromium_version,
            "html_source": HTML_PATH,
        },
        "output": {
            "pdf": "results/devanagari_sample.pdf",
            "pdf_bytes": os.path.getsize(PDF_PATH),
            "pdf_sha256": sha256_of(PDF_PATH),
            "pages": page_count,
            "png": "results/devanagari_sample.png",
            "png_sha256": sha256_of(PNG_PATH) if os.path.exists(PNG_PATH) else None,
            "content": "data/smoke/dev_smoke20.jsonl 的 20 条 dev 印地语问题（含 qid 与英文对照）",
        },
        "pdffonts": {
            "embedded": embedded,
            "raw": fonts_out.stdout.strip().splitlines(),
        },
        "note": "本文件只做字体整形与嵌入验收；未发起任何 Wikidata 请求，未写 data/snapshot/。",
    }
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(fonts_out.stdout)
    print(f"embedded={embedded} pages={page_count}")
    print(f"-> {MANIFEST_PATH}")


if __name__ == "__main__":
    main()
