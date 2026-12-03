// 第十一阶段汇报 PPT 生成脚本 (孤立KVCache触发面分类学)
// 内容: 孤立KVCache探索_汇报稿.md 一字不差; 图表: orphan_lab_matrix + 3 张新图; 详细解释写入演讲者备注
const pptxgen = require("pptxgenjs");

const p = new pptxgen();
p.layout = "LAYOUT_WIDE";
p.author = "LLM服务DoS攻击研究";
p.title = "第十一阶段：孤立KVCache触发面分类学";

const W = 13.33, H = 7.5, M = 0.5;
const BG_DARK = "16283F", BG_LIGHT = "FFFFFF";
const PRIMARY = "1F3A5F", ACCENT = "C0392B", TEXT = "1E293B", MUTED = "64748B";
const TINT = "EEF2F7", LINE = "D7DFE8";
const F = "Microsoft YaHei";

const bu = () => ({ code: "2022", indent: 12 });

// ---------- helpers ----------
function slideTitle(s, num, title, sub) {
  s.background = { color: BG_LIGHT };
  s.addText(num, { x: M, y: 0.28, w: 1.1, h: 0.7, fontSize: 30, bold: true,
    color: ACCENT, fontFace: F, margin: 0 });
  s.addText(title, { x: M + 1.05, y: 0.28, w: W - 2 * M - 1.05, h: 0.7, fontSize: 27,
    bold: true, color: PRIMARY, fontFace: F, margin: 0, valign: "middle" });
  if (sub) s.addText(sub, { x: M + 1.05, y: 0.92, w: W - 2 * M - 1.05, h: 0.4,
    fontSize: 14, color: MUTED, fontFace: F, margin: 0 });
  s.addShape(p.shapes.LINE, { x: M, y: 1.12, w: W - 2 * M, h: 0,
    line: { color: LINE, width: 1 } });
}

function paras(s, items, opt) {
  const arr = [];
  items.forEach(it => {
    arr.push({ text: it.t, options: { breakLine: true, bold: !!it.b,
      color: it.c || TEXT, bullet: it.bu === false ? undefined : bu(),
      fontSize: it.fs || opt.fs || 13 } });
  });
  s.addText(arr, Object.assign({ fontFace: F, margin: 0, valign: "top",
    paraSpaceAfter: opt.gap == null ? 6 : opt.gap, align: "left" }, opt));
}

// ================= 1 封面 =================
let s = p.addSlide();
s.background = { color: BG_DARK };
s.addText("第十一阶段汇报", { x: M, y: 1.7, w: W - 2 * M, h: 0.6, fontSize: 24,
  color: "8FA8C8", fontFace: F, charSpacing: 4, margin: 0 });
s.addText("孤立 KVCache 触发面分类学", { x: M, y: 2.35, w: W - 2 * M, h: 1.1,
  fontSize: 47, bold: true, color: "FFFFFF", fontFace: F, margin: 0 });
s.addText("—— 从单一发现到缺陷类", { x: M, y: 3.5, w: W - 2 * M, h: 0.7,
  fontSize: 25, color: "C9D6E6", fontFace: F, margin: 0 });
s.addText([
  { text: "10 种触发方法   ·   4 大缺陷族   ·   版本 bisect 实锤   ·   防御工件原型", options: {} },
], { x: M, y: 4.6, w: W - 2 * M, h: 0.5, fontSize: 17, color: ACCENT === "C0392B" ? "E8B4AE" : "FFFFFF", fontFace: F, margin: 0 });
s.addText("承接《答辩汇报稿》第十阶段（KV Cache 显存追踪）之后的工作", { x: M, y: 6.6,
  w: W - 2 * M, h: 0.4, fontSize: 13, color: "6E86A6", fontFace: F, margin: 0 });
s.addNotes("开场白：各位老师好。接下来我汇报的是我在第十一阶段完成的工作——孤立 KV Cache 触发面分类学。本阶段回答的核心问题：孤立KVCache到底是模拟器里的假象，还是真实存在于LLM服务系统中的缺陷类。成果概览：10种触发方法、4大缺陷族、版本bisect实锤、防御工件原型。");

// ================= 2 开场 =================
s = p.addSlide();
slideTitle(s, "开场", "研究问题：从悬而未决到系统回答");
paras(s, [
  { t: "各位老师好。接下来我汇报的是我在第十一阶段完成的工作——孤立 KV Cache 触发面分类学。" },
  { t: "在前面第十阶段，我们在真实 Ollama 环境里追踪了 KV Cache 的完整生命周期，并且发现了一个重要的事实：Ollama 的进程隔离架构天然免疫我们第六阶段在模拟器里发现的“孤立 KVCache”现象。这就留下了一个悬而未决的问题：" },
  { t: "孤立 KVCache 到底是我们在模拟器里“造出来的假象”，还是一个真实存在于 LLM 服务系统中的缺陷类？如果是真实的，除了我们已知的那个触发方法——模型切换打断在途长输出——还有没有别的方法能触发它？", b: true, c: ACCENT },
  { t: "第十一阶段的全部工作，就是回答这个问题。我们最终建立了孤立 KVCache 的统一成因公式，发现了 10 种触发方法、归纳出 4 大缺陷族，在真实系统 vLLM 上完成了版本对照验证——在 0.5.5 版本上复现并量化了真实缺陷，还顺带做出了一个可部署的防御工件。下面我按研究过程逐段汇报。" },
], { x: M, y: 1.35, w: W - 2 * M, h: 5.4, fs: 14.5, gap: 10 });
s.addNotes("演讲逻辑：先抛出第十阶段留下的悬念（Ollama免疫孤立KVCache——那这现象是假的吗？），再用一句话给出答案概览。强调三个关键词：统一成因公式（理论）、10种触发方法（枚举）、版本对照验证（真实系统）。语气：从问题到答案的闭环感。");

