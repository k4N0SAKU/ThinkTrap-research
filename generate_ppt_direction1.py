#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自动生成「方向1：KV Cache 显存追踪实验」详细汇报 PPT
数据源：方向1_详细汇报稿.md
规则：汇报稿的每一个大标题（## 章节）生成一页（内容超长时自动续页），
      内容完整铺上去（含表格），精确估算高度避免重叠/溢出。
风格与 generate_ppt.py 一致：白底 + 深蓝标题栏 + 浅蓝子标题。
"""

import re
import os
import math
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

HERE = os.path.dirname(os.path.abspath(__file__))
MD_PATH = os.path.join(HERE, "方向1_详细汇报稿.md")
OUTPUT_PATH = os.path.join(HERE, "方向1_KV_Cache显存追踪实验_汇报PPT.pptx")

# 配色
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DARK_BLUE = RGBColor(0x1A, 0x36, 0x5D)
DARK_GRAY = RGBColor(0x33, 0x33, 0x33)
LIGHT_GRAY = RGBColor(0x66, 0x66, 0x66)
RED = RGBColor(0xC5, 0x30, 0x30)
ACCENT_BLUE = RGBColor(0x2B, 0x6C, 0xB0)
LIGHT_BG = RGBColor(0xF0, 0xF4, 0xF8)

FONT = "Microsoft YaHei"

# 版式常量（英寸）
SLIDE_W = 13.333
SLIDE_H = 7.5
MARGIN_X = 0.5
CONTENT_W = 12.3
TITLE_H = 1.0
TOP = 1.8
BOTTOM_LIMIT = 7.1  # 超过则续页


def set_run_font(run, size, color=DARK_GRAY, bold=False, italic=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    run.font.name = FONT
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn('a:ea'))
    if ea is None:
        ea = rPr.makeelement(qn('a:ea'), {})
        rPr.append(ea)
    ea.set('typeface', FONT)


def add_runs(paragraph, text, size, color=DARK_GRAY, bold=False, italic=False):
    parts = re.split(r"(\*\*.*?\*\*)", text)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run()
            run.text = part[2:-2]
            set_run_font(run, size, color, True, italic)
        else:
            run = paragraph.add_run()
            run.text = part
            set_run_font(run, size, color, bold, italic)


def add_white_bg(slide):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = WHITE


def add_title_bar(slide, text):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(SLIDE_W), Inches(TITLE_H)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = DARK_BLUE
    shape.line.fill.background()
    tf = shape.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(22)
    p.font.color.rgb = WHITE
    p.font.bold = True
    p.font.name = FONT
    p.alignment = PP_ALIGN.LEFT
    tf.margin_left = Inches(0.5)
    tf.margin_right = Inches(0.3)
    tf.margin_top = Inches(0)
    tf.margin_bottom = Inches(0)
    return shape


# ---------------------------------------------------------------------------
# Markdown 解析（与上一版一致）
# ---------------------------------------------------------------------------

def parse_md(path):
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")

    title = None
    chapters = []
    current_title = None
    current_blocks = []

    def flush():
        nonlocal current_title, current_blocks
        if current_title is not None:
            chapters.append((current_title, current_blocks))
        current_title = None
        current_blocks = []

    i, n = 0, len(lines)
    while i < n:
        line = lines[i].rstrip()
        stripped = line.strip()

        if stripped.startswith("# ") and not stripped.startswith("## "):
            title = stripped[2:].strip()
            i += 1
            continue
        if stripped.startswith("## "):
            flush()
            current_title = stripped[3:].strip()
            i += 1
            continue
        if stripped.startswith("### "):
            current_blocks.append(("h3", stripped[4:].strip()))
            i += 1
            continue
        if stripped.startswith("> "):
            current_blocks.append(("quote", stripped[2:].strip()))
            i += 1
            continue
        if stripped.startswith("|"):
            table_lines = []
            while i < n and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            current_blocks.append(("table", parse_table(table_lines)))
            continue
        if stripped.startswith(("- ", "* ")):
            items = []
            while i < n and lines[i].strip().startswith(("- ", "* ")):
                items.append(lines[i].strip()[2:].strip())
                i += 1
            current_blocks.append(("ul", items))
            continue
        m = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if m:
            items = []
            while i < n:
                mm = re.match(r"^(\d+)\.\s+(.*)$", lines[i].strip())
                if not mm:
                    break
                items.append((mm.group(1), mm.group(2).strip()))
                i += 1
            current_blocks.append(("ol", items))
            continue
        if stripped == "" or set(stripped) <= set("-= "):
            i += 1
            continue
        para_lines = [stripped]
        i += 1
        while i < n:
            s = lines[i].strip()
            if s == "" or s.startswith(("#", ">", "|", "- ", "* ")) or re.match(r"^\d+\.\s", s):
                break
            para_lines.append(s)
            i += 1
        current_blocks.append(("p", " ".join(para_lines)))
        continue

    flush()
    return title, chapters


def parse_table(table_lines):
    def split_cells(line):
        s = line.strip()
        if s.startswith("|"):
            s = s[1:]
        if s.endswith("|"):
            s = s[:-1]
        return [c.strip() for c in s.split("|")]

    headers = split_cells(table_lines[0])
    rows = []
    for ln in table_lines[1:]:
        cells = split_cells(ln)
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    return headers, rows


# ---------------------------------------------------------------------------
# 高度估算
# ---------------------------------------------------------------------------

def chars_per_line(size_pt):
    # 全角字符宽度 ≈ 字号；可用宽度 CONTENT_W(英寸) * 72
    return max(18, int(CONTENT_W * 72 / size_pt))


def est_text_height(text, size_pt, line_scale=1.35):
    cpl = chars_per_line(size_pt)
    lines = 0
    for seg in text.split("\n"):
        lines += max(1, math.ceil(len(seg) / cpl))
    return lines * size_pt * line_scale / 72.0


def block_height(kind, val, size_pt):
    """估算一个内容块占用的高度（英寸）"""
    if kind == "h3":
        return 0.42
    if kind == "quote":
        return est_text_height(val, size_pt, 1.3) + 0.08
    if kind == "p":
        return est_text_height(val, size_pt) + 0.12
    if kind == "ul":
        return sum(est_text_height("• " + it, size_pt, 1.28) + 0.03 for it in val)
    if kind == "ol":
        return sum(est_text_height(n + ". " + it, size_pt, 1.28) + 0.03 for n, it in val)
    if kind == "table":
        headers, rows = val
        n_cols = len(headers)
        tsize = 10 if n_cols >= 5 else 11
        # 单元格实际宽度 = 总宽 ÷ 列数，据此估算每格换行高度
        col_w_in = CONTENT_W / n_cols
        cpl = max(6, int(col_w_in * 72 / tsize))
        row_h = 0
        for r in [headers] + rows:
            worst = 0.0
            for c in r:
                lines = max(1, math.ceil(len(c) / cpl))
                worst = max(worst, lines * tsize * 1.22 / 72.0)
            row_h += max(0.3, worst + 0.06)
        return row_h + 0.15
    return 0.3


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------

def fill_cell(cell, text, size, color, bold=False):
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    add_runs(p, text, size, color, bold)


def render_table(slide, headers, rows, top, font_size):
    n_rows = len(rows) + 1
    n_cols = len(headers)
    total_w = CONTENT_W
    widths = [total_w / n_cols] * n_cols
    gf = slide.shapes.add_table(
        n_rows, n_cols, Inches(MARGIN_X), Inches(top), Inches(total_w), Inches(0.4 * n_rows)
    )
    table = gf.table
    for j, w in enumerate(widths):
        table.columns[j].width = Inches(w)
    # 表头
    for j, h in enumerate(headers):
        cell = table.cell(0, j)
        fill_cell(cell, h, font_size, WHITE, bold=True)
        cell.fill.solid()
        cell.fill.fore_color.rgb = DARK_BLUE
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_top = Emu(0)
        cell.margin_bottom = Emu(0)
        cell.margin_left = Emu(18288)
        cell.margin_right = Emu(18288)
    # 数据行
    for i, row in enumerate(rows):
        for j in range(n_cols):
            cell = table.cell(i + 1, j)
            val = row[j] if j < len(row) else ""
            fill_cell(cell, val, font_size, DARK_GRAY)
            cell.fill.solid()
            cell.fill.fore_color.rgb = LIGHT_BG if i % 2 == 0 else WHITE
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_top = Emu(0)
            cell.margin_bottom = Emu(0)
            cell.margin_left = Emu(18288)
            cell.margin_right = Emu(18288)


def pick_body_size(blocks):
    """根据内容总量选择尽可能大的正文字号（保证不溢出的前提下）"""
    for size in (13, 12, 11, 10.5, 10):
        total = 0.0
        for kind, val in blocks:
            total += block_height(kind, val, size)
        if total <= (BOTTOM_LIMIT - TOP):
            return size
    return 10


def render_blocks_on_page(slide, blocks, body_size, start_top=TOP):
    """把块渲染到一页，返回未渲染完的剩余块（超页时）。"""
    cursor = start_top
    idx = 0
    while idx < len(blocks):
        kind, val = blocks[idx]
        h = block_height(kind, val, body_size)
        if cursor + h > BOTTOM_LIMIT and kind != "h3":
            # 超页：剩余块交给续页
            break
        if kind == "h3":
            tb = slide.shapes.add_textbox(Inches(MARGIN_X), Inches(cursor), Inches(CONTENT_W), Inches(0.4))
            tf = tb.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            add_runs(p, val, 15, ACCENT_BLUE, bold=True)
        elif kind == "quote":
            tb = slide.shapes.add_textbox(Inches(MARGIN_X), Inches(cursor), Inches(CONTENT_W), Inches(h))
            tf = tb.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            add_runs(p, val, body_size, LIGHT_GRAY, italic=True)
        elif kind == "p":
            tb = slide.shapes.add_textbox(Inches(MARGIN_X), Inches(cursor), Inches(CONTENT_W), Inches(h))
            tf = tb.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            add_runs(p, val, body_size, DARK_GRAY)
        elif kind == "ul":
            tb = slide.shapes.add_textbox(Inches(MARGIN_X), Inches(cursor), Inches(CONTENT_W), Inches(h))
            tf = tb.text_frame
            tf.word_wrap = True
            for k, item in enumerate(val):
                p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                add_runs(p, "• " + item, body_size, DARK_GRAY)
                p.space_after = Pt(3)
        elif kind == "ol":
            tb = slide.shapes.add_textbox(Inches(MARGIN_X), Inches(cursor), Inches(CONTENT_W), Inches(h))
            tf = tb.text_frame
            tf.word_wrap = True
            for k, (num, item) in enumerate(val):
                p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                add_runs(p, num + ". " + item, body_size, DARK_GRAY)
                p.space_after = Pt(3)
        elif kind == "table":
            headers, rows = val
            tsize = 10 if len(headers) >= 5 else 11
            render_table(slide, headers, rows, cursor, tsize)
        cursor += h + 0.14
        idx += 1
    return blocks[idx:]


def render_chapter(title, blocks):
    body_size = pick_body_size(blocks)
    remaining = blocks
    page = 0
    while remaining:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        add_white_bg(slide)
        bar_title = title if page == 0 else title + "（续）"
        add_title_bar(slide, bar_title)
        remaining = render_blocks_on_page(slide, remaining, body_size)
        page += 1


# ---------------------------------------------------------------------------
# 封面
# ---------------------------------------------------------------------------

def render_cover(title):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)

    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(SLIDE_W), Inches(0.08))
    shape.fill.solid()
    shape.fill.fore_color.rgb = DARK_BLUE
    shape.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(1), Inches(2.0), Inches(11.3), Inches(1.6))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = "方向1：KV Cache 显存追踪实验"
    p.font.size = Pt(40)
    p.font.bold = True
    p.font.color.rgb = DARK_BLUE
    p.font.name = FONT
    p.alignment = PP_ALIGN.CENTER

    tb2 = slide.shapes.add_textbox(Inches(1), Inches(3.7), Inches(11.3), Inches(0.8))
    tf2 = tb2.text_frame
    tf2.word_wrap = True
    p2 = tf2.paragraphs[0]
    p2.text = "真实环境验证 · 从软饱和到硬 OOM 的完整边界测绘"
    p2.font.size = Pt(22)
    p2.font.color.rgb = ACCENT_BLUE
    p2.font.name = FONT
    p2.alignment = PP_ALIGN.CENTER

    shape2 = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4.6), Inches(4.8), Inches(4.1), Inches(0.04))
    shape2.fill.solid()
    shape2.fill.fore_color.rgb = RED
    shape2.line.fill.background()

    tb3 = slide.shapes.add_textbox(Inches(1), Inches(5.2), Inches(11.3), Inches(0.6))
    tf3 = tb3.text_frame
    tf3.word_wrap = True
    p3 = tf3.paragraphs[0]
    p3.text = "LLM 服务系统架构层 DoS 攻击研究 · 方向1"
    p3.font.size = Pt(16)
    p3.font.color.rgb = LIGHT_GRAY
    p3.font.name = FONT
    p3.alignment = PP_ALIGN.CENTER


def main():
    global prs
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)

    title, chapters = parse_md(MD_PATH)
    print(f"解析到 {len(chapters)} 个章节")

    render_cover(title)
    print("  [封面]")

    for idx, (c_title, blocks) in enumerate(chapters, 1):
        render_chapter(c_title, blocks)
        print(f"  [{idx}/{len(chapters)}] {c_title}")

    prs.save(OUTPUT_PATH)
    print(f"\nPPT 已生成: {OUTPUT_PATH}")
    print(f"共 {len(prs.slides)} 页")


if __name__ == "__main__":
    main()
