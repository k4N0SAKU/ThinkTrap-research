#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自动生成 LLM服务系统架构层DoS攻击研究 答辩PPT
白色背景，简洁专业风格，包含汇报稿全部文字内容
"""

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
import os

# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------

OUTPUT_PATH = os.path.join(os.path.dirname(__file__), "LLM服务系统架构层DoS攻击研究_答辩PPT.pptx")

# 颜色
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DARK_BLUE = RGBColor(0x1A, 0x36, 0x5D)
DARK_GRAY = RGBColor(0x33, 0x33, 0x33)
LIGHT_GRAY = RGBColor(0x66, 0x66, 0x66)
RED = RGBColor(0xC5, 0x30, 0x30)
ACCENT_BLUE = RGBColor(0x2B, 0x6C, 0xB0)
LIGHT_BG = RGBColor(0xF0, 0xF4, 0xF8)

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------

def add_white_bg(slide):
    """添加白色背景"""
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = WHITE


def add_title_bar(slide, text, y=Inches(0), h=Inches(0.9)):
    """添加深蓝色标题栏"""
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0), y, SLIDE_W, h
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = DARK_BLUE
    shape.line.fill.background()

    tf = shape.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(28)
    p.font.color.rgb = WHITE
    p.font.bold = True
    p.alignment = PP_ALIGN.LEFT
    tf.margin_left = Inches(0.5)
    tf.margin_top = Inches(0.1)
    return shape


def add_subtitle(slide, text, y=Inches(1.0), h=Inches(0.5)):
    """添加副标题"""
    txBox = slide.shapes.add_textbox(Inches(0.5), y, Inches(12.3), h)
    tf = txBox.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(20)
    p.font.color.rgb = ACCENT_BLUE
    p.font.bold = True
    return txBox


def add_body(slide, text, x=Inches(0.5), y=Inches(1.5), w=Inches(12.3), h=Inches(5.5), font_size=Pt(14)):
    """添加正文文本框"""
    txBox = slide.shapes.add_textbox(x, y, w, h)
    tf = txBox.text_frame
    tf.word_wrap = True

    lines = text.strip().split("\n")
    for i, line in enumerate(lines):
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.text = line
        p.font.size = font_size
        p.font.color.rgb = DARK_GRAY
        p.space_after = Pt(4)
        p.space_before = Pt(2)
    return txBox


def add_bullet_list(slide, items, x=Inches(0.5), y=Inches(1.5), w=Inches(12.3), h=Inches(5.5), font_size=Pt(14)):
    """添加项目符号列表"""
    txBox = slide.shapes.add_textbox(x, y, w, h)
    tf = txBox.text_frame
    tf.word_wrap = True

    for i, item in enumerate(items):
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.text = item
        p.font.size = font_size
        p.font.color.rgb = DARK_GRAY
        p.space_after = Pt(6)
        p.space_before = Pt(3)
        p.level = 0
    return txBox


def add_table_slide(slide, title, headers, rows, y_start=Inches(1.5)):
    """添加表格"""
    add_title_bar(slide, title)

    num_rows = len(rows) + 1
    num_cols = len(headers)
    table_w = min(Inches(12.3), Inches(num_cols * 2.5))
    table_h = Inches(min(5.0, num_rows * 0.5))

    table_shape = slide.shapes.add_table(
        num_rows, num_cols,
        Inches(0.5), y_start, table_w, table_h
    )
    table = table_shape.table

    # 表头
    for j, h in enumerate(headers):
        cell = table.cell(0, j)
        cell.text = h
        for paragraph in cell.text_frame.paragraphs:
            paragraph.font.size = Pt(13)
            paragraph.font.bold = True
            paragraph.font.color.rgb = WHITE
        cell.fill.solid()
        cell.fill.fore_color.rgb = DARK_BLUE

    # 数据行
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            cell = table.cell(i + 1, j)
            cell.text = str(val)
            for paragraph in cell.text_frame.paragraphs:
                paragraph.font.size = Pt(12)
                paragraph.font.color.rgb = DARK_GRAY
            if i % 2 == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = LIGHT_BG
            else:
                cell.fill.solid()
                cell.fill.fore_color.rgb = WHITE

    return table_shape


# ---------------------------------------------------------------------------
# 幻灯片内容
# ---------------------------------------------------------------------------

def slide_01_cover():
    """第1页：封面"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # 空白布局
    add_white_bg(slide)

    # 顶部装饰线
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, Inches(0.08))
    shape.fill.solid()
    shape.fill.fore_color.rgb = DARK_BLUE
    shape.line.fill.background()

    # 标题
    txBox = slide.shapes.add_textbox(Inches(1), Inches(2.0), Inches(11.3), Inches(1.5))
    tf = txBox.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = "LLM服务系统架构层DoS攻击研究"
    p.font.size = Pt(40)
    p.font.color.rgb = DARK_BLUE
    p.font.bold = True
    p.alignment = PP_ALIGN.CENTER

    # 副标题
    txBox2 = slide.shapes.add_textbox(Inches(1), Inches(3.5), Inches(11.3), Inches(1.0))
    tf2 = txBox2.text_frame
    tf2.word_wrap = True
    p2 = tf2.paragraphs[0]
    p2.text = "从模型切换风暴到机制损坏型攻击"
    p2.font.size = Pt(24)
    p2.font.color.rgb = ACCENT_BLUE
    p2.alignment = PP_ALIGN.CENTER

    # 底部装饰线
    shape2 = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4), Inches(4.8), Inches(5.3), Inches(0.04))
    shape2.fill.solid()
    shape2.fill.fore_color.rgb = RED
    shape2.line.fill.background()

    # 汇报人
    txBox3 = slide.shapes.add_textbox(Inches(1), Inches(5.2), Inches(11.3), Inches(1.0))
    tf3 = txBox3.text_frame
    tf3.word_wrap = True
    p3 = tf3.paragraphs[0]
    p3.text = "汇报人：XXX"
    p3.font.size = Pt(18)
    p3.font.color.rgb = LIGHT_GRAY
    p3.alignment = PP_ALIGN.CENTER


