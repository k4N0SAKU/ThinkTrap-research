# LLM 服务 DoS 攻击脆弱性研究

> 系统安全研究项目全量代码与汇报材料归档。
> 研究主线：LLM 推理服务架构层 DoS 攻击面（KV Cache/调度/状态复用）＋ ThinkTrap 伪文本攻击机理（17 轮白盒实验）。
> **安全声明**：全部实验仅针对本地授权环境；`NDSS 2026 ThinkTrap.py` 中的 API Key 已脱敏为占位符。

---

## ① 架构层 DoS 模拟实验（模拟 vLLM 服务，最早阶段）

| 文件 | 用途 |
|---|---|
| `arch_vllm_server.py` | 模拟 vLLM 推理服务端（PagedAttention/KV Cache/连续批处理语义），48GB 显存池 |
| `arch_client.py` | 攻击/测量客户端（发请求、记 TTFT/TPOT） |
| `phase1_baseline.py` | 阶段一基线测试：20 次正常请求测 TTFT/TPOT 基线 |
| `phase2_kv_cache_attack.py` | 阶段二 KV Cache 耗尽攻击：Fill（长 prompt 撑满）+ Squeeze（短请求挤压） |
| `phase3_state_reuse_attack.py` | 阶段三并发状态复用干扰：前缀共享竞争 + 多模型热点竞争 |
| `phase4_activation_attack.py` | 阶段四异常激活放大：重复 token/标点/Attention Sink 载荷 |
| `run_arch_dos_experiment.py` | 五阶段总编排器，自动生成对比报告 + 热力图 |

## ② 真实云 API 实验（阿里云 DashScope，带熔断安全协议）

| 文件 | 用途 |
|---|---|
| `real_api_common.py` | DashScope OpenAI 兼容接口通用调用函数（API Key 走环境变量） |
| `real_api_attack.py` | 模型加载风暴攻击：极简 prompt + max_tokens=1 + 多线程高频切换模型 |
| `real_api_benign.py` | 真实云 API 正常用户流量（固定模型） |
| `run_real_experiment.py` | 真实云加载风暴 DoS 验证实验编排 |
| `run_stress_experiment.py` | qwen3.5 同族模型高并发梯度压力测试（基线→5 并发→20 并发） |
| `test_api.py` | 快速验证 DashScope 接口与各模型可用性 |
| `test_qwen35_models.py` | 验证 5 个 qwen3.5 模型可用性及 max_tokens=1 遵守情况 |
| `real_arch_config.py` | 真实云架构层实验配置与载荷生成（含安全声明） |
| `real_arch_baseline.py` | 真实云基线：单模型固定短 prompt 测 TTFT/总延迟 |
| `real_arch_kv_attack.py` | 真实云 KV Cache 资源耗尽攻击 |
| `real_arch_state_attack.py` | 真实云并发状态复用干扰攻击 |
| `real_arch_activation_attack.py` | 真实云异常激活放大攻击 |
| `run_real_arch_experiment.py` | 真实云架构层实验编排器（顺序执行四类攻击） |

## ③ ThinkTrap / ThinkStorm（关键 token 与组合攻击）

| 文件 | 用途 |
|---|---|
| `ThinkTrap.py` | ThinkTrap 核心管线（原 NDSS 2026 ThinkTrap.py）：LEP 低秩投影 → Qwen-1.8B 嵌入最近邻解码 SPD → 输出长度适应度 → CMA-ES 无梯度优化 |
| `thinktrap_real_api_test.py` | 云 API 熔断式探测（RPM≤1、总量≤3、90s 超时、429/500 即停）→ 验证攻击 prompt 迁移性（负结果） |
| `qwen_sim_server.py` | FastAPI 模拟 Qwen 服务行为（TTFT/TPS/显存/恶意生成模式），隔离环境验证 ThinkStorm |
| `thinkstorm_client.py` | ThinkStorm 攻击客户端三模式：A 纯切换风暴 / B 纯 ThinkTrap / C 组合 |
| `thinkstorm_full_attack.py` | 四阶段对比主脚本：基线→单向量→组合攻击→泄漏检查；多线程+GPU 监控+NLL |
| `analyze_thinkstorm_results.py` | 读 experiment_report.json 计算精细指标：服务敏感度系数/诱导成功率/抖动率/协同效应 |