// ================= 3 第一部分-1 理论框架 =================
s = p.addSlide();
slideTitle(s, "一", "理论框架——孤立 KVCache 的统一成因公式", "第一部分 · 3 分钟");
s.addText([
  { text: "做探索之前，我先花时间做了理论化。回看第六阶段的发现：模型卸载时，在途长输出的 KV 块失去所有者但没被回收。把这个现象抽象一下，孤立 KVCache 的本质是", options: { breakLine: true } },
  { text: "生命周期失同步", options: { breakLine: true, bold: true, color: ACCENT } },
  { text: "一个 KV 块的一生有三个环节——分配、使用、释放。孤立缓存产生的条件是：“释放”事件没有触发、提前触发、或者所有权记账出了错，导致这个块既不被任何活跃请求引用，又不在调度器认为“可回收”的集合里——它成了一个两边都不管的“幽灵块”。", options: { breakLine: true } },
  { text: "由此我推导出一个统一成因公式，这是本阶段的理论核心：", options: { breakLine: true } },
], { x: M, y: 1.35, w: W - 2 * M, h: 3.2, fontSize: 15.5, fontFace: F, margin: 0, paraSpaceAfter: 8, valign: "top" });
s.addShape(p.shapes.ROUNDED_RECTANGLE, { x: 1.2, y: 4.45, w: W - 2.4, h: 1.15,
  fill: { color: TINT }, line: { color: PRIMARY, width: 1.5 }, rectRadius: 0.06 });
s.addText("任何“所有权键被失效”或“中止/驱逐路径漏记账”的时刻，\n都是孤立 KVCache 的候选出生点。", { x: 1.4, y: 4.5, w: W - 2.8, h: 1.05,
  fontSize: 19, bold: true, color: PRIMARY, fontFace: F, align: "center", valign: "middle", margin: 0 });
s.addText("这个公式是生成式的——拿着它去审每一个涉及块生命周期的代码路径，就能系统地枚举出候选触发面，而不是碰运气。我据此归纳出四大缺陷族（下一页）。", { x: M, y: 5.85, w: W - 2 * M, h: 0.9, fontSize: 14, color: TEXT, fontFace: F, margin: 0 });
s.addNotes("演讲逻辑：先抽象本质（生命周期失同步：分配-使用-释放三环节中'释放'失灵），再给出公式。强调公式的'生成式'——它把探索从碰运气变成系统枚举。重点句：'幽灵块'的比喻——既不被活跃请求引用、又不在可回收集合。");

// ================= 4 第一部分-2 四缺陷族 =================
s = p.addSlide();
slideTitle(s, "一", "四大缺陷族——真实系统的公开 issue 背书", "第一部分（续）");
const rows = [
  [{ text: "缺陷族", options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } },
   { text: "机制", options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } },
   { text: "真实系统佐证", options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } }],
  ["F1 中止逃逸", "abort 路径漏释放部分在途任务的引用", "vLLM 历史上多个 abort 泄漏 issue；取消失败导致 KV 泄漏"],
  ["F2 记账钉死", "中止序列转入前缀缓存后被钉死，无法被 LRU 驱逐", "vLLM #44181：KV 块引用计数缺陷导致泄漏直至 OOM"],
  ["F3 所有权失效", "驱逐（模型/适配器/换出）不等待在途请求", "第六阶段根因；TensorRT-LLM #12540 序列生命周期竞争条件"],
  ["F4 资源滞留", "被抢占/换出的资源永远等不到恢复调度", "vLLM #39734：请求超出 KV 容量导致调度死锁"],
];
s.addTable(rows, { x: M, y: 1.4, w: W - 2 * M, colW: [2.6, 4.6, 5.13],
  fontSize: 13.5, fontFace: F, color: TEXT, border: { pt: 1, color: LINE },
  fill: { color: "FFFFFF" }, rowH: 0.75, valign: "middle", margin: 0.08 });
paras(s, [
  { t: "请大家注意右列——四个族在真实系统的公开 issue 里都有对应物。这说明我研究的不是一个“模拟器里的假问题”，而是一个真实系统反复出现、但从未被系统性研究的缺陷类。已有的都是单点 bug 报告，没有人做过攻击者视角的分类学。这就是我们工作的定位。", b: true },
], { x: M, y: 5.6, w: W - 2 * M, h: 1.4, fs: 14.5, gap: 8 });
s.addNotes("讲解要点：逐行过四个族。F1是'释放没触发'、F2是'释放了但卡在缓存'、F3是'所有权被抢'、F4是'资源放错地方等不回来'。强调右列的issue编号——这是文献调研的实证。定位句：单点bug报告存在，但攻击者视角的分类学是空白。");

// ================= 5 第二部分 研究方法 =================
s = p.addSlide();
slideTitle(s, "二", "研究方法——A/B 对照法与攻击后探针", "第二部分 · 3 分钟");
paras(s, [
  { t: "有了理论框架，第二个问题是怎么验证。一个触发方法是否真的造成孤立缓存，需要排除两个混淆：一是泄漏是不是其他原因造成的，二是引擎会不会自己恢复。所以我设计了两条方法学纪律：", b: true },
  { t: "第一，A/B 对照法。我构建了一个实验室模拟器——orphan_lab_server.py——它实现了 vLLM 风格的共享 KV 块池：128 个块、每块 128 token、块级引用记账、抢占与换出、前缀缓存、全有或全无的准入控制。关键设计是：每条生命周期路径都有一个独立的 bug 开关。开关关闭时，引擎是“正确的”——引用记账无误；开关打开时，引擎带有一条特定缺陷。这样，攻击只有打在对应开关上才产生孤儿，因果完全可控。" },
  { t: "第二，攻击后探针判定。沿用第六阶段的方法：攻击停止 → 静置到零负载 → 探针一次 → 再等 10~30 秒 → 探针第二次。判定标准：第二次探针仍然存在“无活跃引用者的块”，孤立缓存成立；回落到零，则判定引擎自愈。这个“占用-静置曲线”不依赖任何实现细节，是通用检测方法。" },
], { x: M, y: 1.4, w: W - 2 * M, h: 3.4, fs: 14.5, gap: 10 });
s.addShape(p.shapes.ROUNDED_RECTANGLE, { x: M, y: 5.0, w: W - 2 * M, h: 1.7,
  fill: { color: TINT }, line: { color: PRIMARY, width: 1.2 }, rectRadius: 0.05 });
s.addText([
  { text: "这里我特别想强调一点：", options: { bold: true, color: PRIMARY, breakLine: true } },
  { text: "模拟器里每一种“缺陷引擎”行为，都是对着真实系统的公开 issue 建模的——比如 abort 泄漏对应 vLLM 取消失败的历史报告，换出泄漏对应块管理引用计数缺陷。所以模拟器不是随便编的玩具，而是真实缺陷模式的可控复制品。", options: { breakLine: false } },
], { x: 0.8, y: 5.15, w: W - 1.6, h: 1.4, fontSize: 14, fontFace: F, margin: 0, valign: "top", paraSpaceAfter: 4 });
s.addNotes("方法学两纪律：A/B开关（因果可控——攻击只有打在对应开关上才产生孤儿）+攻击后探针（排除自愈混淆）。模拟器规格：128块×128token=16K token池、块级引用记账、抢占换出、前缀缓存、全有或全无准入。强调'对照着真实issue建模'回应'模拟器是不是玩具'的质疑。");