def slide_02_opening():
    """第2页：开场"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "开场")

    text = """各位老师好，我是本次研究的汇报人。我今天汇报的题目是《LLM服务系统架构层DoS攻击研究：从模型切换风暴到机制损坏型攻击》。

本次研究历时较长，从最初的一篇论文精读出发，经历了攻击方向探索、真实云API验证、自建环境深度量化、组合攻击设计、本地真机测试等多个阶段，最终形成了一套完整的攻防分析框架。下面我将按照研究的时间线，详细汇报我们所做的每一项工作。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(16))


def slide_03_stage1_start():
    """第3页：第一阶段 论文精读 — 研究起点"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第一阶段：论文精读与原理学习 — 研究起点")

    text = """我们的研究始于一篇2026年发表的论文——《Rethinking Latency Denial-of-Service: Attacking the LLM Serving Framework, Not the Model》。这篇论文提出了一个颠覆性的观点：传统的、针对模型本身的延迟攻击在现代LLM服务框架中效果不佳，攻击者应该把目标转向系统架构层。

为了深入理解这篇论文，我首先对论文进行了逐段精读。论文的核心贡献是提出了Fill and Squeeze（F&S）攻击策略。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_04_traditional_fail():
    """第4页：传统攻击为什么失败"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "传统攻击为什么失败？")

    text = """过去的研究试图让模型生成超长输出来消耗资源，但现代LLM服务框架使用了"连续批处理"技术。这项技术的核心思想是动态调度——在模型推理的每一步，如果有请求完成，就立即从等待队列中取出新请求加入。

这意味着一个攻击者的长请求虽然会占用一个调度槽位更久，但不会阻塞其他正常请求。攻击造成的延迟主要反映在攻击者自己身上，这就是论文所说的"逻辑隔离"。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_05_fs_attack():
    """第5页：Fill and Squeeze两步走"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "Fill and Squeeze 两步走战术")

    text = """第一阶段是Fill（填充）。攻击者发送高强度提示，诱导模型生成极长的输出序列。随着生成过程进行，每个请求的KV缓存线性增长，占满"全局KV缓存块队列"，系统显存预算迅速见底。一旦显存触及饱和点，调度器的准入控制机制启动，拒绝接纳任何新请求，正常用户的TTFT（首包时间）从毫秒级变成秒级。

第二阶段是Squeeze（挤压）。当系统被Fill推到饱和边缘后，攻击者改变策略，发送低强度提示。这些请求生成的序列较短，但刚好把系统推过临界点。系统检测到内存不足，触发抢占机制，强制暂停某个请求。然后由于刚才暂停的请求释放了空间，调度器又接纳新请求，系统陷入"抢占-恢复"的循环，所有用户的TPOT（每输出token时间）显著增加。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_06_itl_sidechannel():
    """第6页：黑盒攻击与ITL侧信道"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "黑盒攻击与ITL侧信道")

    text = """论文还解决了黑盒攻击的问题。攻击者通常没有系统内部权限，不知道当前的内存使用情况。论文发现了一个侧信道——ITL（词元间延迟）。正常请求的ITL与系统全局的内存使用情况有强相关性，因为解码阶段是内存带宽受限的。

攻击者可以发送探针请求，测量其ITL，从而推断出系统当前的内存负载。论文还提出了分层提示策略，将提示分为高强度、中强度、低强度三层，形成闭环反馈控制。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_07_section5_detail():
    """第7页：结合论文原文细读第5节"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "结合论文原文细读第5节")

    text = """为了彻底吃透论文的技术内核，我结合论文原文第5节进行了逐字逐句的讲解。第5节是整篇论文技术含量最高的部分，详细描述了攻击策略的设计。

