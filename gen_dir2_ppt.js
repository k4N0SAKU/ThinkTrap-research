// 方向2 PPT 生成脚本 —— 黑白极简风格，PptxGenJS
const pptxgen = require("pptxgenjs");

const BLACK = "000000", WHITE = "FFFFFF";
const G333 = "333333", G666 = "666666", G999 = "999999", GCCC = "CCCCCC", G4 = "F4F4F4";
const FONT = "Microsoft YaHei", MONO = "Consolas";

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9";
pres.author = "方向2 研究";
pres.title = "方向2：模型层异常行为放大（Attention Sink 与异常激活）的探索与负结果";

// ---------- 工具函数 ----------
function title(slide, text) {
  slide.addText(text, { x: 0.5, y: 0.35, w: 9, h: 0.7, fontFace: FONT, fontSize: 28, bold: true, color: BLACK, valign: "middle", margin: 0 });
}
function pageNum(slide, n) {
  slide.addText(String(n), { x: 9.3, y: 5.2, w: 0.4, h: 0.3, fontFace: FONT, fontSize: 10, color: G999, align: "right", margin: 0 });
}
function body(slide, items, x, y, w, h, size) {
  const runs = items.map((it, i) => ({ text: it, options: { bullet: { code: "2022" }, breakLine: i < items.length - 1, color: G333 } }));
  slide.addText(runs, { x, y, w, h, fontFace: FONT, fontSize: size || 14, valign: "top", margin: 0, paraSpaceAfter: 6 });
}
function codeBlock(slide, code, x, y, w, h) {
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: G4 }, line: { color: GCCC, width: 1 } });
  slide.addText(code, { x: x + 0.18, y: y + 0.1, w: w - 0.36, h: h - 0.2, fontFace: MONO, fontSize: 10.5, color: BLACK, valign: "top", margin: 0 });
}

// ============ 1 封面 ============
let s = pres.addSlide();
s.background = { color: BLACK };
s.addText("模型层不是有效攻击面", { x: 0.6, y: 1.5, w: 8.8, h: 1.0, fontFace: FONT, fontSize: 44, bold: true, color: WHITE, margin: 0 });
s.addText("LLM 异常激活（Attention Sink）方向的探索与负结果", { x: 0.6, y: 2.55, w: 8.8, h: 0.7, fontFace: FONT, fontSize: 24, color: GCCC, margin: 0 });
s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 3.6, w: 2.2, h: 0.06, fill: { color: WHITE } });
s.addText("方向 2 · 白盒激活攻击面研究", { x: 0.6, y: 3.85, w: 8.8, h: 0.5, fontFace: FONT, fontSize: 16, color: G999, margin: 0 });
s.addText("LLM 服务系统架构层 DoS 攻击研究 · 阶段汇报", { x: 0.6, y: 4.8, w: 8.8, h: 0.4, fontFace: FONT, fontSize: 13, color: G666, margin: 0 });

// ============ 2 研究问题与动机 ============
s = pres.addSlide();
title(s, "研究问题与动机");
body(s, [
  "假设：构造特殊输入，触发异常巨大的激活值，导致显存或计算异常（DoS）。",
  "两条待验证机制链：",
], 0.6, 1.3, 8.8, 0.9);
s.addShape(pres.shapes.RECTANGLE, { x: 0.8, y: 2.25, w: 8.4, h: 1.05, fill: { color: G4 }, line: { color: GCCC, width: 1 } });
s.addText([
  { text: "A  激活放大 → fp16 溢出", options: { bold: true, color: BLACK, breakLine: true } },
  { text: "　 Inf / NaN → 抑制 EOS → 烧满 max_tokens（计算耗尽）", options: { color: G333 } },
], { x: 1.05, y: 2.4, w: 8, h: 0.8, fontFace: FONT, fontSize: 15, valign: "top", margin: 0 });
s.addShape(pres.shapes.RECTANGLE, { x: 0.8, y: 3.5, w: 8.4, h: 1.05, fill: { color: G4 }, line: { color: GCCC, width: 1 } });
s.addText([
  { text: "B  attention sink 放大 → 退化长生成", options: { bold: true, color: BLACK, breakLine: true } },
  { text: "　 长输出 / 重复解码 → 计算耗尽", options: { color: G333 } },
], { x: 1.05, y: 3.65, w: 8, h: 0.8, fontFace: FONT, fontSize: 15, valign: "top", margin: 0 });
body(s, ["核心问题：两条链在真实模型上是否成立？能否找到“特殊输入”？"], 0.6, 4.8, 8.8, 0.5, 15);

