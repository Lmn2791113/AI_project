#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 paper.md 排成课程论文 Word（含封面、声明、页眉页脚、三线表、图题）。

- 版式：A4；上下 2.54 cm、左 3.0 cm、右 2.54 cm；正文小四（12 pt）1.5 倍行距、首行缩进 2 字符。
- 表格：白底、无底纹、三线表（顶/底 1.5 pt、表头下 0.75 pt、无竖线）。
- 作者信息一律使用占位符 【姓名】【学号】【通讯邮箱】，不含任何真实身份。
"""
import os
import re

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MD = os.path.join(ROOT, "paper.md")

TITLE = "面向印地语的 Wikidata 检索增强多跳问答系统"
SUBTITLE = "——融合 A* 证据路径搜索与小样本置信度校准"
AUTHOR = "【姓名】"
SID = "【学号】"
MAIL = "【通讯邮箱】"

SERIF_CJK = "Noto Serif CJK SC"
SANS_CJK = "Noto Sans CJK SC"
LATIN = "Times New Roman"
DEVA = "Noto Sans Devanagari"

DEVA_RE = re.compile(r"[\u0900-\u097F]")


# ---------------- 底层工具 ----------------
def set_run_fonts(run, cjk=SERIF_CJK, latin=LATIN, size=None, bold=None, italic=False):
    run.font.name = latin
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:eastAsia"), cjk)
    rfonts.set(qn("w:cs"), latin)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic:
        run.font.italic = True
    run.font.color.rgb = RGBColor(0, 0, 0)


def add_text_runs(par, text, size=12, cjk=SERIF_CJK, base_bold=False):
    """按 **粗体** 切分，并对天城文片段单独设字体。"""
    # 去掉行内代码反引号（保留文本，避免等宽字体破坏排版）
    text = text.replace("`", "")
    text = text.replace("\\*", "\x00")  # 保护 LaTeX 风格的 A* 等，避免被当作强调
    parts = re.split(r"(\*\*.+?\*\*|\*[^*]+\*)", text)
    for part in parts:
        if not part:
            continue
        bold = base_bold
        italic = False
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            part = part[2:-2]
            bold = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            part = part[1:-1]
            italic = True
        # 天城文切分
        buf, is_deva = "", None
        for ch in part:
            cur = bool(DEVA_RE.match(ch))
            if is_deva is None or cur == is_deva:
                buf += ch
                is_deva = cur
            else:
                r = par.add_run(buf.replace("\x00", "*"))
                set_run_fonts(r, cjk=DEVA if is_deva else cjk, latin=DEVA if is_deva else LATIN,
                              size=size, bold=bold, italic=italic)
                buf, is_deva = ch, cur
        if buf:
            r = par.add_run(buf.replace("\x00", "*"))
            set_run_fonts(r, cjk=DEVA if is_deva else cjk, latin=DEVA if is_deva else LATIN,
                          size=size, bold=bold, italic=italic)


def set_paragraph_spacing(par, before=0, after=0, line=1.5, first_indent=None):
    pf = par.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = line
    if first_indent is not None:
        pf.first_line_indent = Pt(first_indent)


def add_field(par, instr):
    r = par.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r._element.append(fld_begin)
    r2 = par.add_run()
    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = instr
    r2._element.append(instr_el)
    r3 = par.add_run()
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r3._element.append(fld_sep)
    r4 = par.add_run("1")
    r5 = par.add_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r5._element.append(fld_end)
    for r_ in (r4,):
        set_run_fonts(r_, size=10.5)


def paragraph_bottom_border(par, sz=6):
    ppr = par._element.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(sz))
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "000000")
    pbdr.append(bottom)
    ppr.append(pbdr)


def set_cell_shading_none(cell):
    tcpr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), "FFFFFF")
    tcpr.append(shd)


def set_table_borders(table, top_sz=12, header_sz=6, bottom_sz=12):
    tbl = table._element
    tblpr = tbl.tblPr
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
    tblpr.append(borders)


def set_header_row_border(row):
    for cell in row.cells:
        tcpr = cell._element.get_or_add_tcPr()
        borders = OxmlElement("w:tcBorders")
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), "6")
        bottom.set(qn("w:space"), "0")
        bottom.set(qn("w:color"), "000000")
        borders.append(bottom)
        tcpr.append(borders)


def mark_header_row(row):
    trpr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trpr.append(el)


# ---------------- 文档与样式 ----------------
doc = Document()

sec = doc.sections[0]
sec.page_width = Cm(21.0)
sec.page_height = Cm(29.7)
sec.top_margin = Cm(2.54)
sec.bottom_margin = Cm(2.54)
sec.left_margin = Cm(3.0)
sec.right_margin = Cm(2.54)
sec.header_distance = Cm(1.5)
sec.footer_distance = Cm(1.5)
# 封面不显示页眉页脚
sec.different_first_page_header_footer = True

normal = doc.styles["Normal"]
normal.font.name = LATIN
normal.font.size = Pt(12)
normal.element.rPr.rFonts.set(qn("w:eastAsia"), SERIF_CJK)
normal.paragraph_format.line_spacing = 1.5
normal.paragraph_format.space_before = Pt(0)
normal.paragraph_format.space_after = Pt(0)

# 页眉
header = sec.header
hp = header.paragraphs[0]
hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
hp.paragraph_format.space_after = Pt(0)
hr = hp.add_run(f"{SID}　{AUTHOR}　　面向印地语的 Wikidata 检索增强多跳问答系统")
set_run_fonts(hr, size=9)
paragraph_bottom_border(hp, sz=4)

# 页脚：第 X 页
footer = sec.footer
fp = footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
r_pre = fp.add_run("第 ")
set_run_fonts(r_pre, size=10.5)
add_field(fp, " PAGE ")
r_post = fp.add_run(" 页")
set_run_fonts(r_post, size=10.5)


def para(text="", size=12, cjk=SERIF_CJK, align=WD_ALIGN_PARAGRAPH.JUSTIFY,
         before=0, after=0, line=1.5, indent=24, bold=False):
    p = doc.add_paragraph()
    p.alignment = align
    set_paragraph_spacing(p, before, after, line, indent)
    if text:
        add_text_runs(p, text, size=size, cjk=cjk, base_bold=bold)
    return p


# ---------------- 封面 ----------------
for _ in range(4):
    para("", indent=0)
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("课 程 论 文")
set_run_fonts(r, cjk=SANS_CJK, size=26, bold=True)
set_paragraph_spacing(p, 0, 36, 1.5, 0)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run(TITLE)
set_run_fonts(r, cjk=SANS_CJK, size=20, bold=True)
set_paragraph_spacing(p, 0, 6, 1.5, 0)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run(SUBTITLE)
set_run_fonts(r, cjk=SANS_CJK, size=14, bold=False)
set_paragraph_spacing(p, 0, 60, 1.5, 0)

for label, value in (("姓　　名", AUTHOR), ("学　　号", SID), ("通讯邮箱", MAIL)):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = p.add_run(f"{label}：")
    set_run_fonts(r1, size=14)
    r2 = p.add_run(value)
    set_run_fonts(r2, size=14)
    r2.font.underline = True
    set_paragraph_spacing(p, 0, 12, 1.5, 0)

for _ in range(3):
    para("", indent=0)
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("2026 年 12 月")
set_run_fonts(r, size=14)
set_paragraph_spacing(p, 0, 0, 1.5, 0)

doc.add_page_break()

# ---------------- 独创性声明 ----------------
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("独 创 性 声 明")
set_run_fonts(r, cjk=SANS_CJK, size=16, bold=True)
set_paragraph_spacing(p, 0, 18, 1.5, 0)

para("本人声明：所呈交的课程论文是在教师指导下独立完成的研究成果。文中引用他人已经发表或未发表的成果、"
     "数据、观点等，均已明确注明出处；文中所有实验数据、图表与结论均来自本人可复现的运行产物，"
     "未使用任何虚构、篡改或未经核实的数据。")
para("本论文使用的作者信息为占位符（【姓名】、【学号】、【通讯邮箱】），提交前由本人统一替换为真实信息；"
     "除作者信息外，论文正文、图表、参考文献的内容不因替换而改变。")

para("", indent=0)
para("", indent=0)
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
r = p.add_run(f"作者签名：{AUTHOR}　　　　　")
set_run_fonts(r, size=12)
set_paragraph_spacing(p, 0, 6, 1.5, 0)
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
r = p.add_run("日期：2026 年 12 月　　　")
set_run_fonts(r, size=12)
set_paragraph_spacing(p, 0, 0, 1.5, 0)

doc.add_page_break()

# ---------------- 正文解析 ----------------
lines = open(MD, encoding="utf-8").read().splitlines()
i = 0
caption_re = re.compile(r"^表 \d+(\([ab]\))?　")
first_chapter = True

while i < len(lines):
    line = lines[i].rstrip()
    if not line.strip():
        i += 1
        continue

    # 一级标题（章）
    if line.startswith("# "):
        text = line[2:].strip().replace("\\*", "*")
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(text)
        set_run_fonts(r, cjk=SANS_CJK, size=16, bold=True)
        set_paragraph_spacing(p, 18 if not first_chapter else 0, 12, 1.5, 0)
        p.paragraph_format.keep_with_next = True
        first_chapter = False
        i += 1
        continue

    # 二级标题
    if line.startswith("## "):
        text = line[3:].strip().replace("\\*", "*")
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(text)
        set_run_fonts(r, cjk=SANS_CJK, size=14, bold=True)
        set_paragraph_spacing(p, 12, 6, 1.5, 0)
        p.paragraph_format.keep_with_next = True
        i += 1
        continue

    # 三级标题
    if line.startswith("### "):
        text = line[4:].strip().replace("\\*", "*")
        p = doc.add_paragraph()
        r = p.add_run(text)
        set_run_fonts(r, cjk=SANS_CJK, size=12, bold=True)
        set_paragraph_spacing(p, 6, 3, 1.5, 0)
        p.paragraph_format.keep_with_next = True
        i += 1
        continue

    # 图片
    m = re.match(r"^!\[(.+?)\]\((.+?)\)$", line)
    if m:
        alt, path = m.group(1), m.group(2)
        img = os.path.join(ROOT, path)
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_paragraph_spacing(p, 6, 3, 1.0, 0)
        run = p.add_run()
        width = Cm(14.0)
        if "fig5" in path:
            width = Cm(9.0)
        run.add_picture(img, width=width)
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_paragraph_spacing(cap, 0, 10, 1.2, 0)
        add_text_runs(cap, alt, size=10.5, cjk=SANS_CJK)
        i += 1
        continue

    # 表题
    if caption_re.match(line):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_text_runs(p, line, size=10.5, cjk=SANS_CJK)
        set_paragraph_spacing(p, 8, 3, 1.2, 0)
        p.paragraph_format.keep_with_next = True
        i += 1
        continue

    # 表格
    if line.startswith("|"):
        block = []
        while i < len(lines) and lines[i].startswith("|"):
            block.append(lines[i])
            i += 1
        rows = []
        align_right = []
        for idx, raw in enumerate(block):
            cells = [c.strip() for c in raw.strip().strip("|").split("|")]
            if idx == 1 and all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                align_right = [c.endswith(":") for c in cells]
                continue
            rows.append(cells)
        ncols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=ncols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = True
        set_table_borders(table)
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
                is_num = ri > 0 and ci < len(align_right) and align_right[ci]
                cp.alignment = WD_ALIGN_PARAGRAPH.CENTER if (ri == 0 or not is_num) else WD_ALIGN_PARAGRAPH.RIGHT
                add_text_runs(cp, val, size=9, cjk=SERIF_CJK, base_bold=(ri == 0))
                set_cell_shading_none(cell)
        mark_header_row(table.rows[0])
        set_header_row_border(table.rows[0])
        para("", indent=0, line=1.0, after=0)
        continue

    # 列表
    if line.startswith("- "):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        set_paragraph_spacing(p, 0, 0, 1.5, 0)
        p.paragraph_format.left_indent = Pt(24)
        p.paragraph_format.first_line_indent = Pt(-12)
        add_text_runs(p, "· " + line[2:].strip(), size=12)
        i += 1
        continue

    # 普通段落
    para(line.strip(), size=12)
    i += 1

out_docx = os.path.join(ROOT, "【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.docx")
doc.save(out_docx)
print("wrote", out_docx)