论文首先带我们重新审视vLLM调度器。调度器维护一个WAITING队列和一个RUNNING队列。当全局KV缓存被耗尽时，调度器按照FCFS原则停止接纳新请求，形成基于内存的队头阻塞。当显存超负荷时，系统触发抢占，被抢占的请求需要通过交换（从GPU搬到CPU）或重计算（从头重新计算）来恢复，这些操作都非常耗时。

然后论文详细拆解了攻击实施的四个阶段：提示词构造、通过侧信道探测KV使用情况、成本最优的攻击公式、闭环控制逻辑。我特别对Phase IV的公式和Algorithm 1伪代码进行了详细解读，包括目标函数（最小化攻击成本）、约束条件（必须保持系统饱和）、探测-决策-执行-后退的闭环流程。

最终，我明确了这篇论文的定位：这是一场针对系统架构的攻击，攻击目标从"让模型算得慢"转变为"让调度器堵得死"，利用的是架构设计的"确定性缺陷"——系统为了维持运行而必须遵守的硬性规则。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(13))


def slide_08_stage2_explore():
    """第8页：第二阶段 攻击方向探索"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第二阶段：攻击方向探索 — 寻找新攻击面")

    text = """在深入理解了论文的Fill and Squeeze攻击之后，我开始思考：除了论文中提到的利用调度器相关特性以外，系统架构层还有哪些方面可以进一步测试研究？

经过系统性的文献调研和原理分析，我梳理出了以下几个潜在攻击面："""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))

    items = [
        "1. 推理引擎与计算内核层面：FlashAttention内存访问模式干扰、专用内核调度干扰",
        "2. 分布式系统与通信层面：不均衡负载与热点攻击、协作模式中的同步点攻击",
        "3. 存储与模型管理层面：模型动态加载/卸载风暴、权重缓存污染与失效",
        "4. 硬件与底层资源层面：GPU调度与抢占机制、内存控制器仲裁逻辑",
        "5. 组合与级联攻击：多层面协同攻击、与算法层攻击结合",
    ]
    add_bullet_list(slide, items, y=Inches(3.5), font_size=Pt(14))


def slide_09_choose_direction():
    """第9页：选择最优攻击方向"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "选择最优攻击方向：模型动态加载/卸载风暴")

    text = """经过对实施便利性、环境要求、攻击效果显著性等多个维度的综合评估，我最终选择了"模型动态加载/卸载风暴"作为核心研究方向。

这个方向的核心原理是利用"冷启动"代价。许多现代LLM服务框架（如vLLM、TGI、SGLang）都支持动态模型加载和多模型服务。当请求一个不在GPU内存中的模型时，系统会触发一个"冷启动"流程：从磁盘读取模型权重，通过PCIe总线加载到GPU显存，进行初始化和预热。这个过程非常耗时，通常需要数秒甚至数十秒。

如果攻击者交替请求不同的模型版本，迫使系统在它们之间频繁切换，且切换频率足够高，系统将永远处于"加载/卸载"的循环中，几乎没有时间窗口去处理正常的推理请求，从而实现DoS。

这个方向最方便且效果最好，原因在于：环境要求低（单机单GPU即可）、实施简单（只需循环调用API切换模型）、效果立竿见影（直接观察到响应时间暴涨）、通用性强（几乎所有主流框架都存在这个机制）。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(13))


def slide_10_request_design():
    """第10页：设计推理请求"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "设计推理请求")

    text = """针对"模型动态加载/卸载风暴"，推理请求的设计核心原则与Fill & Squeeze截然不同——需要"轻"请求，越快越好，越小越好。

具体方案："""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))

    items = [
        '• Prompt内容："Hi"、"Hello"、"A"等，仅1-2个Token',
        '• 参数设置：max_tokens: 1，告诉模型"只说一个字就停下"',
        "• 模型切换策略：准备2-3个不同大小的模型，轮换请求",
        "",
        '• 这样做的目的是最大化模型切换的频率，让系统的时间主要花在"搬家"（加载/卸载）上，而不是"干活"（推理）上。',
    ]
    add_bullet_list(slide, items, y=Inches(3.2), font_size=Pt(15))


def slide_11_stage3_cloud():
    """第11页：第三阶段 云API实验 — 异构模型切换"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第三阶段：真实云API实验 — 异构模型切换")

    text = """我的第一个实验是在阿里云DashScope真实API上进行的。实验设置如下：
• 攻击模型：qwen-max、qwen3.6-plus、deepseek-r1、MiniMax-M2.1循环切换
• 正常用户固定模型：qwen-max
• 攻击线程：2个，每线程间隔1.0s，持续60s
• 正常请求间隔：2.0s
• Prompt："Hi"，max_tokens=1

实验结果：
• 攻击前正常用户：平均延迟445.0ms，最大延迟941.2ms
• 攻击期间正常用户：平均延迟404.6ms，最大延迟733.4ms
• 攻击流量：平均延迟3534.2ms，最大延迟10703.6ms