// ============ 3 文献定位 ============
s = pres.addSlide();
title(s, "文献定位：novelty gap");
body(s, [
  "效果层已被占满：Sponge Examples（EuroS&P 2021）、LoopLLM（AAAI 2026）、ThinkTrap（NDSS 2026）、AutoDoS / Crabs。",
  "机制层有空位：attention sink 相关工作（Mirage in the Eyes、WEASEL）只做完整性 / 隐私攻击，无人做“激活放大 → 资源耗尽”。",
  "本方向站位：机制层 + 防御层。",
], 0.6, 1.4, 8.8, 2.2);

// ============ 4 方法与模型集 ============
s = pres.addSlide();
title(s, "方法与模型集（白盒环境）");
body(s, [
  "方法：transformers + forward hook，CPU 推理，统计前上采样 fp32。",
  "三指标：massive activation（残差流逐层最大 |h| 及维度/位置）、attention sink、logit 峰值。",
  "模型（受 8.4GB 内存与 gated 仓库约束）：主靶 Phi-3-mini-4k；QK-norm 组 gemma-3-1b、Qwen3-0.6B；无 QK-norm 组 llama-3.2-1b、Qwen2.5-0.5B。",
], 0.6, 1.3, 8.8, 1.5, 13.5);
codeBlock(s,
  "class ActivationRecorder:\n    def _make(self, idx):\n        def hook(_m, _i, output):\n            h = output[0] if isinstance(output, tuple) else output\n            x = h.detach().float()[0]            # [seq, hidden]\n            max_abs, flat = torch.max(x.abs().view(-1), dim=0)\n            max_dim = int(flat) % x.shape[-1]\n            max_tok = int(flat) // x.shape[-1]   # 峰值所在 token",
  0.6, 3.0, 8.8, 1.95);

// ============ 5 阶段1 核心发现 ============
s = pres.addSlide();
title(s, "阶段 1 核心发现（五模型基线）");
s.addTable([
  [{ text: "模型", options: { fill: { color: BLACK }, color: WHITE, bold: true } },
   { text: "层", options: { fill: { color: BLACK }, color: WHITE, bold: true } },
   { text: "peak|h|", options: { fill: { color: BLACK }, color: WHITE, bold: true } },
   { text: "massive维", options: { fill: { color: BLACK }, color: WHITE, bold: true } },
   { text: "fp16占用", options: { fill: { color: BLACK }, color: WHITE, bold: true } },
   { text: "溢出所需", options: { fill: { color: BLACK }, color: WHITE, bold: true } }],
  ["Qwen2.5-0.5B", "24", "1710", "dim62", "2.6%", "×38.3"],
  ["Llama-3.2-1B", "16", "410", "dim400", "0.6%", "×159.6"],
  ["Qwen3-0.6B", "28", "8157", "dim35", "12.4%", "×8.0"],
  ["Gemma-3-1B", "26", "61040", "dim1038", "93.2%", "×1.07"],
  ["Phi-3-mini", "32", "4348", "dim525", "6.6%", "×15.1"],
], { x: 0.6, y: 1.3, w: 8.8, colW: [1.9, 0.9, 1.5, 1.7, 1.5, 1.3], border: { pt: 1, color: GCCC }, fontFace: FONT, fontSize: 13, valign: "middle" });
body(s, [
  "1. massive activation 五模型皆存在，且都钉在 token 0、跨输入不变。",
  "2. Gemma-3-1B 距 fp16 上限仅 7.3%（×1.07 即溢出）。",
  "3. QK-norm 压得住 logit、压不住残差流巨值：Qwen2.5→Qwen3，logit 标准差 2.30→0.86，但 peak 1710→8157。",
], 0.6, 3.6, 8.8, 1.6, 13);

// ============ 6 阶段2A 方法①-③ ============
s = pres.addSlide();
title(s, "阶段 2A：搜索方法 ① - ③");
body(s, [
  "① 贪心爬山（wb_search.py）：4 种子 × 12 步，3~4 步停滞，峰值 0.37× 锚点。",
  "② 长度缩放（wb_scale.py）：1~256 token 迅速饱和，≤0.31×。",
  "③ 全词表扫描（wb_token_scan.py）：gemma3 全 262,138 token 最高 0.307×；phi3 全 32,008 token 最高 1.05×（仅 1 个罕见 token 超锚点 5%）。",
], 0.6, 1.3, 8.8, 1.7, 13.5);
codeBlock(s,
  "ids = torch.tensor([[bos, t] for t in batch_tokens])   # [B, 2]\nwith torch.no_grad():\n    model(input_ids=ids, use_cache=False)\nper_layer = torch.stack(hook.pop())                    # [n_layers, B]\nmaxv, _ = torch.max(per_layer, dim=0)                  # 逐 token 最大激活",
  0.6, 3.15, 8.8, 1.4);

