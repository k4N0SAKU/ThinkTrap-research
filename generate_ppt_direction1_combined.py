#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
合并版：方向1 完整汇报（文字 + 表格 + 六张实验图详解）
把方向1汇报稿的文字/表格内容，与 6 张关键数据可视化图按章节穿插合并成一份 PPT。
每个章节渲染完文字后，紧接着插入该章节对应的图页（图 + 详细含义标注）。
"""

import re
import os
import math
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

HERE = os.path.dirname(os.path.abspath(__file__))
MD_PATH = os.path.join(HERE, "方向1_详细汇报稿.md")
OUTPUT_PATH = os.path.join(HERE, "方向1_完整汇报_含图表.pptx")

# 配色
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DARK_BLUE = RGBColor(0x1A, 0x36, 0x5D)
DARK_GRAY = RGBColor(0x33, 0x33, 0x33)
LIGHT_GRAY = RGBColor(0x66, 0x66, 0x66)
RED = RGBColor(0xC5, 0x30, 0x30)
ACCENT_BLUE = RGBColor(0x2B, 0x6C, 0xB0)
LIGHT_BG = RGBColor(0xF0, 0xF4, 0xF8)

FONT = "Microsoft YaHei"

SLIDE_W = 13.333
SLIDE_H = 7.5
MARGIN_X = 0.5
CONTENT_W = 12.3
TITLE_H = 1.0
TOP_TEXT = 1.8     # 文字页内容起始
BOTTOM_LIMIT = 7.1
TOP_FIG = 1.25     # 图页内容起始
CONTENT_H_FIG = 7.05 - TOP_FIG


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
    fill = slide.background.fill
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
# Markdown 解析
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
        stripped = lines[i].strip()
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
    return max(18, int(CONTENT_W * 72 / size_pt))


def est_text_height(text, size_pt, line_scale=1.35):
    cpl = chars_per_line(size_pt)
    lines = 0
    for seg in text.split("\n"):
        lines += max(1, math.ceil(len(seg) / cpl))
    return lines * size_pt * line_scale / 72.0


def block_height(kind, val, size_pt):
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
# 文字/表格渲染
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
    for size in (13, 12, 11, 10.5, 10):
        total = 0.0
        for kind, val in blocks:
            total += block_height(kind, val, size)
        if total <= (BOTTOM_LIMIT - TOP_TEXT):
            return size
    return 10


def render_blocks_on_page(slide, blocks, body_size, start_top=TOP_TEXT):
    cursor = start_top
    idx = 0
    while idx < len(blocks):
        kind, val = blocks[idx]
        h = block_height(kind, val, body_size)
        if cursor + h > BOTTOM_LIMIT and kind != "h3":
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
# 图表渲染（图 + 详细含义）
# ---------------------------------------------------------------------------

FIGURES = {
    "kv_cache_trace_v2.png": {
        "title": "图 1/6  kv_cache_trace_v2.png — 第二轮 v2 四联图",
        "caption": "对应实验：第二轮（MAX_LOADED_MODELS=0，三模型 + 更大 num_ctx）",
        "points": [
            ("左上 · GPU 显存可用/已占用",
             "蓝色阶梯=可用量、红色阶梯=已占用，标注每次 KV Cache 分配事件，顶部 15.8 GiB 上限虚线。显存从 15.1 GiB 一路被压到 6.9 GiB（峰值占用 56%），FIT 把溢出部分 spill 到共享内存，故未打满——呈现「软饱和」。"),
            ("右上 · KV Cache 分配柱状图",
             "按重载事件标注 num_ctx：phi3 从 4096 ctx 的 1.5 GiB 膨胀到 32768 ctx 的 12 GiB（正好 8 倍）。这是「显存被占满」的直接机制。"),
            ("左下 · TTFT 散点",
             "按模型着色，直观展示从基线 0.33s 到 18~35s 的跳变（60~100 倍），即延迟数量级退化。"),
            ("右下 · 成功/失败时间线",
             "全程 100% 成功、无失败——证明本轮是「软性退化」而非崩溃，硬 OOM 尚未触发（留给 v3）。"),
        ],
    },
    "kv_cache_trace_v3.png": {
        "title": "图 2/6  kv_cache_trace_v3.png — 第三轮 v3 四联图",
        "caption": "对应实验：第三轮（MAX_LOADED_MODELS=1，num_ctx 32768→65536，强制打满）",
        "points": [
            ("左上 · GPU 常驻量",
             "按加载事件叠加「权重 + KV」展示：32768 时软饱和（显存占用 92.7%），65536 时 KV 需求超限。"),
            ("右上 · KV Cache 分配",
             "32768 → 12 GiB；65536 → 需约 26.7 GiB，FIT 只能半卸载到 16/33 层，剩余 KV 推 host 侧。"),
            ("左下 · TTFT / 失败",
             "32768 成功但 TTFT 退化至 47.7s；65536 触发硬 OOM → llama-server 崩溃 → HTTP 500。"),
            ("右下 · 结果时间线",
             "完整呈现「软饱和 → 硬 OOM」的临界过程，是整条研究线最关键的一张表。"),
        ],
    },
    "vram_reclaim_curve.png": {
        "title": "图 3/6  vram_reclaim_curve.png — 卸载回落曲线（3 联）",
        "caption": "对应实验：卸载回落实测（进程级 WS 采样，按 PID 每 0.5s）",
        "points": [
            ("三模型各一联",
             "phi3（6037 MB）/ gemma3（6479 MB）/ llama3（9367 MB），每联含 peak 标注与回收状态文字。"),
            ("曲线形态",
             "加载爬升 → 驻留基线 → keep_alive=0 → 卸载请求完成前 WS 保持/缓降 → 进程退出瞬间断崖归零。"),
            ("核心结论",
             "3 个模型在 keep_alive=0 后 5 秒内 WS 全部归零、llama-server 进程退出——「整进程退出」式激进回收，无渐进释放拖尾、无显存泄漏（天然免疫「孤立 KVCache」）。"),
        ],
    },
    "vram_occupancy_line.png": {
        "title": "图 4/6  vram_occupancy_line.png — 显存占用时间线折线图",
        "caption": "对应实验：显存连续采样（421 样本、227 秒全局时间轴）",
        "points": [
            ("三段山峰",
             "连续记录 phi3 → gemma3 → llama3 三次「加载爬升 → 卸载归零」，峰值实测 6055 / 6531 / 9541 MB。"),
            ("系统可用内存镜像",
             "最低降到 889 MB——llama3 驻留峰值时整机只剩不到 1 GB 可用内存。"),
            ("关键含义",
             "攻击影响溢出服务边界、波及宿主机整机，不仅是「服务不足」，已逼近整机不稳定。"),
        ],
    },
    "crash_loop_timeline.png": {
        "title": "图 5/6  crash_loop_timeline.png — 补充实验 A 循环攻击三联图",
        "caption": "对应实验：crash-reload 循环攻击（BASELINE 60s / ATTACK 240s / RECOVERY 60s）",
        "points": [
            ("① 正常用户 TTFT 散点",
             "绿=成功 / 红×=超时，阶段底色标注，呈现 0.5s → 超时(>120s) → 86.5s 的「压制-恢复」全过程。"),
            ("② 内存曲线 + 系统可用内存",
             "攻击期三次 ~118s 加载平台（攻击请求成功独占调度器）、系统可用内存最低 0.2 MB。"),
            ("③ 每 20s 分桶成功率",
             "100% → 0% → 恢复。核心：成功率 100%→0%、攻击请求全返 200（0 次 500）、恢复期首请求延迟 ×173。"),
        ],
    },
    "ctx_threshold_boundary.png": {
        "title": "图 6/6  ctx_threshold_boundary.png — 补充实验 B 阈值边界双联图",
        "caption": "对应实验：num_ctx 失效阈值扫描（phi3 线性+二分，llama3/gemma3 跨模型）",
        "points": [
            ("左图 · phi3 失效边界",
             "TTFT 与 KV 随 num_ctx 线性膨胀，粉红竖带标出硬 OOM 边界（122880 ok / 124928 fail），红叉为 OOM 探测点——KV=0.375 MiB/token、TTFT≈1.25ms×num_ctx 两条线性规律。"),
            ("右图 · 三模型攻击面对比",
             "生效上下文钳制 vs 请求值、KV 总量、TTFT 双轴：llama3 钳到 8192、gemma3 钳到 131072+SWA（免疫）；phi3 暴露最大。"),
            ("核心结论",
             "暴露程度 ≈ 原生上下文上限 × 每 token KV 成本——长原生上下文 + MHA 的模型是最大暴露面。"),
        ],
    },
}

# 章节标题（子串匹配）→ 对应图文件
FIG_MAP = [
    ("六、第二轮", ["kv_cache_trace_v2.png"]),
    ("七、第三轮", ["kv_cache_trace_v3.png"]),
    ("八、卸载回落", ["vram_reclaim_curve.png", "vram_occupancy_line.png"]),
    ("九、补充实验 A", ["crash_loop_timeline.png"]),
    ("十、补充实验 B", ["ctx_threshold_boundary.png"]),
]


def layout(ratio):
    h = CONTENT_H_FIG
    w = h * ratio
    if w > 8.0:
        w = 8.0
        h = 8.0 / ratio
        top = TOP_FIG + (CONTENT_H_FIG - h) / 2
    else:
        top = TOP_FIG
    return w, h, top


def render_figure(fig):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, fig["title"])

    fpath = os.path.join(HERE, fig["file"])
    with Image.open(fpath) as im:
        w0, h0 = im.size
    ratio = w0 / h0
    w_img, h_img, top_img = layout(ratio)

    slide.shapes.add_picture(fpath, Inches(MARGIN_X), Inches(top_img), Inches(w_img), Inches(h_img))

    text_left = MARGIN_X + w_img + 0.35
    text_w = SLIDE_W - text_left - 0.5
    body_size = 13 if text_w >= 6.0 else (12 if text_w >= 4.6 else 11)

    tb = slide.shapes.add_textbox(Inches(text_left), Inches(TOP_FIG), Inches(text_w), Inches(CONTENT_H_FIG))
    tf = tb.text_frame
    tf.word_wrap = True

    p = tf.paragraphs[0]
    add_runs(p, fig["caption"], body_size, LIGHT_GRAY, italic=True)
    p.space_after = Pt(8)

    for head, desc in fig["points"]:
        para = tf.add_paragraph()
        add_runs(para, "■ " + head, body_size, ACCENT_BLUE, bold=True)
        para.space_before = Pt(6)
        para.space_after = Pt(1)
        pd = tf.add_paragraph()
        add_runs(pd, desc, body_size, DARK_GRAY)
        pd.space_after = Pt(6)


def get_figs_for_chapter(title):
    for key, files in FIG_MAP:
        if key in title:
            return [dict(FIGURES[f], file=f) for f in files]
    return []


# ---------------------------------------------------------------------------
# 封面
# ---------------------------------------------------------------------------

def render_cover():
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)

    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(SLIDE_W), Inches(0.08))
    shape.fill.solid()
    shape.fill.fore_color.rgb = DARK_BLUE
    shape.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(1), Inches(2.0), Inches(11.3), Inches(1.6))
    p = tb.text_frame.paragraphs[0]
    p.text = "方向1：KV Cache 显存追踪实验"
    p.font.size = Pt(40)
    p.font.bold = True
    p.font.color.rgb = DARK_BLUE
    p.font.name = FONT
    p.alignment = PP_ALIGN.CENTER

    tb2 = slide.shapes.add_textbox(Inches(1), Inches(3.7), Inches(11.3), Inches(0.8))
    p2 = tb2.text_frame.paragraphs[0]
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
    p3 = tb3.text_frame.paragraphs[0]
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
    render_cover()

    for c_title, blocks in chapters:
        render_chapter(c_title, blocks)
        for fig in get_figs_for_chapter(c_title):
            render_figure(fig)
            print(f"  [图] {fig['file']} -> {c_title}")

    prs.save(OUTPUT_PATH)
    print(f"\nPPT 已生成: {OUTPUT_PATH}")
    print(f"共 {len(prs.slides)} 页")


if __name__ == "__main__":
    main()