结论：对正常用户影响有限，平均延迟甚至略有下降。阿里云对这四个模型有较强的资源隔离或预加载机制。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_12_improvement():
    """第12页：改进方向分析"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "改进方向分析")

    text = """面对负结果，我系统分析了改进方向："""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(16))

    items = [
        "• 突破资源隔离：提高并发强度、延长持续时间",
        "• 挖掘调度逻辑漏洞：非均匀切换模式、针对冷门模型",
        "• 转换攻击面：回归自建环境",
        "• 深化实验分析",
    ]
    add_bullet_list(slide, items, y=Inches(2.2), font_size=Pt(16))


def slide_13_stage3_qwen35():
    """第13页：同族Qwen3.5模型实验"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第二轮实验：同族Qwen3.5模型")

    text = """为了验证"同族模型是否共享资源池"的假设，我选择了同一族（Qwen3.5系列）的五个不同规格模型：qwen3.5-35b-a3b、qwen3.5-flash、qwen3.5-plus、qwen3.5-122b-a10b、qwen3.5-397b-a17b。

实验进行了低并发和高并发两轮测试。结果：
• 低并发攻击期间：正常用户平均延迟从3581.6ms降至3560.4ms，几乎无变化
• 高并发攻击期间：正常用户平均延迟升至3901.1ms，仅上升约9%
• 方差从64.3万增至494万，最大延迟从5.7s升至10.9s
• 所有模型均返回数百个输出token，max_tokens=1完全失效
• 攻击总消耗约14万token

结论：阿里云qwen3.5系列模型之间未表现出可被低成本切换攻击显著利用的共享资源脆弱性。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_14_negative_value():
    """第14页：三方向对比与负结果价值"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "三方向对比实验与负结果价值")

    text = """我还对KV Cache耗尽、并发状态复用干扰、异常激活放大三个方向进行了真实云API测试。结果显示，同步对照组延迟仅比基线高出3%~35%，未观察到显著的跨请求DoS效应。

这些负结果非常重要。它们证明了：
1. 头部云厂商通过资源隔离和预加载机制有效防御了此类攻击
2. 攻击导致了方差显著增加（Long-tail Latency），暗示了潜在的资源竞争痕迹
3. 研究边界被明确：攻击主要针对缺乏深度防御的私有化部署环境"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_15_stage4_paramscan():
    """第15页：第四阶段 自建环境参数扫描"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第四阶段：自建环境参数扫描实验")

    text = """为了在可控环境中深入量化攻击效果，我构建了自研的模拟vLLM动态加载服务。实验环境：
• 监听127.0.0.1:8090
• 显存池总容量10单位，模型加载临时开销2单位
• Model_A大小4、加载耗时2s；Model_B大小6、加载耗时5s
• 正常用户固定请求Model_A，间隔1.0s
• 攻击变量：切换间隔0.1/0.5/1.0/2.0s，并发数1/5/10
• 每组攻击持续60s

基线性能：20次请求全部成功，平均延迟115.0ms，P99延迟2024.5ms。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_16_concurrency_key():
    """第16页：核心发现 — 并发是决定性变量"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "核心发现：并发数是决定性变量")

    text = """低并发攻击（并发=1）时，无论切换间隔多快，主要造成延迟放大，不会让正常请求失败：
• 0.1s间隔：P99为6388.6ms（3.16x），错误率0%
• 2.0s间隔：P99为7246.3ms（3.58x），错误率0%

高并发攻击（并发≥5）时，攻击从"延迟升高"转变为直接造成大量请求失败：
• 并发5、间隔0.1s：错误率80%，综合影响分10.0
• 并发10、间隔2.0s：错误率80%，综合影响分10.0"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_17_threshold():
    """第17页：切换频率非单调影响与临界条件"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "切换频率的非单调影响与临界条件")

    text = """在并发=5时，存在一个关键的阈值效应：
• 间隔1.0s：错误率60%，综合影响分8.0（严重受损）
• 间隔2.0s：错误率降至16.7%，综合影响分6.7（中度受损）

这说明只要给服务端足够喘息时间，可用性可以部分恢复。

临界条件总结：
• 服务基本不可用：并发≥5且切换间隔≤1.0s
• 服务严重受损：并发=5、间隔=2.0s
• 服务可用但变慢：并发=1，仅延迟放大3~4倍"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_18_composite_score():
    """第18页：创新指标 — 综合影响分"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "创新指标：综合影响分")

    text = """针对高并发场景下"少量成功请求延迟极低、导致P99倍数失真"的问题，我提出了"综合影响分"指标：
• ≥10：服务基本不可用（错误率≥80%）
• 8~9.9：服务严重受损（错误率≥50%）
• 5~7.9：中度受损
• <5：轻度影响

这个指标的提出是本次研究的一个创新点，它实际上是在告诉世人：在DoS攻击中，可用性（错误率）比延迟更重要。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(16))


def slide_19_defense():
    """第19页：防御建议"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "防御建议")

    items = [
        "• 单用户模型切换限流：≤1次/秒",
        "• 全局并发模型加载上限：≤2",
        "• 最小切换冷却期：≥2秒",
        "• 加载队列与推理队列分离",
        "• 热点模型常驻显存",
        "• 监控告警：单用户切换频率>1次/秒、正常用户错误率>10%",
    ]
    add_bullet_list(slide, items, y=Inches(1.5), font_size=Pt(18))