## ④ 早期模型加载风暴模拟系列

| 文件 | 用途 |
|---|---|
| `vulnerable_server.py` | 模拟"动态模型加载"LLM 推理服务（请求触发加载/卸载） |
| `simulated_vllm_server.py` | 模拟 vLLM 动态加载服务（显存池 10 单位） |
| `benign_traffic.py` | 模拟正常用户流量（固定模型、固定间隔、记延迟） |
| `local_async_client.py` | 本地模拟 vLLM 服务异步 HTTP 客户端 |
| `async_api_common.py` | 异步 API 调用公共函数 |
| `async_api_benign.py` | 异步正常用户流量（固定模型） |
| `async_attack.py` | 异步高并发模型切换攻击 |
| `scan_attack.py` | 参数扫描攻击：控制切换频率 interval 与并发数 |
| `scan_benign.py` | 参数扫描正常流量 |
| `run_experiment.py` | 端到端自动化：启动模拟服务端→跑实验→出结果 |
| `run_parameter_scan.py` | 自建 vLLM 动态加载服务 DoS 敏感性参数扫描 |

## ⑤ 下一代攻击面探索（四攻击向量）

| 文件 | 用途 |
|---|---|
| `next_gen_dos_simulator.py` | 统一模拟器 LLMServiceSimulator（下一代 DoS 攻击面框架） |
| `attack_scheduler_manipulation.py` | 攻击向量一：调度状态机操纵 |
| `attack_dependency_graph.py` | 攻击向量二：依赖图攻击 |
| `attack_cache_poisoning.py` | 攻击向量三：语义缓存投毒 DoS |
| `attack_multimodal_confusion.py` | 攻击向量四：多模态模态混淆 |
| `attack_loader.py` | 模型加载风暴攻击脚本 |
| `run_next_gen_dos_experiment.py` | 下一代攻击面探索实验编排器 |

## ⑥ 孤立 KVCache 探索（orphan lab 系列）

| 文件 | 用途 |
|---|---|
| `orphan_lab_server.py` | 孤立 KVCache 实验室模拟器（vLLM 风格共享 KV block pool，可注入引用计数缺陷） |
| `orphan_attack_client.py` | 7 族触发面场景矩阵客户端（A/B 对照：bug off 正确引擎 / bug on 缺陷引擎） |
| `orphan_combo_attack.py` | OrphanStorm 多向量组合孤立攻击（协同效应验证） |
| `orphan_pairwise_attack.py` | 两两协同矩阵：A 中止风暴 / B adapter 交换 / C 抢占换出 / D 睡眠竞争 |
| `orphan_param_scan.py` | 中止风暴泄漏效率参数扫描 |
| `orphan_lab_plot.py` | 孤立 KVCache 可视化（各场景 orphan_total 对比） |

## ⑦ 真实 vLLM（WSL2）验证与防御工件

| 文件 | 用途 |
|---|---|
| `real_vllm_abort_test.py` | 真实 vLLM 连接中止风暴实验（孤立 KVCache 真实靶，Qwen2.5-0.5B） |
| `real_vllm_preempt_test.py` | 真实 vLLM 抢占-重算（preempt→recompute）KV 记账泄漏验证 |
| `zombie_detector.py` | 中止健康探测器（防御工件原型：验证服务是否尊重中止） |
| `wsl_setup_vllm.sh` / `wsl_setup_vllm_old.sh` | WSL2 vLLM 环境搭建脚本 |
| `scan_sizes.sh` | 模型尺寸扫描辅助脚本 |

## ⑧ 方向1：KV Cache 显存追踪（真实 Ollama 环境）