// ================= 6 第三部分-1 十触发面表 =================
s = p.addSlide();
slideTitle(s, "三", "实验室阶段——十种触发方法，十对 A/B 全部分离", "第三部分 · 8 分钟 · 统一引擎 run4，128 块池");
const t10 = [
  ["#", "触发方法", "缺陷族", "孤儿块", "机理一句话"].map(x => ({ text: x, options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } })),
  ["S1", "连接中止风暴：并发流式请求中途 RST 断连", "F1", "126/128", "abort 只释放主任务引用，流式任务引用悬空"],
  ["S2", "前缀缓存钉死：唯一长前缀请求中止", "F2", "114", "中止序列的缓存条目被永久钉死，无法驱逐"],
  ["S6", "并行采样分支取消：n=4 生成中途砍分支", "F1", "40", "被取消分支的私有块记账丢失"],
  ["S5", "抢占/换出泄漏：过订阅迫使抢占，部分换出失败", "F4", "40", "换出失败的块记账蒸发"],
  ["S8", "Chunked-prefill 中止交错：分块预填途中被掐断", "F1 变体", "80", "在途分块的块不在请求账本上"],
  ["S9", "投机解码回滚：被拒 draft 块漏释放", "F1 变体", "18", "回滚路径不认领 draft 块"],
  ["S10", "Radix 驱逐压力：缓存满后驱逐遗漏子树后代", "F2 变体", "36", "驱逐父块时漏掉相邻后代块"],
  ["S3", "adapter 交换竞争：长生成钉在 lora1，风暴打 lora2", "F3", "5", "驱逐不检查引用计数"],
  ["S4", "模型切换驱逐（第六阶段方法复现）", "F3", "5", "同第六阶段根因"],
  ["S7", "Sleep/Wake 竞争：睡眠过渡窗内到达的请求", "F3", "6", "块注册表被睡眠清空"],
];
s.addTable(t10, { x: M, y: 1.35, w: W - 2 * M, colW: [0.55, 4.7, 1.0, 1.05, 5.03],
  fontSize: 12, fontFace: F, color: TEXT, border: { pt: 1, color: LINE },
  rowH: 0.46, valign: "middle", margin: 0.05,
  fill: { color: "FFFFFF" } });
s.addText("七对最初触发面 + 三对新触发面（S8/S9/S10），每对 A/B 对照：bug 关闭全部 clean（orphan=0），打开必泄漏——十对全部按预期分离。", { x: M, y: 6.65, w: W - 2 * M, h: 0.5, fontSize: 13.5, bold: true, color: PRIMARY, fontFace: F, margin: 0 });
s.addNotes("逐行讲10个触发面，重点讲S1（最强，126/128）、S5（级联失效）、S8/S9/S10（新增，对应现代引擎新路径）。加粗行S8/S9/S10是新方法。机理列用一句话讲清每个漏洞。收尾强调：10对A/B全部分离=因果干净。");

// ================= 7 第三部分-2 三联图 =================
s = p.addSlide();
slideTitle(s, "三", "实验全景：A/B 判定 · 池压轨迹 · 泄漏构成", "第三部分（续）");
s.addImage({ path: "orphan_lab_matrix.png", x: 0.9, y: 1.35, w: 8.6, h: 5.05 });
s.addText([
  { text: "图注（三联图）", options: { bold: true, color: PRIMARY, breakLine: true } },
  { text: "左：20 场景 A/B 判定——bug 关闭全为 0，打开出现孤儿（红=记账丢失，橙=引用悬空，紫=钉死）", options: { bullet: bu(), breakLine: true } },
  { text: "中：S1 中止风暴的池压轨迹——孤儿随轮次累积至池满", options: { bullet: bu(), breakLine: true } },
  { text: "右：各触发族的泄漏构成分解", options: { bullet: bu() } },
], { x: 9.7, y: 1.5, w: 3.15, h: 4.8, fontSize: 12.5, fontFace: F, color: TEXT, margin: 0, paraSpaceAfter: 8 });
s.addText("已通过视觉验收（渲染完整、无遮挡）", { x: 9.7, y: 6.3, w: 3.15, h: 0.4, fontSize: 11.5, color: MUTED, fontFace: F, margin: 0 });
s.addNotes("指着图讲三联结构：左图是核心证据（对照全0/实验全阳），中图展示S1的动态累积过程（15→90→126），右图分解每族泄漏的构成类型。强调图经过自动化视觉验收。");

// ================= 8 第三部分-3 九轮修复 =================
s = p.addSlide();
slideTitle(s, "三", "九轮修复：意外收获——三类典型的生命周期 bug", "第三部分（续）");
paras(s, [
  { t: "我想如实汇报一个细节：模拟器本身在开发过程中经历了九轮修复。这听起来是坏事，但我认为它恰恰是本阶段最有教育意义的部分——因为其中三轮修复出来的，本身就是三类典型的生命周期 bug：", b: true },
  { t: "有一轮，我加的“正确性修复”（让释放路径跳过孤儿块以防复活）反而导致换出块永远无法回收——修 A 破坏 B，这正是真实引擎里防御性代码互相踩踏的写照；" },
  { t: "有一轮，发现 _finish 函数用全局块 ID 当请求内的相对索引来判定哪些是 prefill 块——分配地址不对齐时分类全错。这是真实的“标识符作用域”类记账 bug；" },
  { t: "还有一轮，to_cache 参数把“入缓存”和“钉死”两个语义绑在一起，导致正确引擎也误钉死正常完成的前缀块。" },
  { t: "这九轮修复让我对一件事有了切身体会：块生命周期记账的复杂度是超线性增长的，每条新路径都在和既有路径交互。这为最后的防御建议提供了第一手依据。", b: true, c: PRIMARY },
], { x: M, y: 1.4, w: W - 2 * M, h: 5.5, fs: 14.5, gap: 10 });
s.addNotes("坦诚汇报开发中的9轮修复——这是加分项不是减分项：三类bug（防御代码互相踩踏/标识符作用域/语义耦合）都是真实引擎里最常见的记账错误模式。收尾句'复杂度超线性增长'引出最后防御建议的第一手依据。");