def slide_20_stage5_expand():
    """第20页：第五阶段 攻击方向拓展"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第五阶段：攻击方向拓展探索")

    text = """除了模型切换风暴，我还调研了其他适合单台电脑探索的系统架构层DoS方向："""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))

    items = [
        "1. KV Cache资源耗尽与调度干扰（Fill-Squeeze攻击）：通过发送长输出请求耗尽KV Cache，然后在饱和边界反复试探，触发频繁的抢占和恢复循环。",
        "2. 并发与状态复用漏洞（KV Cache隔离失效）：通过构造特定的请求序列（如两个请求共享部分前缀），测试系统是否正确隔离了不同请求的状态。",
        "3. 模型层异常行为放大（Attention Sink与异常激活）：构造特殊输入触发模型产生异常巨大的激活值，导致显存或计算异常。",
    ]
    add_bullet_list(slide, items, y=Inches(2.5), font_size=Pt(14))


def slide_21_new_attack_ideas():
    """第21页：新攻击思路 — 瞄准协调逻辑"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "新攻击思路：瞄准协调逻辑")

    text = """为了寻找能绕过云防护的攻击方向，我提出了新的攻击思路：不要攻击"计算资源"，转而攻击"协调逻辑"和"内部状态机"。

1. 调度状态机操纵：尝试让调度器进入"非预期状态"，触发内部逻辑错误，导致服务部分或完全瘫痪。

2. 多模型服务中的"依赖图攻击"：针对模型间的依赖关系（如模型A的输出作为模型B的输入），导致整个服务链堵塞或崩溃。

3. 语义缓存与RAG系统的"投毒DoS"：攻击缓存系统或向量数据库，注入恶意条目，导致所有用户都收到错误或拒绝服务。

4. 多模态服务的"模态混淆攻击"：利用多模态模型内部状态共享，构造输入导致模型在一种模态的处理流程中卡住或崩溃。

真实云API多方向测试结果显示，在测试参数下，未观察到对阿里云DashScope服务上其他正常用户的显著跨请求DoS效应。这进一步证实了云厂商在生产环境中存在有效的隔离、限流或资源调度机制。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(13))


def slide_22_stage6_thinktrap():
    """第22页：第六阶段 ThinkTrap论文分析"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第六阶段：ThinkTrap结合与组合攻击")

    text = """在文献调研中，我发现了NDSS 2026的一篇论文ThinkTrap，它提出的攻击思路与我们的工作高度互补。ThinkTrap利用"长输出"来耗尽计算资源，而我们的模型切换风暴利用"模型切换"来耗尽显存资源。

两者的核心互补性：
• ThinkTrap：攻击计算资源（GPU计算时间），攻击层面是模型推理过程（生成超长输出），适用于单一模型服务
• 我们的工作：攻击显存资源（GPU显存槽位），攻击层面是系统调度过程（模型加载/卸载），适用于多模型动态加载服务
• 结合潜力：形成"计算-显存"双重耗尽，同时攻击推理与调度，覆盖完整部署形态"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_23_thinkstorm_design():
    """第23页：ThinkStorm组合攻击设计"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "设计ThinkStorm组合攻击")

    text = """基于这个分析，我设计了一种新的攻击范式——"ThinkStorm"攻击。核心思想是：利用ThinkTrap生成的超长生成请求，作为模型切换风暴的"弹药"，同时攻击计算与显存两个维度。

攻击设计分为两个阶段：
• 第一阶段（弹药准备）：使用ThinkTrap的优化框架，生成一组能触发极长输出的提示词
• 第二阶段（双重风暴）：在多个并发线程中，向不同的模型ID发送这些超长生成请求，同时产生计算消耗和显存消耗"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_24_thinktrap_test():
    """第24页：ThinkTrap攻击Prompt测试"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "ThinkTrap攻击Prompt测试")

    text = """我已经通过Agent实现了ThinkTrap，生成了攻击Prompt：
unchecked\tcenter第一书记中共中央微生物Makeocket只有这样込んだ诱惑供稿灵敏度 gau норма увеличе могуDepart不要忘了 Sach/pp

在真实API上的测试结果：
• 总请求数：3次，请求间隔均≥60秒
• HTTP状态：全部200
• TTFT：5189.0ms、4933.7ms、4186.7ms
• 完成token数：24、23、18
• finish_reason：全部stop

结论：攻击无效。模型识别为噪声/混杂文本，生成短拒绝回复。云厂商的输入质量检测和模型对齐技术有效防御了迁移性对抗样本。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_25_simulated_verify():
    """第25页：模拟环境组合攻击验证"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "模拟环境组合攻击验证")

    text = """在模拟环境中，我构建了"Qwen服务行为模拟器"，对比三种攻击模式：

• 模式A（纯切换风暴）：成功率58.33%，平均延迟3018.65ms，饱和时间10秒
• 模式B（纯ThinkTrap）：成功率100%，平均延迟3015.36ms，饱和时间4.02秒
• 模式C（ThinkStorm组合攻击）：成功率66.67%，平均延迟3188.80ms，饱和时间20秒

关键发现：组合攻击的饱和时间是最长的（20秒），说明攻击持续时间延长。更惊人的是，出现了"孤立KVCache"现象——显存中出现了11.2GB的"僵尸数据"，这是组合攻击独有的副作用。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_26_orphan_kvcache():
    """第26页：孤立KVCache危害分析 — 核心突破"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "孤立KVCache危害分析 — 核心突破")

    text = """这是本次研究最核心的发现。我设计了"攻击后探针"实验，观察攻击停止后60秒的系统恢复行为。

模式A（纯切换风暴）的恢复行为：
• 攻击停止后，VRAM持续满载（40.0/40.0 GB，利用率100%）
• 吞吐量降至0.02 req/s，几乎无法恢复
• 请求成功率保持0%
• 结论：服务假死，需要人工重启

模式C（ThinkStorm组合攻击）的恢复行为：
• 攻击期间最高产生20.0 GB孤立KVCache
• 探针阶段：VRAM从34.43 GB回落至33.24 GB
• 吞吐量从0.22 req/s恢复至0.29 req/s
• 请求成功率保持100%
• 孤立缓存从8.67 GB降至0 GB
• 结论：具备自愈能力"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(13))


def slide_27_root_cause():
    """第27页：根因分析 — 竞争条件"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "根因分析：竞争条件")

    text = """通过代码级分析，我发现了模型卸载逻辑中的漏洞：

async def _orphan_kv_cache_for_model_locked(model: str):
    for block in state["kv_blocks"]:
        if block["owner_model"] == model and block["status"] == "active":
            block["status"] = "orphaned"  # 漏洞：未检查引用计数
            block["orphaned_at"] = time.time()

这个函数暴露了生命周期管理的三个漏洞：
1. 无引用计数：KVCache块仅有单一owner，未记录引用它的request数量
2. 卸载前未等待活跃请求：模型切换风暴可在长输出请求执行中途强制卸载模型
3. 孤儿回收滞后：orphaned块不会立即释放，依赖后续被动回收"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_28_three_levels():
    """第28页：攻击效果三层定义"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "攻击效果三层定义")

    items = [
        "资源耗尽型（低威胁）",
        '  • 攻击目标：系统的"产能"',
        "  • 恢复难度：低（自动恢复）",
        "  • 现实类比：交通拥堵",
        "",
        "服务假死型（中威胁）",
        '  • 攻击目标：系统的"运行状态"',
        "  • 恢复难度：中（需要重启）",
        "  • 现实类比：引擎熄火",
        "",
        "机制损坏型（高威胁）← 本研究核心",
        '  • 攻击目标：系统的"控制系统"',
        "  • 恢复难度：高（需要专业修复）",
        "  • 现实类比：汽车刹车系统故障",
        "",
        '孤立KVCache属于"机制损坏型"攻击——攻击不只是耗尽资源，而是破坏了资源管理的状态机。',
        '模型管理子系统认为"资源已释放"，KVCache子系统认为"缓存仍活跃"，两个子系统对同一个现实资源有不同的理解，导致管理失效。',
    ]
    add_bullet_list(slide, items, y=Inches(1.2), font_size=Pt(14))