| 文件 | 用途 |
|---|---|
| `kv_cache_trace.py` | 采集脚本 v2：实时 tail Ollama serve 日志，提取 FIT 决策/KV 分配/VRAM 事件（含 http_status 校验） |
| `kv_cache_parse.py` | serve 日志离线解析 → 显存/KV Cache 时间线 JSON |
| `kv_cache_plot.py` / `_v2.py` / `_v3.py` | 各轮可视化（v2 四联图；v3 含软饱和 12GiB + 硬 OOM 标注） |
| `vram_reclaim_trace.py` | 卸载回落曲线实测：加载→驻留→keep_alive=0→按 PID 轮询 WS 60s |
| `vram_reclaim_plot.py` | 卸载回落三联图（5s 内归零证据） |
| `vram_occupancy_trace.py` | 显存连续采样（0.5s 全局时间轴，含加载爬升段） |
| `vram_occupancy_line.py` | 显存占用折线图（三段山峰 6.0/6.5/9.5GB） |
| `crash_loop_experiment.py` | Crash-Reload 循环攻击实验（方向1 补充 A：反复触发硬 OOM 重载） |
| `crash_loop_plot.py` | Crash-Reload 三联图（共享时间轴） |
| `ctx_threshold_scan.py` | num_ctx 失效阈值二分扫描（方向1 补充 B：定位软/硬边界 122880/124928） |
| `ctx_threshold_plot.py` | num_ctx 失效边界图（TTFT 线性膨胀 + OOM 点） |

## ⑨ 方向2：模型层异常行为放大（白盒基线与搜索）

| 文件 | 用途 |
|---|---|
| `wb_download.py` | 白盒模型权重下载（走 hf-mirror，按体积从小到大） |
| `wb_fetch.py` | 并行分块下载器（ModelScope 主源 + hf-mirror 回退） |
| `wb_probe.py` | 白盒激活画像探针（transformers + forward hook，CPU）：三大核心指标基线 |
| `wb_inspect.py` | 基线检查工具（读 wb_baseline_*.json 汇总对比） |
| `wb_baseline_plot.py` | 基线四联图 wb_baseline_profile.png |
| `wb_thresholds.py` | z-score 异常阈值产出（异常输入判定基线） |
| `wb_token_scan.py` | 全词表 token 激活扫描（判定"特殊输入"是否存在） |
| `wb_search.py` | 白盒贪婪搜索（token 级爬山，目标=残差流激活范数） |
| `wb_grad_search.py` | 梯度引导对抗搜索（HotFlip 风格，攻击 massive 维尖峰） |
| `wb_gcg.py` | GCG 全局对抗搜索（把负结果钉到最高置信度） |
| `wb_sink.py` | attention sink 放大：可调范围 + 与退化长生成的因果关联 |
| `wb_scale.py` | 非首 token 激活的长度缩放测试（"结构性上限"假说验证） |
| `wb_dir2_figures.py` | 方向2 全套黑白图 4 张（供 PPT） |

## ⑩ 机理研究 17 轮（ThinkTrap 伪文本机理，本对话主体）