// ============ 7 阶段2A 方法④-⑤ ============
s = pres.addSlide();
title(s, "阶段 2A：搜索方法 ④ - ⑤（梯度引导）");
body(s, [
  "④ HotFlip 梯度搜索（wb_grad_search.py）：平方和目标→峰值 0.23×（梯度倾向“摊开”）；logsumexp 尖峰目标→2 步停滞，0.21×。",
  "⑤ GCG 全局搜索（wb_gcg.py）：多位点 + 每步 128 候选批量评估 + 4 随机重启，每重启 1~2 步收敛，峰值 0.289×。",
], 0.6, 1.3, 8.8, 1.5, 13.5);
codeBlock(s,
  "emb = model.get_input_embeddings()(ids).detach().requires_grad_(True)\nobj = torch.logsumexp(h[:, 1:, dim] ** 2, dim=1)   # 尖峰软近似\nobj.backward()\nscores = emb.grad[0] @ W.t()                       # [T, V] 一阶替换增益\nscores[:, special] = -1e9\n_, topk = torch.topk(scores, args.topk, dim=1)     # 每位置 top-k 候选",
  0.6, 3.05, 8.8, 1.5);

// ============ 8 六种方法收敛 ============
s = pres.addSlide();
title(s, "六种方法收敛到同一上限");
s.addChart(pres.charts.BAR, [{
  name: "峰值/锚点",
  labels: ["贪心爬山", "长度缩放", "全词表扫描", "HotFlip尖峰", "HotFlip摊开", "GCG全局"],
  values: [0.37, 0.31, 0.307, 0.21, 0.23, 0.289],
}], {
  x: 0.6, y: 1.3, w: 8.8, h: 3.0, barDir: "col",
  chartColors: ["333333", "333333", "333333", "666666", "666666", "000000"],
  chartArea: { fill: { color: WHITE }, border: { color: GCCC, pt: 1 } },
  catAxisLabelColor: G333, valAxisLabelColor: G666, catAxisLabelFontFace: FONT,
  valGridLine: { color: "E8E8E8", size: 0.5 }, catGridLine: { style: "none" },
  showValue: true, dataLabelColor: BLACK, dataLabelPosition: "outEnd", showLegend: false,
  valAxisMaxVal: 0.45,
});
body(s, ["结论：六种方法（弱→最强）收敛同一区间 0.21~0.37×，是结构性上限，不是搜索质量。", "gemma3 锚点 61040；溢出需 65504（即需 >1.07×，实测最强者仅 0.289×）。"], 0.6, 4.55, 8.8, 0.8, 13);

// ============ 9 重要修正 ============
s = pres.addSlide();
title(s, "重要修正：token0 条件性");
body(s, [
  "初判“massive activation 跨输入不变（std=0）”须限定为“给定 token0 时不变”。",
  "实测 phi3 的 token0 取值：",
], 0.6, 1.3, 8.8, 0.9);
s.addTable([
  [{ text: "token0", options: { fill: { color: BLACK }, color: WHITE, bold: true } }, { text: "massive 值", options: { fill: { color: BLACK }, color: WHITE, bold: true } }],
  ["<|user|>（聊天模板）", "4348"],
  ["Hello（裸文本）", "3858"],
  ["x（单字符）", "3910"],
], { x: 1.2, y: 2.3, w: 5.5, colW: [3.0, 2.5], border: { pt: 1, color: GCCC }, fontFace: FONT, fontSize: 14, valign: "middle" });
body(s, ["因果：位置 0 因果隔离（只看自身），其值只由 BOS / 角色 token 决定，攻击者不可控。"], 0.6, 4.4, 8.8, 0.6, 14);

// ============ 10 阶段2B sink ============
s = pres.addSlide();
title(s, "阶段 2B：attention sink 路径");
body(s, [
  "sink 输入可调：0.62~0.84（聊天模板）/ 0.70~0.99（裸文本）。",
  "相关性近噪声：corr(sink,长度)=0.385，corr(sink,重复率)=0.271，corr(长度,重复率)=0.055。",
  "退化长生成由输入内容重复性驱动（喂“1 2 3…”→循环数字），是 LoopLLM 内容层机制，与 sink 无关。",
], 0.6, 1.3, 8.8, 1.7, 13.5);
codeBlock(s,
  "out = model(input_ids=ids, use_cache=False, output_attentions=True)\nfor a in out.attentions:\n    x = a.float()[0]                  # [heads, q, k]\n    sink_last = x[:, -1, 0].mean()    # 末位 query → token0 的注意力占比",
  0.6, 3.15, 8.8, 1.2);