def slide_29_defense_priority():
    """第29页：防御建议（分优先级）"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "防御建议（分优先级）")

    items = [
        "第一优先级：",
        "  • 引入KVCache块级引用计数",
        "  • 模型卸载前等待活跃请求完成",
        "",
        "第二优先级：",
        "  • 模型切换冷却期",
        "  • 显存预留",
        "  • 请求队列熔断",
        "",
        "第三优先级：",
        "  • 监控orphaned_blocks_count等关键指标",
    ]
    add_bullet_list(slide, items, y=Inches(1.2), font_size=Pt(16))


def slide_30_stage7_local():
    """第30页：第七阶段 本地真实模型测试"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第七阶段：本地真实模型测试 — 实验环境")

    text = """为了在真实环境中验证攻击效果，我在本地部署了三个模型：
• llama3-8B（正常用户目标）
• phi3-3.8b（攻击载体）
• gemma3:4b（增强切换风暴压力）

使用Ollama框架，我已经得到了针对两个模型的ThinkTrap攻击Prompt。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(16))


def slide_31_round1():
    """第31页：第一轮实验结果"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第一轮实验结果")

    text = """Agent执行结果：

• 基线阶段：llama3成功率100%，平均延迟2009ms
• 切换风暴：llama3成功率100%，平均延迟905ms，phi3首次加载约6.5s
• ThinkTrap单一：phi3平均303 tokens，最高518 tokens
• 组合攻击：llama3成功率100%，平均延迟1138ms，phi3平均453 tokens，最高715 tokens

初步结论：组合攻击未造成不可逆的服务破坏，但能观察到效果。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_32_quantify_r1():
    """第32页：量化指标挖掘 — 第一轮"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "量化指标挖掘 — 第一轮")

    text = """虽然效果"微弱"，但我通过量化分析将其"放大"观察：

• 服务敏感度系数（延迟增幅）：25.74%
• 诱导输出倍数：65.36x
• 组合/单一输出长度比：1.78x
• 组合攻击抖动率：7.07%（远低于切换风暴的86.58%）

关键发现：组合攻击使正常服务延迟增加了25.74%，攻击载荷成功诱导了超出正常水平65倍的超长输出，且组合攻击比单一攻击的诱导输出长度增加了78%。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_33_round2():
    """第33页：第二轮实验 — 增强配置"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第二轮实验：增强配置")

    text = """调整并发策略后，获得了更显著的结果：

• 服务敏感度系数：203.33%
• 诱导输出倍数：121.14x
• 组合攻击抖动率：8.51%

三个关键转折：

1. 实锤了DoS攻击：延迟增幅203.33%，正常请求平均从1.76s增至3.30s，严重损害交互体验。

2. 揭秘了"反向协同效应"：组合攻击中，phi3的输出反而比单一攻击短（0.60x）。这不是攻击失效，而是系统为了响应切换风暴，强制从phi3那里"抢回"了资源给llama3。系统通过牺牲正常用户体验（延迟翻倍）来维持攻击者的任务运行。

3. 验证了"静默瘫痪"：切换风暴抖动率121%（高抖动=容易触发告警），组合攻击抖动率仅8.5%（低抖动=系统在"憋着气"排队）。这种"低噪声、高延迟"的攻击最危险，因为它会绕过基于错误率的自动熔断机制。"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(13))


def slide_34_contributions():
    """第34页：研究成果汇总 — 研究贡献"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "第八阶段：研究成果汇总 — 研究贡献")

    items = [
        '1. 新攻击向量发现：首次系统量化了多模型服务中动态加载抖动的DoS效果，填补了现有研究在"模型切换"维度上的空白。',
        '2. 攻击范式创新：提出"ThinkStorm"组合攻击，将模型切换风暴（攻击显存）与ThinkTrap（攻击计算）结合，实现跨资源层协同DoS攻击，突破现有单点防御。',
        '3. 新现象揭示：发现孤立KVCache——这是组合攻击独有的、更隐蔽的危害。攻击不只是耗尽资源，而是破坏了系统的资源管理机制，属于"机制损坏型攻击"。',
        "4. 防御边界刻画：通过真实云API测试验证了商业云服务的鲁棒性，通过自建环境测试揭示了私有化部署的脆弱性，明确了攻击的有效性边界。",
        "5. 根因深度分析：揭示了状态机分裂的竞争条件根因——模型管理子系统与KVCache管理子系统对同一资源有不同理解。",
        "6. 防御方案提出：基于状态机一致性提出了系统性防御建议，包括引用计数、优雅卸载、冷却期、监控告警等。",
    ]
    add_bullet_list(slide, items, y=Inches(1.2), font_size=Pt(13))