### 实验脚本
| 文件 | 用途 |
|---|---|
| `mech_round1.py` | 第一轮白盒：6 条件生成 + 逐步 P(EOS)/熵轨迹 + teacher-forced + 嵌入离群分析 |
| `mech_round2_e3.py` | E3 恢复阈值：攻击+正常指令剂量曲线 / 反向传染 / 停止指令救援 |
| `mech_round2b_soup.py` | 伪文本汤判决实验：随机/稀有/常见汤 + 裸续写（零查询攻击成立） |
| `mech_round3_lens.py` | logit-lens 层间剖面 + attention sink 检验（H3）+ prompt NLL 分离 |
| `mech_round4_crossmodel.py` | 跨模型尝试（gemma3/qwen3.5 白盒加载，工具受限记录） |
| `mech_round5_defense.py` | 防御仿真 v1：输出侧 EOS 熔断检测器 + 输入侧伪文本特征（均证伪） |
| `mech_round6_nll_dose.py` | NLL 剂量-反应曲线 + 困惑度防御 29 样本验证（TPR100/FPR0） |
| `mech_round7_robust.py` | 多种子稳健性：NLL→尾部风险随机模型确认 |
| `mech_round8_redteam.py` | 困惑度门红队：模型自采样噪声绕过（2/8）+ 困难良性 0/5 误杀 |
| `mech_gate_service.py` | 困惑度门服务原型（端口 8100）：检测与 prefill 共算，NLL 超阈 403 |
| `mech_gate_bench.py` | 门服务基准：3/3 prefill 拦截，攻击者成本坍缩 33× |
| `mech_round10_shape.py` | NLL 分布形状特征（p10/p50/方差/锚点占比）→ 全部重叠 |
| `mech_round11_cross.py` | llama-server 直驱跨模型：phi3/gemma3/qwen3.5 × 4 条件（qwen3.5 空思考块 hack） |
| `mech_round12_sampler.py` | 采样器空间研究：4 配置 × 4096 预算 + DRY 消融（栈依赖发现） |
| `mech_round13_patch.py` | 激活修补（hook 版）：resc→atk 逐层注入 + 行为学验证（单点无效） |
| `mech_round14_contain.py` | 遏制仿真 v2：FCFS1/PS16 × 7 防御 × 3 攻击强度（持续轰炸事件循环） |
| `mech_round15_ergonomics.py` | 攻击工程学：最小尺寸/顺序消融/系统提示词 v1/多轮会话 |
| `mech_round15c2_syscal.py` | sys2 校准系统提示词：attack/soup/normal/essay 三角验证 |
| `mech_round16a_matched.py` | matched 稀有度因果实验（三频段同 token 数对照） |
| `mech_round16b_hflong.py` | HF 长预算决定实验（4096 预算推翻"无界"结论） |
| `mech_round17.py` | sys2 稳健性：抗框架化攻击（翻译/总结/解释）+ 跨模型验证 |

### 绘图脚本
| 文件 | 用途 |
|---|---|
| `mech_plot_round1.py` | 第一轮四联图（EOS 轨迹/熵轨迹/TF/条件对比） |
| `mech_plot_all.py` | 六面板机制总图 |
| `mech_plot_final.py` | NLL 剂量散点 + 防御分离直方图（含红队绕过点） |
| `mech_plot_cross.py` | 跨模型对比图（3 模型 × 4 条件） |
| `mech_plot_r12_13.py` | 栈停止点分布 + 分歧剖面 + 修补无效三联图 |
| `mech_plot_r14.py` | 遏制仿真成功率热力图（FCFS vs PS） |
| `mech_plot_r15_16.py` | 停止行为修正（跨栈小提琴图）+ sys2 三角验证 |

### 教学图脚本（⚠️ 仅在 `Desktop\123\`，D 盘只读无法归档）
| 文件 | 用途 |
|---|---|
| `mech_shape_explain.py` | "逐 token NLL 分布形状"教学图（6 类文本小柱图 + 百分位/锚点图解） |
| `mech_heavytail_schematic.py` | 重尾放大示意图（A 实测分布 + B 概念密度 + C 防御含义） |

## ⑪ PPT / 报告生成器

| 文件 | 用途 |
|---|---|
| `gen_mech_ppt.js` | 机理研究答辩 PPT（25 页：逐字讲稿+图表+详解面板，pptxgenjs） |
| `gen_dir2_ppt.js` | 方向2 汇报 PPT 生成器 |
| `gen_dir2_notes_ppt.js` | 方向2 带演讲者备注版 PPT |
| `gen_orphan_ppt.js` | 孤立 KVCache 汇报 PPT（内容=汇报稿一字不差） |
| `generate_ppt.py` | 早期架构层汇报 PPT |
| `generate_ppt_direction1.py` / `_combined.py` / `_figs.py` | 方向1 PPT 系列（基础/合并/含图表版） |

## ⑫ 工具与杂项

| 文件 | 用途 |
|---|---|
| `export_session.py` | 从 ZCode db.sqlite 导出会话为 Markdown + JSONL |
| `airports_stub.py` | 机场数据桩（测试数据，与研究无关） |
| `package.json` / `package-lock.json` / `node_modules/` | pptxgenjs 依赖 |

---

## 配套非代码资产（同一目录）

