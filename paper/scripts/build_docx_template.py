#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在课程模板 docx 本体上改写论文（保留模板页面设置、封面结构、样式族与章节体例）。

做法：
1) 以 `template/模板.docx` 为底稿，保留封面（仅替换文字）与 sectPr（页边距、版心、网格）。
2) 删除模板正文示例段落，按模板样式（Normal (Web) / p6 等）重建正文、图、表、参考文献、附录。
3) 作者信息统一使用占位符 【姓名】【学号】【通讯邮箱】。
"""
import copy
import os
import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TPL = os.path.join(ROOT, "template", "模板.docx")
MD = os.path.join(ROOT, "paper.md")

TITLE = "面向印地语的 Wikidata 检索增强多跳问答系统"
SUBTITLE = "——融合 A* 证据路径搜索与小样本置信度校准"
AUTHOR = "【姓名】"
SID = "【学号】"
MAIL = "【通讯邮箱】"
MAJOR = "【专业】"
ADVISOR = "【指导教师】"
DEG_TITLE = "【职称】"
REPO_URL = "https://github.com/Lmn2791113/AI_project"
SRC_LIST = (
    "项目源代码：" + REPO_URL + "（公开仓库）。目录清单："
    "`configs/`（`node5_smoke.json`、`node7_systems.json`、`node8_full.json`、`node9_test.json`）；"
    "`src/data/`（`download_mintaka.py`、`filter_mintaka.py`、`make_smoke_and_spotcheck.py`）；"
    "`src/snapshot/`（`qlever_client.py`、`fetch_subgraph.py`、`subgraph_query.py`、`verify_snapshot.py`）；"
    "`src/pipeline/`（`astar.py`、`full.py`、`subgraph.py`、`ranking.py`、`evaluate.py`、"
    "`official_metrics.py`、`run_node8.py`、`run_node9.py`）；"
    "`src/api/app.py`；`frontend/streamlit_app.py`；"
    "`scripts/`（`run_node2_pipeline.sh`、`run_node3_snapshot.sh`、`run_node5_smoke.sh`、"
    "`run_node7_dev.sh`、`run_node8_api.sh`、`run_node9_test.sh`、`run_streamlit.sh`）；"
    "`tests/`（`node2_verify.py`、`node5_pipeline_test.py`、`node7_test.py`、`node8_api_test.py`、"
    "`node8_default_b3_verify.py`、`node9_test.py`）；"
    "`assets/fonts/`（`NotoSansDevanagari-Regular.ttf`）。"
)

SONG = "SimSun"   # 宋体（英文名，Word 中显示为宋体；PDF 替换为衬线中文字体）
HEI = "SimHei"    # 黑体
LATIN = "Times New Roman"
DEVA = "Noto Sans Devanagari"

DEVA_RE = re.compile(r"[\u0900-\u097F]")
H1_MAP = {
    "1　绪论": "一、绪论",
    "2　相关工作": "二、相关工作",
    "3　方法": "三、方法",
    "4　实验与结果": "四、实验与结果",
    "5　讨论": "五、讨论",
    "6　结论与展望": "六、结论与展望",
    "附录 A　可复现信息": "附录 A　可复现信息",
}


# ---------------- 底层 ----------------
def style_run(run, east=SONG, size=12, bold=False, italic=False, latin=LATIN):
    run.font.name = latin
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:eastAsia"), east)
    rfonts.set(qn("w:cs"), latin)
    run.font.size = Pt(size)
    run.font.bold = bold
    if italic:
        run.font.italic = True
    run.font.color.rgb = RGBColor(0, 0, 0)


def add_runs(par, text, east=SONG, size=12, base_bold=False):
    text = text.replace("`", "").replace("\\*", "\x00")
    for part in re.split(r"(\*\*.+?\*\*|\*[^*]+\*)", text):
        if not part:
            continue
        bold, italic = base_bold, False
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            part, bold = part[2:-2], True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            part, italic = part[1:-1], True
        buf, is_deva = "", None
        for ch in part:
            cur = bool(DEVA_RE.match(ch))
            if is_deva is None or cur == is_deva:
                buf += ch
                is_deva = cur
            else:
                r = par.add_run(buf.replace("\x00", "*"))
                if is_deva:
                    style_run(r, east=DEVA, size=size, bold=bold, italic=italic, latin=DEVA)
                else:
                    style_run(r, east=east, size=size, bold=bold, italic=italic)
                buf, is_deva = ch, cur
        if buf:
            r = par.add_run(buf.replace("\x00", "*"))
            if is_deva:
                style_run(r, east=DEVA, size=size, bold=bold, italic=italic, latin=DEVA)
            else:
                style_run(r, east=east, size=size, bold=bold, italic=italic)


def set_spacing(par, before=0, after=0, line=None, first_indent=None, left=None, hanging=None):
    pf = par.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if line is not None:
        pf.line_spacing = line
    if first_indent is not None:
        pf.first_line_indent = Pt(first_indent)
    if left is not None:
        pf.left_indent = Pt(left)
    if hanging is not None:
        pf.first_line_indent = Pt(-hanging)


def add_field(par, instr, size=9):
    r1 = par.add_run()
    fb = OxmlElement("w:fldChar")
    fb.set(qn("w:fldCharType"), "begin")
    r1._element.append(fb)
    r2 = par.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = instr
    r2._element.append(it)
    r3 = par.add_run()
    fs = OxmlElement("w:fldChar")
    fs.set(qn("w:fldCharType"), "separate")
    r3._element.append(fs)
    r4 = par.add_run("1")
    style_run(r4, east=SONG, size=size)
    r5 = par.add_run()
    fe = OxmlElement("w:fldChar")
    fe.set(qn("w:fldCharType"), "end")
    r5._element.append(fe)


def cell_shading_white(cell):
    tcpr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), "FFFFFF")
    tcpr.append(shd)


def table_borders(table, top_sz=12, bottom_sz=12):
    borders = OxmlElement("w:tblBorders")
    for edge, sz in (("top", top_sz), ("left", 0), ("bottom", bottom_sz),
                     ("right", 0), ("insideH", 0), ("insideV", 0)):
        el = OxmlElement(f"w:{edge}")
        if sz == 0:
            el.set(qn("w:val"), "nil")
        else:
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "000000")
        borders.append(el)
    table._element.tblPr.append(borders)


def header_row_rule(row):
    for cell in row.cells:
        tcpr = cell._element.get_or_add_tcPr()
        b = OxmlElement("w:tcBorders")
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), "6")
        bottom.set(qn("w:space"), "0")
        bottom.set(qn("w:color"), "000000")
        b.append(bottom)
        tcpr.append(b)


# ---------------- 打开模板 ----------------
doc = Document(TPL)
body = doc.element.body

# 清除模板文档属性中的作者信息（dc:creator / cp:lastModifiedBy 原为模板作者 Jenny）
doc.core_properties.author = ""
doc.core_properties.last_modified_by = ""

# 1) 封面文字替换（保留模板段落与字体：宋体 15pt 字段、黑体 22pt 副标题）
cover_map = {
    "基于语义感知的多标签图像融合方法": TITLE,
    "（模版格式）": SUBTITLE,
    "姓　　名:": None,  # 占位，下面按前缀处理
}
for p in doc.paragraphs:
    t = p.text.strip()
    if t == "基于语义感知的多标签图像融合方法":
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        r0 = p.runs[0]
        r0.text = "面向印地语的 Wikidata"
        r0.font.size = Pt(18)  # 模板 22pt 对 31 字标题会折行溢出，按封面版式归一为 18pt
        r0.add_break()
        r1 = p.add_run("检索增强多跳问答系统")
        r1.font.size = Pt(18)
        r1.font.bold = True
        if r0.font.color is not None and r0.font.color.rgb is not None:
            r1.font.color.rgb = r0.font.color.rgb
    elif t == "（模版格式）":
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        p.runs[0].text = SUBTITLE
        p.runs[0].font.size = Pt(14)
    elif t.startswith("姓") and "名:" in t:
        p.runs[-1].text = p.runs[-1].text  # 保持原 run 结构
        text = "姓    名:       " + AUTHOR
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        p.runs[0].text = text
    elif t.startswith("学") and "号:" in t:
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        p.runs[0].text = "学    号:       " + SID
    elif t.startswith("专") and "业:" in t:
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        p.runs[0].text = "专    业:       " + MAJOR
    elif t.startswith("指导教师"):
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        p.runs[0].text = "指导教师:      " + ADVISOR + "    职称: " + DEG_TITLE
    elif t.startswith("Github网址"):
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        p.runs[0].text = "Github网址："
        # 完整 URL 超出字段行宽：另起一段承载 URL，沿用同一段落属性以对齐字段标签
        url_el = copy.deepcopy(p._element)
        p._element.addnext(url_el)
        url_p = Paragraph(url_el, p._parent)
        for r in url_p.runs[1:]:
            r._element.getparent().remove(r._element)
        url_p.runs[0].text = REPO_URL
    elif t.startswith("拟投期刊"):
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        p.runs[0].text = "拟投期刊：     无"
    elif t.startswith("提交日期"):
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
        p.runs[0].text = "提交日期：      2026 年 12 月 29 日"
        p.runs[0].add_break(WD_BREAK.PAGE)  # 封面固定一页，正文另起页

# 1b) 压缩封面空白段，保证封面一页容纳全部字段
cover_ps = doc.paragraphs
idx_college = next((i for i, p in enumerate(cover_ps) if p.text.strip().startswith("学") and "院:" in p.text), None)
if idx_college:
    removed_blank = 0
    for p in reversed(cover_ps[:idx_college]):
        if removed_blank >= 3:  # 3 段：Github 字段换行后多占一行，需再压缩一段空行
            break
        if not p.text.strip():
            p._element.getparent().remove(p._element)
            removed_blank += 1

# 2) 删除模板正文示例（从正文标题到 sectPr 之前的所有段落），并移除“注意：拟投期刊…”提示行
paras = doc.paragraphs
start = None
for p in paras:
    if p.text.strip() == "基于语义感知的多标签图像的融合方法":
        start = p
        break
removed = 0
if start is not None:
    el = start._element
    while el is not None:
        nxt = el.getnext()
        if el.tag == qn("w:sectPr"):
            break
        el.getparent().remove(el)
        removed += 1
        el = nxt
# 删除封面提示行
for p in list(doc.paragraphs):
    if p.text.strip().startswith("注意：拟投期刊"):
        p._element.getparent().remove(p._element)
        removed += 1

# 3) 页脚页码（模板无页脚；按学术规范补充，封面不显示）
sec = doc.sections[0]
sec.different_first_page_header_footer = True
fp = sec.footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = fp.add_run("第 ")
style_run(r, size=9)
add_field(fp, " PAGE ", size=9)
r = fp.add_run(" 页")
style_run(r, size=9)


# ---------------- 正文写入 ----------------
def para(text="", east=SONG, size=12, bold=False, align=WD_ALIGN_PARAGRAPH.JUSTIFY,
         before=0, after=0, line=1.25, indent=None, left=None, hanging=None,
         keep_next=False, style=None):
    p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    p.alignment = align
    set_spacing(p, before, after, line, indent, left, hanging)
    if keep_next:
        p.paragraph_format.keep_with_next = True
    if text:
        add_runs(p, text, east=east, size=size, base_bold=bold)
    return p


def chapter(text):
    return para(H1_MAP.get(text, text), east=HEI, size=14, bold=True,
                align=WD_ALIGN_PARAGRAPH.LEFT, before=12, after=6, indent=0, keep_next=True)


def section(text):
    return para(text, east=HEI, size=12, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT,
                before=6, after=3, indent=0, keep_next=True)


lines = open(MD, encoding="utf-8").read().splitlines()
refs = [l.strip() for l in lines if l.strip().startswith("[") and l.strip().endswith(".")]
i = 0
skip_refs = False
caption_re = re.compile(r"^表 \d+(\([ab]\))?　")

# 正文标题与作者行（模板结构：标题—作者—摘要—关键字）
para(TITLE, east=HEI, size=18, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, after=6, indent=0, line=1.0)
para(f"{AUTHOR}（通讯作者：{MAIL}）", east=SONG, size=14,
     align=WD_ALIGN_PARAGRAPH.CENTER, after=10, indent=0, line=1.0)

while i < len(lines):
    line = lines[i].rstrip()
    if not line.strip():
        i += 1
        continue

    if line.startswith("# "):
        text = line[2:].strip()
        if text == "参考文献":
            para("参 考 文 献", east=HEI, size=14, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT,
                 before=14, after=6, indent=0, keep_next=True)
            for r_ in refs:
                rp = doc.add_paragraph()
                rp.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                set_spacing(rp, 0, 4, 1.15, left=24, hanging=24)
                add_runs(rp, r_, east=SONG, size=10.5)
            rp = doc.add_paragraph()
            rp.alignment = WD_ALIGN_PARAGRAPH.LEFT
            set_spacing(rp, 6, 0, 1.15, left=24, hanging=24)
            add_runs(rp, SRC_LIST, east=SONG, size=10.5)
            skip_refs = True
            i += 1
            continue
        if text == "摘要":
            para("摘  要", east=HEI, size=12, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT,
                 before=6, after=3, indent=0, keep_next=True)
        elif text == "Abstract":
            para("Abstract", east=HEI, size=12, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT,
                 before=10, after=3, indent=0, keep_next=True)
        else:
            skip_refs = False
            chapter(text)
        i += 1
        continue

    if line.startswith("## "):
        section(line[3:].strip())
        i += 1
        continue

    if line.startswith("### "):
        section(line[4:].strip())
        i += 1
        continue

    if skip_refs:
        if line.startswith("["):
            refs.append(line.strip())
        elif line.startswith("|") or line.startswith("!["):
            pass
        i += 1
        continue

    m = re.match(r"^!\[(.+?)\]\((.+?)\)$", line)
    if m:
        alt, path = m.group(1), m.group(2)
        img = os.path.join(ROOT, path)
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_spacing(p, 6, 3, 1.0, 0)
        if "fig5" in path:
            width = Cm(9.5)
        elif "fig4" in path:
            width = Cm(14.6)  # 矩阵图放大到版心宽，保证单元格数值可读
        else:
            width = Cm(14.0)
        p.add_run().add_picture(img, width=width)
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_spacing(cap, 0, 10, 1.2, 0)
        add_runs(cap, alt, east=SONG, size=10.5)
        i += 1
        continue

    if caption_re.match(line):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_spacing(p, 8, 3, 1.2, 0)
        p.paragraph_format.keep_with_next = True
        add_runs(p, line, east=SONG, size=10.5)
        i += 1
        continue

    if line.startswith("|"):
        block = []
        while i < len(lines) and lines[i].startswith("|"):
            block.append(lines[i])
            i += 1
        rows, right = [], []
        for idx, raw in enumerate(block):
            cells = [c.strip() for c in raw.strip().strip("|").split("|")]
            if idx == 1 and all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                right = [c.endswith(":") for c in cells]
                continue
            rows.append(cells)
        ncols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=ncols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.style = doc.styles["Normal Table"] if "Normal Table" in [s.name for s in doc.styles] else None
        table_borders(table)
        for ri, row in enumerate(rows):
            for ci in range(ncols):
                cell = table.cell(ri, ci)
                cell.text = ""
                cp = cell.paragraphs[0]
                cp.paragraph_format.space_before = Pt(1.5)
                cp.paragraph_format.space_after = Pt(1.5)
                cp.paragraph_format.line_spacing = 1.0
                cp.paragraph_format.first_line_indent = Pt(0)
                val = row[ci] if ci < len(row) else ""
                is_num = ri > 0 and ci < len(right) and right[ci]
                cp.alignment = WD_ALIGN_PARAGRAPH.CENTER if (ri == 0 or not is_num) else WD_ALIGN_PARAGRAPH.RIGHT
                add_runs(cp, val, east=SONG, size=8.5 if (ncols >= 8 or ncols == 2) else 9, base_bold=(ri == 0))
                cell_shading_white(cell)
        # 行内禁止跨页拆分；按内容长度分配列宽（模板无表格样式，保持可用性）
        def disp_len(t):
            return sum(1.0 if DEVA_RE.match(c) or ord(c) > 127 else 0.62 for c in t)
        ncol_w = [max(disp_len(r[ci]) if ci < len(r) else 0 for r in rows) for ci in range(ncols)]
        ncol_w = [max(4.0, w) + 1.1 for w in ncol_w]
        avail = 14.6
        widths = [avail * w / sum(ncol_w) for w in ncol_w]
        for ri in range(len(rows)):
            trpr = table.rows[ri]._tr.get_or_add_trPr()
            cs = OxmlElement("w:cantSplit")
            cs.set(qn("w:val"), "true")
            trpr.append(cs)
        table.autofit = False
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        table._element.tblPr.append(layout)
        for ci in range(ncols):
            table.columns[ci].width = Cm(widths[ci])
            for ri in range(len(rows)):
                table.cell(ri, ci).width = Cm(widths[ci])
        trpr = table.rows[0]._tr.get_or_add_trPr()
        el = OxmlElement("w:tblHeader")
        el.set(qn("w:val"), "true")
        trpr.append(el)
        header_row_rule(table.rows[0])
        para("", indent=0, line=1.0, after=0)
        continue

    if line.startswith("- "):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        set_spacing(p, 0, 0, 1.25, left=24, hanging=12)
        add_runs(p, "· " + line[2:].strip(), east=SONG, size=12)
        i += 1
        continue

    para(line.strip(), east=SONG, size=12, indent=24, line=1.25)
    i += 1

out = os.path.join(ROOT, "【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.docx")
doc.save(out)
print("wrote", out, "| removed template paragraphs:", removed, "| refs:", len(refs))
