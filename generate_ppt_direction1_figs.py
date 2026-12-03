#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成「方向1 实验图表详解」汇报 PPT
把方向1的 6 张关键数据可视化图逐页放入，并在右侧详细标注每张图的含义。
风格：白底 + 深蓝标题栏 + 浅蓝子标题（与方向1汇报PPT一致）。
"""

import os
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

HERE = os.path.dirname(os.path.abspath(__file__))
OUTPUT_PATH = os.path.join(HERE, "方向1_实验图表详解_汇报PPT.pptx")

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
TITLE_H = 1.0
TOP = 1.25
CONTENT_H = 7.05 - TOP  # 内容区可用高度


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
    parts = text.split("**")
    for i, part in enumerate(parts):
        if not part:
            continue
        run = paragraph.add_run()
        run.text = part
        set_run_font(run, size, color, bold or (i % 2 == 1), italic)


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


def add_cover():
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(SLIDE_W), Inches(0.08))
    shape.fill.solid()
    shape.fill.fore_color.rgb = DARK_BLUE
    shape.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(1), Inches(2.1), Inches(11.3), Inches(1.5))
    p = tb.text_frame.paragraphs[0]
    p.text = "方向1 实验图表详解"
    p.font.size = Pt(40)
    p.font.bold = True
    p.font.color.rgb = DARK_BLUE
    p.font.name = FONT
    p.alignment = PP_ALIGN.CENTER

    tb2 = slide.shapes.add_textbox(Inches(1), Inches(3.7), Inches(11.3), Inches(0.8))
    p2 = tb2.text_frame.paragraphs[0]
    p2.text = "六张关键数据可视化图的逐张含义说明"
    p2.font.size = Pt(22)
    p2.font.color.rgb = ACCENT_BLUE
    p2.font.name = FONT
    p2.alignment = PP_ALIGN.CENTER

    shape2 = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4.6), Inches(4.9), Inches(4.1), Inches(0.04))
    shape2.fill.solid()
    shape2.fill.fore_color.rgb = RED
    shape2.line.fill.background()

    tb3 = slide.shapes.add_textbox(Inches(1), Inches(5.3), Inches(11.3), Inches(0.6))
    p3 = tb3.text_frame.paragraphs[0]
    p3.text = "LLM 服务系统架构层 DoS 攻击研究 · 方向1"
    p3.font.size = Pt(16)
    p3.font.color.rgb = LIGHT_GRAY
    p3.font.name = FONT
    p3.alignment = PP_ALIGN.CENTER


# ---------------------------------------------------------------------------
# 图数据：每张图的文件名、编号标题、逐子图/要点含义
# ---------------------------------------------------------------------------

FIGURES = [
    {
        "file": "kv_cache_trace_v2.png",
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
    {
        "file": "kv_cache_trace_v3.png",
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
    {
        "file": "vram_reclaim_curve.png",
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
    {
        "file": "vram_occupancy_line.png",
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
    {
        "file": "crash_loop_timeline.png",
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
    {
        "file": "ctx_threshold_boundary.png",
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
]


def layout(ratio):
    """计算图片尺寸与位置（图左文字右），返回 (w, h, top)。"""
    h = CONTENT_H
    w = h * ratio
    if w > 8.0:
        w = 8.0
        h = 8.0 / ratio
        top = TOP + (CONTENT_H - h) / 2
    else:
        top = TOP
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

    # 图片
    slide.shapes.add_picture(fpath, Inches(MARGIN_X), Inches(top_img), Inches(w_img), Inches(h_img))

    # 右侧文字区
    text_left = MARGIN_X + w_img + 0.35
    text_w = SLIDE_W - text_left - 0.5
    body_size = 13 if text_w >= 6.0 else (12 if text_w >= 4.6 else 11)

    # 说明标注
    tb = slide.shapes.add_textbox(Inches(text_left), Inches(TOP), Inches(text_w), Inches(CONTENT_H))
    tf = tb.text_frame
    tf.word_wrap = True

    # 图注（对应实验）
    p = tf.paragraphs[0]
    add_runs(p, fig["caption"], body_size, LIGHT_GRAY, italic=True)
    p.space_after = Pt(8)

    # 逐条含义
    for i, (head, desc) in enumerate(fig["points"]):
        para = tf.add_paragraph()
        add_runs(para, "■ " + head, body_size, ACCENT_BLUE, bold=True)
        para.space_before = Pt(6)
        para.space_after = Pt(1)
        pd = tf.add_paragraph()
        add_runs(pd, desc, body_size, DARK_GRAY)
        pd.space_after = Pt(6)


def main():
    global prs
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)

    add_cover()
    for fig in FIGURES:
        render_figure(fig)
        print("已生成:", fig["file"])

    prs.save(OUTPUT_PATH)
    print(f"\nPPT 已生成: {OUTPUT_PATH}")
    print(f"共 {len(prs.slides)} 页")


if __name__ == "__main__":
    main()