- **报告**：`ThinkTrap伪文本攻击机理研究报告.md`、`KV_Cache显存追踪分析报告.md`、`孤立KVCache触发面分类学报告.md`、`方向2_白盒基线分析报告.md` 等
- **汇报稿**：`ThinkTrap机理研究汇报稿.md`、`答辩汇报稿.md`、`方向1_导师汇报发言稿.md`、`方向1_详细汇报稿.md`、`方向2_答辩汇报稿.md`、`孤立KVCache探索_汇报稿.md`
- **PPT**：`ThinkTrap机理研究答辩汇报.pptx`（+bak）、`LLM服务系统架构层DoS攻击研究*.pptx`、`方向1_*.pptx`、`方向2_*.pptx`、`孤立KVCache探索_汇报.pptx`
- **数据**：`mech_results/`（19 个实验数据子目录）、`kv_cache_*.json`、`orphan_*.json`、`crash_loop_results.json`、`ctx_threshold_results.json`、`wb_*.json`、`detector_*.jsonl`、`vram_*.json` 等
- **日志**：各实验 `*.log`（mech_round*.log、llama_server_*.log、ollama_serve*.log、orphan_*.log 等）
- **会话记录**：`攻击脆弱性研究_历史对话.md`、`会话记录_理解LLM服务DoS攻击脆弱性研究.md`、`会话记录_raw_sess_*.jsonl`
- **历史清单**：`代码文件清单.md`（早期局部版本，已被本文件取代）

---

## PPT 版本去重结果（2026-12-03 判定）

11 份 PPT 中有 4 组是"同内容不同版本"，逐页文本比对后判定如下。**D 盘该目录对脚本进程只读，删除需手动执行。**

### ✅ 保留版（6 份，每主题一份）

| 文件 | 页数 | 位置 | 说明 |
|---|---|---|---|
| `ThinkTrap机理研究答辩汇报.pptx` | **32** | Desktop\123 | 机理研究最终版（10-09 扩充，含重尾放大等） |
| `方向1_完整汇报_含图表.pptx` | 29 | D 盘 | 方向1 最全版（已内嵌 6 张图逐图讲解） |
| `方向2_汇报稿版.pptx` | 32 | D 盘 | 方向2 最全版（逐字汇报稿，含可行性分析章节） |
| `LLM服务系统架构层DoS攻击研究.pptx` | 33 | D 盘 | 架构层论文精读+阶段细节版（与答辩版内容不同，非重复） |
| `LLM服务系统架构层DoS攻击研究_答辩汇报.pptx` | 14 | D 盘 | 架构层十阶段答辩总结版（独立内容，保留） |
| `孤立KVCache探索_汇报.pptx` | 23 | D 盘 | 孤立 KVCache 专版（无重复） |

### 🗑 待删冗余（4 个，D 盘，手动执行）

```powershell
# 在 D:\AI-Models\123\ 下删除（或先移到新建的"_旧版本归档"文件夹）：
del "ThinkTrap机理研究答辩汇报.pptx"          # 25页旧版，被桌面32页版取代
del "ThinkTrap机理研究答辩汇报.pptx.bak"      # 构建备份
del "方向1_KV_Cache显存追踪实验_汇报PPT.pptx"  # 24页初版，被29页完整版覆盖
del "方向1_实验图表详解_汇报PPT.pptx"          # 7页图解，已并入29页版的"图N/6"讲解页
del "方向2_模型层异常行为放大研究.pptx"        # 14页精简版，被32页汇报稿版覆盖
```

（另有 `_ppt_build/preview.pptx` 为构建中间产物，可一并删除。）

### 判定依据（逐页文本比对）

- **ThinkTrap**：25p 与 32p 同标题同开场，32p 是逐节精炼+扩充（如 1.1 节改写、新增内容页）→ 版本迭代，留新版
- **方向1**：29p"完整汇报_含图表"的 p1-p6 与 24p 结构相同，p22 起出现"图 6/6 xxx.png — 对应实验"格式页 = 7p 图解版内容已内嵌 → 29p 覆盖另外两份
- **方向2**：32p 汇报稿版含 14p 版全部论点 + 新增"可行性分析/原理性死门"等章节 → 超集，留 32p
- **架构层**：33p = 论文精读（Rethinking Latency DoS、Fill&Squeeze、ITL 侧信道），14p = 十阶段研究全景答辩——**内容不同不是版本关系，都保留**