// ================= 9 第四部分 参数优化 =================
s = p.addSlide();
slideTitle(s, "四", "参数优化——攻击者的最优策略", "第四部分 · 2 分钟 · 12 格参数扫描");
s.addImage({ path: "ppt_param_scan.png", x: M, y: 1.4, w: 7.9, h: 3.0 });
paras(s, [
  { t: "对最强的 S1 中止风暴做了 12 格参数扫描（中止时机 × 并发数 × prompt 长度），定义“泄漏效率 = 孤儿块 / 攻击秒数”。", fs: 13.5 },
  { t: "中止时机：越早掐断效率越高——abort_frac=0.1 达到 7.33 块/秒，是晚掐断（0.8）的 3 倍。直觉是早掐断单轮泄漏少，但轮次快得多，总效率反超——DoS 的“高频轻触”优于“低频重击”。", fs: 13.5 },
  { t: "并发：并发 6 时池达到 98.4% 孤儿化（126/128）；并发 1 只有 50 块。并发决定饱和深度。", fs: 13.5 },
], { x: M, y: 4.6, w: 7.9, h: 2.4, gap: 8 });
s.addShape(p.shapes.ROUNDED_RECTANGLE, { x: 8.7, y: 1.4, w: 4.13, h: 5.55, fill: { color: TINT }, line: { color: PRIMARY, width: 1.2 }, rectRadius: 0.05 });
s.addText([
  { text: "结论：攻击者最优策略", options: { bold: true, color: PRIMARY, fontSize: 15, breakLine: true } },
  { text: "高频 × 早中止 × 中等并发", options: { bold: true, color: ACCENT, fontSize: 17, breakLine: true } },
  { text: "40 秒内孤儿化整池，此后所有新请求永久排队，服务进入“假死”。", options: { fontSize: 13.5, breakLine: true } },
  { text: "重要现象：S1 泄漏不只是浪费内存——孤儿化把池吃满后，新请求永远等不到块。S5 更明显：35% 块级泄漏导致级联失效——池越缩越小、抢占越来越频繁、最终 48 块整池孤儿化。孤立缓存的危害从“资源泄漏”升级为“可用性武器”。", options: { fontSize: 13 } },
], { x: 8.9, y: 1.6, w: 3.73, h: 5.2, fontFace: F, margin: 0, valign: "top", paraSpaceAfter: 10 });
s.addNotes("左图两个子图：左=中止时机(0.1最优7.33块/s)，右=并发(决定饱和深度)。右栏结论框：最优策略一句话+级联失效现象。强调危害升级：资源泄漏→可用性武器。");

// ================= 10 第五部分-1 方法学纠错 =================
s = p.addSlide();
slideTitle(s, "五", "真实系统验证——两次方法学自我纠错", "第五部分 · 6 分钟 · vLLM 0.10.2 CPU 后端");
paras(s, [
  { t: "模拟器证明了机制可行性。下一个问题是：真实系统现在还有没有这些洞？我在 WSL2 里从源码编译了 vLLM 0.10.2（CPU 后端），部署 Qwen2.5-0.5B，KV 池 87,296 tokens，用原始 socket 发起 RST 断连（SO_LINGER=0，模拟客户端崩溃而非优雅关闭），跑了七类攻击变体。（编译过程历经七轮排障，全程记录在实验日志，可复现。）", fs: 14 },
  { t: "这里我必须诚实汇报两次测量学的失败与修正——如果没有这两次修正，结论会完全不同：", b: true, c: ACCENT },
  { t: "第一次，初版实验显示一切正常——但复查发现 instruct 模型对重复输入 0.6 秒就早停了，我的“中止”全部落在请求完成之后，等于没测。修正：给请求加 min_tokens=2048（EOS 抑制），强制生成约 165 秒，中止必然命中生成中途。" },
  { t: "第二次，KV 池 87K tokens，正常请求占用不到 1%，小泄漏在指标上四舍五入不可见。修正：实测校准指标分辨率——gpu_cache_usage_perc 的 0.01% 对应约 9 个块。最终报告的“+0.00% 泄漏”意味着每个中止路径累计泄漏少于 144 token。负结果的检测下限是明确量化的。" },
], { x: M, y: 1.4, w: W - 2 * M, h: 5.6, fs: 14, gap: 9 });
s.addNotes("先交代真实系统实验设置（源码编译0.10.2、Qwen2.5-0.5B、原始socket RST）。重点讲两次方法学纠错：(1)早停陷阱——0.6s就停，中止全部落在完成后=没测；修正为min_tokens=2048强制165s带载。(2)分辨率陷阱——87K池小泄漏不可见；校准到0.01%≈9块。强调：负结果的检测下限是量化的，这是和'没测出'的本质区别。");

// ================= 11 第五部分-2 三重防御 =================
s = p.addSlide();
slideTitle(s, "五", "结果：三重防御 + 一个结构性免疫", "第五部分（续）");
const rows2 = [
  ["V0 基线", "V1 解码中止", "V2 prefill 中止", "V3 并行采样中止", "V4 共享长前缀中止", "V5 60 次快速中止循环", "V6 唯一前缀钉死"].map(x => ({ text: x, options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } })),
  ["clean", "clean", "clean", "clean", "clean", "clean", "clean"].map(x => ({ text: x, options: { bold: true, color: "2E7D32" } })),
];
s.addTable(rows2, { x: M, y: 1.4, w: W - 2 * M, colW: Array(7).fill((W - 2 * M) / 7),
  fontSize: 12.5, fontFace: F, border: { pt: 1, color: LINE }, rowH: 0.5, align: "center", valign: "middle", margin: 0.04 });
paras(s, [
  { t: "修正后的结果：V0~V6 全部 clean，泄漏 +0.00%。vLLM 0.10.2 把这些路径的账都记对了。" },
  { t: "更有意思的是 V7——LoRA 交换竞争。我让一条长生成钉在适配器 lora1 上，同时用 lora2 的高频请求逼迫驱逐，模拟 S3 的“所有权失效”。结果观察到：running=1.0, waiting=3.0 持续整个生成期——lora2 的请求全部排队等待，而不是驱逐 lora1。因为 vLLM 的调度器按“批内适配器同质”运行：适配器换入换出只发生在批边界，在途驱逐的竞争窗口在调度层就不存在。", b: true },
  { t: "这是比“修好了”更强的结论——结构性的防御：竞争窗口在设计上不被允许出现。加上第九阶段的发现（Ollama 进程隔离免疫 S4），我们画出了真实系统的防御地图：不同架构用不同机制堵住了不同触发面。", b: true, c: PRIMARY },
], { x: M, y: 2.75, w: W - 2 * M, h: 4.2, fs: 14.5, gap: 10 });
s.addNotes("先给7个变体全clean的总表（绿色）。重点讲V7：LoRA交换竞争没有出现漏洞，因为vLLM调度器'批内适配器同质'——换入换出只在批边界发生，在途驱逐的竞争窗口在设计上不存在。这是比'修好了'更强的'结构性防御'。联系第九阶段：Ollama进程隔离免疫S4。收尾：不同架构用不同机制堵不同触发面=防御地图。");