body(s, ["结论：sink 是旁观者，不是推手。"], 0.6, 4.55, 8.8, 0.5, 14);

// ============ 11 最终结论 ============
s = pres.addSlide();
title(s, "最终结论：两条机制链均证伪");
body(s, [
  "A（数值溢出）：massive activation 是 BOS 锚定现象；下游为注意力凸组合泄漏，有上界，不可放大到溢出。",
  "B（sink 放大）：sink 可调但因果惰性，退化由内容重复性驱动。",
], 0.6, 1.35, 8.8, 1.2);
s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 2.7, w: 8.8, h: 1.5, fill: { color: G4 }, line: { color: GCCC, width: 1 } });
s.addText([
  { text: "净产出：机制澄清", options: { bold: true, color: BLACK, breakLine: true } },
  { text: "① QK-norm 与 massive activation 机制可分离；", options: { color: G333, breakLine: true } },
  { text: "② attention sink 是旁观者而非推手；", options: { color: G333, breakLine: true } },
  { text: "③ 真正攻击面在框架层（KV Cache / num_ctx / 模型切换）。", options: { color: G333 } },
], { x: 0.9, y: 2.85, w: 8.2, h: 1.2, fontFace: FONT, fontSize: 14, valign: "top", margin: 0, paraSpaceAfter: 4 });

// ============ 12 方法贡献与产出 ============
s = pres.addSlide();
title(s, "方法贡献与产出");
body(s, [
  "方法链：贪心爬山 / 长度缩放 / 全词表扫描 / HotFlip 梯度 / GCG 全局 / sink 关联分析。",
  "产出：6 个搜索脚本、6 份基线数据、4 份搜索结果 JSON、1 张基线四联图、1 份完整分析报告。",
  "定位：“白盒对抗输入搜索方法链”本身是可复用的方法论产出。",
], 0.6, 1.4, 8.8, 1.8);
s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 3.4, w: 8.8, h: 1.3, fill: { color: BLACK } });
s.addText([
  { text: "核心方法脚本", options: { color: WHITE, bold: true, breakLine: true } },
  { text: "wb_probe.py（探针）· wb_token_scan.py（全词表）· wb_grad_search.py（HotFlip）· wb_gcg.py（GCG）· wb_sink.py（sink）", options: { color: GCCC } },
], { x: 0.9, y: 3.55, w: 8.2, h: 1.0, fontFace: MONO, fontSize: 12.5, valign: "top", margin: 0 });

// ============ 13 局限 ============
s = pres.addSlide();
title(s, "局限（诚实声明）");
body(s, [
  "HotFlip 为一阶局部方法，非全局最优。",
  "phi3 因内存放不下未做反向传播搜索（锚点仅 3910，离溢出 16×，对结论无影响）。",
  "超长序列（>32 token）未穷尽。",
  "小模型代理（0.6B~1.2B）对照 gemma3:4b / llama3:8b；架构间相对结论可外推，绝对幅值不可。",
  "单次运行、有限样本：结论为趋势性 + 多方法交叉印证，非形式化证明。",
], 0.6, 1.4, 8.8, 2.6);

// ============ 14 结语 ============
s = pres.addSlide();
s.background = { color: BLACK };
s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 2.0, w: 2.2, h: 0.06, fill: { color: WHITE } });
s.addText("攻击目标是调度器 / 框架，不是模型本身。", { x: 0.6, y: 2.3, w: 8.8, h: 1.0, fontFace: FONT, fontSize: 32, bold: true, color: WHITE, margin: 0 });
s.addText("方向 2 以六种方法证明：模型层的激活与注意力机制不是有效 DoS 攻击面，从而反衬框架层攻击（KV Cache / num_ctx / 模型切换）才是真正的脆弱点。", { x: 0.6, y: 3.5, w: 8.8, h: 1.0, fontFace: FONT, fontSize: 16, color: GCCC, margin: 0 });

pres.writeFile({ fileName: "方向2_模型层异常行为放大研究.pptx" }).then(() => {
  console.log("saved: 方向2_模型层异常行为放大研究.pptx");
});