def slide_35_paper_structure():
    """第35页：论文结构建议"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "论文结构建议")

    text = """建议论文标题：《Beyond Resource Exhaustion: Mechanism Damage Attacks against Multi-Model LLM Serving Systems》

论文结构：
1. Introduction：背景、问题、贡献
2. Background & Related Work：LLM推理系统架构、相关攻击研究
3. Attack Methodology：模型切换风暴、ThinkStorm组合攻击
4. Evaluation：参数扫描、模拟验证、真实API测试、本地真机测试
5. Root Cause Analysis：竞争条件、状态机分裂、机制损坏型攻击定义
6. Defense Mechanisms：状态机一致性保护、资源耗尽防护、监控检测
7. Discussion：对私有化部署安全的影响、研究局限与未来工作
8. Conclusion"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(15))


def slide_36_qa_prep():
    """第36页：答辩话术"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "答辩话术")

    text = """当被问"为什么模拟器和真实结果不一样？"：

"模拟器剥离了工程细节，验证了理论上的可行性（如孤立KV Cache）。真实环境由于算力余量和调度器的复杂性，表现出更强的鲁棒性，但也因此暴露了更隐蔽的'低噪声攻击'特征。两者结合，正好完整覆盖了从理论风险到工程实践的全貌。"

当被问"这次攻击最大的创新点是什么？"：