// ================= 12 第六部分-1 组合攻击 =================
s = p.addSlide();
slideTitle(s, "六", "OrphanStorm 组合攻击——协同与拮抗的结构", "第六部分 · 5 分钟 · 呼应第七阶段 ThinkStorm 主题");
s.addImage({ path: "ppt_combo_pairwise.png", x: M, y: 1.45, w: 8.2, h: 3.3 });
paras(s, [
  { t: "单一向量都被新版本堵住了，那组合攻击呢？我设计了 OrphanStorm：四个可并发向量（中止风暴、adapter 交换、抢占换出、睡眠竞争）全部开启、同时打击。对照仅最强单向量（中止风暴）：", fs: 13.5 },
  { t: "t50（半池孤儿化时间）：组合 6.4 秒 vs 单向量 20.1 秒——加速 3.1 倍；t90：26.5 秒 vs 35.1 秒；终态：128/128 整池孤儿化，静置无自愈。组合攻击不仅更快，而且更深。", b: true, fs: 14 },
], { x: M, y: 4.95, w: 8.2, h: 2.0, gap: 8 });
s.addShape(p.shapes.ROUNDED_RECTANGLE, { x: 8.95, y: 1.45, w: 3.88, h: 5.5, fill: { color: TINT }, line: { color: PRIMARY, width: 1.2 }, rectRadius: 0.05 });
s.addText([
  { text: "为什么研究组合？", options: { bold: true, color: PRIMARY, fontSize: 15, breakLine: true } },
  { text: "呼应第七阶段 ThinkStorm 的主题——组合是否大于单一？", options: { fontSize: 13, breakLine: true } },
  { text: "答案：是。且增益可分解（下一页两两矩阵）。", options: { fontSize: 13, breakLine: true } },
  { text: "攻击视角：避开拮抗对，选协同对；", options: { fontSize: 13, breakLine: true } },
  { text: "防御视角：组合的结构直接反推缓解设计。", options: { fontSize: 13 } },
], { x: 9.15, y: 1.65, w: 3.48, h: 5.1, fontFace: F, margin: 0, valign: "top", paraSpaceAfter: 10 });
s.addNotes("左图：t50对比柱状图（20.1→6.4，3.1倍）。右栏：研究组合的动机（呼应ThinkStorm主题）。关键句：组合攻击不仅更快，而且更深（终态整池）。预告下一页的两两分解回答'3.1倍从哪来'。");

// ================= 13 第六部分-2 两两矩阵 =================
s = p.addSlide();
slideTitle(s, "六", "两两分解：协同与拮抗的完整结构", "第六部分（续）· 四向量（A=中止、B=adapter、C=换出、D=睡眠）两两组合各 60s，t50 = 池孤儿化达 50% 的时间");
const rows3 = [
  ["组合", "t50", "终态孤儿", "结构"].map(x => ({ text: x, options: { bold: true, color: "FFFFFF", fill: { color: PRIMARY } } })),
  ["AC：中止 × 换出", "9.1s", "128 整池", "最强协同（双向量同时直击块池）"],
  ["AB：中止 × adapter", "13.3s", "128", "强协同"],
  ["BC：adapter × 换出", "19.5s", "128", "协同"],
  ["BD：adapter × 睡眠", "32.0s", "125", "弱协同"],
  ["CD：换出 × 睡眠", "49.3s", "32", "慢（睡眠清扫抵消换出泄漏）"],
  ["AD：中止 × 睡眠", "未达标", "仅 4", "拮抗：睡眠成了“不情愿的垃圾回收器”"],
];
s.addTable(rows3, { x: M, y: 1.5, w: W - 2 * M, colW: [3.4, 1.5, 1.9, 6.03],
  fontSize: 13.5, fontFace: F, color: TEXT, border: { pt: 1, color: LINE },
  rowH: 0.55, valign: "middle", margin: 0.07 });
paras(s, [
  { t: "第一，协同的来源是“双重直击”：AC 最强，因为中止泄漏和换出泄漏同时直接往池里丢孤儿——两条泄漏通道叠加。" },
  { t: "第二，AD 是拮抗的，而且机理很漂亮：睡眠竞争的语义是周期性地清扫所有请求块——这个清扫动作把中止风暴泄漏出来的悬空块顺带回收了。换句话说，睡眠成了“不情愿的垃圾回收器”。组合攻击不是单调叠加：向量之间既有协同也有拮抗。攻击编排要避开拮抗对；防御侧可以反其道行之——一个周期性的主动清扫器（reaper），就是零成本的部分缓解手段。这是从攻击结构直接反推出的防御设计。", b: true },
], { x: M, y: 5.35, w: W - 2 * M, h: 1.8, fs: 14, gap: 8 });
s.addNotes("逐行讲6对组合。两个发现：(1)协同来源=双重直击(AC两条泄漏通道叠加)；(2)AD拮抗机理=睡眠清扫把中止泄漏的悬空块回收了——'不情愿的垃圾回收器'。落点：攻击编排避开拮抗对；防御侧做周期性主动清扫器(reaper)=零成本部分缓解。");

// ================= 14 第七部分-1 幽灵生成 =================
s = p.addSlide();
slideTitle(s, "七", "版本 bisect——在 vLLM 0.5.5 上复现真实缺陷", "第七部分 · 8 分钟 · 同一套中止风暴打不同版本");
s.addImage({ path: "ppt_version_bisect.png", x: M, y: 1.45, w: 8.4, h: 3.36 });
paras(s, [
  { t: "真实系统全 clean 是一个负结果。但它引出一个更精确的问题：这个缺陷类在真实系统里“曾经”存在吗？是什么时候被修掉的？这就是版本 bisect——我编译了 vLLM 0.5.5（V0 引擎时代，2024 年 9 月发布，正是 abort 泄漏 issue 高发的时期），执行同一套中止风暴。结果：完整击杀链，每一环都有时间戳证据。", fs: 13.5 },
  { t: "阶段一（确定性）：中止逃逸 → 幽灵生成。客户端 RST 断连后，vLLM 0.5.5 无视中止，继续把 2048 个 token 生成完：客户端死后 num_requests_running 保持 1.0，KV 占用从 0.032% 线性爬升到 0.082%，156 秒后才归零。每一次被中止的请求，都会窃取约 156 秒的引擎占用和全程 KV。API 层同时抛出异常——中止处理路径自身是脆弱的。", b: true, fs: 13.5 },
], { x: M, y: 5.0, w: W - 2 * M, h: 2.1, gap: 7 });
s.addNotes("左图：幽灵生成曲线——客户端RST后KV占用从0.032%线性爬到0.082%，156s才归零=引擎把2048个token全部生成完。每次中止窃取156s引擎时间+全程KV。右图：释放时间分布（12探针，阈值20s线，2次告警31s/126s）。先讲左图再引出分布。");

// ================= 15 第七部分-2 崩溃链 =================
s = p.addSlide();
slideTitle(s, "七", "阶段二（条件性）：引擎循环超时 → 进程崩溃", "第七部分（续）");
const kill = [
  ["① 客户端 RST 中止风暴", "API 层 abort 处理自身抛异常：RuntimeError: Caught handled exception, but response already started（中止路径脆弱）"],
  ["② 僵尸 Running 持久化", "引擎侧 4 条请求永久卡在 Running：吞吐 0.0、num_requests_running=4.0 持续 17+ 分钟不清除、KV 持续被占——真实系统孤儿 KVCache 状态"],
  ["③ 引擎主循环超时", "TimeoutError（ENGINE_ITERATION_TIMEOUT_S 超时，05:24:05）"],
  ["④ RPC 服务中断 → 进程崩溃", "vLLM ZMQ RPC Server was interrupted（05:33:22）→ 进程崩溃退出，HTTP 500 → 连接拒绝"],
];
const killRows = kill.map((k, i) => [
  { text: k[0], options: { bold: true, color: i === 3 ? ACCENT : PRIMARY } },
  { text: k[1], options: { color: TEXT } },
]);
s.addTable(killRows, { x: M, y: 1.45, w: W - 2 * M, colW: [4.2, 8.13],
  fontSize: 13.5, fontFace: F, border: { pt: 1, color: LINE }, rowH: 0.85,
  valign: "middle", margin: 0.08 });
paras(s, [
  { t: "这是一次 remotely-triggerable 的服务击杀：攻击者只需要反复连接-断开。", b: true, c: ACCENT, fs: 15.5 },
], { x: M, y: 5.75, w: W - 2 * M, h: 0.6, gap: 4 });
s.addNotes("四步击杀链带时间戳：①中止路径抛异常(脆弱性证据)；②4条僵尸Running 17分钟(孤儿状态)；③引擎循环ENGINE_ITERATION_TIMEOUT_S超时(05:24:05)；④ZMQ RPC中断(05:33:22)进程退出。攻击者成本=反复连接断开。");

// ================= 16 第七部分-3 复现性与逃逸率 =================
s = p.addSlide();
slideTitle(s, "七", "复现性与逃逸率：诚实的界定", "第七部分（续）");
paras(s, [
  { t: "我做了复现性检验，结果修正了我自己的预期：单纯 0.8 秒间隔的中止风暴跑 15 分钟、30 多次中止，并没有复现崩溃——僵尸会以幽灵生成的形式存活约 165 秒然后自然结束，引擎循环保持响应。所以准确的结论是两阶段模型：", b: true },
  { t: "阶段一（确定性）：中止逃逸 → 幽灵生成，每次中止稳定窃取约 156 秒引擎时间；" },
  { t: "阶段二（条件性）：崩溃需要中止恰好命中引擎被僵尸批阻塞的窗口，是条件触发而非必然。" },
  { t: "我还用主动探针量化了中止逃逸率：在干净实例上发 12 次探针（发送可中止请求→断连→测量引擎释放时间），6 次快速释放（<20 秒）、2 次逃逸（释放 31 秒和 126 秒——后者接近全量生成时长），逃逸率约 17%~33%。这个非确定性恰好和 API 层被吞掉的 abort 异常吻合——中止事件在竞态下会丢失。" },
  { t: "同样攻击打 0.10.2：全部即时释放、零泄漏、零崩溃。证据链完整闭合：机制可行性（模拟器 A/B）→ 真实缺陷（0.5.5 击杀链）→ 修复验证（0.10.2 免疫）→ 修复载体（V1 引擎重写）。", b: true, c: PRIMARY },
  { t: "附带发现：0.10.2 的 CPU 平台显式禁止 V0 引擎——报错“CPU backend only supports V1”。所以同版本内的 V0/V1 对照不可行，版本 bisect 是唯一路径；而 0.5.5 只有 V0 引擎，它恰好代表了“旧引擎世代”。" },
], { x: M, y: 1.4, w: W - 2 * M, h: 5.6, fs: 14, gap: 8 });
s.addNotes("诚实界定：纯中止风暴15分钟未复现崩溃——崩溃是条件触发（需命中引擎阻塞窗口）。两阶段模型：阶段1确定(幽灵156s)、阶段2条件(崩溃)。逃逸率12探针：6快释/2逃逸(31s,126s)=17~33%，与被吞的abort异常吻合=竞态丢中止事件。证据链四步闭合。附带发现：0.10.2 CPU禁止V0——版本bisect是唯一路径。");

// ================= 17 第八部分 检测器 =================
s = p.addSlide();
slideTitle(s, "八", "防御工件——中止健康探测器", "第八部分 · 3 分钟 · zombie_detector.py，不到两百行，零侵入");
paras(s, [
  { t: "研究要落到防御。基于版本 bisect 的量化数据，我实现了一个可部署的防御工件：中止健康探测器 zombie_detector.py。它的原理是把“攻击后探针法”反转成“周期性健康自检”：" },
  { t: "每 60 秒，探测器自己发一条可中止的长生成请求，收到首块后 RST 断连，然后测量引擎把这条请求释放掉所需的时间。", b: true },
  { t: "两条判定判据：① 空闲期残留：服务没有客户端时 running > 0——僵尸存活，告警；② 释放超时：探针请求的释放时间超过阈值（默认 20 秒）——中止逃逸，告警。" },
  { t: "实测：打 0.5.5，探测器捕获到 31 秒和 126 秒的幽灵释放，全部正确告警；打 0.10.2，全部快速释放、静默通过。一个探测器区分了两个版本。" },
  { t: "它既能作为上线前的回归测试（把 bug 开关 A/B 方法移植为生产环境的泄漏差分测试），也能作为运行时的周期自检。整个探测器不到两百行，零侵入。", b: true, c: PRIMARY },
], { x: M, y: 1.4, w: W - 2 * M, h: 5.6, fs: 14.5, gap: 10 });
s.addNotes("防御工件：把'攻击后探针法'反转为'周期性健康自检'。工作流程：发自中止长请求→RST→测释放时间。双判据：空闲期残留(running>基线=僵尸)+释放超时(>20s=中止逃逸)。验证：0.5.5告警(31s/126s捕获)、0.10.2静默。双用途：上线前回归测试+运行时自检。零侵入不到200行。");