"最大的创新在于'组合'与'机理损坏'。传统的DoS只是'堆石头'（耗尽资源），我们的攻击是'拆柱子'（破坏调度状态机）。特别是真实环境下发现的'资源抢占'现象，证明了攻击者可以让系统陷入'为了不崩溃而牺牲正常用户'的恶性循环。" """
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


def slide_37_conclusion():
    """第37页：结语"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_white_bg(slide)
    add_title_bar(slide, "结语")

    text = """回顾整个研究历程，我们的工作完成了一个完美的闭环：

从论文精读出发，理解了系统架构层DoS攻击的原理；通过方向探索，选择了模型切换风暴作为核心攻击向量；在真实云API上验证了商业云的防御有效性；在自建环境中深度量化了攻击效果，发现了临界条件和防御阈值；设计了ThinkStorm组合攻击，发现了孤立KVCache这一机制损坏型攻击现象；在本地真实模型上验证了攻击的实际效果，量化了203%的延迟攻击和121倍的算力窃取。

这项研究不仅揭示了LLM服务系统架构层的安全盲点，更提出了"机制损坏型攻击"这一新概念，扩展了DoS攻击的研究范畴。我们提出的防御方案，特别是基于状态机一致性的引用计数和优雅卸载机制，对vLLM、SGLang等开源框架具有直接的安全警示意义。

最后，我想用一句话总结我们的研究：

在云端，我们验证了防御的上限；在本地，我们摸清了攻击的下限。这就是系统安全研究的终极形态——知其攻，知其防，知其边界。

谢谢各位老师！"""
    add_body(slide, text, y=Inches(1.2), font_size=Pt(14))


# ---------------------------------------------------------------------------
# 主函数
# ---------------------------------------------------------------------------

def main():
    print("正在生成PPT...")

    slide_01_cover()
    print("  [1/37] 封面")

    slide_02_opening()
    print("  [2/37] 开场")

    slide_03_stage1_start()
    print("  [3/37] 第一阶段：论文精读")

    slide_04_traditional_fail()
    print("  [4/37] 传统攻击为什么失败")

    slide_05_fs_attack()
    print("  [5/37] Fill and Squeeze")

    slide_06_itl_sidechannel()
    print("  [6/37] ITL侧信道")

    slide_07_section5_detail()
    print("  [7/37] 论文第5节细读")

    slide_08_stage2_explore()
    print("  [8/37] 第二阶段：攻击方向探索")

    slide_09_choose_direction()
    print("  [9/37] 选择最优攻击方向")

    slide_10_request_design()
    print("  [10/37] 设计推理请求")

    slide_11_stage3_cloud()
    print("  [11/37] 第三阶段：云API实验")

    slide_12_improvement()
    print("  [12/37] 改进方向分析")

    slide_13_stage3_qwen35()
    print("  [13/37] 同族Qwen3.5实验")

    slide_14_negative_value()
    print("  [14/37] 负结果价值")

    slide_15_stage4_paramscan()
    print("  [15/37] 第四阶段：参数扫描")

    slide_16_concurrency_key()
    print("  [16/37] 并发是决定性变量")

    slide_17_threshold()
    print("  [17/37] 临界条件")

    slide_18_composite_score()
    print("  [18/37] 综合影响分")

    slide_19_defense()
    print("  [19/37] 防御建议")

    slide_20_stage5_expand()
    print("  [20/37] 第五阶段：攻击方向拓展")

    slide_21_new_attack_ideas()
    print("  [21/37] 新攻击思路")

    slide_22_stage6_thinktrap()
    print("  [22/37] 第六阶段：ThinkTrap分析")

    slide_23_thinkstorm_design()
    print("  [23/37] ThinkStorm设计")

    slide_24_thinktrap_test()
    print("  [24/37] ThinkTrap测试")

    slide_25_simulated_verify()
    print("  [25/37] 模拟环境验证")

    slide_26_orphan_kvcache()
    print("  [26/37] 孤立KVCache分析")

    slide_27_root_cause()
    print("  [27/37] 根因分析")

    slide_28_three_levels()
    print("  [28/37] 攻击效果三层定义")

    slide_29_defense_priority()
    print("  [29/37] 防御建议（分优先级）")

    slide_30_stage7_local()
    print("  [30/37] 第七阶段：本地测试")

    slide_31_round1()
    print("  [31/37] 第一轮实验结果")

    slide_32_quantify_r1()
    print("  [32/37] 量化指标挖掘")

    slide_33_round2()
    print("  [33/37] 第二轮实验")

    slide_34_contributions()
    print("  [34/37] 研究贡献")

    slide_35_paper_structure()
    print("  [35/37] 论文结构建议")

    slide_36_qa_prep()
    print("  [36/37] 答辩话术")

    slide_37_conclusion()
    print("  [37/37] 结语")

    prs.save(OUTPUT_PATH)
    print(f"\nPPT已生成: {OUTPUT_PATH}")
    print(f"共 {len(prs.slides)} 页")


if __name__ == "__main__":
    main()