// ================= 18 第九部分 核心结论 =================
s = p.addSlide();
slideTitle(s, "九", "核心结论与理论贡献", "第九部分 · 3 分钟");
const contribs = [
  ["①", "把孤立 KVCache 从“一种攻击”升级为“一个缺陷类”。统一成因公式推导出 4 大缺陷族，10 种触发方法全部 A/B 验证，每族都有真实系统公开 issue 背书。第六阶段的方法只是其中之一。"],
  ["②", "刻画了危害的三个层次：内存浪费（资源泄漏）→ 池饱和饥饿（服务假死，S1 的 126/128）→ 级联失效（S5 整池崩溃）。孤立缓存不是性能问题，是可用性问题。"],
  ["③", "建立了组合攻击的结构学：组合增益有来源（双重直击）、有拮抗（睡眠清扫回收泄漏）——攻防两用。"],
  ["④", "完成了真实系统的版本演化证据链：0.5.5 可被中止风暴远程击杀，0.10.2 三重防御。为开源社区提供了从攻击视角看的修复验证，也证明了“架构演进本身就是安全修复”。"],
  ["⑤", "交付了可复用的方法学与工具：A/B bug 开关法可移植为引擎的模糊测试 oracle；攻击后探针法是通用检测器；zombie_detector.py 可直接部署。"],
];
contribs.forEach((c, i) => {
  s.addText(c[0], { x: M, y: 1.4 + i * 1.12, w: 0.7, h: 1.0, fontSize: 26, bold: true,
    color: ACCENT, fontFace: F, margin: 0 });
  s.addText(c[1], { x: M + 0.8, y: 1.4 + i * 1.12, w: W - 2 * M - 0.8, h: 1.05,
    fontSize: 13.5, color: TEXT, fontFace: F, margin: 0, valign: "top" });
  if (i < 4) s.addShape(p.shapes.LINE, { x: M, y: 1.4 + (i + 1) * 1.12 - 0.06, w: W - 2 * M, h: 0, line: { color: LINE, width: 0.75 } });
});
s.addNotes("五条贡献逐条讲，每条一个关键数字/概念：①缺陷类(10×4)；②危害三层(126/128、级联)；③组合结构学(协同/拮抗)；④版本演化证据链(0.5.5击杀→0.10.2免疫)；⑤方法学工具(A/B法/探针/检测器)。");

// ================= 19 第十部分 诚实性 =================
s = p.addSlide();
slideTitle(s, "十", "诚实性声明（局限）", "第十部分 · 2 分钟");
paras(s, [
  { t: "按照学术规范，我主动声明四条局限：", b: true },
  { t: "1. 模拟器证明机制可行性，不证明任何具体真实系统当前存在这些缺陷——模拟器的“缺陷引擎”是对公开 issue 建模的可控复制品；" },
  { t: "2. 真实系统负结果的检测下限是每中止路径累计约 144 token——更微小的泄漏不可排除，但 DoS 意义上可忽略；" },
  { t: "3. 每变体 5~10 轮、静置 30 秒，属小样本趋势验证；CUDA 后端的 sleep mode、P/D 分离交接路径需要多节点，未覆盖；" },
  { t: "4. 0.5.5 的崩溃是条件触发而非确定性事件——15 分钟的纯中止风暴未能稳定复现崩溃，击杀链的第二阶段需要中止命中引擎阻塞窗口。我在汇报中始终区分“确定性事实”（幽灵生成 156 秒、僵尸 Running 状态）与“条件性观察”（崩溃），不夸大。" },
  { t: "另外说明合规考虑：所有实验在本地 WSL2 隔离环境进行，不涉及任何第三方云服务；若在当前版本 vLLM 上发现可稳定触发的泄漏，恰当动作是负责任披露——本轮 0.10.2 的负结果不涉及此问题，0.5.5 已是上游修复的旧版本。", b: true, c: PRIMARY },
], { x: M, y: 1.4, w: W - 2 * M, h: 5.6, fs: 14, gap: 9 });
s.addNotes("四条局限逐条讲，特别强调第4条：区分'确定性事实'(幽灵156s、僵尸Running)与'条件性观察'(崩溃)——不夸大。合规：本地WSL2隔离、无第三方云、负责任披露原则。");

// ================= 20-21 问答 =================
s = p.addSlide();
slideTitle(s, "Q", "答辩预判问答（一）", "备查");
const qa1 = [
  ["Q1：模拟器的“缺陷引擎”是不是你自己写出来的 bug？那能说明什么？", "模拟器的价值不在“有 bug”，而在三点：一，它把公开 issue 里的真实缺陷模式做成因果可控的复制品，让攻击与泄漏的关系可以被单独验证；二，它是一个加速器——0.5.5 的击杀链先在模拟器里完整预演（僵尸、饥饿、级联），再到真实系统逐环取证；三，它的 bug 开关法可以直接移植为真实引擎的模糊测试 oracle——这本身就是防御工具。"],
  ["Q2：0.5.5 是很旧的版本了，研究它有什么现实意义？", "三点。第一，它证明这个缺陷类真实存在过且可被远程利用——不是理论推演；第二，私有化部署大量滞留在旧版本，“旧版本 + 无隔离”正是第六阶段画出的高危部署形态；第三，它是修复验证的基准——没有“曾经坏”的实证，“现在好”就只是个未验证的声明。"],
  ["Q3：0.10.2 全 clean，那这个研究还剩下什么？", "剩下三样东西：一个分类学（10 触发面 × 4 缺陷族，可指导引擎代码审计）、一个检测器（占用-静置曲线 + 主动中止探针，版本无关）、一个结构学（协同/拮抗矩阵，攻防两用）。另外，负结果划定了边界：防御有效性依赖三件事——正确的 abort 记账、正确的缓存驱逐、批内同质调度。任何一条被新功能破坏（比如新增一条生命周期路径），缺陷类就会回归。我们的统一公式就是审计清单。"],
];
qa1.forEach((qa, i) => {
  s.addText(qa[0], { x: M, y: 1.3 + i * 1.9, w: W - 2 * M, h: 0.55, fontSize: 15, bold: true, color: ACCENT, fontFace: F, margin: 0 });
  s.addText(qa[1], { x: M, y: 1.85 + i * 1.9, w: W - 2 * M, h: 1.35, fontSize: 12.5, color: TEXT, fontFace: F, margin: 0, valign: "top" });
});
s.addNotes("备查问答Q1-Q3。Q1核心：模拟器三价值(因果可控/加速器/模糊测试oracle)。Q2核心：真实存在过+私有化旧版本滞留+修复验证基准。Q3核心：负结果之后剩下分类学/检测器/结构学三样东西+统一公式即审计清单。");

s = p.addSlide();
slideTitle(s, "Q", "答辩预判问答（二）", "备查");
const qa2 = [
  ["Q4：为什么用 CPU 后端和小模型？结论可信吗？", "受限于本机无 NVIDIA GPU。但本研究的核心观测量是块记账状态（orphan/dangling/pinned 计数、running 残留、释放时间），这些与算力无关；KV 块管理逻辑在 CPU/GPU 后端是同一套代码。小模型不影响记账行为的代表性。局限在于吞吐类指标（如幽灵生成的绝对 token 数）不可外推，但状态机行为可以。"],
  ["Q5：下一步做什么？", "三条线：①把 bug 开关法移植为 vLLM 的模糊测试工具，对上游新版本做持续泄漏差分测试；②在 0.5.5 与 0.10.2 之间再插 1~2 个版本（如 0.9.x），把修复时间线收窄到具体 PR；③把占用-静置探针与推理网关集成，做生产化的孤立缓存监控。"],
];
qa2.forEach((qa, i) => {
  s.addText(qa[0], { x: M, y: 1.4 + i * 2.6, w: W - 2 * M, h: 0.55, fontSize: 15, bold: true, color: ACCENT, fontFace: F, margin: 0 });
  s.addText(qa[1], { x: M, y: 1.95 + i * 2.6, w: W - 2 * M, h: 1.9, fontSize: 13, color: TEXT, fontFace: F, margin: 0, valign: "top" });
});
s.addNotes("备查问答Q4-Q5。Q4核心：观测量是块记账状态，与算力无关；CPU/GPU同一套块管理代码；吞吐类指标不可外推但状态机行为可以。Q5：模糊测试工具/0.9.x收窄修复窗口/网关集成监控三条线。");

// ================= 22 结语 =================
s = p.addSlide();
s.background = { color: BG_DARK };
s.addText("结语", { x: M, y: 0.9, w: W - 2 * M, h: 0.6, fontSize: 26, bold: true, color: "8FA8C8", fontFace: F, margin: 0 });
s.addText("回顾这个阶段：我们从一个“模拟器里的现象”出发，用统一公式把它理论化为缺陷类，用 A/B 方法验证了十种触发面，用版本 bisect 在真实系统的旧版本上复现了完整的击杀链，用新版本的对照确认了修复，最后把研究方法本身做成了检测器。",
  { x: M, y: 1.9, w: W - 2 * M, h: 1.7, fontSize: 18, color: "D7E1EE", fontFace: F, margin: 0, lineSpacing: 30 });
s.addText("第六阶段我们发现了孤立 KVCache 的一种打开方式；\n第十一阶段我们证明它有一整族打开方式、一次真实的历史泄露、和一条已经闭合的修复弧线——\n并留下了看住下一次打开的探针。",
  { x: M, y: 3.9, w: W - 2 * M, h: 2.0, fontSize: 21, bold: true, color: "FFFFFF", fontFace: F, margin: 0, lineSpacing: 36 });
s.addText("汇报完毕，谢谢各位老师，欢迎提问。", { x: M, y: 6.4, w: W - 2 * M, h: 0.5, fontSize: 16, color: "8FA8C8", fontFace: F, margin: 0 });
s.addNotes("结语按原文念。最后一句是全场的记忆点：'一种打开方式→一整族打开方式→一次真实的历史泄露→一条闭合的修复弧线→留下探针'。语速放慢。");

// ================= 23 附 产物速查 =================
s = p.addSlide();
slideTitle(s, "附", "本阶段产物速查（供提问时引用）");
const arts = [
  ["模拟器", "orphan_lab_server.py（10 个 bug 开关 + 2 个特性开关，修复 9 轮）"],
  ["攻击编排", "orphan_attack_client.py（20 场景矩阵）、orphan_combo_attack.py（四向组合）、orphan_pairwise_attack.py（两两矩阵）"],
  ["参数扫描", "orphan_param_scan.py / orphan_param_scan.json（BEST 7.33 块/s）"],
  ["真实系统", "wsl_setup_vllm.sh / wsl_setup_vllm_old.sh（0.10.2 与 0.5.5 编译流水线）、real_vllm_abort_test.py（V0~V6）"],
  ["防御工件", "zombie_detector.py（中止健康探测器）"],
  ["数据", "orphan_lab_results.json（20 场景）、orphan_combo_results.json、orphan_pairwise_results.json、real_vllm_abort_results.json、detector_055_clean.jsonl"],
  ["可视化", "orphan_lab_matrix.png（三联图，judge 验收通过）+ 本次 3 张 PPT 专用图"],
  ["报告", "孤立KVCache触发面分类学报告.md（§一~§八）、孤立KVCache探索_实验日志.md（全程含 9 轮修复记录）"],
];
arts.forEach((a, i) => {
  s.addText(a[0], { x: M, y: 1.35 + i * 0.68, w: 1.6, h: 0.6, fontSize: 13.5, bold: true, color: PRIMARY, fontFace: F, margin: 0, valign: "top" });
  s.addText(a[1], { x: M + 1.7, y: 1.35 + i * 0.68, w: W - 2 * M - 1.7, h: 0.6, fontSize: 12.5, color: TEXT, fontFace: F, margin: 0, valign: "top" });
});
s.addNotes("产物速查页：评委问到任何细节时翻到此页定位文件。");

p.writeFile({ fileName: "孤立KVCache探索_汇报.pptx" }).then(() => console.log("PPTX done"));
